"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Goban as ShudanGoban } from "@sabaki/shudan";
import { Share2 } from "lucide-react";
import type {
    ComponentType,
    PointerEvent as ReactPointerEvent,
} from "react";

import type { ShareRecord } from "./types";
import { downloadSgf } from "./sgf";
import {
    getBoardSurfaceClassName,
    useBoardDisplaySettings,
    useHeaderMenuIcon,
    useHeaderVisibility,
    useTheme,
} from "./AppShell";
import { getLivePositionViewGridMetrics } from "../lib/boardGeometry";
import { navigateWithinApp } from "../lib/fullscreenNavigation";
import { t } from "../lib/i18n";
import {
    createLocalDraft,
    type CreateLocalDraftInput,
} from "../lib/localGames";
import { replayGame } from "../lib/gameReplay";
import { getShareBoardPositionView } from "../lib/shareBoardView";
import { buildBoardFromGameState } from "../lib/shareBoardState";
import { toVariationDraftInput } from "../lib/shareFork";
import {
    getPositionViewDisplaySize,
    getPositionViewRange,
    getVertexFromPositionViewPointer,
} from "../lib/positionView";
import {
    getCapturedVariationMoveCaptionEntries,
    createVariationMoveNumberMarkerMap,
    type CapturedVariationMoveCaptionEntry,
    type MoveNumberMarker,
} from "../lib/variationDraft";
import ConfirmDialog from "./ConfirmDialog";
import ShareBoardActionBar from "./ShareBoardActionBar";
import SgfSharePanel from "./SgfSharePanel";
import ShareReviewPanel, { useShareReview } from "./ShareReviewPanel";
import useActionBarDrag from "./useActionBarDrag";
import useBoardGeometry from "./useBoardGeometry";
import useShareMenu from "./useShareMenu";

function getMoveColorName(color: CapturedVariationMoveCaptionEntry["color"]) {
    return color === "B" ? "Black" : "White";
}

function MoveColorStone({
    color,
    moveNumber,
}: {
    color: CapturedVariationMoveCaptionEntry["color"];
    moveNumber: number;
}) {
    return (
        <span
            aria-hidden="true"
            className={
                color === "B"
                    ? "inline-flex size-5 shrink-0 items-center justify-center border border-zinc-950 bg-zinc-950 text-[10px] font-bold leading-none text-white dark:border-white"
                    : "inline-flex size-5 shrink-0 items-center justify-center border-2 border-zinc-950 bg-white text-[10px] font-bold leading-none text-zinc-950 dark:border-white"
            }
            style={{ borderRadius: "50%" }}
        >
            {moveNumber}
        </span>
    );
}

export function getCaptionRestoreMoveCount({
    committedMoveIndex,
    totalMoveCount,
}: {
    committedMoveIndex: number | null;
    totalMoveCount: number;
}) {
    return committedMoveIndex === null ? totalMoveCount : committedMoveIndex + 1;
}

type ShudanGobanProps = {
    vertexSize: number;
    signMap: number[][];
    markerMap: (null | { type: "circle" } | MoveNumberMarker)[][];
    showCoordinates: boolean;
    rangeX?: [number, number];
    rangeY?: [number, number];
};

const BoardView = ShudanGoban as unknown as ComponentType<ShudanGobanProps>;

export function CapturedVariationMoveCaption({
    entries,
    onCommit,
    onPreview,
    onRestorePreview,
}: {
    entries: CapturedVariationMoveCaptionEntry[];
    onCommit: (moveIndex: number) => void;
    onPreview: (moveIndex: number) => void;
    onRestorePreview: () => void;
}) {
    if (entries.length === 0) return null;

    return (
        <div className="absolute left-1/2 top-4 z-10 flex w-[min(calc(100%-2rem),36rem)] -translate-x-1/2 flex-wrap items-center justify-center gap-1.5 rounded-lg border border-zinc-200 bg-white/95 p-2 text-zinc-950 shadow-lg dark:border-neutral-700 dark:bg-neutral-900/95 dark:text-white">
            {entries.map((entry) => (
                <button
                    key={entry.moveIndex}
                    type="button"
                    aria-label={`${getMoveColorName(entry.color)} ${entry.label}`}
                    className="inline-flex h-8 items-center justify-center gap-1.5 px-1.5 text-xs font-semibold text-zinc-950 underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-zinc-950 dark:text-white dark:focus-visible:outline-white"
                    onBlur={onRestorePreview}
                    onClick={() => onCommit(entry.moveIndex)}
                    onFocus={() => onPreview(entry.moveIndex)}
                    onPointerEnter={() => onPreview(entry.moveIndex)}
                    onPointerLeave={onRestorePreview}
                >
                    <MoveColorStone
                        color={entry.color}
                        moveNumber={entry.moveNumber}
                    />
                    <span>{entry.coordinate}</span>
                </button>
            ))}
        </div>
    );
}

export default function ShareGoBoard({
    share,
    onReady,
}: {
    share: ShareRecord;
    onReady?: () => void;
}) {
    const router = useRouter();
    const { isDarkMode } = useTheme();
    const { activeBoardThemeClassName, showBoardCoordinates } =
        useBoardDisplaySettings();
    const { isOverlayHeader } = useHeaderVisibility();
    const { setHeaderMenuIcon } = useHeaderMenuIcon();
    const positionView = getShareBoardPositionView(share);
    const displayBoardSize = getPositionViewDisplaySize({
        boardSize: share.boardSize,
        positionView,
    });
    const displayRange = getPositionViewRange({
        boardSize: share.boardSize,
        positionView,
    });
    const {
        boardAreaRef,
        gobanWrapperRef,
        vertexSize,
    } = useBoardGeometry({
        boardSize: displayBoardSize,
        columns: displayRange?.columns,
        rows: displayRange?.rows,
        measureGrid: true,
        showCoordinates: showBoardCoordinates,
    });
    const actionBar = useActionBarDrag();
    const [shareMenuStatus, setShareMenuStatus] = useState<string | null>(null);
    const [pendingVariationInput, setPendingVariationInput] =
        useState<CreateLocalDraftInput | null>(null);
    const sharePath = `/shares/${share.slug}`;
    const {
        close: closeShareMenu,
        copyShareLink,
        isOpen: shareMenuOpen,
        menuRef: shareMenuRef,
        qrCodeDataUrl: shareQrCodeDataUrl,
        toggle: toggleShareMenu,
        triggerRef: shareTriggerRef,
    } = useShareMenu({
        onStatus: setShareMenuStatus,
        sharePath,
    });

    useEffect(() => {
        if (!shareMenuStatus) return;
        const id = window.setTimeout(() => setShareMenuStatus(null), 4000);
        return () => window.clearTimeout(id);
    }, [shareMenuStatus]);

    useEffect(() => {
        setHeaderMenuIcon(<Share2 size={18} />);

        return () => setHeaderMenuIcon(null);
    }, [setHeaderMenuIcon]);
    const [visibleMoveCount, setVisibleMoveCount] = useState(
        share.gameState.moves.length
    );
    const [boardReady, setBoardReady] = useState(false);
    const review = useShareReview(share.slug);
    const [reviewOpen, setReviewOpen] = useState(false);
    const captionCommittedMoveIndexRef = useRef<number | null>(null);

    useEffect(() => {
        performance.mark("share-board-hydrated");
        const id = window.requestAnimationFrame(() => {
            setBoardReady(true);
            performance.mark("share-board-ready");
            performance.measure(
                "share-board-hydration-to-ready",
                "share-board-hydrated",
                "share-board-ready"
            );
        });

        return () => window.cancelAnimationFrame(id);
    }, [share.slug]);

    // Signals the loader to drop the sized placeholder once the board has been
    // measured and rendered at its real size, so the swap causes no shift.
    useEffect(() => {
        if (boardReady) {
            onReady?.();
        }
    }, [boardReady, onReady]);

    const visibleMoves = share.gameState.moves.slice(0, visibleMoveCount);
    const board = buildBoardFromGameState(
        share.boardSize,
        share.gameState.setupStones,
        visibleMoves
    );
    const pendingVariationReplay = pendingVariationInput
        ? replayGame({
              boardSize: pendingVariationInput.boardSize,
              setupStones: pendingVariationInput.gameState.setupStones,
              moves: pendingVariationInput.gameState.moves,
          })
        : null;
    const signMap =
        pendingVariationReplay?.legal === true
            ? pendingVariationReplay.board.signMap
            : board.signMap;

    type Marker = null | { type: "circle" } | MoveNumberMarker;

    const markerMap: Marker[][] =
        share.draftKind === "variation" &&
        typeof share.baseMoveCount === "number"
            ? createVariationMoveNumberMarkerMap({
                  boardSize: share.boardSize,
                  moves: pendingVariationInput?.gameState.moves ?? visibleMoves,
                  signMap,
                  startMoveIndex: share.baseMoveCount,
              })
            : Array.from({ length: share.boardSize }, () =>
                  Array.from<null>({ length: share.boardSize }).fill(null)
              );

    const lastMove =
        pendingVariationInput?.gameState.moves.at(-1) ?? visibleMoves.at(-1);
    if (share.draftKind !== "variation" && lastMove?.type === "play") {
        markerMap[lastMove.y][lastMove.x] = { type: "circle" };
    }
    const capturedVariationCaptionEntries =
        share.draftKind === "variation" &&
        typeof share.baseMoveCount === "number"
            ? getCapturedVariationMoveCaptionEntries({
                  baseMoveCount: share.baseMoveCount,
                  boardSize: share.boardSize,
                  gameState: share.gameState,
              })
            : [];

    const getGridMetrics = useCallback(() => {
        const gobanWrapper = gobanWrapperRef.current;
        if (!gobanWrapper) return null;

        const positionRange = getPositionViewRange({
            boardSize: share.boardSize,
            positionView,
        });
        const metrics = positionRange
            ? getLivePositionViewGridMetrics({
                  columns: positionRange.columns,
                  gobanWrapper,
                  rows: positionRange.rows,
                  startX: positionRange.startX,
                  startY: positionRange.startY,
              })
            : getLivePositionViewGridMetrics({
                  columns: share.boardSize,
                  gobanWrapper,
                  rows: share.boardSize,
                  startX: 0,
                  startY: 0,
              });
        if (!metrics) return null;

        return { gridGeometry: metrics };
    }, [gobanWrapperRef, positionView, share.boardSize]);

    const getVertexFromPointer = useCallback(
        (event: ReactPointerEvent<HTMLDivElement>) => {
            const metrics = getGridMetrics();
            if (!metrics) return null;

            return getVertexFromPositionViewPointer({
                clientX: event.clientX,
                clientY: event.clientY,
                grid: metrics.gridGeometry,
            });
        },
        [getGridMetrics]
    );

    const positionRange = getPositionViewRange({
        boardSize: share.boardSize,
        positionView,
    });

    const handleDownloadSgf = useCallback(() => {
        downloadSgf({
            boardSize: share.boardSize,
            moves: share.gameState.moves,
            setupStones: share.gameState.setupStones,
            handicap: share.handicap,
            komi: share.komi ?? undefined,
            blackPlayerName: share.blackPlayerName,
            whitePlayerName: share.whitePlayerName,
        });
    }, [
        share.boardSize,
        share.blackPlayerName,
        share.gameState.moves,
        share.gameState.setupStones,
        share.handicap,
        share.komi,
        share.whitePlayerName,
    ]);

    const handleBoardPointerUp = useCallback(
        (event: ReactPointerEvent<HTMLDivElement>) => {
            if (
                pendingVariationInput ||
                shareMenuOpen ||
                (event.target instanceof HTMLElement &&
                    event.target.closest("button"))
            ) {
                return;
            }

            const vertex = getVertexFromPointer(event);
            if (!vertex) return;

            const variation = toVariationDraftInput({
                share,
                vertex,
                visibleMoveCount,
            });

            if (!variation.ok) return;

            setPendingVariationInput(variation.input);
        },
        [
            getVertexFromPointer,
            pendingVariationInput,
            share,
            shareMenuOpen,
            visibleMoveCount,
        ]
    );

    const handleCancelVariation = useCallback(() => {
        setPendingVariationInput(null);
    }, []);

    const handleConfirmVariation = useCallback(() => {
        if (!pendingVariationInput) return;

        const draft = createLocalDraft(pendingVariationInput);
        setPendingVariationInput(null);
        navigateWithinApp({
            path: `/drafts/${draft.id}`,
            push: router.push,
        });
    }, [pendingVariationInput, router.push]);

    const handleDownloadSgfFromShareMenu = useCallback(() => {
        handleDownloadSgf();
        closeShareMenu();
    }, [closeShareMenu, handleDownloadSgf]);

    const handleJumpToStart = useCallback(() => {
        captionCommittedMoveIndexRef.current = null;
        setVisibleMoveCount(0);
    }, []);

    const handlePreviousMove = useCallback(() => {
        captionCommittedMoveIndexRef.current = null;
        setVisibleMoveCount((currentCount) => Math.max(0, currentCount - 1));
    }, []);

    const handleNextMove = useCallback(() => {
        captionCommittedMoveIndexRef.current = null;
        setVisibleMoveCount((currentCount) =>
            Math.min(share.gameState.moves.length, currentCount + 1)
        );
    }, [share.gameState.moves.length]);

    const handleJumpToEnd = useCallback(() => {
        captionCommittedMoveIndexRef.current = null;
        setVisibleMoveCount(share.gameState.moves.length);
    }, [share.gameState.moves.length]);

    const handlePreviewCaptionMove = useCallback((moveIndex: number) => {
        setVisibleMoveCount(moveIndex + 1);
    }, []);

    const handleRestoreCaptionPreview = useCallback(() => {
        setVisibleMoveCount(
            getCaptionRestoreMoveCount({
                committedMoveIndex: captionCommittedMoveIndexRef.current,
                totalMoveCount: share.gameState.moves.length,
            })
        );
    }, [share.gameState.moves.length]);

    const handleCommitCaptionMove = useCallback((moveIndex: number) => {
        const targetMoveCount = moveIndex + 1;

        if (
            captionCommittedMoveIndexRef.current === moveIndex &&
            visibleMoveCount === targetMoveCount
        ) {
            captionCommittedMoveIndexRef.current = null;
            setVisibleMoveCount(share.gameState.moves.length);
            return;
        }

        captionCommittedMoveIndexRef.current = moveIndex;
        setVisibleMoveCount(targetMoveCount);
    }, [share.gameState.moves.length, visibleMoveCount]);

    return (
        <div
            className={getBoardSurfaceClassName({
                activeBoardThemeClassName,
                isDarkMode,
            })}
        >
            <div
                ref={boardAreaRef}
                className="relative flex min-h-0 flex-1 touch-none items-center justify-center overflow-hidden overscroll-none p-0"
            >
                {shareMenuOpen ? (
                    <SgfSharePanel
                        alignToViewportTop={isOverlayHeader}
                        menuRef={shareMenuRef}
                        blackPlayerName={share.blackPlayerName}
                        whitePlayerName={share.whitePlayerName}
                        komi={share.komi}
                        sgfReadOnly
                        canShareGame
                        isCreating={false}
                        message={shareMenuStatus}
                        mode="created"
                        onCreateShare={() => {}}
                        onDownloadSgf={handleDownloadSgfFromShareMenu}
                        onCopyLink={copyShareLink}
                        qrCodeDataUrl={shareQrCodeDataUrl}
                        showSharePageLink={false}
                        sharePath={sharePath}
                    />
                ) : null}
                {review && !reviewOpen ? (
                    <button
                        type="button"
                        onClick={() => setReviewOpen(true)}
                        className="absolute top-3 right-3 z-20 rounded-full bg-sky-700 px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-sky-600"
                    >
                        {review.status === "done" ? t("reviewOpen") : t("reviewOpenInProgress")}
                    </button>
                ) : null}
                {review && reviewOpen ? (
                    <ShareReviewPanel
                        review={review}
                        blackPlayerName={share.blackPlayerName}
                        whitePlayerName={share.whitePlayerName}
                        onClose={() => setReviewOpen(false)}
                        onGoToMove={(moveNumber) =>
                            setVisibleMoveCount(
                                Math.max(0, Math.min(moveNumber, share.gameState.moves.length))
                            )
                        }
                    />
                ) : null}
                {pendingVariationInput ? (
                    <ConfirmDialog
                        titleId="variation-draft-title"
                        message={t("createVariationPrompt")}
                        confirmLabel={t("createVariation")}
                        onCancel={handleCancelVariation}
                        onConfirm={handleConfirmVariation}
                    />
                ) : null}
                {!pendingVariationInput ? (
                    <CapturedVariationMoveCaption
                        entries={capturedVariationCaptionEntries}
                        onCommit={handleCommitCaptionMove}
                        onPreview={handlePreviewCaptionMove}
                        onRestorePreview={handleRestoreCaptionPreview}
                    />
                ) : null}
                <ShareBoardActionBar
                    anchor={actionBar.anchor}
                    dragX={actionBar.dragX}
                    onJumpToEnd={handleJumpToEnd}
                    onJumpToStart={handleJumpToStart}
                    onLostPointerCapture={
                        actionBar.dragHandlers.onLostPointerCapture
                    }
                    onNextMove={handleNextMove}
                    onPointerCancel={actionBar.dragHandlers.onPointerCancel}
                    onPointerDown={actionBar.dragHandlers.onPointerDown}
                    onPointerMove={actionBar.dragHandlers.onPointerMove}
                    onPointerUp={actionBar.dragHandlers.onPointerUp}
                    onPreviousMove={handlePreviousMove}
                    onTogglePanel={toggleShareMenu}
                    panelOpen={shareMenuOpen}
                    railRef={actionBar.railRef}
                    shareTriggerRef={shareTriggerRef}
                    boardReady={boardReady}
                    totalMoveCount={share.gameState.moves.length}
                    visibleMoveCount={visibleMoveCount}
                />
                <div
                    ref={gobanWrapperRef}
                    className="relative"
                    onPointerUp={handleBoardPointerUp}
                >
                    <BoardView
                        vertexSize={vertexSize}
                        signMap={signMap}
                        markerMap={markerMap}
                        rangeX={positionRange?.rangeX}
                        rangeY={positionRange?.rangeY}
                        showCoordinates={showBoardCoordinates}
                    />
                </div>
            </div>
        </div>
    );
}
