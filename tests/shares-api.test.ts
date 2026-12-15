import { beforeEach, describe, expect, it, vi } from "vitest";

import { t } from "../lib/i18n";

const mockShareStore = vi.hoisted(() => ({
    insertShare: vi.fn(),
    findShareRow: vi.fn(),
}));

vi.mock("../lib/shareStore", () => mockShareStore);

import { GET } from "../app/api/shares/[slug]/route";
import { POST } from "../app/api/shares/route";

const validShareInput = {
    sourceKind: "game",
    boardSize: 19,
    gameState: {
        setupStones: [],
        moves: [{ type: "play", x: 3, y: 3, color: "B" }],
        currentPlayer: "W",
    },
    blackPlayerName: "Black",
    whitePlayerName: null,
    handicap: 0,
};

beforeEach(() => {
    mockShareStore.insertShare.mockReset().mockResolvedValue(undefined);
    mockShareStore.findShareRow.mockReset();
});

function createJsonRequest(body: unknown) {
    return new Request("http://localhost/api/shares", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
    });
}

describe("POST /api/shares", () => {
    it("creates a share", async () => {
        const response = await POST(createJsonRequest(validShareInput));

        expect(response.status).toBe(200);
        const { slug } = await response.json();
        expect(slug).toEqual(expect.any(String));
        expect(mockShareStore.insertShare).toHaveBeenCalledWith(
            expect.objectContaining({
                slug,
                source_kind: "game",
                draft_kind: null,
                board_size: 19,
                game_state: validShareInput.gameState,
                final_position: expect.any(Array),
                black_player_name: "Black",
                white_player_name: null,
                handicap: 0,
                parent_share_slug: null,
                base_move_count: null,
                position_view: null,
                source_record_id: null,
                move_count: 1,
            })
        );
        const insertedShare = mockShareStore.insertShare.mock.calls[0]?.[0];
        expect(insertedShare.final_position).toHaveLength(19);
        expect(insertedShare.final_position[3][3]).toBe(1);
    });

    it("rejects share input with illegal replay state", async () => {
        const response = await POST(
            createJsonRequest({
                ...validShareInput,
                gameState: {
                    setupStones: [],
                    moves: [
                        { type: "play", x: 3, y: 3, color: "B" },
                        { type: "play", x: 3, y: 3, color: "W" },
                    ],
                    currentPlayer: "B",
                },
            })
        );

        expect(response.status).toBe(400);
        expect(await response.json()).toEqual({
            error: t("invalidShareInput"),
        });
        expect(mockShareStore.insertShare).not.toHaveBeenCalled();
    });

    it("creates a variation draft share with draft metadata", async () => {
        const variationShareInput = {
            ...validShareInput,
            sourceKind: "draft",
            draftKind: "variation",
            parentShareSlug: "parent123",
            baseMoveCount: 1,
        };

        const response = await POST(createJsonRequest(variationShareInput));

        expect(response.status).toBe(200);
        expect(mockShareStore.insertShare).toHaveBeenCalledWith(
            expect.objectContaining({
                source_kind: "draft",
                draft_kind: "variation",
                parent_share_slug: "parent123",
                base_move_count: 1,
                position_view: null,
            })
        );
    });

    it("creates a board draft share with position view metadata", async () => {
        const boardDraftShareInput = {
            ...validShareInput,
            sourceKind: "draft",
            draftKind: "board",
            parentShareSlug: null,
            baseMoveCount: null,
            positionView: {
                anchor: "top-left",
                rows: 6,
                columns: 8,
            },
        };

        const response = await POST(createJsonRequest(boardDraftShareInput));

        expect(response.status).toBe(200);
        expect(mockShareStore.insertShare).toHaveBeenCalledWith(
            expect.objectContaining({
                source_kind: "draft",
                draft_kind: "board",
                parent_share_slug: null,
                base_move_count: null,
                position_view: {
                    anchor: "top-left",
                    rows: 6,
                    columns: 8,
                },
            })
        );
    });

    it("rejects invalid share input", async () => {
        const response = await POST(
            createJsonRequest({
                ...validShareInput,
                boardSize: 15,
            })
        );

        expect(response.status).toBe(400);
        expect(await response.json()).toEqual({
            error: t("invalidShareInput"),
        });
        expect(mockShareStore.insertShare).not.toHaveBeenCalled();
    });

    it("returns 500 when share creation fails", async () => {
        mockShareStore.insertShare.mockRejectedValueOnce(new Error("Insert failed"));

        const response = await POST(createJsonRequest(validShareInput));

        expect(response.status).toBe(500);
        expect(await response.json()).toEqual({
            error: "Insert failed",
        });
    });
});

describe("POST /api/shares game id", () => {
    it("stores the local game id, so re-shares of one game can be grouped", async () => {
        const response = await POST(
            createJsonRequest({ ...validShareInput, sourceRecordId: "local-game-1" })
        );

        expect(response.status).toBe(200);
        expect(mockShareStore.insertShare).toHaveBeenCalledWith(
            expect.objectContaining({ source_record_id: "local-game-1" })
        );
    });
});

describe("GET /api/shares/[slug] privacy", () => {
    it("leaves the local game id out of the public share", async () => {
        mockShareStore.findShareRow.mockResolvedValueOnce({
            slug: "share123",
            source_kind: "game",
            board_size: 19,
            game_state: validShareInput.gameState,
            black_player_name: null,
            white_player_name: null,
            handicap: 0,
            source_record_id: "local-game-1",
            created_at: "2026-05-29T00:00:00.000Z",
        });

        const response = await GET(new Request("http://localhost/api/shares/share123"), {
            params: Promise.resolve({ slug: "share123" }),
        });

        expect(await response.json()).not.toHaveProperty("source_record_id");
    });
});

describe("GET /api/shares/[slug]", () => {
    it("returns a share", async () => {
        mockShareStore.findShareRow.mockResolvedValueOnce({
            slug: "share123",
            source_kind: "game",
            board_size: 19,
            game_state: validShareInput.gameState,
            black_player_name: "Black",
            white_player_name: null,
            handicap: 0,
            created_at: "2026-05-29T00:00:00.000Z",
        });

        const response = await GET(new Request("http://localhost/api/shares/share123"), {
            params: Promise.resolve({
                slug: "share123",
            }),
        });

        expect(response.status).toBe(200);
        expect(await response.json()).toEqual({
            slug: "share123",
            source_kind: "game",
            board_size: 19,
            game_state: validShareInput.gameState,
            black_player_name: "Black",
            white_player_name: null,
            handicap: 0,
            created_at: "2026-05-29T00:00:00.000Z",
        });
        expect(mockShareStore.findShareRow).toHaveBeenCalledWith("share123");
    });

    it("returns 404 when the share does not exist", async () => {
        mockShareStore.findShareRow.mockResolvedValueOnce(null);

        const response = await GET(new Request("http://localhost/api/shares/missing"), {
            params: Promise.resolve({
                slug: "missing",
            }),
        });

        expect(response.status).toBe(404);
        expect(await response.json()).toEqual({
            error: "Share not found",
        });
    });

    it("returns 500 when the lookup fails", async () => {
        mockShareStore.findShareRow.mockRejectedValueOnce(new Error("Firestore unavailable"));

        const response = await GET(new Request("http://localhost/api/shares/share123"), {
            params: Promise.resolve({
                slug: "share123",
            }),
        });

        expect(response.status).toBe(500);
        expect(await response.json()).toEqual({
            error: "Firestore unavailable",
        });
    });
});
