// Which variations of a shared game the viewer sees, and the Details → Variations list grouped by move.
// - Each variation belongs to the game move it is played instead of (a review's better line, a variation someone
//   shared) or after (a review's "what the move allows" line).
// - The viewer can hide everything the review made or everything people shared, or one variation at a time. That
//   choice is kept on this device, per game.
// - The game tree shows the review's lines and only the newest few shared variations at each move; the rest are a
//   tap away (Show all at that move).
// - Lines from earlier runs of the review are listed too, hidden from the tree until the viewer shows one.
import type { ReviewSide } from "./reviewStore";
import type { EarlierReviewLine, ReviewLineLink, SharedVariation } from "./sharedVariations";

/** Shared variations shown in the tree at one move, newest first, until the viewer asks for all of them. */
export const SHARED_PER_MOVE = 2;

export type VariationView = {
    hideReview: boolean;
    hidePeople: boolean;
    /** Keys of variations hidden one by one (`reviewLineKey`, `sharedKey`). */
    hidden: string[];
    /** Keys of earlier review runs' lines shown one by one (`earlierKey`); they are hidden otherwise. */
    shown: string[];
};

export const DEFAULT_VARIATION_VIEW: VariationView = { hideReview: false, hidePeople: false, hidden: [], shown: [] };

export function reviewLineKey(side: ReviewSide, moveNumber: number, kind: "better" | "after") {
    return `review:${side}:${moveNumber}:${kind}`;
}

export function sharedKey(slug: string) {
    return `shared:${slug}`;
}

export function earlierKey(slug: string) {
    return `earlier:${slug}`;
}

function isEarlierKey(key: string) {
    return key.startsWith("earlier:");
}

/** Whether an earlier review run's line is drawn in the tree: only once the viewer shows it. */
export function showsEarlierLine(view: VariationView, slug: string) {
    return !view.hideReview && view.shown.includes(earlierKey(slug));
}

/** The earlier review runs' lines to draw in the tree, for the player picked: the ones the viewer showed. */
export function earlierLinesInTree(lines: EarlierReviewLine[], view: VariationView, side: ReviewSide): SharedVariation[] {
    return lines.filter((line) => line.side === side && showsEarlierLine(view, line.slug));
}

/** The game move a shared variation is played instead of. */
export function sharedMoveNumber(v: SharedVariation) {
    return v.baseMoveCount + 1;
}

export type VariationItem =
    | {
          key: string;
          source: "review";
          kind: "better" | "after";
          slug: string;
          title: string | null;
          hidden: boolean;
      }
    | {
          key: string;
          source: "earlier";
          kind: "better" | "after";
          slug: string;
          title: string | null;
          /** When that run of the review finished. */
          run: string;
          hidden: boolean;
      }
    | {
          key: string;
          source: "people";
          slug: string;
          createdAt: string;
          hidden: boolean;
          /** Not in the tree only because of the per-move limit. */
          folded: boolean;
      };

export type VariationGroup = {
    moveNumber: number;
    items: VariationItem[];
    /** Shared variations at this move left out of the tree by the limit. */
    foldedCount: number;
    /** The viewer asked to see all of them at this move. */
    expanded: boolean;
};

function newestFirst(a: SharedVariation, b: SharedVariation) {
    return b.createdAt.localeCompare(a.createdAt) || a.slug.localeCompare(b.slug);
}

/** The shared variations to draw in the tree: not hidden, and at each move the newest SHARED_PER_MOVE, or all of
 * them where the viewer expanded that move. */
export function sharedVariationsInTree(
    variations: SharedVariation[],
    view: VariationView,
    expandedMoves: ReadonlySet<number> = new Set()
): SharedVariation[] {
    if (view.hidePeople) return [];
    const hidden = new Set(view.hidden);
    const taken = new Map<number, number>();
    return [...variations]
        .sort(newestFirst)
        .filter((v) => {
            if (hidden.has(sharedKey(v.slug))) return false;
            const move = sharedMoveNumber(v);
            const count = taken.get(move) ?? 0;
            if (!expandedMoves.has(move) && count >= SHARED_PER_MOVE) return false;
            taken.set(move, count + 1);
            return true;
        });
}

/** Whether the tree draws this review line. */
export function showsReviewLine(view: VariationView, side: ReviewSide, moveNumber: number, kind: "better" | "after") {
    return !view.hideReview && !view.hidden.includes(reviewLineKey(side, moveNumber, kind));
}

/** Details → Variations: the review's lines for the player picked and the shared variations, grouped by move, in
 * move order; in each group the review's lines first (better, then after), then shared ones newest first. Filtered
 * out ones are listed too, marked hidden, so they can be shown again. */
export function variationGroups({
    reviewLines,
    earlierReviewLines = [],
    sharedVariations,
    side,
    view,
    expandedMoves = new Set(),
}: {
    reviewLines: ReviewLineLink[];
    earlierReviewLines?: EarlierReviewLine[];
    sharedVariations: SharedVariation[];
    side: ReviewSide;
    view: VariationView;
    expandedMoves?: ReadonlySet<number>;
}): VariationGroup[] {
    const groups = new Map<number, VariationGroup>();
    const group = (moveNumber: number) => {
        let g = groups.get(moveNumber);
        if (!g) {
            g = { moveNumber, items: [], foldedCount: 0, expanded: expandedMoves.has(moveNumber) };
            groups.set(moveNumber, g);
        }
        return g;
    };

    for (const line of reviewLines) {
        if (line.side !== side) continue;
        const key = reviewLineKey(side, line.moveNumber, line.kind);
        group(line.moveNumber).items.push({
            key,
            source: "review",
            kind: line.kind,
            slug: line.slug,
            title: line.title,
            hidden: !showsReviewLine(view, side, line.moveNumber, line.kind),
        });
    }

    for (const line of earlierReviewLines) {
        if (line.side !== side) continue;
        group(line.moveNumber).items.push({
            key: earlierKey(line.slug),
            source: "earlier",
            kind: line.kind,
            slug: line.slug,
            title: line.title,
            run: line.run,
            hidden: !showsEarlierLine(view, line.slug),
        });
    }

    const inTree = new Set(sharedVariationsInTree(sharedVariations, view, expandedMoves).map((v) => v.slug));
    const unlimited = new Set(
        sharedVariationsInTree(sharedVariations, view, new Set(sharedVariations.map(sharedMoveNumber))).map((v) => v.slug)
    );
    for (const v of [...sharedVariations].sort(newestFirst)) {
        const g = group(sharedMoveNumber(v));
        const hidden = view.hidePeople || view.hidden.includes(sharedKey(v.slug));
        const folded = !hidden && unlimited.has(v.slug) && !inTree.has(v.slug);
        if (folded) g.foldedCount += 1;
        g.items.push({ key: sharedKey(v.slug), source: "people", slug: v.slug, createdAt: v.createdAt, hidden, folded });
    }

    for (const g of groups.values()) {
        g.items.sort((a, b) => order(a) - order(b));
    }
    return [...groups.values()].sort((a, b) => a.moveNumber - b.moveNumber);
}

function order(item: VariationItem) {
    if (item.source === "review") return item.kind === "better" ? 0 : 1;
    if (item.source === "earlier") return 2; // newest run first (the sort is stable)
    return 3; // shared ones keep their newest-first order
}

/** How many shared variations at `moveNumber` the tree leaves out because of the limit. */
export function foldedAt(groups: VariationGroup[], moveNumber: number) {
    return groups.find((g) => g.moveNumber === moveNumber)?.foldedCount ?? 0;
}

export function toggleHidden(view: VariationView, key: string): VariationView {
    if (isEarlierKey(key)) {
        return view.shown.includes(key)
            ? { ...view, shown: view.shown.filter((k) => k !== key) }
            : { ...view, shown: [...view.shown, key] };
    }
    return view.hidden.includes(key)
        ? { ...view, hidden: view.hidden.filter((k) => k !== key) }
        : { ...view, hidden: [...view.hidden, key] };
}

const STORAGE_PREFIX = "go-recorder:variation-view:";

/** The viewer's choice for this game, as saved on this device; the default for anything missing or unreadable. */
export function readVariationView(storage: Pick<Storage, "getItem"> | null, slug: string): VariationView {
    try {
        const raw = storage?.getItem(STORAGE_PREFIX + slug);
        const value: unknown = raw ? JSON.parse(raw) : null;
        if (typeof value !== "object" || value === null) return DEFAULT_VARIATION_VIEW;
        const v = value as Record<string, unknown>;
        return {
            hideReview: v.hideReview === true,
            hidePeople: v.hidePeople === true,
            hidden: Array.isArray(v.hidden) ? v.hidden.filter((k): k is string => typeof k === "string") : [],
            shown: Array.isArray(v.shown) ? v.shown.filter((k): k is string => typeof k === "string") : [],
        };
    } catch {
        return DEFAULT_VARIATION_VIEW;
    }
}

export function writeVariationView(storage: Pick<Storage, "setItem" | "removeItem"> | null, slug: string, view: VariationView) {
    try {
        if (!view.hideReview && !view.hidePeople && view.hidden.length === 0 && view.shown.length === 0) {
            storage?.removeItem(STORAGE_PREFIX + slug);
        } else {
            storage?.setItem(STORAGE_PREFIX + slug, JSON.stringify(view));
        }
    } catch {
        // storage full or blocked: the choice lasts until the page closes
    }
}
