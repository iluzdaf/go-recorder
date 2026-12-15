import type { ReviewDecision } from "./reviewStore";
import type { ShareRow } from "./shareView";

// Shared games waiting for the owner to approve a review.
//
// - Only full games: drafts, positions and games under MIN_REVIEW_MOVES moves are left out.
// - Re-shares of one edited game (same source_record_id) count once: the newest version stands for the game.
// - A game approved on any of its versions is no longer waiting. Nothing is ever declined: unapproved games stay,
//   newest first.
export const MIN_REVIEW_MOVES = 30;

export type ReviewQueueItem = {
    slug: string;
    blackPlayerName: string | null;
    whitePlayerName: string | null;
    boardSize: ShareRow["board_size"];
    moveCount: number;
    createdAt: string;
    versionCount: number;
};

function moveCountOf(row: ShareRow) {
    return row.move_count ?? row.game_state.moves.length;
}

function gameKeyOf(row: Pick<ShareRow, "slug" | "source_record_id">) {
    return row.source_record_id ? `game:${row.source_record_id}` : `share:${row.slug}`;
}

export function buildReviewQueue(
    rows: ShareRow[],
    decisions: ReviewDecision[]
): ReviewQueueItem[] {
    const decidedSlugs = new Set(decisions.map((decision) => decision.slug));
    const decidedGames = new Set(
        decisions
            .filter((decision) => decision.source_record_id)
            .map((decision) => `game:${decision.source_record_id}`)
    );

    const versionsByGame = new Map<string, ShareRow[]>();
    for (const row of rows) {
        if (row.source_kind !== "game") continue;

        const key = gameKeyOf(row);
        versionsByGame.set(key, [...(versionsByGame.get(key) ?? []), row]);
    }

    const items: ReviewQueueItem[] = [];
    for (const [key, versions] of versionsByGame) {
        if (decidedGames.has(key) || versions.some((row) => decidedSlugs.has(row.slug))) continue;

        const newest = versions.reduce((a, b) => (b.created_at > a.created_at ? b : a));
        const moveCount = moveCountOf(newest);
        if (moveCount < MIN_REVIEW_MOVES) continue;

        items.push({
            slug: newest.slug,
            blackPlayerName: newest.black_player_name,
            whitePlayerName: newest.white_player_name,
            boardSize: newest.board_size,
            moveCount,
            createdAt: newest.created_at,
            versionCount: versions.length,
        });
    }

    return items.sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1));
}
