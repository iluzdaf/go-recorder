export const runtime = "nodejs";

import { NextResponse } from "next/server";

import { findShareRow } from "../../../../lib/shareStore";

type RouteContext = {
    params: Promise<{
        slug: string;
    }>;
};

export async function GET(
    request: Request,
    context: RouteContext
) {
    const { slug } = await context.params;

    let row;
    try {
        row = await findShareRow(slug);
    } catch (error) {
        return NextResponse.json(
            {
                error:
                    error instanceof Error ? error.message : "Share lookup failed",
            },
            { status: 500 }
        );
    }

    if (!row) {
        return NextResponse.json(
            { error: "Share not found" },
            { status: 404 }
        );
    }

    // The local game id only links re-shares for the review queue; it isn't part of the public share.
    const publicRow: Partial<typeof row> = { ...row };
    delete publicRow.source_record_id;

    return NextResponse.json(publicRow);
}
