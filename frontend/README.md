# Mega Agentic System - Frontend

Next.js 16 (App Router) + React 19 + Tailwind CSS v4 frontend for the Mega Agentic System AI orchestration platform.

## Features

- **Bring-Your-Own-Key (BYOK)**: Gemini API keys are stored only in the visitor's browser (`lib/api-key.ts`) and sent per request via `X-Gemini-Key` (or `?key=` on WebSockets).
- **Task Management & Workflows**: Create and monitor 13-mode orchestration tasks with live polling, agent activity cards, and system metrics.
- **Direct Gemini Interactions API Routes**: Client-facing Next.js API routes and helpers for Nano Banana 2.1 image generation (`app/api/images/nano-banana/route.ts`) and Omni video generation/polling (`lib/omni-video.ts`).
- **Full Feature Workbench**: Dedicated pages for Code, Documents & Transcription, Images, Videos, Film, Speech (TTS + Gemini Live), Music (Lyria 3 / 3.5 / RealTime), Research & RAG, Search, Orchestrators (`orch5`, streaming research assistant), Workflows, and CSV completion.
- **UI & Markdown**: shadcn/ui primitives, dark mode via `next-themes`, and rich markdown/Mermaid rendering.

## Getting Started

### Prerequisites

- Node.js **24.19+** (`engines.node >= 24.19.0` in `package.json`)
- npm

### Installation

```bash
cd frontend
npm install
```

### Environment Variables

Create a `.env.local` file in `frontend/`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8010
```

### Running the Frontend

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser and click **Add API Key** to configure your Gemini API key.

### Running the Backend

In a separate terminal:

```bash
cd backend
uv sync
uv run uvicorn api_server:app --reload --port 8010
```

The API server runs on `http://localhost:8010`.

## Project Structure

```text
frontend/
├── app/
│   ├── api/                 # Next.js API routes (e.g. images/nano-banana)
│   ├── code/                # Code generation, review, tests, execution
│   ├── csv/                 # CSV missing-data completion
│   ├── documents/           # Document generation, research, audio transcription
│   ├── film/                # Multi-scene film studio
│   ├── images/              # Nano Banana 2.1 image generation & editing
│   ├── music/               # Lyria 3 / 3.5 & Lyria RealTime music studio
│   ├── orchestrators/       # Multi-team orch5 & streaming research assistant
│   ├── rag/                 # Document & PDF knowledge base
│   ├── research/            # Academic & grounded web research
│   ├── search/              # Google Search & Maps grounding
│   ├── speech/              # Gemini 3.8 TTS, Voices Studio & Gemini Live
│   ├── videos/              # Gemini Omni 1.1 Flash video generation
│   ├── workflows/           # 13 orchestration workflow patterns
│   ├── layout.tsx           # Root layout with theme provider
│   └── page.tsx             # Main dashboard (Dashboard / Tasks / Metrics)
├── components/
│   ├── ui/                  # shadcn/ui primitives
│   └── ...                  # Task, metrics, voice studio, and workflow components
└── lib/
    ├── api.ts               # Typed FastAPI client (`apiClient`)
    ├── api-key.ts           # Browser BYOK storage
    ├── image-models.ts      # Nano Banana model constants & capability helpers
    ├── omni-video.ts        # Omni video Interactions API helpers
    └── ...                  # Music stream, WAV audio, and scene utilities
```

## API Integration

- FastAPI backend calls go through `apiClient` in [`lib/api.ts`](./lib/api.ts), which automatically attaches `X-Gemini-Key`.
- Direct Next.js Interactions API routes (such as `POST /api/images/nano-banana`) use `@google/genai` (`lib/server-gemini.ts`) with the caller's `X-Gemini-Key`.

## Development

- **Type-check**: `npx tsc --noEmit`
- **Lint**: `npm run lint`
- **Styling**: Tailwind CSS v4 with dark mode via `next-themes`.
