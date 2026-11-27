import { downscaleImage } from "@/lib/film/client"

interface InlineImage {
    base64: string
    mimeType: string
}

/**
 * Hosts cap request bodies (Vercel answers anything over 4.5 MB with a plain-text
 * 413 "Request Entity Too Large"), and base64 adds a third on top of the file
 * size. Keep the images of one request under this many base64 characters.
 */
const MAX_IMAGE_PAYLOAD_CHARS = 3_500_000

/** Long-edge sizes tried in turn until the images fit the budget. */
const DOWNSCALE_STEPS = [2048, 1536, 1024, 768, 512]

const payloadChars = (images: InlineImage[]) =>
    images.reduce((sum, img) => sum + img.base64.length, 0)

/**
 * Returns the images unchanged when they already fit in one request, otherwise
 * re-encodes them as JPEGs at the largest size that does.
 */
export async function fitImagesToPayload(images: InlineImage[]): Promise<InlineImage[]> {
    if (payloadChars(images) <= MAX_IMAGE_PAYLOAD_CHARS) return images
    let scaled = images
    for (const max of DOWNSCALE_STEPS) {
        scaled = await Promise.all(images.map((img) => downscaleImage(img, max)))
        if (payloadChars(scaled) <= MAX_IMAGE_PAYLOAD_CHARS) return scaled
    }
    return scaled
}

/** Reads a response as JSON, turning a non-JSON error page into a readable error. */
export async function readJsonResponse<T>(res: Response): Promise<T> {
    const body = await res.text()
    let data: unknown = null
    try {
        data = body ? JSON.parse(body) : null
    } catch {
        // Hosting layers answer some errors with plain text or HTML.
    }
    if (!res.ok) {
        const msg = (data as { error?: string } | null)?.error
        if (msg) throw new Error(msg)
        if (res.status === 413) {
            throw new Error("The images are too large to send. Use fewer or smaller reference images.")
        }
        throw new Error(`Request failed (HTTP ${res.status}): ${body.slice(0, 200)}`)
    }
    if (data === null) throw new Error("The server returned an empty or non-JSON response.")
    return data as T
}
