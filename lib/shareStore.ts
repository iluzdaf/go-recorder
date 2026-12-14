import { Timestamp } from "@google-cloud/firestore";

import { getFirestore } from "./firestore";
import type { ShareRow } from "./shareView";

// Shares live in the Firestore collection "shares", one document per slug.
//
// Firestore can't store an array inside an array, and a final position is number[][], so the game state and the
// final position are kept as JSON text. The other fields keep the names they had as Supabase columns, so a stored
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
