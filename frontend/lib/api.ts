/**
 * API client for Mega Agentic System backend
 */

import { apiKeyHeader, getApiKey } from "./api-key";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8010";

export interface TaskCreate {
  description: string;
  complexity: "simple" | "moderate" | "complex" | "critical";
  preferred_mode?: string;
  quality_threshold?: number;
  max_iterations?: number;
  constraints?: Record<string, unknown>;
}

export interface TaskResponse {
  task_id: string;
  status: "pending" | "running" | "completed" | "failed";
  description: string;
  complexity: string;
  mode_used?: string;
  quality_score?: number;
  execution_time?: number;
  agents_involved?: number;
  iterations?: number;
  output?: string;
  error?: string;
  created_at: string;
  completed_at?: string;
  metadata: Record<string, unknown>;
  // Token usage for this task (populated once it completes).
  prompt_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
}

export interface TokenBucket {
  calls: number;
  prompt_tokens: number;
  output_tokens: number;
  thoughts_tokens: number;
  cached_tokens: number;
  total_tokens: number;
}

export interface TokenUsage {
  total: TokenBucket;
  by_model: Record<string, TokenBucket>;
  by_label: Record<string, TokenBucket>;
}

export interface SystemMetrics {
  total_executions: number;
  avg_quality: number;
  avg_execution_time: number;
  success_rate: number;
  mode_performance: Record<string, {
    executions: number;
    avg_quality: number;
    avg_time: number;
    success_rate: number;
  }>;
  recent_executions: Array<{
    task_id: string;
    mode: string;
    quality: number;
    time: number;
    agents: number;
  }>;
  // Cumulative token usage since server start (may be empty before any calls).
  token_usage?: TokenUsage;
}

export interface AgentMode {
  value: string;
  description: string;
  use_cases: string[];
}

export interface LogEvent {
  timestamp: string;
  level: string;
  message: string;
  event_type: "phase" | "plan" | "mode" | "question" | "answer" | "breakthrough" | "complete" | "warning" | "learning" | "agent" | "info";
}

export interface AgentCard {
  id: number;
  name: string;
  role: string;
  mode: string;
  /** Where this agent came from: minted per sub-task, drawn from the shared
   *  pool, or declared inline by the mode. */
  origin?: "dynamic" | "pool" | "inline";
  /** How many steps this agent actually executed. */
  steps?: number;
  /** Sub-task ids this agent owned (hierarchical mode). */
  subtasks?: string[];
  /** Dependency batch this agent ran in (hierarchical mode). */
  batch?: number | null;
}

/** One structured step taken by one agent.
 *
 *  Emitted directly by the orchestrator rather than inferred from log text,
 *  so phase, agent identity and batch are authoritative instead of guessed. */
export interface AgentEvent {
  seq: number;
  timestamp: string;
  kind: "decompose" | "agent_step" | "synthesis" | "score" | "phase";
  mode: string;
  phase: string;
  agent_name: string | null;
  agent_role: string | null;
  agent_origin: "dynamic" | "pool" | "inline" | null;
  subtask_id: string | null;
  batch: number | null;
  depends_on: string[];
  prompt: string;
  response: string;
  score: number | null;
  duration_ms: number;
}

/** A file written by an orch5 worker. The run's workspace is temporary and
 *  the host filesystem is ephemeral, so contents travel in the response. */
export interface AgentOutputFile {
  path: string;
  team: string;
  bytes: number;
  truncated: boolean;
  content: string;
}

export interface TaskLogs {
  task_id: string;
  status: string;
  logs: LogEvent[];
  agents: AgentCard[];
  events: AgentEvent[];
  outputs?: AgentOutputFile[];
}

/** Events from POST /orchestrators/assistant/chat/stream.
 *  Tool activity is surfaced so the UI can show what the assistant is doing
 *  while it does it, rather than only the final answer. */
export type AssistantStreamEvent =
  | { type: "tool_call"; name: string; arguments: string }
  | { type: "tool_result"; name: string; chars: number }
  | { type: "text"; delta: string }
  | { type: "done"; text: string }
  | { type: "error"; message: string };

/** One event from POST /speech/stream. Audio chunks are raw PCM fragments of a
 *  single stream, base64-encoded - concatenate before wrapping as WAV. */
export type SpeechStreamEvent =
  | { type: "audio"; data: string; index: number }
  | { type: "done"; chunks: number; bytes: number }
  | { type: "error"; message: string };

export interface SpeechModelInfo {
  id: string;
  streaming: boolean;
  multi_speaker: boolean;
  deprecated: boolean;
}

export interface SpeechVoicesResponse {
  success: boolean;
  voices: Array<{ name: string; description: string }>;
  models: SpeechModelInfo[];
  defaults: { model: string; multi_speaker_model: string; voice: string };
  max_speakers: number;
  consent_phrase: string;
  sample_rate: number;
  channels: number;
  multi_speaker_note: string;
}

/** A voice from the Voices API: a library ("prebuilt") voice, or a custom
 *  voice made with Voice design ("prompted") or Voice replication ("replicated"). */
export interface TtsVoice {
  id: string;
  type: "prebuilt" | "prompted" | "replicated";
  display_name?: string;
  description?: string;
  /** The Voice design description, for prompted voices. */
  prompt?: string;
  gender?: string;
  language_code?: string;
  region_code?: string;
  accent?: string;
  persona?: string;
  context?: string;
  pitch?: string;
  model?: string;
  expire_time?: string;
  /** Only on design responses and single-voice fetches. */
  sample_audio_base64?: string;
  sample_mime_type?: string;
}

export interface VoiceLibraryFilters {
  type?: Array<TtsVoice["type"]>;
  search?: string;
  gender?: string;
  language_code?: string;
  accent?: string;
  pitch?: string;
  page_size?: number;
  page_token?: string;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface MusicImageInput {
  data: string; // base64, no data: prefix
  mime_type: string;
}

export interface MusicConfigRange {
  min: number;
  max: number;
  default: number;
  step: number;
}

/** One section of a Lyria 3.5 song.
 *  Lyria returns structure as `[[A0]]` markers with `[:]`-prefixed sung
 *  lines; the backend parses that into these. A section with no lines is an
 *  instrumental passage. */
export interface SongSection {
  label: string;
  index: number;
  lines: string[];
}

export interface Lyria35Result {
  success: boolean;
  audio_base64: string | null;
  mime_type: string;
  bytes: number;
  lyrics: string;
  sections: SongSection[];
  is_instrumental: boolean;
  raw_structure: string;
  model_used: string;
  images_used: number;
}

/** What this deployment can actually do — measured, not the published guide. */
export interface Lyria35Metadata {
  success: boolean;
  model: string;
  max_images: number;
  output_formats: string[];
  sample_rate: number;
  channels: number;
  typical_duration_seconds: [number, number];
  duration_is_promptable: boolean;
  watermark: string;
  single_turn_only: boolean;
  prompt_guide: {
    genre: string[];
    instruments: string[];
    bpm: string;
    key: string;
    mood: string[];
    section_tags: string[];
    timestamps: string;
    instrumental: string;
    language: string;
  };
}

export interface MusicRealtimeMetadata {
  success: boolean;
  model: string;
  sample_rate: number;
  channels: number;
  sample_width_bytes: number;
  mime_type: string;
  scales: string[];
  modes: string[];
  hard_transition_fields: string[];
  config_ranges: Record<
    "bpm" | "guidance" | "density" | "brightness" | "temperature" | "top_k",
    MusicConfigRange
  >;
}

export interface WeightedPrompt {
  text: string;
  weight: number;
}

export interface LiveMusicConfig {
  bpm?: number;
  scale?: string;
  guidance?: number;
  density?: number;
  brightness?: number;
  temperature?: number;
  top_k?: number;
  seed?: number;
  mute_bass?: boolean;
  mute_drums?: boolean;
  only_bass_and_drums?: boolean;
  music_generation_mode?: string;
}

export interface TranscriptWord {
  text: string;
  speaker?: string | null;
  start_offset?: string | null;
  end_offset?: string | null;
}

export interface TranscriptionResponse {
  success: boolean;
  text: string;
  markdown: string;
  words: TranscriptWord[];
  speakers: string[];
  mode: string;
  model: string;
  filename: string;
}

/** A File keeps its own name; a recorded Blob gets one from its MIME type. */
function fileNameFor(blob: Blob, stem: string): string {
  if (blob instanceof File && blob.name) return blob.name;
  const ext = blob.type.split("/")[1]?.split(";")[0] || "wav";
  return `${stem}.${ext}`;
}

class ApiClient {
  private baseUrl: string;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  private async request<T>(
    endpoint: string,
    options?: RequestInit
  ): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`;
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...apiKeyHeader(), // BYOK: attach the user's Gemini key
        ...options?.headers,
      },
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }));
      throw new ApiError(error.detail || `HTTP error! status: ${response.status}`, response.status);
    }

    return response.json();
  }

  async getTaskLogs(taskId: string): Promise<TaskLogs> {
    return this.request<TaskLogs>(`/tasks/${taskId}/logs`);
  }

  async createTask(task: TaskCreate): Promise<TaskResponse> {
    return this.request<TaskResponse>("/tasks", {
      method: "POST",
      body: JSON.stringify(task),
    });
  }

  async getTask(taskId: string): Promise<TaskResponse> {
    return this.request<TaskResponse>(`/tasks/${taskId}`);
  }

  async listTasks(limit: number = 50, offset: number = 0): Promise<TaskResponse[]> {
    return this.request<TaskResponse[]>(`/tasks?limit=${limit}&offset=${offset}`);
  }

  async getMetrics(): Promise<SystemMetrics> {
    return this.request<SystemMetrics>("/metrics");
  }

  async getUsage(): Promise<TokenUsage> {
    return this.request<TokenUsage>("/usage");
  }

  async resetUsage(): Promise<{ message: string; token_usage: TokenUsage }> {
    return this.request("/usage/reset", { method: "POST" });
  }

  async getModes(): Promise<{ modes: AgentMode[] }> {
    return this.request<{ modes: AgentMode[] }>("/modes");
  }

  async getComplexities(): Promise<{ complexities: Array<{ value: string; description: string }> }> {
    return this.request("/complexities");
  }

  async optimizeSystem(): Promise<{ message: string }> {
    return this.request("/system/optimize", { method: "POST" });
  }

  async saveSystemState(): Promise<{ message: string }> {
    return this.request("/system/save", { method: "POST" });
  }

  // Image Generation
  async generateImage(request: {
    prompt: string;
    aspect_ratio?: string;
    model?: string;
    number_of_images?: number;
    negative_prompt?: string;
    image_size?: string;
  }): Promise<{ success: boolean; images: Array<{ index: number; data: string; format: string }>; count: number }> {
    return this.request("/images/generate", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async editImage(request: {
    image_base64: string;
    prompt: string;
    number_of_images?: number;
  }): Promise<{ success: boolean; images: Array<{ index: number; data: string; format: string }>; count: number }> {
    return this.request("/images/edit", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async generateWithReference(request: {
    prompt: string;
    reference_image_base64: string;
    aspect_ratio?: string;
    number_of_images?: number;
  }): Promise<{ success: boolean; images: Array<{ index: number; data: string; format: string }>; count: number }> {
    return this.request("/images/generate-with-reference", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async batchGenerateImages(request: {
    prompts: string[];
    aspect_ratio?: string;
    model?: string;
    number_of_images?: number;
    image_size?: string;
  }): Promise<{
    success: boolean;
    results: Array<{ images: Array<{ index: number; data: string; format: string }>; count: number }>;
    total_prompts: number;
  }> {
    return this.request("/images/batch-generate", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  // Document Generation
  async generateDocument(request: {
    topic: string;
    length?: string;
    style?: string;
    target_audience?: string;
    include_citations?: boolean;
  }): Promise<{ success: boolean; content: string; topic: string; length: string; style: string }> {
    return this.request("/documents/generate", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async analyzeDocument(content: string): Promise<{
    success: boolean;
    analysis: {
      readability_score: number;
      main_topics: string[];
      key_points: string[];
      suggested_improvements: string[];
      target_audience: string;
      tone: string;
    };
  }> {
    return this.request("/documents/analyze", {
      method: "POST",
      body: JSON.stringify({ content }),
    });
  }

  async summarizeDocument(content: string, length: string = "moderate"): Promise<{
    success: boolean;
    summary: string;
    length: string;
  }> {
    return this.request("/documents/summarize", {
      method: "POST",
      body: JSON.stringify({ content, length }),
    });
  }

  async expandDocument(content: string, expansion_factor: number = 1.5, focus_areas?: string[]): Promise<{
    success: boolean;
    expanded_content: string;
  }> {
    return this.request("/documents/expand", {
      method: "POST",
      body: JSON.stringify({ content, expansion_factor, focus_areas }),
    });
  }

  async translateDocument(content: string, target_language: string, preserve_formatting: boolean = true): Promise<{
    success: boolean;
    translated_content: string;
    target_language: string;
  }> {
    return this.request("/documents/translate", {
      method: "POST",
      body: JSON.stringify({ content, target_language, preserve_formatting }),
    });
  }

  async improveDocument(content: string, improvements: string[]): Promise<{
    success: boolean;
    improved_content: string;
  }> {
    return this.request("/documents/improve", {
      method: "POST",
      body: JSON.stringify({ content, improvements }),
    });
  }

  async researchDocument(topic: string, use_grounding: boolean = true): Promise<{
    success: boolean;
    content: string;
    topic: string;
  }> {
    return this.request("/documents/research", {
      method: "POST",
      body: JSON.stringify({ topic, use_grounding }),
    });
  }

  async transcribeAudio(
    file: File,
    options: {
      mode?: "smart" | "verbatim";
      language_codes?: string;
      custom_vocabulary?: string;
      diarize?: boolean;
      word_timestamps?: boolean;
      title?: string;
    } = {},
  ): Promise<TranscriptionResponse> {
    const form = new FormData();
    form.append("file", file);
    form.append("mode", options.mode ?? "smart");
    if (options.language_codes) form.append("language_codes", options.language_codes);
    if (options.custom_vocabulary) form.append("custom_vocabulary", options.custom_vocabulary);
    form.append("diarize", String(options.diarize ?? false));
    form.append("word_timestamps", String(options.word_timestamps ?? false));
    if (options.title) form.append("title", options.title);

    // Sent as multipart, so don't go through request() — it forces a JSON content type.
    const response = await fetch(`${this.baseUrl}/documents/transcribe`, {
      method: "POST",
      headers: { ...apiKeyHeader() },
      body: form,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }));
      throw new ApiError(error.detail || `HTTP ${response.status}`, response.status);
    }
    return response.json();
  }

  // Code Generation
  async generateCode(request: {
    requirements: string;
    language?: string;
    style?: string;
    include_tests?: boolean;
    include_comments?: boolean;
    max_complexity?: string;
  }): Promise<{ success: boolean; code: string; language: string; style: string }> {
    return this.request("/code/generate", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async reviewCode(code: string, language: string = "python"): Promise<{
    success: boolean;
    review: {
      issues: string[];
      suggestions: string[];
      security_concerns: string[];
      performance_notes: string[];
      rating: number;
    };
  }> {
    return this.request("/code/review", {
      method: "POST",
      body: JSON.stringify({ code, language }),
    });
  }

  async explainCode(code: string, detail_level: string = "detailed"): Promise<{
    success: boolean;
    explanation: string;
  }> {
    return this.request("/code/explain", {
      method: "POST",
      body: JSON.stringify({ code, detail_level }),
    });
  }

  async refactorCode(code: string, goals: string[]): Promise<{
    success: boolean;
    refactored_code: string;
  }> {
    return this.request("/code/refactor", {
      method: "POST",
      body: JSON.stringify({ code, goals }),
    });
  }

  async convertCode(code: string, source_lang: string, target_lang: string): Promise<{
    success: boolean;
    converted_code: string;
    source_lang: string;
    target_lang: string;
  }> {
    return this.request("/code/convert", {
      method: "POST",
      body: JSON.stringify({ code, source_lang, target_lang }),
    });
  }

  async generateTests(code: string, test_framework: string = "pytest"): Promise<{
    success: boolean;
    tests: Array<{ test_name: string; test_code: string; description: string }>;
    framework: string;
  }> {
    return this.request("/code/tests", {
      method: "POST",
      body: JSON.stringify({ code, test_framework }),
    });
  }

  async executeCode(code: string, timeout: number = 30): Promise<{
    success: boolean;
    stdout: string;
    stderr: string;
    return_code: number;
    error?: string;
  }> {
    return this.request("/code/execute", {
      method: "POST",
      body: JSON.stringify({ code, timeout }),
    });
  }

  async validateSyntax(code: string, language: string = "python"): Promise<{
    success: boolean;
    valid: boolean;
    errors: string[];
  }> {
    return this.request("/code/validate", {
      method: "POST",
      body: JSON.stringify({ code, language }),
    });
  }

  // Research Platform
  async researchQuery(request: {
    request_type: "research" | "rag_query" | "chat";
    query?: string;
    question?: string;
    message?: string;
  }): Promise<{ success: boolean; response?: string; answer?: string }> {
    return this.request("/research/query", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  // ===== Search / knowledge tools =====
  async searchArxiv(query: string, max_results = 5): Promise<{
    success: boolean;
    results: Array<{
      title: string; authors: string[]; summary: string; url: string;
      published: string; arxiv_id: string; categories: string[];
    }>;
  }> {
    return this.request("/research/arxiv", {
      method: "POST",
      body: JSON.stringify({ query, max_results }),
    });
  }

  async searchPubmed(query: string, max_results = 5): Promise<{
    success: boolean;
    articles: Array<{
      pmid: string;
      title: string;
      authors: string[];
      abstract: string;
      journal: string;
      year: string;
      doi: string;
      url: string;
      doi_url: string;
    }>;
  }> {
    return this.request("/research/pubmed", {
      method: "POST",
      body: JSON.stringify({ query, max_results }),
    });
  }

  async searchWikipedia(query: string): Promise<{
    success: boolean;
    article: { title?: string; summary?: string; url?: string; content?: string; error?: string };
  }> {
    return this.request("/research/wikipedia", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
  }

  async groundedQuery(query: string): Promise<{
    success: boolean;
    result: {
      answer?: string;
      search_queries?: string[];
      sources?: Array<{ title: string; url: string }>;
    };
  }> {
    return this.request("/research/grounded", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
  }

  /** Location-aware query grounded in Google Maps.
   *  Coordinates are optional - pass both or neither. They mainly influence
   *  "near me" style queries; a named-place query works without them. */
  async mapsQuery(query: string, latitude?: number, longitude?: number): Promise<{
    success: boolean;
    result: {
      answer?: string;
      places?: Array<{ name: string; place_id: string | null; url: string }>;
      used_location?: boolean;
    };
  }> {
    return this.request("/research/maps", {
      method: "POST",
      body: JSON.stringify({ query, latitude, longitude }),
    });
  }

  /** Start an orch5 multi-team run. Returns a task_id that polls through the
   *  same /tasks/{id} and /tasks/{id}/logs endpoints as any other task. */
  async startMultiTeam(goal: string): Promise<{ task_id: string; status: string; mode_used: string }> {
    return this.request("/orchestrators/multi-team", {
      method: "POST",
      body: JSON.stringify({ goal }),
    });
  }

  // ===== RAG knowledge base =====
  async ragAddDocuments(
    documents: string[],
    titles?: string[],
    sources?: string[],
  ): Promise<{ success: boolean; added: number; total: number }> {
    return this.request("/rag/documents", {
      method: "POST",
      body: JSON.stringify({ documents, titles, sources }),
    });
  }

  async ragStats(): Promise<{
    document_count: number;
    unique_sources: number;
    embedding_model: string;
    chunk_size: number;
    overlap: number;
  }> {
    return this.request("/rag/documents");
  }

  async ragClear(): Promise<{ success: boolean; document_count: number }> {
    return this.request("/rag/documents", { method: "DELETE" });
  }

  async ragUploadPdf(file: File, title?: string, source?: string): Promise<{ success: boolean; added: number; total: number }> {
    const form = new FormData();
    form.append("file", file);
    if (title)  form.append("title",  title);
    if (source) form.append("source", source);
    return this.request("/rag/pdf", { method: "POST", body: form });
  }

  async ragRetrieve(
    query: string,
    top_k = 5,
    min_score = 0,
  ): Promise<{
    success: boolean;
    results: Array<{
      id: string; text: string; title: string; source: string;
      chunk_index: number; score: number; added_at: string;
    }>;
  }> {
    return this.request("/rag/retrieve", {
      method: "POST",
      body: JSON.stringify({ query, top_k, min_score }),
    });
  }

  async ragAnswer(
    question: string,
    top_k = 5,
  ): Promise<{
    success: boolean;
    answer: string;
    sources: Array<{ index: number; title: string; source: string; score: number; snippet: string }>;
  }> {
    return this.request("/rag/answer", {
      method: "POST",
      body: JSON.stringify({ question, top_k }),
    });
  }

  // ===== CSV data completion =====
  async csvAnalyzeUpload(file: File): Promise<{ success: boolean; analysis: CsvAnalysis }> {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${this.baseUrl}/csv/analyze`, {
      method: "POST",
      // No Content-Type: the browser sets the multipart boundary itself.
      headers: { ...apiKeyHeader() }, // BYOK: the endpoint 401s without it
      body: form,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }));
      throw new ApiError(error.detail || `HTTP ${response.status}`, response.status);
    }
    return response.json();
  }

  async csvAnalyzeText(csv_content: string): Promise<{ success: boolean; analysis: CsvAnalysis }> {
    return this.request("/csv/analyze-text", {
      method: "POST",
      body: JSON.stringify({ csv_content }),
    });
  }

  // ===== Music generation (Lyria 3) =====
  /** Generate a song with Lyria 3.5 (Interactions API, MP3, ~1-3 minutes). */
  async generateLyria35(
    prompt: string,
    images?: MusicImageInput[],
  ): Promise<Lyria35Result> {
    return this.request("/music/lyria35", {
      method: "POST",
      body: JSON.stringify({
        prompt,
        ...(images && images.length > 0 ? { images } : {}),
      }),
    });
  }

  async getLyria35Metadata(): Promise<Lyria35Metadata> {
    return this.request("/music/lyria35/metadata");
  }

  async generateMusic(
    prompt: string,
    model: "lyria-3-clip-preview" | "lyria-3-pro-preview" = "lyria-3-clip-preview",
    output_format: "mp3" | "wav" = "mp3",
    images?: MusicImageInput[],
  ): Promise<{
    success: boolean;
    audio_base64: string;
    mime_type: string;
    lyrics: string;
    model_used: string;
  }> {
    return this.request("/music/generate", {
      method: "POST",
      body: JSON.stringify({
        prompt,
        model,
        output_format,
        ...(images && images.length > 0 ? { images } : {}),
      }),
    });
  }

  // ===== Lyria RealTime (interactive streaming) =====
  async getMusicRealtimeMetadata(): Promise<MusicRealtimeMetadata> {
    return this.request<MusicRealtimeMetadata>("/music/realtime/metadata");
  }

  /** WebSocket URL for the Lyria RealTime bridge (http(s) -> ws(s)), with BYOK key. */
  getMusicRealtimeWsUrl(): string {
    const base = this.baseUrl.replace(/^http/, "ws");
    return `${base}/music/realtime/ws?key=${encodeURIComponent(getApiKey())}`;
  }

  /**
   * WebSocket URL for the Gemini Live voice bridge (http(s) -> ws(s)).
   * BYOK: the key rides as a query param (browsers can't set WS headers).
   */
  getLiveWsUrl(opts: { model?: string; voice?: string; system?: string; thinking?: string } = {}): string {
    const base = this.baseUrl.replace(/^http/, "ws");
    const params = new URLSearchParams({ key: getApiKey() });
    if (opts.model) params.set("model", opts.model);
    if (opts.voice) params.set("voice", opts.voice);
    if (opts.system) params.set("system", opts.system);
    if (opts.thinking) params.set("thinking", opts.thinking);
    return `${base}/speech/live/ws?${params.toString()}`;
  }

  /** Static metadata for the Gemini Live UI (model + voices). */
  async getLiveMetadata(): Promise<{
    success: boolean;
    model: string;
    models: Array<{ id: string; label: string }>;
    thinking_models: string[];
    thinking_levels: string[];
    default_thinking_level: string;
    default_voice: string;
    voices: Array<{ name: string; description: string }>;
    input_sample_rate: number;
    output_sample_rate: number;
  }> {
    return this.request("/speech/live/metadata");
  }

  // ===== Speech generation (Gemini TTS) =====
  async listVoices(): Promise<{
    success: boolean;
    voices: Array<{ name: string; description: string }>;
    models: string[];
  }> {
    return this.request("/speech/voices", { method: "GET" });
  }

  async generateSpeech(request: {
    prompt: string;
    voice?: string;
    model?: string;
    /** Optional BCP-47 code (e.g. "fr-FR"). Models auto-detect; this forces one. */
    language?: string;
    /** Default delivery for the whole prompt, e.g. "cold, speaking slowly". 3.8 also
     *  takes per-line "(style) text" overrides inside the prompt. */
    style?: string;
  }): Promise<{
    success: boolean;
    audio_base64: string;
    mime_type: string;
    voice: string;
    language: string | null;
    model_used: string;
  }> {
    return this.request("/speech/generate", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  /** Stream speech audio as it is generated. 3.1+ TTS models only.
   *
   *  Chunks are raw PCM fragments of one continuous stream, base64-encoded -
   *  not standalone WAV files - so collect them and call pcmChunksToWavBlob
   *  once rather than trying to play each one. */
  async *streamSpeech(
    request: { prompt: string; voice?: string; model?: string; language?: string; style?: string },
    signal?: AbortSignal,
  ): AsyncGenerator<SpeechStreamEvent> {
    const response = await fetch(`${this.baseUrl}/speech/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...apiKeyHeader() },
      body: JSON.stringify(request),
      signal,
    });
    if (!response.ok || !response.body) {
      const detail = await response.text().catch(() => response.statusText);
      throw new ApiError(detail || `HTTP error! status: ${response.status}`, response.status);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";
        for (const frame of frames) {
          const line = frame.split("\n").find((l) => l.startsWith("data: "));
          if (!line) continue;
          const payload = line.slice(6);
          if (payload === "[DONE]") return;
          try {
            yield JSON.parse(payload) as SpeechStreamEvent;
          } catch {
            // a malformed frame should not kill the stream
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  async getSpeechVoices(): Promise<SpeechVoicesResponse> {
    return this.request("/speech/voices");
  }

  /** One page of the Extended Voice Library (plus custom voices, newest first). */
  async listVoiceLibrary(
    filters: VoiceLibraryFilters = {},
  ): Promise<{ success: boolean; voices: TtsVoice[]; next_page_token: string | null }> {
    const params = new URLSearchParams();
    if (filters.type?.length) params.set("type", filters.type.join(","));
    for (const key of ["search", "gender", "language_code", "accent", "pitch", "page_token"] as const) {
      const value = filters[key];
      if (value) params.set(key, value);
    }
    if (filters.page_size) params.set("page_size", String(filters.page_size));
    const query = params.toString();
    return this.request(`/speech/voices/library${query ? `?${query}` : ""}`);
  }

  /** Every designed and replicated voice in the project. */
  async listCustomVoices(): Promise<{ success: boolean; voices: TtsVoice[] }> {
    return this.request("/speech/voices/custom");
  }

  /** A stored custom voice; designed voices include their sample audio. */
  async getVoice(voiceId: string): Promise<{ success: boolean; voice: TtsVoice }> {
    return this.request(`/speech/voices/${encodeURIComponent(voiceId)}`);
  }

  async deleteVoice(voiceId: string): Promise<{ success: boolean; deleted: string }> {
    return this.request(`/speech/voices/${encodeURIComponent(voiceId)}`, { method: "DELETE" });
  }

  /** Voice design: create a stored voice from a description of its permanent traits. */
  async designVoice(request: {
    display_name: string;
    description: string;
    gender?: string;
    language_code?: string;
  }): Promise<{ success: boolean; voice: TtsVoice }> {
    return this.request("/speech/voices/design", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  /** Voice replication: needs 10-30 s of the speaker plus their spoken consent. */
  async replicateVoice(request: {
    display_name: string;
    source_audio: Blob;
    consent_audio: Blob;
    consent_confirmed: boolean;
  }): Promise<{ success: boolean; voice: TtsVoice }> {
    const form = new FormData();
    form.append("display_name", request.display_name);
    form.append("consent_confirmed", String(request.consent_confirmed));
    form.append("source_audio", request.source_audio, fileNameFor(request.source_audio, "source"));
    form.append("consent_audio", request.consent_audio, fileNameFor(request.consent_audio, "consent"));
    // Multipart, so skip request(): it forces a JSON content type.
    const response = await fetch(`${this.baseUrl}/speech/voices/replicate`, {
      method: "POST",
      headers: { ...apiKeyHeader() },
      body: form,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }));
      throw new ApiError(error.detail || `HTTP ${response.status}`, response.status);
    }
    return response.json();
  }

  async generateMultiSpeakerSpeech(request: {
    prompt: string;
    speakers: Array<{ speaker: string; voice: string }>;
    model?: string;
  }): Promise<{
    success: boolean;
    audio_base64: string;
    mime_type: string;
    speakers: Array<{ speaker: string; voice: string }>;
    model_used: string;
  }> {
    return this.request("/speech/generate-multi", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  // ===== Standalone orchestrators =====
  async runAgenticOrchestrator(task: string): Promise<{ success: boolean; result: string }> {
    return this.request("/orchestrators/agentic", {
      method: "POST",
      body: JSON.stringify({ task }),
    });
  }

  /** SSE stream of partial chunks. Caller is responsible for closing/aborting. */
  streamAgenticOrchestrator(task: string, signal?: AbortSignal): Promise<Response> {
    return fetch(`${this.baseUrl}/orchestrators/agentic/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...apiKeyHeader(), // BYOK: without this the endpoint 401s every time
      },
      body: JSON.stringify({ task }),
      signal,
    });
  }

  /** One event from the streaming assistant. */
  async *streamAssistantChat(
    message: string,
    signal?: AbortSignal,
  ): AsyncGenerator<AssistantStreamEvent> {
    const response = await fetch(`${this.baseUrl}/orchestrators/assistant/chat/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...apiKeyHeader(), // BYOK
      },
      body: JSON.stringify({ message }),
      signal,
    });

    if (!response.ok || !response.body) {
      const detail = await response.text().catch(() => response.statusText);
      throw new ApiError(detail || `HTTP error! status: ${response.status}`, response.status);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // SSE frames are separated by a blank line. Keep the trailing
        // partial frame in the buffer until the rest of it arrives.
        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";

        for (const frame of frames) {
          const line = frame.split("\n").find((l) => l.startsWith("data: "));
          if (!line) continue;
          const payload = line.slice(6);
          if (payload === "[DONE]") return;
          try {
            yield JSON.parse(payload) as AssistantStreamEvent;
          } catch {
            // A malformed frame should not kill the stream.
          }
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  async resetAssistantStream(): Promise<{ success: boolean }> {
    return this.request("/orchestrators/assistant/stream/reset", { method: "POST" });
  }

  async assistantChat(message: string): Promise<{ success: boolean; response: string }> {
    return this.request("/orchestrators/assistant/chat", {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  }

  async assistantHistory(): Promise<{ history: Array<{ role: string; content: string }> }> {
    return this.request("/orchestrators/assistant/history");
  }

  async assistantReset(): Promise<{ success: boolean }> {
    return this.request("/orchestrators/assistant/reset", { method: "POST" });
  }

  async scoutPlanBuild(request: {
    user_request: string;
    codebase_root?: string;
    documentation_urls?: string[];
  }): Promise<{
    success: boolean;
    scout_output: unknown;
    execution_plan: unknown;
    build_results: unknown;
    elapsed_time: number;
  }> {
    return this.request("/orchestrators/scout-plan-build", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }
}

export interface CsvAnalysis {
  missing_cells: Array<{
    row: number;
    column: number;
    question: string;
    context: string;
  }>;
  total_missing: number;
  completion_rate: number;
}

export const apiClient = new ApiClient();

