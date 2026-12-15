import Link from "next/link";

import { t, type MessageKey } from "../../lib/i18n";
import type { ReviewDecision, ReviewStatus } from "../../lib/reviewStore";

const STATUS_LABEL: Record<ReviewStatus, MessageKey> = {
    approved: "adminStatusWaiting",
    running: "adminStatusRunning",
    done: "adminStatusDone",
    failed: "adminStatusFailed",
};

export default function RecentReviewsList({ reviews }: { reviews: ReviewDecision[] }) {
    if (reviews.length === 0) {
        return null;
    }

    return (
        <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">{t("adminRecentReviews")}</h2>
            <ul className="flex flex-col gap-1 text-sm">
                {reviews.map((review) => (
                    <li key={review.slug} className="flex flex-wrap gap-x-2">
                        <Link href={`/shares/${review.slug}`} className="underline">
                            {review.slug}
                        </Link>
                        <span>{t(STATUS_LABEL[review.status])}</span>
                        <span className="text-zinc-600 dark:text-zinc-400">{review.decided_at.slice(0, 10)}</span>
                        {review.cost_usd !== null ? (
                            <span className="text-zinc-600 dark:text-zinc-400">
                                ${review.cost_usd.toFixed(2)}
                            </span>
                        ) : null}
                    </li>
                ))}
            </ul>
        </section>
    );
}
