/**
 * Gemini Omni Flash option surface, shared by the client UI and the API routes.
 *
 * Kept separate from `lib/omni-video.ts` so the videos page can import these
 * without pulling the `@google/genai` SDK (and `Buffer`) into the client bundle.
 */

/**
 * Gemini Omni 1.2 Flash (GA 2026-11-05): 3–15s clips, better consistency
 * across reference images, 30% cheaper output. gemini-omni-1.1-flash is
 * auto-routed here from 2026-12-03.
 */
export const OMNI_VIDEO_MODEL = "gemini-omni-1.2-flash"

/** Output resolutions. 1080p and 4k are produced by upscaling. */
export const OMNI_RESOLUTIONS = ["360p", "720p", "1080p", "4k"] as const

/** Omni emits 3–15s clips at 24 FPS; it defaults to 10s when no duration is set. */
export const OMNI_MIN_DURATION = 3
export const OMNI_MAX_DURATION = 15
/**
 * First/last-frame interpolation, each extension turn, and clips with more
 * than one reference video are limited to 10s.
 */
export const OMNI_MAX_SHORT_DURATION = 10

/** Selectable clip lengths, as strings for use directly in a <Select>. */
export const OMNI_DURATIONS = [
    "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15",
] as const

/** Input video is capped at 15s for editing; extension looks back at the last 10s. */
export const OMNI_MAX_INPUT_VIDEO_SECONDS = 15
export const OMNI_EXTENSION_LOOKBACK_SECONDS = 10

/** 11–15s clips take one reference video of up to 3s; 3–10s clips take up to 3. */
export const OMNI_LONG_CLIP_MAX_REFERENCE_VIDEOS = 1
export const OMNI_LONG_CLIP_REFERENCE_VIDEO_SECONDS = 3

/** The longest clip Omni accepts for a request of this shape. */
export function omniDurationCap({
    isInterpolation = false,
    isExtension = false,
    referenceVideoCount = 0,
}: { isInterpolation?: boolean; isExtension?: boolean; referenceVideoCount?: number } = {}): number {
    return isInterpolation || isExtension || referenceVideoCount > OMNI_LONG_CLIP_MAX_REFERENCE_VIDEOS
        ? OMNI_MAX_SHORT_DURATION
        : OMNI_MAX_DURATION
}

/** The selectable durations up to `cap`. */
export function omniDurationOptions(cap: number = OMNI_MAX_DURATION): string[] {
    return OMNI_DURATIONS.filter((d) => Number(d) <= cap)
}

/** `value` pulled into [OMNI_MIN_DURATION, cap], as a <Select> value. */
export function fitOmniDuration(value: string, cap: number = OMNI_MAX_DURATION): string {
    const secs = Number(value)
    if (!Number.isFinite(secs)) return String(Math.min(OMNI_MAX_SHORT_DURATION, cap))
    return String(Math.min(cap, Math.max(OMNI_MIN_DURATION, Math.round(secs))))
}

/**
 * Explicit task hints for `generation_config.video_config.task`.
 *
 * Omni infers the mode from the prompt and inputs on its own, and Google
 * recommends leaning on prompting because pinning the task "adds some
 * constraints". So we only send it where inference is genuinely ambiguous:
 * a source video plus text could be read as an edit, an extension, or mere
 * video understanding. Pure text/image/reference generation is left to the
 * model.
 */
export const OMNI_VIDEO_TASKS = [
    "text_to_video",
    "image_to_video",
    "reference_to_video",
    "edit",
    "extend",
] as const

export type OmniVideoTask = (typeof OMNI_VIDEO_TASKS)[number]
