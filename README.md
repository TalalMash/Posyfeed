# <img src="assets/icon.svg" width="28" height="33" alt="" align="absmiddle"> Posyfeed

Filtered upbeat science & tech news. A single-file Python (stdlib only) aggregator that scrapes Hacker News, Reddit, and
RSS/Atom feeds, filters out doom, politics, and low-effort noise with an OpenAI-compatible model, and renders a static
Hacker News–style page.

Live site: [posyfeed.com](https://posyfeed.com)

<img src="assets/preview.png" width="680" alt="Posyfeed screenshot">

## Features

- **Progressive enhancement**: pre-rendered single static HTML file — category filtering (`tech`, `AI`, `science`,
  `making`), `show more` pagination, and the `removed` view all work in pure HTML/CSS with JavaScript disabled. Enabling
  JavaScript adds local `seen`/`unseen` tracking, `top by week` sorting, font-size scaling, and archive/undo with zero
  layout shift.
- **Transparent filtering**: every dropped story is kept in `#removed` with the model's one-line reason; `items.json`
  caches judged stories so only new items hit the model. See the full prompt in [`build_prompt`](posyfeed.py) and topic
  lists in [defaults.json](defaults.json).
- **Cross-source deduplication**: merges duplicate stories across Hacker News, Reddit, and RSS/Atom feeds into one entry
  with `also on` links.
- **Vouched low-point HN & HN Pool discovery**: monitors HN and `HN Pool` across crawls, holds low-point stories until
  they settle (`hn.lowMinAgeHours`) with enough upvotes (`hn.lowMinPoints`), applies stricter AI score bars
  (`hn.lowMinScore` / `hn.poolLowMinScore`) and capped ranking (`hn.lowMaxRank`) until they hit full traction, and drops
  dead or deleted HN posts.
- **Multilingual feeds**: translates non-English headlines (Japanese, German, Chinese, etc.) during ranking, marks them
  with a muted `[LANG]` tag next to the domain, and adds a Google Translate link in the metadata line.
- **Single-file Python (stdlib only)**: zero pip dependencies, built-in scheduler and HTTP server, optional Cloudflare
  Workers publishing.

<img src="assets/status.png" width="680" alt="Posyfeed status page screenshot">

## Requirements

- **Home connection (advised)**: self-host at home (Raspberry Pi, old Android phone, or home PC) — Reddit and several
  sites block datacenter/VPS IPs.
- **Python 3.10+** (stdlib only — no `pip install`).
- **OpenAI-compatible API** for filtering and deduplication (OpenAI, OpenRouter, Ollama, llama.cpp, vLLM, etc.), or any
  stdin/stdout CLI via `ai.command`.
- **Chrome or Chromium** (≥ 1 GB RAM during crawls) — only used to scrape Reddit and as a fallback if HN's Algolia API
  fails; optional if you only use HN + RSS. Located on `PATH`, in Playwright's cache, or via `chrome` / `POSYFEED_CHROME`.

## Usage

```bash
python3 posyfeed.py once    # scrape, rank, render public/index.html
python3 posyfeed.py daemon  # serve, schedule crawls, publish (default)
```

| Command | Description |
| --- | --- |
| `daemon` | Serve `/` and `/status`, crawl on schedule, publish changes |
| `once` | Run one scrape + rank + render pass, publish if configured |
| `serve` | Serve `public/index.html` and `/status` without crawling |
| `render` | Re-render `public/index.html` from `items.json` |
| `rerank` | Re-judge the last week's stories against current `interests`/`avoid` |
| `dupes` | Re-run duplicate grouping on the week's shown stories |

Flags: `--config FILE`, `--fresh` (bypass crawl cache).

## Configuration

Defaults live in [defaults.json](defaults.json). Override only what you want in `./config.json` (gitignored; objects
merge, arrays replace).

| Key | Default | Description |
| --- | --- | --- |
| `interests` / `avoid` | built-in | Topics the model scores `6–10` or pins to `1` |
| `ai` | OpenAI-compatible API | `baseUrl`, `model` (or `OPENAI_MODEL`), `apiKey` / `apiKeyEnv` (default `OPENAI_API_KEY`), `reasoningEffort`, `timeout`, or optional `command` argv array for any stdin/stdout CLI |
| `minScore` | `6` | Minimum score (`1–10`) to show |
| `showDays` / `maxAge` / `halfLife` | `7` / `30` / `14` | Page window, `items.json` retention, and `recent` decay (days) |
| `photoMinPoints` | `3000` | Upvote bar for `tag: "photo"` posts on HN/Reddit (`0` disables) |
| `hn` | 4 pages, `25` pts / `20` comments, `lowMinPoints: 5`, `lowMinAgeHours: 3`, `lowMinScore: 8`, `poolLowMinScore: 7`, `lowMaxRank: 6` | HN & `HN Pool` traction bars, settle wait and vouch floor for low-point stories, stricter score bars (`0` disables), and low-point ranking cap |
| `reddit` | 30 subs, score `7`, `200` pts / `80` comments | Subreddits, per-sub overrides, and `handmade` craft subs (routed to `making`) |
| `feeds.sites` | 48 feeds | `{ "Name": "url" }` RSS/Atom/HF Daily Papers/HN HTML feeds (`""` disables a default) |
| `schedule.runsPerDay` / `jitterMinutes` | `5` / `10` | Evenly spaced crawl slots per 24h + random `0..=N` min jitter |
| `cache.file` / `cache.minutes` | `"crawl-cache.json"` / `60` | Crawl cache path and TTL (`0` disables) |
| `state` / `output` | `"items.json"` / `"public/index.html"` | State and rendered HTML paths |
| `siteUrl` | `""` | Optional public base URL (e.g. `"https://posyfeed.com"`) for canonical & Open Graph tags |
| `listen` | `"127.0.0.1:3847"` | HTTP bind address (`""` disables) |
| `publish` | `true` | Upload changes to Cloudflare Workers when `~/.config/posyfeed/cf-auth` exists |
| `chrome` / `noSandbox` | `""` / `false` | Explicit browser path and `--no-sandbox` flag |

### AI Backend Examples (`config.json`)

```json
{ "ai": { "baseUrl": "https://openrouter.ai/api/v1", "model": "your-model-id", "apiKeyEnv": "OPENROUTER_API_KEY" } }
```

Local OpenAI-compatible server (no API key needed on `localhost`):

```json
{ "ai": { "baseUrl": "http://127.0.0.1:11434/v1", "model": "qwen3:8b" } }
```

Or pipe prompts to any stdin/stdout CLI (`{system}` is optional):

```json
{ "ai": { "command": ["ollama", "run", "qwen3:8b"] } }
```

## Cloudflare Workers (Optional)

Save a token with **Workers Scripts: Edit** permission to publish `public/index.html` and static assets to a `posyfeed`
Workers Static Assets site (no Worker script, unlimited free static requests) on change:

```bash
mkdir -p ~/.config/posyfeed
(umask 077; printf 'Authorization: Bearer %s\n' "$TOKEN" > ~/.config/posyfeed/cf-auth)
```

If the token spans multiple accounts, put the account ID in `~/.config/posyfeed/cf-account`.

See [INSTALL.md](INSTALL.md) for systemd, Android/Termux, and backup/restore setups.

## Tests

```bash
python3 -m unittest
```

## License

[MIT](LICENSE)
