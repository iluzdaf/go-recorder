import type { ReviewDecision } from "./reviewStore";

// This month's review spending, against the monthly cap.
//
// A finished review counts its own cost (run time × the job's hourly price, worked out by the job); one still waiting
// or running counts the estimate. Months are calendar months in UTC.
export const DEFAULT_MONTHLY_CAP_USD = 10;
export const DEFAULT_ESTIMATED_REVIEW_USD = 0.25;

function numberFromEnv(name: string, fallback: number) {
    const value = Number(process.env[name]);

    return Number.isFinite(value) && value >= 0 && process.env[name] !== "" && process.env[name] !== undefined
        ? value
        : fallback;
}

export function reviewMonthlyCapUsd() {
    return numberFromEnv("REVIEW_MONTHLY_CAP_USD", DEFAULT_MONTHLY_CAP_USD);
}

export function estimatedReviewUsd() {
    return numberFromEnv("REVIEW_ESTIMATED_COST_USD", DEFAULT_ESTIMATED_REVIEW_USD);
}

export type MonthSpend = {
    month: string;
    spentUsd: number;
    reviews: number;
    capUsd: number;
    canApprove: boolean;
};

export function monthSpend(decisions: ReviewDecision[], now = new Date()): MonthSpend {
    const month = now.toISOString().slice(0, 7);
    const estimate = estimatedReviewUsd();
    const capUsd = reviewMonthlyCapUsd();
    const thisMonth = decisions.filter((decision) => decision.decided_at.slice(0, 7) === month);
    const spentUsd = thisMonth.reduce(
        (sum, decision) =>
            sum + (decision.status === "approved" || decision.status === "running"
                ? estimate
                : decision.cost_usd ?? estimate),
        0
    );

    return {
        month,
        spentUsd: Math.round(spentUsd * 100) / 100,
        reviews: thisMonth.length,
        capUsd,
        canApprove: spentUsd + estimate <= capUsd,
    };
}

// A review the job is working on now; one "running" for longer than a review can take means the job died.
export const RUNNING_STALE_MS = 45 * 60 * 1000;

export function isReviewRunning(decisions: ReviewDecision[], now = new Date()) {
    return decisions.some(
        (decision) =>
            decision.status === "running" &&
            decision.started_at !== null &&
            now.getTime() - new Date(decision.started_at).getTime() < RUNNING_STALE_MS
    );
}
