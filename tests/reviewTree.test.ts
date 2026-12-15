import { describe, expect, it } from "vitest";

import type { Move } from "../components/types";
import type { PublicReview } from "../lib/reviewStore";
import {
    buildReviewTree,
    gtpToVertex,
    hasVariations,
    mainIndexOf,
    movesTo,
    nextNode,
    nextStop,
    nodeInfo,
    previousNode,
    previousStop,
} from "../lib/reviewTree";

// Six moves on a 9x9 board: B, W, B, W, B, W.
const moves: Move[] = [
    { type: "play", color: "B", x: 2, y: 2 },
    { type: "play", color: "W", x: 6, y: 6 },
    { type: "play", color: "B", x: 2, y: 6 },
    { type: "play", color: "W", x: 6, y: 2 },
    { type: "play", color: "B", x: 4, y: 4 },
    { type: "pass", color: "W" },
];

function line(...points: string[]) {
    return points.map((move) => ({ move, color: "?", captures: [] }));
}

const review: PublicReview = {
    status: "done",
    startedAt: null,
    finishedAt: null,
    parts: {
        B: {
            moments: {
                moments: [
                    {
                        move_number: 3,
                        why: "biggest_opening",
                        played: "C3",
                        better: "E5",
                        better_line: line("E5", "D4", "F4"),
                        after_line: line("E5", "F5", "G5"),
                        show: { better: 2, after: 3 },
                        better_comments: ["You take the centre at E5.", "White answers at D4."],
                        after_comments: ["White takes E5.", "", "White extends at G5."],
                        note: { lesson: "Centre first", text: "E5 was the bigger point." },
                    },
                ],
            },
            groups: {
                moments: [
                    { move_number: 5, title: "A group needed help", played: "E5", better_line: line("D5"), after_line: [], show: { better: 1, after: 0 }, note: null },
                ],
            },
        },
        W: {
            moments: { moments: [{ move_number: 2, why: "turning_point", played: "G3", better_line: line("C7"), after_line: [], show: { better: 1, after: 0 } }] },
        },
    },
};

describe("gtpToVertex", () => {
    it("reads coordinates from the top left, skipping I", () => {
        expect(gtpToVertex("A9", 9)).toEqual({ x: 0, y: 0 });
        expect(gtpToVertex("J1", 9)).toEqual({ x: 8, y: 8 });
        expect(gtpToVertex("I5", 9)).toBeNull();
        expect(gtpToVertex("pass", 9)).toBeNull();
        expect(gtpToVertex("K1", 9)).toBeNull();
    });
});

describe("buildReviewTree", () => {
    it("without a review, is the game alone with stops at the start and the end", () => {
        const rt = buildReviewTree({ boardSize: 9, moves, review: null, side: "B" });
        expect(rt.mainIds).toHaveLength(7);
        expect(rt.stops).toEqual([rt.mainIds[0], rt.mainIds[6]]);
        expect(hasVariations(rt)).toBe(false);
    });

    it("adds the better line before the move played and what it allows after it, with titles and comments", () => {
        const rt = buildReviewTree({ boardSize: 9, moves, review, side: "B" });
        const { tree, mainIds } = rt;

        // move 3 carries the moment's title and note
        expect(nodeInfo(tree, mainIds[3])).toEqual({ kind: "main", number: 3, title: "The costliest opening move", comment: "E5 was the bigger point." });

        // the better line hangs off move 2, as far as `show.better` says
        const better = tree.get(mainIds[2])!.children[1];
        expect(better.data).toMatchObject({ B: ["ee"], N: ["The better move"], C: ["You take the centre at E5."] });
        expect(better.children).toHaveLength(1);
        expect(nodeInfo(tree, better.children[0].id)).toEqual({ kind: "better", number: 2, title: "The better move", comment: "White answers at D4." });
        expect(better.children[0].children).toHaveLength(0);

        // what the move allows hangs off move 3, starting with the opponent; an empty comment is left out
        const after = tree.get(mainIds[3])!.children[1];
        expect(after.data).toMatchObject({ W: ["ee"], N: ["What C3 allows"], C: ["White takes E5."] });
        expect(after.children[0].data.C).toBeUndefined();
        expect(after.children[0].data.B).toEqual(["fe"]);

        // the other player's moments are not in the tree
        expect(tree.get(mainIds[1])!.children).toHaveLength(1);
        expect(rt.stops).toEqual([mainIds[0], mainIds[3], mainIds[5], mainIds[6]]);
        expect(hasVariations(rt)).toBe(true);
    });

    it("switching player shows that player's moments", () => {
        const rt = buildReviewTree({ boardSize: 9, moves, review, side: "W" });
        expect(rt.stops).toEqual([rt.mainIds[0], rt.mainIds[2], rt.mainIds[6]]);
        expect(rt.tree.get(rt.mainIds[1])!.children[1].data).toMatchObject({ W: ["cc"] });
    });
});

describe("moving through the tree", () => {
    const rt = buildReviewTree({ boardSize: 9, moves, review, side: "B" });
    const { tree, mainIds } = rt;
    const better1 = tree.get(mainIds[2])!.children[1].id;
    const better2 = tree.get(better1)!.children[0].id;
    const after1 = tree.get(mainIds[3])!.children[1].id;

    it("rebuilds the moves to any node, counting the variation's", () => {
        expect(movesTo(tree, mainIds[6], 9)).toEqual({ moves, variationMoves: 0 });
        const { moves: toBetter, variationMoves } = movesTo(tree, better2, 9);
        expect(toBetter).toEqual([moves[0], moves[1], { type: "play", color: "B", x: 4, y: 4 }, { type: "play", color: "W", x: 3, y: 5 }]);
        expect(variationMoves).toBe(2);
        expect(mainIndexOf(rt, better2)).toBe(2);
        expect(mainIndexOf(rt, after1)).toBe(3);
    });

    it("steps along the current line", () => {
        expect(nextNode(rt, mainIds[2])).toBe(mainIds[3]);
        expect(nextNode(rt, better1)).toBe(better2);
        expect(nextNode(rt, better2)).toBeNull();
        expect(previousNode(rt, better1)).toBe(mainIds[2]);
        expect(previousNode(rt, mainIds[0])).toBeNull();
    });

    it("jumps between the start, the moments and the end", () => {
        expect(nextStop(rt, mainIds[0])).toBe(mainIds[3]);
        expect(nextStop(rt, mainIds[3])).toBe(mainIds[5]);
        expect(nextStop(rt, mainIds[5])).toBe(mainIds[6]);
        expect(nextStop(rt, mainIds[6])).toBeNull();
        expect(previousStop(rt, mainIds[6])).toBe(mainIds[5]);
        expect(previousStop(rt, mainIds[3])).toBe(mainIds[0]);
        expect(previousStop(rt, mainIds[0])).toBeNull();
        // from inside a variation: back to its moment, or on to the next one
        expect(previousStop(rt, better2)).toBe(mainIds[3]);
        expect(previousStop(rt, after1)).toBe(mainIds[3]);
        expect(nextStop(rt, better2)).toBe(mainIds[5]);
        expect(nextStop(rt, after1)).toBe(mainIds[5]);
    });
});
