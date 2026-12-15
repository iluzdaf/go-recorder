"use client";

import {
    ChevronLeft,
    ChevronRight,
    GitBranch,
    SkipBack,
    SkipForward,
    SquareArrowUpRight,
} from "lucide-react";
import type { PointerEvent as ReactPointerEvent, RefObject } from "react";

import type { ActionBarAnchor } from "../lib/actionBarDrag";
import FloatingBoardActionBar, {
    ActionBarDragHandle,
} from "./FloatingBoardActionBar";
import { t } from "../lib/i18n";

type ShareBoardActionBarProps = {
    anchor: ActionBarAnchor;
    dragX: number | null;
    onJumpToEnd: () => void;
    onJumpToStart: () => void;
    onLostPointerCapture: (event: ReactPointerEvent<HTMLDivElement>) => void;
    onNextMove: () => void;
    onPointerCancel: (event: ReactPointerEvent<HTMLDivElement>) => void;
    onPointerDown: (event: ReactPointerEvent<HTMLDivElement>) => void;
    onPointerMove: (event: ReactPointerEvent<HTMLDivElement>) => void;
    onPointerUp: (event: ReactPointerEvent<HTMLDivElement>) => void;
    onPreviousMove: () => void;
    onTogglePanel: () => void;
    panelOpen: boolean;
    railRef: RefObject<HTMLDivElement | null>;
    shareTriggerRef: RefObject<HTMLButtonElement | null>;
    boardReady?: boolean;
    totalMoveCount: number;
    visibleMoveCount: number;
    /** On a game tree, where each button can go; without them, the buttons follow the move count. */
    canJumpBack?: boolean;
    canStepBack?: boolean;
    canStepForward?: boolean;
    canJumpForward?: boolean;
    /** |< and >| stop at the review's key moments on the way to the start and the end. */
    jumpsToKeyMoments?: boolean;
    /** On a game tree with variations: go to the next line at this move (a variation, or back to the game). */
    onNextLine?: () => void;
    canSwitchLine?: boolean;
};

export default function ShareBoardActionBar({
    anchor,
    dragX,
    onJumpToEnd,
    onJumpToStart,
    onLostPointerCapture,
    onNextMove,
    onPointerCancel,
    onPointerDown,
    onPointerMove,
    onPointerUp,
    onPreviousMove,
    onTogglePanel,
    panelOpen,
    railRef,
    shareTriggerRef,
    boardReady = true,
    totalMoveCount,
    visibleMoveCount,
    canJumpBack,
    canStepBack,
    canStepForward,
    canJumpForward,
    jumpsToKeyMoments = false,
    onNextLine,
    canSwitchLine = false,
}: ShareBoardActionBarProps) {
    const isAtStart = visibleMoveCount === 0;
    const isAtEnd = visibleMoveCount === totalMoveCount;
    const disableStartControls = !boardReady || isAtStart;
    const disableEndControls = !boardReady || isAtEnd;
    const disableJumpBack = canJumpBack === undefined ? disableStartControls : !boardReady || !canJumpBack;
    const disableStepBack = canStepBack === undefined ? disableStartControls : !boardReady || !canStepBack;
    const disableStepForward = canStepForward === undefined ? disableEndControls : !boardReady || !canStepForward;
    const disableJumpForward = canJumpForward === undefined ? disableEndControls : !boardReady || !canJumpForward;
    const jumpBackLabel = jumpsToKeyMoments ? t("previousKeyMoment") : "Go to start";
    const jumpForwardLabel = jumpsToKeyMoments ? t("nextKeyMoment") : "Go to end";

    return (
        <FloatingBoardActionBar
            anchor={anchor}
            dragX={dragX}
            railRef={railRef}
        >
            <button
                type="button"
                className="inline-flex h-11 w-11 items-center justify-center rounded-full border border-zinc-200 bg-white text-zinc-950 hover:bg-zinc-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-900 dark:text-white dark:hover:bg-neutral-800"
                onClick={onJumpToStart}
                aria-label={jumpBackLabel}
                title={jumpBackLabel}
                disabled={disableJumpBack}
            >
                <SkipBack size={18} />
            </button>
            <button
                type="button"
                className="inline-flex h-11 w-11 items-center justify-center rounded-full border border-zinc-200 bg-white text-zinc-950 hover:bg-zinc-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-900 dark:text-white dark:hover:bg-neutral-800"
                onClick={onPreviousMove}
                aria-label="Previous move"
                title="Previous move"
                disabled={disableStepBack}
            >
                <ChevronLeft size={18} />
            </button>
            <button
                type="button"
                className="inline-flex h-11 w-11 items-center justify-center rounded-full border border-zinc-200 bg-white text-zinc-950 hover:bg-zinc-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-900 dark:text-white dark:hover:bg-neutral-800"
                onClick={onNextMove}
                aria-label="Next move"
                title="Next move"
                disabled={disableStepForward}
            >
                <ChevronRight size={18} />
            </button>
            <button
                type="button"
                className="inline-flex h-11 w-11 items-center justify-center rounded-full border border-zinc-200 bg-white text-zinc-950 hover:bg-zinc-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-900 dark:text-white dark:hover:bg-neutral-800"
                onClick={onJumpToEnd}
                aria-label={jumpForwardLabel}
                title={jumpForwardLabel}
                disabled={disableJumpForward}
            >
                <SkipForward size={18} />
            </button>
            {onNextLine ? (
                <button
                    type="button"
                    className="inline-flex h-11 w-11 items-center justify-center rounded-full border border-zinc-200 bg-white text-zinc-950 hover:bg-zinc-100 disabled:opacity-40 dark:border-neutral-700 dark:bg-neutral-900 dark:text-white dark:hover:bg-neutral-800"
                    onClick={onNextLine}
                    aria-label={t("nextVariation")}
                    title={t("nextVariation")}
                    disabled={!boardReady || !canSwitchLine}
                >
                    <GitBranch size={18} />
                </button>
            ) : null}
            <button
                type="button"
                ref={shareTriggerRef}
                className="inline-flex h-11 w-11 items-center justify-center rounded-full border border-zinc-200 bg-white text-zinc-950 hover:bg-zinc-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-white dark:hover:bg-neutral-800"
                onClick={onTogglePanel}
                aria-label={t("details")}
                aria-expanded={panelOpen}
                aria-controls="share-menu"
                title={t("details")}
            >
                <SquareArrowUpRight size={18} />
            </button>
            <ActionBarDragHandle
                onLostPointerCapture={onLostPointerCapture}
                onPointerCancel={onPointerCancel}
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
            />
        </FloatingBoardActionBar>
    );
}
