"""Current Google Gen AI facts for agents writing about or with Gemini.

Models only know the Gemini models and SDK shapes from their training data, so
an agent asked to design "a Next.js app on the Google GenAI SDK" recommends
retired models (gemini-2.5-pro) and the legacy generateContent API. This module
fetches Google's own, continuously updated docs and turns them into a compact
reference block that gets prepended to the system prompt whenever a task is
about Gemini / Google GenAI.

Sources (all official, served as markdown for agents):
  - llms.txt "How agents should use this documentation" (canonical SDK, API choice)
  - latest-model.md: current model IDs, prices, thinking levels, recommended picks
  - get-started.md section 2: the current first-call snippet (Python / JS / REST)

Fetched at most every 12 hours. If Google's docs are unreachable, the bundled
snapshot (genai_docs_snapshot.md, refreshed by running this module) is used, so
an outage never strips the context.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

LLMS_URL = "https://ai.google.dev/gemini-api/docs/llms.txt"
LATEST_MODELS_URL = "https://ai.google.dev/gemini-api/docs/latest-model.md.txt"
GET_STARTED_URL = "https://aistudio.google.com/docs/get-started.md"

SNAPSHOT_PATH = Path(__file__).with_name("genai_docs_snapshot.md")
CACHE_TTL_S = 12 * 60 * 60
#: Keeps the block to roughly 3-4k tokens.
MAX_CHARS = 14_000

#: Tasks that touch Gemini / Google's GenAI stack get the reference block.
_RELEVANT = re.compile(
    r"\b(gemini|genai|gen ai|google ai|ai studio|vertex ai|google-genai|@google/genai|"
    r"nano banana|imagen|veo|lyria|gemma|interactions api|generatecontent|google'?s? (llm|model))",
    re.IGNORECASE,
)

_lock = threading.Lock()
_cache: dict = {"text": None, "fetched_at": 0.0}


def is_relevant(text: str) -> bool:
    """True when the text is about Gemini or Google's GenAI SDKs."""
    return bool(text and _RELEVANT.search(text))


# ── markdown clean-up ────────────────────────────────────────────────────────

_TAG_LINE = re.compile(r"^\s*\{%.*%\}\s*$")
_INLINE_TAG = re.compile(r"\{%.*?%\}")
_AGENT_BANNER = re.compile(r"^> (## AI Agent Context|- )")


def _clean(md: str) -> str:
    """Drop Markdoc layout tags, agent banners, buttons and extra blank lines."""
    out = []
    for line in md.replace("\r\n", "\n").split("\n"):
        if _TAG_LINE.match(line) or _AGENT_BANNER.match(line):
            continue
        line = _INLINE_TAG.sub("", line).rstrip()
        # Links like [`gemini-4-carbon`](/docs/models/...) → `gemini-4-carbon`
        line = re.sub(r"\[([^\]]+)\]\((?:/|https?://)[^)]*\)", r"\1", line)
        out.append(line)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _section(md: str, start: str, stop_prefix: str = "## ") -> str:
    """The text from the heading starting with `start` to the next heading of that level."""
    lines = md.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        if line.startswith(start):
            for j in range(i + 1, len(lines)):
                if lines[j].startswith(stop_prefix):
                    return "\n".join(lines[i:j])
            return "\n".join(lines[i:])
    return ""


_FENCE = re.compile(r"^\s*```(\w*)")


def _drop_code_blocks(md: str, keep: tuple) -> str:
    """Remove fenced code blocks whose language isn't in `keep`."""
    out, skipping, in_block = [], False, False
    for line in md.split("\n"):
        fence = _FENCE.match(line)
        if fence:
            if not in_block:
                in_block, skipping = True, fence.group(1) not in keep
            else:
                in_block = False
                if not skipping:
                    out.append(line)
                skipping = False
                continue
        if not skipping:
            out.append(line)
    text = "\n".join(out)
    text = re.sub(r"\n\s*\*\*Response:\*\*\s*\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def _drop_sections(md: str, headings: tuple) -> str:
    """Remove `## ` sections whose heading starts with any of `headings`."""
    lines = md.split("\n")
    out, skipping = [], False
    for line in lines:
        if line.startswith("## "):
            skipping = line[3:].strip().startswith(headings)
        if not skipping:
            out.append(line)
    return "\n".join(out)


# ── fetch & build ────────────────────────────────────────────────────────────

def build_reference(client: Optional[httpx.Client] = None) -> str:
    """Fetch the official pages and assemble the reference. Raises on failure."""
    own = client is None
    client = client or httpx.Client(timeout=20.0, follow_redirects=True)
    try:
        get = lambda url: client.get(url).raise_for_status().text  # noqa: E731
        guidance = _section(get(LLMS_URL), "## How agents should use")
        guidance = "\n".join(
            line for line in guidance.split("\n")
            if not line.startswith(("- **Markdown Pages", "- **Page Versions"))
        )
        models = _clean(get(LATEST_MODELS_URL))
        models = _drop_sections(models, (
            "What's new guides", "Set up your coding agent", "What's next", "Quickstart",
        ))
        first_call = _clean(_section(get(GET_STARTED_URL), "## 2. "))
        first_call = _drop_code_blocks(first_call, keep=("python", "javascript"))
        # Keep install + first call; drop the heading and the closing links prose.
        first_call = first_call.split("When using REST")[0].split("While the SDKs expose")[0]
        first_call = first_call.split("\n", 1)[-1].strip()
        # The pip/npm blocks were dropped above (the guidance names the packages).
        first_call = "\n".join(l for l in first_call.split("\n") if l.strip() != "Install the SDK:")
    finally:
        if own:
            client.close()

    if "gemini-" not in models:
        raise ValueError("latest-model page did not contain model IDs")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    text = "\n\n".join(part for part in [
        f"# Google Gen AI reference (official docs, fetched {stamp})",
        _clean(guidance),
        models,
        "## Current SDK call shape (Interactions API)\n\n" + first_call if first_call else "",
    ] if part)
    return text[:MAX_CHARS]


def get_reference() -> str:
    """The reference text: cached, refreshed every 12h, snapshot on failure."""
    with _lock:
        if _cache["text"] and time.time() - _cache["fetched_at"] < CACHE_TTL_S:
            return _cache["text"]
    try:
        text = build_reference()
    except Exception as exc:
        logger.warning("Gemini docs fetch failed, using bundled snapshot: %s", exc)
        try:
            text = SNAPSHOT_PATH.read_text(encoding="utf-8")
        except OSError:
            text = ""
    with _lock:
        _cache.update(text=text, fetched_at=time.time())
    return text


def docs_block() -> str:
    """System-prompt block that overrides stale training data. Empty if unavailable."""
    ref = get_reference()
    if not ref:
        return ""
    return (
        "CURRENT GOOGLE GEN AI FACTS — this is from Google's live documentation and "
        "is more recent than your training data. Whenever you name Gemini models, SDK "
        "packages or API calls, use what is listed here: prefer the models it "
        "recommends, never recommend models or packages it calls deprecated or legacy, "
        "and write SDK code in the call shape it shows.\n\n"
        f"{ref}\n\n"
        "END OF GOOGLE GEN AI FACTS"
    )


def docs_block_for(text: str) -> str:
    """`docs_block()` when `text` is about Gemini / GenAI, else ""."""
    return docs_block() if is_relevant(text) else ""


# ── per-run topic ─────────────────────────────────────────────────────────────
# An entry point (a task, a multi-team goal, a Scout/Plan/Build request) sets the
# run's topic once; every model call underneath then gets the docs when the
# topic is about Gemini, even when its own sub-prompt never says "Gemini".
# ContextVars follow asyncio tasks and asyncio.to_thread, not plain thread
# pools, so MegaAgenticSystem keeps its own flag instead.

_topic: ContextVar[str] = ContextVar("genai_docs_topic", default="")


def set_topic(text: str) -> Token:
    """Mark the current run's subject; pair with `reset_topic(token)`."""
    return _topic.set(text or "")


def reset_topic(token: Token) -> None:
    _topic.reset(token)


def with_genai_docs(system: Optional[str], *texts: str) -> Optional[str]:
    """Prepend the docs block to `system` when the run's topic or any of `texts`
    is about Gemini / GenAI; otherwise return `system` unchanged."""
    if not (is_relevant(_topic.get()) or any(is_relevant(t) for t in texts if t)):
        return system
    block = docs_block()
    if not block:
        return system
    return f"{block}\n\n{system}" if system else block


if __name__ == "__main__":
    # Refresh the bundled fallback: `uv run python genai_docs.py`
    ref = build_reference()
    SNAPSHOT_PATH.write_text(ref, encoding="utf-8")
    print(f"Wrote {SNAPSHOT_PATH.name}: {len(ref):,} chars")
