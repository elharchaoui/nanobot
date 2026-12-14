"""Mem0 semantic memory (fork-only).

Everything mem0-specific lives in this file so upstream merges never conflict
with it. Upstream code only carries two tiny hooks (see CLAUDE.md "Fork Notes"):

* ``MemoryStore.__init__`` builds ``self.mem0 = Mem0Memory(mem0_config, memory_dir)``
* ``MemoryArchiver.archive()`` calls ``self.store.mem0.schedule_add(messages)``

Recall happens in ``nanobot/agent/tools/mem0_recall.py`` (an auto-discovered tool
plugin), which looks up the active instance via :func:`for_workspace`.

Write path: archived conversation chunks -> ``Memory.add`` (fact extraction).
Read path:  each user turn -> ``Memory.search`` -> facts appended as runtime context.
"""

from __future__ import annotations

import asyncio
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

if TYPE_CHECKING:
    from nanobot.config.schema import Mem0Config

MEM0_USER = "owner"

# mem0 ships PostHog usage telemetry enabled by default; keep conversations local.
os.environ.setdefault("MEM0_TELEMETRY", "False")

_ACTIVE: dict[Path, Mem0Memory] = {}


def _key(workspace: Path | str) -> Path:
    return Path(workspace).expanduser().resolve()


def for_workspace(workspace: Path | str) -> Mem0Memory | None:
    """Return the enabled Mem0 instance registered for *workspace*, if any."""
    return _ACTIVE.get(_key(workspace))


def _results(raw: Any) -> list[dict[str, Any]]:
    """Normalize mem0's return shape (dict with "results" in 1.x/2.x, list in 0.x)."""
    items = raw.get("results", []) if isinstance(raw, dict) else raw
    return [item for item in (items or []) if isinstance(item, dict) and item.get("memory")]


class Mem0Memory:
    """Lazy mem0 client bound to one workspace's ``memory/chroma`` store."""

    def __init__(self, config: Mem0Config | None, memory_dir: Path) -> None:
        self.config = config
        self.memory_dir = memory_dir
        self._client: Any = None
        self._failed = False
        self._init_lock = threading.Lock()
        self._tasks: set[asyncio.Task[bool]] = set()
        if self.enabled:
            _ACTIVE[_key(memory_dir.parent)] = self

    @property
    def enabled(self) -> bool:
        return bool(self.config and self.config.enabled)

    @property
    def search_limit(self) -> int:
        return max(1, int(getattr(self.config, "search_limit", 10) or 10))

    # -- client ---------------------------------------------------------------

    def warm_up(self) -> None:
        """Initialize the client in a background thread so the first turn's recall is fast."""
        if self.enabled and self._client is None and not self._failed:
            threading.Thread(target=self.client, name="mem0-warmup", daemon=True).start()

    def client(self) -> Any:
        """Return the mem0 client, initializing it on first use (None if unavailable)."""
        if self._client is not None or self._failed or not self.enabled:
            return self._client
        with self._init_lock:
            if self._client is None and not self._failed:
                self._init_client()
        return self._client

    def _init_client(self) -> None:
        try:
            from mem0 import Memory  # type: ignore[import]

            self._client = Memory.from_config(self.build_config())
            logger.info("Mem0 initialized (chroma at {})", self.memory_dir / "chroma")
        except ImportError as exc:
            self._failed = True
            logger.error(
                "Mem0 is ENABLED in config but its packages are missing ({}). "
                "Memory extraction and recall are OFF. Fix: "
                "uv tool install --reinstall /root/projects/nanobot",
                exc,
            )
        except Exception:
            self._failed = True
            logger.exception("Mem0 initialization failed; memory extraction and recall are OFF")

    def build_config(self) -> dict[str, Any]:
        c = self.config
        assert c is not None
        cfg: dict[str, Any] = {
            "vector_store": {
                "provider": "chroma",
                "config": {"collection_name": "nanobot", "path": str(self.memory_dir / "chroma")},
            },
            "llm": {"provider": c.llm_provider, "config": {"model": c.llm_model or "gpt-4o-mini"}},
            "embedder": {"provider": c.embedder_provider, "config": {"model": c.embedder_model}},
        }
        if c.llm_api_key:
            cfg["llm"]["config"]["api_key"] = c.llm_api_key
        if c.llm_base_url:
            # mem0's provider config classes key the override as e.g. "openai_base_url".
            cfg["llm"]["config"][f"{c.llm_provider}_base_url"] = c.llm_base_url
        if c.embedder_api_key:
            cfg["embedder"]["config"]["api_key"] = c.embedder_api_key
        if c.embedder_base_url:
            cfg["embedder"]["config"][f"{c.embedder_provider}_base_url"] = c.embedder_base_url
        return cfg

    # -- write path -----------------------------------------------------------

    @staticmethod
    def chat_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
        """Plain-text user/assistant turns, ending on a user message (provider requirement)."""
        chat = [
            {"role": m["role"], "content": m["content"]}
            for m in messages
            if isinstance(m.get("content"), str)
            and m["content"]
            and m.get("role") in ("user", "assistant")
        ]
        while chat and chat[-1]["role"] == "assistant":
            chat.pop()
        return chat

    async def add(self, messages: list[dict[str, Any]]) -> bool:
        """Extract facts from *messages* into the vector store. Returns True on success."""
        client = self.client()
        if not client:
            return False
        chat = self.chat_messages(messages)
        if not chat:
            return True
        try:
            await asyncio.to_thread(client.add, chat, user_id=MEM0_USER)
        except Exception:
            logger.exception("Mem0 add failed")
            return False
        logger.info("Mem0: extracted facts from {} messages", len(chat))
        return True

    def schedule_add(self, messages: list[dict[str, Any]]) -> None:
        """Run fact extraction in the background; never blocks or replaces archiving."""
        if not self.enabled:
            return
        try:
            task = asyncio.get_running_loop().create_task(self.add([dict(m) for m in messages]))
        except RuntimeError:
            return
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # -- read path ------------------------------------------------------------

    async def search(self, query: str, limit: int | None = None) -> list[dict[str, Any]]:
        """Return the most relevant stored facts for *query* (empty on any failure)."""
        client = self.client()
        query = (query or "").strip()
        if not client or not query:
            return []
        top_k = limit or self.search_limit
        try:
            raw = await asyncio.to_thread(
                client.search, query, filters={"user_id": MEM0_USER}, top_k=top_k,
            )
        except TypeError:
            # mem0 < 1.0 took user_id/limit keywords instead of filters/top_k.
            raw = await asyncio.to_thread(client.search, query, user_id=MEM0_USER, limit=top_k)
        except Exception:
            logger.exception("Mem0 search failed")
            return []
        return _results(raw)[:top_k]
