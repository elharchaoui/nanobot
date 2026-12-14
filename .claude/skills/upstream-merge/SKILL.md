---
name: upstream-merge
description: >
  Merge upstream HKUDS/nanobot changes into this fork while preserving custom
  features (Exa search plugin, Mem0 memory). Use whenever the user asks to pull
  upstream, sync with upstream, merge new upstream releases, or update the fork.
---

# Upstream Merge — nanobot Fork

This fork (elharchaoui/nanobot) tracks HKUDS/nanobot upstream. Two custom features
must survive every merge:

| Feature | Location | Strategy |
|---|---|---|
| Exa search provider | `nanobot/agent/tools/web_exa.py` | **Plugin file** — zero conflicts, upstream never touches it |
| Mem0 ChromaDB memory | `nanobot/agent/memory.py` + `schema.py` | **Topic branch** — rebase `feat/mem0` onto new upstream |

---

## Step 0 — Check what's new upstream

```bash
git fetch upstream
git log main..upstream/main --oneline | head -30          # commits we're missing
git log main..upstream/main --oneline | grep "^.*feat"    # features only
git tag --sort=-version:refname | head -5                 # latest releases
```

---

## Step 1 — Verify topic branches exist

```bash
git branch -a | grep feat/
```

Expected: `feat/exa-search` and `feat/mem0`. If missing, rebuild them:

### Rebuild feat/exa-search (if lost)

```bash
git checkout -b feat/exa-search upstream/main
# web_exa.py is the plugin — it lives in main already, just copy it over
git checkout main -- nanobot/agent/tools/web_exa.py
git commit -m "feat(search): add Exa search provider plugin (web_exa.py)"
```

### Rebuild feat/mem0 (if lost)

Cherry-pick the Mem0 commits from main, taking only memory-related files:

```bash
git checkout -b feat/mem0 upstream/main

# Commit 1 — initial integration (skip loop.py and commands.py wiring)
git cherry-pick -n 6ef94c48
git restore --staged .
git add nanobot/agent/memory.py nanobot/config/schema.py nanobot/agent/context.py pyproject.toml
git commit -m "feat(memory): integrate Mem0 semantic memory backend"

# Commits 2–6 — single-file fixes (take whole)
git cherry-pick 0d04e537   # handle dict return from mem0.search()
git cherry-pick 9d93f0e5   # log search results
git cherry-pick 3d06ba11   # OpenRouter path
git cherry-pick 7ce486cb   # skip multimodal in mem0.add()
git cherry-pick e1f156f4   # skip multimodal in _append_history_summary

# Commit 7 — trailing assistant fix (skip skills/docs noise)
git cherry-pick -n d91ae12c
git restore --staged .
git add nanobot/agent/memory.py
git commit -m "fix(memory): strip trailing assistant messages before mem0 consolidation"

# Commit 8 — ChromaDB integration (skip telegram.py)
git cherry-pick -n 9b87939f
git restore --staged .
git add nanobot/agent/memory.py nanobot/config/schema.py nanobot/agent/context.py
git commit -m "feat(memory): add Mem0 ChromaDB integration with config schema"
```

---

## Step 2 — Merge upstream into main (never rebuild main)

> **Rule: `main` only moves forward.** Do NOT rebuild `main` from `upstream/main` +
> topic branches and do NOT `git branch -f main`. That rewrites published history and
> forces a `git push --force` to origin (what happened on 2026-12-14). Merging upstream
> *into* main keeps every push a plain fast-forward.

```bash
git checkout main
git branch main-pre-sync-$(date +%Y%m%d)        # local safety backup
git merge upstream/main -m "Merge upstream $(git describe --tags upstream/main)"
# Conflicts are limited to the fork's files (memory.py, schema.py, context.py,
# prompt_assembly.py, web_exa.py). Resolve with the checklists below.
# NOTE: in a merge, "ours" = main (fork), "theirs" = upstream.
#   Heavy churn: `git checkout --theirs <file>` then re-apply the fork additions by hand,
#   using `git show main:<file>` (pre-merge fork version) as the reference.
git push origin main                            # fast-forward, no --force needed
```

The topic branches `feat/exa-search` / `feat/mem0` are optional local references now.
If you keep them current, rebasing them is fine (they're never pushed), but `main`
must never be rebuilt from them.

### Mem0 conflict checklist (schema.py)

Re-add after taking upstream's version:
```python
class Mem0Config(Base):
    enabled: bool = False
    llm_provider: str = "openai"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    embedder_provider: str = "openai"
    embedder_model: str = "text-embedding-3-small"
    embedder_api_key: str = ""
    embedder_base_url: str = ""
    search_limit: int = 10

class MemoryConfig(Base):
    mem0: Mem0Config = Field(default_factory=Mem0Config)
```
And add `memory: MemoryConfig = Field(default_factory=MemoryConfig)` to `AgentDefaults`.

### Mem0 conflict checklist (memory.py)

Re-add after taking upstream's version:
- `mem0_config` param in `MemoryStore.__init__` + `self._mem0_config` / `self._mem0 = None`
- `_get_mem0()` lazy-init method
- `_build_mem0_config()` — builds the dict for `Memory.from_config()`; when `llm_base_url`
  contains "openrouter", set `OPENROUTER_API_KEY` env var and use `openrouter_base_url` key
- `consolidate_via_mem0()` — with trailing-assistant-message strip:
  ```python
  while chat_messages and chat_messages[-1]["role"] == "assistant":
      chat_messages.pop()
  ```
- Skip non-string (multimodal) messages when building `chat_messages`
- `schedule_mem0_consolidation()` + one call at the top of `MemoryArchiver.archive()`
  (only when `persist=True`). Never short-circuit archiving with a `"[mem0]"`
  placeholder — the archive summary is the session's context checkpoint.

Practical approach for heavy upstream churn: take upstream's file (`git checkout --theirs`
during a merge into main) and re-apply the additions by hand, using `git show main:<file>`
as the reference.

### Mem0 conflict checklist (context.py / prompt_assembly.py)

Re-add: `ContextBuilder(..., *, mem0_config=None)` → `MemoryStore(workspace, mem0_config=...)`;
`prompt_assembly.build_context_builder()` passes `mem0_config=defaults.memory.mem0`.
Since v0.5 `AgentLoop` receives a ready-made `ContextBuilder`, so on conflict in `loop.py`
take upstream's version (`git checkout --theirs` in a merge) — the fork has no loop.py changes.
(Semantic recall via `mem0.search()` is NOT wired.)

### Fork-only commits to carry forward

Nothing to do with the merge-into-main flow: the fork's docs/skills (CLAUDE.md,
`nanobot/skills/analytics`, `nanobot/skills/linkedin`, `rag_memory_design.md`, this skill)
are already on main and carry over automatically. The old `max_iterations` cap patch to
`tools/self.py` is obsolete since v0.5 (tool is read-only; default is 200).

### Deploying to all instances on this machine

Both gateways run the same uv tool install (`/root/.local/bin/nanobot`):
`nanobot.service` (~/.nanobot) and `nanobot-brainum.service` (~/.nanobot-brainum, port 18791).
After merging: `uv tool install --reinstall /root/projects/nanobot`, re-add `mem0ai`
(`uv pip install --python /root/.local/share/uv/tools/nanobot-ai/bin/python mem0ai` —
reinstall drops it), then `systemctl restart nanobot nanobot-brainum` and check both logs.

### Environment after merge

**DANGER — always run the test suite with an isolated HOME:**
`HOME=$(mktemp -d) .venv/bin/python -m pytest ...`
The repo's conftest does not isolate HOME, and `Config()` defaults its workspace to
the real `~/.nanobot/workspace`. On 2026-11-09 a full test run migrated the live
gateway's `workspace/sessions/*.jsonl` into a pytest temp dir, which pytest later
deleted — the main bot's session transcripts were lost (long-term memory survived).

Upstream adds dependencies often: `VIRTUAL_ENV=.venv uv pip install -e ".[dev]"` before
running smoke tests. Known env-only test failures (also fail on pristine upstream):
Matrix optional deps, `tests/test_update*.py` (system python lacks ensurepip).

---

## Step 3 — Smoke test

```bash
.venv/bin/python -c "from nanobot.agent.tools.web_exa import XWebSearchTool; print('Exa OK:', XWebSearchTool.name)"
.venv/bin/python -c "from nanobot.agent.memory import MemoryStore; print('Mem0 OK:', 'consolidate_via_mem0' in dir(MemoryStore))"
```

Then run only the targeted tests (isolated HOME, see below):
`tests/agent/test_memory_store.py tests/agent/test_context_builder.py tests/agent/test_consolidator.py
tests/agent/test_loop_consolidation_tokens.py tests/agent/test_new_command_archival.py
tests/tools/test_tool_loader.py tests/tools/test_web_search_tool.py tests/config`.
The full upstream suite (570+ files) is overkill for fork changes.

---

## Step 4 — Verify Exa plugin health

The Exa plugin (`web_exa.py`) should never need changes after a merge **unless**
upstream renames or refactors `web.py`. Check:

```bash
python3 -c "
from nanobot.agent.tools.web_exa import XWebSearchTool, _load_exa_api_key
from nanobot.agent.tools.web import WebSearchTool, _format_results
print('Imports OK')
print('XWebSearchTool sorts after WebSearchTool:', sorted(['WebSearchTool','XWebSearchTool'])[-1] == 'XWebSearchTool')
"
```

If `_format_results` is renamed upstream, update the import in `web_exa.py` and add
a note to CLAUDE.md.

---

## Step 5 — Update CLAUDE.md

After a successful merge, update the commit hashes in CLAUDE.md Section 2
(Mem0 cherry-pick list) if any of the base commits were re-created during rebase
with new hashes.

---

## Notes

- **Telegram duplicate fix**: obsolete since v0.2.0. Upstream rewrote streaming. Do NOT re-apply.
- **Discord filtering** and **SSE streaming**: upstreamed in v0.2.0. No action needed.
- **web_exa.py class name `XWebSearchTool`**: the X prefix is intentional — it must sort after `WebSearchTool` alphabetically so `ToolLoader` registers it last and it wins the `web_search` slot.
- Startup log: `Tool name collision: web_search from WebSearchTool overwrites existing` — this is expected and harmless.
