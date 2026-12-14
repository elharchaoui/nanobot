# Nanobot Deployment Guide

## Running as a systemd Service (Auto-start on boot)

### 1. Create the service file

```bash
sudo nano /etc/systemd/system/nanobot.service
```

Paste the following:

```ini
[Unit]
Description=Nanobot AI Gateway
After=network.target

[Service]
Type=simple
User=root
ExecStart=/root/.local/bin/nanobot gateway
Restart=on-failure
RestartSec=5
StandardOutput=append:/root/.nanobot/gateway.log
StandardError=append:/root/.nanobot/gateway.log

[Install]
WantedBy=multi-user.target
```

### 2. Enable and start the service

```bash
sudo systemctl daemon-reload
sudo systemctl enable nanobot      # auto-start on boot
sudo systemctl start nanobot       # start now
```

---

## Start / Stop / Restart

| Action | Command |
|--------|---------|
| Start | `sudo systemctl start nanobot` |
| Stop | `sudo systemctl stop nanobot` |
| Restart | `sudo systemctl restart nanobot` |
| Enable on boot | `sudo systemctl enable nanobot` |
| Disable on boot | `sudo systemctl disable nanobot` |

---

## View Logs

### Live logs (real-time)
```bash
tail -f /root/.nanobot/gateway.log
```

### Via systemd (last 100 lines + live)
```bash
journalctl -u nanobot -n 100 -f
```

### Check service status
```bash
sudo systemctl status nanobot
```

---

## Deploying Code Changes

> The service runs the **installed** binary (`/root/.local/bin/nanobot`), not the project source.
> Editing files under `/root/projects/nanobot` has **no effect** until you reinstall.

### After editing source code

```bash
uv tool install --reinstall /root/projects/nanobot
sudo systemctl restart nanobot
```

Both instances (`nanobot` and `nanobot-brainum`) use this same install:
`sudo systemctl restart nanobot nanobot-brainum`.

`mem0ai` and `chromadb` are core dependencies of this fork, so `--reinstall` keeps them.

### After editing config only (`~/.nanobot/config.json`)

No reinstall needed — just restart:

```bash
sudo systemctl restart nanobot
```

---

## Optional Dependencies

### Mem0 memory backend

Mem0 adds semantic memory: facts are extracted from archived conversations, and the most relevant ones are attached to each new user message (plus a `memory_search` tool).

**Install:** nothing extra; `mem0ai` and `chromadb` are core dependencies of this fork.

**Enable in `~/.nanobot/config.json`:**
```json
"memory": {
  "mem0": {
    "enabled": true,
    "llmProvider": "openai",
    "llmModel": "meta-llama/llama-3.1-8b-instruct",
    "llmApiKey": "sk-or-...",
    "llmBaseUrl": "https://openrouter.ai/api/v1",
    "embedderProvider": "openai",
    "embedderModel": "openai/text-embedding-3-small",
    "embedderApiKey": "sk-or-...",
    "embedderBaseUrl": "https://openrouter.ai/api/v1",
    "searchLimit": 10
  }
}
```

Both API keys can be the same OpenRouter key. **Important:** the `llmModel` must support structured JSON output — `openai/gpt-4o-mini` is recommended. Smaller models (e.g. llama-3.1-8b) silently fail fact extraction.

On first start you should see in the logs:
```
Mem0 initialized (chroma at ~/.nanobot/workspace/memory/chroma)
```

Memory is stored locally under `~/.nanobot/workspace/memory/chroma/`. No data leaves your machine except the LLM/embedding API calls.

---

## Notes

- Config file: `~/.nanobot/config.json`
- Log file: `~/.nanobot/gateway.log`
- Mem0 vector store: `~/.nanobot/workspace/memory/chroma/`
