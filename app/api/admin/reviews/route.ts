export const runtime = "nodejs";

import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { isOwner, isOwnerAccessConfigured } from "../../../../lib/ownerAuth";
import { isReviewDecisionStatus, saveReviewDecision } from "../../../../lib/reviewStore";
import { findShareRow } from "../../../../lib/shareStore";

// Records the owner's Approve or Decline for a shared game.
export async function POST(request: Request) {
    if (!isOwnerAccessConfigured()) {
        return NextResponse.json({ error: "Not found" }, { status: 404 });
    }

    if (!isOwner(await cookies())) {
        return NextResponse.json({ error: "Not allowed" }, { status: 401 });
    }

    const body = (await request.json().catch(() => null)) as
        | { slug?: unknown; decision?: unknown }
        | null;
    const slug = body?.slug;
    const decision = body?.decision;

    if (typeof slug !== "string" || !isReviewDecisionStatus(decision)) {
        return NextResponse.json({ error: "Invalid decision" }, { status: 400 });
    }

    try {
        const share = await findShareRow(slug);

        if (!share || share.source_kind !== "game") {
            return NextResponse.json({ error: "Share not found" }, { status: 404 });
        }

        await saveReviewDecision({
            slug,
            status: decision,
            source_record_id: share.source_record_id ?? null,
        });
    } catch (error) {
        return NextResponse.json(
            { error: error instanceof Error ? error.message : "Decision save failed" },
            { status: 500 }
        );
    }

    return NextResponse.json({ ok: true });
}
