import { createHash, createHmac, timingSafeEqual } from "node:crypto";

// The admin page belongs to the site owner, who unlocks it once per device with OWNER_KEY (a long random secret
// kept in Vercel and the owner's password manager). The device then keeps a cookie holding a value derived from
// the key, never the key itself. Without OWNER_KEY set, the admin page and its API are off.
export const OWNER_COOKIE_NAME = "go_owner";
export const OWNER_COOKIE_MAX_AGE_SECONDS = 60 * 60 * 24 * 365;

function getOwnerKey() {
    const key = process.env.OWNER_KEY;

    return key && key.length >= 32 ? key : null;
}

export function isOwnerAccessConfigured() {
    return getOwnerKey() !== null;
}

function sameText(a: string, b: string) {
    // Compare fixed-length digests so the comparison takes the same time whatever the input.
    const digestA = createHash("sha256").update(a).digest();
    const digestB = createHash("sha256").update(b).digest();

    return timingSafeEqual(digestA, digestB);
}

export function isOwnerKey(input: unknown) {
    const key = getOwnerKey();

    return key !== null && typeof input === "string" && sameText(input, key);
}

export function ownerCookieValue() {
    const key = getOwnerKey();

    if (key === null) {
        return null;
    }

    return createHmac("sha256", key).update("go-recorder owner session v1").digest("hex");
}

export function isOwnerCookie(value: string | undefined) {
    const expected = ownerCookieValue();

    return expected !== null && typeof value === "string" && sameText(value, expected);
}

type CookieReader = {
    get(name: string): { value: string } | undefined;
};

export function isOwner(cookies: CookieReader) {
    return isOwnerCookie(cookies.get(OWNER_COOKIE_NAME)?.value);
}
