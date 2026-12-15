// Reads the review parts the job writes (services/review/goreport/review_parts.py) into the few things the share
// page shows. The parts are plain JSON from another service, so every field is checked before it is used.
import type { PublicReview, ReviewSide } from "./reviewStore";

export type ReviewMomentView = {
    moveNumber: number;
    title: string | null;
    played: string | null;
    better: string | null;
    pointLoss: number | null;
    note: string | null;
};

export type ReviewSideView = {
    side: ReviewSide;
    playerName: string | null;
    rank: string | null;
    accuracy: { game: number | null; opening: number | null; middlegame: number | null; endgame: number | null } | null;
    labels: Record<string, number> | null;
    winChance: number[];
    turningPoint: number | null;
    moments: ReviewMomentView[];
    summary: string | null;
    habits: string[];
    wentWell: string[];
};

type Json = Record<string, unknown>;

function asObject(value: unknown): Json | null {
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Json) : null;
}

function asNumber(value: unknown): number | null {
    return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asString(value: unknown): string | null {
    return typeof value === "string" && value.length > 0 ? value : null;
}

function asArray(value: unknown): unknown[] {
    return Array.isArray(value) ? value : [];
}

// Key moments say why they were picked instead of carrying a title.
export const WHY_TITLES: Record<string, string> = {
    turning_point: "The turning point",
    biggest_swing: "The biggest swing",
    biggest_opening: "The costliest opening move",
    biggest_middlegame: "The costliest middle-game move",
    biggest_endgame: "The costliest endgame move",
};

function moment(value: unknown): ReviewMomentView | null {
    const m = asObject(value);
    const moveNumber = asNumber(m?.move_number);

    if (!m || moveNumber === null) return null;

    return {
        moveNumber,
        title: asString(m.title) ?? WHY_TITLES[asString(m.why) ?? ""] ?? null,
        played: asString(m.played),
        better: asString(m.better),
        pointLoss: asNumber(m.point_loss),
        note: asString(asObject(m.note)?.text),
    };
}

function summaryText(value: unknown): string | null {
    if (typeof value === "string") return asString(value);

    // Older summaries keep the paragraph in a field of their own.
    const text = asObject(value);
    return asString(text?.text) ?? asString(text?.summary);
}

export function readReviewSide(review: PublicReview, side: ReviewSide): ReviewSideView | null {
    const parts = review.parts[side];
    if (!parts) return null;

    const overview = asObject(parts.overview);
    const summary = asObject(parts.summary);
    const player = asObject(asObject(overview?.players)?.[side]);
    const mine = asObject(asObject(overview?.sides)?.[side]);
    const accuracy = asObject(mine?.accuracy);
    const labels = asObject(mine?.labels);

    const moments = [parts.groups, parts.sente, parts.moments]
        .flatMap((part) => asArray(asObject(part)?.moments))
        .map(moment)
        .filter((m): m is ReviewMomentView => m !== null)
        .sort((a, b) => a.moveNumber - b.moveNumber);

    return {
        side,
        playerName: asString(player?.name),
        rank: asString(player?.rank_label) ?? asString(player?.rank),
        accuracy: accuracy
            ? {
                  game: asNumber(accuracy.game),
                  opening: asNumber(accuracy.opening),
                  middlegame: asNumber(accuracy.middlegame),
                  endgame: asNumber(accuracy.endgame),
              }
            : null,
        labels: labels
            ? Object.fromEntries(
                  Object.entries(labels).filter((entry): entry is [string, number] => asNumber(entry[1]) !== null)
              )
            : null,
        winChance: asArray(overview?.win_chance)
            .map((point) => asNumber(asObject(point)?.you))
            .filter((n): n is number => n !== null),
        turningPoint: asNumber(asObject(overview?.turning_point)?.move_number),
        moments,
        summary: summaryText(summary?.text),
        habits: asArray(summary?.habits)
            .map((h) => asString(asObject(h)?.habit))
            .filter((h): h is string => h !== null),
        wentWell: asArray(summary?.went_well)
            .map(asString)
            .filter((w): w is string => w !== null),
    };
}

const PART_NAMES = ["overview", "moments", "groups", "sente", "summary"] as const;

// How many of the review's parts (five per player) have been written so far.
export function reviewProgress(review: PublicReview) {
    const total = PART_NAMES.length * 2;
    const ready = (["B", "W"] as const).reduce(
        (count, side) => count + PART_NAMES.filter((name) => review.parts[side]?.[name] !== undefined).length,
        0
    );
    return { ready, total };
}

export function isReviewInProgress(review: PublicReview | null) {
    return review?.status === "approved" || review?.status === "running";
}
