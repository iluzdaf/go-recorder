"use client";

import { useEffect, useState } from "react";

import { t } from "../lib/i18n";
import type { PublicReview, ReviewSide } from "../lib/reviewStore";
import { isReviewInProgress, readReviewSide, type ReviewSideView } from "../lib/shareReviewView";

const POLL_MS = 15_000;

// The shared game's review, fetched again every few seconds while it is still being written.
export function useShareReview(slug: string) {
    const [review, setReview] = useState<PublicReview | null>(null);

    useEffect(() => {
        let cancelled = false;
        let timer: number | undefined;

        async function load() {
            try {
                const response = await fetch(`/api/shares/${slug}/review`, { cache: "no-store" });
                const next = response.ok ? ((await response.json()) as PublicReview) : null;

                if (cancelled) return;
                setReview(next);
                if (isReviewInProgress(next)) {
                    timer = window.setTimeout(load, POLL_MS);
                }
            } catch {
                if (!cancelled) timer = window.setTimeout(load, POLL_MS);
            }
        }

        void load();

        return () => {
            cancelled = true;
            window.clearTimeout(timer);
        };
    }, [slug]);

    return review;
}

function percent(value: number | null) {
    return value === null ? "–" : `${Math.round(value)}%`;
}

function WinChanceChart({ values }: { values: number[] }) {
    if (values.length < 2) return null;

    const width = 300;
    const height = 80;
    const points = values
        .map((value, index) => `${(index / (values.length - 1)) * width},${(1 - value) * height}`)
        .join(" ");

    return (
        <figure className="flex flex-col gap-1">
            <svg
                viewBox={`0 0 ${width} ${height}`}
                className="h-20 w-full rounded bg-zinc-100 dark:bg-neutral-900"
                role="img"
                aria-label={t("reviewWinChance")}
                preserveAspectRatio="none"
            >
                <line x1="0" x2={width} y1={height / 2} y2={height / 2} className="stroke-zinc-400" strokeDasharray="4 4" />
                <polyline points={points} fill="none" className="stroke-sky-700 dark:stroke-sky-400" strokeWidth="2" />
            </svg>
            <figcaption className="text-xs text-zinc-600 dark:text-zinc-400">{t("reviewWinChance")}</figcaption>
        </figure>
    );
}

function SideReview({ view, onGoToMove }: { view: ReviewSideView; onGoToMove: (moveNumber: number) => void }) {
    return (
        <div className="flex flex-col gap-4">
            {view.rank ? (
                <p className="text-sm text-zinc-600 dark:text-zinc-400">
                    {t("reviewRank")} {view.rank}
                </p>
            ) : null}
            {view.accuracy ? (
                <dl className="grid grid-cols-4 gap-2 text-center text-sm">
                    {(["game", "opening", "middlegame", "endgame"] as const).map((phase) => (
                        <div key={phase} className="rounded bg-zinc-100 p-2 dark:bg-neutral-900">
                            <dt className="text-xs text-zinc-600 dark:text-zinc-400">{t(`reviewAccuracy_${phase}`)}</dt>
                            <dd className="font-semibold">{percent(view.accuracy?.[phase] ?? null)}</dd>
                        </div>
                    ))}
                </dl>
            ) : null}
            <WinChanceChart values={view.winChance} />
            {view.summary ? <p className="text-sm leading-6">{view.summary}</p> : null}
            {view.habits.length > 0 ? (
                <section>
                    <h3 className="text-sm font-semibold">{t("reviewHabits")}</h3>
                    <ul className="list-disc pl-5 text-sm">
                        {view.habits.map((habit) => (
                            <li key={habit}>{habit}</li>
                        ))}
                    </ul>
                </section>
            ) : null}
            {view.wentWell.length > 0 ? (
                <section>
                    <h3 className="text-sm font-semibold">{t("reviewWentWell")}</h3>
                    <ul className="list-disc pl-5 text-sm">
                        {view.wentWell.map((item) => (
                            <li key={item}>{item}</li>
                        ))}
                    </ul>
                </section>
            ) : null}
            {view.moments.length > 0 ? (
                <section className="flex flex-col gap-2">
                    <h3 className="text-sm font-semibold">{t("reviewMoments")}</h3>
                    <ol className="flex flex-col gap-2">
                        {view.moments.map((m) => (
                            <li
                                key={m.moveNumber}
                                className="rounded border border-zinc-200 p-2 text-sm dark:border-neutral-700"
                            >
                                <button
                                    type="button"
                                    onClick={() => onGoToMove(m.moveNumber)}
                                    className="font-medium underline"
                                >
                                    {t("reviewMove")} {m.moveNumber}
                                    {m.title ? `: ${m.title}` : ""}
                                </button>
                                {m.played && m.better ? (
                                    <p className="text-zinc-600 dark:text-zinc-400">
                                        {t("reviewPlayed")} {m.played} · {t("reviewBetter")} {m.better}
                                        {m.pointLoss !== null ? ` · ${m.pointLoss.toFixed(1)} ${t("reviewPoints")}` : ""}
                                    </p>
                                ) : null}
                                {m.note ? <p className="mt-1 leading-6">{m.note}</p> : null}
                            </li>
                        ))}
                    </ol>
                </section>
            ) : null}
        </div>
    );
}

function sideLabel(side: ReviewSide, name: string | null) {
    const color = side === "B" ? t("reviewBlack") : t("reviewWhite");
    return name ? `${name} (${color})` : color;
}

export default function ShareReviewPanel({
    review,
    blackPlayerName,
    whitePlayerName,
    onClose,
    onGoToMove,
}: {
    review: PublicReview;
    blackPlayerName: string | null;
    whitePlayerName: string | null;
    onClose: () => void;
    onGoToMove: (moveNumber: number) => void;
}) {
    const [side, setSide] = useState<ReviewSide>("B");
    const view = readReviewSide(review, side);
    const status =
        review.status === "approved"
            ? t("reviewWaiting")
            : review.status === "running"
              ? t("reviewRunning")
              : review.status === "failed"
                ? t("reviewFailed")
                : null;

    return (
        <section
            aria-label={t("reviewTitle")}
            className="absolute inset-x-2 top-16 bottom-24 z-30 flex flex-col gap-3 overflow-y-auto rounded-lg border border-zinc-300 bg-white p-4 text-zinc-950 shadow-lg dark:border-neutral-700 dark:bg-neutral-800 dark:text-white"
        >
            <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold">{t("reviewTitle")}</h2>
                <button type="button" onClick={onClose} className="text-sm underline">
                    {t("reviewClose")}
                </button>
            </div>
            {status ? <p className="text-sm text-zinc-600 dark:text-zinc-400">{status}</p> : null}
            <div role="tablist" className="flex gap-2">
                {(["B", "W"] as const).map((s) => (
                    <button
                        key={s}
                        type="button"
                        role="tab"
                        aria-selected={side === s}
                        onClick={() => setSide(s)}
                        className={`rounded-full px-3 py-1 text-sm ${
                            side === s ? "bg-sky-700 text-white" : "bg-zinc-100 dark:bg-neutral-900"
                        }`}
                    >
                        {sideLabel(s, s === "B" ? blackPlayerName : whitePlayerName)}
                    </button>
                ))}
            </div>
            {view ? (
                <SideReview
                    view={view}
                    onGoToMove={(moveNumber) => {
                        onGoToMove(moveNumber);
                        onClose();
                    }}
                />
            ) : (
                <p className="text-sm text-zinc-600 dark:text-zinc-400">
                    {review.status === "done" ? t("reviewNothingForSide") : t("reviewNotYet")}
                </p>
            )}
        </section>
    );
}
