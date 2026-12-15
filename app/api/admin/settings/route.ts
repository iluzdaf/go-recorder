export const runtime = "nodejs";

import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { isOwner, isOwnerAccessConfigured } from "../../../../lib/ownerAuth";
import { setReviewsPaused } from "../../../../lib/reviewStore";

// The pause switch: while paused, nothing can be approved and the job stops before its next review.
export async function POST(request: Request) {
    if (!isOwnerAccessConfigured()) {
        return NextResponse.json({ error: "Not found" }, { status: 404 });
    }

    if (!isOwner(await cookies())) {
        return NextResponse.json({ error: "Not allowed" }, { status: 401 });
    }

    const body = (await request.json().catch(() => null)) as { paused?: unknown } | null;

    if (typeof body?.paused !== "boolean") {
        return NextResponse.json({ error: "Invalid setting" }, { status: 400 });
    }

    try {
        await setReviewsPaused(body.paused);
    } catch (error) {
        return NextResponse.json(
            { error: error instanceof Error ? error.message : "Setting save failed" },
            { status: 500 }
        );
    }

    return NextResponse.json({ ok: true, paused: body.paused });
}
