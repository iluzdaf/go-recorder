"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import ReviewTreeOverlay from "./ReviewTreeOverlay";
import type { EarlierReviewLine, ReviewLineLink, SharedVariation } from "../lib/sharedVariations";
import {
    earlierLinesInTree,
    foldedAt,
    readVariationView,
    sharedVariationsInTree,
    showsReviewLine,
    toggleHidden,
    variationGroups,
    writeVariationView,
    type VariationView,
} from "../lib/variationList";
import VariationList from "./VariationList";
import type { ReviewSide } from "../lib/reviewStore";
import {
    buildReviewTree,
    hasVariations,
    movesTo,
    nextNode,
    nextLine,
    nextStop,
    nodeInfo,
    previousNode,
    previousStop,
} from "../lib/reviewTree";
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

// Variations people shared from this game, shown as grey branches of its tree. A failed lookup shows none.
type VariationsResponse = {
    variations?: SharedVariation[];
    reviewLines?: ReviewLineLink[];
    earlierReviewLines?: EarlierReviewLine[];
};

function useSharedVariations(slug: string) {
    const [variations, setVariations] = useState<Required<VariationsResponse>>({
        variations: [],
        reviewLines: [],
        earlierReviewLines: [],
    });

    useEffect(() => {
        let cancelled = false;
        fetch(`/api/shares/${slug}/variations`, { cache: "no-store" })
            .then((response) => (response.ok ? response.json() : {}))
            .then((body: VariationsResponse) => {
                if (cancelled) return;
                setVariations({
                    variations: Array.isArray(body.variations) ? body.variations : [],
                    reviewLines: Array.isArray(body.reviewLines) ? body.reviewLines : [],
                    earlierReviewLines: Array.isArray(body.earlierReviewLines) ? body.earlierReviewLines : [],
                });
            })
            .catch(() => {});
        return () => {
            cancelled = true;
        };
    }, [slug]);

    return variations;
}

// Which variations the viewer hid, kept on this device per game (this board only renders in the browser).
function storage() {
    return typeof window === "undefined" ? null : window.localStorage;
}

function useVariationView(slug: string) {
    const [saved, setSaved] = useState(() => ({ slug, view: readVariationView(storage(), slug) }));
    const view = saved.slug === slug ? saved.view : readVariationView(storage(), slug);
    const update = useCallback(
        (change: (view: VariationView) => VariationView) =>
            setSaved((current) => {
                const next = change(current.slug === slug ? current.view : readVariationView(storage(), slug));
                writeVariationView(storage(), slug, next);
                return { slug, view: next };
            }),
        [slug]
    );
    return [view, update] as const;
}

const HEADER_BUTTON_ROOM = 56;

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
    // room below the board kept for the review's comment and tree, so they don't cover it
    const [reservedBottom, setReservedBottom] = useState(0);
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
        // with the comment below, the board moves up; keep it clear of the floating header button too
        reservedBottom: reservedBottom > 0 && isOverlayHeader ? reservedBottom + HEADER_BUTTON_ROOM : reservedBottom,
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
    const { review, loaded: reviewLoaded } = useShareReview(share.slug);
    const { variations: sharedVariations, reviewLines, earlierReviewLines } = useSharedVariations(share.slug);
    const [reviewSide, setReviewSide] = useState<ReviewSide>("B");
    const [variationView, updateVariationView] = useVariationView(share.slug);
    // moves where the viewer asked for every shared variation in the tree, not only the newest few
    const [expandedMoves, setExpandedMoves] = useState<ReadonlySet<number>>(() => new Set());
    const toggleExpanded = useCallback(
        (moveNumber: number) =>
            setExpandedMoves((current) => {
                const next = new Set(current);
                if (next.has(moveNumber)) next.delete(moveNumber);
                else next.add(moveNumber);
                return next;
            }),
        []
    );
    // shared variations, plus any earlier review run's line the viewer showed, drawn the same way
    const treeVariations = useMemo(
        () => [
            ...sharedVariationsInTree(sharedVariations, variationView, expandedMoves),
            ...earlierLinesInTree(earlierReviewLines, variationView, reviewSide),
        ],
        [sharedVariations, earlierReviewLines, variationView, expandedMoves, reviewSide]
    );
    const groups = useMemo(
        () =>
            variationGroups({
                reviewLines,
                earlierReviewLines,
                sharedVariations,
                side: reviewSide,
                view: variationView,
                expandedMoves,
            }),
        [reviewLines, earlierReviewLines, sharedVariations, reviewSide, variationView, expandedMoves]
    );
    // The review variation move shown, with the tree it belongs to; none on the game itself (then
    // visibleMoveCount says where)
    const [variationNode, setVariationNode] = useState<{ tree: unknown; id: number } | null>(null);
    const [commentCollapsed, setCommentCollapsed] = useState(false);
    const reviewTree = useMemo(
        () =>
            buildReviewTree({
                boardSize: share.boardSize,
                moves: share.gameState.moves,
                review,
                side: reviewSide,
                sharedVariations: treeVariations,
                showLine: (moveNumber, kind) => showsReviewLine(variationView, reviewSide, moveNumber, kind),
                ownLine:
                    share.madeBy === "review" && share.lineKind && typeof share.baseMoveCount === "number"
                        ? {
                              from: share.baseMoveCount,
                              kind: share.lineKind,
                              title: share.title ?? null,
                              comments: share.comments ?? [],
                          }
                        : undefined,
            }),
        [
            review,
            reviewSide,
            share.boardSize,
            share.gameState.moves,
            treeVariations,
            variationView,
            share.madeBy,
            share.lineKind,
            share.baseMoveCount,
            share.title,
            share.comments,
        ]
    );
    // node ids may change when the tree is rebuilt (more of the review came in), so a rebuilt tree starts back
    // on the game
    const variationNodeId =
        variationNode && variationNode.tree === reviewTree.tree ? variationNode.id : null;
    const setVariationNodeId = useCallback(
        (id: number | null) => setVariationNode(id === null ? null : { tree: reviewTree.tree, id }),
        [reviewTree.tree]
    );
    const currentNodeId =
        variationNodeId ?? reviewTree.mainIds[visibleMoveCount] ?? reviewTree.mainIds[0];
    const variationPath =
        variationNodeId === null
            ? null
            : movesTo(reviewTree.tree, variationNodeId, share.boardSize);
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

    const visibleMoves =
        variationPath?.moves ?? share.gameState.moves.slice(0, visibleMoveCount);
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
                  numberFromOne: share.madeBy === "review",
              })
            : Array.from({ length: share.boardSize }, () =>
                  Array.from<null>({ length: share.boardSize }).fill(null)
              );

    const lastMove =
        pendingVariationInput?.gameState.moves.at(-1) ?? visibleMoves.at(-1);
    if (variationPath && !pendingVariationInput) {
        // a review variation's moves are numbered from 1
        const start = visibleMoves.length - variationPath.variationMoves;
        visibleMoves.slice(start).forEach((move, i) => {
            if (move.type === "play" && signMap[move.y]?.[move.x] !== 0) {
                markerMap[move.y][move.x] = { type: "label", label: String(i + 1) };
            }
        });
    } else if (share.draftKind !== "variation" && lastMove?.type === "play") {
        markerMap[lastMove.y][lastMove.x] = { type: "circle" };
    }
    // labels a move carries (SGF LB), e.g. numbers for the earlier moves its comment names
    for (const { x, y, label } of nodeInfo(reviewTree.tree, currentNodeId).labels) {
        if (markerMap[y]?.[x] !== undefined) markerMap[y][x] = { type: "label", label };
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
                share: variationPath
                    ? { ...share, gameState: { ...share.gameState, moves: visibleMoves } }
                    : share,
                vertex,
                visibleMoveCount: variationPath ? visibleMoves.length : visibleMoveCount,
            });

            if (!variation.ok) return;

            setPendingVariationInput(variation.input);
        },
        [
            getVertexFromPointer,
            pendingVariationInput,
            share,
            shareMenuOpen,
            variationPath,
            visibleMoveCount,
            visibleMoves,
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

    const goToNode = useCallback(
        (id: number | null) => {
            if (id === null) return;
            captionCommittedMoveIndexRef.current = null;
            if (reviewTree.tree.onMainLine(id)) {
                setVariationNodeId(null);
                setVisibleMoveCount(Math.max(0, reviewTree.mainIds.indexOf(id)));
            } else {
                setVariationNodeId(id);
            }
        },
        [reviewTree, setVariationNodeId]
    );

    // |< and >| jump between the start, the selected player's key moments and the end
    const previousStopId = previousStop(reviewTree, currentNodeId);
    const nextStopId = nextStop(reviewTree, currentNodeId);
    const previousNodeId = previousNode(reviewTree, currentNodeId);
    const nextNodeId = nextNode(reviewTree, currentNodeId);
    const nextLineId = nextLine(reviewTree, currentNodeId);
    const treeHasVariations = hasVariations(reviewTree);
    const hasKeyMoments = reviewTree.stops.length > 2;

    const handleJumpToStart = useCallback(
        () => goToNode(previousStopId),
        [goToNode, previousStopId]
    );
    const handlePreviousMove = useCallback(
        () => goToNode(previousNodeId),
        [goToNode, previousNodeId]
    );
    const handleNextMove = useCallback(
        () => goToNode(nextNodeId),
        [goToNode, nextNodeId]
    );
    const handleNextLine = useCallback(
        () => goToNode(nextLineId),
        [goToNode, nextLineId]
    );
    const handleJumpToEnd = useCallback(
        () => goToNode(nextStopId),
        [goToNode, nextStopId]
    );
    const currentInfo = nodeInfo(reviewTree.tree, currentNodeId);
    // on a game move with shared variations the tree leaves out: show them from the card
    const foldedHere =
        variationNodeId === null && !expandedMoves.has(visibleMoveCount) ? foldedAt(groups, visibleMoveCount) : 0;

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
                style={
                    reservedBottom > 0
                        ? { paddingBottom: reservedBottom, paddingTop: isOverlayHeader ? HEADER_BUTTON_ROOM : 0 }
                        : undefined
                }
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
                        parentGamePath={
                            share.draftKind === "variation" && share.parentShareSlug
                                ? `/shares/${share.parentShareSlug}`
                                : null
                        }
                        variationsContent={
                            groups.length === 0 ? undefined : (
                                <VariationList
                                    groups={groups}
                                    view={variationView}
                                    hasReviewLines={[...reviewLines, ...earlierReviewLines].some((l) => l.side === reviewSide)}
                                    hasSharedVariations={sharedVariations.length > 0}
                                    onToggleReview={() => updateVariationView((v) => ({ ...v, hideReview: !v.hideReview }))}
                                    onTogglePeople={() => updateVariationView((v) => ({ ...v, hidePeople: !v.hidePeople }))}
                                    onToggleItem={(key) => updateVariationView((v) => toggleHidden(v, key))}
                                    onToggleExpanded={toggleExpanded}
                                />
                            )
                        }
                        reviewContent={
                            share.sourceKind !== "game" ? undefined : (
                            <ShareReviewPanel
                                    review={review}
                                    loaded={reviewLoaded}
                                    blackPlayerName={share.blackPlayerName}
                                    whitePlayerName={share.whitePlayerName}
                                    side={reviewSide}
                                    onSideChange={setReviewSide}
                                />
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
                {!pendingVariationInput &&
                capturedVariationCaptionEntries.length === 0 ? (
                    <ReviewTreeOverlay
                        reviewTree={reviewTree}
                        currentId={currentNodeId}
                        info={currentInfo}
                        // shown as soon as the game is there, so it doesn't pop in when the review and variations load
                        showTree={share.gameState.moves.length > 0}
                        collapsed={commentCollapsed}
                        onToggleComment={() => setCommentCollapsed((c) => !c)}
                        more={foldedHere > 0 ? { count: foldedHere, onShow: () => toggleExpanded(visibleMoveCount) } : undefined}
                        onReserveBottom={setReservedBottom}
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
                    canJumpBack={previousStopId !== null}
                    canStepBack={previousNodeId !== null}
                    canStepForward={nextNodeId !== null}
                    canJumpForward={nextStopId !== null}
                    jumpsToKeyMoments={hasKeyMoments}
                    onNextLine={treeHasVariations ? handleNextLine : undefined}
                    canSwitchLine={nextLineId !== null}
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
