// Where each node of a game tree sits in the tree strip: x is its depth (moves from the start), y its row. The game
// is row 0; each variation takes the first row below its parent that is free over its length, so the tree stays
// short however many variations there are.
import type GameTree from "@sabaki/immutable-gametree";
import type { GameTreeNode } from "@sabaki/immutable-gametree";

export type TreeLayoutNode = {
    id: number;
    x: number;
    y: number;
    parent: { x: number; y: number } | null;
    kind: string;
    hasComment: boolean;
};

export type TreeLayout = { nodes: TreeLayoutNode[]; width: number; height: number };

/** A branch: a node and its first children, down to the end of that line. */
function chain(node: GameTreeNode) {
    const out = [node];
    let cur = node;
    while (cur.children.length > 0) {
        cur = cur.children[0];
        out.push(cur);
    }
    return out;
}

export function layoutTree(tree: GameTree): TreeLayout {
    const rows: number[] = []; // rows[r]: the last x taken in row r
    const nodes: TreeLayoutNode[] = [];
    const place = (start: GameTreeNode, x0: number, parent: { x: number; y: number } | null, minRow: number) => {
        const line = chain(start);
        const from = x0 - 1;
        const to = x0 + line.length - 1;
        let row = minRow;
        while (rows[row] !== undefined && rows[row] >= from) row += 1;
        rows[row] = to;
        let prev = parent;
        const placed: { node: GameTreeNode; x: number }[] = [];
        line.forEach((node, i) => {
            const at = { x: x0 + i, y: row };
            nodes.push({
                id: node.id,
                ...at,
                parent: prev,
                kind: node.data.GV?.[0] !== undefined ? String(node.data.GV[0]) : row === 0 ? "main" : "other",
                hasComment: node.data.C !== undefined,
            });
            placed.push({ node, x: at.x });
            prev = at;
        });
        // side branches, nearest the start first
        for (const { node, x } of placed) {
            for (const child of node.children.slice(1)) {
                place(child, x + 1, { x, y: row }, row + 1);
            }
        }
    };
    place(tree.root, 0, null, 0);
    return {
        nodes,
        width: Math.max(0, ...nodes.map((n) => n.x)) + 1,
        height: Math.max(0, ...nodes.map((n) => n.y)) + 1,
    };
}
