"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "../../lib/i18n";

// Approves a review of a shared game (a new run when it was reviewed before), then reloads the admin page.
export function useApproveReview() {
    const router = useRouter();
    const [pendingSlug, setPendingSlug] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);

    async function approve(slug: string) {
        setPendingSlug(slug);
        setError(null);

        try {
            const response = await fetch("/api/admin/reviews", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ slug, decision: "approved" }),
            });

            if (!response.ok) {
                const body = (await response.json().catch(() => null)) as { error?: string } | null;
                setError(body?.error ?? t("adminDecisionFailed"));
                return;
            }

            router.refresh();
        } catch {
            setError(t("adminNetworkError"));
        } finally {
            setPendingSlug(null);
        }
    }

    return { approve, pendingSlug, error };
}
