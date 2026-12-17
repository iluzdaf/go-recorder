import { describe, expect, it } from "vitest";

import type { Move } from "../components/types";
import type { PublicReview } from "../lib/reviewStore";
import { reviewLineRows, reviewLineSlug } from "../lib/reviewLineShares";
import { earlierReviewLinesOf, reviewLineLinksOf, sharedVariationsOf } from "../lib/sharedVariations";
import type { ShareRow } from "../lib/shareView";

const game: Move[] = [
    { type: "play", color: "B", x: 2, y: 2 },
    { type: "play", color: "W", x: 6, y: 6 },
    { type: "play", color: "B", x: 2, y: 6 },
];

const parent: ShareRow = {
    slug: "game1",
    source_kind: "game",
    board_size: 9,
    game_state: { setupStones: [], moves: game, currentPlayer: "W" },
    black_player_name: "Ann",
    white_player_name: "Ben",
    handicap: 0,
    created_at: "2026-12-15T00:00:00.000Z",
};

const review: PublicReview = {
    run: "r1",
    runs: [],
    status: "done",
    startedAt: null,
    finishedAt: "2026-12-15T01:00:00.000Z",
    parts: {
        B: {
            moments: {
                moments: [
                    {
                        move_number: 3,
                        title: "Too small",
                        played: "C3",
                        better_line: [{ move: "E5" }, { move: "D4" }],
                        after_line: [{ move: "E5" }],
                        show: { better: 2, after: 1 },
                        note: { text: "C3 was small. The better move is 1 at E5." },
                    },
                ],
            },
        },
    },
};

const run = "2026-12-15T01:00:00.000Z";

describe("reviewLineRows", () => {
    it("saves each line as a variation of the game, from where it leaves the game, with its title and comments", () => {
        const rows = reviewLineRows(parent, review, run);
        expect(rows).toHaveLength(2);
        const [better, after] = rows;
        expect(better).toMatchObject({
            slug: reviewLineSlug("game1", run, { side: "B", moveNumber: 3, kind: "better" }),
            source_kind: "draft",
            draft_kind: "variation",
            parent_share_slug: "game1",
            base_move_count: 2,
            made_by: "review",
            review_run: run,
            review_side: "B",
            review_move: 3,
            line_kind: "better",
            title: "Too small",
            comments: ["The better move is 1 at E5.", ""],
            replaced: false,
            move_count: 4,
        });
        expect(better.game_state.moves.slice(2)).toEqual([
            { type: "play", color: "B", x: 4, y: 4 },
            { type: "play", color: "W", x: 3, y: 5 },
        ]);
        expect(after).toMatchObject({ base_move_count: 3, line_kind: "after", move_count: 4 });
        expect(after.game_state.moves[3]).toEqual({ type: "play", color: "W", x: 4, y: 4 });
    });

    it("gives the same slugs for the same run, and new ones for a rerun", () => {
        expect(reviewLineRows(parent, review, run).map((r) => r.slug)).toEqual(reviewLineRows(parent, review, run).map((r) => r.slug));
        expect(reviewLineRows(parent, review, "later")[0].slug).not.toBe(reviewLineRows(parent, review, run)[0].slug);
    });
});

describe("listing a game's variations", () => {
    const rows: ShareRow[] = reviewLineRows(parent, review, run).map((r) => ({ ...r, created_at: run }));
    const old: ShareRow = { ...rows[0], slug: "old00000", review_run: "earlier", replaced: true };

    it("lists the latest run's lines as links, and keeps them out of people's variations", () => {
        expect(reviewLineLinksOf([old, ...rows])).toEqual([
            { slug: rows[0].slug, side: "B", moveNumber: 3, kind: "better", title: "Too small" },
            { slug: rows[1].slug, side: "B", moveNumber: 3, kind: "after", title: "Too small" },
        ]);
        expect(sharedVariationsOf(parent, [old, ...rows])).toEqual([]);
    });

    it("lists an earlier run's lines apart, with where they branch from the game", () => {
        const earlier = earlierReviewLinesOf(parent, [old, ...rows]);
        expect(earlier).toEqual([
            {
                slug: "old00000",
                baseMoveCount: 2,
                moves: rows[0].game_state.moves.slice(2),
                createdAt: run,
                side: "B",
                moveNumber: 3,
                kind: "better",
                title: "Too small",
                run: "earlier",
            },
        ]);
        expect(earlierReviewLinesOf(parent, rows)).toEqual([]);
    });
});
