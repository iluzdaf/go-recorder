"use client";

import Link from "next/link";

import { t, type MessageKey } from "../../lib/i18n";
import type { ReviewDecision, ReviewStatus } from "../../lib/reviewStore";
import { useApproveReview } from "./useApproveReview";

const STATUS_LABEL: Record<ReviewStatus, MessageKey> = {
    approved: "adminStatusWaiting",
    running: "adminStatusRunning",
    done: "adminStatusDone",
    failed: "adminStatusFailed",
};

// Runs of reviews, newest first: the recent ones, or the reviews a newer version of the review job would change. A
// review's latest run, once it has ended, can be run again: the new run is kept next to the earlier ones.
export default function RecentReviewsList({
    title,
    intro,
    reviews,
    outdated = new Set(),
    approveBlocked = false,
}: {
    title: MessageKey;
    intro: MessageKey;
    reviews: ReviewDecision[];
    /** Slugs of reviews made by an older version of the review job, marked in the list. */
    outdated?: Set<string>;
    approveBlocked?: boolean;
}) {
    const { approve, pendingSlug, error } = useApproveReview();

    if (reviews.length === 0) {
        return null;
    }

    return (
        <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">{t(title)}</h2>
            <p className="text-sm text-zinc-700 dark:text-zinc-300">{t(intro)}</p>
            {error ? (
                <p role="alert" className="text-sm text-red-700 dark:text-red-400">
                    {error}
                </p>
            ) : null}
            <ul className="flex flex-col gap-1 text-sm">
                {reviews.map((review) => (
                    <li key={`${review.slug}/${review.run}`} className="flex flex-wrap items-center gap-x-2">
                        <Link href={`/shares/${review.slug}`} className="underline">
                            {review.slug}
                        </Link>
                        <span>{t(STATUS_LABEL[review.status])}</span>
                        <span className="text-zinc-600 dark:text-zinc-400">{review.decided_at.slice(0, 10)}</span>
                        {review.writer ? (
                            <span className="text-zinc-600 dark:text-zinc-400">{review.writer}</span>
                        ) : null}
                        {review.cost_usd !== null ? (
                            <span className="text-zinc-600 dark:text-zinc-400">
                                ${review.cost_usd.toFixed(2)}
                            </span>
                        ) : null}
                        {review.latest && outdated.has(review.slug) ? (
                            <span className="text-amber-700 dark:text-amber-400">{t("adminNewerVersion")}</span>
                        ) : null}
                        {review.latest && (review.status === "done" || review.status === "failed") ? (
                            <button
                                type="button"
                                disabled={pendingSlug !== null || approveBlocked}
                                onClick={() => approve(review.slug)}
                                className="underline disabled:opacity-50"
                            >
                                {t("adminReviewAgain")}
                            </button>
                        ) : null}
                    </li>
                ))}
            </ul>
        </section>
    );
}
