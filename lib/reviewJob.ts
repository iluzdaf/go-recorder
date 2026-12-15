import { getGoogleAccessToken } from "./firestore";

// Starts an execution of the Cloud Run review job, which runs every approved review and exits.
// REVIEW_JOB_NAME unset (local runs, E2E): nothing starts and the approval just waits.
export function isReviewJobConfigured() {
    return Boolean(process.env.REVIEW_JOB_NAME && process.env.GCP_PROJECT_ID);
}

export async function startReviewJob(fetchImpl: typeof fetch = fetch): Promise<boolean> {
    if (!isReviewJobConfigured()) {
        return false;
    }

    const project = process.env.GCP_PROJECT_ID;
    const region = process.env.REVIEW_JOB_REGION || "asia-southeast1";
    const job = process.env.REVIEW_JOB_NAME;
    const token = await getGoogleAccessToken();
    const response = await fetchImpl(
        `https://run.googleapis.com/v2/projects/${project}/locations/${region}/jobs/${job}:run`,
        {
            method: "POST",
            headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
            body: "{}",
        }
    );

    if (!response.ok) {
        throw new Error(`Couldn't start the review job (${response.status}): ${(await response.text()).slice(0, 300)}`);
    }

    return true;
}
