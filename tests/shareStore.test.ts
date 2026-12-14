import { beforeEach, describe, expect, it, vi } from "vitest";

const mockDoc = vi.hoisted(() => ({
    create: vi.fn(),
    get: vi.fn(),
}));
const mockCollection = vi.hoisted(() => ({
    doc: vi.fn(() => mockDoc),
}));
const mockFirestore = vi.hoisted(() => ({
    collection: vi.fn(() => mockCollection),
}));

vi.mock("../lib/firestore", () => ({
    getFirestore: () => mockFirestore,
}));

import {
    findShareRow,
    insertShare,
    shareDocumentToRow,
    shareRowToDocument,
} from "../lib/shareStore";

const row = {
    slug: "a1b2c3d4",
    source_kind: "game" as const,
    draft_kind: null,
    board_size: 9 as const,
    game_state: {
        setupStones: [],
        moves: [{ type: "play" as const, x: 2, y: 2, color: "B" as const }],
        currentPlayer: "W" as const,
    },
    final_position: Array.from({ length: 9 }, () => Array(9).fill(0)),
    black_player_name: "Ann",
    white_player_name: null,
    handicap: 0,
    komi: 6.5,
    parent_share_slug: null,
    base_move_count: null,
    position_view: null,
};

beforeEach(() => {
    mockDoc.create.mockReset().mockResolvedValue(undefined);
    mockDoc.get.mockReset();
    mockCollection.doc.mockClear();
    mockFirestore.collection.mockClear();
});

describe("share documents", () => {
    it("keep nested arrays as JSON text, since Firestore can't store an array in an array", () => {
        const doc = shareRowToDocument(row, new Date("2026-12-14T01:00:00.000Z"));

        expect(doc.final_position_json).toBe(JSON.stringify(row.final_position));
        expect(doc.game_state_json).toBe(JSON.stringify(row.game_state));
        expect(doc).not.toHaveProperty("final_position");
        expect(doc).not.toHaveProperty("game_state");
    });

    it("read back as the same row, with an ISO creation time", () => {
        const createdAt = new Date("2026-12-14T01:00:00.000Z");

        expect(shareDocumentToRow(shareRowToDocument(row, createdAt))).toEqual({
            ...row,
            created_at: "2026-12-14T01:00:00.000Z",
        });
    });

    it("store a missing final position as null", () => {
        const doc = shareRowToDocument({ ...row, final_position: null }, new Date());

        expect(doc.final_position_json).toBeNull();
        expect(shareDocumentToRow(doc).final_position).toBeNull();
    });
});

describe("insertShare", () => {
    it("creates the document under its slug, failing rather than overwriting", async () => {
        await insertShare(row);

        expect(mockFirestore.collection).toHaveBeenCalledWith("shares");
        expect(mockCollection.doc).toHaveBeenCalledWith("a1b2c3d4");
        expect(mockDoc.create).toHaveBeenCalledWith(
            expect.objectContaining({ slug: "a1b2c3d4", board_size: 9 })
        );
    });
});

describe("findShareRow", () => {
    it("returns the row for a stored share", async () => {
        const createdAt = new Date("2026-12-14T01:00:00.000Z");
        mockDoc.get.mockResolvedValueOnce({
            exists: true,
            data: () => shareRowToDocument(row, createdAt),
        });

        await expect(findShareRow("a1b2c3d4")).resolves.toMatchObject({
            slug: "a1b2c3d4",
            game_state: row.game_state,
        });
    });

    it("returns null for a missing share", async () => {
        mockDoc.get.mockResolvedValueOnce({ exists: false });

        await expect(findShareRow("missing1")).resolves.toBeNull();
    });

    it("never looks up a slug that isn't a plain id", async () => {
        await expect(findShareRow("shares/../other")).resolves.toBeNull();
        await expect(findShareRow("")).resolves.toBeNull();
        expect(mockDoc.get).not.toHaveBeenCalled();
    });
});
