# Feed relay

Replaces three IFTTT applets. Every 10 minutes, GitHub Actions checks:

| Feed | Sends new items to |
|---|---|
| RotoWire NFL news | Discord webhook `DISCORD_WEBHOOK_NFL` |
| Steam "Free Games Finders" group | Discord webhook `DISCORD_WEBHOOK_FREEGAMES` |
| Your saved Reddit posts | Email to your Gmail |

The first run for each feed only remembers what is already there, so you won't be flooded with old items.
Each run sends at most 25 items per feed.

## Secrets to add

In the repository, go to **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
|---|---|
| `DISCORD_WEBHOOK_NFL` | The Discord webhook URL from the IFTTT RotoWire applet |
| `DISCORD_WEBHOOK_FREEGAMES` | The Discord webhook URL from the IFTTT Steam applet |
| `REDDIT_SAVED_FEED_URL` | Your private RSS link for saved posts (from reddit.com/prefs/feeds, while signed in as u/01Arjuna) |
| `GMAIL_ADDRESS` | The Gmail address to send from (and to) |
| `GMAIL_APP_PASSWORD` | A Gmail app password (Google Account → Security → App passwords; needs 2-Step Verification) |
| `EMAIL_TO` | Optional. Sends to a different address |

A feed whose secrets aren't set yet is skipped, so you can add them one at a time.

## Running it

- **Actions** tab → **Feed relay** → **Run workflow** runs it immediately.
- Each run's log shows what was sent and any errors.
- `state.json` records what has already been sent. Delete an entry to make that feed start over.

Once new items show up here, turn off the matching IFTTT applets so you don't get everything twice.
