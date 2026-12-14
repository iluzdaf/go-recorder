import { beforeEach, describe, expect, it, vi } from "vitest";

const mockShareStore = vi.hoisted(() => ({
    findShareRow: vi.fn(),
}));

vi.mock("../lib/shareStore", () => mockShareStore);

// Pass through the data cache so the lookup runs against the share store mock on
// every call; the caching layer is exercised at runtime, not in this unit test.
vi.mock("next/cache", () => ({
    unstable_cache: <T,>(fn: T) => fn,
}));

import { getShareBySlug } from "../lib/shareLookup";

beforeEach(() => {
    mockShareStore.findShareRow.mockReset();
    delete process.env.SHARE_PAGE_TIMING;
});

type LookupResult = {
    data: unknown;
    error: { message: string } | null;
};

// A share lookup result, in the { data, error } shape the cases are written in.
function createSelectResult(result: LookupResult) {
    return result;
}

function useLookupResult(result: LookupResult) {
    mockShareStore.findShareRow.mockImplementationOnce(async () => {
        if (result.error) {
            throw new Error(result.error.message);
        }

        return result.data;
    });
}

describe("getShareBySlug", () => {
    it("loads and maps a Firestore share", async () => {
        const query = createSelectResult({
            data: {
                slug: "lookup-ok",
                source_kind: "game",
                board_size: 19,
                game_state: {
                    setupStones: [],
                    moves: [{ type: "play", x: 3, y: 3, color: "B" }],
                    currentPlayer: "W",
                },
                black_player_name: null,
                white_player_name: null,
                handicap: 0,
                created_at: "2026-05-29T00:00:00.000Z",
            },
            error: null,
        });

        useLookupResult(query);

        await expect(getShareBySlug("lookup-ok")).resolves.toMatchObject({
            ok: true,
            share: {
                slug: "lookup-ok",
                sourceKind: "game",
                boardSize: 19,
            },
        });
        expect(mockShareStore.findShareRow).toHaveBeenCalledWith("lookup-ok");
    });

    it("returns a missing result without throwing when no share exists", async () => {
        const query = createSelectResult({
            data: null,
            error: null,
        });

        useLookupResult(query);

        await expect(getShareBySlug("lookup-missing")).resolves.toMatchObject({
            ok: false,
            error: null,
        });
    });

    it("returns an error result for Firestore errors", async () => {
        const query = createSelectResult({
            data: null,
            error: { message: "lookup failed" },
        });

        useLookupResult(query);

        const result = await getShareBySlug("lookup-error");

        expect(result.ok).toBe(false);
        if (!result.ok) {
            expect(result.error?.message).toBe("lookup failed");
        }
    });

    it("can log lookup timing for local performance checks", async () => {
        const query = createSelectResult({
            data: null,
            error: null,
        });
        const info = vi.spyOn(console, "info").mockImplementation(() => {});
        process.env.SHARE_PAGE_TIMING = "1";

        useLookupResult(query);

        await getShareBySlug("lookup-timing");

        expect(info).toHaveBeenCalledWith(
            expect.stringContaining(
                "[share-page] Firestore share lookup slug=lookup-timing"
            )
        );
        info.mockRestore();
    });
});
