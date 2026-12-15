import type { ShareRecord } from "../components/types";
import { isValidFinalPosition } from "./shareFinalPosition";
import { sanitizePositionView } from "./positionView";

export type ShareRow = {
    slug: string;
    source_kind: "game" | "draft";
    draft_kind?: ShareRecord["draftKind"];
    board_size: ShareRecord["boardSize"];
    game_state: ShareRecord["gameState"];
    final_position?: unknown;
    black_player_name: string | null;
    white_player_name: string | null;
    handicap: number;
    komi?: number | null;
    parent_share_slug?: string | null;
    base_move_count?: number | null;
    position_view?: unknown;
    // Server-side only: never returned by the share API.
    source_record_id?: string | null;
    move_count?: number | null;
    // A variation the review made (made_by "review"): which run, player, key moment and line, with the moment's
    // title and a comment per line move. A later run marks the earlier run's lines replaced; their links keep working.
    made_by?: "review" | null;
    review_run?: string | null;
    review_side?: "B" | "W" | null;
    review_move?: number | null;
    line_kind?: "better" | "after" | null;
    title?: string | null;
    comments?: string[] | null;
    replaced?: boolean | null;
    created_at: string;
};

export function mapShareRowToShareRecord(row: ShareRow): ShareRecord {
    return {
        slug: row.slug,
        sourceKind: row.source_kind,
        draftKind: row.draft_kind ?? null,
        boardSize: row.board_size,
        gameState: row.game_state,
        finalPosition: isValidFinalPosition(row.final_position, row.board_size)
            ? row.final_position
            : null,
        blackPlayerName: row.black_player_name ?? null,
        whitePlayerName: row.white_player_name ?? null,
        handicap: row.handicap,
        komi: row.komi ?? null,
        parentShareSlug: row.parent_share_slug ?? null,
        baseMoveCount: row.base_move_count ?? null,
        positionView:
            row.source_kind === "draft"
                ? sanitizePositionView(row.position_view, row.board_size)
                : null,
        ...(row.made_by === "review"
            ? {
                  madeBy: "review" as const,
                  lineKind: row.line_kind ?? null,
                  title: row.title ?? null,
                  comments: Array.isArray(row.comments)
                      ? row.comments.map((c) => (typeof c === "string" ? c : ""))
                      : null,
              }
            : {}),
        createdAt: row.created_at,
    };
}
