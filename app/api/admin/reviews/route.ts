export const runtime = "nodejs";

import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { t } from "../../../../lib/i18n";
import { isOwner, isOwnerAccessConfigured } from "../../../../lib/ownerAuth";
import { isReviewRunning, monthSpend } from "../../../../lib/reviewBudget";
import { startReviewJob } from "../../../../lib/reviewJob";
import { MIN_REVIEW_MOVES } from "../../../../lib/reviewQueue";
import {
    getReviewsPaused,
    isReviewDecisionStatus,
    listReviewDecisions,
    saveReviewApproval,
} from "../../../../lib/reviewStore";
import { exportSgf } from "../../../../lib/sgf";
import { findShareRow } from "../../../../lib/shareStore";

// Approves a review of a shared game and starts the review job, unless reviews are paused or the month's cap is reached.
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

    if (typeof slug !== "string" || !isReviewDecisionStatus(body?.decision)) {
        return NextResponse.json({ error: "Invalid decision" }, { status: 400 });
    }

    try {
        const [share, decisions, paused] = await Promise.all([
            findShareRow(slug),
            listReviewDecisions(),
            getReviewsPaused(),
        ]);

        if (!share || share.source_kind !== "game") {
            return NextResponse.json({ error: "Share not found" }, { status: 404 });
        }

        if (share.game_state.moves.length < MIN_REVIEW_MOVES) {
            return NextResponse.json({ error: t("adminGameTooShort") }, { status: 400 });
        }

        if (paused) {
            return NextResponse.json({ error: t("adminReviewsPausedError") }, { status: 409 });
        }

        if (!monthSpend(decisions).canApprove) {
            return NextResponse.json({ error: t("adminCapReached") }, { status: 409 });
        }

        await saveReviewApproval({
            slug,
            source_record_id: share.source_record_id ?? null,
            sgf: exportSgf({
                boardSize: share.board_size,
                moves: share.game_state.moves,
                setupStones: share.game_state.setupStones,
                handicap: share.handicap,
                komi: share.komi ?? null,
                blackPlayerName: share.black_player_name,
                whitePlayerName: share.white_player_name,
            }),
        });

        // A running job picks up new approvals before it exits; only start one when none is running.
        const jobStarted = isReviewRunning(decisions) ? false : await startReviewJob();

        return NextResponse.json({ ok: true, jobStarted });
    } catch (error) {
        return NextResponse.json(
            { error: error instanceof Error ? error.message : "Approval failed" },
            { status: 500 }
        );
    }
}
