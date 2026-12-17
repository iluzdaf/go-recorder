import { cookies } from "next/headers";
import { notFound } from "next/navigation";

import SecondaryPageShell from "../../components/SecondaryPageShell";
import OwnerKeyForm from "../../components/admin/OwnerKeyForm";
import RecentReviewsList from "../../components/admin/RecentReviewsList";
import ReviewControls from "../../components/admin/ReviewControls";
import ReviewQueueList from "../../components/admin/ReviewQueueList";
import { t } from "../../lib/i18n";
import { isOwner, isOwnerAccessConfigured } from "../../lib/ownerAuth";
import { monthSpend, type MonthSpend } from "../../lib/reviewBudget";
import { isReviewJobConfigured } from "../../lib/reviewJob";
import { buildReviewQueue, type ReviewQueueItem } from "../../lib/reviewQueue";
import {
    getPipelineVersion,
    getReviewsPaused,
    isOutdated,
    listReviewDecisions,
    type ReviewDecision,
} from "../../lib/reviewStore";
import { listRecentShareRows } from "../../lib/shareStore";

export const dynamic = "force-dynamic";

export const metadata = {
    title: t("adminTitle"),
    robots: { index: false, follow: false },
};

// How many of the newest shares the queue looks through, and how many reviews the page lists.
const RECENT_SHARES_LIMIT = 300;
const RECENT_REVIEWS_LIMIT = 20;

type AdminData = {
    items: ReviewQueueItem[];
    recent: ReviewDecision[];
    /** Reviews whose latest run was made by an older version of the review job: a rerun would change them. */
    outdated: ReviewDecision[];
    spend: MonthSpend;
    paused: boolean;
};

async function loadAdminData(): Promise<AdminData | { error: string }> {
    try {
        const [rows, decisions, paused, current] = await Promise.all([
            listRecentShareRows(RECENT_SHARES_LIMIT),
            listReviewDecisions(),
            getReviewsPaused(),
            getPipelineVersion(),
        ]);
        const newestFirst = [...decisions].sort((a, b) => (a.decided_at < b.decided_at ? 1 : -1));
        const recent = newestFirst.slice(0, RECENT_REVIEWS_LIMIT);
        const outdated = newestFirst.filter((d) => isOutdated(d, current));

        return { items: buildReviewQueue(rows, decisions), recent, outdated, spend: monthSpend(decisions), paused };
    } catch (error) {
        return { error: error instanceof Error ? error.message : t("adminQueueLoadFailed") };
    }
}

export default async function AdminPage() {
    if (!isOwnerAccessConfigured()) {
        notFound();
    }

    if (!isOwner(await cookies())) {
        return (
            <SecondaryPageShell title={t("adminTitle")}>
                <OwnerKeyForm />
            </SecondaryPageShell>
        );
    }

    const data = await loadAdminData();

    return (
        <SecondaryPageShell title={t("adminTitle")}>
            {"error" in data ? (
                <p role="alert" className="text-sm text-red-700 dark:text-red-400">
                    {t("adminQueueLoadFailed")} {data.error}
                </p>
            ) : (
                <>
                    <ReviewControls
                        spend={data.spend}
                        paused={data.paused}
                        jobConfigured={isReviewJobConfigured()}
                    />
                    <ReviewQueueList
                        items={data.items}
                        approveBlocked={data.paused || !data.spend.canApprove}
                    />
                    <RecentReviewsList
                        title="adminOutdatedReviews"
                        intro="adminOutdatedReviewsIntro"
                        reviews={data.outdated}
                        approveBlocked={data.paused || !data.spend.canApprove}
                    />
                    <RecentReviewsList
                        title="adminRecentReviews"
                        intro="adminRecentReviewsIntro"
                        reviews={data.recent}
                        outdated={new Set(data.outdated.map((d) => d.slug))}
                        approveBlocked={data.paused || !data.spend.canApprove}
                    />
                </>
            )}
        </SecondaryPageShell>
    );
}
