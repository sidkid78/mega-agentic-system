"use client"

import { useState } from "react"
import { CheckCircle2, ImageIcon, Loader2, ScanSearch, TriangleAlert } from "lucide-react"
import type { FilmProject, MediaCheck, MediaRef } from "@/lib/film/types"
import type { Jobs } from "@/lib/film/use-jobs"
import { mediaUrl } from "@/lib/film/client"

export type FilmTab = "script" | "assets" | "storyboard" | "shoot"

export interface FilmTabProps {
    project: FilmProject
    /** Functional update, so concurrent jobs never overwrite each other. */
    update: (fn: (p: FilmProject) => FilmProject) => void
    jobs: Jobs
    goTo: (tab: FilmTab) => void
}

export function ErrorNote({ message, onDismiss }: { message?: string; onDismiss?: () => void }) {
    if (!message) return null
    return (
        <div className="flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-2 text-xs text-red-800 dark:text-red-200">
            <span className="flex-1">{message}</span>
            {onDismiss && (
                <button onClick={onDismiss} className="font-medium underline" aria-label="Dismiss error">
                    Dismiss
                </button>
            )}
        </div>
    )
}

/** Image slot with a spinner overlay while a draw is running. */
export function MediaFrame({
    image,
    alt,
    isBusy,
    status,
    aspectClass = "aspect-video",
    emptyLabel = "No image yet",
}: {
    image?: MediaRef
    alt: string
    isBusy?: boolean
    status?: string
    aspectClass?: string
    emptyLabel?: string
}) {
    return (
        <div
            className={`relative ${aspectClass} w-full overflow-hidden rounded-lg border border-zinc-200/60 dark:border-zinc-800/60 bg-zinc-100 dark:bg-zinc-900`}
        >
            {image ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={mediaUrl(image)} alt={alt} className="h-full w-full object-cover" />
            ) : (
                <div className="flex h-full w-full flex-col items-center justify-center gap-1 text-zinc-400">
                    <ImageIcon className="h-6 w-6" />
                    <span className="text-[11px]">{emptyLabel}</span>
                </div>
            )}
            {isBusy && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/50 text-white">
                    <Loader2 className="h-6 w-6 animate-spin" />
                    <span className="px-2 text-center text-[11px]">{status || "Drawing…"}</span>
                </div>
            )}
        </div>
    )
}

export const inputClass =
    "h-8 w-full rounded-md border border-zinc-200 dark:border-zinc-700 bg-transparent px-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50"


/**
 * Decision 1 verdict for a frame or clip: a one-line summary that expands to
 * every check with its probability, plus a button to run or re-run the check.
 */
export function CheckBadge({
    check,
    isChecking,
    onCheck,
}: {
    check?: MediaCheck
    isChecking?: boolean
    onCheck?: () => void
}) {
    const [isOpen, setIsOpen] = useState(false)
    const failed = check?.checks.filter((c) => !c.passed) ?? []

    const summary = !check
        ? "Not checked"
        : check.passed
          ? check.redrawn ? "Checks passed (redrawn once)" : "Checks passed"
          : `${failed.length} check${failed.length === 1 ? "" : "s"} failed${check.redrawn ? " after a redraw" : ""}`
    const tone = !check
        ? "border-zinc-300 text-zinc-500 dark:border-zinc-700"
        : check.passed
          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
          : "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300"

    return (
        <div className={`rounded-md border px-2 py-1 text-[11px] ${tone}`}>
            <div className="flex items-center gap-1.5">
                {check?.passed ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                ) : check ? (
                    <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
                ) : (
                    <ScanSearch className="h-3.5 w-3.5 shrink-0" />
                )}
                {check ? (
                    <button className="min-w-0 flex-1 truncate text-left" onClick={() => setIsOpen((v) => !v)}
                        aria-expanded={isOpen} title={failed.map((c) => c.label).join(", ") || undefined}>
                        {summary}
                        {!check.passed && `: ${failed.map((c) => c.label).join(", ")}`}
                    </button>
                ) : (
                    <span className="flex-1">{summary}</span>
                )}
                {onCheck && (
                    <button className="shrink-0 font-medium underline disabled:no-underline disabled:opacity-60"
                        onClick={onCheck} disabled={isChecking}>
                        {isChecking ? <Loader2 className="h-3 w-3 animate-spin" /> : check ? "Recheck" : "Check"}
                    </button>
                )}
            </div>
            {check && isOpen && (
                <ul className="mt-1 space-y-0.5 border-t border-current/20 pt-1">
                    {check.checks.map((c) => (
                        <li key={c.id} className="flex justify-between gap-2">
                            <span>{c.passed ? "✓" : "✗"} {c.label}</span>
                            <span className="font-mono">{Math.round(c.probability * 100)}%</span>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    )
}
