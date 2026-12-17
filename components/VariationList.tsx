"use client";

// Details → Variations: who made which variations (the review, people) as two switches, then the variations grouped by
// the move they belong to, each with a switch to show or hide it in the game tree and a link to its own page.
import { Eye, EyeOff } from "lucide-react";

import { t } from "../lib/i18n";
import { SHARED_PER_MOVE, type VariationGroup, type VariationItem, type VariationView } from "../lib/variationList";

function sharedDate(iso: string) {
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function FilterSwitch({ label, on, onToggle }: { label: string; on: boolean; onToggle: () => void }) {
    return (
        <button
            type="button"
            role="switch"
            aria-checked={on}
            onClick={onToggle}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-medium ${
                on
                    ? "border-zinc-950 bg-zinc-950 text-white dark:border-white dark:bg-white dark:text-zinc-950"
                    : "border-zinc-300 text-zinc-600 dark:border-neutral-600 dark:text-zinc-400"
            }`}
        >
            {on ? <Eye size={14} /> : <EyeOff size={14} />}
            {label}
        </button>
    );
}

function ItemRow({ item, filteredOut, onToggle }: { item: VariationItem; filteredOut: boolean; onToggle: () => void }) {
    const label =
        item.source === "people"
            ? t("variationSharedOn").replace("{date}", sharedDate(item.createdAt))
            : t(item.kind === "better" ? "variationBetterLine" : "variationAfterLine");
    // an earlier run's line is drawn grey in the tree, like a shared variation, so its dot is the line's colour faded
    const dot =
        item.source === "people"
            ? "bg-zinc-400 dark:bg-zinc-500"
            : `${item.kind === "better" ? "bg-sky-600 dark:bg-sky-400" : "bg-orange-500 dark:bg-orange-400"}${item.source === "earlier" ? " opacity-40" : ""}`;
    const shown = !item.hidden;

    return (
        <li className={`flex items-center justify-between gap-2 py-1.5 text-sm ${shown && !(item.source === "people" && item.folded) ? "" : "text-zinc-500 dark:text-zinc-400"}`}>
            <span className="min-w-0">
                <span className={`mr-1.5 inline-block size-2 rounded-full ${dot}`} />
                {label}
                {item.source === "earlier" ? (
                    <span className="block truncate pl-3.5 text-zinc-600 dark:text-zinc-400">
                        {t("variationEarlierRun").replace("{date}", sharedDate(item.run))}
                    </span>
                ) : null}
                {item.source !== "people" && item.title ? (
                    <span className="block truncate pl-3.5 text-zinc-600 dark:text-zinc-400">{item.title}</span>
                ) : null}
            </span>
            <span className="flex shrink-0 items-center gap-2">
                <button
                    type="button"
                    onClick={onToggle}
                    disabled={filteredOut}
                    aria-pressed={shown}
                    aria-label={shown ? t("variationHide") : t("variationShow")}
                    title={shown ? t("variationHide") : t("variationShow")}
                    className="inline-flex size-7 items-center justify-center rounded-full text-zinc-600 hover:bg-zinc-100 disabled:opacity-40 dark:text-zinc-300 dark:hover:bg-neutral-800"
                >
                    {shown ? <Eye size={16} /> : <EyeOff size={16} />}
                </button>
                <a href={`/shares/${item.slug}`} className="font-medium underline underline-offset-2">
                    {t("sharedVariationOpen")}
                </a>
            </span>
        </li>
    );
}

export default function VariationList({
    groups,
    view,
    hasReviewLines,
    hasSharedVariations,
    onToggleReview,
    onTogglePeople,
    onToggleItem,
    onToggleExpanded,
}: {
    groups: VariationGroup[];
    view: VariationView;
    hasReviewLines: boolean;
    hasSharedVariations: boolean;
    onToggleReview: () => void;
    onTogglePeople: () => void;
    onToggleItem: (key: string) => void;
    onToggleExpanded: (moveNumber: number) => void;
}) {
    return (
        <div className="flex flex-col gap-3">
            {hasReviewLines && hasSharedVariations ? (
                <div className="flex flex-wrap gap-2" role="group" aria-label={t("variationFilters")}>
                    <FilterSwitch label={t("variationsFromReview")} on={!view.hideReview} onToggle={onToggleReview} />
                    <FilterSwitch label={t("variationsFromPeople")} on={!view.hidePeople} onToggle={onTogglePeople} />
                </div>
            ) : null}
            <ul className="flex flex-col divide-y divide-zinc-200 dark:divide-neutral-700">
                {groups.map((g) => {
                    // with the limit, the folded ones are only listed once the viewer asks
                    const items = g.expanded ? g.items : g.items.filter((i) => !(i.source === "people" && i.folded));
                    const shared = g.items.filter((i) => i.source === "people" && !i.hidden).length;
                    return (
                        <li key={g.moveNumber} className="py-2">
                            <h3 className="text-sm font-semibold">{t("moveNumber").replace("{move}", String(g.moveNumber))}</h3>
                            <ul className="flex flex-col">
                                {items.map((item) => (
                                    <ItemRow
                                        key={item.key}
                                        item={item}
                                        filteredOut={item.source === "people" ? view.hidePeople : view.hideReview}
                                        onToggle={() => onToggleItem(item.key)}
                                    />
                                ))}
                            </ul>
                            {g.foldedCount > 0 || (g.expanded && shared > SHARED_PER_MOVE) ? (
                                <button
                                    type="button"
                                    onClick={() => onToggleExpanded(g.moveNumber)}
                                    className="mt-1 text-sm font-medium text-zinc-600 underline underline-offset-2 dark:text-zinc-300"
                                >
                                    {g.expanded
                                        ? t("variationShowFewer")
                                        : t("variationShowMore").replace("{count}", String(g.foldedCount))}
                                </button>
                            ) : null}
                        </li>
                    );
                })}
            </ul>
        </div>
    );
}
