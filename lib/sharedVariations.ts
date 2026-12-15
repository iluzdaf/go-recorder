// Variations people shared from a shared game, as branches of its game tree.
import type { Move } from "../components/types";
import type { ShareRow } from "./shareView";

export type SharedVariation = {
    slug: string;
    /** How many of the game's moves come before the variation's first move. */
    baseMoveCount: number;
    /** The variation's own moves, after the game's first baseMoveCount moves. */
    moves: Move[];
    createdAt: string;
};

function sameMove(a: Move | undefined, b: Move | undefined) {
    if (!a || !b || a.type !== b.type || a.color !== b.color) return false;
    return a.type === "pass" || (b.type === "play" && a.x === b.x && a.y === b.y);
}

/** The variations that start from this game's position: same board and setup. Each branches where its moves first
 * differ from the game's, at or before the move it says it was made from (a variation started inside another line,
 * such as a review's, says too late a move). */
export function sharedVariationsOf(parent: ShareRow, rows: ShareRow[]): SharedVariation[] {
    const gameMoves = parent.game_state.moves;
    const setup = JSON.stringify(parent.game_state.setupStones);

    return rows.flatMap((row) => {
        const moves = row.game_state?.moves ?? [];
        if (
            typeof row.base_move_count !== "number" ||
            row.board_size !== parent.board_size ||
            JSON.stringify(row.game_state.setupStones) !== setup
        ) {
            return [];
        }
        let base = 0;
        const limit = Math.min(row.base_move_count, gameMoves.length, moves.length);
        while (base < limit && sameMove(moves[base], gameMoves[base])) base += 1;
        if (moves.length <= base) {
            return [];
        }
        return [{ slug: row.slug, baseMoveCount: base, moves: moves.slice(base), createdAt: row.created_at }];
    });
}
