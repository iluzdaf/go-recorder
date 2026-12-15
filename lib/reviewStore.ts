import { FieldValue, Timestamp } from "@google-cloud/firestore";

import { getFirestore } from "./firestore";

// Reviews, one document per share slug in "reviews".
//
// The owner approves a shared game on /admin: that saves the game's SGF with status "approved" and starts the
// review job (services/review/app/job.py). The job marks it "running", uploads each review part as soon as it is
// written (parts.<B|W>.<part>, JSON text), then marks it "done" or "failed" with its run time and estimated cost.
// There is no decline: a game the owner doesn't approve stays in the queue and slides down as newer games arrive.
export const REVIEWS_COLLECTION = "reviews";
export const REVIEW_SETTINGS = { collection: "review_settings", doc: "main" } as const;

export type ReviewStatus = "approved" | "running" | "done" | "failed";
export type ReviewSide = "B" | "W";
export const REVIEW_PARTS = ["overview", "moments", "groups", "sente", "summary"] as const;
export type ReviewPartName = (typeof REVIEW_PARTS)[number];

export type ReviewDecision = {
    slug: string;
    status: ReviewStatus;
    source_record_id: string | null;
    decided_at: string;
    started_at: string | null;
    finished_at: string | null;
    cost_usd: number | null;
};

export type PublicReview = {
    status: ReviewStatus;
    startedAt: string | null;
    finishedAt: string | null;
    parts: Partial<Record<ReviewSide, Partial<Record<ReviewPartName, unknown>>>>;
};

type StoredReview = {
    slug: string;
    status: ReviewStatus;
    source_record_id: string | null;
    sgf?: string;
    decided_at: Timestamp;
    started_at?: Timestamp | null;
    finished_at?: Timestamp | null;
    cost_usd?: number | null;
    error?: string | null;
    parts?: Partial<Record<ReviewSide, Partial<Record<string, string>>>>;
    /** The run (finished_at) whose lines have been saved as shared variations of the game. */
    lines_run?: string | null;
};

const DECISION_FIELDS = [
    "slug",
    "status",
    "source_record_id",
    "decided_at",
    "started_at",
    "finished_at",
    "cost_usd",
] as const;

function iso(value: Timestamp | null | undefined) {
    return value ? value.toDate().toISOString() : null;
}

export function isReviewDecisionStatus(value: unknown): value is "approved" {
    return value === "approved";
}

export async function saveReviewApproval(
    approval: { slug: string; source_record_id: string | null; sgf: string },
    decidedAt = new Date()
) {
    const document: StoredReview = {
        ...approval,
        status: "approved",
        decided_at: Timestamp.fromDate(decidedAt),
        started_at: null,
        finished_at: null,
        cost_usd: null,
        error: null,
        parts: {},
    };

    await getFirestore().collection(REVIEWS_COLLECTION).doc(approval.slug).set(document);
}

export function storedToDecision(doc: Partial<StoredReview>): ReviewDecision {
    return {
        slug: doc.slug ?? "",
        status: doc.status ?? "approved",
        source_record_id: doc.source_record_id ?? null,
        decided_at: iso(doc.decided_at) ?? new Date(0).toISOString(),
        started_at: iso(doc.started_at),
        finished_at: iso(doc.finished_at),
        cost_usd: doc.cost_usd ?? null,
    };
}

// Every review's status and cost, without the SGF and parts.
export async function listReviewDecisions(): Promise<ReviewDecision[]> {
    const snapshot = await getFirestore()
        .collection(REVIEWS_COLLECTION)
        .select(...DECISION_FIELDS)
        .get();

    return snapshot.docs.map((doc) => storedToDecision(doc.data() as Partial<StoredReview>));
}

function parseParts(parts: StoredReview["parts"]): PublicReview["parts"] {
    const out: PublicReview["parts"] = {};

    for (const side of ["B", "W"] as const) {
        const stored = parts?.[side];
        if (!stored) continue;

        const sideParts: Partial<Record<ReviewPartName, unknown>> = {};
        for (const name of REVIEW_PARTS) {
            const text = stored[name];
            if (typeof text !== "string") continue;
            try {
                sideParts[name] = JSON.parse(text);
            } catch {
                // a part that doesn't parse is left out rather than breaking the panel
            }
        }
        out[side] = sideParts;
    }

    return out;
}

// What the share page shows: status and parts, never the SGF, cost or error text.
export function storedToPublicReview(doc: Partial<StoredReview>): PublicReview {
    return {
        status: doc.status ?? "approved",
        startedAt: iso(doc.started_at),
        finishedAt: iso(doc.finished_at),
        parts: parseParts(doc.parts),
    };
}

const SLUG_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

export async function findPublicReview(slug: string): Promise<PublicReview | null> {
    if (!SLUG_PATTERN.test(slug)) {
        return null;
    }

    const snapshot = await getFirestore().collection(REVIEWS_COLLECTION).doc(slug).get();

    return snapshot.exists ? storedToPublicReview(snapshot.data() as StoredReview) : null;
}

export async function getReviewsPaused(): Promise<boolean> {
    const snapshot = await getFirestore()
        .collection(REVIEW_SETTINGS.collection)
        .doc(REVIEW_SETTINGS.doc)
        .get();

    return Boolean(snapshot.exists && snapshot.get("paused"));
}

export async function setReviewsPaused(paused: boolean) {
    await getFirestore()
        .collection(REVIEW_SETTINGS.collection)
        .doc(REVIEW_SETTINGS.doc)
        .set({ paused, updated_at: FieldValue.serverTimestamp() }, { merge: true });
}

// Which run's lines are saved as shared variations of the game (see lib/reviewLineShares.ts).
export async function getReviewLinesRun(slug: string): Promise<string | null> {
    if (!SLUG_PATTERN.test(slug)) return null;
    const snapshot = await getFirestore().collection(REVIEWS_COLLECTION).doc(slug).get();
    const value = snapshot.exists ? snapshot.get("lines_run") : null;
    return typeof value === "string" ? value : null;
}

export async function setReviewLinesRun(slug: string, run: string) {
    await getFirestore().collection(REVIEWS_COLLECTION).doc(slug).update({ lines_run: run });
}
