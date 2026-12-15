import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/firestore", () => ({
    getGoogleAccessToken: vi.fn().mockResolvedValue("token-123"),
}));

import { startReviewJob } from "../lib/reviewJob";

afterEach(() => {
    vi.unstubAllEnvs();
});

describe("startReviewJob", () => {
    it("does nothing where the job isn't set up", async () => {
        const fetchImpl = vi.fn();

        await expect(startReviewJob(fetchImpl)).resolves.toBe(false);
        expect(fetchImpl).not.toHaveBeenCalled();
    });

    it("runs the Cloud Run job with Google credentials", async () => {
        vi.stubEnv("GCP_PROJECT_ID", "my-project");
        vi.stubEnv("REVIEW_JOB_NAME", "go-review");
        const fetchImpl = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));

        await expect(startReviewJob(fetchImpl)).resolves.toBe(true);
        expect(fetchImpl).toHaveBeenCalledWith(
            "https://run.googleapis.com/v2/projects/my-project/locations/asia-southeast1/jobs/go-review:run",
            expect.objectContaining({
                method: "POST",
                headers: expect.objectContaining({ Authorization: "Bearer token-123" }),
            })
        );
    });

    it("reports Cloud Run's refusal", async () => {
        vi.stubEnv("GCP_PROJECT_ID", "my-project");
        vi.stubEnv("REVIEW_JOB_NAME", "go-review");
        const fetchImpl = vi.fn().mockResolvedValue(new Response("permission denied", { status: 403 }));

        await expect(startReviewJob(fetchImpl)).rejects.toThrow(/403.*permission denied/);
    });
});
