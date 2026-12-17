import { afterEach, describe, expect, it, vi } from "vitest";

import { isReviewRunning, monthSpend } from "../lib/reviewBudget";
import type { ReviewDecision } from "../lib/reviewStore";

const NOW = new Date("2026-12-20T12:00:00.000Z");

function review(overrides: Partial<ReviewDecision>): ReviewDecision {
    return {
        slug: "s",
        run: "r1",
        latest: true,
        writer: null,
        version: null,
        status: "done",
        source_record_id: null,
        decided_at: "2026-12-10T00:00:00.000Z",
        started_at: null,
        finished_at: null,
        cost_usd: null,
        ...overrides,
    };
}

afterEach(() => {
    vi.unstubAllEnvs();
});

describe("monthSpend", () => {
    it("adds this month's real costs and estimates the ones not finished", () => {
        const spend = monthSpend(
            [
                review({ cost_usd: 0.2 }),
                review({ status: "failed", cost_usd: 0.05 }),
                review({ status: "running" }),
                review({ status: "approved" }),
                review({ decided_at: "2026-11-30T23:00:00.000Z", cost_usd: 5 }),
            ],
            NOW
        );

        expect(spend).toEqual({ month: "2026-12", spentUsd: 0.75, reviews: 4, capUsd: 10, canApprove: true });
    });

    it("stops approvals once the next review would pass the cap", () => {
        vi.stubEnv("REVIEW_MONTHLY_CAP_USD", "0.5");
        vi.stubEnv("REVIEW_ESTIMATED_COST_USD", "0.25");

        expect(monthSpend([review({ cost_usd: 0.25 })], NOW).canApprove).toBe(true);
        expect(monthSpend([review({ cost_usd: 0.3 })], NOW).canApprove).toBe(false);
    });

    it("treats a zero cap as no reviews at all", () => {
        vi.stubEnv("REVIEW_MONTHLY_CAP_USD", "0");

        expect(monthSpend([], NOW).canApprove).toBe(false);
    });

    it("ignores settings that aren't numbers", () => {
        vi.stubEnv("REVIEW_MONTHLY_CAP_USD", "ten");

        expect(monthSpend([], NOW).capUsd).toBe(10);
    });
});

describe("isReviewRunning", () => {
    it("counts a running review that started recently, not one stuck for longer than a review takes", () => {
        expect(isReviewRunning([review({ status: "running", started_at: "2026-12-20T11:50:00.000Z" })], NOW)).toBe(
            true
        );
        expect(isReviewRunning([review({ status: "running", started_at: "2026-12-20T10:00:00.000Z" })], NOW)).toBe(
            false
        );
        expect(isReviewRunning([review({ status: "approved" })], NOW)).toBe(false);
    });
});
