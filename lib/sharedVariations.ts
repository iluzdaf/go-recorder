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

/** The variations that still start from this game's position: same board, same setup and the same moves up to where
 * they branch. Anything else (an edited parent, a broken record) is left out. */
export function sharedVariationsOf(parent: ShareRow, rows: ShareRow[]): SharedVariation[] {
    const gameMoves = parent.game_state.moves;
    const setup = JSON.stringify(parent.game_state.setupStones);

    return rows.flatMap((row) => {
        const base = row.base_move_count;
        const moves = row.game_state?.moves ?? [];
        if (
            typeof base !== "number" ||
            row.board_size !== parent.board_size ||
            JSON.stringify(row.game_state.setupStones) !== setup ||
            base > gameMoves.length ||
            moves.length <= base ||
            !moves.slice(0, base).every((move, i) => sameMove(move, gameMoves[i]))
        ) {
            return [];
        }
        return [{ slug: row.slug, baseMoveCount: base, moves: moves.slice(base), createdAt: row.created_at }];
    });
}
