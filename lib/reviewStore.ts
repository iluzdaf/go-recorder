import { Timestamp } from "@google-cloud/firestore";

import { getFirestore } from "./firestore";

// The owner's decision on reviewing a shared game, one document per share slug in "reviews".
// Approving only records the decision for now; running the review comes later.
export const REVIEWS_COLLECTION = "reviews";

export type ReviewDecisionStatus = "approved" | "declined";

export type ReviewDecision = {
    slug: string;
    status: ReviewDecisionStatus;
    source_record_id: string | null;
    decided_at: string;
};

type ReviewDocument = Omit<ReviewDecision, "decided_at"> & {
    decided_at: Timestamp;
};

export function isReviewDecisionStatus(value: unknown): value is ReviewDecisionStatus {
    return value === "approved" || value === "declined";
}

export async function saveReviewDecision(
    decision: Omit<ReviewDecision, "decided_at">,
    decidedAt = new Date()
) {
    const document: ReviewDocument = {
        ...decision,
        decided_at: Timestamp.fromDate(decidedAt),
    };

    await getFirestore().collection(REVIEWS_COLLECTION).doc(decision.slug).set(document);
}

export async function listReviewDecisions(): Promise<ReviewDecision[]> {
    const snapshot = await getFirestore().collection(REVIEWS_COLLECTION).get();

    return snapshot.docs.map((doc) => {
        const { decided_at, ...rest } = doc.data() as ReviewDocument;

        return { ...rest, decided_at: decided_at.toDate().toISOString() };
    });
}
