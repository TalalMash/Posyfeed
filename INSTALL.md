# Deployment

Requires **Python 3.10+** (stdlib only), an **OpenAI-compatible API** (or any stdin/stdout CLI via `ai.command`), and
**Chromium** (≥ 1 GB RAM; only needed if scraping Reddit). Home hosting is advised due to datacenter IP blocks on Reddit
and several news sites.

## Debian / Raspberry Pi

```bash
sudo apt update && sudo apt install -y python3 chromium git

git clone <repo-url> ~/posyfeed
cd ~/posyfeed
printf '{\n  "ai": { "model": "your-model-id" }\n}\n' > config.json
OPENAI_API_KEY=sk-... python3 posyfeed.py once
```

Optional `~/posyfeed/config.json` for LAN access and custom endpoint:

```json
{
  "listen": "0.0.0.0:3847",
  "ai": { "baseUrl": "https://api.openai.com/v1", "model": "your-model-id" }
}
```

### systemd user service

`~/.config/systemd/user/posyfeed.service`:

```ini
[Unit]
Description=Posyfeed
After=network-online.target

[Service]
WorkingDirectory=%h/posyfeed
ExecStart=/usr/bin/python3 %h/posyfeed/posyfeed.py daemon
Environment=OPENAI_API_KEY=sk-...
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now posyfeed
loginctl enable-linger "$USER"
```

## Android / Termux

Install **Termux** and **Termux:Boot** from F-Droid, disable battery optimization for both, and open Termux:Boot once.

```sh
pkg update && pkg upgrade
pkg install x11-repo tur-repo
pkg install python chromium openssh
mkdir -p ~/posyfeed ~/logs ~/.termux/boot
printf '{\n  "noSandbox": true,\n  "listen": "0.0.0.0:3847",\n  "ai": { "model": "your-model-id", "apiKey": "sk-..." }\n}\n' > ~/posyfeed/config.json
```

Create `~/.termux/boot/start-posyfeed`:

```sh
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/posyfeed && exec python3 posyfeed.py >> ~/logs/posyfeed.log 2>&1
```

Copy files from your machine and start it:

```sh
scp -P 8022 posyfeed.py defaults.json template.html status.html worker.js USER@BOX:posyfeed/
ssh -p 8022 USER@BOX 'chmod +x ~/.termux/boot/start-posyfeed && nohup setsid ~/.termux/boot/start-posyfeed >/dev/null 2>&1 </dev/null &'
```

## Backup & Migration

State lives in `~/posyfeed/items.json` (plus optional `config.json`, `status.json`, `crawl-cache.json`, and
`~/.config/posyfeed/`). Stop the daemon before archiving or restoring. If restoring `cf-auth` onto an account that
already has a `posyfeed` Worker without `cf-uploaded`, run `touch ~/.config/posyfeed/cf-uploaded`.
