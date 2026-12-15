"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { secondaryActionButtonClass } from "../../lib/buttonStyles";
import { t } from "../../lib/i18n";
import type { MonthSpend } from "../../lib/reviewBudget";

function dollars(value: number) {
    return `$${value.toFixed(2)}`;
}

export default function ReviewControls({
    spend,
    paused,
    jobConfigured,
}: {
    spend: MonthSpend;
    paused: boolean;
    jobConfigured: boolean;
}) {
    const router = useRouter();
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    async function togglePause() {
        setBusy(true);
        setError(null);

        try {
            const response = await fetch("/api/admin/settings", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ paused: !paused }),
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
            setBusy(false);
        }
    }

    return (
        <section className="flex flex-col gap-2 rounded-lg border border-zinc-300 bg-white p-3 shadow-sm dark:border-neutral-700 dark:bg-neutral-800">
            <p className="text-sm">
                {t("adminSpendThisMonth")} {dollars(spend.spentUsd)} {t("adminSpendOf")} {dollars(spend.capUsd)} ·{" "}
                {spend.reviews} {t("adminReviewsCount")}
            </p>
            {!spend.canApprove ? (
                <p className="text-sm text-amber-700 dark:text-amber-400">{t("adminCapReached")}</p>
            ) : null}
            {!jobConfigured ? (
                <p className="text-sm text-zinc-600 dark:text-zinc-400">{t("adminJobNotConfigured")}</p>
            ) : null}
            <div className="flex items-center gap-3">
                <span className="text-sm">{paused ? t("adminReviewsPaused") : t("adminReviewsOn")}</span>
                <button type="button" disabled={busy} onClick={togglePause} className={secondaryActionButtonClass}>
                    {paused ? t("adminResume") : t("adminPause")}
                </button>
            </div>
            {error ? (
                <p role="alert" className="text-sm text-red-700 dark:text-red-400">
                    {error}
                </p>
            ) : null}
        </section>
    );
}
