"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { t } from "../lib/i18n";
import type { PublicReview, ReviewSide } from "../lib/reviewStore";
import SegmentedControl from "./SegmentedControl";
import { isReviewInProgress, readReviewSide, reviewProgress, type ReviewSideView } from "../lib/shareReviewView";

const POLL_MS = 15_000;

// The shared game's review, fetched again every few seconds while it is still being written.
export function useShareReview(slug: string) {
    const [review, setReview] = useState<PublicReview | null>(null);
    const [loaded, setLoaded] = useState(false);

    useEffect(() => {
        let cancelled = false;
        let timer: number | undefined;

        async function load() {
            try {
                const response = await fetch(`/api/shares/${slug}/review`, { cache: "no-store" });
                const next = response.ok ? ((await response.json()) as PublicReview) : null;

                if (cancelled) return;
                setReview(next);
                setLoaded(true);
                if (isReviewInProgress(next)) {
                    timer = window.setTimeout(load, POLL_MS);
                }
            } catch {
                if (cancelled) return;
                setLoaded(true);
                timer = window.setTimeout(load, POLL_MS);
            }
        }

        void load();

        return () => {
            cancelled = true;
            window.clearTimeout(timer);
        };
    }, [slug]);

    return { review, loaded };
}

function Notice({ busy, children }: { busy?: boolean; children: ReactNode }) {
    return (
        <div
            role="status"
            className="flex items-center gap-2 rounded-md border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm text-zinc-700 dark:border-neutral-700 dark:bg-neutral-950 dark:text-zinc-300"
        >
            {busy ? <Loader2 size={16} className="shrink-0 animate-spin" /> : null}
            <span>{children}</span>
        </div>
    );
}

function ReviewStatus({ review }: { review: PublicReview }) {
    if (review.status === "approved") return <Notice busy>{t("reviewWaiting")}</Notice>;
    if (review.status === "failed") return <Notice>{t("reviewFailed")}</Notice>;
    if (review.status !== "running") return null;

    const { ready, total } = reviewProgress(review);
    return (
        <div className="flex flex-col gap-2">
            <Notice busy>
                {t("reviewRunning")} {t("reviewPartsReady").replace("{ready}", String(ready)).replace("{total}", String(total))}
            </Notice>
            <div
                role="progressbar"
                aria-label={t("reviewTitle")}
                aria-valuemin={0}
                aria-valuemax={total}
                aria-valuenow={ready}
                className="h-1.5 overflow-hidden rounded-full bg-zinc-200 dark:bg-neutral-800"
            >
                <div
                    className="h-full rounded-full bg-zinc-950 transition-all dark:bg-white"
                    style={{ width: `${Math.max(4, (ready / total) * 100)}%` }}
                />
            </div>
        </div>
    );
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

const LABEL_ORDER = ["brilliant", "best", "good", "inaccuracy", "mistake", "blunder"] as const;
const LABEL_DOT: Record<(typeof LABEL_ORDER)[number], string> = {
    brilliant: "bg-cyan-500",
    best: "bg-green-600",
    good: "bg-lime-500",
    inaccuracy: "bg-yellow-400",
    mistake: "bg-orange-500",
    blunder: "bg-red-600",
};

function MoveLabels({ labels }: { labels: Record<string, number> }) {
    const total = LABEL_ORDER.reduce((sum, label) => sum + (labels[label] ?? 0), 0);
    if (total === 0) return null;

    return (
        <section className="flex flex-col gap-1">
            <h3 className="text-sm font-semibold">{t("reviewMoveLabels")}</h3>
            <table className="w-full text-sm">
                <tbody>
                    {LABEL_ORDER.map((label) => {
                        const count = labels[label] ?? 0;
                        return (
                            <tr key={label} className="border-b border-zinc-100 last:border-0 dark:border-neutral-800">
                                <td className="py-1">
                                    <span className="inline-flex items-center gap-2">
                                        <span className={`h-2.5 w-2.5 rounded-full ${LABEL_DOT[label]}`} aria-hidden />
                                        {t(`reviewLabel_${label}`)}
                                    </span>
                                </td>
                                <td className="py-1 text-right tabular-nums">{count}</td>
                                <td className="w-14 py-1 text-right tabular-nums text-zinc-600 dark:text-zinc-400">
                                    {Math.round((count / total) * 100)}%
                                </td>
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </section>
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
            {view.labels ? <MoveLabels labels={view.labels} /> : null}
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
                                    className="text-left font-medium underline"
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
    loaded,
    blackPlayerName,
    whitePlayerName,
    onGoToMove,
    side: sideProp,
    onSideChange,
}: {
    review: PublicReview | null;
    loaded: boolean;
    blackPlayerName: string | null;
    whitePlayerName: string | null;
    onGoToMove: (moveNumber: number) => void;
    /** The player shown; the board's key moments follow it. Without it, the panel keeps its own. */
    side?: ReviewSide;
    onSideChange?: (side: ReviewSide) => void;
}) {
    const [ownSide, setOwnSide] = useState<ReviewSide>("B");
    const side = sideProp ?? ownSide;
    const setSide = (next: ReviewSide) => {
        setOwnSide(next);
        onSideChange?.(next);
    };

    if (!loaded) return <Notice busy>{t("reviewChecking")}</Notice>;
    if (!review) return <Notice>{t("reviewNone")}</Notice>;

    const view = readReviewSide(review, side);

    return (
        <section aria-label={t("reviewTitle")} className="flex flex-col gap-3 text-zinc-950 dark:text-white">
            <ReviewStatus review={review} />
            <SegmentedControl<ReviewSide>
                ariaLabel={t("reviewPlayer")}
                value={side}
                onChange={setSide}
                options={(["B", "W"] as const).map((s) => {
                    const label = sideLabel(s, s === "B" ? blackPlayerName : whitePlayerName);
                    return { value: s, content: label, ariaLabel: label };
                })}
            />
            {view ? (
                <SideReview
                    view={view}
                    onGoToMove={onGoToMove}
                />
            ) : (
                <p className="text-sm text-zinc-600 dark:text-zinc-400">
                    {review.status === "done" ? t("reviewNothingForSide") : t("reviewNotYet")}
                </p>
            )}
        </section>
    );
}
