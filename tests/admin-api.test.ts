import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mockCookies = vi.hoisted(() => ({ value: undefined as string | undefined }));
const mockShareStore = vi.hoisted(() => ({ findShareRow: vi.fn() }));
const mockReviewStore = vi.hoisted(() => ({
    saveReviewApproval: vi.fn(),
    listReviewDecisions: vi.fn(),
    getReviewsPaused: vi.fn(),
    setReviewsPaused: vi.fn(),
    isReviewDecisionStatus: (value: unknown) => value === "approved",
}));
const mockReviewJob = vi.hoisted(() => ({ startReviewJob: vi.fn() }));

vi.mock("next/headers", () => ({
    cookies: async () => ({
        get: (name: string) =>
            name === "go_owner" && mockCookies.value !== undefined ? { value: mockCookies.value } : undefined,
    }),
}));
vi.mock("../lib/shareStore", () => mockShareStore);
vi.mock("../lib/reviewStore", () => mockReviewStore);
vi.mock("../lib/reviewJob", () => mockReviewJob);

import { POST as decide } from "../app/api/admin/reviews/route";
import { POST as unlock } from "../app/api/admin/session/route";
import { POST as setPaused } from "../app/api/admin/settings/route";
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
    mockReviewStore.saveReviewApproval.mockReset().mockResolvedValue(undefined);
    mockReviewStore.listReviewDecisions.mockReset().mockResolvedValue([]);
    mockReviewStore.getReviewsPaused.mockReset().mockResolvedValue(false);
    mockReviewStore.setReviewsPaused.mockReset().mockResolvedValue(undefined);
    mockReviewJob.startReviewJob.mockReset().mockResolvedValue(true);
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

function fullGame(moves = 30) {
    return {
        slug: "a1b2c3d4",
        source_kind: "game",
        board_size: 19,
        game_state: {
            setupStones: [],
            moves: Array.from({ length: moves }, (_, index) => ({
                type: "play",
                x: index % 19,
                y: Math.floor(index / 19) * 2,
                color: index % 2 === 0 ? "B" : "W",
            })),
            currentPlayer: "B",
        },
        black_player_name: "Ann",
        white_player_name: "Ben",
        handicap: 0,
        komi: 6.5,
        source_record_id: "game-1",
        created_at: "2026-12-15T00:00:00.000Z",
    };
}

function runningReview(startedMinutesAgo: number) {
    const now = Date.now();
    return {
        slug: "other",
        run: "r1",
        latest: true,
        writer: null,
        version: null,
        status: "running",
        source_record_id: null,
        decided_at: new Date(now - 60 * 60 * 1000).toISOString(),
        started_at: new Date(now - startedMinutesAgo * 60 * 1000).toISOString(),
        finished_at: null,
        cost_usd: null,
    };
}

describe("POST /api/admin/reviews", () => {
    const url = "http://localhost/api/admin/reviews";
    const approve = () => decide(jsonRequest(url, { slug: "a1b2c3d4", decision: "approved" }));

    it("refuses anyone without the owner cookie", async () => {
        const response = await approve();

        expect(response.status).toBe(401);
        expect(mockReviewStore.saveReviewApproval).not.toHaveBeenCalled();
    });

    it("saves the approval with the game as SGF, then starts the review job", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame());

        const response = await approve();

        expect(response.status).toBe(200);
        expect(await response.json()).toEqual({ ok: true, jobStarted: true });
        const saved = mockReviewStore.saveReviewApproval.mock.calls[0]?.[0];
        expect(saved).toMatchObject({ slug: "a1b2c3d4", source_record_id: "game-1" });
        expect(saved.sgf).toMatch(/^\(;GM\[1\]FF\[4\]/);
        expect(saved.sgf).toContain("PB[Ann]");
        expect(saved.sgf).toContain("KM[6.5]");
        expect(saved.sgf.match(/;[BW]\[/g)).toHaveLength(30);
        expect(mockReviewJob.startReviewJob).toHaveBeenCalledOnce();
    });

    it("leaves a new approval to a review job that is already running", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame());
        mockReviewStore.listReviewDecisions.mockResolvedValueOnce([runningReview(5)]);

        const response = await approve();

        expect(await response.json()).toEqual({ ok: true, jobStarted: false });
        expect(mockReviewStore.saveReviewApproval).toHaveBeenCalledOnce();
        expect(mockReviewJob.startReviewJob).not.toHaveBeenCalled();
    });

    it("starts a job when the only running review has gone stale", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame());
        mockReviewStore.listReviewDecisions.mockResolvedValueOnce([runningReview(60)]);

        await approve();

        expect(mockReviewJob.startReviewJob).toHaveBeenCalledOnce();
    });

    it("starts a new run of a game reviewed before, and refuses while its last run is still waiting or running", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        const earlier = { ...runningReview(5), slug: "a1b2c3d4", status: "done", latest: true };
        mockShareStore.findShareRow.mockResolvedValue(fullGame());
        mockReviewStore.listReviewDecisions.mockResolvedValueOnce([earlier]);
        expect((await approve()).status).toBe(200);
        expect(mockReviewStore.saveReviewApproval).toHaveBeenCalledOnce();

        mockReviewStore.listReviewDecisions.mockResolvedValueOnce([{ ...earlier, status: "approved" }]);
        expect((await approve()).status).toBe(409);
        // an older run that is waiting doesn't count, only the latest
        mockReviewStore.listReviewDecisions.mockResolvedValueOnce([{ ...earlier, status: "approved", latest: false }]);
        expect((await approve()).status).toBe(200);
        expect(mockReviewStore.saveReviewApproval).toHaveBeenCalledTimes(2);
    });

    it("refuses when the store finds the review busy after all", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame());
        const busy = Object.assign(new Error("busy"), { name: "ReviewBusyError" });
        mockReviewStore.saveReviewApproval.mockRejectedValueOnce(busy);

        expect((await approve()).status).toBe(409);
        expect(mockReviewJob.startReviewJob).not.toHaveBeenCalled();
    });

    it("refuses while reviews are paused", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame());
        mockReviewStore.getReviewsPaused.mockResolvedValueOnce(true);

        expect((await approve()).status).toBe(409);
        expect(mockReviewStore.saveReviewApproval).not.toHaveBeenCalled();
        expect(mockReviewJob.startReviewJob).not.toHaveBeenCalled();
    });

    it("refuses once the month's cap is reached", async () => {
        process.env.REVIEW_MONTHLY_CAP_USD = "0.5";
        process.env.REVIEW_ESTIMATED_COST_USD = "0.25";
        mockCookies.value = ownerCookieValue() ?? undefined;
        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame());
        mockReviewStore.listReviewDecisions.mockResolvedValueOnce([
            { ...runningReview(1), status: "done", cost_usd: 0.3, decided_at: new Date().toISOString() },
        ]);

        try {
            expect((await approve()).status).toBe(409);
            expect(mockReviewStore.saveReviewApproval).not.toHaveBeenCalled();
        } finally {
            delete process.env.REVIEW_MONTHLY_CAP_USD;
            delete process.env.REVIEW_ESTIMATED_COST_USD;
        }
    });

    it("rejects anything but an approval, short games and shares that aren't games", async () => {
        mockCookies.value = ownerCookieValue() ?? undefined;

        expect((await decide(jsonRequest(url, { slug: "a1b2c3d4", decision: "declined" }))).status).toBe(400);

        mockShareStore.findShareRow.mockResolvedValueOnce(fullGame(29));
        expect((await approve()).status).toBe(400);

        mockShareStore.findShareRow.mockResolvedValueOnce({ slug: "d1", source_kind: "draft" });
        expect((await decide(jsonRequest(url, { slug: "d1", decision: "approved" }))).status).toBe(404);
        expect(mockReviewStore.saveReviewApproval).not.toHaveBeenCalled();
    });
});

describe("POST /api/admin/settings", () => {
    const url = "http://localhost/api/admin/settings";

    it("lets only the owner pause and resume reviews", async () => {
        expect((await setPaused(jsonRequest(url, { paused: true }))).status).toBe(401);

        mockCookies.value = ownerCookieValue() ?? undefined;
        expect((await setPaused(jsonRequest(url, { paused: "yes" }))).status).toBe(400);
        expect((await setPaused(jsonRequest(url, { paused: true }))).status).toBe(200);
        expect(mockReviewStore.setReviewsPaused).toHaveBeenCalledWith(true);
    });
});
