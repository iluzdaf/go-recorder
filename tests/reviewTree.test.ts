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
    nextLine,
    nextStop,
    nodeInfo,
    placeNote,
    previousNode,
    previousStop,
    reviewLinesOf,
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
    run: "r1",
    runs: [],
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
                        note: {
                            lesson: "Centre first",
                            text: "Your move at C3 was too small. The better move is 1 at E5, and 2 at D4 can't cut. After C3, 1 at E5 (second board) takes the centre, and 3 at G5 seals it. Think big first.",
                        },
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
        expect(nodeInfo(tree, mainIds[3])).toMatchObject({ kind: "main", number: 3, title: "The costliest opening move", comment: "Your move at C3 was too small." });

        // the better line hangs off move 2, as far as `show.better` says
        const better = tree.get(mainIds[2])!.children[1];
        expect(better.data).toMatchObject({ B: ["ee"], N: ["The costliest opening move"] });
        expect(better.data.C).toBeUndefined();
        expect(better.children).toHaveLength(1);
        expect(nodeInfo(tree, better.children[0].id)).toEqual({ kind: "better", number: 2, title: "The costliest opening move", comment: "The better move is 1 at E5, and 2 at D4 can't cut.", sharedSlug: null, labels: [] });
        expect(better.children[0].children).toHaveLength(0);

        // what the move allows hangs off move 3, starting with the opponent; an empty comment is left out
        const after = tree.get(mainIds[3])!.children[1];
        // the sentence naming 1 and 3 of the second line sits on its move 3, where both numbers are on the board
        expect(after.data).toMatchObject({ W: ["ee"], N: ["The costliest opening move"] });
        expect(after.data.C).toBeUndefined();
        expect(after.children[0].children[0].data.C).toEqual(["After C3, 1 at E5 takes the centre, and 3 at G5 seals it. Think big first."]);
        expect(after.children[0].data.B).toEqual(["fe"]);

        // the other player's moments are not in the tree
        expect(tree.get(mainIds[1])!.children).toHaveLength(1);
        expect(rt.stops).toEqual([mainIds[0], mainIds[3], mainIds[5], mainIds[6]]);
        expect(hasVariations(rt)).toBe(true);
    });

    it("leaves out the lines the viewer hid, keeping the moment's title, comment and stop", () => {
        const rt = buildReviewTree({
            boardSize: 9,
            moves,
            review,
            side: "B",
            showLine: (moveNumber, kind) => !(moveNumber === 3 && kind === "better"),
        });
        const { tree, mainIds } = rt;
        expect(tree.get(mainIds[2])!.children).toHaveLength(1);
        expect(tree.get(mainIds[3])!.children[1].data.GV).toEqual(["after"]);
        expect(nodeInfo(tree, mainIds[3])).toMatchObject({ title: "The costliest opening move", comment: "Your move at C3 was too small." });
        expect(rt.stops).toContain(mainIds[3]);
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

    it("cycles through the lines at a move: the game, the better line, what the move allows, and back", () => {
        expect(nextLine(rt, mainIds[3])).toBe(better1);
        expect(nextLine(rt, better2)).toBe(after1);
        expect(nextLine(rt, after1)).toBe(mainIds[3]);
        expect(nextLine(rt, mainIds[1])).toBeNull();
    });
});

describe("placeNote", () => {
    const better = ["Q8", "P2", "R1"];
    const after = ["Q9", "E2"];

    it("puts each sentence where its numbered moves are on the board, and the rest on the move played", () => {
        const placed = placeNote(
            "Your move at S4 captured nothing. The better move was 1 at Q8, which puts Q2 in atari! White replies with 2 at P2, and 3 at R1 captures R2. After S4, 1 at Q9 (second board) opens the right side. Look for bigger moves.",
            better,
            after
        );
        expect(placed).toEqual({
            played: "Your move at S4 captured nothing.",
            better: ["The better move was 1 at Q8, which puts Q2 in atari!", "", "White replies with 2 at P2, and 3 at R1 captures R2."],
            after: ["After S4, 1 at Q9 opens the right side. Look for bigger moves.", ""],
        });
    });

    it("keeps a sentence on the move played when its numbers fit no shown line, or both lines", () => {
        const placed = placeNote("Then 4 at A1 follows. 1 at Q8 and 2 at E2 (second board) differ.", better, after);
        expect(placed.played).toBe("Then 4 at A1 follows. 1 at Q8 and 2 at E2 differ.");
    });

    it("starts the part about the move's line at \"After <move>\", and keeps the sentences after it there", () => {
        const placed = placeNote(
            "Your move at S4 captured nothing. The better move was 1 at Q8. After S4, the right side slips away. Look for bigger threats first.",
            better,
            after,
            "S4"
        );
        expect(placed.played).toBe("Your move at S4 captured nothing.");
        expect(placed.better[0]).toBe("The better move was 1 at Q8.");
        expect(placed.after[0]).toBe("After S4, the right side slips away. Look for bigger threats first.");
        // with no line after the move to show, it stays on the move played
        expect(placeNote("After S4, it slips away.", better, [], "S4").played).toBe("After S4, it slips away.");
    });
});

describe("labels", () => {
    it("reads SGF labels from a move", async () => {
        const GameTree = (await import("@sabaki/immutable-gametree")).default;
        let id = 0;
        const tree = new GameTree().mutate((draft) => {
            id = draft.appendNode(draft.root.id, { B: ["dd"], LB: ["cc:1", "dc:A", "zz"] })!;
        });
        expect(nodeInfo(tree, id).labels).toEqual([{ x: 2, y: 2, label: "1" }, { x: 3, y: 2, label: "A" }]);
    });
});

describe("reviewLinesOf", () => {
    it("gives each key moment's better line and what the move allows, as moves with their comments", () => {
        const lines = reviewLinesOf({ boardSize: 9, moves, review, side: "B" });
        expect(lines.map((l) => [l.moveNumber, l.kind, l.moves.length])).toEqual([
            [3, "better", 2],
            [3, "after", 3],
            [5, "better", 1],
            [5, "after", 0],
        ]);
        const better = lines[0];
        expect(better.title).toBe("The costliest opening move");
        expect(better.moves[0]).toEqual({ type: "play", color: "B", x: 4, y: 4 });
        expect(better.moves[1]).toEqual({ type: "play", color: "W", x: 3, y: 5 });
        expect(better.comments[1]).toBe("The better move is 1 at E5, and 2 at D4 can't cut.");
        expect(lines[1].moves[0].color).toBe("W");
        expect(better.playedComment).toBe("Your move at C3 was too small.");
    });
});

describe("a review line's own page", () => {
    it("shows the line's title and comments on its moves, coloured by its kind", () => {
        const lineMoves: Move[] = [...moves.slice(0, 2), { type: "play", color: "B", x: 4, y: 4 }, { type: "play", color: "W", x: 3, y: 5 }];
        const rt = buildReviewTree({
            boardSize: 9,
            moves: lineMoves,
            review: null,
            side: "B",
            ownLine: { from: 2, kind: "better", title: "Centre first", comments: ["", "D4 can't cut."] },
        });
        expect(nodeInfo(rt.tree, rt.mainIds[2]).kind).toBe("main");
        expect(nodeInfo(rt.tree, rt.mainIds[3])).toMatchObject({ kind: "better", number: 1, title: "Centre first", comment: null });
        expect(nodeInfo(rt.tree, rt.mainIds[4])).toMatchObject({ kind: "better", number: 2, title: "Centre first", comment: "D4 can't cut." });
    });
});
