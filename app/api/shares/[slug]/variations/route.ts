export const runtime = "nodejs";

import { NextResponse } from "next/server";

import { findShareRow, listVariationShareRows } from "../../../../../lib/shareStore";
import { sharedVariationsOf } from "../../../../../lib/sharedVariations";

type RouteContext = {
    params: Promise<{ slug: string }>;
};

// The variations people shared from this game: each one's slug, the move it branches after, and its own moves.
export async function GET(_request: Request, context: RouteContext) {
    const { slug } = await context.params;

    try {
        const parent = await findShareRow(slug);
        if (!parent) {
            return NextResponse.json({ error: "Not found" }, { status: 404 });
        }

        const variations = sharedVariationsOf(parent, await listVariationShareRows(slug));
        return NextResponse.json({ variations }, { headers: { "Cache-Control": "no-store" } });
    } catch (error) {
        return NextResponse.json(
            { error: error instanceof Error ? error.message : "Variation lookup failed" },
            { status: 500 }
        );
    }
}
