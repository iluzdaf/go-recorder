import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import VariationList from "../components/VariationList";
import { t } from "../lib/i18n";
import { DEFAULT_VARIATION_VIEW, variationGroups, type VariationView } from "../lib/variationList";
import type { SharedVariation } from "../lib/sharedVariations";

const shared = (slug: string, day: number): SharedVariation => ({
    slug,
    baseMoveCount: 4,
    moves: [{ type: "play", color: "B", x: 4, y: 4 }],
    createdAt: `2026-12-0${day}T00:00:00.000Z`,
});
const people = [shared("a", 1), shared("b", 2), shared("c", 3)];
const reviewLines = [{ slug: "rb", side: "B" as const, moveNumber: 5, kind: "better" as const, title: "Missed cut" }];

function render(view: VariationView = DEFAULT_VARIATION_VIEW, expanded: number[] = []) {
    const expandedMoves = new Set(expanded);
    return renderToStaticMarkup(
        <VariationList
            groups={variationGroups({ reviewLines, sharedVariations: people, side: "B", view, expandedMoves })}
            view={view}
            hasReviewLines
            hasSharedVariations
            onToggleReview={vi.fn()}
            onTogglePeople={vi.fn()}
            onToggleItem={vi.fn()}
            onToggleExpanded={vi.fn()}
        />
    );
}

describe("VariationList", () => {
    it("shows who made them as switches, then each move with its variations", () => {
        const html = render();
        expect(html).toContain(t("variationsFromReview"));
        expect(html).toContain(t("variationsFromPeople"));
        expect(html).toContain(t("moveNumber").replace("{move}", "5"));
        expect(html).toContain("Missed cut");
        expect(html).toContain('href="/shares/c"');
        expect(html).toContain('href="/shares/b"');
        // the oldest is left out of the tree by the limit, and listed once the viewer asks
        expect(html).not.toContain('href="/shares/a"');
        expect(html).toContain(t("variationShowMore").replace("{count}", "1"));
    });

    it("lists every variation at an expanded move", () => {
        const html = render(DEFAULT_VARIATION_VIEW, [5]);
        expect(html).toContain('href="/shares/a"');
        expect(html).toContain(t("variationShowFewer"));
    });

    it("keeps hidden ones listed so they can be shown again", () => {
        const html = render({ ...DEFAULT_VARIATION_VIEW, hidden: ["shared:c"] });
        expect(html).toContain('href="/shares/c"');
        expect(html).toContain(`aria-label="${t("variationShow")}"`);
        expect(html).toContain('aria-checked="true"');
    });
});
