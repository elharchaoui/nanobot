# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

nanobot is a lightweight, open-source AI agent framework written in Python with a React/TypeScript WebUI. It centers around a small agent loop that receives messages from chat channels, invokes an LLM provider, executes tools, and manages session memory.

## Development Commands

```bash
# Python: run single test / lint
pytest tests/test_openai_api.py::test_function -v
ruff check nanobot/

# WebUI: dev server (proxies API/WS to gateway :8765), build, test
# Build outputs to ../nanobot/web/dist (bundled into the Python wheel)
cd webui && bun run dev      # or NANOBOT_API_URL=... bun run dev
cd webui && bun run build
cd webui && bun run test

# Gateway
nanobot gateway
```

## High-Level Architecture

### Core Data Flow

Messages flow through an async `MessageBus` (`nanobot/bus/queue.py`) that decouples chat channels from the agent core:

1. **Channels** (`nanobot/channels/`) receive messages from external platforms and publish `InboundMessage` events to the bus.
2. **`AgentLoop`** (`nanobot/agent/loop.py`) consumes inbound messages, builds context, and coordinates the turn.
3. **`AgentRunner`** (`nanobot/agent/runner.py`) handles the actual LLM conversation loop: send messages to the provider, receive tool calls, execute tools, and stream responses.
4. Responses are published as `OutboundMessage` events back to the appropriate channel.

### Key Subsystems

- **Agent Loop** (`nanobot/agent/loop.py`, `runner.py`): The core processing engine. `AgentLoop` manages session keys, hooks, and context building. `AgentRunner` executes the multi-turn LLM conversation with tool execution.
- **LLM Providers** (`nanobot/providers/`): Provider implementations (Anthropic, OpenAI-compatible, OpenAI Responses API, Azure, Bedrock, GitHub Copilot, OpenAI Codex, etc.) built on a common base (`base.py`). Includes image generation (`image_generation.py`) and audio transcription (`transcription.py`). `factory.py` and `registry.py` handle instantiation and model discovery.
- **Channels** (`nanobot/channels/`): Platform integrations (Telegram, Discord, Slack, Feishu, Matrix, WhatsApp, QQ, WeChat, WeCom, DingTalk, Email, MoChat, MS Teams, WebSocket). `manager.py` discovers and coordinates them. Channels are auto-discovered via `pkgutil` scan + entry-point plugins.
- **Tools** (`nanobot/agent/tools/`): Agent capabilities exposed to the LLM: filesystem (read/write/edit/list), shell execution (with sandbox backends), web search/fetch, MCP servers, cron, notebook editing, subagent spawning, long-running tasks / sustained goals (`long_task.py`), image generation, and self-modification. Tools are auto-discovered via `pkgutil` scan + entry-point plugins.
- **Memory** (`nanobot/agent/memory.py`): Session history persistence with Dream two-phase memory consolidation. Uses atomic writes with fsync for durability.
- **Session Management** (`nanobot/session/`): Per-session history, context compaction, TTL-based auto-compaction (`manager.py`), and sustained goal state tracking (`goal_state.py`).
- **Config** (`nanobot/config/schema.py`, `loader.py`): Pydantic-based configuration loaded from `~/.nanobot/config.json`. Supports camelCase aliases for JSON compatibility.
- **Bridge** (`bridge/`): TypeScript services (e.g. WhatsApp bridge) bundled into the wheel via `pyproject.toml` `force-include`.
- **WebUI** (`webui/`): Vite-based React SPA that talks to the gateway over a WebSocket multiplex protocol. The dev server proxies `/api`, `/webui`, `/auth`, and WebSocket traffic to the gateway.
- **API Server** (`nanobot/api/server.py`): OpenAI-compatible HTTP API (`/v1/chat/completions`, `/v1/models`) for programmatic access.
- **Command Router** (`nanobot/command/`): Slash command routing and built-in command handlers.
- **Heartbeat** (`nanobot/heartbeat/`): Periodic agent wake-up service for scheduled task checking.
- **Pairing** (`nanobot/pairing/`): DM sender approval store with persistent pairing codes per channel.
- **Skills** (`nanobot/skills/`): Built-in skill definitions (long-goal, cron, github, image-generation, etc.) loaded into agent context.
- **Security** (`nanobot/security/`): PTH file guard and other security measures activated at CLI entry.

### Entry Points

- **CLI**: `nanobot/cli/commands.py`
- **Python SDK**: `nanobot/nanobot.py`

## Project-Specific Notes

- Architecture constraints: [`.agent/design.md`](.agent/design.md)
- Security boundaries: [`.agent/security.md`](.agent/security.md)
- Common gotchas: [`.agent/gotchas.md`](.agent/gotchas.md)

## Branching Strategy

See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for the full two-branch model (`main` vs `nightly`) and PR guidelines.

## Code Style

- Python 3.11+, asyncio throughout.
- Line length: 100.
- Linting: `ruff` with rules E, F, I, N, W (E501 ignored).
- pytest with `asyncio_mode = "auto"`.

## Common File Locations

- Config schema: `nanobot/config/schema.py`
- Provider base / new provider template: `nanobot/providers/base.py`
- Channel base / new channel template: `nanobot/channels/base.py`
- Tool registry: `nanobot/agent/tools/registry.py`
- WebUI dev proxy config: `webui/vite.config.ts`
- Tests mirror the `nanobot/` package structure.

---

# Fork Notes — Custom Modifications (Preserve After Upstream Merges)

This is a fork of upstream nanobot (`elharchaoui/nanobot`, tracking `HKUDS/nanobot`).
Currently synced to upstream `v0.5.1` (`2e1abce9f`, 2026-12-14). One local feature (mem0)
must survive every upstream merge; it is built to be almost conflict-free.

### Merge strategy

`main` only moves forward: upstream is **merged into** `main`, never rebuilt from
scratch, so pushes to origin are always fast-forward (no `--force`). To merge upstream:

1. `git fetch upstream`
2. `git checkout main && git merge upstream/main` — conflicts can only touch the few
   `# fork: mem0` hook lines listed below
3. Run `HOME=$(mktemp -d) .venv/bin/python -m pytest tests/fork -q` (guards every hook)
4. `git push origin main` (plain push)

Use the `/upstream-merge` skill (`.claude/skills/upstream-merge/SKILL.md`) to
drive this process.

---

### 1. Exa Search — now upstream-native, no fork code

Upstream `web.py` supports `provider: "exa"` natively. The key lives in
`tools.web.search.apiKey` in each instance's config (moved there from the old
`exaApiKey` field on 2026-12-14; the `web_exa.py` shim was deleted).

---

### 2. Mem0 Semantic Memory (write + recall)

**Self-contained files (upstream never touches them — zero conflicts):**
- `nanobot/agent/mem0_memory.py` — `Mem0Memory`: lazy client, config build, `add()` /
  `schedule_add()` (fact extraction), `search()` (mem0 2.x `filters={"user_id": "owner"}`),
  per-workspace registry `for_workspace()`. Disables mem0 PostHog telemetry.
- `nanobot/agent/tools/mem0_recall.py` — auto-discovered tool plugin:
  - `runtime_context_provider()` → every user turn, searches mem0 with the message and
    appends the top facts (score ≥ 0.45, max 5, 4 s timeout; client warmed up at gateway start) as a runtime-context block
    on the user message (system prompt untouched → prompt cache unaffected).
  - `memory_search` tool for explicit lookups. Registered only when mem0 is enabled.
- `tests/fork/test_mem0_fork.py` — fails if any hook below is lost or deps are missing.

**Hooks in upstream files (all tagged `# fork: mem0`):**
- `nanobot/config/schema.py`: `Mem0Config`, `MemoryConfig`, `AgentDefaults.memory`
- `nanobot/agent/memory.py`: import `Mem0Memory`; `MemoryStore.__init__(..., mem0_config=None)`
  sets `self.mem0 = Mem0Memory(mem0_config, self.memory_dir)`; `MemoryArchiver.archive()` calls
  `self.store.mem0.schedule_add(source_messages)` when `persist=True` (never short-circuit
  archiving — the archive summary is the session checkpoint)
- `nanobot/agent/context.py`: `ContextBuilder(..., mem0_config=None)` → `MemoryStore`
- `nanobot/prompt_assembly.py`: `build_context_builder()` passes `defaults.memory.mem0`
- `pyproject.toml`: `mem0ai` + `chromadb` at the **top** of `dependencies` (so a plain
  `uv tool install --reinstall` always brings them back)

If mem0 is enabled but its packages are missing, the first message logs an **ERROR**
(`Mem0 is ENABLED in config but its packages are missing`), not a quiet warning.

---

### 3. Telegram Duplicate Message Fix — OBSOLETE, do not re-apply

Upstream rewrote the Telegram streaming system some time ago. The
`send_message_draft()` draft-simulation fix no longer applies to the current
codebase.

---

### Verification

```bash
HOME=$(mktemp -d) .venv/bin/python -m pytest tests/fork -q
```

### Active Config

- **Main LLM model**: `deepseek/deepseek-v4-flash-0731` (via OpenRouter) — set in `~/.nanobot/config.json`
- **Search provider**: `exa` (upstream-native), key in `tools.web.search.apiKey`
- **Memory**: mem0 enabled (write + auto-recall), using `openai/gpt-4o-mini` + `text-embedding-3-small` via OpenRouter
