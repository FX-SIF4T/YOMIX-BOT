# YOMIX-BOT — Extension Market publisher

YOMIX-BOT replaces the disabled GitHub Actions catalog workflow. It runs as a Render web service, receives private Telegram admin commands, checks the public catalog every minute, and rebuilds it every three days when due. `GET /health` is the Render health endpoint.

## Hybrid catalog

The source allowlist in `.github/extensions/sources.json` contains 96 repositories: 29 curated sources with MIT/GPL-3.0 license metadata and bundled license texts, plus 67 publisher-hosted sources whose packages stay at their original publisher URLs. The builder mirrors only packages from curated sources when the package passes its checks; all listed packages are health-checked and security-vetted before publishing. Community-feed expansion and GitHub discovery are explicitly disabled so the output stays within the configured allowlist.

The catalog is published to the `extensions` branch of `FX-SIF4T/YOMIX-EXTENSIONS`. Its `index.json` is the app-facing catalog. Source package downloads from external repositories remain subject to publisher availability and their own terms.

## Render setup

The Render service is defined in `render.yaml` and uses the Dockerfile in this repository. It should be linked to the `main` branch with commit auto-deploy enabled; the health-check path is `/health`. The container listens on Render's `PORT` (default `10000`) and runs as a non-root user.

Set these secrets in the Render service environment; do not commit or paste their values into source files:

| Variable | Purpose |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Telegram bot API access |
| `TELEGRAM_ADMIN_ID` | Numeric Telegram user ID allowed to control the bot in a private chat |
| `YOMIX_GITHUB_TOKEN` | GitHub token with permission to push to `FX-SIF4T/YOMIX-EXTENSIONS` |

Optional settings are `DATA_REPOSITORY` (defaults to `FX-SIF4T/YOMIX-EXTENSIONS`) and `UPDATE_INTERVAL_DAYS` (defaults to `3`). Keep the GitHub token scoped to the target repository where GitHub supports that permission model. The bot removes Telegram and GitHub credentials from the builder environment and supplies the publish token only to the final git push subprocess.

Render free web services may sleep after inactivity. If continuous Telegram polling is needed on the free plan, configure an external uptime monitor to request `https://yomix-bot.onrender.com/health` periodically; this can reduce idle sleep but is not a guarantee of uninterrupted service.

## Telegram commands

Open a private chat with the configured bot from the configured admin account:

- `/start` or `/help` — show available commands.
- `/status` — show build state, last publish, next scheduled check and current repository/extension counts.
- `/update` — start a catalog build and publish immediately. Concurrent builds are blocked.

A successful build reports repository count, total entries, unique primary extensions and generation time. The bot refuses to publish an empty/mistargeted index or one that loses more than half of the previous catalog, so a temporary upstream failure does not erase most of the feed.

## Local checks

The application and catalog builder use Python's standard library. Syntax-check with:

```sh
python3 -m py_compile yomix-bot.py .github/scripts/build_extension_market.py .github/scripts/extension_vetting.py
```

For an isolated builder run from the repository root:

```sh
mkdir -p /tmp/yomix-catalog-preview
DATA_REPOSITORY=FX-SIF4T/YOMIX-EXTENSIONS \
CURATED_ONLY=0 COMMUNITY=0 DISCOVERY=0 CODE_SEARCH=0 \
python3 .github/scripts/build_extension_market.py /tmp/yomix-catalog-preview
```

The generated preview should not be pushed manually; the bot publishes the validated result to the feed branch.
