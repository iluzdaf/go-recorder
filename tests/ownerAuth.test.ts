import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
    OWNER_COOKIE_NAME,
    isOwner,
    isOwnerAccessConfigured,
    isOwnerKey,
    ownerCookieValue,
} from "../lib/ownerAuth";

const KEY = "k".repeat(40);

beforeEach(() => {
    process.env.OWNER_KEY = KEY;
});

afterEach(() => {
    delete process.env.OWNER_KEY;
});

describe("owner key", () => {
    it("is off without a key, or with one too short to be safe", () => {
        delete process.env.OWNER_KEY;
        expect(isOwnerAccessConfigured()).toBe(false);
        expect(isOwnerKey("")).toBe(false);
        expect(ownerCookieValue()).toBeNull();

        process.env.OWNER_KEY = "short";
        expect(isOwnerAccessConfigured()).toBe(false);
        expect(isOwnerKey("short")).toBe(false);
    });

    it("accepts only the exact key", () => {
        expect(isOwnerKey(KEY)).toBe(true);
        expect(isOwnerKey(`${KEY} `)).toBe(false);
        expect(isOwnerKey(undefined)).toBe(false);
    });

    it("keeps a value derived from the key in the cookie, never the key", () => {
        const value = ownerCookieValue();

        expect(value).toMatch(/^[0-9a-f]{64}$/);
        expect(value).not.toContain(KEY);
    });

    it("recognises the owner's cookie and stops recognising it when the key changes", () => {
        const cookies = { get: (name: string) => (name === OWNER_COOKIE_NAME ? { value: ownerCookieValue() ?? "" } : undefined) };
        const value = ownerCookieValue() ?? "";

        expect(isOwner(cookies)).toBe(true);
        expect(isOwner({ get: () => ({ value: "nope" }) })).toBe(false);
        expect(isOwner({ get: () => undefined })).toBe(false);

        process.env.OWNER_KEY = "z".repeat(40);
        expect(isOwner({ get: () => ({ value }) })).toBe(false);
    });
});
