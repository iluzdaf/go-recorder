import { describe, expect, it } from "vitest";

import type { Move } from "../components/types";
import { buildReviewTree, movesTo, nextLine, nodeInfo } from "../lib/reviewTree";
import { sharedVariationsOf } from "../lib/sharedVariations";
import type { ShareRow } from "../lib/shareView";

const game: Move[] = [
    { type: "play", color: "B", x: 2, y: 2 },
    { type: "play", color: "W", x: 6, y: 6 },
    { type: "play", color: "B", x: 2, y: 6 },
];

function row(slug: string, moves: Move[], extra: Partial<ShareRow> = {}): ShareRow {
    return {
        slug,
        source_kind: "draft",
        draft_kind: "variation",
        board_size: 9,
        game_state: { setupStones: [], moves, currentPlayer: "B" },
        black_player_name: null,
        white_player_name: null,
        handicap: 0,
        parent_share_slug: "parent",
        base_move_count: 2,
        created_at: "2026-12-15T00:00:00.000Z",
        ...extra,
    };
}

const parent = row("parent", game, { source_kind: "game", draft_kind: null, parent_share_slug: null, base_move_count: null });
const mine: Move = { type: "play", color: "B", x: 4, y: 4 };
const reply: Move = { type: "play", color: "W", x: 5, y: 4 };

describe("sharedVariationsOf", () => {
    it("keeps the variation's own moves after the move it branches from", () => {
        expect(sharedVariationsOf(parent, [row("v1", [...game.slice(0, 2), mine, reply])])).toEqual([
            { slug: "v1", baseMoveCount: 2, moves: [mine, reply], createdAt: "2026-12-15T00:00:00.000Z" },
        ]);
    });

    it("branches where the moves first differ, even when the variation says a later move", () => {
        const other: Move = { type: "play", color: "W", x: 0, y: 0 };
        // made inside a review line after move 1: its move 2 is the line's, not the game's
        expect(sharedVariationsOf(parent, [row("in-a-line", [game[0], other, mine])])).toEqual([
            { slug: "in-a-line", baseMoveCount: 1, moves: [other, mine], createdAt: "2026-12-15T00:00:00.000Z" },
        ]);
    });

    it("leaves out variations that don't start from this game", () => {
        const other: Move = { type: "play", color: "W", x: 0, y: 0 };
        expect(
            sharedVariationsOf(parent, [

                row("nothing-new", game.slice(0, 2)),
                row("other-size", [...game.slice(0, 2), mine], { board_size: 13 }),
            ])
        ).toEqual([]);
    });
});

describe("shared variations in the tree", () => {
    it("are grey branches from their move, sharing first moves, linking to their share", () => {
        const variations = sharedVariationsOf(parent, [
            row("v1", [...game.slice(0, 2), mine, reply]),
            row("v2", [...game.slice(0, 2), mine]),
        ]);
        const rt = buildReviewTree({ boardSize: 9, moves: game, review: null, side: "B", sharedVariations: variations });
        const branch = rt.tree.get(rt.mainIds[2])!.children;
        expect(branch).toHaveLength(2);           // the game's move 3, and one shared branch for both variations
        const first = branch[1];
        expect(nodeInfo(rt.tree, first.id)).toMatchObject({ kind: "shared", number: 1, title: "A shared variation", sharedSlug: "v1" });
        const second = first.children[0].id;
        expect(nodeInfo(rt.tree, second)).toMatchObject({ kind: "shared", number: 2, title: "A shared variation" });
        expect(movesTo(rt.tree, second, 9)).toEqual({ moves: [...game.slice(0, 2), mine, reply], variationMoves: 2 });
        expect(rt.stops).toEqual([rt.mainIds[0], rt.mainIds[3]]);
    });

    it("follow moves already in the tree, and the variation button reaches a line that branches off another", () => {
        const other: Move = { type: "play", color: "W", x: 1, y: 1 };
        const variations = sharedVariationsOf(parent, [
            row("v1", [...game.slice(0, 2), mine, reply]),
            row("v3", [...game.slice(0, 2), mine, other]),
        ]);
        const rt = buildReviewTree({ boardSize: 9, moves: game, review: null, side: "B", sharedVariations: variations });
        const first = rt.tree.get(rt.mainIds[2])!.children[1];
        expect(first.children).toHaveLength(2);
        const [v1Reply, v3Reply] = first.children.map((c) => c.id);
        expect(nodeInfo(rt.tree, v3Reply)).toMatchObject({ kind: "shared", title: "A shared variation", sharedSlug: "v3" });
        expect(nextLine(rt, rt.mainIds[3])).toBe(first.id);
        expect(nextLine(rt, v1Reply)).toBe(v3Reply);
        expect(nextLine(rt, v3Reply)).toBe(rt.mainIds[3]);
    });
});
