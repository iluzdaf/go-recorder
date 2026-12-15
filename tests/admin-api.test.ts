import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mockCookies = vi.hoisted(() => ({ value: undefined as string | undefined }));
const mockShareStore = vi.hoisted(() => ({ findShareRow: vi.fn() }));
const mockReviewStore = vi.hoisted(() => ({
    saveReviewDecision: vi.fn(),
    isReviewDecisionStatus: (value: unknown) => value === "approved" || value === "declined",
}));

vi.mock("next/headers", () => ({
    cookies: async () => ({
        get: (name: string) =>
            name === "go_owner" && mockCookies.value !== undefined ? { value: mockCookies.value } : undefined,
    }),
}));
vi.mock("../lib/shareStore", () => mockShareStore);
vi.mock("../lib/reviewStore", () => mockReviewStore);

import { POST as decide } from "../app/api/admin/reviews/route";
import { POST as unlock } from "../app/api/admin/session/route";
import { ownerCookieValue } from "../lib/ownerAuth";

const KEY = "k".repeat(40);

function jsonRequest(url: string, body: unknown) {
    return new Request(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
}

beforeEach(() => {
    process.env.OWNER_KEY = KEY;
    mockCookies.value = undefined;
    mockShareStore.findShareRow.mockReset();
    mockReviewStore.saveReviewDecision.mockReset().mockResolvedValue(undefined);
});

afterEach(() => {
    delete process.env.OWNER_KEY;
});

describe("POST /api/admin/session", () => {
    it("sets the owner cookie for the right key", async () => {
        const response = await unlock(jsonRequest("http://localhost/api/admin/session", { key: KEY }));

        expect(response.status).toBe(200);
        const cookie = response.headers.get("set-cookie") ?? "";
        expect(cookie).toContain(`go_owner=${ownerCookieValue()}`);
        expect(cookie).toMatch(/HttpOnly/i);
        expect(cookie).toMatch(/SameSite=strict/i);
    });

    it("refuses a wrong key without setting a cookie", async () => {
        const response = await unlock(jsonRequest("http://localhost/api/admin/session", { key: "wrong" }));

        expect(response.status).toBe(401);
        expect(response.headers.get("set-cookie")).toBeNull();
    });

    it("doesn't exist when no owner key is set", async () => {
        delete process.env.OWNER_KEY;

        const response = await unlock(jsonRequest("http://localhost/api/admin/session", { key: "" }));

        expect(response.status).toBe(404);
    });
});

describe("POST /api/admin/reviews", () => {
    const url = "http://localhost/api/admin/reviews";

    it("refuses anyone without the owner cookie", async () => {
        const response = await decide(jsonRequest(url, { slug: "a1b2c3d4", decision: "approved" }));

        expect(response.status).toBe(401);
        expect(mockReviewStore.saveReviewDecision).not.toHaveBeenCalled();
    });

    it("saves the owner's decision with the game id", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce({
            slug: "a1b2c3d4",
            source_kind: "game",
            source_record_id: "game-1",
        });

        const response = await decide(jsonRequest(url, { slug: "a1b2c3d4", decision: "approved" }));

        expect(response.status).toBe(200);
        expect(mockReviewStore.saveReviewDecision).toHaveBeenCalledWith({
            slug: "a1b2c3d4",
            status: "approved",
            source_record_id: "game-1",
        });
    });

    it("rejects an unknown decision or a share that isn't a game", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;

        expect((await decide(jsonRequest(url, { slug: "a1b2c3d4", decision: "maybe" }))).status).toBe(400);

        mockShareStore.findShareRow.mockResolvedValueOnce({ slug: "d1", source_kind: "draft" });
        expect((await decide(jsonRequest(url, { slug: "d1", decision: "declined" }))).status).toBe(404);
        expect(mockReviewStore.saveReviewDecision).not.toHaveBeenCalled();
    });
});
