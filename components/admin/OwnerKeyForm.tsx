"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { primaryActionButtonClass } from "../../lib/buttonStyles";
import { t } from "../../lib/i18n";

export default function OwnerKeyForm() {
    const router = useRouter();
    const [key, setKey] = useState("");
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    async function unlock(event: FormEvent) {
        event.preventDefault();
        setBusy(true);
        setError(null);

        try {
            const response = await fetch("/api/admin/session", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ key }),
            });

            if (!response.ok) {
                const body = (await response.json().catch(() => null)) as { error?: string } | null;
                setError(body?.error ?? t("adminWrongKey"));
                return;
            }

            setKey("");
            router.refresh();
        } catch {
            setError(t("adminNetworkError"));
        } finally {
            setBusy(false);
        }
    }

    return (
        <form onSubmit={unlock} className="flex max-w-md flex-col gap-3">
            <p className="text-sm text-zinc-700 dark:text-zinc-300">{t("adminKeyPrompt")}</p>
            <label className="flex flex-col gap-1 text-sm">
                {t("adminKeyLabel")}
                <input
                    type="password"
                    autoComplete="current-password"
                    value={key}
                    onChange={(event) => setKey(event.target.value)}
                    className="h-9 rounded-md border border-zinc-300 bg-white px-2 dark:border-neutral-700 dark:bg-neutral-900"
                />
            </label>
            {error ? (
                <p role="alert" className="text-sm text-red-700 dark:text-red-400">
                    {error}
                </p>
            ) : null}
            <div>
                <button type="submit" disabled={busy || key.length === 0} className={primaryActionButtonClass}>
                    {t("adminUnlock")}
                </button>
            </div>
        </form>
    );
}
