import { Timestamp } from "@google-cloud/firestore";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/firestore", () => ({ getFirestore: vi.fn() }));

import { storedToDecision, storedToPublicReview } from "../lib/reviewStore";

describe("review documents", () => {
    it("give the share page the parts, never the SGF, cost or error", () => {
        const review = storedToPublicReview({
            slug: "a1b2c3d4",
            status: "running",
            sgf: "(;GM[1])",
            cost_usd: 0.2,
            error: "boom",
            decided_at: Timestamp.fromDate(new Date("2026-12-15T01:00:00.000Z")),
            started_at: Timestamp.fromDate(new Date("2026-12-15T01:01:00.000Z")),
            parts: {
                B: { overview: JSON.stringify({ part: "overview", you: "B" }), moments: "not json" },
                W: { summary: JSON.stringify({ part: "summary", text: "Close game." }) },
            },
        });

        expect(review).toEqual({
            status: "running",
            startedAt: "2026-12-15T01:01:00.000Z",
            finishedAt: null,
            parts: {
                B: { overview: { part: "overview", you: "B" } },
                W: { summary: { part: "summary", text: "Close game." } },
            },
        });
    });

    it("read an approval saved before reviews could run as waiting, with no times", () => {
        expect(
            storedToDecision({
                slug: "old",
                status: "approved",
                source_record_id: null,
                decided_at: Timestamp.fromDate(new Date("2026-12-15T01:00:00.000Z")),
            })
        ).toEqual({
            slug: "old",
            status: "approved",
            source_record_id: null,
            decided_at: "2026-12-15T01:00:00.000Z",
            started_at: null,
            finished_at: null,
            cost_usd: null,
        });
    });
});
