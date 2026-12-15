import { describe, expect, it } from "vitest";

import type { PublicReview } from "../lib/reviewStore";
import { isReviewInProgress, readReviewSide, reviewProgress } from "../lib/shareReviewView";

const overview = {
    part: "overview",
    players: { B: { name: "Ann", rank: "12k", rank_label: "about 14k to 11k" }, W: { name: "Ben", rank: "10k" } },
    sides: {
        B: { accuracy: { game: 72.6, opening: 89.7, middlegame: 59, endgame: 73.9 }, labels: { best: 29, blunder: 2 } },
    },
    win_chance: [{ turn: 0, you: 0.5 }, { turn: 1, you: 0.55 }, { turn: 2, you: "bad" }, { turn: 3, you: 0.2 }],
    turning_point: { outcome: "lost", move_number: 144, gradual: false },
};

function review(parts: PublicReview["parts"], status: PublicReview["status"] = "done"): PublicReview {
    return { status, startedAt: null, finishedAt: null, parts };
}

describe("readReviewSide", () => {
    it("reads the overview, summary and every kind of moment, in move order", () => {
        const view = readReviewSide(
            review({
                B: {
                    overview,
                    moments: {
                        moments: [
                            { move_number: 112, why: "turning_point", played: "H11", better: "E2", point_loss: 7.25, note: { lesson: "x", text: "Save the group first." } },
                            { move_number: 30, why: "biggest_opening", played: "S4", better: "Q8", point_loss: 3.19, note: null },
                        ],
                    },
                    groups: { moments: [{ move_number: 56, title: "Defended a group that was already safe", played: "C14", better: "E2" }] },
                    sente: { moments: [{ title: "No move number" }] },
                    summary: { text: "A close game until move 112.", habits: [{ habit: "Check group safety", moves: [56] }], went_well: ["Strong opening."] },
                },
            }),
            "B"
        );

        expect(view).toMatchObject({
            playerName: "Ann",
            rank: "about 14k to 11k",
            accuracy: { game: 72.6, middlegame: 59 },
            labels: { best: 29, blunder: 2 },
            winChance: [0.5, 0.55, 0.2],
            turningPoint: 144,
            summary: "A close game until move 112.",
            habits: ["Check group safety"],
            wentWell: ["Strong opening."],
        });
        expect(view?.moments.map((m) => [m.moveNumber, m.title, m.note])).toEqual([
            [30, "The costliest opening move", null],
            [56, "Defended a group that was already safe", null],
            [112, "The turning point", "Save the group first."],
        ]);
    });

    it("shows what has arrived so far while the review runs", () => {
        const view = readReviewSide(review({ W: { overview } }, "running"), "W");

        expect(view).toMatchObject({ playerName: "Ben", rank: "10k", accuracy: null, moments: [], summary: null });
        expect(readReviewSide(review({ W: { overview } }, "running"), "B")).toBeNull();
    });

    it("copes with parts that aren't the expected shape", () => {
        const view = readReviewSide(review({ B: { overview: "nope", moments: { moments: "nope" }, summary: 3 } }), "B");

        expect(view).toMatchObject({ accuracy: null, winChance: [], moments: [], summary: null, habits: [] });
    });
});

describe("isReviewInProgress", () => {
    it("is true until the review is done or failed", () => {
        expect(isReviewInProgress(review({}, "approved"))).toBe(true);
        expect(isReviewInProgress(review({}, "running"))).toBe(true);
        expect(isReviewInProgress(review({}, "done"))).toBe(false);
        expect(isReviewInProgress(review({}, "failed"))).toBe(false);
        expect(isReviewInProgress(null)).toBe(false);
    });
});

describe("reviewProgress", () => {
    it("counts the parts written so far out of five per player", () => {
        expect(reviewProgress(review({}, "running"))).toEqual({ ready: 0, total: 10 });
        expect(reviewProgress(review({ B: { overview, moments: {} }, W: { overview } }, "running"))).toEqual({ ready: 3, total: 10 });
    });
});
