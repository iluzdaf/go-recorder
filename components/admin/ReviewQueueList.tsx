"use client";

import Link from "next/link";

import { primaryActionButtonClass } from "../../lib/buttonStyles";
import { t } from "../../lib/i18n";
import type { ReviewQueueItem } from "../../lib/reviewQueue";
import { useApproveReview } from "./useApproveReview";

function playerNames(item: ReviewQueueItem) {
    const black = item.blackPlayerName || t("adminUnknownPlayer");
    const white = item.whitePlayerName || t("adminUnknownPlayer");

    return `${black} (B) – ${white} (W)`;
}

export default function ReviewQueueList({
    items,
    approveBlocked = false,
}: {
    items: ReviewQueueItem[];
    approveBlocked?: boolean;
}) {
    const { approve, pendingSlug, error } = useApproveReview();

    if (items.length === 0) {
        return <p className="text-sm text-zinc-700 dark:text-zinc-300">{t("adminQueueEmpty")}</p>;
    }

    return (
        <div className="flex flex-col gap-3">
            <p className="text-sm text-zinc-700 dark:text-zinc-300">{t("adminQueueIntro")}</p>
            {error ? (
                <p role="alert" className="text-sm text-red-700 dark:text-red-400">
                    {error}
                </p>
            ) : null}
            <ul className="flex flex-col gap-3">
                {items.map((item) => (
                    <li
                        key={item.slug}
                        className="flex flex-col gap-2 rounded-lg border border-zinc-300 bg-white p-3 shadow-sm dark:border-neutral-700 dark:bg-neutral-800"
                    >
                        <Link href={`/shares/${item.slug}`} className="font-medium underline">
                            {playerNames(item)}
                        </Link>
                        <p className="text-sm text-zinc-600 dark:text-zinc-400">
                            {item.boardSize}×{item.boardSize} · {item.moveCount} {t("adminMoves")} ·{" "}
                            {item.createdAt.slice(0, 10)}
                            {item.versionCount > 1
                                ? ` · ${item.versionCount} ${t("adminVersions")}`
                                : null}
                        </p>
                        <div className="flex gap-2">
                            <button
                                type="button"
                                disabled={pendingSlug !== null || approveBlocked}
                                onClick={() => approve(item.slug)}
                                className={primaryActionButtonClass}
                            >
                                {t("adminApprove")}
                            </button>
                        </div>
                    </li>
                ))}
            </ul>
        </div>
    );
}
