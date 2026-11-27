import { NextRequest, NextResponse } from "next/server"
import { missingKeyResponse, requestGeminiKey } from "@/lib/server-gemini"
import { errorMessage } from "@/lib/film/server"
import type { CheckItem, MediaCheck, MediaRef } from "@/lib/film/types"

export const maxDuration = 120

/**
 * Checks a storyboard frame or a scene clip with Gemini Decision 1: does it
 * show the planned shot, is each character the same person as their reference,
 * is it in the right location, and is it free of generation defects. Each is a
 * calibrated yes/no question over the same input, billed once.
 *
 * @google/genai has no `decisions` client yet, so this calls the REST endpoint.
 */

const DECISIONS_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
const DECISION_MODEL = "gemini-decision-1"
/** Good-outcome probability needed to pass a check. */
const PASS_THRESHOLD = 0.5

interface Reference {
    name: string
    image: MediaRef
}

interface CheckRequest {
    kind: "frame" | "clip"
    media: MediaRef
    /** What the frame should show, or the clip's storyboard. */
    brief: string
    characters: Reference[]
    location?: Reference
}

interface Question {
    label: string
    /** True when "yes" is the bad outcome (defects). */
    isInverted?: boolean
    body: {
        type: "noul"
        instructions: string
        criteria: { true_description: string; false_description: string }
    }
}

function buildRequest({ kind, media, brief, characters, location }: CheckRequest) {
    const subject = kind === "frame" ? "FRAME" : "CLIP"
    const block = (ref: MediaRef, type: "image" | "video" = "image") => ({
        type,
        data: ref.base64,
        mime_type: ref.mimeType,
    })

    const input: Record<string, unknown>[] = [
        { type: "text", text: `${kind === "frame" ? "SHOT" : "STORYBOARD"}:\n${brief.trim()}\n\n${subject}:\n` },
        block(media, kind === "clip" ? "video" : "image"),
    ]
    const questions: Record<string, Question> = {
        shot: {
            label: kind === "frame" ? "Matches the shot" : "Follows the storyboard",
            body: {
                type: "noul",
                instructions:
                    kind === "frame"
                        ? "Does FRAME depict the moment SHOT describes: the same subjects, action and setting?"
                        : "Does CLIP play out the beats in STORYBOARD: the same subjects, actions and setting, in order?",
                criteria: {
                    true_description: `The main subjects, action and setting described are visible in ${subject}.`,
                    false_description: `${subject} shows different subjects, a different action, or a different setting.`,
                },
            },
        },
    }

    characters.forEach((c, i) => {
        input.push({ type: "text", text: `\n\nCHARACTER REFERENCE "${c.name}":\n` }, block(c.image))
        questions[`character_${i}`] = {
            label: `${c.name} looks right`,
            body: {
                type: "noul",
                instructions: `Does ${subject} show the character from CHARACTER REFERENCE "${c.name}" as recognizably the same person${kind === "clip" ? " throughout" : ""}?`,
                criteria: {
                    true_description: "Same face, hair, build and wardrobe as the reference.",
                    false_description: `The character is missing from ${subject}, or looks like a different person${kind === "clip" ? " at any point" : ""}.`,
                },
            },
        }
    })

    if (location) {
        input.push({ type: "text", text: `\n\nLOCATION REFERENCE "${location.name}":\n` }, block(location.image))
        questions.location = {
            label: `Set in ${location.name}`,
            body: {
                type: "noul",
                instructions: `Is ${subject} set in the place shown in LOCATION REFERENCE "${location.name}"?`,
                criteria: {
                    true_description: "The same place: matching architecture or terrain, landmarks and overall look. A different angle or time of day is fine.",
                    false_description: "A clearly different place.",
                },
            },
        }
    }

    questions.defects = {
        label: "No visual defects",
        isInverted: true,
        body: {
            type: "noul",
            instructions: `Does ${subject} have visible image-generation defects?`,
            criteria:
                kind === "frame"
                    ? {
                          true_description:
                              "Visible text, captions, watermarks or panel borders; a reference-sheet or collage layout; deformed faces or hands; extra limbs; duplicated people.",
                          false_description: "A clean single cinematic still with no such defects.",
                      }
                    : {
                          true_description:
                              "Visible text, captions or watermarks; faces or bodies that warp, melt or morph; a character turning into a different person mid-shot; heavy flicker.",
                          false_description: "Clean, stable footage with no such defects.",
                      },
        },
    }

    return { input, questions }
}

export async function POST(req: NextRequest) {
    const apiKey = requestGeminiKey(req)
    if (!apiKey) return missingKeyResponse()

    try {
        const body = (await req.json()) as CheckRequest
        if (!body?.media?.base64 || !body.brief?.trim()) {
            return NextResponse.json({ error: "media and brief are required" }, { status: 400 })
        }
        const { input, questions } = buildRequest({
            ...body,
            characters: (body.characters ?? []).filter((c) => c?.image?.base64),
            location: body.location?.image?.base64 ? body.location : undefined,
        })

        const res = await fetch(DECISIONS_URL, {
            method: "POST",
            headers: { "x-goog-api-key": apiKey, "Content-Type": "application/json" },
            body: JSON.stringify({
                model: DECISION_MODEL,
                input,
                questions: Object.fromEntries(Object.entries(questions).map(([id, q]) => [id, q.body])),
            }),
        })
        const data = await res.json().catch(() => null)
        if (!res.ok) {
            const msg = data?.error?.message ?? `Decisions API error (HTTP ${res.status})`
            return NextResponse.json({ error: msg }, { status: res.status })
        }

        const checks: CheckItem[] = Object.entries(questions).map(([id, q]) => {
            const yes = Number(data?.answers?.[id]?.noul ?? 0.5)
            const probability = Math.round((q.isInverted ? 1 - yes : yes) * 100) / 100
            return { id, label: q.label, probability, passed: probability >= PASS_THRESHOLD }
        })
        const result: MediaCheck = {
            passed: checks.every((c) => c.passed),
            score: Math.round((checks.reduce((sum, c) => sum + c.probability, 0) / checks.length) * 1000) / 1000,
            checks,
            checkedAt: Date.now(),
        }
        return NextResponse.json(result)
    } catch (err) {
        console.error("[film/check]", err)
        return NextResponse.json({ error: errorMessage(err, "Check failed") }, { status: 500 })
    }
}
