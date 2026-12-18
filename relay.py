#!/usr/bin/env python3
"""Feed relay: replaces three IFTTT applets.

Checks RSS/Atom feeds and sends each new item to Discord (webhook) or email.
Secrets come from environment variables (GitHub Actions secrets).
State (items already sent) is kept in state.json in the repository.
Standard library only, so nothing needs installing.
"""
import email.utils
import json
import os
import smtplib
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from email.message import EmailMessage

# --- What to watch ---------------------------------------------------------
# url / url_secret: the feed (url_secret = name of a secret holding a private feed URL)
# to: "discord" (webhook URL in the named secret) or "email"
FEEDS = [
    {
        "name": "rotowire-nfl",
        "url": "https://www.rotowire.com/rss/news.php?sport=NFL",
        "to": "discord",
        "webhook_secret": "DISCORD_WEBHOOK_NFL",
    },
    {
        "name": "steam-free-games",
        "url": "https://steamcommunity.com/groups/freegamesfinders/rss",
        "to": "discord",
        "webhook_secret": "DISCORD_WEBHOOK_FREEGAMES",
    },
    {
        "name": "reddit-saved",
        "url_secret": "REDDIT_SAVED_FEED_URL",
        "to": "email",
        "subject_prefix": "Reddit saved: ",
    },
]

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
KEEP_IDS = 500          # remembered item ids per feed
MAX_SEND_PER_RUN = 25   # safety cap so a feed glitch can't flood Discord or your inbox
USER_AGENT = "feed-relay/1.0 (personal RSS-to-Discord relay; +https://github.com)"

ATOM = "{http://www.w3.org/2005/Atom}"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def text(el, path):
    found = el.find(path)
    return (found.text or "").strip() if found is not None and found.text else ""


def parse(xml_bytes):
    """Return items as dicts (id, title, link), oldest first."""
    root = ET.fromstring(xml_bytes)
    items = []
    if root.tag == ATOM + "feed":  # Atom (Reddit)
        for e in root.findall(ATOM + "entry"):
            link = ""
            for l in e.findall(ATOM + "link"):
                if l.get("rel", "alternate") == "alternate":
                    link = l.get("href", "")
                    break
            items.append({
                "id": text(e, ATOM + "id") or link,
                "title": text(e, ATOM + "title"),
                "link": link,
            })
    else:  # RSS 2.0
        for i in root.iter("item"):
            link = text(i, "link")
            items.append({
                "id": text(i, "guid") or link or text(i, "title"),
                "title": text(i, "title"),
                "link": link,
            })
    items.reverse()  # feeds list newest first; send oldest first
    return [x for x in items if x["id"]]


def send_discord(webhook, item):
    content = f"{item['title']}\n{item['link']}".strip()[:2000]
    body = json.dumps({"content": content}).encode()
    for attempt in range(5):
        req = urllib.request.Request(
            webhook, data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
        try:
            urllib.request.urlopen(req, timeout=30).read()
            time.sleep(1)  # stay well under Discord's webhook rate limit
            return
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    wait = float(json.loads(e.read()).get("retry_after", 2))
                except Exception:
                    wait = 2
                time.sleep(min(wait, 30) + 0.5)
                continue
            raise
    raise RuntimeError("Discord kept rate-limiting")


def send_email(item, prefix):
    addr = os.environ["GMAIL_ADDRESS"]
    msg = EmailMessage()
    msg["From"] = addr
    msg["To"] = os.environ.get("EMAIL_TO") or addr
    msg["Subject"] = (prefix + item["title"])[:200]
    msg["Date"] = email.utils.formatdate(localtime=False)
    msg.set_content(f"{item['title']}\n\n{item['link']}\n")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(addr, os.environ["GMAIL_APP_PASSWORD"])
        s.send_message(msg)


def main():
    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {}

    failures = 0
    for feed in FEEDS:
        name = feed["name"]
        url = feed.get("url") or os.environ.get(feed.get("url_secret", ""), "")
        if feed["to"] == "discord":
            target_ok = bool(os.environ.get(feed["webhook_secret"]))
        else:
            target_ok = bool(os.environ.get("GMAIL_ADDRESS") and os.environ.get("GMAIL_APP_PASSWORD"))
        if not url or not target_ok:
            print(f"[{name}] skipped: secrets not set yet")
            continue

        try:
            items = parse(fetch(url))
        except Exception as e:
            print(f"[{name}] could not read feed: {e}")
            failures += 1
            continue

        first_run = name not in state
        seen = state.get(name, [])
        seen_set = set(seen)
        new = [i for i in items if i["id"] not in seen_set]

        if first_run:
            # Don't replay the whole backlog the first time; just remember it.
            print(f"[{name}] first run: remembered {len(new)} existing items, sent nothing")
            seen.extend(i["id"] for i in new)
        else:
            if len(new) > MAX_SEND_PER_RUN:
                print(f"[{name}] {len(new)} new items; sending the newest {MAX_SEND_PER_RUN}")
                skipped, new = new[:-MAX_SEND_PER_RUN], new[-MAX_SEND_PER_RUN:]
                seen.extend(i["id"] for i in skipped)
            for item in new:
                try:
                    if feed["to"] == "discord":
                        send_discord(os.environ[feed["webhook_secret"]], item)
                    else:
                        send_email(item, feed.get("subject_prefix", ""))
                except Exception as e:
                    print(f"[{name}] send failed, will retry next run: {e}")
                    failures += 1
                    break
                seen.append(item["id"])
                print(f"[{name}] sent: {item['title']}")
            else:
                if not new:
                    print(f"[{name}] nothing new")

        state[name] = seen[-KEEP_IDS:]

    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
