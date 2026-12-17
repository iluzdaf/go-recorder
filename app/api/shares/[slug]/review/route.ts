export const runtime = "nodejs";

import { NextResponse } from "next/server";

import { findPublicReview } from "../../../../../lib/reviewStore";

type RouteContext = {
    params: Promise<{ slug: string }>;
};

// A shared game's review, as far as it has got: the latest run, or the one ?run= names. 404 when the game has no
// approved review.
export async function GET(request: Request, context: RouteContext) {
    const { slug } = await context.params;
    const run = new URL(request.url).searchParams.get("run");

    try {
        const review = await findPublicReview(slug, run);

        if (!review) {
            return NextResponse.json({ error: "No review" }, { status: 404 });
        }

        return NextResponse.json(review, {
            headers: { "Cache-Control": "no-store" },
        });
    } catch (error) {
        return NextResponse.json(
            { error: error instanceof Error ? error.message : "Review lookup failed" },
            { status: 500 }
        );
    }
}
