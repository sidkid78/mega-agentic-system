"use client"

import { useState, useRef, useCallback, useEffect, useMemo } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select"
import { Loader2, Video, Download, Upload, X, Plus, Wand2, Clapperboard } from "lucide-react"
import { ThemeToggle } from "@/components/theme-toggle"
import { apiKeyHeader } from "@/lib/api-key"
import {
    OMNI_RESOLUTIONS,
    OMNI_DURATIONS,
    OMNI_MIN_DURATION,
    OMNI_MAX_DURATION,
    OMNI_MAX_SHORT_DURATION,
    OMNI_MAX_INPUT_VIDEO_SECONDS,
    fitOmniDuration,
    omniDurationOptions,
} from "@/lib/omni-video-options"
import {
    buildScenePrompt,
    remainingExtensionSeconds,
    sanitizeAssetName,
    OMNI_MAX_EXTENDED_SECONDS,
    SCENE_ASSET_ROLES,
    SCENE_MAX_REFERENCE_IMAGES,
    SCENE_MAX_REFERENCE_VIDEOS,
    type SceneAsset,
    type SceneAssetRole,
    type SceneShot,
} from "@/lib/omni-scene"

// ─── Types ────────────────────────────────────────────────────────────────────

interface VideoResult {
    videoBase64: string
    mimeType: string
}

interface ReferenceImageSlot {
    base64: string
    mimeType: string
    preview: string
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function fileToBase64(
    file: File,
    maxDimension = 1920,
    quality = 0.88
): Promise<{ base64: string; mimeType: string; preview: string }> {
    return new Promise((resolve, reject) => {
        // If not an image (e.g. video), read directly
        if (!file.type.startsWith("image/")) {
            const reader = new FileReader()
            reader.onload = () => {
                const dataUrl = reader.result as string
                const base64 = dataUrl.split(",")[1]
                resolve({ base64, mimeType: file.type, preview: dataUrl })
            }
            reader.onerror = reject
            reader.readAsDataURL(file)
            return
        }

        const img = new Image()
        const objectUrl = URL.createObjectURL(file)
        img.onload = () => {
            URL.revokeObjectURL(objectUrl)
            let width = img.width
            let height = img.height

            // Scale down smoothly if exceeding max dimension
            if (width > maxDimension || height > maxDimension) {
                if (width > height) {
                    height = Math.round((height * maxDimension) / width)
                    width = maxDimension
                } else {
                    width = Math.round((width * maxDimension) / height)
                    height = maxDimension
                }
            }

            const canvas = document.createElement("canvas")
            canvas.width = width
            canvas.height = height
            const ctx = canvas.getContext("2d")
            if (!ctx) {
                const reader = new FileReader()
                reader.onload = () => {
                    const dataUrl = reader.result as string
                    resolve({ base64: dataUrl.split(",")[1], mimeType: file.type, preview: dataUrl })
                }
                reader.onerror = reject
                reader.readAsDataURL(file)
                return
            }

            ctx.drawImage(img, 0, 0, width, height)
            const targetMime = file.type === "image/png" ? "image/png" : "image/jpeg"
            const dataUrl = canvas.toDataURL(targetMime, quality)
            const base64 = dataUrl.split(",")[1]
            resolve({ base64, mimeType: targetMime, preview: dataUrl })
        }
        img.onerror = () => {
            URL.revokeObjectURL(objectUrl)
            // Fallback to simple reader
            const reader = new FileReader()
            reader.onload = () => {
                const dataUrl = reader.result as string
                resolve({ base64: dataUrl.split(",")[1], mimeType: file.type, preview: dataUrl })
            }
            reader.onerror = reject
            reader.readAsDataURL(file)
        }
        img.src = objectUrl
    })
}

// Gemini Omni Flash — background interaction + polling (serverless-friendly).
// startGeneration kicks off a background job; pollInteraction checks it until
// the video is ready.
async function startGeneration(payload: Record<string, unknown>): Promise<string> {
    const res = await fetch("/api/videos/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...apiKeyHeader() },
        body: JSON.stringify(payload),
    })
    if (!res.ok) {
        let errorMsg = `Generation failed (HTTP ${res.status})`
        if (res.status === 413) {
            errorMsg = "Payload too large (413). The uploaded image or video exceeds the size limit. Please upload a smaller file."
        } else {
            try {
                const data = await res.json()
                if (data.error) errorMsg = data.error
            } catch {
                // Ignore json parse error for non-json responses
            }
        }
        throw new Error(errorMsg)
    }
    const data = await res.json()
    return data.interactionId as string
}

async function pollInteraction(
    id: string,
): Promise<(VideoResult & { interactionId: string }) | null> {
    const res = await fetch(`/api/videos/poll?id=${encodeURIComponent(id)}`, {
        headers: { ...apiKeyHeader() },
    })
    const data = await res.json()
    if (!res.ok) throw new Error(data.error || "Poll failed")
    if (!data.done) return null
    // Never hand an empty payload to <video>: it renders a player that plays
    // nothing, which looks like a successful generation that produced no video.
    if (typeof data.videoBase64 !== "string" || data.videoBase64.length < 256) {
        throw new Error(
            "The generation finished but returned no usable video data. Check the server log for the Omni response shape.",
        )
    }
    return {
        videoBase64: data.videoBase64,
        mimeType: data.mimeType,
        interactionId: data.interactionId ?? id,
    }
}

function videoBlob(base64: string, mimeType: string): Blob {
    const byteStr = atob(base64)
    const arr = new Uint8Array(byteStr.length)
    for (let i = 0; i < byteStr.length; i++) arr[i] = byteStr.charCodeAt(i)
    return new Blob([arr], { type: mimeType })
}

function downloadVideo(base64: string, mimeType: string, filename: string) {
    const url = URL.createObjectURL(videoBlob(base64, mimeType))
    const a = document.createElement("a")
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
}

// ─── Shared sub-components ────────────────────────────────────────────────────

function ImageDropZone({
    label,
    value,
    onChange,
    accept = "image/*",
}: {
    label: string
    value: { base64: string; mimeType: string; preview: string } | null
    onChange: (v: { base64: string; mimeType: string; preview: string } | null) => void
    accept?: string
}) {
    const inputRef = useRef<HTMLInputElement>(null)

    const handleFile = useCallback(
        async (file: File) => {
            const result = await fileToBase64(file)
            onChange(result)
        },
        [onChange]
    )

    const handleDrop = useCallback(
        (e: React.DragEvent) => {
            e.preventDefault()
            const file = e.dataTransfer.files[0]
            if (file) handleFile(file)
        },
        [handleFile]
    )

    return (
        <div className="space-y-2">
            <label className="text-sm font-medium">{label}</label>
            {value ? (
                <div className="relative rounded-lg overflow-hidden border border-zinc-200/50 dark:border-zinc-800/50">
                    <img src={value.preview} alt="Uploaded" className="w-full h-32 object-cover" />
                    <button
                        onClick={() => onChange(null)}
                        className="absolute top-1 right-1 rounded-full bg-black/60 p-1 hover:bg-black/80 transition-colors"
                        title="Remove image"
                        aria-label="Remove image"
                    >
                        <X className="h-3 w-3 text-white" />
                    </button>
                </div>
            ) : (
                <div
                    onDrop={handleDrop}
                    onDragOver={(e) => e.preventDefault()}
                    onClick={() => inputRef.current?.click()}
                    className="flex flex-col items-center justify-center h-32 rounded-lg border-2 border-dashed border-zinc-300 dark:border-zinc-700 hover:border-indigo-500/60 cursor-pointer transition-colors"
                >
                    <Upload className="h-6 w-6 text-zinc-400 mb-2" />
                    <p className="text-xs text-zinc-500 dark:text-zinc-400">
                        Click or drag &amp; drop
                    </p>
                </div>
            )}
            <input
                ref={inputRef}
                type="file"
                accept={accept}
                className="hidden"
                onChange={async (e) => {
                    const file = e.target.files?.[0]
                    if (file) await handleFile(file)
                }}
            />
        </div>
    )
}

function VideoDropZone({
    label,
    value,
    onChange,
}: {
    label: string
    value: { base64: string; mimeType: string } | null
    onChange: (v: { base64: string; mimeType: string } | null) => void
}) {
    const inputRef = useRef<HTMLInputElement>(null)

    const handleFile = useCallback(
        async (file: File) => {
            const reader = new FileReader()
            reader.onload = () => {
                const dataUrl = reader.result as string
                const base64 = dataUrl.split(",")[1]
                onChange({ base64, mimeType: file.type })
            }
            reader.readAsDataURL(file)
        },
        [onChange]
    )

    return (
        <div className="space-y-2">
            <label className="text-sm font-medium">{label}</label>
            {value ? (
                <div className="flex items-center gap-3 rounded-lg border border-zinc-200/50 dark:border-zinc-800/50 p-3">
                    <Video className="h-6 w-6 text-indigo-500 shrink-0" />
                    <span className="text-sm text-zinc-600 dark:text-zinc-400 truncate flex-1">
                        Video loaded ({(value.base64.length * 0.75 / 1024 / 1024).toFixed(1)} MB)
                    </span>
                    <button
                        onClick={() => onChange(null)}
                        className="rounded-full bg-zinc-200 dark:bg-zinc-700 p-1 hover:bg-red-500/30 transition-colors"
                        title="Remove video"
                        aria-label="Remove video"
                    >
                        <X className="h-3 w-3" />
                    </button>
                </div>
            ) : (
                <div
                    onClick={() => inputRef.current?.click()}
                    className="flex flex-col items-center justify-center h-24 rounded-lg border-2 border-dashed border-zinc-300 dark:border-zinc-700 hover:border-indigo-500/60 cursor-pointer transition-colors"
                >
                    <Upload className="h-6 w-6 text-zinc-400 mb-2" />
                    <p className="text-xs text-zinc-500 dark:text-zinc-400">
                        Upload a video (.mp4)
                    </p>
                </div>
            )}
            <input
                ref={inputRef}
                type="file"
                accept="video/mp4,video/*"
                className="hidden"
                onChange={async (e) => {
                    const file = e.target.files?.[0]
                    if (file) await handleFile(file)
                }}
            />
        </div>
    )
}

// Omni's option surface: aspect ratio, resolution (360p–4K, 1080p and 4K via
// upscaling) and duration (3–15s at 24 FPS; 10s for interpolation and extension). Unlike Veo, no resolution locks
// the clip to a fixed length, so every combination here is valid.
const RESOLUTION_LABELS: Record<string, string> = {
    "360p": "360P (Draft)",
    "720p": "720P (Default)",
    "1080p": "1080P (Upscaled)",
    "4k": "4K (Upscaled)",
}

function VideoConfigPanel({
    aspectRatio,
    onAspectRatioChange,
    resolution,
    onResolutionChange,
    durationSeconds,
    onDurationChange,
    maxDuration = OMNI_MAX_DURATION,
}: {
    aspectRatio: string
    onAspectRatioChange: (v: string) => void
    resolution: string
    onResolutionChange: (v: string) => void
    /** Omit the duration control entirely by leaving these out. */
    durationSeconds?: string
    onDurationChange?: (v: string) => void
    /** Longest clip this mode allows (10s for interpolation and extension). */
    maxDuration?: number
}) {
    const hasDuration = durationSeconds !== undefined && onDurationChange !== undefined

    return (
        <div className={`grid gap-4 ${hasDuration ? "grid-cols-3" : "grid-cols-2"}`}>
            <div className="space-y-2">
                <label className="text-sm font-medium">Aspect Ratio</label>
                <Select value={aspectRatio} onValueChange={onAspectRatioChange}>
                    <SelectTrigger>
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value="16:9">16:9 (Landscape)</SelectItem>
                        <SelectItem value="9:16">9:16 (Portrait)</SelectItem>
                    </SelectContent>
                </Select>
            </div>

            <div className="space-y-2">
                <label className="text-sm font-medium">Resolution</label>
                <Select value={resolution} onValueChange={onResolutionChange}>
                    <SelectTrigger>
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {OMNI_RESOLUTIONS.map((r) => (
                            <SelectItem key={r} value={r}>
                                {RESOLUTION_LABELS[r] ?? r.toUpperCase()}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            </div>

            {hasDuration && (
                <div className="space-y-2">
                    <label className="text-sm font-medium">Duration</label>
                    <Select value={fitOmniDuration(durationSeconds, maxDuration)} onValueChange={onDurationChange}>
                        <SelectTrigger>
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                            {omniDurationOptions(maxDuration).map((d) => (
                                <SelectItem key={d} value={d}>
                                    {d} seconds
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                </div>
            )}
        </div>
    )
}

function VideoOutput({
    result,
    isLoading,
    statusMsg,
    error,
    tabKey,
    latencyHint = "Gemini Omni Flash typically takes 30s–3 min",
    turns = [],
    activeTurn = 0,
    onSelectTurn,
    onRefine,
}: {
    result: VideoResult | null
    isLoading: boolean
    statusMsg: string
    error: string | null
    tabKey: string
    latencyHint?: string
    turns?: VideoTurn[]
    activeTurn?: number
    onSelectTurn?: (index: number) => void
    onRefine?: (prompt: string) => void
}) {
    const [refinePrompt, setRefinePrompt] = useState("")

    // An object URL, not a data: URL. A multi-megabyte MP4 generally will not
    // play from a data: URI — the browser cannot range-request it, so a file
    // whose moov atom sits at the end never starts and the player just sits
    // there blank with no error. Object URLs are seekable.
    const videoSrc = useMemo(
        () =>
            result
                ? URL.createObjectURL(videoBlob(result.videoBase64, result.mimeType))
                : null,
        [result],
    )
    useEffect(() => {
        if (!videoSrc) return
        return () => URL.revokeObjectURL(videoSrc)
    }, [videoSrc])

    const handleRefine = () => {
        if (!refinePrompt.trim()) return
        onRefine?.(refinePrompt)
        setRefinePrompt("")
    }

    return (
        <Card className="h-full">
            <CardHeader>
                <CardTitle>Generated Video</CardTitle>
                <CardDescription>
                    {result
                        ? turns.length > 1
                          ? `Turn ${activeTurn + 1} of ${turns.length} — edit it again below`
                          : "Video ready — click to play"
                        : "Video will appear here"}
                </CardDescription>
            </CardHeader>
            <CardContent>
                {isLoading && (
                    <div className="flex flex-col items-center justify-center py-12 gap-4">
                        <Loader2 className="h-10 w-10 text-indigo-500 animate-spin" />
                        <p className="text-sm text-zinc-500 dark:text-zinc-400 text-center max-w-xs">
                            {statusMsg}
                        </p>
                        <p className="text-xs text-zinc-400 dark:text-zinc-500">
                            {latencyHint}
                        </p>
                    </div>
                )}

                {error && !isLoading && (
                    <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                        <p className="text-sm text-red-900 dark:text-red-100">{error}</p>
                    </div>
                )}

                {!isLoading && !error && !result && (
                    <div className="flex flex-col items-center justify-center py-12 gap-3">
                        <div className="w-16 h-16 rounded-full bg-linear-to-r from-indigo-500/20 to-emerald-500/20 border-2 border-dashed border-indigo-500/30 flex items-center justify-center">
                            <Video className="h-8 w-8 text-indigo-500" />
                        </div>
                        <p className="text-sm text-zinc-500 dark:text-zinc-400 text-center max-w-xs">
                            Configure your settings and click Generate
                        </p>
                    </div>
                )}

                {/* The clip stays on screen while an edit renders, so the
                    turn-by-turn loop keeps its continuity. */}
                {videoSrc && (
                    <div className="space-y-3">
                        <video
                            key={videoSrc}
                            src={videoSrc}
                            controls
                            autoPlay
                            loop
                            className="w-full rounded-lg border border-zinc-200/50 dark:border-zinc-800/50"
                        />

                        {turns.length > 1 && onSelectTurn && (
                            <div className="space-y-1">
                                <p className="text-xs font-medium text-zinc-500 dark:text-zinc-400">
                                    Edit history — pick a turn to view it, or to branch a new
                                    edit from it
                                </p>
                                <div className="flex flex-wrap gap-1">
                                    {turns.map((turn, i) => (
                                        <Button
                                            key={turn.interactionId}
                                            variant={i === activeTurn ? "default" : "outline"}
                                            size="sm"
                                            className="h-7 max-w-[14rem] truncate px-2 text-xs"
                                            title={turn.label}
                                            disabled={isLoading}
                                            onClick={() => onSelectTurn(i)}
                                        >
                                            {i + 1}. {turn.label}
                                        </Button>
                                    ))}
                                </div>
                            </div>
                        )}

                        <Button
                            variant="outline"
                            size="sm"
                            className="w-full"
                            onClick={() =>
                                downloadVideo(
                                    result!.videoBase64,
                                    result!.mimeType,
                                    turns.length > 1
                                        ? `omni-${tabKey}-turn${activeTurn + 1}.mp4`
                                        : `omni-${tabKey}.mp4`,
                                )
                            }
                        >
                            <Download className="mr-2 h-4 w-4" />
                            Download Video
                        </Button>

                        {/* Conversational editing: continues the selected turn
                            via previous_interaction_id — no re-upload, and the
                            model keeps whatever the prompt does not mention. */}
                        {onRefine && !isLoading && (
                            <div className="space-y-2 rounded-lg border border-fuchsia-500/30 bg-fuchsia-500/5 p-3">
                                <label className="text-sm font-medium">
                                    Edit this clip
                                </label>
                                <Textarea
                                    placeholder={`Simple instructions work best, e.g. "Make it snow" or "Change the car to red". Omni keeps everything you don't mention.`}
                                    value={refinePrompt}
                                    onChange={(e) => setRefinePrompt(e.target.value)}
                                    rows={2}
                                    className="resize-none"
                                />
                                <Button
                                    variant="outline"
                                    size="sm"
                                    className="w-full"
                                    onClick={handleRefine}
                                    disabled={!refinePrompt.trim()}
                                >
                                    <Wand2 className="mr-2 h-4 w-4" />
                                    Apply Edit
                                </Button>
                            </div>
                        )}
                    </div>
                )}
            </CardContent>
        </Card>
    )
}

// ─── Polling hook ─────────────────────────────────────────────────────────────

// Every tab runs the same Omni interaction: start a background job, then poll.
//
// Results accumulate as a chain of turns rather than a single video, because
// Omni editing is stateful: passing previous_interaction_id continues the
// conversation, so each turn can be refined without re-uploading anything.
// Selecting an earlier turn and refining from it branches the chain there.
interface VideoTurn {
    result: VideoResult
    interactionId: string
    /** Short label for the turn strip — the prompt that produced it. */
    label: string
}

function useVideoGeneration() {
    const [isLoading, setIsLoading] = useState(false)
    const [statusMsg, setStatusMsg] = useState("")
    const [error, setError] = useState<string | null>(null)
    // Turns and the selected index move together, so they share one state slot.
    const [chain, setChain] = useState<{ turns: VideoTurn[]; active: number }>({
        turns: [],
        active: 0,
    })

    const run = useCallback(
        async (payload: Record<string, unknown>, isRefine: boolean) => {
            setIsLoading(true)
            setError(null)
            // A fresh generation clears the chain; a refine keeps it on screen.
            if (!isRefine) setChain({ turns: [], active: 0 })

            const hasVideo = Boolean(payload.video)
            setStatusMsg(
                isRefine
                    ? "Submitting edit to Omni…"
                    : hasVideo
                      ? "Uploading source video & submitting to Omni…"
                      : "Submitting to Omni…",
            )

            try {
                const id = await startGeneration(payload)
                setStatusMsg("Generation started — polling for completion…")

                let attempts = 0
                const maxAttempts = 72 // 72 × 10s = 12 min ceiling

                const poll = async (): Promise<
                    VideoResult & { interactionId: string }
                > => {
                    if (attempts >= maxAttempts) {
                        throw new Error("Timed out waiting for video generation")
                    }
                    attempts++
                    setStatusMsg(`Waiting… (${attempts * 10}s elapsed)`)

                    const out = await pollInteraction(id)
                    if (out) return out
                    await new Promise((r) => setTimeout(r, 10000))
                    return poll()
                }

                const out = await poll()
                const prompt = typeof payload.prompt === "string" ? payload.prompt.trim() : ""
                const turn: VideoTurn = {
                    result: { videoBase64: out.videoBase64, mimeType: out.mimeType },
                    interactionId: out.interactionId,
                    label: prompt || (isRefine ? "Edit" : "Clip"),
                }
                setChain((prev) => {
                    // A refine branches from the selected turn, so anything
                    // after it is replaced rather than kept.
                    const base = isRefine ? prev.turns.slice(0, prev.active + 1) : []
                    const turns = [...base, turn]
                    return { turns, active: turns.length - 1 }
                })
            } catch (err: unknown) {
                setError(err instanceof Error ? err.message : "Generation failed")
            } finally {
                setIsLoading(false)
                setStatusMsg("")
            }
        },
        [],
    )

    const generate = useCallback(
        (payload: Record<string, unknown>) =>
            run(payload, Boolean(payload.previousInteractionId)),
        [run],
    )

    const current = chain.turns[chain.active] ?? null

    // Continues the selected turn. Only the prompt is sent: aspect ratio,
    // resolution and duration carry over from the interaction being continued.
    const refine = useCallback(
        (prompt: string) => {
            const from = chain.turns[chain.active]
            if (!from || !prompt.trim()) return
            return run({ prompt: prompt.trim(), previousInteractionId: from.interactionId }, true)
        },
        [chain, run],
    )

    const selectTurn = useCallback((index: number) => {
        setChain((prev) =>
            index >= 0 && index < prev.turns.length ? { ...prev, active: index } : prev,
        )
    }, [])

    return {
        isLoading,
        statusMsg,
        error,
        generate,
        refine,
        selectTurn,
        result: current?.result ?? null,
        interactionId: current?.interactionId ?? null,
        turns: chain.turns,
        activeTurn: chain.active,
    }
}

// ─── Scene Studio ─────────────────────────────────────────────────────────────

// Builds multi-shot scenes from a cast (uploaded media with roles) and
// timecoded shots. lib/omni-scene.ts turns that into Omni's tag syntax; this
// component owns the editing UI and the 30s continuation chain.

function newId(): string {
    return Math.random().toString(36).slice(2, 10)
}

const ROLE_LABELS: Record<SceneAssetRole, string> = {
    reference: "Reference",
    first_frame: "First frame",
    last_frame: "Last frame",
}

function CastEditor({
    cast,
    onChange,
    isContinuation,
}: {
    cast: SceneAsset[]
    onChange: (next: SceneAsset[]) => void
    isContinuation: boolean
}) {
    const imageInputRef = useRef<HTMLInputElement>(null)
    const videoInputRef = useRef<HTMLInputElement>(null)

    const imageCount = cast.filter((a) => a.kind === "image").length
    const videoCount = cast.filter((a) => a.kind === "video").length

    const uniqueName = (base: string) => {
        const taken = new Set(cast.map((a) => a.name.toLowerCase()))
        let i = 1
        while (taken.has(`${base}${i}`.toLowerCase())) i++
        return `${base}${i}`
    }

    const handleAddImage = async (file: File) => {
        const { base64, mimeType, preview } = await fileToBase64(file)
        onChange([
            ...cast,
            {
                id: newId(),
                kind: "image",
                name: uniqueName("Image"),
                // References are the safe default; frames are opted into.
                role: "reference",
                base64,
                mimeType,
                preview,
            },
        ])
    }

    const handleAddVideo = (file: File) => {
        const reader = new FileReader()
        reader.onload = () => {
            const base64 = (reader.result as string).split(",")[1]
            onChange([
                ...cast,
                {
                    id: newId(),
                    kind: "video",
                    name: uniqueName("Clip"),
                    role: "reference",
                    base64,
                    mimeType: file.type || "video/mp4",
                },
            ])
        }
        reader.readAsDataURL(file)
    }

    const update = (id: string, patch: Partial<SceneAsset>) => {
        onChange(
            cast.map((a) => {
                if (a.id === id) return { ...a, ...patch }
                // Only one asset may hold each frame role.
                if (patch.role && patch.role !== "reference" && a.role === patch.role) {
                    return { ...a, role: "reference" }
                }
                return a
            }),
        )
    }

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between">
                <label className="text-sm font-medium">Cast &amp; media</label>
                <div className="flex gap-2">
                    <Button
                        variant="outline"
                        size="sm"
                        className="h-7 text-xs"
                        disabled={imageCount >= SCENE_MAX_REFERENCE_IMAGES + 2}
                        onClick={() => imageInputRef.current?.click()}
                    >
                        <Plus className="mr-1 h-3 w-3" /> Image
                    </Button>
                    <Button
                        variant="outline"
                        size="sm"
                        className="h-7 text-xs"
                        disabled={videoCount >= SCENE_MAX_REFERENCE_VIDEOS}
                        onClick={() => videoInputRef.current?.click()}
                    >
                        <Plus className="mr-1 h-3 w-3" /> Reference clip
                    </Button>
                </div>
            </div>

            {cast.length === 0 ? (
                <p className="text-xs text-zinc-500 dark:text-zinc-400">
                    Optional. Add characters, props, style references or opening/closing frames,
                    then mention them in shots as <code>@Name</code>.
                </p>
            ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {cast.map((a) => (
                        <div
                            key={a.id}
                            className="flex gap-2 rounded-lg border border-zinc-200/50 dark:border-zinc-800/50 p-2"
                        >
                            {a.kind === "image" && a.preview ? (
                                <img
                                    src={a.preview}
                                    alt={a.name}
                                    className="h-16 w-16 shrink-0 rounded object-cover"
                                />
                            ) : (
                                <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded bg-indigo-500/10">
                                    <Video className="h-6 w-6 text-indigo-500" />
                                </div>
                            )}
                            <div className="min-w-0 flex-1 space-y-1">
                                <div className="flex items-center gap-1">
                                    <span className="text-xs text-zinc-500">@</span>
                                    <input
                                        value={a.name}
                                        onChange={(e) =>
                                            update(a.id, { name: sanitizeAssetName(e.target.value) })
                                        }
                                        aria-label="Cast name"
                                        className="h-7 w-full min-w-0 rounded border border-zinc-200 dark:border-zinc-700 bg-transparent px-1.5 text-xs"
                                    />
                                    <button
                                        onClick={() => onChange(cast.filter((c) => c.id !== a.id))}
                                        className="rounded-full p-1 hover:bg-red-500/20"
                                        title="Remove"
                                        aria-label={`Remove ${a.name}`}
                                    >
                                        <X className="h-3 w-3" />
                                    </button>
                                </div>
                                {a.kind === "image" ? (
                                    <Select
                                        value={isContinuation ? "reference" : a.role}
                                        onValueChange={(v) =>
                                            update(a.id, { role: v as SceneAssetRole })
                                        }
                                        disabled={isContinuation}
                                    >
                                        <SelectTrigger className="h-7 text-xs">
                                            <SelectValue />
                                        </SelectTrigger>
                                        <SelectContent>
                                            {SCENE_ASSET_ROLES.map((r) => (
                                                <SelectItem key={r} value={r}>
                                                    {ROLE_LABELS[r]}
                                                </SelectItem>
                                            ))}
                                        </SelectContent>
                                    </Select>
                                ) : (
                                    <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
                                        Character / object reference ·{" "}
                                        {((a.base64.length * 0.75) / 1024 / 1024).toFixed(1)} MB
                                    </p>
                                )}
                            </div>
                        </div>
                    ))}
                </div>
            )}

            <input
                ref={imageInputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={async (e) => {
                    const file = e.target.files?.[0]
                    e.target.value = ""
                    if (file) await handleAddImage(file)
                }}
            />
            <input
                ref={videoInputRef}
                type="file"
                accept="video/mp4,video/*"
                className="hidden"
                onChange={(e) => {
                    const file = e.target.files?.[0]
                    e.target.value = ""
                    if (file) handleAddVideo(file)
                }}
            />
        </div>
    )
}

function ShotEditor({
    shots,
    onChange,
    castNames,
    maxSeconds,
    timeHint,
}: {
    shots: SceneShot[]
    onChange: (next: SceneShot[]) => void
    castNames: string[]
    maxSeconds: number
    timeHint: string
}) {
    const update = (id: string, patch: Partial<SceneShot>) =>
        onChange(shots.map((s) => (s.id === id ? { ...s, ...patch } : s)))

    const handleAddShot = () => {
        const lastEnd = shots.length ? Math.max(...shots.map((s) => s.end)) : 0
        const start = Math.min(lastEnd, maxSeconds - 1)
        onChange([
            ...shots,
            { id: newId(), start, end: Math.min(start + 3, maxSeconds), description: "" },
        ])
    }

    const numberInput =
        "h-7 w-14 rounded border border-zinc-200 dark:border-zinc-700 bg-transparent px-1.5 text-xs"

    return (
        <div className="space-y-2">
            <div className="flex items-center justify-between">
                <label className="text-sm font-medium">Shots</label>
                <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-xs"
                    onClick={handleAddShot}
                    disabled={shots.some((s) => s.end >= maxSeconds)}
                >
                    <Plus className="mr-1 h-3 w-3" /> Shot
                </Button>
            </div>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">{timeHint}</p>

            {shots.map((s, i) => (
                <div
                    key={s.id}
                    className="space-y-1.5 rounded-lg border border-zinc-200/50 dark:border-zinc-800/50 p-2"
                >
                    <div className="flex items-center gap-1.5 text-xs">
                        <span className="font-medium text-zinc-600 dark:text-zinc-300">
                            Shot {i + 1}
                        </span>
                        <input
                            type="number"
                            min={0}
                            max={maxSeconds}
                            value={s.start}
                            onChange={(e) => update(s.id, { start: Number(e.target.value) })}
                            aria-label={`Shot ${i + 1} start (seconds)`}
                            className={numberInput}
                        />
                        <span>–</span>
                        <input
                            type="number"
                            min={1}
                            max={maxSeconds}
                            value={s.end}
                            onChange={(e) => update(s.id, { end: Number(e.target.value) })}
                            aria-label={`Shot ${i + 1} end (seconds)`}
                            className={numberInput}
                        />
                        <span className="text-zinc-500">s</span>
                        <div className="flex-1" />
                        {shots.length > 1 && (
                            <button
                                onClick={() => onChange(shots.filter((x) => x.id !== s.id))}
                                className="rounded-full p-1 hover:bg-red-500/20"
                                title="Remove shot"
                                aria-label={`Remove shot ${i + 1}`}
                            >
                                <X className="h-3 w-3" />
                            </button>
                        )}
                    </div>
                    <Textarea
                        value={s.description}
                        onChange={(e) => update(s.id, { description: e.target.value })}
                        placeholder={
                            i === 0
                                ? "Wide shot: @Image1 walks into a neon-lit diner, rain on the windows. Low jazz, rain hiss."
                                : "Cut to a close-up of @Image1's hands sliding a photo across the counter."
                        }
                        rows={2}
                        className="resize-none text-sm"
                    />
                    {castNames.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                            {castNames.map((n) => (
                                <button
                                    key={n}
                                    onClick={() =>
                                        update(s.id, {
                                            description: `${s.description}${
                                                s.description && !s.description.endsWith(" ") ? " " : ""
                                            }@${n} `,
                                        })
                                    }
                                    className="rounded-full border border-indigo-500/40 bg-indigo-500/10 px-2 py-0.5 text-[11px] text-indigo-700 dark:text-indigo-300 hover:bg-indigo-500/20"
                                >
                                    @{n}
                                </button>
                            ))}
                        </div>
                    )}
                </div>
            ))}
        </div>
    )
}

/** Reads a clip's length from its metadata — an extension returns the full, longer video. */
function useClipSeconds(result: VideoResult | null): number | null {
    // Tagged with the result it was measured from, so a stale reading for a
    // previous clip is never returned while the new one loads.
    const [measured, setMeasured] = useState<{ of: VideoResult; seconds: number } | null>(null)
    useEffect(() => {
        if (!result) return
        const url = URL.createObjectURL(videoBlob(result.videoBase64, result.mimeType))
        const el = document.createElement("video")
        el.preload = "metadata"
        el.onloadedmetadata = () => {
            if (Number.isFinite(el.duration)) setMeasured({ of: result, seconds: el.duration })
        }
        el.src = url
        return () => URL.revokeObjectURL(url)
    }, [result])
    return measured && measured.of === result ? measured.seconds : null
}

function SceneStudio() {
    const gen = useVideoGeneration()

    const [cast, setCast] = useState<SceneAsset[]>([])
    const [openingShots, setOpeningShots] = useState<SceneShot[]>([
        { id: newId(), start: 0, end: 4, description: "" },
        { id: newId(), start: 4, end: 8, description: "" },
    ])
    const [nextShots, setNextShots] = useState<SceneShot[]>([
        { id: newId(), start: 0, end: 5, description: "" },
    ])
    const [direction, setDirection] = useState("")
    const [isLoop, setIsLoop] = useState(false)
    const [aspect, setAspect] = useState("16:9")
    const [resolution, setResolution] = useState("720p")
    const [duration, setDuration] = useState("8")
    const [extDuration, setExtDuration] = useState("10")
    const [mode, setMode] = useState<"opening" | "continue">("opening")
    const [isPromptOpen, setIsPromptOpen] = useState(false)

    const clipSeconds = useClipSeconds(gen.result)
    const canContinue = Boolean(gen.interactionId)
    const isContinuation = mode === "continue" && canContinue
    const remaining = clipSeconds === null ? 10 : remainingExtensionSeconds(clipSeconds)

    // Keep the extension length within what is left of the 30s budget: the
    // picked value is clamped on read rather than rewritten in an effect.
    const extOptions = useMemo(
        () => OMNI_DURATIONS.filter((d) => Number(d) <= Math.max(remaining, OMNI_MIN_DURATION)),
        [remaining],
    )
    const extSeconds = extOptions.includes(extDuration as (typeof OMNI_DURATIONS)[number])
        ? extDuration
        : extOptions[extOptions.length - 1]

    const built = useMemo(
        () =>
            buildScenePrompt({
                shots: isContinuation ? nextShots : openingShots,
                cast,
                direction,
                loop: !isContinuation && isLoop,
                isContinuation,
            }),
        [isContinuation, nextShots, openingShots, cast, direction, isLoop],
    )

    const shotsEnd = Math.max(
        0,
        ...(isContinuation ? nextShots : openingShots).map((s) => s.end),
    )
    const hasBlockingWarning = built.warnings.some(
        (w) => w.startsWith("Add at least") || w.includes("ends before") || w.includes("needs a first frame"),
    )
    const isAtCeiling = isContinuation && remaining < OMNI_MIN_DURATION

    const handleGenerate = () => {
        if (hasBlockingWarning) return
        const media = {
            images: built.images,
            ...(built.referenceVideos.length ? { referenceVideos: built.referenceVideos } : {}),
        }
        if (isContinuation) {
            if (isAtCeiling) return
            gen.generate({
                prompt: built.prompt,
                durationSeconds: extSeconds,
                // Prompt + prior clip + references is ambiguous between
                // extend and edit, so name the task.
                task: "extend",
                previousInteractionId: gen.interactionId,
                ...media,
            })
            setNextShots([{ id: newId(), start: 0, end: 5, description: "" }])
        } else {
            gen.generate({
                prompt: built.prompt,
                aspectRatio: aspect,
                resolution,
                // Size the clip to the storyboard when it runs past the picker.
                durationSeconds: String(
                    Math.min(built.maxDuration, Math.max(Number(duration), shotsEnd)),
                ),
                ...media,
            })
        }
    }

    const castNames = cast.map((a) => a.name).filter(Boolean)

    return (
        <div className="grid gap-6 md:grid-cols-2">
            <Card>
                <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                        <Clapperboard className="h-5 w-5" />
                        Scene Studio
                    </CardTitle>
                    <CardDescription>
                        Storyboard multi-shot scenes with a consistent cast, then keep the
                        scene going — up to {OMNI_MAX_EXTENDED_SECONDS}s in total
                    </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                    {canContinue && (
                        <div className="grid grid-cols-2 gap-1 rounded-lg bg-zinc-100 dark:bg-zinc-900 p-1">
                            {(["opening", "continue"] as const).map((m) => (
                                <button
                                    key={m}
                                    onClick={() => setMode(m)}
                                    className={`rounded-md px-2 py-1.5 text-xs font-medium transition-colors ${
                                        mode === m
                                            ? "bg-white dark:bg-zinc-800 shadow-sm"
                                            : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"
                                    }`}
                                >
                                    {m === "opening" ? "New opening clip" : "Continue selected clip"}
                                </button>
                            ))}
                        </div>
                    )}

                    <CastEditor cast={cast} onChange={setCast} isContinuation={isContinuation} />

                    {isContinuation ? (
                        <ShotEditor
                            key="continue"
                            shots={nextShots}
                            onChange={setNextShots}
                            castNames={castNames}
                            maxSeconds={10}
                            timeHint="0s is where the extension starts. Write a cut (e.g. “cut to a new scene with the same characters”) or let the action carry on."
                        />
                    ) : (
                        <ShotEditor
                            key="opening"
                            shots={openingShots}
                            onChange={setOpeningShots}
                            castNames={castNames}
                            maxSeconds={OMNI_MAX_DURATION}
                            timeHint={`One clip holds up to ${OMNI_MAX_DURATION}s; each shot is a timecoded beat. Mention cast with @Name.`}
                        />
                    )}

                    <div className="space-y-2">
                        <label className="text-sm font-medium">Direction (optional)</label>
                        <Textarea
                            value={direction}
                            onChange={(e) => setDirection(e.target.value)}
                            placeholder="Style, camera and audio for the whole scene, e.g. “35mm film grain, handheld. A slow synth score swells under the dialogue.”"
                            rows={2}
                            className="resize-none text-sm"
                        />
                    </div>

                    {isContinuation ? (
                        <div className="space-y-2">
                            <label className="text-sm font-medium">Extension length</label>
                            <Select value={extSeconds} onValueChange={setExtDuration}>
                                <SelectTrigger>
                                    <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                    {extOptions.map((d) => (
                                        <SelectItem key={d} value={d}>
                                            +{d} seconds
                                        </SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                            <p className="text-xs text-zinc-500 dark:text-zinc-400">
                                {clipSeconds !== null
                                    ? `Selected clip is ${clipSeconds.toFixed(1)}s — ${remaining.toFixed(0)}s left before the ${OMNI_MAX_EXTENDED_SECONDS}s limit.`
                                    : `Extensions add up to 10s, to ${OMNI_MAX_EXTENDED_SECONDS}s in total.`}
                            </p>
                        </div>
                    ) : (
                        <>
                            <VideoConfigPanel
                                aspectRatio={aspect}
                                onAspectRatioChange={setAspect}
                                resolution={resolution}
                                onResolutionChange={setResolution}
                                durationSeconds={duration}
                                onDurationChange={setDuration}
                                maxDuration={built.maxDuration}
                            />
                            <label className="flex items-center gap-2 text-sm">
                                <input
                                    type="checkbox"
                                    checked={isLoop}
                                    onChange={(e) => setIsLoop(e.target.checked)}
                                    className="h-4 w-4 accent-indigo-500"
                                />
                                Seamless loop (the first frame is also the last)
                            </label>
                        </>
                    )}

                    {built.warnings.length > 0 && (
                        <ul className="space-y-0.5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-700 dark:text-amber-400 list-disc list-inside">
                            {built.warnings.map((w) => (
                                <li key={w}>{w}</li>
                            ))}
                        </ul>
                    )}

                    <div className="rounded-lg border border-zinc-200/50 dark:border-zinc-800/50">
                        <button
                            onClick={() => setIsPromptOpen((v) => !v)}
                            className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-zinc-600 dark:text-zinc-300"
                            aria-expanded={isPromptOpen}
                        >
                            Prompt sent to Omni
                            <span>{isPromptOpen ? "Hide" : "Show"}</span>
                        </button>
                        {isPromptOpen && (
                            <pre className="max-h-56 overflow-auto whitespace-pre-wrap border-t border-zinc-200/50 dark:border-zinc-800/50 px-3 py-2 text-[11px] leading-relaxed text-zinc-700 dark:text-zinc-300">
                                {built.prompt || "(empty)"}
                            </pre>
                        )}
                    </div>

                    <Button
                        onClick={handleGenerate}
                        disabled={gen.isLoading || hasBlockingWarning || isAtCeiling}
                        className="w-full pulse-glow"
                    >
                        {gen.isLoading ? (
                            <>
                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                {isContinuation ? "Extending scene…" : "Shooting scene…"}
                            </>
                        ) : isContinuation ? (
                            <>
                                <Plus className="mr-2 h-4 w-4" />
                                {isAtCeiling
                                    ? `Reached the ${OMNI_MAX_EXTENDED_SECONDS}s limit`
                                    : `Continue scene (+${extSeconds}s)`}
                            </>
                        ) : (
                            <>
                                <Clapperboard className="mr-2 h-4 w-4" />
                                Generate Scene
                            </>
                        )}
                    </Button>

                    {gen.error && (
                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                            <p className="text-sm text-red-900 dark:text-red-100">{gen.error}</p>
                        </div>
                    )}
                </CardContent>
            </Card>
            <VideoOutput
                result={gen.result}
                isLoading={gen.isLoading}
                statusMsg={gen.statusMsg}
                error={gen.error}
                tabKey="scene"
                turns={gen.turns}
                activeTurn={gen.activeTurn}
                onSelectTurn={gen.selectTurn}
                onRefine={gen.refine}
            />
        </div>
    )
}

// ─── Page ─────────────────────────────────────────────────────────────────────

export default function VideosPage() {
    const [activeTab, setActiveTab] = useState("text")

    // ── Text-to-video state
    const [txtPrompt, setTxtPrompt] = useState("")
    const [txtAspect, setTxtAspect] = useState("16:9")
    const [txtRes, setTxtRes] = useState("720p")
    const [txtDur, setTxtDur] = useState("8")
    const txtGen = useVideoGeneration()

    // ── Image-to-video state
    const [img2vPrompt, setImg2vPrompt] = useState("")
    const [img2vImage, setImg2vImage] = useState<{ base64: string; mimeType: string; preview: string } | null>(null)
    const [img2vAspect, setImg2vAspect] = useState("16:9")
    const [img2vRes, setImg2vRes] = useState("720p")
    const [img2vDur, setImg2vDur] = useState("8")
    const img2vGen = useVideoGeneration()

    // ── Reference images state
    const [refPrompt, setRefPrompt] = useState("")
    const [refImages, setRefImages] = useState<(ReferenceImageSlot | null)[]>([null, null, null])
    const [refAspect, setRefAspect] = useState("16:9")
    const [refRes, setRefRes] = useState("720p")
    const [refDur, setRefDur] = useState("8")
    const refGen = useVideoGeneration()

    // ── Interpolation state
    const [interpPrompt, setInterpPrompt] = useState("")
    const [interpFirst, setInterpFirst] = useState<{ base64: string; mimeType: string; preview: string } | null>(null)
    const [interpLast, setInterpLast] = useState<{ base64: string; mimeType: string; preview: string } | null>(null)
    const [interpAspect, setInterpAspect] = useState("16:9")
    const [interpRes, setInterpRes] = useState("720p")
    const [interpDur, setInterpDur] = useState("8")
    const interpGen = useVideoGeneration()

    // ── Extension state
    const [extPrompt, setExtPrompt] = useState("")
    const [extVideo, setExtVideo] = useState<{ base64: string; mimeType: string } | null>(null)
    const [extAspect, setExtAspect] = useState("16:9")
    const [extRes, setExtRes] = useState("720p")
    const [extDur, setExtDur] = useState("8")
    const extGen = useVideoGeneration()

    // ── Omni editing state (Gemini Omni Flash)
    const [omniPrompt, setOmniPrompt] = useState("")
    const [omniVideo, setOmniVideo] = useState<{ base64: string; mimeType: string } | null>(null)
    const [omniAspect, setOmniAspect] = useState("16:9")
    const [omniRes, setOmniRes] = useState("720p")
    const [omniDuration, setOmniDuration] = useState("none")
    const omniGen = useVideoGeneration()

    // ── Handlers ──

    const handleTextGen = () => {
        if (!txtPrompt.trim()) return
        txtGen.generate({
            prompt: txtPrompt,
            aspectRatio: txtAspect,
            resolution: txtRes,
            durationSeconds: txtDur,
        })
    }

    const handleImg2v = () => {
        if (!img2vPrompt.trim() || !img2vImage) return
        img2vGen.generate({
            prompt: img2vPrompt,
            aspectRatio: img2vAspect,
            resolution: img2vRes,
            durationSeconds: img2vDur,
            images: [{ base64: img2vImage.base64, mimeType: img2vImage.mimeType }],
        })
    }

    const handleRefGen = () => {
        const filled = refImages.filter((r) => r !== null) as ReferenceImageSlot[]
        if (!refPrompt.trim() || filled.length === 0) return
        refGen.generate({
            prompt: refPrompt,
            aspectRatio: refAspect,
            resolution: refRes,
            durationSeconds: refDur,
            images: filled.map((r) => ({ base64: r.base64, mimeType: r.mimeType })),
        })
    }

    // Two images are read as first and last frame; one alone just seeds the clip.
    const handleInterp = () => {
        if (!interpFirst) return
        interpGen.generate({
            prompt: interpPrompt,
            aspectRatio: interpAspect,
            resolution: interpRes,
            durationSeconds: fitOmniDuration(interpDur, OMNI_MAX_SHORT_DURATION),
            images: [
                { base64: interpFirst.base64, mimeType: interpFirst.mimeType },
                ...(interpLast
                    ? [{ base64: interpLast.base64, mimeType: interpLast.mimeType }]
                    : []),
            ],
        })
    }

    // Extension continues either an uploaded clip or the last clip Omni made.
    const handleExtend = () => {
        if (!extVideo && !extGen.interactionId) return
        extGen.generate({
            prompt: extPrompt.trim() || "Continue the scene.",
            aspectRatio: extAspect,
            resolution: extRes,
            durationSeconds: fitOmniDuration(extDur, OMNI_MAX_SHORT_DURATION),
            // Omni infers the mode from the prompt, but an uploaded clip plus
            // text is ambiguous between extend and edit, so name the task.
            task: "extend",
            ...(extVideo
                ? { video: { base64: extVideo.base64, mimeType: extVideo.mimeType } }
                : { previousInteractionId: extGen.interactionId }),
        })
    }

    const handleOmni = () => {
        if (!omniPrompt.trim()) return
        omniGen.generate({
            prompt: omniPrompt,
            aspectRatio: omniAspect,
            resolution: omniRes,
            ...(omniDuration !== "none" ? { durationSeconds: omniDuration } : {}),
            // With a source clip this is an edit; without one it is plain
            // text-to-video, which the model infers perfectly well on its own.
            ...(omniVideo
                ? {
                      task: "edit",
                      video: { base64: omniVideo.base64, mimeType: omniVideo.mimeType },
                  }
                : {}),
        })
    }

    const updateRefImage = (
        idx: number,
        val: { base64: string; mimeType: string; preview: string } | null
    ) => {
        setRefImages((prev) => {
            const next = [...prev]
            next[idx] = val
            return next
        })
    }

    return (
        <div className="relative min-h-screen overflow-hidden">
            <div className="mega-bg fixed inset-0" />

            <div className="relative z-10 container mx-auto px-4 py-8 max-w-7xl">
                <div className="mb-8 flex items-center justify-between">
                    <div>
                        <h1 className="text-4xl md:text-5xl font-bold tracking-tight gradient-text mb-2">
                            🎬 Video Generation
                        </h1>
                        <p className="text-lg text-zinc-700 dark:text-zinc-300">
                            Generate, edit and extend 3–15s videos with Gemini Omni Flash —
                            every result can be edited again, turn by turn
                        </p>
                        <div className="flex items-center gap-2 mt-3 flex-wrap">
                            <span className="px-3 py-1 rounded-full bg-indigo-500/20 border border-indigo-500/50 text-xs font-semibold text-indigo-600 dark:text-indigo-400">
                                ⚡ POWERED BY GEMINI OMNI FLASH
                            </span>
                            <span className="px-3 py-1 rounded-full bg-emerald-500/20 border border-emerald-500/50 text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                                🎵 NATIVE AUDIO
                            </span>
                            <span className="px-3 py-1 rounded-full bg-sky-500/20 border border-sky-500/50 text-xs font-semibold text-sky-600 dark:text-sky-400">
                                🖼 UP TO 4K
                            </span>
                            <span className="px-3 py-1 rounded-full bg-fuchsia-500/20 border border-fuchsia-500/50 text-xs font-semibold text-fuchsia-600 dark:text-fuchsia-400">
                                ✨ CONVERSATIONAL EDITING
                            </span>
                            <a
                                href="/film"
                                className="px-3 py-1 rounded-full bg-amber-500/20 border border-amber-500/50 text-xs font-semibold text-amber-700 dark:text-amber-400 hover:bg-amber-500/30"
                            >
                                🎞️ FILM STUDIO: SCRIPT → STORYBOARD → SHOOT
                            </a>
                        </div>
                    </div>
                    <ThemeToggle />
                </div>

                <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-6">
                    <TabsList className="grid h-auto w-full grid-cols-3 md:grid-cols-7">
                        <TabsTrigger value="scene">🎬 Scene Studio</TabsTrigger>
                        <TabsTrigger value="text">Text → Video</TabsTrigger>
                        <TabsTrigger value="image">Image → Video</TabsTrigger>
                        <TabsTrigger value="reference">Reference Images</TabsTrigger>
                        <TabsTrigger value="interpolation">Interpolation</TabsTrigger>
                        <TabsTrigger value="extend">Extend Video</TabsTrigger>
                        <TabsTrigger value="omni">Edit ✨ Omni</TabsTrigger>
                    </TabsList>

                    {/* ── Scene Studio: multi-shot storyboards + 30s continuation ── */}
                    {/* forceMount keeps the cast, shots and clip chain when switching tabs. */}
                    <TabsContent value="scene" forceMount className="data-[state=inactive]:hidden">
                        <SceneStudio />
                    </TabsContent>

                    {/* ── Text-to-Video ── */}
                    <TabsContent value="text">
                        <div className="grid gap-6 md:grid-cols-2">
                            <Card>
                                <CardHeader>
                                    <CardTitle>Text to Video</CardTitle>
                                    <CardDescription>
                                        Describe a scene and Omni will generate a 3–15s video with native audio
                                    </CardDescription>
                                </CardHeader>
                                <CardContent className="space-y-4">
                                    <div className="space-y-2">
                                        <label className="text-sm font-medium">Prompt *</label>
                                        <Textarea
                                            placeholder={`A cinematic close-up of two astronauts floating in space, Earth reflecting in their visors. One whispers, "We made it." Ambient space soundtrack.`}
                                            value={txtPrompt}
                                            onChange={(e) => setTxtPrompt(e.target.value)}
                                            rows={5}
                                            className="resize-none"
                                        />
                                        <p className="text-xs text-zinc-500 dark:text-zinc-400">
                                            Tip: Use quotes for dialogue, describe sounds and ambient noise for richer audio.
                                        </p>
                                    </div>

                                    <VideoConfigPanel
                                        aspectRatio={txtAspect}
                                        onAspectRatioChange={setTxtAspect}
                                        resolution={txtRes}
                                        onResolutionChange={setTxtRes}
                                        durationSeconds={txtDur}
                                        onDurationChange={setTxtDur}
                                    />

                                    <Button
                                        onClick={handleTextGen}
                                        disabled={txtGen.isLoading || !txtPrompt.trim()}
                                        className="w-full pulse-glow"
                                    >
                                        {txtGen.isLoading ? (
                                            <>
                                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                                Generating…
                                            </>
                                        ) : (
                                            <>
                                                <Video className="mr-2 h-4 w-4" />
                                                Generate Video
                                            </>
                                        )}
                                    </Button>

                                    {txtGen.error && (
                                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                                            <p className="text-sm text-red-900 dark:text-red-100">{txtGen.error}</p>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                            <VideoOutput
                                result={txtGen.result}
                                isLoading={txtGen.isLoading}
                                statusMsg={txtGen.statusMsg}
                                error={txtGen.error}
                                tabKey="text"
                                turns={txtGen.turns}
                                activeTurn={txtGen.activeTurn}
                                onSelectTurn={txtGen.selectTurn}
                                onRefine={txtGen.refine}
                            />
                        </div>
                    </TabsContent>

                    {/* ── Image-to-Video ── */}
                    <TabsContent value="image">
                        <div className="grid gap-6 md:grid-cols-2">
                            <Card>
                                <CardHeader>
                                    <CardTitle>Image to Video</CardTitle>
                                    <CardDescription>
                                        Animate a starting image with a text prompt
                                    </CardDescription>
                                </CardHeader>
                                <CardContent className="space-y-4">
                                    <ImageDropZone
                                        label="Starting Frame *"
                                        value={img2vImage}
                                        onChange={setImg2vImage}
                                    />

                                    <div className="space-y-2">
                                        <label className="text-sm font-medium">Motion Prompt *</label>
                                        <Textarea
                                            placeholder="Describe how the scene should animate — camera motion, subject action, ambient sounds…"
                                            value={img2vPrompt}
                                            onChange={(e) => setImg2vPrompt(e.target.value)}
                                            rows={4}
                                            className="resize-none"
                                        />
                                    </div>

                                    <VideoConfigPanel
                                        aspectRatio={img2vAspect}
                                        onAspectRatioChange={setImg2vAspect}
                                        resolution={img2vRes}
                                        onResolutionChange={setImg2vRes}
                                        durationSeconds={img2vDur}
                                        onDurationChange={setImg2vDur}
                                    />

                                    <Button
                                        onClick={handleImg2v}
                                        disabled={img2vGen.isLoading || !img2vImage || !img2vPrompt.trim()}
                                        className="w-full pulse-glow"
                                    >
                                        {img2vGen.isLoading ? (
                                            <>
                                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                                Generating…
                                            </>
                                        ) : (
                                            <>
                                                <Video className="mr-2 h-4 w-4" />
                                                Animate Image
                                            </>
                                        )}
                                    </Button>

                                    {img2vGen.error && (
                                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                                            <p className="text-sm text-red-900 dark:text-red-100">{img2vGen.error}</p>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                            <VideoOutput
                                result={img2vGen.result}
                                isLoading={img2vGen.isLoading}
                                statusMsg={img2vGen.statusMsg}
                                error={img2vGen.error}
                                tabKey="image"
                                turns={img2vGen.turns}
                                activeTurn={img2vGen.activeTurn}
                                onSelectTurn={img2vGen.selectTurn}
                                onRefine={img2vGen.refine}
                            />
                        </div>
                    </TabsContent>

                    {/* ── Reference Images ── */}
                    <TabsContent value="reference">
                        <div className="grid gap-6 md:grid-cols-2">
                            <Card>
                                <CardHeader>
                                    <CardTitle>Reference Images</CardTitle>
                                    <CardDescription>
                                        Provide up to 3 reference images — Omni draws on them as your prompt directs
                                    </CardDescription>
                                </CardHeader>
                                <CardContent className="space-y-4">
                                    <div className="grid grid-cols-3 gap-3">
                                        {refImages.map((img, idx) => (
                                            <ImageDropZone
                                                key={idx}
                                                label={`Reference ${idx + 1}${idx === 0 ? " *" : ""}`}
                                                value={img}
                                                onChange={(v) => updateRefImage(idx, v)}
                                            />
                                        ))}
                                    </div>

                                    <div className="space-y-2">
                                        <label className="text-sm font-medium">Scene Prompt *</label>
                                        <Textarea
                                            placeholder="Describe what should happen in the video using the reference subjects…"
                                            value={refPrompt}
                                            onChange={(e) => setRefPrompt(e.target.value)}
                                            rows={4}
                                            className="resize-none"
                                        />
                                    </div>

                                    <VideoConfigPanel
                                        aspectRatio={refAspect}
                                        onAspectRatioChange={setRefAspect}
                                        resolution={refRes}
                                        onResolutionChange={setRefRes}
                                        durationSeconds={refDur}
                                        onDurationChange={setRefDur}
                                    />

                                    <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-3">
                                        <p className="text-xs text-amber-700 dark:text-amber-400">
                                            Omni decides how to use each reference image, so say in the prompt what role it should play.
                                        </p>
                                    </div>

                                    <Button
                                        onClick={handleRefGen}
                                        disabled={
                                            refGen.isLoading ||
                                            !refPrompt.trim() ||
                                            refImages.every((r) => r === null)
                                        }
                                        className="w-full pulse-glow"
                                    >
                                        {refGen.isLoading ? (
                                            <>
                                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                                Generating…
                                            </>
                                        ) : (
                                            <>
                                                <Video className="mr-2 h-4 w-4" />
                                                Generate with References
                                            </>
                                        )}
                                    </Button>

                                    {refGen.error && (
                                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                                            <p className="text-sm text-red-900 dark:text-red-100">{refGen.error}</p>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                            <VideoOutput
                                result={refGen.result}
                                isLoading={refGen.isLoading}
                                statusMsg={refGen.statusMsg}
                                error={refGen.error}
                                tabKey="reference"
                                turns={refGen.turns}
                                activeTurn={refGen.activeTurn}
                                onSelectTurn={refGen.selectTurn}
                                onRefine={refGen.refine}
                            />
                        </div>
                    </TabsContent>

                    {/* ── Interpolation ── */}
                    <TabsContent value="interpolation">
                        <div className="grid gap-6 md:grid-cols-2">
                            <Card>
                                <CardHeader>
                                    <CardTitle>First &amp; Last Frame Interpolation</CardTitle>
                                    <CardDescription>
                                        Define the opening and closing frames — Omni generates the journey between them
                                    </CardDescription>
                                </CardHeader>
                                <CardContent className="space-y-4">
                                    <div className="grid grid-cols-2 gap-4">
                                        <ImageDropZone
                                            label="First Frame *"
                                            value={interpFirst}
                                            onChange={setInterpFirst}
                                        />
                                        <ImageDropZone
                                            label="Last Frame (optional)"
                                            value={interpLast}
                                            onChange={setInterpLast}
                                        />
                                    </div>

                                    <div className="space-y-2">
                                        <label className="text-sm font-medium">Scene Prompt (optional)</label>
                                        <Textarea
                                            placeholder="Describe the transition or leave blank to let Omni decide…"
                                            value={interpPrompt}
                                            onChange={(e) => setInterpPrompt(e.target.value)}
                                            rows={3}
                                            className="resize-none"
                                        />
                                    </div>

                                    <VideoConfigPanel
                                        aspectRatio={interpAspect}
                                        onAspectRatioChange={setInterpAspect}
                                        resolution={interpRes}
                                        onResolutionChange={setInterpRes}
                                        durationSeconds={interpDur}
                                        onDurationChange={setInterpDur}
                                        maxDuration={OMNI_MAX_SHORT_DURATION}
                                    />

                                    <Button
                                        onClick={handleInterp}
                                        disabled={interpGen.isLoading || !interpFirst}
                                        className="w-full pulse-glow"
                                    >
                                        {interpGen.isLoading ? (
                                            <>
                                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                                Generating…
                                            </>
                                        ) : (
                                            <>
                                                <Video className="mr-2 h-4 w-4" />
                                                Generate Interpolation
                                            </>
                                        )}
                                    </Button>

                                    {interpGen.error && (
                                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                                            <p className="text-sm text-red-900 dark:text-red-100">{interpGen.error}</p>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                            <VideoOutput
                                result={interpGen.result}
                                isLoading={interpGen.isLoading}
                                statusMsg={interpGen.statusMsg}
                                error={interpGen.error}
                                tabKey="interpolation"
                                turns={interpGen.turns}
                                activeTurn={interpGen.activeTurn}
                                onSelectTurn={interpGen.selectTurn}
                                onRefine={interpGen.refine}
                            />
                        </div>
                    </TabsContent>

                    {/* ── Video Extension ── */}
                    <TabsContent value="extend">
                        <div className="grid gap-6 md:grid-cols-2">
                            <Card>
                                <CardHeader>
                                    <CardTitle>Extend Video</CardTitle>
                                    <CardDescription>
                                        Generate a seamless 3–10s continuation at the tail of a clip — chain it to keep going
                                    </CardDescription>
                                </CardHeader>
                                <CardContent className="space-y-4">
                                    <VideoDropZone
                                        label={
                                            extGen.interactionId && !extVideo
                                                ? "Source Video (optional — continuing the last result)"
                                                : "Source Video *"
                                        }
                                        value={extVideo}
                                        onChange={setExtVideo}
                                    />

                                    <div className="space-y-2">
                                        <label className="text-sm font-medium">Extension Prompt (optional)</label>
                                        <Textarea
                                            placeholder="Describe what should happen next — continues from the last second of the input video…"
                                            value={extPrompt}
                                            onChange={(e) => setExtPrompt(e.target.value)}
                                            rows={4}
                                            className="resize-none"
                                        />
                                    </div>

                                    <VideoConfigPanel
                                        aspectRatio={extAspect}
                                        onAspectRatioChange={setExtAspect}
                                        resolution={extRes}
                                        onResolutionChange={setExtRes}
                                        durationSeconds={extDur}
                                        onDurationChange={setExtDur}
                                        maxDuration={OMNI_MAX_SHORT_DURATION}
                                    />

                                    <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-3 space-y-1">
                                        <p className="text-xs text-amber-700 dark:text-amber-400 font-medium">
                                            Extension notes
                                        </p>
                                        <ul className="text-xs text-amber-700/80 dark:text-amber-400/80 space-y-0.5 list-disc list-inside">
                                            <li>
                                                Any uploaded clip works, up to {OMNI_MAX_INPUT_VIDEO_SECONDS}s
                                                — it need not have been generated here
                                            </li>
                                            <li>
                                                Each pass adds up to 10s, to {OMNI_MAX_EXTENDED_SECONDS}s
                                                in total; Omni uses the last 10s as context
                                            </li>
                                            <li>
                                                Video-to-video is region-restricted (unavailable in the EEA, UK,
                                                Switzerland and some US states)
                                            </li>
                                        </ul>
                                    </div>

                                    <Button
                                        onClick={handleExtend}
                                        disabled={extGen.isLoading || (!extVideo && !extGen.interactionId)}
                                        className="w-full pulse-glow"
                                    >
                                        {extGen.isLoading ? (
                                            <>
                                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                                Extending…
                                            </>
                                        ) : (
                                            <>
                                                <Plus className="mr-2 h-4 w-4" />
                                                Extend Video
                                            </>
                                        )}
                                    </Button>

                                    {extGen.error && (
                                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                                            <p className="text-sm text-red-900 dark:text-red-100">{extGen.error}</p>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                            <VideoOutput
                                result={extGen.result}
                                isLoading={extGen.isLoading}
                                statusMsg={extGen.statusMsg}
                                error={extGen.error}
                                tabKey="extend"
                                turns={extGen.turns}
                                activeTurn={extGen.activeTurn}
                                onSelectTurn={extGen.selectTurn}
                                onRefine={extGen.refine}
                            />
                        </div>
                    </TabsContent>

                    {/* ── Omni: Video Editing & Turn-by-Turn ── */}
                    <TabsContent value="omni">
                        <div className="grid gap-6 md:grid-cols-2">
                            <Card>
                                <CardHeader>
                                    <CardTitle className="flex items-center gap-2">
                                        Edit &amp; Refine
                                        <span className="px-2 py-0.5 rounded-full bg-fuchsia-500/20 border border-fuchsia-500/50 text-[10px] font-semibold text-fuchsia-600 dark:text-fuchsia-400">
                                            GEMINI OMNI FLASH
                                        </span>
                                    </CardTitle>
                                    <CardDescription>
                                        Restyle, inpaint, or rewrite a clip — then refine the result
                                        turn-by-turn. Leave the video empty to generate from text alone.
                                    </CardDescription>
                                </CardHeader>
                                <CardContent className="space-y-4">
                                    <VideoDropZone
                                        label="Source Video (optional — required for edits)"
                                        value={omniVideo}
                                        onChange={setOmniVideo}
                                    />

                                    <div className="space-y-2">
                                        <label className="text-sm font-medium">
                                            {omniVideo ? "Edit Instruction *" : "Prompt *"}
                                        </label>
                                        <Textarea
                                            placeholder={
                                                omniVideo
                                                    ? `Simple edits work best, e.g. "Make this video anime" or "Change the text on the sign to say Omni". Add "Keep everything else the same" to preserve the rest.`
                                                    : `A continuous, unbroken handheld shot of a tabby cat on a sunny windowsill. Gentle breeze, distant bird chirps. No dialogue.`
                                            }
                                            value={omniPrompt}
                                            onChange={(e) => setOmniPrompt(e.target.value)}
                                            rows={4}
                                            className="resize-none"
                                        />
                                        <p className="text-xs text-zinc-500 dark:text-zinc-400">
                                            Omni renders on-screen text accurately and generates native
                                            audio. Describe the audio you want for best results.
                                        </p>
                                    </div>

                                    <div className="grid grid-cols-3 gap-4">
                                        <div className="space-y-2">
                                            <label className="text-sm font-medium">Aspect Ratio</label>
                                            <Select value={omniAspect} onValueChange={setOmniAspect}>
                                                <SelectTrigger>
                                                    <SelectValue />
                                                </SelectTrigger>
                                                <SelectContent>
                                                    <SelectItem value="16:9">16:9 (Landscape)</SelectItem>
                                                    <SelectItem value="9:16">9:16 (Portrait)</SelectItem>
                                                </SelectContent>
                                            </Select>
                                        </div>
                                        <div className="space-y-2">
                                            <label className="text-sm font-medium">Resolution</label>
                                            <Select value={omniRes} onValueChange={setOmniRes}>
                                                <SelectTrigger>
                                                    <SelectValue />
                                                </SelectTrigger>
                                                <SelectContent>
                                                    {OMNI_RESOLUTIONS.map((r) => (
                                                        <SelectItem key={r} value={r}>
                                                            {RESOLUTION_LABELS[r] ?? r.toUpperCase()}
                                                        </SelectItem>
                                                    ))}
                                                </SelectContent>
                                            </Select>
                                        </div>
                                        <div className="space-y-2">
                                            <label className="text-sm font-medium">Duration</label>
                                            <Select value={omniDuration} onValueChange={setOmniDuration}>
                                                <SelectTrigger>
                                                    <SelectValue />
                                                </SelectTrigger>
                                                <SelectContent>
                                                    <SelectItem value="none">Auto (model decides)</SelectItem>
                                                    {OMNI_DURATIONS.map((d) => (
                                                        <SelectItem key={d} value={d}>
                                                            {d} seconds
                                                        </SelectItem>
                                                    ))}
                                                </SelectContent>
                                            </Select>
                                        </div>
                                    </div>

                                    <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-3">
                                        <p className="text-xs text-amber-700 dark:text-amber-400">
                                            Uploading a video to edit is region-restricted — unavailable
                                            in the EEA, UK, Switzerland, and some US states. Source clips
                                            should be ≤{OMNI_MAX_INPUT_VIDEO_SECONDS}s for best results.
                                        </p>
                                    </div>

                                    <Button
                                        onClick={handleOmni}
                                        disabled={omniGen.isLoading || !omniPrompt.trim()}
                                        className="w-full pulse-glow"
                                    >
                                        {omniGen.isLoading ? (
                                            <>
                                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                                Working…
                                            </>
                                        ) : (
                                            <>
                                                <Video className="mr-2 h-4 w-4" />
                                                {omniVideo ? "Edit Video" : "Generate Video"}
                                            </>
                                        )}
                                    </Button>

                                    {omniGen.error && (
                                        <div className="rounded-lg bg-red-500/20 border border-red-500/30 p-4">
                                            <p className="text-sm text-red-900 dark:text-red-100">{omniGen.error}</p>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                            <VideoOutput
                                result={omniGen.result}
                                isLoading={omniGen.isLoading}
                                statusMsg={omniGen.statusMsg}
                                error={omniGen.error}
                                tabKey="omni"
                                turns={omniGen.turns}
                                activeTurn={omniGen.activeTurn}
                                onSelectTurn={omniGen.selectTurn}
                                onRefine={omniGen.refine}
                                latencyHint="Omni Flash typically takes 30s–3 min"
                            />
                        </div>
                    </TabsContent>
                </Tabs>

                {/* Info footer */}
                <div className="mt-8 rounded-xl glass-card border border-zinc-200/50 dark:border-zinc-800/50 p-6">
                    <h3 className="text-sm font-semibold text-zinc-700 dark:text-zinc-300 mb-3">
                        About Gemini Omni Flash
                    </h3>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs text-zinc-500 dark:text-zinc-400">
                        <div>
                            <p className="font-medium text-zinc-700 dark:text-zinc-300 mb-1">Resolution</p>
                            <p>360p · 720p · 1080p · 4K (1080p and 4K upscaled)</p>
                        </div>
                        <div>
                            <p className="font-medium text-zinc-700 dark:text-zinc-300 mb-1">Duration</p>
                            <p>3–15s @ 24fps</p>
                        </div>
                        <div>
                            <p className="font-medium text-zinc-700 dark:text-zinc-300 mb-1">Audio</p>
                            <p>Natively generated — dialogue, SFX, ambient</p>
                        </div>
                        <div>
                            <p className="font-medium text-zinc-700 dark:text-zinc-300 mb-1">Latency</p>
                            <p>~30s – 3 min depending on load</p>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    )
}
