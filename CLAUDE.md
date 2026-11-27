# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository layout

Two deployable apps live side by side at the repo root; the many `.py`, `.md`, and `.html` files outside `backend/` and `frontend/` are scratch/experiments and should generally be ignored unless the user references them by name.

- `backend/` — Python FastAPI service ("Mega Agentic System") wrapping a Gemini-based multi-pattern agent orchestrator.
- `frontend/` — Next.js 16 (App Router) + React 19 + Tailwind v4 UI that talks to the backend.
- `start-servers.ps1` — convenience launcher; opens two PowerShell windows running backend (port 8010) and frontend (port 3000).

## Common commands

### Backend (run from `backend/`)
- Install deps: `uv sync`
- Dev server (auto-reload): `uv run uvicorn api_server:app --reload --host 0.0.0.0 --port 8010`
- Or: `uv run python api_server.py`
- Run a single test: `uv run pytest test_csv.py::<test_name>` (pytest is the test runner; suite is currently very thin — `test_csv.py`, `quick_test.py`)
- Standalone smoke test of the orchestrator: `uv run python quick_test.py`
- Required env var: `GEMINI_API_KEY` (some modules also accept `GOOGLE_API_KEY` via the `google-genai` SDK default).

### Frontend (run from `frontend/`)
- Install: `npm install`
- Dev: `npm run dev` (Next.js, port 3000)
- Production build: `npm run build` then `npm start`
- Lint: `npm run lint`
- Env: create `frontend/.env.local` with `NEXT_PUBLIC_API_URL=http://localhost:8010`

## Architecture

### Backend — Mega Agentic System

The core abstraction is `MegaAgenticSystem` in `backend/mega_agentic_system.py`. It is a single orchestrator that picks one of **13 execution modes** (`AgentMode` enum) per task — hierarchical, swarm, debate, negotiate, red_blue, reflective, meta_learning, background, socratic, plus the building-block patterns chain, routing, parallel and evaluator. Each mode is a private `_<mode>` method (`_hierarchical`, `_swarm`, …) that calls Gemini through `_call_model`. `execute(task)` selects a mode, runs it, and records an `ExecutionResult` (quality_score, mode_used, agents_involved, iterations). State is persisted to `mega_system_state.pkl` between API server runs; `load_state` merges saved metrics into the defaults, so a pickle written before a mode existed stays loadable.

Modes own their agents. `_swarm` samples the shared pool (`self.agents`), `_hierarchical` decomposes the task and mints a dedicated agent per sub-task — running them concurrently in dependency batches — and the rest declare their roles inline. There is no shared pre-allocated slice handed to every mode.

Every step is reported as a structured `AgentEvent` (agent identity and origin, phase, sub-task, batch, prompt, response, score, duration) via `self.events` and the optional `event_sink` callback. `api_server` streams those into `task_store` so the UI renders real agent activity rather than inferring it from log text.

`backend/api_server.py` is the public surface. It exposes the orchestrator at `POST /tasks` (executed in `BackgroundTasks`; status polled via `GET /tasks/{id}` and structured logs/agent cards via `GET /tasks/{id}/logs`) plus feature-specific endpoints for image generation (`/images/*` — `image_generation.py`, Nano Banana Interactions API including `/images/nano-banana`), document generation (`/documents/*` — `document_generation.py`), code generation (`/code/*` — `code_generation.py`), and a research/RAG platform (`/research/query` — `ai_research_platform.py`, `RAG_system.py`). `task_store` is the live in-memory copy; `task_persistence.py` mirrors each record to Supabase (`public.mega_tasks` in the `apps-shared` project, one jsonb row per task, RLS on with no policies, service key only) when `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are set, so results survive Render's restarts (free plan: every deploy and idle spin-down). Reads fall back to Supabase when a task is not in memory, and a task left `running` by an earlier process is reported as failed. Without those env vars it is memory-only. Save through `_persist_task` after changing a record.

Models used (defined in `main.py`): `gemini-4-hydrogen` (default; also agent_harness lead/worker), `gemini-4-carbon` (complex; agent_harness orchestrator), `gemini-4-neon` (`FRONTIER_MODEL`), `gemini-3.5-flash-lite` (lite), `gemini-embedding-001` / `gemini-embedding-2`. Gemini 4 models reject `thinking_level: "minimal"` (lightest is `low`); `_call_model` maps it. `gemini-decision-1` (`DECISION_MODEL`) scores orchestrator output in `MegaAgenticSystem._score_output` as a calibrated rubric score, falling back to the old LLM grader (`_score_output_llm`); it is called through `main.gemini_decide`, a REST wrapper for `POST /v1beta/decisions`, because `client.decisions` only exists in google-genai 3.x. Image gen (`image_generation.py`, Interactions API) defaults to `gemini-nano-banana-2.1`, with `gemini-3-pro-image` and `gemini-3.1-flash-lite-image` (1K only, no Search grounding) as options; Imagen is shut down. The frontend mirror of those ids is `frontend/lib/image-models.ts`. TTS defaults to `gemini-3.8-flash-tts` for both single- and multi-speaker (`speech_generation.py`; `gemini-3.8-flash-lite-tts` is the fast option, `gemini-3.1-flash-tts-preview` is kept as deprecated, and the 2.5 preview TTS models were removed ahead of their 2026-11-17 shutdown). Voices: the 30 prebuilt names work on every model; the Extended Voice Library ids (`en-gb-storyteller-1`) and custom `voice_...` ids from Voice design / Voice replication need 3.8. `client.voices` backs `/speech/voices/{library,custom,design,replicate,{id}}` and the Voices tab (`components/voice-studio.tsx`). Voice design must omit `model` (the API rejects Flash-Lite), and `client.voices` raises its own `APIStatusError` family (has `status_code`), not `google.genai.errors`. 3.8 speaks text verbatim, so all 3.8 speech (single, multi-speaker, streaming) goes through the Interactions API as per-turn `speech_metadata` (style, speaker), which needs `google-genai >= 2.25.0`. Prompts use `(style) text` lines (single) or `Name (style): text` (multi); angle-bracket tags are only for vocal events like `<sigh>` and `<short pause>`. Video is `gemini-omni-1.2-flash` (`OMNI_VIDEO_MODEL` in `frontend/lib/omni-video-options.ts`; 1.1 auto-routes to it from 2026-12-03; every Veo id is shut down). Clips run 3–15s, but first/last-frame interpolation, each extension turn, and requests with 2+ reference videos are capped at 10s (`omniDurationCap`), and extended videos at 30s total. Music: `lyria-3.5` (`lyria.py`), the `lyria-3-*` models (`main.generate_music`) and `lyria-realtime-exp` (`music_realtime.py`).

Text, structured JSON outputs, Google Search/Maps grounding, audio transcription, Nano Banana images (with thinking, web/image search grounding, multi-turn `previous_interaction_id`, video URLs, and up to 14 reference images), 3.8 TTS, Lyria 3.5, Omni video (`gemini-omni-1.2-flash`), and all agent orchestrators/assistants (`MegaAgenticSystem`, `agent_harness`, `ResearchAssistant`, `StreamingResearchAssistant`, `AgenticOrchestrator`, `build_scout_plan`, `RAGSystem`, `csv_data_completion_tool`) run on the **Interactions API** (`client.interactions.create` / `main.gemini_interact`, needing `google-genai >= 2.25.0`), with `main.extract_usage` supporting `response.usage` tokens directly. Dedicated APIs remain only where required: `embed_content` for embeddings (`RAG_system.py`), `generate_content` for `lyria-3-clip-preview`/`lyria-3-pro-preview` and deprecated `gemini-3.1-flash-tts-preview`, and WebSockets for Gemini Live (`/speech/live/ws` in `api_server.py`, bridging the Speech page's Live tab to `gemini-3.8-live` or `gemini-3.8-live-extended-thinking`; the latter requires a thinking level of low/medium/high, while plain 3.8 Live rejects any thinking config) and Lyria RealTime (`music_realtime.py`).

`backend/agent_harness/` is a separate system from `MegaAgenticSystem`: `AgentHarness` → `Team` → `Agent`, with a shared `TaskRegistry` and per-agent `MentalModel`. `agent_harness/service.py` wraps it for the API as orch5 (`POST /orchestrators/multi-team`), planning teams from the goal and returning the files workers wrote.

Agents only know old Gemini models from training, so `backend/genai_docs.py` fetches Google's live agent docs (llms.txt guidance, `latest-model.md`, the get-started first call; cached 12h, falling back to the committed `genai_docs_snapshot.md`, refreshed with `uv run python genai_docs.py`) and prepends them to the system prompt when a run is about Gemini/GenAI. `MegaAgenticSystem` sets `self._genai_docs` per `execute()` (an attribute, because modes fan out over thread pools); orch5 and Scout/Plan/Build call `set_topic()` once per run; code and document helpers check their own prompt via `with_genai_docs()`. Never add it to the shared `gemini_interact`, which also serves image and speech calls.

Cross-module knowledge: `api_server.py` imports concrete functions from each feature module — when adding a new capability, expose a plain function in its module then wire a Pydantic request model + endpoint in `api_server.py`, following the existing pattern (handle `ServerError`/`ClientError`/`APIError` from `google.genai.errors` separately).

### Frontend

Next.js App Router under `frontend/app/`:
- `app/page.tsx` — main dashboard (Dashboard / Tasks / Metrics tabs).
- Feature routes: `app/code/`, `app/documents/`, `app/images/`, `app/research/`, `app/workflows/` — each is a single `page.tsx` that calls the corresponding `/code`, `/documents`, etc. backend endpoints via `lib/api.ts`.
- `app/film/` — Film Studio (Script → Assets → Storyboard → Shoot), entirely in Next.js: `/api/film/breakdown` and `/api/film/storyboard` (structured JSON on `gemini-4-hydrogen`), Nano Banana for asset and frame images, Omni for one clip per scene via `lib/omni-scene.ts`. `/api/film/check` asks `gemini-decision-1` yes/no questions about a frame or clip (matches the shot, each character matches their reference image, right location, no generation defects) over REST, since `@google/genai` has no `decisions` client; the Storyboard auto-redraws a failing frame once and keeps the higher-scoring one, while the Shoot tab only reports on clips. Project persists in IndexedDB (`lib/film/store.ts`); tabs live in `components/film/`. Omni takes no voice input, so characters with a `voiceId` get their lines dubbed afterwards: `/api/film/dub` speaks them on `gemini-3.8-flash-tts` and mixes them over the clip at shot timecodes with ffmpeg (needs ffmpeg/ffprobe on PATH; not Vercel-serverless). Named voice presets come from `NEXT_PUBLIC_FILM_VOICES` in `.env.local` (`lib/film/voices.ts`).
- `lib/api.ts` is the single API client; all typed request/response shapes live there. Base URL comes from `NEXT_PUBLIC_API_URL`.
- `components/ui/` is shadcn/ui-style primitives; feature components (`task-form`, `task-list`, `task-detail`, `metrics-dashboard`, `workflow-*`) sit at `components/` root. Dark mode via `next-themes`.

CORS in `api_server.py` is currently `allow_origins=["*"]` (despite README claiming 3000-only) — keep this in mind when changing origins.

## Conventions

From `.cursorrules` (the project's authoritative frontend style guide):
- TypeScript everywhere; prefer `interface` over `type`; avoid enums (use const maps); use `satisfies`.
- Functional, declarative React; favor RSC, minimize `'use client'`; use Suspense and error boundaries.
- State: `useActionState` (not deprecated `useFormState`); `useFormStatus` with new `data`/`method`/`action`; use `nuqs` for URL state.
- Always `await` async runtime APIs: `cookies()`, `headers()`, `draftMode()`, `props.params`, `props.searchParams`.
- Naming: descriptive boolean prefixes (`isLoading`, `hasError`); event handlers prefixed `handle*`; directories lowercase-with-dashes; named exports for components.

`.editorconfig` enforces 4-space indent, CRLF, no trailing-whitespace trimming, no final newline — Windows-friendly defaults.

## Context7 docs lookup

The user has a global rule (`~/.claude/rules/context7.md`) to fetch library docs via `npx ctx7@latest` before answering library/framework questions. Follow it: `library <name> "<question>"` → pick `/org/project` ID → `docs <id> "<question>"`. Max 3 commands per question. Especially relevant here for `google-genai` (Python), `@google/genai` patterns, Next.js 16, React 19, Tailwind v4, shadcn/ui.
