import { Timestamp } from "@google-cloud/firestore";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/firestore", () => ({ getFirestore: vi.fn() }));

import {
    isOutdated,
    approvalWrites,
    chooseRun,
    LEGACY_RUN,
    publicRuns,
    runIdFor,
    storedToDecisions,
    storedToPublicReview,
} from "../lib/reviewStore";

const at = (iso: string) => Timestamp.fromDate(new Date(iso));

// a review approved before runs existed: its one run lives on the review document
const legacyReview = {
    slug: "a1b2c3d4",
    status: "done" as const,
    source_record_id: "rec",
    sgf: "(;GM[1])",
    decided_at: at("2026-12-15T01:00:00.000Z"),
    started_at: at("2026-12-15T01:01:00.000Z"),
    finished_at: at("2026-12-15T01:10:00.000Z"),
    cost_usd: 0.2,
    error: null,
    parts: { B: { overview: JSON.stringify({ part: "overview" }) } },
    lines_run: "2026-12-15T01:10:00.000Z",
};

// the same review after a "Review again"
const versionedReview = {
    slug: "a1b2c3d4",
    status: "running" as const,
    source_record_id: "rec",
    sgf: "(;GM[1])",
    decided_at: at("2026-12-17T08:00:00.000Z"),
    latest_run: "20261217T080000000Z",
    runs: {
        [LEGACY_RUN]: {
            status: "done" as const,
            decided_at: at("2026-12-15T01:00:00.000Z"),
            finished_at: at("2026-12-15T01:10:00.000Z"),
            cost_usd: 0.2,
        },
        "20261217T080000000Z": {
            status: "running" as const,
            decided_at: at("2026-12-17T08:00:00.000Z"),
            started_at: at("2026-12-17T08:01:00.000Z"),
            writer: "qwen3:8b via Ollama",
        },
    },
};

describe("review documents", () => {
    it("give the share page one run's parts, never the SGF, cost or error", () => {
        const review = storedToPublicReview(legacyReview, LEGACY_RUN, {
            ...legacyReview,
            status: "running",
            finished_at: null,
            parts: {
                B: { overview: JSON.stringify({ part: "overview", you: "B" }), moments: "not json" },
                W: { summary: JSON.stringify({ part: "summary", text: "Close game." }) },
            },
        });

        expect(review).toEqual({
            run: LEGACY_RUN,
            runs: [
                {
                    id: LEGACY_RUN,
                    status: "done",
                    decidedAt: "2026-12-15T01:00:00.000Z",
                    finishedAt: "2026-12-15T01:10:00.000Z",
                    writer: null,
                },
            ],
            status: "running",
            startedAt: "2026-12-15T01:01:00.000Z",
            finishedAt: null,
            parts: {
                B: { overview: { part: "overview", you: "B" } },
                W: { summary: { part: "summary", text: "Close game." } },
            },
        });
        expect(JSON.stringify(review)).not.toMatch(/GM\[1\]|0\.2|cost/);
    });

    it("list every run, newest first, with its writer", () => {
        expect(publicRuns(versionedReview).map((run) => [run.id, run.status, run.writer])).toEqual([
            ["20261217T080000000Z", "running", "qwen3:8b via Ollama"],
            [LEGACY_RUN, "done", null],
        ]);
    });

    it("show the run asked for, or the latest", () => {
        expect(chooseRun(versionedReview)).toBe("20261217T080000000Z");
        expect(chooseRun(versionedReview, LEGACY_RUN)).toBe(LEGACY_RUN);
        expect(chooseRun(versionedReview, "nope")).toBe("20261217T080000000Z");
        expect(chooseRun(legacyReview, "nope")).toBe(LEGACY_RUN);
    });

    it("count every run as a decision, so a rerun's cost is added, not lost", () => {
        const decisions = storedToDecisions(versionedReview);
        expect(decisions.map((d) => [d.run, d.latest, d.status, d.cost_usd])).toEqual([
            [LEGACY_RUN, false, "done", 0.2],
            ["20261217T080000000Z", true, "running", null],
        ]);
        expect(decisions.every((d) => d.slug === "a1b2c3d4" && d.source_record_id === "rec")).toBe(true);
    });

    it("read an approval saved before reviews could run as one waiting run, with no times", () => {
        expect(
            storedToDecisions({
                slug: "old",
                status: "approved",
                source_record_id: null,
                decided_at: at("2026-12-15T01:00:00.000Z"),
            })
        ).toEqual([
            {
                slug: "old",
                run: LEGACY_RUN,
                latest: true,
                writer: null,
                version: null,
                status: "approved",
                source_record_id: null,
                decided_at: "2026-12-15T01:00:00.000Z",
                started_at: null,
                finished_at: null,
                cost_usd: null,
            },
        ]);
    });
});

describe("approving a review", () => {
    const approval = { slug: "a1b2c3d4", source_record_id: "rec", sgf: "(;GM[1])" };
    const when = new Date("2026-12-17T08:00:00.000Z");

    it("starts the first run", () => {
        const { review, run, legacy } = approvalWrites(approval, null, when);
        expect(run[0]).toBe("20261217T080000000Z");
        expect(run[1]).toMatchObject({ slug: "a1b2c3d4", status: "approved", parts: {} });
        expect(review).toMatchObject({ status: "approved", latest_run: run[0], sgf: "(;GM[1])" });
        expect(Object.keys(review.runs ?? {})).toEqual([run[0]]);
        expect(legacy).toBeNull();
    });

    it("keeps a review from before runs existed as the legacy run", () => {
        const { review, run, legacy } = approvalWrites(approval, legacyReview, when);
        expect(legacy).toMatchObject({ status: "done", cost_usd: 0.2, parts: legacyReview.parts });
        expect(review.runs?.[LEGACY_RUN]).toMatchObject({ status: "done", cost_usd: 0.2 });
        expect(review.runs?.[run[0]]?.status).toBe("approved");
        // the parts move to the run; the shared lines' run is kept
        expect(review).not.toHaveProperty("parts");
        expect(review.lines_run).toBe(legacyReview.lines_run);
    });

    it("adds a run next to the earlier ones", () => {
        const done = {
            ...versionedReview,
            status: "done" as const,
            runs: { ...versionedReview.runs, "20261217T080000000Z": { ...versionedReview.runs["20261217T080000000Z"], status: "done" as const } },
        };
        const later = new Date("2026-12-18T09:00:00.000Z");
        const { review, run, legacy } = approvalWrites(approval, done, later);
        expect(run[0]).toBe(runIdFor(later));
        expect(Object.keys(review.runs ?? {}).sort()).toEqual([run[0], "20261217T080000000Z", LEGACY_RUN].sort());
        expect(legacy).toBeNull();
    });
});

describe("reviews made by an older version", () => {
    const decision = {
        slug: "g",
        run: "r1",
        latest: true,
        writer: "qwen3:8b via Ollama",
        version: "aaa",
        status: "done" as const,
        source_record_id: null,
        decided_at: "2026-12-17T08:00:00.000Z",
        started_at: null,
        finished_at: null,
        cost_usd: null,
    };
    const current = { version: "bbb", writer: "qwen3:14b via Ollama" };

    it("are latest runs that ended with another version, or none recorded", () => {
        expect(isOutdated(decision, current)).toBe(true);
        expect(isOutdated({ ...decision, version: null }, current)).toBe(true);
        expect(isOutdated({ ...decision, version: "bbb" }, current)).toBe(false);
        expect(isOutdated({ ...decision, latest: false }, current)).toBe(false);
        expect(isOutdated({ ...decision, status: "running" }, current)).toBe(false);
    });

    it("aren't marked until the job has recorded its version", () => {
        expect(isOutdated(decision, null)).toBe(false);
    });
});
