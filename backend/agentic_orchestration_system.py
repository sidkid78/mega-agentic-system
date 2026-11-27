import json
from typing import Any, Callable, Dict, List
from functools import partial
from google import genai

from main import (
    COMPLEX_MODEL,
    DEFAULT_MODEL,
    create_client,
    extract_interaction_text,
    gemini_interact,
    research_with_grounding,
    search_arxiv,
    search_pubmed,
    search_wikipedia,
    usage_tracker,
)
from assistant_stream import build_function_result, dispatch_tool
from code_generation import execute_code, generate_code
from document_generation import generate_document
from image_generation import generate_image


ORCHESTRATOR_TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": "search_arxiv",
        "description": "Search arXiv for academic papers.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "max_results": {"type": "integer", "description": "Maximum results (default 5)"},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "search_pubmed",
        "description": "Search PubMed for biomedical and life-sciences literature.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "max_results": {"type": "integer", "description": "Maximum results (default 5)"},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "search_wikipedia",
        "description": "Look up a topic summary on Wikipedia.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Topic or query"},
                "sentences": {"type": "integer", "description": "Number of summary sentences"},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "research_with_grounding",
        "description": "Answer a question using live Google Search grounding.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Question to research"},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "generate_image",
        "description": "Generate images from a text prompt.",
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Image generation prompt"},
                "aspect_ratio": {"type": "string", "description": "Aspect ratio (e.g. 1:1, 16:9)"},
            },
            "required": ["prompt"],
        },
    },
    {
        "type": "function",
        "name": "generate_document",
        "description": "Render and save markdown content as a styled HTML or Markdown document.",
        "parameters": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Markdown content"},
                "title": {"type": "string", "description": "Document title"},
                "format": {"type": "string", "description": "'html' or 'markdown'"},
            },
            "required": ["content"],
        },
    },
    {
        "type": "function",
        "name": "generate_code",
        "description": "Generate code for natural-language requirements.",
        "parameters": {
            "type": "object",
            "properties": {
                "requirements": {"type": "string", "description": "What the code should do"},
                "language": {"type": "string", "description": "Target programming language"},
            },
            "required": ["requirements"],
        },
    },
    {
        "type": "function",
        "name": "execute_code",
        "description": "Execute Python code in a subprocess and return stdout, stderr, and returncode.",
        "parameters": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python code to execute"},
            },
            "required": ["code"],
        },
    },
]


class AgenticOrchestrator:
    """
    Orchestrates complex tasks by intelligently selecting and coordinating multiple AI tools
    via the Gemini Interactions API.
    """

    def __init__(self, client: genai.Client):
        """Initialize the AgenticOrchestrator with a Gemini client."""
        self.client = client

        def _generate_image_tool(prompt: str, aspect_ratio: str = "1:1") -> str:
            imgs = generate_image(client, prompt, aspect_ratio=aspect_ratio)
            return json.dumps({"generated_count": len(imgs), "aspect_ratio": aspect_ratio})

        self.tools: Dict[str, Callable[..., Any]] = {
            "search_arxiv": search_arxiv,
            "search_pubmed": search_pubmed,
            "search_wikipedia": search_wikipedia,
            "research_with_grounding": partial(research_with_grounding, client=client),
            "generate_image": _generate_image_tool,
            "generate_document": generate_document,
            "generate_code": partial(generate_code, client),
            "execute_code": execute_code,
        }

    def execute_task(self, task: str, max_rounds: int = 6) -> str:
        """
        Execute a complex task by automatically selecting and using appropriate tools.
        """
        pending_input: Any = task
        prev_id: str | None = None

        for _ in range(max_rounds):
            kwargs: Dict[str, Any] = {
                "model": COMPLEX_MODEL,
                "input": pending_input,
                "tools": ORCHESTRATOR_TOOL_SCHEMAS,
            }
            if prev_id:
                kwargs["previous_interaction_id"] = prev_id

            interaction = gemini_interact(self.client, label="orchestrator", **kwargs)
            if getattr(interaction, "id", None):
                prev_id = interaction.id

            calls = [
                step
                for step in (getattr(interaction, "steps", None) or [])
                if getattr(step, "type", None) == "function_call"
            ]
            if not calls:
                return extract_interaction_text(interaction)

            pending_input = [
                build_function_result(
                    getattr(call, "id", "") or "",
                    getattr(call, "name", "") or "",
                    dispatch_tool(
                        self.tools,
                        getattr(call, "name", "") or "",
                        getattr(call, "arguments", None) or {},
                    ),
                )
                for call in calls
            ]

        return f"Reached max tool rounds ({max_rounds}) without a final answer."

    def stream_research_response(self, query: str, max_rounds: int = 6):
        """
        Stream research responses in real-time via the Interactions API.
        Executes tool calls between streamed rounds until a final text answer completes.
        """
        pending_input: Any = query
        prev_id: str | None = None

        for _ in range(max_rounds):
            kwargs: Dict[str, Any] = {
                "model": DEFAULT_MODEL,
                "input": pending_input,
                "tools": ORCHESTRATOR_TOOL_SCHEMAS,
                "stream": True,
            }
            if prev_id:
                kwargs["previous_interaction_id"] = prev_id

            calls: List[Dict[str, str]] = []
            current: Dict[str, str] = {}

            for event in self.client.interactions.create(**kwargs):
                etype = getattr(event, "event_type", None)
                if etype == "interaction.created":
                    interaction = getattr(event, "interaction", None)
                    if interaction is not None and getattr(interaction, "id", None):
                        prev_id = interaction.id
                elif etype == "step.start":
                    step = getattr(event, "step", None)
                    if step is not None and getattr(step, "type", None) == "function_call":
                        current = {
                            "id": getattr(step, "id", "") or "",
                            "name": getattr(step, "name", "") or "",
                            "arguments": "",
                        }
                        yield f"\n[Calling {current['name']}...]\n"
                elif etype == "step.delta":
                    delta = getattr(event, "delta", None)
                    dtype = getattr(delta, "type", None) if delta is not None else None
                    if dtype == "text":
                        text = getattr(delta, "text", "") or ""
                        if text:
                            yield text
                    elif dtype == "arguments_delta" and current:
                        current["arguments"] += getattr(delta, "arguments", "") or ""
                elif etype in ("step.stop", "step.done") and current:
                    calls.append(current)
                    current = {}
                elif etype == "interaction.completed":
                    interaction = getattr(event, "interaction", None)
                    if interaction is not None:
                        if getattr(interaction, "id", None):
                            prev_id = interaction.id
                        try:
                            usage_tracker.record(DEFAULT_MODEL, interaction, label="orchestrator")
                        except Exception:
                            pass

            if current:
                calls.append(current)

            if not calls:
                return

            pending_input = [
                build_function_result(
                    call["id"],
                    call["name"],
                    dispatch_tool(self.tools, call["name"], call["arguments"]),
                )
                for call in calls
            ]

# Example Usage of all capabilities of the orchestrator
if __name__ == "__main__":
    client = create_client()
    orchestrator = AgenticOrchestrator(client=client)
    # a task other than researching quantum
    result = orchestrator.execute_task("")
    print(result)

    task = "Find recent papers about transformer architectures"
    result = orchestrator.execute_task(task)
    print(result)

    for chunk in orchestrator.stream_research_response("Find recent papers about transformer architectures"):
        print(chunk, end='', flush=True)

    image = orchestrator.tools['generate_image']("A quantum computer")
    image.save("quantum_computer.png")

    document = orchestrator.tools['generate_document']("A summary of the latest developments in quantum computing", title=str("Quantum Computing Summary"))
    print(f"Document saved as: {document}")

    code = orchestrator.tools['generate_code']("A web scraper for news articles")
    print(code)
    execution = orchestrator.tools['execute_code'](code)
    print(execution['stdout'])
    print(execution['stderr'])
    print(execution['returncode'])
    try:
        client.close()
    except Exception:
        pass