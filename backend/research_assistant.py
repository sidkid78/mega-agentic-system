from typing import Any, Callable, Dict, List, Optional
from google import genai

from assistant_stream import (
    MAX_TOOL_ROUNDS,
    SYSTEM_INSTRUCTION,
    TOOL_SCHEMAS,
    build_function_result,
    dispatch_tool,
)
from main import (
    DEFAULT_MODEL,
    create_client,
    extract_interaction_text,
    gemini_interact,
    research_with_grounding as _research_with_grounding,
    search_arxiv,
    search_pubmed,
    search_wikipedia,
)


class ResearchAssistant:
    """Multi-turn research assistant backed by the Gemini Interactions API."""

    def __init__(self, client: genai.Client):
        self.client = client
        self.previous_interaction_id: Optional[str] = None
        self._history: List[Dict[str, str]] = []
        self._tools: Dict[str, Callable[..., Any]] = {
            "search_arxiv": search_arxiv,
            "search_wikipedia": search_wikipedia,
            "search_pubmed": search_pubmed,
            "research_with_grounding": lambda query: _research_with_grounding(query, client=client),
        }

    def reset(self) -> None:
        """Start a fresh conversation."""
        self.previous_interaction_id = None
        self._history.clear()

    def send_message(self, message: str) -> str:
        """Send a user message and run tool calls until a final answer is returned."""
        pending_input: Any = message
        final_text = ""

        for _ in range(MAX_TOOL_ROUNDS):
            kwargs: Dict[str, Any] = {
                "model": DEFAULT_MODEL,
                "input": pending_input,
                "tools": TOOL_SCHEMAS,
            }
            if self.previous_interaction_id:
                kwargs["previous_interaction_id"] = self.previous_interaction_id
            else:
                kwargs["system_instruction"] = SYSTEM_INSTRUCTION

            interaction = gemini_interact(self.client, label="assistant", **kwargs)
            if getattr(interaction, "id", None):
                self.previous_interaction_id = interaction.id

            calls = [
                step
                for step in (getattr(interaction, "steps", None) or [])
                if getattr(step, "type", None) == "function_call"
            ]
            if not calls:
                final_text = extract_interaction_text(interaction)
                break

            pending_input = [
                build_function_result(
                    getattr(call, "id", "") or "",
                    getattr(call, "name", "") or "",
                    dispatch_tool(
                        self._tools,
                        getattr(call, "name", "") or "",
                        getattr(call, "arguments", None) or {},
                    ),
                )
                for call in calls
            ]
        else:
            final_text = (
                f"Stopped after {MAX_TOOL_ROUNDS} tool rounds without a final answer."
            )

        self._history.append({"role": "user", "content": message})
        self._history.append({"role": "model", "content": final_text})
        return final_text

    def get_history(self) -> List[Dict]:
        """Return recorded conversation turns in role/content format."""
        return list(self._history)

# assistant = ResearchAssistant(client=create_client())
# print(assistant.send_message("Find papers about neural networks"))
# print(assistant.send_message("Summarize the top 3 results"))