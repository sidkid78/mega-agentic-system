from google import genai
from google.genai import types
import os
import threading
from contextvars import ContextVar
from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple
import json

def create_client() -> genai.Client:
    return genai.Client(api_key=os.environ.get('GEMINI_API_KEY'))

DEFAULT_MODEL = "gemini-4-hydrogen"
COMPLEX_MODEL = "gemini-4-carbon"     # most intelligent, long-horizon agentic work ($2/$10)
FRONTIER_MODEL = "gemini-4-neon"      # frontier-level, fast end-to-end ($3/$15)
LITE_MODEL = "gemini-3.5-flash-lite"
DECISION_MODEL = "gemini-decision-1"  # Decisions API: calibrated yes/no, choice, rubric scores
EMBEDDING_MODEL = "gemini-embedding-001"

# ============================================================================
# TOKEN USAGE TRACKING
# ============================================================================
# A single, thread-safe accumulator plus drop-in wrappers around
# `interactions.create` and `generate_content`. Route calls through
# `gemini_interact()` or `gemini_generate()` and every request's token usage is
# captured automatically, attributed to a label (feature name or task id) via
# a contextvar so callers don't have to thread it through manually.

# Attribution label for the current context (set per-task / per-request).
_usage_label: ContextVar[str] = ContextVar("_usage_label", default="uncategorized")


def set_usage_label(label: str):
    """Set the token-attribution label for gemini_interact()/gemini_generate() calls.

    Returns the contextvars Token so callers may reset it if desired.
    """
    return _usage_label.set(label or "uncategorized")


def extract_usage(response: Any) -> Tuple[int, int, int, int, int]:
    """Pull (prompt, output, thoughts, cached, total) token counts from a response.

    Supports both Interactions API objects (`response.usage` with
    `total_input_tokens`, `total_output_tokens`, `total_thought_tokens`,
    `total_cached_tokens`, `total_tokens`) and legacy `GenerateContentResponse`
    objects (`response.usage_metadata`).
    """
    usage = getattr(response, "usage", None)
    if usage is not None:
        prompt = (
            getattr(usage, "total_input_tokens", 0)
            or getattr(usage, "initial_input_tokens", 0)
            or 0
        )
        output = getattr(usage, "total_output_tokens", 0) or 0
        thoughts = getattr(usage, "total_thought_tokens", 0) or 0
        cached = getattr(usage, "total_cached_tokens", 0) or 0
        total = getattr(usage, "total_tokens", 0) or 0
        if not total:
            total = prompt + output + thoughts
        return (prompt, output, thoughts, cached, total)

    um = getattr(response, "usage_metadata", None)
    if not um:
        return (0, 0, 0, 0, 0)
    prompt = getattr(um, "prompt_token_count", 0) or 0
    output = getattr(um, "candidates_token_count", 0) or 0
    thoughts = getattr(um, "thoughts_token_count", 0) or 0
    cached = getattr(um, "cached_content_token_count", 0) or 0
    total = getattr(um, "total_token_count", 0) or 0
    if not total:
        total = prompt + output + thoughts
    return (prompt, output, thoughts, cached, total)


@dataclass
class _UsageBucket:
    calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    thoughts_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0

    def add(self, prompt: int, output: int, thoughts: int, cached: int, total: int) -> None:
        self.calls += 1
        self.prompt_tokens += prompt
        self.output_tokens += output
        self.thoughts_tokens += thoughts
        self.cached_tokens += cached
        self.total_tokens += total

    def to_dict(self) -> Dict[str, int]:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "output_tokens": self.output_tokens,
            "thoughts_tokens": self.thoughts_tokens,
            "cached_tokens": self.cached_tokens,
            "total_tokens": self.total_tokens,
        }


class TokenUsageTracker:
    """Thread-safe accumulator of Gemini token usage, broken down by model and label."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._total = _UsageBucket()
        self._by_model: Dict[str, _UsageBucket] = {}
        self._by_label: Dict[str, _UsageBucket] = {}

    def record(self, model: str, response: Any, label: Optional[str] = None) -> Dict[str, int]:
        """Record one response's usage. Returns this call's {prompt,output,total} tokens."""
        prompt, output, thoughts, cached, total = extract_usage(response)
        label = label or _usage_label.get()
        with self._lock:
            self._total.add(prompt, output, thoughts, cached, total)
            self._by_model.setdefault(model, _UsageBucket()).add(prompt, output, thoughts, cached, total)
            self._by_label.setdefault(label, _UsageBucket()).add(prompt, output, thoughts, cached, total)
        return {"prompt_tokens": prompt, "output_tokens": output, "total_tokens": total}

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "total": self._total.to_dict(),
                "by_model": {k: v.to_dict() for k, v in self._by_model.items()},
                "by_label": {k: v.to_dict() for k, v in self._by_label.items()},
            }

    def reset(self) -> None:
        with self._lock:
            self._total = _UsageBucket()
            self._by_model = {}
            self._by_label = {}


# Module-level singleton — import this everywhere usage should be aggregated.
usage_tracker = TokenUsageTracker()


def gemini_generate(
    client: genai.Client,
    model: str,
    contents: Any,
    config: Any = None,
    *,
    label: Optional[str] = None,
):
    """Drop-in wrapper around client.models.generate_content that records token usage.

    Usage tracking never raises into the caller — a failure to record is swallowed.
    """
    response = client.models.generate_content(model=model, contents=contents, config=config)
    try:
        usage_tracker.record(model, response, label=label)
    except Exception:
        pass
    return response


def gemini_interact(
    client: genai.Client,
    *,
    label: Optional[str] = None,
    **kwargs: Any,
) -> Any:
    """Wrapper around client.interactions.create that records token usage.

    For streaming calls (`stream=True`), the caller should record usage from the
    terminal `interaction.completed` SSE event if needed.
    """
    interaction = client.interactions.create(**kwargs)
    if not kwargs.get("stream"):
        model_name = str(kwargs.get("model") or kwargs.get("agent") or "unknown")
        try:
            usage_tracker.record(model_name, interaction, label=label)
        except Exception:
            pass
    return interaction


DECISIONS_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"


def gemini_decide(
    client: genai.Client,
    input: Any,
    questions: Dict[str, Any],
    *,
    model: str = DECISION_MODEL,
    label: Optional[str] = None,
    timeout: float = 60.0,
) -> Dict[str, Any]:
    """Run a Decisions API request and return its `answers` dict.

    The Decisions API (gemini-decision-1) returns calibrated yes/no ("noul"),
    choice and score answers with zero output tokens. google-genai only gained
    `client.decisions` in 3.x, so this calls the REST endpoint directly with the
    client's own key. Raises on HTTP or API errors so callers can fall back.
    """
    import httpx

    api_key = getattr(getattr(client, "_api_client", None), "api_key", None)
    if not api_key:
        raise RuntimeError("Decisions API needs a Gemini API key on the client")
    resp = httpx.post(
        DECISIONS_URL,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json={"model": model, "input": input, "questions": questions},
        timeout=timeout,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Decisions API {resp.status_code}: {resp.text[:300]}")
    body = resp.json()

    # Zero output tokens; record the input side so cost tracking stays complete.
    usage = body.get("usage") or {}
    try:
        from types import SimpleNamespace
        usage_tracker.record(model, SimpleNamespace(usage=SimpleNamespace(
            total_input_tokens=usage.get("total_input_tokens", 0),
            total_output_tokens=0,
            total_tokens=usage.get("total_tokens", usage.get("total_input_tokens", 0)),
        )), label=label)
    except Exception:
        pass
    return body.get("answers") or {}


def extract_interaction_text(interaction: Any) -> str:
    """Extract concatenated model text output from an Interactions API response."""
    output_text = getattr(interaction, "output_text", None)
    if isinstance(output_text, str) and output_text:
        return output_text

    parts: list[str] = []
    for step in getattr(interaction, "steps", None) or []:
        step_type = getattr(step, "type", None) or (step.get("type") if isinstance(step, dict) else None)
        if step_type != "model_output":
            continue
        content = getattr(step, "content", None) or (step.get("content") if isinstance(step, dict) else None) or []
        for block in content:
            b_type = getattr(block, "type", None) or (block.get("type") if isinstance(block, dict) else None)
            if b_type == "text":
                text = getattr(block, "text", None) if not isinstance(block, dict) else block.get("text")
                if text:
                    parts.append(text)
    return "".join(parts)


def extract_interaction_grounding(interaction: Any) -> Tuple[list[str], list[dict[str, str]]]:
    """Extract (search_queries, citation_sources) from an Interactions response."""
    search_queries: list[str] = []
    seen_queries: set[str] = set()
    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for step in getattr(interaction, "steps", None) or []:
        step_type = getattr(step, "type", None) or (step.get("type") if isinstance(step, dict) else None)
        if step_type == "google_search_call":
            args = getattr(step, "arguments", None) if not isinstance(step, dict) else step.get("arguments")
            queries = (getattr(args, "queries", None) if not isinstance(args, dict) else args.get("queries")) or []
            for q in queries:
                if q and q not in seen_queries:
                    seen_queries.add(q)
                    search_queries.append(q)
        elif step_type == "model_output":
            content = getattr(step, "content", None) or (step.get("content") if isinstance(step, dict) else None) or []
            for block in content:
                annotations = (
                    getattr(block, "annotations", None)
                    if not isinstance(block, dict)
                    else block.get("annotations")
                ) or []
                for ann in annotations:
                    ann_type = getattr(ann, "type", None) or (ann.get("type") if isinstance(ann, dict) else None)
                    if ann_type == "url_citation":
                        url = (getattr(ann, "url", None) if not isinstance(ann, dict) else ann.get("url")) or ""
                        title = (getattr(ann, "title", None) if not isinstance(ann, dict) else ann.get("title")) or ""
                        if url and url not in seen_urls:
                            seen_urls.add(url)
                            sources.append({"title": title, "url": url})

    return search_queries, sources


def count_tokens(client: genai.Client, model: str, contents: Any) -> int:
    """Best-effort pre-flight token count for `contents` (0 on any error)."""
    try:
        resp = client.models.count_tokens(model=model, contents=contents)
        return getattr(resp, "total_tokens", 0) or 0
    except Exception:
        return 0

# ============ RESEARCH & KNOWLEDGE TOOLS============

def search_arxiv(query: str, max_results: int = 5) -> str:
    """Search Arxiv for academic papers"""
    import arxiv
    client = arxiv.Client()
    search = arxiv.Search(
        query=query,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.Relevance
    )
    results = []
    for paper in client.results(search):
        results.append({
            'title': paper.title,
            'authors': [a.name for a in paper.authors],
            'summary': paper.summary,
            'url': paper.pdf_url,
            'published': paper.published.strftime('%Y-%m-%d') if paper.published else '',
            'arxiv_id': paper.entry_id.split('/')[-1],
            'categories': paper.categories,
        })
    return json.dumps(results)

def search_pubmed(query: str, max_results: int = 5) -> str:
    """Search PubMed for medical papers and return full article details"""
    from Bio import Entrez
    Entrez.email = "sidkid78@gmail.com"

    # Step 1: search for matching IDs
    search_handle = Entrez.esearch(db="pubmed", term=query, retmax=max_results, sort="relevance")
    search_record = Entrez.read(search_handle)
    search_handle.close()
    ids = search_record.get("IdList", [])
    if not ids:
        return json.dumps([])

    # Step 2: fetch full records for those IDs
    fetch_handle = Entrez.efetch(db="pubmed", id=",".join(ids), rettype="xml", retmode="xml")
    articles_raw = Entrez.read(fetch_handle)
    fetch_handle.close()

    results = []
    for article in articles_raw.get("PubmedArticle", []):
        try:
            medline = article["MedlineCitation"]
            art = medline["Article"]

            # Title
            title = str(art.get("ArticleTitle", ""))

            # Authors
            authors = []
            for a in art.get("AuthorList", []):
                last = str(a.get("LastName", ""))
                fore = str(a.get("ForeName", ""))
                if last:
                    authors.append(f"{fore} {last}".strip())

            # Abstract
            abstract_obj = art.get("Abstract", {})
            abstract_texts = abstract_obj.get("AbstractText", [])
            if isinstance(abstract_texts, list):
                abstract = " ".join(str(t) for t in abstract_texts)
            else:
                abstract = str(abstract_texts)

            # Journal & year
            journal = str(art.get("Journal", {}).get("Title", ""))
            pub_date = art.get("Journal", {}).get("JournalIssue", {}).get("PubDate", {})
            year = str(pub_date.get("Year", pub_date.get("MedlineDate", "")))

            # PMID & DOI
            pmid = str(medline.get("PMID", ""))
            doi = ""
            for id_obj in art.get("ELocationID", []):
                if str(id_obj.attributes.get("EIdType", "")) == "doi":
                    doi = str(id_obj)
                    break

            results.append({
                "pmid": pmid,
                "title": title,
                "authors": authors,
                "abstract": abstract,
                "journal": journal,
                "year": year,
                "doi": doi,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                "doi_url": f"https://doi.org/{doi}" if doi else "",
            })
        except Exception:
            # Skip malformed records gracefully
            continue

    return json.dumps(results)



# Use with Gemini function calling
if __name__ == "__main__":
    client = create_client()
    try:
        response = client.models.generate_content(
            model=DEFAULT_MODEL,
            contents="Find recent papers about transformer architectures",
            config=types.GenerateContentConfig(
                tools=[search_arxiv, search_pubmed]
            )
        )
    finally:
        try:
            client.close()
        except Exception:
            pass

# ============== Wkipedia & Web Search Tools=============

def search_wikipedia(query: str) -> str:
    """Search Wikipedia and return article content"""
    import wikipedia
    try:
        page = wikipedia.page(query, auto_suggest=True)
        return json.dumps({
            'title': page.title,
            'summary': page.summary,
            'url': page.url,
            'content': page.content[:3000],
        })
    except wikipedia.DisambiguationError as e:
        # Try the first suggested option
        try:
            page = wikipedia.page(e.options[0], auto_suggest=False)
            return json.dumps({
                'title': page.title,
                'summary': page.summary,
                'url': page.url,
                'content': page.content[:3000],
                'disambiguation_note': f'Showing result for "{e.options[0]}" (disambiguated from "{query}")',
            })
        except Exception:
            return json.dumps({'error': f'Ambiguous query. Options: {", ".join(e.options[:5])}'})
    except wikipedia.PageError:
        # Try a search and return the best match
        try:
            suggestions = wikipedia.search(query, results=1)
            if suggestions:
                page = wikipedia.page(suggestions[0], auto_suggest=False)
                return json.dumps({
                    'title': page.title,
                    'summary': page.summary,
                    'url': page.url,
                    'content': page.content[:3000],
                })
        except Exception:
            pass
        return json.dumps({'error': f'No Wikipedia article found for "{query}"'})
    except Exception as e:
        return json.dumps({'error': str(e)})

def generate_music(
    prompt: str,
    model: str = "lyria-3-clip-preview",
    output_format: str = "mp3",
    images: list[dict] | None = None,
    client=None,
) -> dict:
    """
    Generate music with Lyria 3 using the Gemini API.
    Returns base64-encoded audio, MIME type, and any lyrics/structure text.
    Models:
      lyria-3-clip-preview  — always 30 seconds, MP3 only
      lyria-3-pro-preview   — full-length song (~2 min), MP3 or WAV
    Optional `images` (Pro model): up to 10 inspiration images, each a dict with
    `data` (base64 string) and `mime_type` (e.g. "image/jpeg").
    """
    import base64

    own_client = client is None
    client = client or create_client()
    try:
        config_kwargs: dict = {}
        mime_type = "audio/mpeg"

        if model == "lyria-3-pro-preview" and output_format == "wav":
            config_kwargs = dict(
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO", "TEXT"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
                        )
                    ),
                )
            )
            mime_type = "audio/wav"  # May be overridden by part.inline_data.mime_type

        # Build multimodal contents: text prompt plus up to 10 inspiration images.
        if images:
            parts: list[types.Part] = [types.Part(text=prompt)]
            for img in images[:10]:
                raw = img.get("data") or ""
                # Tolerate a data: URI prefix if the caller forgot to strip it.
                if "," in raw and raw.strip().startswith("data:"):
                    raw = raw.split(",", 1)[1]
                try:
                    img_bytes = base64.b64decode(raw)
                except Exception:
                    continue
                parts.append(
                    types.Part(
                        inline_data=types.Blob(
                            data=img_bytes,
                            mime_type=img.get("mime_type", "image/jpeg"),
                        )
                    )
                )
            contents: Any = [types.Content(role="user", parts=parts)]
        else:
            contents = prompt

        response = gemini_generate(
            client,
            model,
            contents,
            config_kwargs.get("config"),
            label="music",
        )

        audio_b64: str | None = None
        lyrics_parts: list[str] = []

        for part in response.parts:
            if part.text is not None:
                lyrics_parts.append(part.text)
            elif part.inline_data is not None:
                audio_b64 = base64.b64encode(part.inline_data.data).decode("utf-8")
                # Trust declared MIME type from the part if available
                if part.inline_data.mime_type:
                    mime_type = part.inline_data.mime_type

        return {
            "audio_base64": audio_b64,
            "mime_type": mime_type,
            "lyrics": "\n\n".join(lyrics_parts),
            "model_used": model,
        }
    finally:
        if own_client:
            try:
                client.close()
            except Exception:
                pass


def search_google_maps(
    query: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    client=None,
) -> dict:
    """Answer a location-aware query grounded in Google Maps.

    Unlike Google Search grounding, Maps grounding runs through the
    Interactions API (client.interactions.create), not generate_content, and
    needs google-genai >= 2.0.0. Latitude/longitude are optional and only
    influence local phrasing ("near me"); specific or non-local queries are
    largely unaffected by them.

    Returns {answer, places, used_location}. Places are deduplicated by
    place_id - the API emits one annotation per citation span, so a single
    cafe mentioned four times arrives as four identical annotations.
    """
    client = client or create_client()

    tool: Dict[str, Any] = {"type": "google_maps"}
    if latitude is not None and longitude is not None:
        tool["latitude"] = latitude
        tool["longitude"] = longitude

    interaction = client.interactions.create(
        model=DEFAULT_MODEL,
        input=query,
        tools=[tool],
    )

    answer = ""
    places: List[Dict[str, Any]] = []
    seen: set = set()

    for step in interaction.steps:
        if getattr(step, "type", None) != "model_output":
            continue
        for block in step.content:
            if getattr(block, "type", None) != "text":
                continue
            answer += block.text or ""
            for ann in (getattr(block, "annotations", None) or []):
                if getattr(ann, "type", None) != "place_citation":
                    continue
                place_id = getattr(ann, "place_id", None)
                key = place_id or getattr(ann, "url", None)
                if not key or key in seen:
                    continue
                seen.add(key)
                # The API appends " - Google Maps" to every place name.
                name = (getattr(ann, "name", None) or "").removesuffix(" - Google Maps")
                places.append({
                    "name": name,
                    "place_id": place_id,
                    "url": getattr(ann, "url", None) or "",
                })

    try:
        usage_tracker.record(DEFAULT_MODEL, interaction)
    except Exception:
        pass  # usage accounting must never break a lookup

    return {
        "answer": answer,
        "places": places,
        "used_location": latitude is not None and longitude is not None,
    }


def research_with_grounding(query: str, client=None, model: str = DEFAULT_MODEL) -> dict:
    """Use Google Search Grounding (and URL Context when URLs appear) via Interactions API."""
    # Only close a client we created. The ResearchAssistant binds this tool to
    # its own long-lived, per-key client: closing that killed the whole chat
    # session, and every later message failed with "Cannot send a request, as
    # the client has been closed."
    own_client = client is None
    client = client or create_client()
    try:
        tools = [{"type": "google_search"}]
        if "http://" in query or "https://" in query:
            tools.append({"type": "url_context"})

        interaction = gemini_interact(
            client,
            label="research_grounded",
            model=model,
            input=query,
            tools=tools,
        )

        search_queries, sources = extract_interaction_grounding(interaction)
        return {
            'answer': extract_interaction_text(interaction),
            'search_queries': search_queries,
            'sources': sources,
        }
    finally:
        if own_client:
            try:
                client.close()
            except Exception:
                pass
