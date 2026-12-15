import { Timestamp } from "@google-cloud/firestore";

import { getFirestore } from "./firestore";
import type { ShareRow } from "./shareView";

// Shares live in the Firestore collection "shares", one document per slug.
//
// Firestore can't store an array inside an array, and a final position is number[][], so the game state and the
// final position are kept as JSON text. The other fields use the snake_case names of ShareRow, so a stored
// share reads back as the same ShareRow the rest of the app already maps.
export const SHARES_COLLECTION = "shares";

export type NewShareRow = Omit<ShareRow, "created_at">;

type ShareDocument = Omit<ShareRow, "game_state" | "final_position" | "created_at"> & {
    game_state_json: string;
    final_position_json: string | null;
    created_at: Timestamp;
};

export function shareRowToDocument(row: NewShareRow, createdAt: Date): ShareDocument {
    const { game_state, final_position, ...rest } = row;

    return {
        ...rest,
        game_state_json: JSON.stringify(game_state),
        final_position_json:
            final_position === undefined || final_position === null
                ? null
                : JSON.stringify(final_position),
        created_at: Timestamp.fromDate(createdAt),
    };
}

export function shareDocumentToRow(doc: ShareDocument): ShareRow {
    const { game_state_json, final_position_json, created_at, ...rest } = doc;

    return {
        ...rest,
        game_state: JSON.parse(game_state_json),
        final_position: final_position_json ? JSON.parse(final_position_json) : null,
        created_at: created_at.toDate().toISOString(),
    };
}

// Fails if the slug is already taken, rather than overwriting a share.
export async function insertShare(row: NewShareRow, createdAt = new Date()) {
    await getFirestore()
        .collection(SHARES_COLLECTION)
        .doc(row.slug)
        .create(shareRowToDocument(row, createdAt));
}

// The newest shares first, for the review queue.
export async function listRecentShareRows(limit: number): Promise<ShareRow[]> {
    const snapshot = await getFirestore()
        .collection(SHARES_COLLECTION)
        .orderBy("created_at", "desc")
        .limit(limit)
        .get();

    return snapshot.docs.map((doc) => shareDocumentToRow(doc.data() as ShareDocument));
}

// Slugs are short ids from createSlug; anything else (a slash would name another path) is simply not found.
const SLUG_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

export async function findShareRow(slug: string): Promise<ShareRow | null> {
    if (!SLUG_PATTERN.test(slug)) {
        return null;
    }

    const snapshot = await getFirestore()
        .collection(SHARES_COLLECTION)
        .doc(slug)
        .get();

    if (!snapshot.exists) {
        return null;
    }

    return shareDocumentToRow(snapshot.data() as ShareDocument);
}

// Shared variations made from a shared game (draft_kind "variation" with this parent), oldest first. One equality
// filter, so Firestore's automatic single-field index serves it; sorting is done here.
export async function listVariationShareRows(parentSlug: string, limit = 200): Promise<ShareRow[]> {
    if (!SLUG_PATTERN.test(parentSlug)) {
        return [];
    }

    const snapshot = await getFirestore()
        .collection(SHARES_COLLECTION)
        .where("parent_share_slug", "==", parentSlug)
        .limit(limit)
        .get();

    return snapshot.docs
        .map((doc) => shareDocumentToRow(doc.data() as ShareDocument))
        .filter((row) => row.draft_kind === "variation" && typeof row.base_move_count === "number")
        .sort((a, b) => a.created_at.localeCompare(b.created_at));
}

// Marks the review lines of this game from runs other than `run` as replaced, so the tree and the Variations tab
// show only the latest run's. Their pages and links keep working.
export async function markReviewLinesReplaced(parentSlug: string, run: string) {
    const snapshot = await getFirestore()
        .collection(SHARES_COLLECTION)
        .where("parent_share_slug", "==", parentSlug)
        .get();
    const stale = snapshot.docs.filter(
        (doc) => doc.get("made_by") === "review" && doc.get("review_run") !== run && doc.get("replaced") !== true
    );
    await Promise.all(stale.map((doc) => doc.ref.update({ replaced: true })));
}
