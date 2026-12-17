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
    return rows.flatMap((row) => {
        const branch = row.made_by === "review" ? null : branchOf(parent, row);
        return branch ? [branch] : [];
    });
}

/** Where a variation leaves the game, or null when it doesn't start from this game's position. */
function branchOf(parent: ShareRow, row: ShareRow): SharedVariation | null {
    const gameMoves = parent.game_state.moves;
    const moves = row.game_state?.moves ?? [];
    if (
        typeof row.base_move_count !== "number" ||
        row.board_size !== parent.board_size ||
        JSON.stringify(row.game_state.setupStones) !== JSON.stringify(parent.game_state.setupStones)
    ) {
        return null;
    }
    let base = 0;
    const limit = Math.min(row.base_move_count, gameMoves.length, moves.length);
    while (base < limit && sameMove(moves[base], gameMoves[base])) base += 1;
    if (moves.length <= base) {
        return null;
    }
    return { slug: row.slug, baseMoveCount: base, moves: moves.slice(base), createdAt: row.created_at };
}

export type ReviewLineLink = {
    slug: string;
    side: "B" | "W";
    moveNumber: number;
    kind: "better" | "after";
    title: string | null;
};

/** The latest review run's lines saved as variations of this game, by player and move. */
export function reviewLineLinksOf(rows: ShareRow[]): ReviewLineLink[] {
    return rows
        .flatMap((row): ReviewLineLink[] =>
            row.made_by === "review" &&
            row.replaced !== true &&
            (row.review_side === "B" || row.review_side === "W") &&
            typeof row.review_move === "number" &&
            (row.line_kind === "better" || row.line_kind === "after")
                ? [{ slug: row.slug, side: row.review_side, moveNumber: row.review_move, kind: row.line_kind, title: row.title ?? null }]
                : []
        )
        .sort((a, b) => a.side.localeCompare(b.side) || a.moveNumber - b.moveNumber || (a.kind === "better" ? -1 : 1));
}

/** A line from an earlier run of the review, replaced by a later run: listed in Details → Variations, hidden from the
 * tree until the viewer shows it, then drawn like a shared variation. */
export type EarlierReviewLine = SharedVariation & {
    side: "B" | "W";
    moveNumber: number;
    kind: "better" | "after";
    title: string | null;
    /** When that run finished. */
    run: string;
};

export function earlierReviewLinesOf(parent: ShareRow, rows: ShareRow[]): EarlierReviewLine[] {
    return rows
        .flatMap((row): EarlierReviewLine[] => {
            if (
                row.made_by !== "review" ||
                row.replaced !== true ||
                typeof row.review_run !== "string" ||
                (row.review_side !== "B" && row.review_side !== "W") ||
                typeof row.review_move !== "number" ||
                (row.line_kind !== "better" && row.line_kind !== "after")
            ) {
                return [];
            }
            const branch = branchOf(parent, row);
            return branch
                ? [{ ...branch, side: row.review_side, moveNumber: row.review_move, kind: row.line_kind, title: row.title ?? null, run: row.review_run }]
                : [];
        })
        .sort((a, b) => b.run.localeCompare(a.run) || a.moveNumber - b.moveNumber || (a.kind === "better" ? -1 : 1));
}
