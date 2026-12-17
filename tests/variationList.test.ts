import { describe, expect, it } from "vitest";

import type { Move } from "../components/types";
import type { EarlierReviewLine, ReviewLineLink, SharedVariation } from "../lib/sharedVariations";
import {
    DEFAULT_VARIATION_VIEW,
    SHARED_PER_MOVE,
    earlierKey,
    earlierLinesInTree,
    foldedAt,
    readVariationView,
    reviewLineKey,
    sharedKey,
    sharedVariationsInTree,
    showsReviewLine,
    toggleHidden,
    variationGroups,
    writeVariationView,
} from "../lib/variationList";

const move: Move = { type: "play", color: "B", x: 4, y: 4 };

function shared(slug: string, baseMoveCount: number, day: number): SharedVariation {
    return { slug, baseMoveCount, moves: [move], createdAt: `2026-12-${String(day).padStart(2, "0")}T00:00:00.000Z` };
}

const lines: ReviewLineLink[] = [
    { slug: "rb", side: "B", moveNumber: 5, kind: "better", title: "Missed cut" },
    { slug: "ra", side: "B", moveNumber: 5, kind: "after", title: "Missed cut" },
    { slug: "rw", side: "W", moveNumber: 8, kind: "better", title: "White's moment" },
];

// four variations played instead of move 5, one instead of move 3
const people = [shared("old", 4, 1), shared("mid", 4, 2), shared("new", 4, 3), shared("newest", 4, 4), shared("early", 2, 1)];

describe("sharedVariationsInTree", () => {
    it("keeps the newest few at each move", () => {
        const slugs = sharedVariationsInTree(people, DEFAULT_VARIATION_VIEW).map((v) => v.slug);
        expect(SHARED_PER_MOVE).toBe(2);
        expect(slugs).toEqual(["newest", "new", "early"]);
    });

    it("keeps them all at a move the viewer expanded", () => {
        const slugs = sharedVariationsInTree(people, DEFAULT_VARIATION_VIEW, new Set([5])).map((v) => v.slug);
        expect(slugs.sort()).toEqual(["early", "mid", "new", "newest", "old"]);
    });

    it("leaves out hidden ones and lets the next newest take their place", () => {
        const view = { ...DEFAULT_VARIATION_VIEW, hidden: [sharedKey("newest")] };
        expect(sharedVariationsInTree(people, view).map((v) => v.slug)).toEqual(["new", "mid", "early"]);
    });

    it("leaves them all out when people's variations are switched off", () => {
        expect(sharedVariationsInTree(people, { ...DEFAULT_VARIATION_VIEW, hidePeople: true })).toEqual([]);
    });
});

describe("showsReviewLine", () => {
    it("hides one line, or all the review's lines", () => {
        const view = { ...DEFAULT_VARIATION_VIEW, hidden: [reviewLineKey("B", 5, "after")] };
        expect(showsReviewLine(view, "B", 5, "better")).toBe(true);
        expect(showsReviewLine(view, "B", 5, "after")).toBe(false);
        expect(showsReviewLine({ ...DEFAULT_VARIATION_VIEW, hideReview: true }, "B", 5, "better")).toBe(false);
    });
});

describe("variationGroups", () => {
    it("groups by move, review lines first, then people's newest first", () => {
        const groups = variationGroups({ reviewLines: lines, sharedVariations: people, side: "B", view: DEFAULT_VARIATION_VIEW });
        expect(groups.map((g) => g.moveNumber)).toEqual([3, 5]);
        expect(groups[1].items.map((i) => i.slug)).toEqual(["rb", "ra", "newest", "new", "mid", "old"]);
        expect(groups[1].foldedCount).toBe(2);
        expect(foldedAt(groups, 5)).toBe(2);
        expect(foldedAt(groups, 3)).toBe(0);
    });

    it("lists only the picked player's review lines", () => {
        const groups = variationGroups({ reviewLines: lines, sharedVariations: [], side: "W", view: DEFAULT_VARIATION_VIEW });
        expect(groups).toEqual([
            {
                moveNumber: 8,
                foldedCount: 0,
                expanded: false,
                items: [{ key: "review:W:8:better", source: "review", kind: "better", slug: "rw", title: "White's moment", hidden: false }],
            },
        ]);
    });

    it("marks hidden ones instead of dropping them, and does not count them as folded", () => {
        const view = { ...DEFAULT_VARIATION_VIEW, hideReview: true, hidden: [sharedKey("old")] };
        const groups = variationGroups({ reviewLines: lines, sharedVariations: people, side: "B", view });
        const items = groups[1].items;
        expect(items.filter((i) => i.hidden).map((i) => i.slug)).toEqual(["rb", "ra", "old"]);
        expect(groups[1].foldedCount).toBe(1);
    });

    it("has nothing folded at an expanded move", () => {
        const groups = variationGroups({
            reviewLines: [],
            sharedVariations: people,
            side: "B",
            view: DEFAULT_VARIATION_VIEW,
            expandedMoves: new Set([5]),
        });
        expect(groups[1]).toMatchObject({ moveNumber: 5, expanded: true, foldedCount: 0 });
    });
});

describe("earlier review runs' lines", () => {
    const earlier: EarlierReviewLine[] = [
        { ...shared("e1", 4, 1), side: "B", moveNumber: 5, kind: "better", title: "Old note", run: "2026-12-01T00:00:00.000Z" },
        { ...shared("e2", 7, 1), side: "W", moveNumber: 8, kind: "better", title: null, run: "2026-12-01T00:00:00.000Z" },
    ];

    it("are listed after the latest run's lines, hidden until shown", () => {
        const groups = variationGroups({ reviewLines: lines, earlierReviewLines: earlier, sharedVariations: [], side: "B", view: DEFAULT_VARIATION_VIEW });
        expect(groups[0].items.map((i) => [i.source, i.slug, i.hidden])).toEqual([
            ["review", "rb", false],
            ["review", "ra", false],
            ["earlier", "e1", true],
        ]);
        expect(earlierLinesInTree(earlier, DEFAULT_VARIATION_VIEW, "B")).toEqual([]);
    });

    it("go in the tree once shown, for their own player, and leave with the review switch", () => {
        const view = toggleHidden(DEFAULT_VARIATION_VIEW, earlierKey("e1"));
        expect(view.shown).toEqual([earlierKey("e1")]);
        expect(earlierLinesInTree(earlier, view, "B").map((v) => v.slug)).toEqual(["e1"]);
        expect(earlierLinesInTree(earlier, view, "W")).toEqual([]);
        expect(earlierLinesInTree(earlier, { ...view, hideReview: true }, "B")).toEqual([]);
        expect(toggleHidden(view, earlierKey("e1")).shown).toEqual([]);
        const groups = variationGroups({ reviewLines: [], earlierReviewLines: earlier, sharedVariations: [], side: "B", view });
        expect(groups[0].items[0]).toMatchObject({ source: "earlier", hidden: false, title: "Old note" });
    });
});

describe("variation view storage", () => {
    function memory() {
        const data = new Map<string, string>();
        return {
            data,
            getItem: (k: string) => data.get(k) ?? null,
            setItem: (k: string, v: string) => void data.set(k, v),
            removeItem: (k: string) => void data.delete(k),
        };
    }

    it("round-trips a view per game and forgets the default", () => {
        const storage = memory();
        const view = toggleHidden({ ...DEFAULT_VARIATION_VIEW, hidePeople: true }, sharedKey("a"));
        writeVariationView(storage, "game1", view);
        expect(readVariationView(storage, "game1")).toEqual(view);
        expect(readVariationView(storage, "game2")).toEqual(DEFAULT_VARIATION_VIEW);
        writeVariationView(storage, "game1", DEFAULT_VARIATION_VIEW);
        expect(storage.data.size).toBe(0);
    });

    it("reads missing or broken fields as the default", () => {
        const storage = memory();
        storage.setItem("go-recorder:variation-view:g", "{not json");
        expect(readVariationView(storage, "g")).toEqual(DEFAULT_VARIATION_VIEW);
        storage.setItem("go-recorder:variation-view:g", JSON.stringify({ hidden: ["x", 3] }));
        expect(readVariationView(storage, "g")).toEqual({ hideReview: false, hidePeople: false, hidden: ["x"], shown: [] });
        expect(readVariationView(null, "g")).toEqual(DEFAULT_VARIATION_VIEW);
    });

    it("toggles one variation on and off", () => {
        const once = toggleHidden(DEFAULT_VARIATION_VIEW, "k");
        expect(once.hidden).toEqual(["k"]);
        expect(toggleHidden(once, "k").hidden).toEqual([]);
    });
});
