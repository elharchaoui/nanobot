---
name: upstream-merge
description: >
  Merge upstream HKUDS/nanobot changes into this fork while preserving the custom
  Mem0 memory feature, then redeploy every instance on this machine. Use whenever the
  user asks to upgrade nanobot, pull/sync upstream, merge new upstream releases, or
  update the fork.
---

# Upstream Merge — nanobot Fork

This fork (elharchaoui/nanobot) tracks HKUDS/nanobot. Only one custom feature remains:
**Mem0 semantic memory** (write + auto-recall). Exa search is upstream-native since
v0.4 (key in `tools.web.search.apiKey`) — no fork code.

Mem0 is built to be nearly conflict-free (see CLAUDE.md "Fork Notes" for the full map):
- Self-contained, never conflict: `nanobot/agent/mem0_memory.py`,
  `nanobot/agent/tools/mem0_recall.py`, `tests/fork/`
- Small hooks in upstream files, all tagged `# fork: mem0`: `config/schema.py`,
  `agent/memory.py`, `agent/context.py`, `prompt_assembly.py`, top of `dependencies` in
  `pyproject.toml`

---

## Step 1 — Check what's new

```bash
git fetch upstream --tags
git log main..upstream/main --oneline | wc -l
git describe --tags upstream/main
```

## Step 2 — Merge upstream INTO main (never rebuild main)

> **Rule: `main` only moves forward.** Never rebuild `main` from `upstream/main` and never
> `git branch -f main`: that rewrites published history and forces a `git push --force`
> (happened 2026-12-14). Merging keeps every push a plain fast-forward.

```bash
git checkout main
git branch main-pre-sync-$(date +%Y%m%d)          # local safety backup
git merge upstream/main -m "Merge upstream $(git describe --tags upstream/main)"
```

Conflicts can only be on `# fork: mem0` lines. In a merge, "ours" = main (fork),
"theirs" = upstream. For heavy churn: `git checkout --theirs <file>`, then re-add the hook
using `git show main:<file>` (pre-merge fork version) and `grep -n "fork: mem0"` on it.

Hook checklist:
- `schema.py`: `Mem0Config`, `MemoryConfig`, `memory: MemoryConfig` on `AgentDefaults`
- `memory.py`: `from nanobot.agent.mem0_memory import Mem0Memory`;
  `MemoryStore.__init__(..., mem0_config=None)` → `self.mem0 = Mem0Memory(mem0_config, self.memory_dir)`;
  in `MemoryArchiver.archive()`: `if persist: self.store.mem0.schedule_add(source_messages)`
  (never short-circuit archiving)
- `context.py`: `ContextBuilder(..., mem0_config=None)` → `MemoryStore(workspace, mem0_config=...)`
- `prompt_assembly.py`: `build_context_builder()` passes `mem0_config=defaults.memory.mem0`
  (if upstream moves ContextBuilder construction, follow it there)
- `pyproject.toml`: `mem0ai` + `chromadb` at the top of `dependencies`

If upstream changes the runtime-context provider API (`Tool.runtime_context_provider`,
`RuntimeContextBlock`, `RequestContext.original_user_text`), adapt `mem0_recall.py`.

## Step 3 — Test (targeted only, isolated HOME)

**DANGER — always isolate HOME.** The conftest doesn't, and `Config()` defaults to the real
`~/.nanobot/workspace`; on 2026-11-09 a test run destroyed the live bot's session files.

```bash
VIRTUAL_ENV=.venv uv pip install -q -e ".[dev]"
export HOME=$(mktemp -d)
.venv/bin/python -m pytest -q tests/fork \
  tests/agent/test_memory_store.py tests/agent/test_context_builder.py \
  tests/agent/test_consolidator.py tests/agent/test_loop_consolidation_tokens.py \
  tests/agent/test_new_command_archival.py tests/tools/test_tool_loader.py \
  tests/tools/test_web_search_tool.py tests/config
```

`tests/fork` guards every hook and the mem0 deps. Don't run the full upstream suite
(570+ files, >10 min) — the user considers it overkill.

## Step 4 — Push

```bash
git push origin main      # plain push; if it needs --force, STOP — something rewrote history
```

## Step 5 — Deploy to every instance on this machine

Both gateways run the same uv tool install (`/root/.local/bin/nanobot`):

| Service | Config / data | Port |
|---|---|---|
| `nanobot.service` | `~/.nanobot` | 18790 |
| `nanobot-brainum.service` | `~/.nanobot-brainum` | 18791 |

```bash
uv tool install --reinstall /root/projects/nanobot   # mem0ai + chromadb come with it
systemctl restart nanobot nanobot-brainum
```

Check both logs (`~/.nanobot/gateway.log`, `~/.nanobot-brainum/gateway.log`): version line,
channels connected, and no `Mem0 is ENABLED in config but its packages are missing` ERROR
(appears on the first message if deps are gone). `/usr/local/bin/nanobot` is an unused old
system-pip install — ignore.

## Step 6 — Update CLAUDE.md

Bump the "Currently synced to upstream" line and note any hook that moved.
