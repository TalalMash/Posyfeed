# <img src="assets/icon.svg" width="28" height="33" alt="" align="absmiddle"> Posyfeed

Upbeat science, tech, and art news without doom, politics, or low-effort posts. A single Python file (stdlib only) scrapes Hacker News, Reddit, and RSS/Atom feeds, filters stories with an OpenAI-compatible API, and outputs a static HTML page.

Live site: [posyfeed.com](https://posyfeed.com)

<img src="assets/preview.png" width="680" alt="Posyfeed screenshot">

## How it works

- Renders one static HTML file. Categories, pagination, and the removed list work without JavaScript; enabling JS adds seen/unseen tracking, weekly top sorting, font size controls, and archive/undo.
- Keeps every dropped story under `#removed` with a one-line reason. Judged stories are cached in `items.json` so only new ones are sent to the API.
- Merges duplicate stories across HN, Reddit, and RSS into one entry with `also on` links.
- Translates non-English headlines during ranking and adds a `[LANG]` tag and Google Translate link.
- Includes a built-in scheduler, HTTP server (`/`, `/status`), and optional Cloudflare Workers publishing.

## Requirements

- Python 3.10+ (stdlib only, no `pip install`).
- An OpenAI-compatible API endpoint, or any stdin/stdout CLI via `ai.command`.
- Chrome or Chromium (1 GB+ RAM during crawls) if scraping Reddit or using it as an HN fallback. Not needed for HN + RSS only.
- A home internet connection is recommended, since Reddit and several sites block datacenter IPs.

## Quick start

```bash
python3 posyfeed.py once    # scrape, rank, and build public/index.html
python3 posyfeed.py daemon  # serve, schedule crawls, and publish (default)
```

- Commands, configuration, and Cloudflare Workers publishing: [CONFIG.md](CONFIG.md)
- Self-hosting (Debian/Raspberry Pi, systemd, Android/Termux, backups): [INSTALL.md](INSTALL.md)

## License

[MIT](LICENSE)
