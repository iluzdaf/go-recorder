"use client";

// The review's comment and the game tree, floating over the top of the shared board. Only the two cards take taps,
// so the board around them still works.
import { ChevronDown, ChevronUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";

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
    onSelect,
    tall = false,
}: {
    reviewTree: ReviewTree;
    currentId: number;
    stops: number[];
    onSelect: (id: number) => void;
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
            className={`pointer-events-auto ${tall ? "max-h-40" : "max-h-[3.6rem]"} overflow-auto overscroll-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden rounded-lg border border-zinc-200 bg-white/95 shadow-lg dark:border-neutral-700 dark:bg-neutral-900/95`}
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
                        {/* a wider invisible target, so a dot is easy to tap */}
                        <rect
                            x={n.x * STEP}
                            y={n.y * STEP}
                            width={STEP}
                            height={STEP}
                            fill="transparent"
                            className="cursor-pointer"
                            onClick={() => onSelect(n.id)}
                        >
                            <title>{n.x === 0 ? t("reviewTreeStart") : String(n.x)}</title>
                        </rect>
                    </g>
                ))}
            </svg>
        </div>
    );
}

export function CommentCard({
    info,
    collapsed,
    onToggle,
    tall = false,
}: {
    info: TreeNodeInfo;
    collapsed: boolean;
    onToggle: () => void;
    /** Beside the board there is room for a longer comment. */
    tall?: boolean;
}) {
    if (!info.title && !info.comment && !info.sharedSlug) return null;
    const accent =
        info.kind === "better"
            ? "border-l-sky-600 dark:border-l-sky-400"
            : info.kind === "after"
              ? "border-l-orange-500 dark:border-l-orange-400"
              : info.kind === "shared"
                ? "border-l-zinc-400 dark:border-l-zinc-500"
                : "border-l-zinc-950 dark:border-l-white";

    return (
        <section
            aria-label={t("reviewCommentLabel")}
            className={`pointer-events-auto rounded-lg border border-l-4 border-zinc-200 bg-white/95 px-3 py-2 text-zinc-950 shadow-lg dark:border-neutral-700 dark:bg-neutral-900/95 dark:text-white ${accent}`}
        >
            <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                    {info.title ? <h2 className="text-sm font-semibold leading-snug">{info.title}</h2> : null}
                    {info.comment && !collapsed ? (
                        <p className={`mt-0.5 ${tall ? "max-h-[55dvh]" : "max-h-[22dvh]"} overflow-y-auto overscroll-contain text-sm leading-snug text-zinc-700 dark:text-zinc-300`}>
                            {info.comment}
                        </p>
                    ) : null}
                    {info.sharedSlug ? (
                        <a
                            href={`/shares/${info.sharedSlug}`}
                            className="mt-0.5 inline-block text-sm font-medium underline underline-offset-2"
                        >
                            {t("sharedVariationOpen")}
                        </a>
                    ) : null}
                </div>
                {info.comment ? (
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
    onSelect,
    belowHeaderButton = false,
    boardRef,
    parentSlug = null,
}: {
    reviewTree: ReviewTree;
    currentId: number;
    info: TreeNodeInfo;
    showTree: boolean;
    collapsed: boolean;
    onToggleComment: () => void;
    onSelect: (id: number) => void;
    /** Leave room for the floating header button in the top left corner. */
    belowHeaderButton?: boolean;
    /** The board, so the cards can sit to its right when there is room, instead of over its top edge. */
    boardRef?: RefObject<HTMLElement | null>;
    /** On a shared variation: the shared game it was made from. */
    parentSlug?: string | null;
}) {
    const rootRef = useRef<HTMLDivElement>(null);
    const [sideWidth, setSideWidth] = useState<number | null>(null);
    const hasCard = Boolean(info.title || info.comment || info.sharedSlug);
    const shown = showTree || hasCard || Boolean(parentSlug);

    useEffect(() => {
        const area = rootRef.current?.parentElement;
        const board = boardRef?.current;
        if (!area || !board || typeof ResizeObserver === "undefined") return;
        const measure = () => {
            const side = (area.clientWidth - board.getBoundingClientRect().width) / 2;
            setSideWidth(side >= SIDE_MIN ? side : null);
        };
        const observer = new ResizeObserver(measure);
        observer.observe(area);
        observer.observe(board);
        return () => observer.disconnect();
    }, [boardRef, shown]);

    if (!shown) return null;

    return (
        <div
            ref={rootRef}
            style={sideWidth ? { right: 12, top: 16, width: Math.min(sideWidth - 24, 448) } : undefined}
            className={
                sideWidth
                    ? "pointer-events-none absolute z-10 flex flex-col gap-1.5"
                    : `pointer-events-none absolute left-1/2 ${belowHeaderButton ? "top-16" : "top-2"} z-10 flex w-[min(calc(100%-1rem),36rem)] -translate-x-1/2 flex-col gap-1.5`
            }
        >
            {parentSlug ? (
                <a
                    href={`/shares/${parentSlug}`}
                    className="pointer-events-auto self-start rounded-full border border-zinc-200 bg-white/95 px-3 py-1.5 text-sm font-medium text-zinc-950 underline-offset-2 shadow-lg hover:underline dark:border-neutral-700 dark:bg-neutral-900/95 dark:text-white"
                >
                    {t("sharedVariationParent")}
                </a>
            ) : null}
            {hasCard ? <CommentCard info={info} collapsed={collapsed} onToggle={onToggleComment} tall={sideWidth !== null} /> : null}
            {showTree ? (
                <TreeStrip reviewTree={reviewTree} currentId={currentId} stops={reviewTree.stops} onSelect={onSelect} tall={sideWidth !== null} />
            ) : null}
        </div>
    );
}
