// The review's lines as shared variations of the game, like the ones people share: each has its own page and link,
// people can branch from it, and a rerun's lines replace the earlier run's in the tree while old links keep working.
//
// They are saved the first time the game's variations are looked up after a review finishes (GET
// /api/shares/[slug]/variations), so reviews done before this existed get them too. Each line's slug comes from the
// game, run, player, moment and line, so two lookups at once save each line once.
import { createHash } from "node:crypto";

import type { Move } from "../components/types";
import { getNextMoveColor } from "./gameReplay";
import { getReviewLinesRun, setReviewLinesRun, type PublicReview } from "./reviewStore";
import { reviewLinesOf, type ReviewLine } from "./reviewTree";
import { getFinalPositionFromGameState } from "./shareFinalPosition";
import { insertShare, markReviewLinesReplaced, type NewShareRow } from "./shareStore";
import type { ShareRow } from "./shareView";

export function reviewLineSlug(parentSlug: string, run: string, line: Pick<ReviewLine, "side" | "moveNumber" | "kind">) {
    return createHash("sha256")
        .update(`${parentSlug}|${run}|${line.side}|${line.moveNumber}|${line.kind}`)
        .digest("hex")
        .slice(0, 8);
}

/** The share rows for a run's lines: both players, both lines of each key moment, empty lines left out. */
export function reviewLineRows(parent: ShareRow, review: PublicReview, run: string): NewShareRow[] {
    const gameMoves = parent.game_state.moves;
    return (["B", "W"] as const)
        .flatMap((side) => reviewLinesOf({ boardSize: parent.board_size, moves: gameMoves, review, side }))
        .flatMap((line) => {
            if (line.moves.length === 0) return [];
            const base = line.kind === "better" ? line.moveNumber - 1 : line.moveNumber;
            const moves: Move[] = [...gameMoves.slice(0, base), ...line.moves];
            const gameState = {
                setupStones: parent.game_state.setupStones,
                moves,
                currentPlayer: getNextMoveColor({ fallbackCurrentPlayer: parent.game_state.currentPlayer, moves }),
            };
            const final = getFinalPositionFromGameState({ boardSize: parent.board_size, gameState });
            if (!final.ok) return [];   // a line that isn't legal from the game (it shouldn't happen) is left out
            return [
                {
                    slug: reviewLineSlug(parent.slug, run, line),
                    source_kind: "draft",
                    draft_kind: "variation",
                    board_size: parent.board_size,
                    game_state: gameState,
                    final_position: final.finalPosition,
                    black_player_name: parent.black_player_name,
                    white_player_name: parent.white_player_name,
                    handicap: parent.handicap,
                    komi: parent.komi ?? null,
                    parent_share_slug: parent.slug,
                    base_move_count: base,
                    position_view: null,
                    source_record_id: null,
                    move_count: moves.length,
                    made_by: "review",
                    review_run: run,
                    review_side: line.side,
                    review_move: line.moveNumber,
                    line_kind: line.kind,
                    title: line.title,
                    comments: line.comments,
                    replaced: false,
                },
            ];
        });
}

function alreadyExists(error: unknown) {
    return typeof error === "object" && error !== null && (error as { code?: unknown }).code === 6;
}

/** Saves the finished review's lines as shared variations of the game, once per run. */
export async function ensureReviewLineShares(parent: ShareRow, review: PublicReview | null) {
    const run = review?.status === "done" ? review.finishedAt : null;
    if (!review || !run || parent.source_kind !== "game") return;
    if ((await getReviewLinesRun(parent.slug)) === run) return;

    for (const row of reviewLineRows(parent, review, run)) {
        try {
            await insertShare(row);
        } catch (error) {
            if (!alreadyExists(error)) throw error;
        }
    }
    await markReviewLinesReplaced(parent.slug, run);
    await setReviewLinesRun(parent.slug, run);
}
