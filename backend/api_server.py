"""
FastAPI server for Mega Agentic System frontend integration.

This server provides REST API endpoints to interact with the Mega Agentic System
from the Next.js frontend, including task execution, status monitoring, and
system management.
"""

import sys

# Force UTF-8 I/O on Windows (prevents charmap codec errors from emoji/Unicode in print output)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import atexit
import tempfile
import os as _os
from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Form, WebSocket, WebSocketDisconnect, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from enum import Enum
import json
import asyncio
import logging
import time
from datetime import datetime
import uuid

logger = logging.getLogger("api_server")
import re


# ============================================================================
# PER-TASK LOG CAPTURE
# ============================================================================

def _classify_event(msg: str) -> str:
    """Infer a structured event_type from the log message text."""
    m = msg.lower()
    if "phase 1" in m or "phase 2" in m or "phase 3" in m or "phase 4" in m or "phase 5" in m:
        return "phase"
    if "execution plan" in m or "📋" in msg:
        return "plan"
    if "executing with" in m or "🚀" in msg:
        return "mode"
    if "question" in m or "❓" in msg:
        return "question"
    if "answer" in m or "answering" in m:
        return "answer"
    if "breakthrough" in m or "💡" in msg:
        return "breakthrough"
    if "complete" in m or "✅" in msg:
        return "complete"
    if "warning" in m or "⚠" in msg:
        return "warning"
    if "learning" in m or "📊" in msg:
        return "learning"
    if "agent" in m:
        return "agent"
    return "info"


def _extract_agents(msg: str, agents_count: int) -> list:
    """Build agent card objects from execution plan messages."""
    agents = []
    # Try to extract mode from 'Primary Mode:' line
    primary = re.search(r"Primary Mode:\s*(\w+)", msg, re.IGNORECASE)
    mode = primary.group(1) if primary else "unknown"
    for i in range(agents_count):
        role_names = ["Planner", "Executor", "Critic", "Synthesizer", "Validator"]
        agents.append({
            "id": i + 1,
            "name": f"Agent {i + 1}",
            "role": role_names[i] if i < len(role_names) else f"Agent {i + 1}",
            "mode": mode,
        })
    return agents


class TaskLogHandler(logging.Handler):
    """Captures log records for a specific task into task_store."""

    def __init__(self, task_id: str):
        super().__init__()
        self.task_id = task_id

    def emit(self, record: logging.LogRecord):
        try:
            msg = record.getMessage()
            event_type = _classify_event(msg)
            event = {
                "timestamp": datetime.fromtimestamp(record.created).isoformat(),
                "level": record.levelname,
                "message": msg,
                "event_type": event_type,
            }
            if self.task_id in task_store:
                task_store[self.task_id]["logs"].append(event)
        except Exception:
            pass  # Never let logging errors crash the server

# Import Google GenAI error types
try:
    from google.genai.errors import APIError, ServerError, ClientError
except ImportError:
    # Fallback if error types aren't available
    APIError = Exception
    ServerError = Exception
    ClientError = Exception

from mega_agentic_system import (
    MegaAgenticSystem,
    Task,
    TaskComplexity,
    AgentMode,
    ExecutionResult
)

# Import additional modules
from image_generation import (
    DEFAULT_IMAGE_MODEL,
    generate_image,
    edit_image_with_gemini,
    generate_with_reference_image,
    batch_generate_images,
    run_nano_banana,
)
from document_generation import (
    generate_document_content,
    analyze_document,
    summarize_document,
    expand_document,
    translate_document,
    improve_document,
    generate_with_research,
    transcribe_audio,
    transcript_to_markdown,
    TRANSCRIBE_MODEL
)
from code_generation import (
    generate_code,
    review_code,
    explain_code,
    refactor_code,
    convert_code,
    generate_tests,
    execute_code,
    validate_syntax
)
from starlette.concurrency import run_in_threadpool
from assistant_stream import StreamingResearchAssistant
from lyria import generate_music_35, LYRIA_35_MODEL, MAX_IMAGES as LYRIA_MAX_IMAGES
from ai_research_platform import AIResearchPlatform
from agent_harness.service import run_multi_team
from main import (
    search_arxiv,
    search_pubmed,
    search_wikipedia,
    research_with_grounding,
    search_google_maps,
    generate_music,
    usage_tracker,
    set_usage_label,
)
from music_realtime import (
    LYRIA_REALTIME_MODEL,
    get_realtime_client,
    build_weighted_prompts,
    build_generation_config,
    realtime_metadata,
    HARD_TRANSITION_FIELDS,
)
from speech_generation import (
    generate_speech,
    generate_multi_speaker_speech,
    stream_speech,
    VOICES as TTS_VOICES,
    TTS_MODELS,
    STREAMING_MODELS as TTS_STREAMING_MODELS,
    MULTI_SPEAKER_MODELS as TTS_MULTI_SPEAKER_MODELS,
    DEFAULT_TTS_MODEL,
    DEFAULT_MULTI_SPEAKER_MODEL,
    MAX_SPEAKERS as TTS_MAX_SPEAKERS,
    DEPRECATED_TTS_MODELS,
    CONSENT_PHRASE_EN,
    MAX_VOICE_AUDIO_BYTES,
    list_voices as tts_list_voices,
    list_custom_voices as tts_list_custom_voices,
    get_voice as tts_get_voice,
    delete_voice as tts_delete_voice,
    design_voice as tts_design_voice,
    replicate_voice as tts_replicate_voice,
)
from csv_data_completion_tool import analyze_missing_data
from build_scout_plan import ScoutPlanBuildOrchestrator
from google import genai
from google.genai import types
from PIL import Image

# Initialize FastAPI app
app = FastAPI(
    title="Mega Agentic System API",
    description="API for the Ultimate Multi-Pattern AI Orchestration System",
    version="1.0.0"
)

# CORS middleware for Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global system instance
mega_system: Optional[MegaAgenticSystem] = None

# In-memory task storage (in production, use a database)
task_store: Dict[str, Dict[str, Any]] = {}

# task_store is the live working copy; task_persistence mirrors it to Supabase
# (public.mega_tasks) so results survive Render restarts. No-op without env.
from task_persistence import task_persistence

_last_persist: Dict[str, float] = {}
_PERSIST_INTERVAL_S = 3.0


def _persist_task(task_id: str, *, throttle: bool = False) -> None:
    """Mirror a task record to Supabase. `throttle` caps mid-run saves (one per
    few seconds) since every agent event would otherwise reserialize the record."""
    entry = task_store.get(task_id)
    if entry is None:
        return
    if throttle:
        now = time.monotonic()
        if now - _last_persist.get(task_id, 0.0) < _PERSIST_INTERVAL_S:
            return
        _last_persist[task_id] = now
    else:
        _last_persist.pop(task_id, None)
    task_persistence.save(task_id, entry, kind=entry.get("kind", "task"))


def _get_task_record(task_id: str) -> Optional[Dict[str, Any]]:
    """Live record from memory, else the persisted one (after a restart)."""
    entry = task_store.get(task_id)
    if entry is None:
        entry = task_persistence.load(task_id)
        if entry is not None:
            task_store[task_id] = entry
    return entry

# Global research platform (per-request Gemini clients are built via BYOK below)
research_platform: Optional[AIResearchPlatform] = None


# ============================================================================
# BRING-YOUR-OWN-KEY (BYOK)
# ============================================================================
# The server holds NO Gemini key. Each request carries the caller's key in the
# `X-Gemini-Key` header; we build a per-request client from it. Never log the key.

def get_gemini_key(x_gemini_key: Optional[str] = Header(default=None)) -> str:
    """FastAPI dependency: the caller's Gemini API key, or a 401 if absent."""
    key = (x_gemini_key or "").strip()
    if not key:
        raise HTTPException(
            status_code=401,
            detail="No Gemini API key provided. Add your key in Settings to use this feature.",
        )
    return key


def get_gemini_client(x_gemini_key: Optional[str] = Header(default=None)) -> genai.Client:
    """FastAPI dependency: a per-request Gemini client built from the caller's key."""
    return genai.Client(api_key=get_gemini_key(x_gemini_key))


# ============================================================================
# PYDANTIC MODELS
# ============================================================================

class TaskComplexityEnum(str, Enum):
    """Task complexity levels."""
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"
    CRITICAL = "critical"


class AgentModeEnum(str, Enum):
    """Agent execution modes."""
    HIERARCHICAL = "hierarchical"
    SWARM = "swarm"
    DEBATE = "debate"
    NEGOTIATE = "negotiate"
    RED_BLUE = "red_blue"
    REFLECTIVE = "reflective"
    META_LEARNING = "meta_learning"
    BACKGROUND = "background"
    SOCRATIC = "socratic"
    CHAIN = "chain"
    ROUTING = "routing"
    PARALLEL = "parallel"
    EVALUATOR = "evaluator"


class TaskCreate(BaseModel):
    """Task creation request model."""
    description: str = Field(..., description="Task description")
    complexity: TaskComplexityEnum = Field(
        default=TaskComplexityEnum.MODERATE,
        description="Task complexity level"
    )
    preferred_mode: Optional[AgentModeEnum] = Field(
        default=None,
        description="Preferred execution mode (auto-selected if not provided)"
    )
    quality_threshold: float = Field(
        default=8.0,
        ge=0.0,
        le=10.0,
        description="Minimum acceptable quality score"
    )
    max_iterations: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum improvement iterations"
    )
    constraints: Dict[str, Any] = Field(
        default_factory=dict,
        description="Task-specific constraints"
    )


class ExecutionStatus(str, Enum):
    """Task execution status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskResponse(BaseModel):
    """Task response model."""
    task_id: str
    status: ExecutionStatus
    description: str
    complexity: str
    mode_used: Optional[str] = None
    quality_score: Optional[float] = None
    execution_time: Optional[float] = None
    agents_involved: Optional[int] = None
    iterations: Optional[int] = None
    output: Optional[str] = None
    error: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    # Token usage for this task (populated once the task completes).
    prompt_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


class SystemMetrics(BaseModel):
    """System performance metrics."""
    total_executions: int
    avg_quality: float
    avg_execution_time: float
    success_rate: float
    mode_performance: Dict[str, Dict[str, Any]]
    recent_executions: List[Dict[str, Any]]
    # Cumulative token usage since server start (total / by_model / by_label).
    token_usage: Dict[str, Any] = Field(default_factory=dict)


# Additional request/response models for new modules
class _NanoBananaOptions(BaseModel):
    """Shared Nano Banana Interactions options."""
    thinking_level: Optional[str] = None  # "minimal" | "low" | "medium" | "high"
    use_search_grounding: bool = False
    use_image_search: bool = False
    previous_interaction_id: Optional[str] = None
    video_url: Optional[str] = None
    reference_images: Optional[List[Dict[str, str]]] = None
    include_text: bool = False


class ImageGenerateRequest(_NanoBananaOptions):
    """Image generation request."""
    prompt: str
    aspect_ratio: str = "1:1"
    model: str = DEFAULT_IMAGE_MODEL
    number_of_images: int = 1
    negative_prompt: Optional[str] = None
    image_size: Optional[str] = None  # "1K" | "2K" | "4K"


class NanoBananaRequest(_NanoBananaOptions):
    """Direct Nano Banana Interactions image generation request."""
    prompt: str
    aspect_ratio: Optional[str] = None
    model: str = DEFAULT_IMAGE_MODEL
    image_size: Optional[str] = None


class DocumentGenerateRequest(BaseModel):
    """Document generation request."""
    topic: str
    length: str = "medium"  # short, medium, long, comprehensive
    style: str = "formal"  # technical, casual, formal, academic, creative
    target_audience: str = "general"
    include_citations: bool = False


class CodeGenerateRequest(BaseModel):
    """Code generation request."""
    requirements: str
    language: str = "python"
    style: str = "clean"
    include_tests: bool = False
    include_comments: bool = True
    max_complexity: str = "moderate"


class CodeReviewRequest(BaseModel):
    """Code review request."""
    code: str
    language: str = "python"


class CodeExplainRequest(BaseModel):
    """Code explanation request."""
    code: str
    detail_level: str = "detailed"  # brief, detailed, line-by-line


class CodeRefactorRequest(BaseModel):
    """Code refactor request."""
    code: str
    goals: List[str]


class CodeConvertRequest(BaseModel):
    """Code conversion request."""
    code: str
    source_lang: str
    target_lang: str


class CodeTestsRequest(BaseModel):
    """Test generation request."""
    code: str
    test_framework: str = "pytest"


class CodeExecuteRequest(BaseModel):
    """Code execution request (Python only)."""
    code: str
    timeout: int = 30


class CodeValidateRequest(BaseModel):
    """Syntax validation request."""
    code: str
    language: str = "python"


class ResearchRequest(BaseModel):
    """Research platform request."""
    request_type: str  # research, rag_query, chat
    query: Optional[str] = None
    question: Optional[str] = None
    message: Optional[str] = None


class DocumentGenerateRequest(BaseModel):
    """Document generation request."""
    topic: str
    length: str = "medium"  # short, medium, long, comprehensive
    style: str = "formal"  # technical, casual, formal, academic, creative
    target_audience: str = "general"
    include_citations: bool = False


class DocumentSummarizeRequest(BaseModel):
    """Document summarization request."""
    content: str
    length: str = "moderate"  # brief, moderate, detailed


class DocumentExpandRequest(BaseModel):
    """Document expansion request."""
    content: str
    expansion_factor: float = 1.5
    focus_areas: Optional[List[str]] = None


class DocumentTranslateRequest(BaseModel):
    """Document translation request."""
    content: str
    target_language: str
    preserve_formatting: bool = True


class DocumentImproveRequest(BaseModel):
    """Document improvement request."""
    content: str
    improvements: List[str]


class DocumentResearchRequest(BaseModel):
    """Document with research request."""
    topic: str
    use_grounding: bool = True


class DocumentAnalyzeRequest(BaseModel):
    """Document analysis request."""
    content: str


class ImageEditRequest(BaseModel):
    """Request model for editing images with Gemini."""
    image_base64: str  # Base64-encoded source image
    prompt: str
    number_of_images: int = 1


class ImageReferenceGenerateRequest(BaseModel):
    """Request model for reference-based image generation."""
    prompt: str
    reference_image_base64: str  # Base64-encoded reference image
    aspect_ratio: str = "1:1"
    number_of_images: int = 1


class ImageBatchGenerateRequest(BaseModel):
    """Request model for batch image generation."""
    prompts: List[str]
    aspect_ratio: str = "1:1"
    model: str = DEFAULT_IMAGE_MODEL
    number_of_images: int = 1
    image_size: Optional[str] = None  # "1K" | "2K" | "4K"


# ============================================================================
# STARTUP/SHUTDOWN
# ============================================================================

@app.on_event("startup")
async def startup_event():
    """Initialize the mega system on startup."""
    global mega_system
    try:
        # Boots with no key; each task builds its own keyed system (BYOK).
        # Research (_get_platform) and Scout/Plan/Build also build their clients
        # per request from the caller's key. Constructing them here with no key
        # only failed, and the half-built genai.Client then crashed in aclose()
        # ("'BaseApiClient' object has no attribute '_async_httpx_client'").
        mega_system = MegaAgenticSystem(name="API-Server")
        # Try to load previous state
        try:
            mega_system.load_state("mega_system_state.pkl")
        except Exception:
            pass  # Start fresh if no state exists
        print("✅ Mega Agentic System initialized")
    except Exception as e:
        print(f"❌ Failed to initialize system: {e}")
        raise


def cleanup_resources():
    """Clean up resources to prevent shutdown warnings."""
    global research_platform
    try:
        research_platform = None
    except Exception:
        pass  # Ignore cleanup errors during shutdown

@app.on_event("shutdown")
async def shutdown_event():
    """Save system state on shutdown."""
    global mega_system
    if mega_system:
        try:
            mega_system.save_state("mega_system_state.pkl")
            print("💾 System state saved")
        except Exception as e:
            print(f"⚠️ Failed to save state: {e}")

    # Send any queued task writes before the process exits (Render restarts).
    task_persistence.flush(timeout=5.0)

    # Clean up resources to prevent shutdown warnings
    cleanup_resources()


# ============================================================================
# API ENDPOINTS
# ============================================================================

@app.get("/")
def root():
    """Root endpoint."""
    return {
        "message": "Mega Agentic System API",
        "version": "1.0.0",
        "status": "running"
    }


def _resolve_commit() -> str:
    """Best-effort git commit of the running build, for verifying what's deployed.

    Render injects RENDER_GIT_COMMIT at runtime; a Docker build can pass GIT_COMMIT
    (see Dockerfile ARG). Falls back to reading local git for dev runs.
    """
    commit = _os.environ.get("RENDER_GIT_COMMIT") or _os.environ.get("GIT_COMMIT")
    if commit:
        return commit[:12]
    try:
        import subprocess
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=_os.path.dirname(_os.path.abspath(__file__)),
            stderr=subprocess.DEVNULL,
        ).decode().strip()
    except Exception:
        return "unknown"


GIT_COMMIT = _resolve_commit()


@app.get("/health")
def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "system_initialized": mega_system is not None,
        "commit": GIT_COMMIT,
    }


@app.post("/tasks", response_model=TaskResponse, status_code=202)
def create_task(task_data: TaskCreate, background_tasks: BackgroundTasks,
                      gemini_key: str = Depends(get_gemini_key)):
    """
    Create and execute a new task.

    Returns immediately with task ID, execution happens in background.
    """
    if not mega_system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    # Generate task ID
    task_id = str(uuid.uuid4())
    
    # Convert enums
    complexity_map = {
        TaskComplexityEnum.SIMPLE: TaskComplexity.SIMPLE,
        TaskComplexityEnum.MODERATE: TaskComplexity.MODERATE,
        TaskComplexityEnum.COMPLEX: TaskComplexity.COMPLEX,
        TaskComplexityEnum.CRITICAL: TaskComplexity.CRITICAL,
    }
    
    mode_map = {
        AgentModeEnum.HIERARCHICAL: AgentMode.HIERARCHICAL,
        AgentModeEnum.SWARM: AgentMode.SWARM,
        AgentModeEnum.DEBATE: AgentMode.DEBATE,
        AgentModeEnum.NEGOTIATE: AgentMode.NEGOTIATE,
        AgentModeEnum.RED_BLUE: AgentMode.RED_BLUE,
        AgentModeEnum.REFLECTIVE: AgentMode.REFLECTIVE,
        AgentModeEnum.META_LEARNING: AgentMode.META_LEARNING,
        AgentModeEnum.BACKGROUND: AgentMode.BACKGROUND,
        AgentModeEnum.SOCRATIC: AgentMode.SOCRATIC,
        AgentModeEnum.CHAIN: AgentMode.CHAIN,
        AgentModeEnum.ROUTING: AgentMode.ROUTING,
        AgentModeEnum.PARALLEL: AgentMode.PARALLEL,
        AgentModeEnum.EVALUATOR: AgentMode.EVALUATOR,
    }
    
    # Create task
    task = Task(
        id=task_id,
        description=task_data.description,
        complexity=complexity_map[task_data.complexity],
        preferred_mode=mode_map[task_data.preferred_mode] if task_data.preferred_mode else None,
        quality_threshold=task_data.quality_threshold,
        max_iterations=task_data.max_iterations,
        constraints=task_data.constraints
    )
    
    # Store task in memory
    task_store[task_id] = {
        "task_id": task_id,
        "status": ExecutionStatus.PENDING,
        "description": task_data.description,
        "complexity": task_data.complexity.value,
        "created_at": datetime.now().isoformat(),
        "completed_at": None,
        "result": None,
        "error": None,
        "logs": [],
        "agents": [],
        "events": [],
    }
    _persist_task(task_id)
    
    # Execute in background (carries the caller's key — BYOK)
    background_tasks.add_task(execute_task_background, task_id, task, gemini_key)
    
    return TaskResponse(
        task_id=task_id,
        status=ExecutionStatus.PENDING,
        description=task_data.description,
        complexity=task_data.complexity.value,
        created_at=task_store[task_id]["created_at"]
    )


async def execute_task_background(task_id: str, task: Task, gemini_key: str):
    """Execute task in background and update store.

    BYOK: builds a per-task system with the caller's key, then folds its run
    history into the shared singleton so /metrics still reflects activity.
    """
    global mega_system

    # Attach a per-task log handler to capture structured events
    log_handler = TaskLogHandler(task_id)
    mega_logger = logging.getLogger("MegaAgenticSystem")
    root_logger = logging.getLogger()
    mega_logger.addHandler(log_handler)
    root_logger.addHandler(log_handler)

    try:
        # Update status
        task_store[task_id]["status"] = ExecutionStatus.RUNNING
        _persist_task(task_id)

        # Attribute all token usage during this run to the task id.
        set_usage_label(f"task:{task_id}")

        # Execute with a system built from the caller's own key.
        system = MegaAgenticSystem(name=f"task-{task_id}", api_key=gemini_key)

        # Structured agent events stream straight into the store as they happen,
        # so a polling client sees the timeline build mid-run rather than only
        # at completion. This replaces inferring structure from log prose.
        def _on_event(event):
            entry = task_store.get(task_id)
            if entry is not None:
                entry["events"].append(event.to_dict())
                _persist_task(task_id, throttle=True)
        system.event_sink = _on_event

        result: ExecutionResult = system.execute(task)

        # Fold this run's history into the shared singleton for /metrics.
        try:
            if mega_system is not None and getattr(system, "execution_history", None):
                mega_system.execution_history.extend(system.execution_history)
        except Exception:
            pass

        # Agent cards come from the agents that actually ran. This used to
        # fabricate "Agent 1..N" with placeholder roles, which is why the UI
        # never showed what the agents were really doing.
        cards = {}
        for event in system.events:
            if not event.agent_name:
                continue
            card = cards.setdefault(event.agent_name, {
                "id": len(cards) + 1,
                "name": event.agent_name,
                "role": event.agent_role or "Agent",
                "origin": event.agent_origin or "inline",
                "mode": event.mode,
                "steps": 0,
                "subtasks": [],
                "batch": event.batch,
            })
            card["steps"] += 1
            if event.subtask_id and event.subtask_id not in card["subtasks"]:
                card["subtasks"].append(event.subtask_id)
        task_store[task_id]["agents"] = list(cards.values())

        # Update store
        task_store[task_id].update({
            "status": ExecutionStatus.COMPLETED,
            "mode_used": result.mode_used.value,
            "quality_score": result.quality_score,
            "execution_time": result.execution_time,
            "agents_involved": result.agents_involved,
            "iterations": result.iterations,
            "output": result.output,
            "completed_at": datetime.now().isoformat(),
            "prompt_tokens": getattr(result, "prompt_tokens", 0),
            "output_tokens": getattr(result, "output_tokens", 0),
            "total_tokens": getattr(result, "total_tokens", 0),
            "result": {
                "task_id": result.task_id,
                "mode_used": result.mode_used.value,
                "output": result.output,
                "quality_score": result.quality_score,
                "execution_time": result.execution_time,
                "agents_involved": result.agents_involved,
                "iterations": result.iterations,
                "metadata": result.metadata,
                "prompt_tokens": getattr(result, "prompt_tokens", 0),
                "output_tokens": getattr(result, "output_tokens", 0),
                "total_tokens": getattr(result, "total_tokens", 0),
            }
        })

    except Exception as e:
        import traceback
        err_msg = str(e)
        tb = traceback.format_exc()
        logging.getLogger("MegaAgenticSystem").error(
            f"Task {task_id} FAILED with exception: {err_msg}\n{tb}"
        )
        task_store[task_id].update({
            "status": ExecutionStatus.FAILED,
            "error": err_msg,
            "completed_at": datetime.now().isoformat()
        })
    finally:
        # Always detach handler
        mega_logger.removeHandler(log_handler)
        root_logger.removeHandler(log_handler)
        _persist_task(task_id)


@app.get("/tasks/{task_id}/logs")
def get_task_logs(task_id: str):
    """Get structured execution logs and agent cards for a task."""
    entry = _get_task_record(task_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task_id,
        "logs": entry.get("logs", []),
        "agents": entry.get("agents", []),
        "events": entry.get("events", []),
        "outputs": entry.get("outputs", []),
        "status": entry["status"],
    }


@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str):
    """Get task status and results."""
    task_data = _get_task_record(task_id)
    if task_data is None:
        raise HTTPException(status_code=404, detail="Task not found")
    
    return TaskResponse(
        task_id=task_data["task_id"],
        status=task_data["status"],
        description=task_data["description"],
        complexity=task_data["complexity"],
        mode_used=task_data.get("mode_used"),
        quality_score=task_data.get("quality_score"),
        execution_time=task_data.get("execution_time"),
        agents_involved=task_data.get("agents_involved"),
        iterations=task_data.get("iterations"),
        output=task_data.get("output"),
        error=task_data.get("error"),
        created_at=task_data["created_at"],
        completed_at=task_data.get("completed_at"),
        metadata=task_data.get("result", {}).get("metadata", {}) if task_data.get("result") else {},
        prompt_tokens=task_data.get("prompt_tokens"),
        output_tokens=task_data.get("output_tokens"),
        total_tokens=task_data.get("total_tokens"),
    )


@app.get("/tasks", response_model=List[TaskResponse])
def list_tasks(limit: int = 50, offset: int = 0):
    """List tasks, newest first. Reads Supabase when persistence is on, so
    history survives restarts; the live in-memory copy wins for running tasks."""
    tasks = task_persistence.list(limit, offset)
    if tasks is None:
        tasks = sorted(task_store.values(), key=lambda t: t.get("created_at") or "", reverse=True)
        tasks = tasks[offset:offset + limit]
    else:
        tasks = [task_store.get(t.get("task_id"), t) for t in tasks]
    return [
        TaskResponse(
            task_id=t["task_id"],
            status=t["status"],
            description=t["description"],
            complexity=t["complexity"],
            mode_used=t.get("mode_used"),
            quality_score=t.get("quality_score"),
            execution_time=t.get("execution_time"),
            agents_involved=t.get("agents_involved"),
            iterations=t.get("iterations"),
            output=t.get("output"),
            error=t.get("error"),
            created_at=t["created_at"],
            completed_at=t.get("completed_at"),
            metadata=t.get("result", {}).get("metadata", {}) if t.get("result") else {},
            prompt_tokens=t.get("prompt_tokens"),
            output_tokens=t.get("output_tokens"),
            total_tokens=t.get("total_tokens"),
        )
        for t in tasks
    ]


@app.get("/metrics", response_model=SystemMetrics)
def get_metrics():
    """Get system performance metrics."""
    if not mega_system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    history = mega_system.execution_history
    
    if not history:
        return SystemMetrics(
            total_executions=0,
            avg_quality=0.0,
            avg_execution_time=0.0,
            success_rate=0.0,
            mode_performance={},
            recent_executions=[],
            token_usage=usage_tracker.snapshot(),
        )
    
    total = len(history)
    avg_quality = sum(r.quality_score for r in history) / total
    avg_time = sum(r.execution_time for r in history) / total
    success_rate = sum(1 for r in history if r.quality_score >= 7.0) / total
    
    # Mode performance
    mode_perf = {}
    for mode in AgentMode:
        mode_results = [r for r in history if r.mode_used == mode]
        if mode_results:
            mode_perf[mode.value] = {
                "executions": len(mode_results),
                "avg_quality": sum(r.quality_score for r in mode_results) / len(mode_results),
                "avg_time": sum(r.execution_time for r in mode_results) / len(mode_results),
                "success_rate": sum(1 for r in mode_results if r.quality_score >= 7.0) / len(mode_results)
            }
    
    # Recent executions
    recent = [
        {
            "task_id": r.task_id,
            "mode": r.mode_used.value,
            "quality": r.quality_score,
            "time": r.execution_time,
            "agents": r.agents_involved
        }
        for r in history[-10:]
    ]
    
    return SystemMetrics(
        total_executions=total,
        avg_quality=avg_quality,
        avg_execution_time=avg_time,
        success_rate=success_rate,
        mode_performance=mode_perf,
        recent_executions=recent,
        token_usage=usage_tracker.snapshot(),
    )


@app.get("/usage")
def get_usage():
    """Cumulative Gemini token usage since server start, broken down by model and label."""
    return usage_tracker.snapshot()


@app.post("/usage/reset")
def reset_usage():
    """Reset the in-memory token usage counters."""
    usage_tracker.reset()
    return {"message": "Token usage counters reset", "token_usage": usage_tracker.snapshot()}


@app.post("/system/optimize")
def optimize_system():
    """Trigger system optimization."""
    if not mega_system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    mega_system.optimize_system()
    return {"message": "System optimization completed"}


@app.post("/system/save")
def save_system_state():
    """Save system state."""
    if not mega_system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    mega_system.save_state("mega_system_state.pkl")
    return {"message": "System state saved"}


@app.get("/modes")
def get_modes():
    """Get available agent modes with descriptions."""
    modes = []
    for mode in AgentMode:
        modes.append({
            "value": mode.value,
            "description": mega_system._get_mode_description(mode) if mega_system else "",
            "use_cases": mega_system._get_mode_use_cases(mode) if mega_system else []
        })
    return {"modes": modes}


@app.get("/complexities")
def get_complexities():
    """Get available complexity levels."""
    return {
        "complexities": [
            {"value": "simple", "description": "Single agent, single call"},
            {"value": "moderate", "description": "Multiple agents, sequential execution"},
            {"value": "complex", "description": "Multiple agents, parallel execution"},
            {"value": "critical", "description": "Full arsenal, all patterns"}
        ]
    }


# ============================================================================
# IMAGE GENERATION ENDPOINTS
# ============================================================================

def _encode_pil_images(images: List[Any]) -> List[Dict[str, Any]]:
    """Encode PIL Images into base64 JPEG API payloads."""
    import base64
    from io import BytesIO

    image_data: List[Dict[str, Any]] = []
    for i, img in enumerate(images):
        buffered = BytesIO()
        img.save(buffered, format="JPEG")
        img_base64 = base64.b64encode(buffered.getvalue()).decode()
        image_data.append({
            "index": i,
            "data": f"data:image/jpeg;base64,{img_base64}",
            "format": "jpeg",
        })
    return image_data


@app.post("/images/generate")
def generate_image_endpoint(request: ImageGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate images using the Nano Banana models."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")

    try:
        has_nano_opts = any([
            request.thinking_level is not None,
            request.use_search_grounding,
            request.use_image_search,
            request.previous_interaction_id is not None,
            request.video_url is not None,
            bool(request.reference_images),
            request.include_text,
        ])
        if has_nano_opts:
            prompt = request.prompt
            if request.negative_prompt:
                prompt = f"{prompt}\nAvoid: {request.negative_prompt}"
            nb_res = run_nano_banana(
                client=ai_client,
                prompt=prompt,
                model=request.model,
                aspect_ratio=request.aspect_ratio,
                image_size=request.image_size,
                thinking_level=request.thinking_level,
                use_search_grounding=request.use_search_grounding,
                use_image_search=request.use_image_search,
                previous_interaction_id=request.previous_interaction_id,
                video_url=request.video_url,
                reference_images=request.reference_images or (),
                include_text=request.include_text,
            )
            image_data = _encode_pil_images(nb_res["images"])
            return {
                "success": True,
                "images": image_data,
                "count": len(image_data),
                "text": nb_res["text"],
                "thought_signatures": nb_res["thought_signatures"],
                "interaction_id": nb_res["interaction_id"],
                "grounding_sources": nb_res["grounding_sources"],
            }

        images = generate_image(
            client=ai_client,
            prompt=request.prompt,
            aspect_ratio=request.aspect_ratio,
            model=request.model,
            number_of_images=request.number_of_images,
            negative_prompt=request.negative_prompt,
            image_size=request.image_size,
        )
        image_data = _encode_pil_images(images)
        return {
            "success": True,
            "images": image_data,
            "count": len(images),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/images/nano-banana")
def nano_banana_endpoint(request: NanoBananaRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Full Nano Banana Interactions API endpoint with grounding, thinking, and multi-turn support."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")

    try:
        nb_res = run_nano_banana(
            client=ai_client,
            prompt=request.prompt,
            model=request.model,
            aspect_ratio=request.aspect_ratio,
            image_size=request.image_size,
            thinking_level=request.thinking_level,
            use_search_grounding=request.use_search_grounding,
            use_image_search=request.use_image_search,
            previous_interaction_id=request.previous_interaction_id,
            video_url=request.video_url,
            reference_images=request.reference_images or (),
            include_text=request.include_text,
        )
        image_data = _encode_pil_images(nb_res["images"])
        return {
            "success": True,
            "images": image_data,
            "count": len(image_data),
            "text": nb_res["text"],
            "thought_signatures": nb_res["thought_signatures"],
            "interaction_id": nb_res["interaction_id"],
            "grounding_sources": nb_res["grounding_sources"],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/images/edit")
def edit_image_endpoint(request: ImageEditRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Edit an image using Gemini's image editing capabilities."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        import base64
        from io import BytesIO
        
        # Decode base64 image
        image_data = base64.b64decode(request.image_base64.split(",")[1] if "," in request.image_base64 else request.image_base64)
        source_image = Image.open(BytesIO(image_data))
        
        # Edit the image
        edited_images = edit_image_with_gemini(
            client=ai_client,
            image=source_image,
            prompt=request.prompt,
            number_of_images=request.number_of_images
        )
        
        # Convert edited images to base64
        result_images = []
        for i, img in enumerate(edited_images):
            buffered = BytesIO()
            img.save(buffered, format="JPEG")
            img_base64 = base64.b64encode(buffered.getvalue()).decode()
            result_images.append({
                "index": i,
                "data": f"data:image/jpeg;base64,{img_base64}",
                "format": "jpeg"
            })
        
        return {
            "success": True,
            "images": result_images,
            "count": len(edited_images)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/images/generate-with-reference")
def generate_with_reference_endpoint(request: ImageReferenceGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate images using a reference image for style guidance."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        import base64
        from io import BytesIO
        
        # Decode base64 reference image
        ref_data = base64.b64decode(request.reference_image_base64.split(",")[1] if "," in request.reference_image_base64 else request.reference_image_base64)
        reference_image = Image.open(BytesIO(ref_data))
        
        # Generate images with reference
        images = generate_with_reference_image(
            client=ai_client,
            prompt=request.prompt,
            reference_image=reference_image,
            aspect_ratio=request.aspect_ratio,
            number_of_images=request.number_of_images
        )
        
        # Convert to base64
        result_images = []
        for i, img in enumerate(images):
            buffered = BytesIO()
            img.save(buffered, format="JPEG")
            img_base64 = base64.b64encode(buffered.getvalue()).decode()
            result_images.append({
                "index": i,
                "data": f"data:image/jpeg;base64,{img_base64}",
                "format": "jpeg"
            })
        
        return {
            "success": True,
            "images": result_images,
            "count": len(images)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/images/batch-generate")
def batch_generate_endpoint(request: ImageBatchGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate images for multiple prompts in batch."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        import base64
        from io import BytesIO
        
        # Generate images for all prompts
        batch_results = batch_generate_images(
            client=ai_client,
            prompts=request.prompts,
            aspect_ratio=request.aspect_ratio,
            model=request.model,
            number_of_images=request.number_of_images,
            image_size=request.image_size,
        )
        
        # Convert all results to base64
        all_results = []
        for prompt_images in batch_results:
            prompt_result = []
            for i, img in enumerate(prompt_images):
                buffered = BytesIO()
                img.save(buffered, format="JPEG")
                img_base64 = base64.b64encode(buffered.getvalue()).decode()
                prompt_result.append({
                    "index": i,
                    "data": f"data:image/jpeg;base64,{img_base64}",
                    "format": "jpeg"
                })
            all_results.append({
                "images": prompt_result,
                "count": len(prompt_images)
            })
        
        return {
            "success": True,
            "results": all_results,
            "total_prompts": len(request.prompts)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# DOCUMENT GENERATION ENDPOINTS
# ============================================================================

@app.post("/documents/generate")
def generate_document_endpoint(request: DocumentGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate document content."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        content = generate_document_content(
            client=ai_client,
            topic=request.topic,
            length=request.length,
            style=request.style,
            target_audience=request.target_audience,
            include_citations=request.include_citations
        )
        
        return {
            "success": True,
            "content": content,
            "topic": request.topic,
            "length": request.length,
            "style": request.style
        }
    except ServerError as e:
        error_msg = f"Google API server error: {e.message if hasattr(e, 'message') else str(e)}"
        print(f"❌ Document generation server error: {error_msg}")
        raise HTTPException(
            status_code=503,
            detail=f"Document generation service temporarily unavailable. Please try again in a moment."
        )
    except ClientError as e:
        error_msg = f"Invalid request: {e.message if hasattr(e, 'message') else str(e)}"
        print(f"❌ Document generation client error: {error_msg}")
        raise HTTPException(status_code=400, detail=error_msg)
    except APIError as e:
        error_msg = f"API error: {e.message if hasattr(e, 'message') else str(e)}"
        print(f"❌ Document generation API error: {error_msg}")
        raise HTTPException(status_code=502, detail=f"API error: {error_msg}")
    except Exception as e:
        error_msg = str(e)
        print(f"❌ Document generation error: {error_msg}")
        raise HTTPException(status_code=500, detail=f"Unexpected error: {error_msg}")


@app.post("/documents/analyze")
def analyze_document_endpoint(content: str, ai_client: genai.Client = Depends(get_gemini_client)):
    """Analyze document content."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        analysis = analyze_document(ai_client, content)
        
        return {
            "success": True,
            "analysis": {
                "readability_score": analysis.readability_score,
                "main_topics": analysis.main_topics,
                "key_points": analysis.key_points,
                "suggested_improvements": analysis.suggested_improvements,
                "target_audience": analysis.target_audience,
                "tone": analysis.tone
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/documents/summarize")
def summarize_document_endpoint(request: DocumentSummarizeRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Summarize document content."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        summary = summarize_document(
            client=ai_client,
            content=request.content,
            length=request.length
        )
        return {"success": True, "summary": summary, "length": request.length}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/documents/expand")
def expand_document_endpoint(request: DocumentExpandRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Expand document with more detail."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        expanded = expand_document(
            client=ai_client,
            content=request.content,
            expansion_factor=request.expansion_factor,
            focus_areas=request.focus_areas
        )
        return {"success": True, "expanded_content": expanded}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/documents/translate")
def translate_document_endpoint(request: DocumentTranslateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Translate document to another language."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        translated = translate_document(
            client=ai_client,
            content=request.content,
            target_language=request.target_language,
            preserve_formatting=request.preserve_formatting
        )
        return {
            "success": True,
            "translated_content": translated,
            "target_language": request.target_language
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/documents/improve")
def improve_document_endpoint(request: DocumentImproveRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Improve document based on specified criteria."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        improved = improve_document(
            client=ai_client,
            content=request.content,
            improvements=request.improvements
        )
        return {"success": True, "improved_content": improved}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/documents/research")
def research_document_endpoint(request: DocumentResearchRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate document with web research."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        content = generate_with_research(
            client=ai_client,
            topic=request.topic,
            use_grounding=request.use_grounding
        )
        return {"success": True, "content": content, "topic": request.topic}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/documents/transcribe")
async def transcribe_audio_endpoint(
    file: UploadFile = File(...),
    mode: str = Form(default="smart"),
    language_codes: str = Form(default=""),
    custom_vocabulary: str = Form(default=""),
    diarize: bool = Form(default=False),
    word_timestamps: bool = Form(default=False),
    title: str = Form(default=""),
    ai_client: genai.Client = Depends(get_gemini_client),
):
    """Transcribe an uploaded audio file with Gemini 3.5 Transcribe."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")

    if mode not in ("smart", "verbatim"):
        raise HTTPException(status_code=400, detail="mode must be 'smart' or 'verbatim'")

    languages = [c.strip() for c in language_codes.split(",") if c.strip()]
    vocabulary = [v.strip() for v in custom_vocabulary.split(",") if v.strip()]

    suffix = _os.path.splitext(file.filename or "")[1] or ".mp3"
    contents = await file.read()
    with tempfile.NamedTemporaryFile(mode="wb", suffix=suffix, delete=False) as tmp:
        tmp.write(contents)
        tmp_path = tmp.name

    try:
        # These three endpoints must stay async (they await file.read()), so the
        # blocking model call is pushed to a worker thread explicitly. Left on
        # the event loop it froze every other request for the call's duration.
        result = await run_in_threadpool(
            transcribe_audio,
            client=ai_client,
            audio_path=tmp_path,
            mime_type=file.content_type,
            mode=mode,
            language_codes=languages or None,
            custom_vocabulary=vocabulary or None,
            diarize=diarize,
            word_timestamps=word_timestamps,
        )
        markdown_doc = await run_in_threadpool(
            transcript_to_markdown,
            result,
            title=title or _os.path.splitext(file.filename or "Transcript")[0] or "Transcript",
        )
        return {
            "success": True,
            "text": result["text"],
            "markdown": markdown_doc,
            "words": result["words"],
            "speakers": result["speakers"],
            "mode": result["mode"],
            "model": result["model"],
            "filename": file.filename,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ServerError as e:
        print(f"❌ Transcription server error: {e}")
        raise HTTPException(
            status_code=503,
            detail="Transcription service temporarily unavailable. Please try again in a moment."
        )
    except ClientError as e:
        raise HTTPException(status_code=400, detail=f"Invalid transcription request: {e}")
    except APIError as e:
        raise HTTPException(status_code=502, detail=f"API error: {e}")
    except Exception as e:
        print(f"❌ Transcription error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# CODE GENERATION ENDPOINTS
# ============================================================================

@app.post("/code/generate")
def generate_code_endpoint(request: CodeGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate code based on requirements."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        code = generate_code(
            client=ai_client,
            requirements=request.requirements,
            language=request.language,
            style=request.style,
            include_tests=request.include_tests,
            include_comments=request.include_comments,
            max_complexity=request.max_complexity
        )
        
        return {
            "success": True,
            "code": code,
            "language": request.language,
            "style": request.style
        }
    except ServerError as e:
        error_msg = f"Google API server error: {e.message if hasattr(e, 'message') else str(e)}"
        print(f"❌ Code generation server error: {error_msg}")
        raise HTTPException(
            status_code=503,
            detail=f"Code generation service temporarily unavailable. Please try again in a moment."
        )
    except ClientError as e:
        error_msg = f"Invalid request: {e.message if hasattr(e, 'message') else str(e)}"
        print(f"❌ Code generation client error: {error_msg}")
        raise HTTPException(status_code=400, detail=error_msg)
    except APIError as e:
        error_msg = f"API error: {e.message if hasattr(e, 'message') else str(e)}"
        print(f"❌ Code generation API error: {error_msg}")
        raise HTTPException(status_code=502, detail=f"API error: {error_msg}")
    except Exception as e:
        error_msg = str(e)
        print(f"❌ Code generation error: {error_msg}")
        raise HTTPException(status_code=500, detail=f"Unexpected error: {error_msg}")


@app.post("/code/review")
def review_code_endpoint(request: CodeReviewRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Review code for issues and improvements."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        # Note: review_code doesn't use language param - it's for structured output
        review = review_code(ai_client, request.code)
        
        return {
            "success": True,
            "review": {
                "issues": review.issues,
                "suggestions": review.suggestions,
                "security_concerns": review.security_concerns,
                "performance_notes": review.performance_notes,
                "rating": review.rating
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/code/explain")
def explain_code_endpoint(request: CodeExplainRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Explain what code does."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        explanation = explain_code(
            client=ai_client,
            code=request.code,
            detail_level=request.detail_level
        )
        return {"success": True, "explanation": explanation}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/code/refactor")
def refactor_code_endpoint(request: CodeRefactorRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Refactor code according to specified goals."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        refactored = refactor_code(
            client=ai_client,
            code=request.code,
            goals=request.goals
        )
        return {"success": True, "refactored_code": refactored}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/code/convert")
def convert_code_endpoint(request: CodeConvertRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Convert code from one language to another."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        converted = convert_code(
            client=ai_client,
            code=request.code,
            source_lang=request.source_lang,
            target_lang=request.target_lang
        )
        return {
            "success": True,
            "converted_code": converted,
            "source_lang": request.source_lang,
            "target_lang": request.target_lang
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/code/tests")
def generate_tests_endpoint(request: CodeTestsRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate unit tests for code."""
    if not ai_client:
        raise HTTPException(status_code=503, detail="AI client not initialized")
    
    try:
        tests = generate_tests(
            client=ai_client,
            code=request.code,
            test_framework=request.test_framework
        )
        return {
            "success": True,
            "tests": [
                {
                    "test_name": t.test_name,
                    "test_code": t.test_code,
                    "description": t.description
                }
                for t in tests
            ],
            "framework": request.test_framework
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/code/execute")
def execute_code_endpoint(request: CodeExecuteRequest):
    """Execute Python code and return results."""
    try:
        result = execute_code(
            code=request.code,
            timeout=request.timeout
        )
        return_code = result.get("returncode", -1)
        timed_out = result.get("timed_out", False)
        return {
            "success": (return_code == 0) and not timed_out,
            "stdout": result.get("stdout", ""),
            "stderr": result.get("stderr", ""),
            "return_code": return_code,
            "timed_out": timed_out,
            "execution_time": result.get("execution_time"),
            "error": result.get("stderr") if return_code != 0 else None,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/code/validate")
def validate_code_endpoint(request: CodeValidateRequest):
    """Validate code syntax without executing."""
    try:
        result = validate_syntax(
            code=request.code,
            language=request.language
        )
        return {
            "success": True,
            "valid": result["valid"],
            "errors": result.get("errors", [])
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# RESEARCH PLATFORM ENDPOINTS
# ============================================================================

@app.post("/research/query")
def research_query_endpoint(request: ResearchRequest, gemini_key: str = Depends(get_gemini_key)):
    """Process research platform queries (BYOK: uses the caller's cached platform)."""
    research_platform = _get_platform(gemini_key)

    try:
        if request.request_type == "research":
            if not request.query:
                raise HTTPException(status_code=400, detail="Query required for research type")
            result = research_platform.process_request("research", query=request.query)
            return {"success": True, "response": result.get("response", "")}
        
        elif request.request_type == "rag_query":
            if not request.question:
                raise HTTPException(status_code=400, detail="Question required for rag_query type")
            result = research_platform.process_request("rag_query", question=request.question)
            return {"success": True, "answer": result.get("answer", "")}
        
        elif request.request_type == "chat":
            if not request.message:
                raise HTTPException(status_code=400, detail="Message required for chat type")
            result = research_platform.process_request("chat", message=request.message)
            return {"success": True, "response": result.get("response", "")}
        
        else:
            raise HTTPException(status_code=400, detail=f"Unknown request type: {request.request_type}")
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# SEARCH / KNOWLEDGE TOOLS (from main.py)
# ============================================================================

class SearchRequest(BaseModel):
    """Generic search request."""
    query: str
    max_results: int = Field(default=5, ge=1, le=50)


class WikipediaRequest(BaseModel):
    """Wikipedia lookup."""
    query: str


class GroundedQueryRequest(BaseModel):
    """Gemini Google-Search-grounded query."""
    query: str


@app.post("/research/arxiv")
def search_arxiv_endpoint(request: SearchRequest):
    """Search arXiv for academic papers."""
    try:
        raw = search_arxiv(request.query, request.max_results)
        return {"success": True, "results": json.loads(raw)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/research/pubmed")
def search_pubmed_endpoint(request: SearchRequest):
    """Search PubMed for medical papers with full article details."""
    try:
        raw = search_pubmed(request.query, request.max_results)
        articles = json.loads(raw)
        return {"success": True, "articles": articles}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/research/wikipedia")
def search_wikipedia_endpoint(request: WikipediaRequest):
    """Fetch a Wikipedia article summary + content."""
    try:
        raw = search_wikipedia(request.query)
        return {"success": True, "article": json.loads(raw)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/research/grounded")
def grounded_query_endpoint(request: GroundedQueryRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Answer a query using Gemini with Google Search grounding."""
    try:
        result = research_with_grounding(request.query, client=ai_client)
        return {"success": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class MapsQueryRequest(BaseModel):
    """Gemini Google-Maps-grounded location query."""
    query: str
    latitude:  Optional[float] = Field(default=None, ge=-90,  le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


@app.post("/research/maps")
def maps_query_endpoint(request: MapsQueryRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Answer a location query using Gemini with Google Maps grounding.

    Coordinates are optional; supply both or neither. They mainly affect
    "near me" style phrasing - a named-place query works without them.
    """
    if (request.latitude is None) != (request.longitude is None):
        raise HTTPException(
            status_code=422,
            detail="Provide both latitude and longitude, or neither.",
        )
    try:
        result = search_google_maps(
            request.query,
            latitude=request.latitude,
            longitude=request.longitude,
            client=ai_client,
        )
        return {"success": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# RAG ENDPOINTS (deeper exposure of RAGSystem)
# ============================================================================

class RagAddDocumentsRequest(BaseModel):
    """Add documents to the in-memory knowledge base."""
    documents: List[str]
    titles:  Optional[List[str]] = None
    sources: Optional[List[str]] = None


class RagRetrievalRequest(BaseModel):
    """Retrieve top-k documents for a query."""
    query: str
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)


class RagAnswerRequest(BaseModel):
    """Answer a question using RAG over the in-memory KB."""
    question: str
    top_k: int = Field(default=5, ge=1, le=20)


# Per-key cache of research platforms (BYOK). Building an AIResearchPlatform is
# heavy (RAG + orchestrator + assistant), and RAG's knowledge base and the
# assistant's chat history live in-memory on the instance — so we cache one per
# API key. State persists across requests for the same user while the server is
# warm; it resets on restart/cold-start, which is fine.
_platform_cache: Dict[str, AIResearchPlatform] = {}


def _get_platform(gemini_key: str) -> AIResearchPlatform:
    platform = _platform_cache.get(gemini_key)
    if platform is None:
        try:
            platform = AIResearchPlatform(api_key=gemini_key)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Research platform init failed: {e}")
        _platform_cache[gemini_key] = platform
    return platform


def _require_rag(gemini_key: str):
    rag = _get_platform(gemini_key).rag
    if rag is None:
        raise HTTPException(
            status_code=503,
            detail="RAG system unavailable for this API key (file search may not be enabled on it).",
        )
    return rag


@app.post("/rag/documents")
def rag_add_documents(request: RagAddDocumentsRequest, gemini_key: str = Depends(get_gemini_key)):
    """Chunk, embed, and add documents to the RAG knowledge base."""
    rag = _require_rag(gemini_key)
    try:
        added = rag.add_documents(request.documents, titles=request.titles, sources=request.sources)
        stats = rag.stats()
        return {"success": True, "added": added, "total": stats["document_count"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/rag/documents")
def rag_stats(gemini_key: str = Depends(get_gemini_key)):
    """Return current RAG KB stats."""
    rag = _require_rag(gemini_key)
    return rag.stats()


@app.delete("/rag/documents")
def rag_clear(gemini_key: str = Depends(get_gemini_key)):
    """Clear the in-memory RAG KB."""
    rag = _require_rag(gemini_key)
    rag.documents = []
    rag.embeddings = []
    return {"success": True, "document_count": 0}


@app.post("/rag/pdf")
async def rag_upload_pdf(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    source: str = Form(default=""),
    gemini_key: str = Depends(get_gemini_key),
):
    """Upload a PDF, extract + chunk + embed its content into the RAG KB."""
    rag = _require_rag(gemini_key)
    try:
        pdf_bytes = await file.read()
        added = rag.add_pdf(pdf_bytes, title=title or file.filename or "", source=source)
        stats = rag.stats()
        return {"success": True, "added": added, "total": stats["document_count"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/rag/retrieve")
def rag_retrieve(request: RagRetrievalRequest, gemini_key: str = Depends(get_gemini_key)):
    """Retrieve the top-k matching chunks with similarity scores."""
    rag = _require_rag(gemini_key)
    try:
        results = rag.query(request.query, top_k=request.top_k, min_score=request.min_score)
        return {"success": True, "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/rag/answer")
def rag_answer(request: RagAnswerRequest, gemini_key: str = Depends(get_gemini_key)):
    """Answer a question with RAG-augmented generation, returning sources."""
    rag = _require_rag(gemini_key)
    try:
        result = rag.answer_question(request.question, top_k=request.top_k)
        return {"success": True, "answer": result["answer"], "sources": result["sources"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# MUSIC GENERATION (Lyria 3)
# ============================================================================

class MusicImageInput(BaseModel):
    data: str = Field(..., description="Base64-encoded image bytes (no data: prefix)")
    mime_type: str = Field(default="image/jpeg", description="Image MIME type, e.g. image/jpeg or image/png")


class MusicGenerateRequest(BaseModel):
    prompt: str = Field(..., description="Text description of the music to generate")
    model: str = Field(default="lyria-3-clip-preview", description="lyria-3-clip-preview (30s) or lyria-3-pro-preview (full song)")
    output_format: str = Field(default="mp3", description="mp3 (both models) or wav (Pro only)")
    images: Optional[List[MusicImageInput]] = Field(default=None, description="Up to 10 inspiration images (Pro model)")


class Lyria35Request(BaseModel):
    """Generate a song with Lyria 3.5."""
    prompt: str = Field(..., min_length=1, description="What to compose. Genre, instruments, BPM, key, mood and structure all help.")
    images: Optional[List[MusicImageInput]] = Field(
        default=None,
        description=f"Up to {LYRIA_MAX_IMAGES} inspiration images; the model composes from their mood and colour.",
    )


@app.post("/music/lyria35")
def lyria35_generate_endpoint(
    request: Lyria35Request,
    ai_client: genai.Client = Depends(get_gemini_client),
):
    """Generate a full-length song with Lyria 3.5.

    Separate from /music/generate because 3.5 runs through the Interactions
    API while the Lyria 3 models use generate_content. Returns the parsed
    song structure alongside the audio.
    """
    images = (
        [{"data": i.data, "mime_type": i.mime_type} for i in request.images]
        if request.images else None
    )
    try:
        return {"success": True, **generate_music_35(request.prompt, images=images, client=ai_client)}
    except ValueError as e:
        # Safety-filter rejections and bad input: the caller can fix these, so
        # 400 rather than 500.
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Lyria 3.5 generation failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/music/lyria35/metadata")
def lyria35_metadata_endpoint():
    """What this deployment can actually do, for the UI to render.

    Deliberately reports measured behaviour rather than the published guide:
    the documented lyria-3.5-clip-preview and lyria-3.5-pro-preview ids 404
    on this API, and response_format did not yield WAV.
    """
    return {
        "success": True,
        "model": LYRIA_35_MODEL,
        "max_images": LYRIA_MAX_IMAGES,
        "output_formats": ["mp3"],
        "sample_rate": 44100,
        "channels": 2,
        "typical_duration_seconds": [60, 180],
        "duration_is_promptable": True,
        "watermark": "SynthID",
        "single_turn_only": True,
        "prompt_guide": {
            "genre": ["lo-fi hip hop", "jazz fusion", "cinematic orchestral", "synthwave"],
            "instruments": ["Fender Rhodes piano", "slide guitar", "TR-808 drum machine", "upright bass"],
            "bpm": "e.g. 85 BPM, or 'slow tempo around 70 BPM'",
            "key": "e.g. in G major, D minor",
            "mood": ["nostalgic", "aggressive", "ethereal", "dreamy"],
            "section_tags": ["[Intro]", "[Verse]", "[Chorus]", "[Bridge]", "[Outro]"],
            "timestamps": "[0:00 - 0:10] Intro: soft lo-fi beat with vinyl crackle.",
            "instrumental": "Add 'Instrumental only, no vocals.'",
            "language": "Prompt in the language you want the lyrics sung in.",
        },
    }


@app.post("/music/generate")
def music_generate_endpoint(request: MusicGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate music with Lyria 3. Returns base64-encoded audio and lyrics."""
    try:
        images = (
            [{"data": img.data, "mime_type": img.mime_type} for img in request.images]
            if request.images
            else None
        )
        result = generate_music(
            prompt=request.prompt,
            model=request.model,
            output_format=request.output_format,
            images=images,
            client=ai_client,
        )
        if result.get("audio_base64") is None:
            raise HTTPException(status_code=500, detail="No audio returned by the model")
        return {
            "success": True,
            "audio_base64": result["audio_base64"],
            "mime_type": result["mime_type"],
            "lyrics": result["lyrics"],
            "model_used": result["model_used"],
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# MUSIC — LYRIA REALTIME (interactive streaming)
# ============================================================================

@app.get("/music/realtime/metadata")
def music_realtime_metadata_endpoint():
    """Static metadata for the Lyria RealTime UI (scales, modes, config ranges)."""
    return {"success": True, **realtime_metadata()}


@app.websocket("/music/realtime/ws")
async def music_realtime_ws(websocket: WebSocket):
    """Bridge a browser WebSocket to a Lyria RealTime live-music session.

    Browser -> server (JSON text frames):
      {"type": "start",       "prompts": [...], "config": {...}}
      {"type": "set_prompts", "prompts": [{"text": str, "weight": float}, ...]}
      {"type": "set_config",  "config": {...}}
      {"type": "play"} | {"type": "pause"} | {"type": "stop"} | {"type": "reset"}

    Server -> browser:
      text frames  : {"type": "status"|"setup_complete"|"filtered"|"error", ...}
      binary frames: raw PCM audio (48 kHz, 16-bit, stereo, little-endian)
    """
    await websocket.accept()

    # BYOK: browsers can't set WS headers, so the key arrives as a query param.
    byok_key = (websocket.query_params.get("key") or "").strip()
    if not byok_key:
        await websocket.send_json({
            "type": "error",
            "message": "No Gemini API key provided. Add your key in Settings to use live music.",
        })
        await websocket.close()
        return

    client = get_realtime_client(api_key=byok_key)
    # Remember the last config so we can detect bpm/scale changes that need a
    # hard reset_context to take effect cleanly.
    last_config: dict = {}

    async def send_json(payload: dict):
        try:
            await websocket.send_json(payload)
        except Exception:
            pass

    try:
        async with client.aio.live.music.connect(model=LYRIA_REALTIME_MODEL) as session:
            await send_json({"type": "status", "state": "connecting"})

            async def pump_audio():
                """Forward audio chunks and notices from Gemini to the browser."""
                try:
                    async for message in session.receive():
                        if getattr(message, "setup_complete", None) is not None:
                            await send_json({"type": "setup_complete"})
                        filtered = getattr(message, "filtered_prompt", None)
                        if filtered is not None:
                            await send_json({
                                "type": "filtered",
                                "text": getattr(filtered, "text", None) or getattr(filtered, "filtered_reason", "") or str(filtered),
                            })
                        server_content = getattr(message, "server_content", None)
                        if server_content and getattr(server_content, "audio_chunks", None):
                            for chunk in server_content.audio_chunks:
                                if chunk.data:
                                    await websocket.send_bytes(chunk.data)
                except Exception as e:
                    await send_json({"type": "error", "message": f"stream ended: {e}"})

            audio_task = asyncio.create_task(pump_audio())

            try:
                while True:
                    raw = await websocket.receive_text()
                    try:
                        msg = json.loads(raw)
                    except json.JSONDecodeError:
                        await send_json({"type": "error", "message": "invalid JSON control message"})
                        continue

                    mtype = msg.get("type")

                    if mtype in ("start", "set_prompts"):
                        prompts = build_weighted_prompts(msg.get("prompts"))
                        if prompts:
                            await session.set_weighted_prompts(prompts=prompts)

                    if mtype in ("start", "set_config"):
                        incoming = msg.get("config") or {}
                        cfg = build_generation_config(incoming)
                        await session.set_music_generation_config(config=cfg)
                        # bpm/scale changes only take effect after a context reset.
                        needs_reset = any(
                            field in incoming
                            and incoming.get(field) is not None
                            and incoming.get(field) != last_config.get(field)
                            for field in HARD_TRANSITION_FIELDS
                        )
                        last_config.update({k: v for k, v in incoming.items() if v is not None})
                        if mtype == "set_config" and needs_reset:
                            await session.reset_context()

                    if mtype in ("start", "play"):
                        await session.play()
                        await send_json({"type": "status", "state": "playing"})
                    elif mtype == "pause":
                        await session.pause()
                        await send_json({"type": "status", "state": "paused"})
                    elif mtype == "stop":
                        await session.stop()
                        await send_json({"type": "status", "state": "stopped"})
                    elif mtype == "reset":
                        await session.reset_context()
                        await send_json({"type": "status", "state": "reset"})
            finally:
                audio_task.cancel()
                try:
                    await audio_task
                except (asyncio.CancelledError, Exception):
                    pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        await send_json({"type": "error", "message": str(e)})
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


# ============================================================================
# SPEECH GENERATION (Gemini TTS)
# ============================================================================

class SpeechGenerateRequest(BaseModel):
    prompt: str = Field(
        ...,
        description="Text to speak. On 3.8 it is spoken verbatim: start a line with '(style)' to change delivery, "
        "and use inline tags only for momentary sounds (<sigh>, <short pause>).",
    )
    voice: str = Field(
        default="Kore",
        description="Prebuilt voice name, or on 3.8 a voice library id (en-gb-storyteller-1) or custom voice_... id",
    )
    model: str = Field(default=DEFAULT_TTS_MODEL, description="A Gemini TTS model id")
    style: Optional[str] = Field(
        default=None,
        description="Default delivery for the whole prompt, e.g. 'cold and commanding, speaking slowly'",
    )
    language: Optional[str] = Field(
        default=None,
        description="Optional BCP-47 code (e.g. fr-FR). The models auto-detect, so this only forces one.",
    )


class SpeakerVoice(BaseModel):
    speaker: str = Field(..., description="Speaker name (must match the prompt)")
    voice: str = Field(..., description="Voice for this speaker: prebuilt name, library id or voice_... id (3.8)")


class MultiSpeakerSpeechRequest(BaseModel):
    prompt: str = Field(..., description="Conversation text, one 'Name: line' (or 'Name (style): line') per turn")
    speakers: List[SpeakerVoice] = Field(..., description="1-2 speaker/voice mappings")
    model: str = Field(default=DEFAULT_MULTI_SPEAKER_MODEL, description="A Gemini TTS model id")


@app.get("/speech/voices")
def speech_voices_endpoint():
    """The 30 classic prebuilt voices and the TTS models. The full Extended
    Voice Library and custom voices come from /speech/voices/library and
    /speech/voices/custom, which need the caller's key."""
    return {
        "success": True,
        "voices": [{"name": name, "description": desc} for name, desc in TTS_VOICES.items()],
        "models": [
            {
                "id": model,
                "streaming": model in TTS_STREAMING_MODELS,
                "multi_speaker": model in TTS_MULTI_SPEAKER_MODELS,
                "deprecated": model in DEPRECATED_TTS_MODELS,
            }
            for model in TTS_MODELS
        ],
        "defaults": {
            "model": DEFAULT_TTS_MODEL,
            "multi_speaker_model": DEFAULT_MULTI_SPEAKER_MODEL,
            "voice": "Kore",
        },
        "max_speakers": TTS_MAX_SPEAKERS,
        "consent_phrase": CONSENT_PHRASE_EN,
        "sample_rate": 24000,
        "channels": 1,
        "multi_speaker_note": (
            "Write one line per turn as 'Name: text' or 'Name (style): text'. On the 3.8 "
            "models the text is spoken verbatim, so keep directions in the parentheses."
        ),
    }


@app.post("/speech/generate")
def speech_generate_endpoint(request: SpeechGenerateRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate single-speaker speech. Returns base64-encoded WAV audio."""
    try:
        result = generate_speech(
            prompt=request.prompt,
            voice=request.voice,
            model=request.model,
            language=request.language,
            client=ai_client,
            style=request.style,
        )
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (ServerError, ClientError, APIError) as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/speech/stream")
def speech_stream_endpoint(
    request: SpeechGenerateRequest,
    ai_client: genai.Client = Depends(get_gemini_client),
):
    """Stream speech audio as it is generated, as server-sent events.

    Only the 3.1+ TTS models support this, and it runs through the Interactions
    API. Chunks are raw PCM fragments of one continuous stream, base64-encoded
    - not standalone WAV files - so the client concatenates them and wraps the
    result once. Measured on gemini-3.8-flash-tts: first chunk at ~1.7s, 6.3s
    of audio delivered in 4.2s.

    Event data is JSON, one object per line:
      {"type":"audio","data":<base64 pcm>,"index":n}
      {"type":"done","chunks":n,"bytes":n}
      {"type":"error","message":str}
    """
    def event_stream():
        try:
            for event in stream_speech(
                prompt=request.prompt,
                voice=request.voice,
                model=request.model,
                language=request.language,
                client=ai_client,
                style=request.style,
            ):
                yield f"data: {json.dumps(event)}\n\n"
        except ValueError as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        except Exception as e:
            logger.error(f"Speech streaming failed: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            # Proxies buffer by default, which would hold the whole stream back.
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/speech/generate-multi")
def speech_generate_multi_endpoint(request: MultiSpeakerSpeechRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Generate multi-speaker (conversational) speech. Returns base64-encoded WAV audio."""
    try:
        result = generate_multi_speaker_speech(
            prompt=request.prompt,
            speakers=[s.model_dump() for s in request.speakers],
            model=request.model,
            client=ai_client,
        )
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (ServerError, ClientError, APIError) as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Voices: Extended Voice Library, Voice design, Voice replication ─────────

class VoiceDesignRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=200, description="Name shown in your voice list")
    description: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="Permanent traits only: age, gender, pitch, timbre, texture, accent, pacing. 1-2 sentences.",
    )
    gender: Optional[str] = Field(default=None, description="female, male or neutral")
    language_code: Optional[str] = Field(default=None, description="BCP-47, e.g. en-GB")
    model: Optional[str] = Field(default=None, description="Leave unset for the API default voice creation model")


def _voices_api_error(e: Exception) -> HTTPException:
    if isinstance(e, ValueError):
        return HTTPException(status_code=400, detail=str(e))
    # client.voices raises its own APIStatusError family (NotFoundError, ...),
    # which carry status_code rather than subclassing google.genai.errors.
    status_code = getattr(e, "status_code", None)
    if isinstance(status_code, int) and 400 <= status_code < 600:
        return HTTPException(status_code=status_code if status_code < 500 else 502, detail=str(e))
    if isinstance(e, ClientError):
        code = getattr(e, "code", None)
        status = code if isinstance(code, int) and 400 <= code < 500 else 400
        return HTTPException(status_code=status, detail=str(e))
    if isinstance(e, (ServerError, APIError)):
        return HTTPException(status_code=502, detail=str(e))
    logger.error(f"Voices API call failed: {e}", exc_info=True)
    return HTTPException(status_code=500, detail=str(e))


@app.get("/speech/voices/library")
def speech_voice_library_endpoint(
    type: Optional[str] = None,
    search: Optional[str] = None,
    gender: Optional[str] = None,
    language_code: Optional[str] = None,
    accent: Optional[str] = None,
    pitch: Optional[str] = None,
    page_size: int = 50,
    page_token: Optional[str] = None,
    ai_client: genai.Client = Depends(get_gemini_client),
):
    """One page of the Voices API. `type` is a comma list of prebuilt, prompted,
    replicated. When paging, keep the same filters as the call that returned
    the token."""
    try:
        types = [t.strip() for t in type.split(",") if t.strip()] if type else None
        page = tts_list_voices(
            ai_client,
            types=types,
            search=search,
            gender=gender,
            language_code=language_code,
            accent=accent,
            pitch=pitch,
            page_size=page_size,
            page_token=page_token,
        )
        return {"success": True, **page}
    except Exception as e:
        raise _voices_api_error(e)


@app.get("/speech/voices/custom")
def speech_custom_voices_endpoint(ai_client: genai.Client = Depends(get_gemini_client)):
    """Every designed and replicated voice stored in the caller's project."""
    try:
        return {"success": True, "voices": tts_list_custom_voices(ai_client)}
    except Exception as e:
        raise _voices_api_error(e)


@app.post("/speech/voices/design")
def speech_design_voice_endpoint(request: VoiceDesignRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Create a stored voice from a description. Returns it with sample audio."""
    try:
        voice = tts_design_voice(
            ai_client,
            display_name=request.display_name,
            description=request.description,
            gender=request.gender,
            language_code=request.language_code,
            model=request.model,
        )
        return {"success": True, "voice": voice}
    except Exception as e:
        raise _voices_api_error(e)


@app.post("/speech/voices/replicate")
async def speech_replicate_voice_endpoint(
    display_name: str = Form(...),
    consent_confirmed: bool = Form(...),
    source_audio: UploadFile = File(..., description="10-30 s of the speaker's natural speech"),
    consent_audio: UploadFile = File(..., description="The same speaker reading the consent statement"),
    model: Optional[str] = Form(default=None),
    ai_client: genai.Client = Depends(get_gemini_client),
):
    """Replicate a real speaker's voice. The caller must confirm the speaker is
    an adult who consented; Google also verifies the consent recording."""
    if not consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Confirm that the speaker is an adult who owns this voice and consented to replicating it.",
        )
    limit = MAX_VOICE_AUDIO_BYTES + 1
    source = await source_audio.read(limit)
    consent = await consent_audio.read(limit)
    try:
        voice = tts_replicate_voice(
            ai_client,
            display_name=display_name,
            source_audio=source,
            source_mime_type=source_audio.content_type or "",
            consent_audio=consent,
            consent_mime_type=consent_audio.content_type or "",
            model=model,
        )
        return {"success": True, "voice": voice}
    except Exception as e:
        raise _voices_api_error(e)


@app.get("/speech/voices/{voice_id}")
def speech_get_voice_endpoint(voice_id: str, ai_client: genai.Client = Depends(get_gemini_client)):
    """A stored custom voice; designed voices include their sample audio."""
    try:
        return {"success": True, "voice": tts_get_voice(ai_client, voice_id)}
    except Exception as e:
        raise _voices_api_error(e)


@app.delete("/speech/voices/{voice_id}")
def speech_delete_voice_endpoint(voice_id: str, ai_client: genai.Client = Depends(get_gemini_client)):
    """Permanently delete a stored custom voice."""
    try:
        tts_delete_voice(ai_client, voice_id)
        return {"success": True, "deleted": voice_id}
    except Exception as e:
        raise _voices_api_error(e)


# ============================================================================
# GEMINI LIVE — real-time voice conversation (Live API over WebSocket)
# ============================================================================

# gemini-3.1-flash-live-preview is superseded by the stable 3.8 Live models.
LIVE_MODELS = {
    "gemini-3.8-live": "3.8 Live (low latency)",
    "gemini-3.8-live-extended-thinking": "3.8 Live Extended Thinking (deeper reasoning)",
}
LIVE_MODEL = "gemini-3.8-live"
# Extended Thinking refuses to connect without a thinking level and rejects
# "minimal"; plain 3.8 Live rejects any thinking config at all.
LIVE_THINKING_MODELS = {"gemini-3.8-live-extended-thinking"}
LIVE_THINKING_LEVELS = {"low", "medium", "high"}
DEFAULT_LIVE_THINKING_LEVEL = "medium"
DEFAULT_LIVE_VOICE = "Puck"


@app.get("/speech/live/metadata")
def speech_live_metadata_endpoint():
    """Static metadata for the Gemini Live UI (model + selectable voices)."""
    return {
        "success": True,
        "model": LIVE_MODEL,
        "models": [{"id": model_id, "label": label} for model_id, label in LIVE_MODELS.items()],
        "thinking_models": sorted(LIVE_THINKING_MODELS),
        "thinking_levels": ["low", "medium", "high"],
        "default_thinking_level": DEFAULT_LIVE_THINKING_LEVEL,
        "default_voice": DEFAULT_LIVE_VOICE,
        "voices": [{"name": name, "description": desc} for name, desc in TTS_VOICES.items()],
        "input_sample_rate": 16000,
        "output_sample_rate": 24000,
    }


@app.websocket("/speech/live/ws")
async def speech_live_ws(websocket: WebSocket):
    """Bridge a browser WebSocket to a Gemini Live voice session (BYOK).

    Query params: key (required), model (one of LIVE_MODELS), voice,
    system (optional system instruction), thinking (low|medium|high; used only
    by models in LIVE_THINKING_MODELS).

    Browser -> server:
      binary frames : raw PCM audio (16 kHz, 16-bit, mono, little-endian) mic input
      text frames   : {"type": "text", "text": str}   — inject a typed message
                      {"type": "audio_end"}            — flush mic buffer (VAD)

    Server -> browser:
      binary frames : raw PCM audio (24 kHz, 16-bit, mono) model speech
      text frames   : {"type": "ready"} | {"type": "input_transcript", "text": ...}
                      {"type": "output_transcript", "text": ...} | {"type": "interrupted"}
                      {"type": "turn_complete"} | {"type": "error", "message": ...}
    """
    await websocket.accept()

    async def send_json(payload: dict):
        try:
            await websocket.send_json(payload)
        except Exception:
            pass

    # BYOK: browsers can't set WS headers, so the key arrives as a query param.
    byok_key = (websocket.query_params.get("key") or "").strip()
    if not byok_key:
        await send_json({
            "type": "error",
            "message": "No Gemini API key provided. Add your key in Settings to use Gemini Live.",
        })
        await websocket.close()
        return

    voice = (websocket.query_params.get("voice") or DEFAULT_LIVE_VOICE).strip()
    if voice not in TTS_VOICES:
        voice = DEFAULT_LIVE_VOICE
    system_instruction = (websocket.query_params.get("system") or "").strip()
    model = (websocket.query_params.get("model") or LIVE_MODEL).strip()
    if model not in LIVE_MODELS:
        model = LIVE_MODEL

    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
            )
        ),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    if system_instruction:
        config.system_instruction = types.Content(parts=[types.Part(text=system_instruction)])
    if model in LIVE_THINKING_MODELS:
        thinking = (websocket.query_params.get("thinking") or "").strip().lower()
        if thinking not in LIVE_THINKING_LEVELS:
            thinking = DEFAULT_LIVE_THINKING_LEVEL
        config.thinking_config = types.ThinkingConfig(thinking_level=thinking.upper())

    client = genai.Client(api_key=byok_key)

    try:
        async with client.aio.live.connect(model=model, config=config) as session:
            await send_json({"type": "ready", "voice": voice, "model": model})

            async def pump_from_gemini():
                """Forward model audio + transcripts from Gemini to the browser."""
                async for response in session.receive():
                    content = getattr(response, "server_content", None)
                    if content is None:
                        continue
                    # Model speech — send every audio part in the event.
                    model_turn = getattr(content, "model_turn", None)
                    if model_turn and getattr(model_turn, "parts", None):
                        for part in model_turn.parts:
                            inline = getattr(part, "inline_data", None)
                            if inline and inline.data:
                                try:
                                    await websocket.send_bytes(inline.data)
                                except Exception:
                                    return
                    in_tx = getattr(content, "input_transcription", None)
                    if in_tx and getattr(in_tx, "text", None):
                        await send_json({"type": "input_transcript", "text": in_tx.text})
                    out_tx = getattr(content, "output_transcription", None)
                    if out_tx and getattr(out_tx, "text", None):
                        await send_json({"type": "output_transcript", "text": out_tx.text})
                    if getattr(content, "interrupted", None) is True:
                        await send_json({"type": "interrupted"})
                    if getattr(content, "turn_complete", None) is True:
                        await send_json({"type": "turn_complete"})

            gemini_task = asyncio.create_task(pump_from_gemini())

            try:
                while True:
                    message = await websocket.receive()
                    if message.get("type") == "websocket.disconnect":
                        break
                    # Mic audio arrives as binary PCM 16 kHz frames.
                    if message.get("bytes") is not None:
                        await session.send_realtime_input(
                            audio=types.Blob(
                                data=message["bytes"],
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                    elif message.get("text") is not None:
                        try:
                            ctrl = json.loads(message["text"])
                        except json.JSONDecodeError:
                            continue
                        ctype = ctrl.get("type")
                        if ctype == "text" and ctrl.get("text"):
                            await session.send_realtime_input(text=ctrl["text"])
                        elif ctype == "audio_end":
                            await session.send_realtime_input(audio_stream_end=True)
            finally:
                gemini_task.cancel()
                try:
                    await gemini_task
                except (asyncio.CancelledError, Exception):
                    pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        await send_json({"type": "error", "message": str(e)})
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


# ============================================================================
# CSV DATA COMPLETION
# ============================================================================

class CsvAnalyzeRequest(BaseModel):
    """Analyze a CSV provided as raw string content."""
    csv_content: str


@app.post("/csv/analyze")
async def csv_analyze_endpoint(file: UploadFile = File(...), ai_client: genai.Client = Depends(get_gemini_client)):
    """Analyze an uploaded CSV for missing cells; generate completion questions."""
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="File must be a .csv")
    try:
        contents = await file.read()
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name
        try:
            raw = await run_in_threadpool(analyze_missing_data, tmp_path, ai_client)
            return {"success": True, "analysis": json.loads(raw)}
        finally:
            try:
                _os.unlink(tmp_path)
            except OSError:
                pass
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/csv/analyze-text")
def csv_analyze_text_endpoint(request: CsvAnalyzeRequest, ai_client: genai.Client = Depends(get_gemini_client)):
    """Analyze CSV content sent as a raw string (alternative to file upload)."""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(request.csv_content)
            tmp_path = tmp.name
        try:
            raw = analyze_missing_data(tmp_path, ai_client)
            return {"success": True, "analysis": json.loads(raw)}
        finally:
            try:
                _os.unlink(tmp_path)
            except OSError:
                pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# STANDALONE ORCHESTRATORS
# ============================================================================

class OrchestratorTaskRequest(BaseModel):
    """Single-task request for the standalone AgenticOrchestrator."""
    task: str


class AssistantChatRequest(BaseModel):
    """Chat message for the persistent ResearchAssistant session."""
    message: str


class ScoutPlanBuildRequest(BaseModel):
    """Scout → Plan → Build workflow request."""
    user_request: str
    codebase_root: str = "."
    documentation_urls: Optional[List[str]] = None


def _require_orchestrator(gemini_key: str):
    orch = _get_platform(gemini_key).orchestrator
    if orch is None:
        raise HTTPException(status_code=503, detail="Orchestrator unavailable for this API key")
    return orch


def _require_assistant(gemini_key: str):
    assistant = _get_platform(gemini_key).assistant
    if assistant is None:
        raise HTTPException(status_code=503, detail="Research assistant unavailable for this API key")
    return assistant


@app.post("/orchestrators/agentic")
def orchestrator_execute(request: OrchestratorTaskRequest, gemini_key: str = Depends(get_gemini_key)):
    """Run a one-shot task through the AgenticOrchestrator (tool-using Gemini agent)."""
    orch = _require_orchestrator(gemini_key)
    try:
        result = orch.execute_task(request.task)
        return {"success": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/orchestrators/agentic/stream")
def orchestrator_execute_stream(request: OrchestratorTaskRequest, gemini_key: str = Depends(get_gemini_key)):
    """Stream a research response as the orchestrator generates it."""
    orch = _require_orchestrator(gemini_key)

    def event_stream():
        try:
            for chunk in orch.stream_research_response(request.task):
                yield f"data: {json.dumps({'chunk': chunk})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# Streaming assistants are cached per key, like the research platforms: the
# conversation lives in previous_interaction_id on the instance.
_stream_assistant_cache: Dict[str, StreamingResearchAssistant] = {}


def _require_stream_assistant(gemini_key: str) -> StreamingResearchAssistant:
    assistant = _stream_assistant_cache.get(gemini_key)
    if assistant is None:
        assistant = StreamingResearchAssistant(genai.Client(api_key=gemini_key))
        _stream_assistant_cache[gemini_key] = assistant
    return assistant


@app.post("/orchestrators/assistant/chat/stream")
def assistant_chat_stream(
    request: AssistantChatRequest,
    gemini_key: str = Depends(get_gemini_key),
):
    """Stream the assistant's reply as server-sent events.

    Exists because the non-streaming endpoint cannot finish in time: a
    research answer that takes longer than roughly 64 seconds is cut off by
    the proxy as a 502. Streaming keeps bytes moving, so the same answer
    arrives, and the tool calls become visible while they happen instead of
    after.

    Event data is JSON, one object per line:
      {"type":"tool_call","name","arguments"}
      {"type":"tool_result","name","chars"}
      {"type":"text","delta"}
      {"type":"done","text"}
      {"type":"error","message"}
    """
    assistant = _require_stream_assistant(gemini_key)

    def event_stream():
        try:
            for event in assistant.stream_message(request.message):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error(f"Assistant stream failed: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            # Render and other proxies buffer by default, which would hold the
            # whole response back and reintroduce the timeout this fixes.
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/orchestrators/assistant/stream/reset")
def assistant_stream_reset(gemini_key: str = Depends(get_gemini_key)):
    """Forget the streaming assistant's conversation for this key."""
    _require_stream_assistant(gemini_key).reset()
    return {"success": True, "message": "Streaming assistant conversation reset"}


@app.post("/orchestrators/assistant/chat")
def assistant_chat(request: AssistantChatRequest, gemini_key: str = Depends(get_gemini_key)):
    """Send a message to the persistent ResearchAssistant chat session."""
    assistant = _require_assistant(gemini_key)
    try:
        response = assistant.send_message(request.message)
        return {"success": True, "response": response}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/orchestrators/assistant/history")
def assistant_history(gemini_key: str = Depends(get_gemini_key)):
    """Return the conversation history of the active assistant session."""
    try:
        stream_history = _require_stream_assistant(gemini_key).get_history()
        if stream_history:
            return {"history": stream_history}
        assistant = _require_assistant(gemini_key)
        return {"history": assistant.get_history()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/orchestrators/assistant/reset")
def assistant_reset(gemini_key: str = Depends(get_gemini_key)):
    """Start a fresh ResearchAssistant chat session (for this API key)."""
    try:
        from research_assistant import ResearchAssistant
        platform = _get_platform(gemini_key)
        platform.assistant = ResearchAssistant(platform.client)
        _require_stream_assistant(gemini_key).reset()
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/orchestrators/scout-plan-build")
def scout_plan_build_endpoint(
    request: ScoutPlanBuildRequest,
    gemini_key: str = Depends(get_gemini_key),
):
    """Run the full Scout → Plan → Build coding workflow with the caller's key."""
    try:
        orchestrator = ScoutPlanBuildOrchestrator(api_key=gemini_key)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Scout/Plan/Build init failed: {e}")
    try:
        result = orchestrator.execute(
            user_request=request.user_request,
            codebase_root=request.codebase_root,
            documentation_urls=request.documentation_urls,
        )
        # Pydantic objects → dicts so they JSON-encode
        scout_output = result.get("scout_output")
        execution_plan = result.get("execution_plan")
        return {
            "success": True,
            "scout_output": (
                scout_output.model_dump() if hasattr(scout_output, "model_dump") else scout_output
            ),
            "execution_plan": (
                execution_plan.model_dump() if hasattr(execution_plan, "model_dump") else execution_plan
            ),
            "build_results": result.get("build_results"),
            "elapsed_time": result.get("elapsed_time"),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




# ============================================================================
# ORCH5 — MULTI-TEAM ORCHESTRATION
# ============================================================================

class MultiTeamRequest(BaseModel):
    """Run a goal through the multi-team harness (orchestrator -> leads -> workers)."""
    goal: str = Field(..., min_length=1)


def _orch5_event_to_task_event(seq: int, raw: dict) -> dict:
    """Map a harness event onto the AgentEvent shape the frontend already renders.

    The harness reports plain dicts (it knows nothing about the API server), so
    the translation lives here rather than in agent_harness.
    """
    kind_map = {
        "agent_start":  "phase",
        "agent_step":   "agent_step",
        "tool_calls":   "phase",
        "file_written": "phase",
        "team_failed":  "phase",
        "synthesis":    "synthesis",
    }
    role = raw.get("agent_role") or "agent"
    return {
        "seq": seq,
        "timestamp": datetime.now().isoformat(),
        "kind": kind_map.get(raw.get("kind"), "phase"),
        "mode": "orch5",
        "phase": raw.get("phase") or role,
        # Every event carries its agent: in orch5 the interesting signal is
        # which of the ten agents is acting at a given moment, so a turn
        # marker without a name would waste the row.
        "agent_name": raw.get("agent_id"),
        "agent_role": role,
        "agent_origin": "dynamic",
        "subtask_id": raw.get("team_id"),
        "batch": None,
        "depends_on": [],
        "prompt": raw.get("prompt") or "",
        "response": raw.get("response") or "",
        "score": None,
        "duration_ms": raw.get("duration_ms") or 0,
    }


async def run_multi_team_task(task_id: str, goal: str, gemini_key: str):
    """Background runner: streams harness progress into task_store."""
    log_handler = TaskLogHandler(task_id)
    mega_logger = logging.getLogger("MegaAgenticSystem")
    mega_logger.addHandler(log_handler)

    started = datetime.now()
    try:
        task_store[task_id]["status"] = ExecutionStatus.RUNNING
        _persist_task(task_id)
        set_usage_label(f"task:{task_id}")

        counter = {"seq": 0}

        def on_event(raw: dict):
            entry = task_store.get(task_id)
            if entry is None:
                return
            counter["seq"] += 1
            entry["events"].append(_orch5_event_to_task_event(counter["seq"], raw))
            _persist_task(task_id, throttle=True)

        client = genai.Client(api_key=gemini_key)
        result = await run_multi_team(goal, client=client, on_event=on_event)

        # Agent cards from the agents that actually reported a completed step.
        # Cards count completed steps only. Every event now carries an agent
        # name, so counting all of them would inflate `steps` with turn markers.
        cards = {}
        for event in task_store[task_id]["events"]:
            name = event.get("agent_name")
            if not name or event.get("kind") != "agent_step":
                continue
            card = cards.setdefault(name, {
                "id": len(cards) + 1,
                "name": name,
                "role": event.get("agent_role") or "agent",
                "origin": "dynamic",
                "mode": "orch5",
                "steps": 0,
                "subtasks": [],
                "batch": None,
            })
            card["steps"] += 1
            team = event.get("subtask_id")
            if team and team not in card["subtasks"]:
                card["subtasks"].append(team)
        task_store[task_id]["agents"] = list(cards.values())

        elapsed = (datetime.now() - started).total_seconds()
        task_store[task_id].update({
            "status": ExecutionStatus.COMPLETED,
            "mode_used": "orch5",
            "quality_score": None,
            "execution_time": elapsed,
            "agents_involved": len(cards),
            "iterations": len(result.get("teams", [])),
            "output": result.get("report", ""),
            "outputs": result.get("outputs", []),
            "completed_at": datetime.now().isoformat(),
            "result": {"metadata": {
                "mode": "orch5",
                "teams": result.get("teams", []),
                "tasks": result.get("tasks", []),
            }},
        })
    except Exception as e:
        logger.error(f"orch5 task {task_id} failed: {e}", exc_info=True)
        task_store[task_id].update({
            "status": ExecutionStatus.FAILED,
            "error": str(e),
            "completed_at": datetime.now().isoformat(),
        })
    finally:
        mega_logger.removeHandler(log_handler)
        _persist_task(task_id)


@app.post("/orchestrators/multi-team", status_code=202)
def multi_team_endpoint(
    request: MultiTeamRequest,
    background_tasks: BackgroundTasks,
    gemini_key: str = Depends(get_gemini_key),
):
    """Start an orch5 run. Returns a task_id that polls like any other task.

    Deliberately reuses task_store and the /tasks/{id} + /tasks/{id}/logs
    endpoints so the existing timeline UI works against it unchanged.
    """
    task_id = str(uuid.uuid4())
    task_store[task_id] = {
        "task_id": task_id,
        "status": ExecutionStatus.PENDING,
        "description": request.goal,
        "complexity": "critical",
        "created_at": datetime.now().isoformat(),
        "completed_at": None,
        "result": None,
        "error": None,
        "logs": [],
        "agents": [],
        "events": [],
        "outputs": [],
        "kind": "orch5",
    }
    _persist_task(task_id)
    background_tasks.add_task(run_multi_team_task, task_id, request.goal, gemini_key)
    return {"task_id": task_id, "status": ExecutionStatus.PENDING, "mode_used": "orch5"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8010)
