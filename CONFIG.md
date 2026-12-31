# Commands & Configuration

## Commands

```bash
python3 posyfeed.py [command] [--config FILE] [--fresh]
```

| Command | What it does |
| --- | --- |
| `daemon` | Serve `/` and `/status`, crawl on schedule, publish changes (default) |
| `once` | Run one scrape, rank, and render pass; publish if configured |
| `serve` | Serve `public/index.html` and `/status` without crawling |
| `render` | Re-render `public/index.html` from `items.json` |
| `rerank` | Re-judge the last week's stories against current `interests`/`avoid` |
| `dupes` | Re-run duplicate grouping on the week's shown stories |

`--fresh` bypasses the crawl cache.

<img src="assets/status.png" width="680" alt="Posyfeed status page screenshot">

## Configuration

Defaults are in [defaults.json](defaults.json). Put overrides in `./config.json` (gitignored; objects merge, arrays replace).

| Key | Default | Description |
| --- | --- | --- |
| `interests` / `avoid` | built-in | Topics scored `6–10` or pinned to `1` (see `build_prompt` in [posyfeed.py](posyfeed.py)) |
| `ai` | OpenAI-compatible API | `baseUrl`, `model` (or `OPENAI_MODEL`), `apiKey` / `apiKeyEnv` (default `OPENAI_API_KEY`), `reasoningEffort`, `timeout`, or `command` argv array for a stdin/stdout CLI |
| `minScore` | `6` | Minimum score (`1–10`) to show |
| `showDays` / `maxAge` / `halfLife` | `7` / `30` / `14` | Page window, `items.json` retention, and `recent` decay in days |
| `photoMinPoints` | `3000` | Upvote floor for `tag: "photo"` posts on HN/Reddit (`0` disables) |
| `hn` | 4 pages, `25` pts / `20` comments | HN and HN Pool thresholds, plus `lowMinPoints` (`5`), `lowMinAgeHours` (`3`), `lowMinScore` (`8`), `poolLowMinScore` (`7`), and `lowMaxRank` (`6`) for low-point posts (`0` disables) |
| `reddit` | 30 subs, score `7`, `200` pts / `80` comments | Subreddits, per-sub overrides, and `handmade` subs routed to `making` |
| `feeds.sites` | 54 feeds | `{ "Name": "url" }` RSS/Atom/HTML feeds (`""` disables a default) |
| `schedule.runsPerDay` / `jitterMinutes` | `5` / `10` | Crawl slots per 24h plus random `0..N` min jitter |
| `cache.file` / `cache.minutes` | `"crawl-cache.json"` / `60` | Crawl cache path and TTL (`0` disables) |
| `state` / `output` | `"items.json"` / `"public/index.html"` | State and rendered HTML paths |
| `siteUrl` | `""` | Public base URL (e.g. `"https://posyfeed.com"`) for canonical and Open Graph tags |
| `listen` | `"127.0.0.1:3847"` | HTTP bind address (`""` disables) |
| `publish` | `true` | Publish to Cloudflare Workers when `~/.config/posyfeed/cf-auth` exists |
| `chrome` / `noSandbox` | `""` / `false` | Browser path and `--no-sandbox` flag |

### AI backend examples

Remote OpenAI-compatible endpoint:

```json
{ "ai": { "baseUrl": "https://api.example.com/v1", "model": "your-model", "apiKeyEnv": "MY_API_KEY" } }
```

Local OpenAI-compatible server (no key required on `localhost`):

```json
{ "ai": { "baseUrl": "http://127.0.0.1:11434/v1", "model": "your-model" } }
```

Any stdin/stdout CLI (`{system}` is optional):

```json
{ "ai": { "command": ["my-cli", "--system", "{system}"] } }
```

## Cloudflare Workers (optional)

Save a token with **Workers Scripts: Edit** permission to upload `public/index.html` and static assets to a `posyfeed` Workers Static Assets site whenever the output changes:

```bash
mkdir -p ~/.config/posyfeed
(umask 077; printf 'Authorization: Bearer %s\n' "$TOKEN" > ~/.config/posyfeed/cf-auth)
```

If the token covers multiple accounts, put the account ID in `~/.config/posyfeed/cf-account`.
