export const runtime = "nodejs";

import { NextResponse } from "next/server";

import {
    OWNER_COOKIE_MAX_AGE_SECONDS,
    OWNER_COOKIE_NAME,
    isOwnerAccessConfigured,
    isOwnerKey,
    ownerCookieValue,
} from "../../../../lib/ownerAuth";
import { t } from "../../../../lib/i18n";

// Unlocks the admin page on this device when the owner key is right.
export async function POST(request: Request) {
    if (!isOwnerAccessConfigured()) {
        return NextResponse.json({ error: "Not found" }, { status: 404 });
    }

    const body = (await request.json().catch(() => null)) as { key?: unknown } | null;

    if (!isOwnerKey(body?.key)) {
        return NextResponse.json({ error: t("adminWrongKey") }, { status: 401 });
    }

    const response = NextResponse.json({ ok: true });
    response.cookies.set(OWNER_COOKIE_NAME, ownerCookieValue() ?? "", {
        httpOnly: true,
        secure: process.env.NODE_ENV === "production",
        sameSite: "strict",
        path: "/",
        maxAge: OWNER_COOKIE_MAX_AGE_SECONDS,
    });

    return response;
}
