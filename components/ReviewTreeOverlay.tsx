"use client";

// The review's comment and the game tree, floating below the shared board, just above the navigation bar (or to its
// right when there is room). The tree only shows where you are: the bar's buttons move through it, so nothing here
// needs a tap except the comment's ⌄.
import { ChevronDown, ChevronUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { t } from "../lib/i18n";
import type { ReviewTree, TreeNodeInfo } from "../lib/reviewTree";
import { layoutTree } from "../lib/treeLayout";

const STEP = 18;
// beside the board from this much room on each side; over its top edge below it
const SIDE_MIN = 220;
const DOT = 5;

const KIND_CLASS: Record<string, string> = {
    main: "fill-zinc-500 dark:fill-zinc-400",
    better: "fill-sky-600 dark:fill-sky-400",
    after: "fill-orange-500 dark:fill-orange-400",
    other: "fill-zinc-400 dark:fill-zinc-500",
};

const LINE_CLASS: Record<string, string> = {
    main: "stroke-zinc-400 dark:stroke-zinc-500",
    better: "stroke-sky-600 dark:stroke-sky-400",
    after: "stroke-orange-500 dark:stroke-orange-400",
    other: "stroke-zinc-400 dark:stroke-zinc-500",
};

export function TreeStrip({
    reviewTree,
    currentId,
    stops,
    tall = false,
}: {
    reviewTree: ReviewTree;
    currentId: number;
    stops: number[];
    /** Beside the board there is room for more rows. */
    tall?: boolean;
}) {
    const layout = useMemo(() => layoutTree(reviewTree.tree), [reviewTree.tree]);
    const scrollRef = useRef<HTMLDivElement>(null);
    const current = layout.nodes.find((n) => n.id === currentId);
    const stopSet = useMemo(() => new Set(stops), [stops]);

    useEffect(() => {
        const box = scrollRef.current;
        if (!box || !current) return;
        const left = current.x * STEP + STEP / 2 - box.clientWidth / 2;
        const top = current.y * STEP + STEP / 2 - box.clientHeight / 2;
        box.scrollTo?.({ left, top, behavior: "smooth" });
    }, [current]);

    const width = layout.width * STEP;
    const height = layout.height * STEP;

    return (
        <div
            ref={scrollRef}
            role="group"
            aria-label={t("reviewTreeLabel")}
            className={`${tall ? "max-h-48" : "h-[3.6rem]"} overflow-hidden rounded-lg border border-zinc-200 bg-white/95 shadow-lg dark:border-neutral-700 dark:bg-neutral-900/95`}
        >
            <svg width={width} height={height} className="block" style={{ minWidth: width }}>
                {layout.nodes.map((n) =>
                    n.parent ? (
                        <path
                            key={`l${n.id}`}
                            d={`M${n.parent.x * STEP + STEP / 2} ${n.parent.y * STEP + STEP / 2} L${n.x * STEP + STEP / 2 - (n.y !== n.parent.y ? STEP / 2 : 0)} ${n.y * STEP + STEP / 2} L${n.x * STEP + STEP / 2} ${n.y * STEP + STEP / 2}`}
                            className={LINE_CLASS[n.kind] ?? LINE_CLASS.other}
                            fill="none"
                            strokeWidth={1.5}
                        />
                    ) : null
                )}
                {current ? (
                    <circle
                        cx={current.x * STEP + STEP / 2}
                        cy={current.y * STEP + STEP / 2}
                        r={DOT + 3}
                        className="fill-none stroke-zinc-950 dark:stroke-white"
                        strokeWidth={2}
                    />
                ) : null}
                {layout.nodes.map((n) => (
                    <g key={n.id}>
                        <circle
                            cx={n.x * STEP + STEP / 2}
                            cy={n.y * STEP + STEP / 2}
                            r={stopSet.has(n.id) && n.y === 0 ? DOT + 1 : DOT - (n.hasComment ? 0 : 1)}
                            className={
                                stopSet.has(n.id) && n.x > 0 && n.y === 0
                                    ? "fill-zinc-950 dark:fill-white"
                                    : KIND_CLASS[n.kind] ?? KIND_CLASS.other
                            }
                        />
                    </g>
                ))}
            </svg>
        </div>
    );
}

export type MoreVariations = { count: number; onShow: () => void };

export function CommentCard({
    info,
    collapsed,
    onToggle,
    tall = false,
    fixed = false,
    more,
}: {
    info: TreeNodeInfo;
    collapsed: boolean;
    onToggle: () => void;
    /** Beside the board there is room for a longer comment. */
    tall?: boolean;
    /** Below the board: always shown at one height (the move number when there is nothing to say), so the board
     * doesn't move as you step or as the review loads. */
    fixed?: boolean;
    /** Shared variations at this move that the tree leaves out, with a button to add them. */
    more?: MoreVariations;
}) {
    // a shared variation shows as a grey line in the tree; the Variations tab lists them with links
    if (!fixed && !more && (info.kind === "shared" || (!info.title && !info.comment))) return null;
    const title =
        info.kind === "shared" && !fixed
            ? null
            : info.title ?? (fixed ? (info.number > 0 ? t("moveNumber").replace("{move}", String(info.number)) : t("reviewTreeStart")) : null);
    const canToggle = fixed || Boolean(info.comment);
    // which move this is, above a title: the game's move number, or the move's number within its line
    const where =
        title && title !== info.title
            ? null
            : info.kind === "main"
              ? info.number > 0
                  ? t("moveNumber").replace("{move}", String(info.number))
                  : null
              : t(info.kind === "better" ? "lineMoveBetter" : info.kind === "after" ? "lineMoveAfter" : "lineMoveShared").replace(
                    "{move}",
                    String(info.number)
                );
    const accent =
        info.kind === "better"
            ? "border-l-sky-600 dark:border-l-sky-400"
            : info.kind === "after"
              ? "border-l-orange-500 dark:border-l-orange-400"
              : "border-l-zinc-950 dark:border-l-white";

    return (
        <section
            aria-label={t("reviewCommentLabel")}
            className={`pointer-events-auto ${fixed && !collapsed ? "h-[7.5rem]" : ""} rounded-lg border border-l-4 border-zinc-200 bg-white/95 px-3 py-2 text-zinc-950 shadow-lg dark:border-neutral-700 dark:bg-neutral-900/95 dark:text-white ${accent}`}
        >
            <div className={`flex items-start gap-2 ${fixed && !collapsed ? "h-full" : ""}`}>
                <div className={`min-w-0 flex-1 ${fixed && !collapsed ? "flex h-full flex-col" : ""}`}>
                    {where && title ? (
                        <p className="text-xs font-medium text-zinc-500 dark:text-zinc-400">{where}</p>
                    ) : null}
                    {title ? <h2 className="text-sm font-semibold leading-snug">{title}</h2> : null}
                    {more ? (
                        <button
                            type="button"
                            onClick={more.onShow}
                            className="self-start text-xs font-medium text-zinc-600 underline underline-offset-2 dark:text-zinc-300"
                        >
                            {more.count === 1 ? t("variationMoreAtMoveOne") : t("variationMoreAtMove").replace("{count}", String(more.count))}
                        </button>
                    ) : null}
                    {info.comment && !collapsed ? (
                        <p className={`mt-0.5 ${fixed ? "min-h-0 flex-1" : tall ? "max-h-[55dvh]" : "max-h-[22dvh]"} board-overlay-scroll overflow-y-auto overscroll-contain text-sm leading-snug text-zinc-700 dark:text-zinc-300`}>
                            {info.comment}
                        </p>
                    ) : null}
                </div>
                {canToggle ? (
                    <button
                        type="button"
                        onClick={onToggle}
                        aria-label={collapsed ? t("reviewCommentShow") : t("reviewCommentHide")}
                        aria-expanded={!collapsed}
                        className="-mr-1 inline-flex size-7 shrink-0 items-center justify-center rounded-full text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-neutral-800"
                    >
                        {collapsed ? <ChevronDown size={16} /> : <ChevronUp size={16} />}
                    </button>
                ) : null}
            </div>
        </section>
    );
}

export default function ReviewTreeOverlay({
    reviewTree,
    currentId,
    info,
    showTree,
    collapsed,
    onToggleComment,
    onReserveBottom,
    more,
}: {
    reviewTree: ReviewTree;
    currentId: number;
    info: TreeNodeInfo;
    showTree: boolean;
    collapsed: boolean;
    onToggleComment: () => void;
    /** Told how much room the cards take below the board, so the board can sit above them (0 beside it). */
    onReserveBottom?: (pixels: number) => void;
    more?: MoreVariations;
}) {
    const rootRef = useRef<HTMLDivElement>(null);
    const [sideWidth, setSideWidth] = useState<number | null>(null);
    const hasCard = Boolean(more) || (info.kind !== "shared" && Boolean(info.title || info.comment));
    const shown = showTree || hasCard;
    // below the board the card is always there, so the layout stays put
    const fixedCard = showTree && sideWidth === null;

    // beside the board when the area is wide enough for a square board and the cards; the board's own size depends
    // on the room kept below it, so it is not measured here
    useEffect(() => {
        const root = rootRef.current;
        const area = root?.parentElement;
        if (!root || !area || typeof ResizeObserver === "undefined") return;
        const measure = () => {
            const side = (area.clientWidth - Math.min(area.clientWidth, area.clientHeight)) / 2;
            const docked = side >= SIDE_MIN;
            setSideWidth(docked ? side : null);
            onReserveBottom?.(docked ? 0 : Math.ceil(area.clientHeight - root.offsetTop + 8));
        };
        const observer = new ResizeObserver(measure);
        observer.observe(area);
        observer.observe(root);
        return () => observer.disconnect();
    }, [onReserveBottom, shown]);

    useEffect(() => {
        if (!shown) onReserveBottom?.(0);
    }, [onReserveBottom, shown]);

    if (!shown) return null;

    return (
        <div
            ref={rootRef}
            style={
                sideWidth
                    ? { right: 12, top: 16, width: Math.min(sideWidth - 24, 448) }
                    : { bottom: "calc(4.75rem + env(safe-area-inset-bottom))" }
            }
            className={
                sideWidth
                    ? "pointer-events-none absolute z-10 flex flex-col gap-1.5"
                    : `pointer-events-none absolute left-1/2 z-10 flex w-[min(calc(100%-1rem),36rem)] -translate-x-1/2 flex-col gap-1.5`
            }
        >
            {hasCard || fixedCard ? (
                <CommentCard info={info} collapsed={collapsed} onToggle={onToggleComment} tall={sideWidth !== null} fixed={fixedCard} more={more} />
            ) : null}
            {showTree ? (
                <TreeStrip reviewTree={reviewTree} currentId={currentId} stops={reviewTree.stops} tall={sideWidth !== null} />
            ) : null}
        </div>
    );
}
