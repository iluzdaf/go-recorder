import { describe, expect, it } from "vitest";

import { MIN_REVIEW_MOVES, buildReviewQueue } from "../lib/reviewQueue";
import type { ReviewDecision } from "../lib/reviewStore";
import type { ShareRow } from "../lib/shareView";

function moves(count: number) {
    return Array.from({ length: count }, (_, index) => ({
        type: "play" as const,
        x: index % 19,
        y: Math.floor(index / 19),
        color: index % 2 === 0 ? ("B" as const) : ("W" as const),
    }));
}

function share(overrides: Partial<ShareRow> & { slug: string }): ShareRow {
    return {
        source_kind: "game",
        board_size: 19,
        game_state: { setupStones: [], moves: moves(MIN_REVIEW_MOVES), currentPlayer: "B" },
        black_player_name: "Ann",
        white_player_name: "Ben",
        handicap: 0,
        source_record_id: null,
        move_count: MIN_REVIEW_MOVES,
        created_at: "2026-12-14T01:00:00.000Z",
        ...overrides,
    };
}

function decision(overrides: Partial<ReviewDecision> & { slug: string }): ReviewDecision {
    return {
        run: "r1",
        latest: true,
        writer: null,
        version: null,
        status: "approved",
        source_record_id: null,
        decided_at: "2026-12-15T01:00:00.000Z",
        started_at: null,
        finished_at: null,
        cost_usd: null,
        ...overrides,
    };
}

describe("buildReviewQueue", () => {
    it("lists full games newest first", () => {
        const queue = buildReviewQueue(
            [
                share({ slug: "older", created_at: "2026-12-13T00:00:00.000Z" }),
                share({ slug: "newer", created_at: "2026-12-14T00:00:00.000Z" }),
            ],
            []
        );

        expect(queue.map((item) => item.slug)).toEqual(["newer", "older"]);
        expect(queue[0]).toMatchObject({ blackPlayerName: "Ann", moveCount: MIN_REVIEW_MOVES, versionCount: 1 });
    });

    it("leaves out drafts and short games", () => {
        const queue = buildReviewQueue(
            [
                share({ slug: "draft", source_kind: "draft" }),
                share({ slug: "short", move_count: MIN_REVIEW_MOVES - 1 }),
            ],
            []
        );

        expect(queue).toEqual([]);
    });

    it("counts moves from the game itself when a share has no stored count", () => {
        const queue = buildReviewQueue(
            [share({ slug: "old-share", move_count: undefined, game_state: { setupStones: [], moves: moves(40), currentPlayer: "B" } })],
            []
        );

        expect(queue[0]?.moveCount).toBe(40);
    });

    it("shows only the newest version of a re-shared game", () => {
        const queue = buildReviewQueue(
            [
                share({ slug: "v1", source_record_id: "game-1", created_at: "2026-12-13T00:00:00.000Z" }),
                share({ slug: "v2", source_record_id: "game-1", created_at: "2026-12-14T00:00:00.000Z" }),
                share({ slug: "other", source_record_id: "game-2", created_at: "2026-12-12T00:00:00.000Z" }),
            ],
            []
        );

        expect(queue.map((item) => [item.slug, item.versionCount])).toEqual([
            ["v2", 2],
            ["other", 1],
        ]);
    });

    it("drops a game once any of its versions is approved", () => {
        const rows = [
            share({ slug: "v1", source_record_id: "game-1", created_at: "2026-12-13T00:00:00.000Z" }),
            share({ slug: "v2", source_record_id: "game-1", created_at: "2026-12-14T00:00:00.000Z" }),
            share({ slug: "plain" }),
        ];

        expect(buildReviewQueue(rows, [decision({ slug: "v1", source_record_id: "game-1" })]).map((item) => item.slug)).toEqual(["plain"]);
        expect(buildReviewQueue(rows, [decision({ slug: "plain" })]).map((item) => item.slug)).toEqual(["v2"]);
    });

    it("keeps an approved game out even when a newer version is shared later", () => {
        const queue = buildReviewQueue(
            [share({ slug: "v3", source_record_id: "game-1", created_at: "2026-12-16T00:00:00.000Z" })],
            [decision({ slug: "v2", source_record_id: "game-1" })]
        );

        expect(queue).toEqual([]);
    });
});
