export const runtime = "nodejs";

import { NextResponse } from "next/server";

import { findShareRow, listVariationShareRows } from "../../../../../lib/shareStore";
import { findPublicReview } from "../../../../../lib/reviewStore";
import { ensureReviewLineShares } from "../../../../../lib/reviewLineShares";
import { earlierReviewLinesOf, reviewLineLinksOf, sharedVariationsOf } from "../../../../../lib/sharedVariations";

type RouteContext = {
    params: Promise<{ slug: string }>;
};

// The variations people shared from this game (each one's slug, the move it branches after, and its own moves), and
// links to the review's lines, which are saved as variations of the game the first time this is asked after a review
// finishes, and the lines of the review's earlier runs.
export async function GET(_request: Request, context: RouteContext) {
    const { slug } = await context.params;

    try {
        const parent = await findShareRow(slug);
        if (!parent) {
            return NextResponse.json({ error: "Not found" }, { status: 404 });
        }

        await ensureReviewLineShares(parent, await findPublicReview(slug));
        const rows = await listVariationShareRows(slug);
        return NextResponse.json(
            {
                variations: sharedVariationsOf(parent, rows),
                reviewLines: reviewLineLinksOf(rows),
                earlierReviewLines: earlierReviewLinesOf(parent, rows),
            },
            { headers: { "Cache-Control": "no-store" } }
        );
    } catch (error) {
        return NextResponse.json(
            { error: error instanceof Error ? error.message : "Variation lookup failed" },
            { status: 500 }
        );
    }
}
