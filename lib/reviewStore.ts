import { FieldValue, Timestamp } from "@google-cloud/firestore";

import { getFirestore } from "./firestore";

// Reviews, one document per share slug in "reviews", and every run of each review.
//
// The owner approves a shared game on /admin: that saves the game's SGF with status "approved" and starts the
// review job (services/review/app/job.py). The job marks it "running", uploads each review part as soon as it is
// written (parts.<B|W>.<part>, JSON text), then marks it "done" or "failed" with its run time, estimated cost and
// what made it (the note writer and each step's code and settings).
// There is no decline: a game the owner doesn't approve stays in the queue and slides down as newer games arrive.
//
// Each approval, the first or a "Review again", is a new run, and earlier runs are kept:
// - reviews/<slug> holds the game (sgf), latest_run, a short summary of every run under runs.<run> (status, times,
//   cost, writer), and status, which is the latest run's (the job looks for "approved" there).
// - reviews/<slug>/runs/<run> holds that run's parts, error and made_by.
// - A review approved before runs existed has no latest_run: its one run is the review document itself
//   (LEGACY_RUN). A "Review again" copies it to runs/legacy first, so nothing is lost.
export const REVIEWS_COLLECTION = "reviews";
export const REVIEW_SETTINGS = { collection: "review_settings", doc: "main" } as const;
/** Written by the review job each time it starts: what it would make a review with now. */
export const REVIEW_PIPELINE = { collection: "review_settings", doc: "pipeline" } as const;

export type ReviewStatus = "approved" | "running" | "done" | "failed";
export type ReviewSide = "B" | "W";
export const REVIEW_PARTS = ["overview", "moments", "groups", "sente", "summary"] as const;
export type ReviewPartName = (typeof REVIEW_PARTS)[number];

/** The run a review approved before runs existed is read as. */
export const LEGACY_RUN = "legacy";
export const RUNS_COLLECTION = "runs";

/** A run's id: when it was approved, so ids sort by time. */
export function runIdFor(decidedAt: Date) {
    return decidedAt.toISOString().replace(/[-:.]/g, "");
}

/** One run of a review: what the queue, the monthly spend and the recent list are worked out from. */
export type ReviewDecision = {
    slug: string;
    run: string;
    /** Whether this is the review's latest run. */
    latest: boolean;
    writer: string | null;
    /** A hash of the writer and every step's code and settings when the run was made; null before it was recorded. */
    version: string | null;
    status: ReviewStatus;
    source_record_id: string | null;
    decided_at: string;
    started_at: string | null;
    finished_at: string | null;
    cost_usd: number | null;
};

export type PublicReviewRun = {
    id: string;
    status: ReviewStatus;
    decidedAt: string;
    finishedAt: string | null;
    /** The note writer, such as "qwen3:8b via Ollama"; null for a run that didn't record it. */
    writer: string | null;
};

export type PublicReview = {
    /** The run shown. */
    run: string;
    /** Every run of the review, newest first. */
    runs: PublicReviewRun[];
    status: ReviewStatus;
    startedAt: string | null;
    finishedAt: string | null;
    parts: Partial<Record<ReviewSide, Partial<Record<ReviewPartName, unknown>>>>;
};

type StoredParts = Partial<Record<ReviewSide, Partial<Record<string, string>>>>;

type StoredRunSummary = {
    status: ReviewStatus;
    decided_at: Timestamp;
    started_at?: Timestamp | null;
    finished_at?: Timestamp | null;
    cost_usd?: number | null;
    writer?: string | null;
    version?: string | null;
};

type StoredRun = StoredRunSummary & {
    slug: string;
    source_record_id: string | null;
    error?: string | null;
    run_seconds?: number | null;
    parts?: StoredParts;
    made_by?: unknown;
};

type StoredReview = {
    slug: string;
    status: ReviewStatus;
    source_record_id: string | null;
    sgf?: string;
    decided_at: Timestamp;
    latest_run?: string | null;
    runs?: Record<string, StoredRunSummary>;
    // a review from before runs existed keeps its one run here
    started_at?: Timestamp | null;
    finished_at?: Timestamp | null;
    cost_usd?: number | null;
    error?: string | null;
    run_seconds?: number | null;
    writer?: string | null;
    made_by?: unknown;
    parts?: StoredParts;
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
    "writer",
    "version",
    "latest_run",
    "runs",
] as const;

function iso(value: Timestamp | null | undefined) {
    return value ? value.toDate().toISOString() : null;
}

export function isReviewDecisionStatus(value: unknown): value is "approved" {
    return value === "approved";
}

/** A review that already has a run waiting or running can't start another. */
export class ReviewBusyError extends Error {
    override name = "ReviewBusyError";
}

function isBusy(status: ReviewStatus | undefined) {
    return status === "approved" || status === "running";
}

function summaryOf(run: Partial<StoredRunSummary>): StoredRunSummary {
    return {
        status: run.status ?? "approved",
        decided_at: run.decided_at ?? Timestamp.fromDate(new Date(0)),
        started_at: run.started_at ?? null,
        finished_at: run.finished_at ?? null,
        cost_usd: run.cost_usd ?? null,
        writer: run.writer ?? null,
        version: run.version ?? null,
    };
}

/** What a new approval writes: the review document, the new run's document and, for a review from before runs
 * existed, its one run copied to runs/legacy so a rerun doesn't wipe it. */
export function approvalWrites(
    approval: { slug: string; source_record_id: string | null; sgf: string },
    current: Partial<StoredReview> | null,
    decidedAt: Date
): { review: StoredReview; run: [string, StoredRun]; legacy: StoredRun | null } {
    const decided = Timestamp.fromDate(decidedAt);
    const id = runIdFor(decidedAt);
    const runs: Record<string, StoredRunSummary> = { ...(current?.runs ?? {}) };
    let legacy: StoredRun | null = null;

    if (current && !current.latest_run && current.status) {
        legacy = {
            ...summaryOf(current),
            slug: approval.slug,
            source_record_id: current.source_record_id ?? approval.source_record_id,
            error: current.error ?? null,
            run_seconds: current.run_seconds ?? null,
            parts: current.parts ?? {},
            made_by: current.made_by ?? null,
        };
        runs[LEGACY_RUN] = summaryOf(current);
    }
    runs[id] = { status: "approved", decided_at: decided };

    return {
        review: {
            ...approval,
            status: "approved",
            decided_at: decided,
            latest_run: id,
            runs,
            ...(current?.lines_run ? { lines_run: current.lines_run } : {}),
        },
        run: [
            id,
            {
                slug: approval.slug,
                source_record_id: approval.source_record_id,
                status: "approved",
                decided_at: decided,
                started_at: null,
                finished_at: null,
                cost_usd: null,
                writer: null,
                error: null,
                parts: {},
            },
        ],
        legacy,
    };
}

// Saves an approval as a new run of the game's review; earlier runs stay. Throws ReviewBusyError when the review
// already has a run waiting or running.
export async function saveReviewApproval(
    approval: { slug: string; source_record_id: string | null; sgf: string },
    decidedAt = new Date()
) {
    const db = getFirestore();
    const ref = db.collection(REVIEWS_COLLECTION).doc(approval.slug);

    await db.runTransaction(async (tx) => {
        const snapshot = await tx.get(ref);
        const current = snapshot.exists ? (snapshot.data() as Partial<StoredReview>) : null;
        if (isBusy(current?.status)) {
            throw new ReviewBusyError("This game's review is already waiting or running.");
        }

        const { review, run, legacy } = approvalWrites(approval, current, decidedAt);
        if (legacy) tx.set(ref.collection(RUNS_COLLECTION).doc(LEGACY_RUN), legacy);
        tx.set(ref.collection(RUNS_COLLECTION).doc(run[0]), run[1]);
        tx.set(ref, review);
    });
}

function runSummaries(doc: Partial<StoredReview>): [string, StoredRunSummary][] {
    if (doc.latest_run && doc.runs) {
        return Object.entries(doc.runs).map(([id, run]) => [id, summaryOf(run)] as [string, StoredRunSummary]);
    }
    return [[LEGACY_RUN, summaryOf(doc)]];
}

function latestRunOf(doc: Partial<StoredReview>) {
    return doc.latest_run && doc.runs?.[doc.latest_run] ? doc.latest_run : LEGACY_RUN;
}

/** Every run of a review document, as decisions. */
export function storedToDecisions(doc: Partial<StoredReview>): ReviewDecision[] {
    const latest = latestRunOf(doc);

    return runSummaries(doc).map(([id, run]) => ({
        slug: doc.slug ?? "",
        run: id,
        latest: id === latest,
        writer: run.writer ?? null,
        version: run.version ?? null,
        status: run.status,
        source_record_id: doc.source_record_id ?? null,
        decided_at: iso(run.decided_at) ?? new Date(0).toISOString(),
        started_at: iso(run.started_at),
        finished_at: iso(run.finished_at),
        cost_usd: run.cost_usd ?? null,
    }));
}

// Every run of every review, with its status and cost, without the SGF and parts.
export async function listReviewDecisions(): Promise<ReviewDecision[]> {
    const snapshot = await getFirestore()
        .collection(REVIEWS_COLLECTION)
        .select(...DECISION_FIELDS)
        .get();

    return snapshot.docs.flatMap((doc) => storedToDecisions(doc.data() as Partial<StoredReview>));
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

/** Every run of a review, newest first, as the share page lists them. */
export function publicRuns(doc: Partial<StoredReview>): PublicReviewRun[] {
    return runSummaries(doc)
        .map(([id, run]) => ({
            id,
            status: run.status,
            decidedAt: iso(run.decided_at) ?? new Date(0).toISOString(),
            finishedAt: iso(run.finished_at),
            writer: run.writer ?? null,
        }))
        .sort((a, b) => (a.decidedAt < b.decidedAt ? 1 : a.decidedAt > b.decidedAt ? -1 : 0));
}

/** The run of a review to show: the one asked for when the review has it, else the latest. */
export function chooseRun(doc: Partial<StoredReview>, wanted?: string | null) {
    return wanted && runSummaries(doc).some(([id]) => id === wanted) ? wanted : latestRunOf(doc);
}

// What the share page shows of one run: status and parts, never the SGF, cost or error text.
export function storedToPublicReview(
    doc: Partial<StoredReview>,
    runId: string,
    run: Partial<StoredRun>
): PublicReview {
    return {
        run: runId,
        runs: publicRuns(doc),
        status: run.status ?? "approved",
        startedAt: iso(run.started_at),
        finishedAt: iso(run.finished_at),
        parts: parseParts(run.parts),
    };
}

const SLUG_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;
const RUN_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

// A shared game's review, as the run asked for (the latest when none is, or it isn't one of the review's runs).
export async function findPublicReview(slug: string, wantedRun?: string | null): Promise<PublicReview | null> {
    if (!SLUG_PATTERN.test(slug)) {
        return null;
    }

    const ref = getFirestore().collection(REVIEWS_COLLECTION).doc(slug);
    const snapshot = await ref.get();
    if (!snapshot.exists) return null;

    const doc = snapshot.data() as StoredReview;
    const runId = chooseRun(doc, wantedRun && RUN_PATTERN.test(wantedRun) ? wantedRun : null);
    if (!doc.latest_run) {
        return storedToPublicReview(doc, runId, doc);
    }

    const runSnapshot = await ref.collection(RUNS_COLLECTION).doc(runId).get();
    const run = runSnapshot.exists ? (runSnapshot.data() as StoredRun) : { ...doc.runs?.[runId] };
    return storedToPublicReview(doc, runId, run);
}

export type PipelineVersion = { version: string; writer: string | null };

/** The review job's current version, or null until the job has run once since it started recording it. */
export async function getPipelineVersion(): Promise<PipelineVersion | null> {
    const snapshot = await getFirestore().collection(REVIEW_PIPELINE.collection).doc(REVIEW_PIPELINE.doc).get();
    const version = snapshot.exists ? snapshot.get("version") : null;
    if (typeof version !== "string") return null;
    const writer = snapshot.get("writer");
    return { version, writer: typeof writer === "string" ? writer : null };
}

/** Whether a review's latest run was made by an older version than the job's current one, so a rerun would change
 * it. Only a run that has ended counts; a run with no recorded version predates versions and counts as older. */
export function isOutdated(decision: ReviewDecision, current: PipelineVersion | null) {
    return (
        current !== null &&
        decision.latest &&
        (decision.status === "done" || decision.status === "failed") &&
        decision.version !== current.version
    );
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
