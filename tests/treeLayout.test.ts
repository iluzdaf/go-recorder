import GameTree from "@sabaki/immutable-gametree";
import { describe, expect, it } from "vitest";

import { layoutTree } from "../lib/treeLayout";

describe("layoutTree", () => {
    it("puts the game on row 0 and gives overlapping branches their own rows", () => {
        const ids: number[] = [];
        const tree = new GameTree().mutate((draft) => {
            let parent = draft.root.id;
            for (let i = 0; i < 10; i += 1) {
                parent = draft.appendNode(parent, { B: ["aa"] }, { disableMerging: true })!;
                ids.push(parent);
            }
            // two long branches near each other, and one far away that fits back on row 1
            for (const at of [1, 2, 8]) {
                let p = ids[at];
                for (let i = 0; i < 3; i += 1) p = draft.appendNode(p, { W: ["bb"], GV: ["better"] }, { disableMerging: true })!;
            }
        });

        const layout = layoutTree(tree);
        const byRow = (y: number) => layout.nodes.filter((n) => n.y === y).map((n) => n.x);
        expect(byRow(0)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
        expect(byRow(1)).toEqual([3, 4, 5, 10, 11, 12]);
        expect(byRow(2)).toEqual([4, 5, 6]);
        expect(layout.height).toBe(3);
        expect(layout.width).toBe(13);
        expect(layout.nodes.find((n) => n.y === 2 && n.x === 4)?.parent).toEqual({ x: 3, y: 0 });
        expect(layout.nodes.every((n) => n.kind === (n.y === 0 ? "main" : "better"))).toBe(true);
    });
});
