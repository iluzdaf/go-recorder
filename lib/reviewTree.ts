// The shared game as a game tree (Sabaki's @sabaki/immutable-gametree), with a review's two lines at each key
// moment as variations: the better move, branching before the move played, and what the move played allows,
// branching after it. Moves carry SGF properties (B/W, C for a comment, N for a title), so a game loaded from an SGF
// file with its own variations and comments can use the same tree later.
import GameTree, { type GameTreeNode, type NodeData } from "@sabaki/immutable-gametree";

import type { Move, Stone } from "../components/types";
import type { PublicReview, ReviewSide } from "./reviewStore";
import type { SharedVariation } from "./sharedVariations";
import { WHY_TITLES } from "./shareReviewView";

const COLUMNS = "ABCDEFGHJKLMNOPQRSTUVWXYZ";
const SGF_LETTERS = "abcdefghijklmnopqrstuvwxyz";

export type VariationKind = "better" | "after" | "shared";

export type ReviewTree = {
    tree: GameTree;
    /** mainIds[i] is the node after i moves of the game; mainIds[0] is the root. */
    mainIds: number[];
    /** The start, each key moment of the selected player (the node of the move played), and the end. */
    stops: number[];
};

export type TreeNodeInfo = {
    kind: "main" | VariationKind;
    /** The move's number in the game, or its number within its variation (1, 2, 3...). */
    number: number;
    title: string | null;
    comment: string | null;
    /** For a move of a variation someone shared from this game: that variation's share slug. */
    sharedSlug: string | null;
    /** SGF labels (LB) on this move: numbers or letters shown on points of the board, e.g. earlier moves a comment
     * names by number. */
    labels: { x: number; y: number; label: string }[];
};

type Json = Record<string, unknown>;

function asObject(value: unknown): Json | null {
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Json) : null;
}

function asArray(value: unknown): unknown[] {
    return Array.isArray(value) ? value : [];
}

function asText(value: unknown): string | null {
    return typeof value === "string" && value.length > 0 ? value : null;
}

function asCount(value: unknown): number {
    return typeof value === "number" && Number.isInteger(value) && value > 0 ? value : 0;
}

export function sgfPoint(x: number, y: number) {
    return SGF_LETTERS[x] + SGF_LETTERS[y];
}

/** "Q8" on a board of `size` lines as x, y from the top left; null for a pass or anything unreadable. */
export function gtpToVertex(point: string, size: number): { x: number; y: number } | null {
    const match = /^([A-HJ-Z])(\d{1,2})$/.exec(point.toUpperCase());
    if (!match) return null;
    const x = COLUMNS.indexOf(match[1]);
    const y = size - Number(match[2]);
    return x >= 0 && x < size && y >= 0 && y < size ? { x, y } : null;
}

function moveData(move: Move): NodeData {
    return { [move.color]: [move.type === "play" ? sgfPoint(move.x, move.y) : ""] };
}

type ReviewMoment = {
    moveNumber: number;
    title: string | null;
    played: string | null;
    note: string | null;
    better: string[];
    after: string[];
};

export type PlacedNote = {
    /** Sentences about the move played, shown on the game move. */
    played: string;
    /** Sentences that name numbered moves of a line, shown on that line's move with the highest number named, where
     * every number they use is on the board. Indexed from 0 (move 1). */
    better: string[];
    after: string[];
};

const NUMBERED = /\b(\d{1,2}) at ([A-HJ-T]\d{1,2})\b/g;
const SECOND_BOARD = /\s*\((?:on )?(?:the )?second board\)/gi;

/**
 * Where each sentence of a moment's note fits on the game tree. The note reads as a story: what the move played did,
 * what the better move does (the better line), then what the move played allows (the line after it).
 * - A sentence that names numbered moves of a line ("1 at Q8", "2 at P2"; "(second board)" marks the line after the
 *   move played) goes in that line, on the last move it names, so its numbers are on the board.
 * - A sentence that starts "After <move played>" starts the part about the line after the move played.
 * - Any other sentence follows the one before it; the first ones stay on the move played.
 */
export function placeNote(note: string, better: string[], after: string[], played: string | null = null): PlacedNote {
    const out: PlacedNote = { played: "", better: better.map(() => ""), after: after.map(() => "") };
    const add = (text: string, sentence: string) => (text ? `${text} ${sentence}` : sentence);
    const sentences = note.match(/[^.!?]+[.!?]+["')\]]*|[^.!?]+$/g) ?? [];
    const startsAfter = played ? new RegExp(`^After ${played}\\b`, "i") : null;
    let group: "played" | "better" | "after" = "played";
    const at = { better: 0, after: 0 };

    for (const raw of sentences) {
        const onSecond = SECOND_BOARD.test(raw);
        SECOND_BOARD.lastIndex = 0;
        const sentence = raw.replace(SECOND_BOARD, "").trim();
        if (!sentence) continue;
        let line: "better" | "after" | null = null;
        let last = 0;
        for (const [, num, point] of sentence.matchAll(NUMBERED)) {
            const n = Number(num);
            const fitsBetter = !onSecond && better[n - 1] === point;
            const fitsAfter = after[n - 1] === point;
            const here = fitsBetter ? "better" : fitsAfter ? "after" : null;
            if (!here || (line && here !== line)) {
                line = null;   // a number that fits no shown line, or both lines in one sentence
                last = 0;
                break;
            }
            line = here;
            last = Math.max(last, n);
        }
        if (line && last > 0) {
            group = line;
            at[line] = Math.max(at[line], last - 1);
        } else if (startsAfter?.test(sentence) && after.length > 0) {
            group = "after";
        }
        if (group === "played") {
            out.played = add(out.played, sentence);
        } else {
            out[group][at[group]] = add(out[group][at[group]], sentence);
        }
    }
    return out;
}

function lineMoves(value: unknown, count: number): string[] {
    return asArray(value)
        .slice(0, count)
        .map((m) => asText(asObject(m)?.move) ?? "")
        .filter((m) => m.length > 0);
}

function readMoments(review: PublicReview, side: ReviewSide): ReviewMoment[] {
    const parts = review.parts[side];
    if (!parts) return [];
    const out = new Map<number, ReviewMoment>();

    for (const part of [parts.groups, parts.sente, parts.moments]) {
        for (const raw of asArray(asObject(part)?.moments)) {
            const m = asObject(raw);
            const moveNumber = m?.move_number;
            if (!m || typeof moveNumber !== "number" || !Number.isInteger(moveNumber) || out.has(moveNumber)) continue;
            const show = asObject(m.show);
            out.set(moveNumber, {
                moveNumber,
                title: asText(m.title) ?? WHY_TITLES[asText(m.why) ?? ""] ?? null,
                played: asText(m.played),
                note: asText(asObject(m.note)?.text),
                better: lineMoves(m.better_line, asCount(show?.better)),
                after: lineMoves(m.after_line, asCount(show?.after)),
            });
        }
    }

    return [...out.values()].sort((a, b) => a.moveNumber - b.moveNumber);
}

export type ReviewLine = {
    side: ReviewSide;
    /** The key moment's move number in the game. */
    moveNumber: number;
    /** better: played instead of the moment's move; after: what the move played allows, played after it. */
    kind: "better" | "after";
    title: string;
    /** The line's own moves. */
    moves: Move[];
    /** Each line move's comment, "" for none. */
    comments: string[];
    /** The moment's sentences about the move played, kept on the game move. */
    playedComment: string;
};

/** The review's lines for one player: at each key moment, the better line and what the move played allows. */
export function reviewLinesOf({
    boardSize,
    moves,
    review,
    side,
}: {
    boardSize: number;
    moves: Move[];
    review: PublicReview;
    side: ReviewSide;
}): ReviewLine[] {
    const firstColor: Stone = moves[0]?.color ?? "B";
    const toMoves = (points: string[], first: Stone) =>
        points.map((point, i): Move => {
            const color = i % 2 === 0 ? first : other(first);
            const vertex = gtpToVertex(point, boardSize);
            return vertex ? { type: "play", x: vertex.x, y: vertex.y, color } : { type: "pass", color };
        });

    return readMoments(review, side).flatMap((m): ReviewLine[] => {
        if (m.moveNumber < 1 || m.moveNumber > moves.length) return [];
        const placed = placeNote(m.note ?? "", m.better, m.after, m.played);
        const mover = colorAfter(moves, m.moveNumber - 1, firstColor);
        const base = { side, moveNumber: m.moveNumber, playedComment: placed.played };
        return [
            {
                ...base,
                kind: "better",
                // both lines belong to the moment, so they carry its title; their colour tells them apart
                title: m.title ?? "The better move",
                moves: toMoves(m.better, mover),
                comments: placed.better,
            },
            {
                ...base,
                kind: "after",
                title: m.title ?? (m.played ? `What ${m.played} allows` : "What the move played allows"),
                moves: toMoves(m.after, other(mover)),
                comments: placed.after,
            },
        ];
    });
}

function other(color: Stone): Stone {
    return color === "B" ? "W" : "B";
}

/** The color to play after `moves` (setup stones alone: Black, unless the game says otherwise). */
function colorAfter(moves: Move[], index: number, firstColor: Stone) {
    return index > 0 ? other(moves[index - 1].color) : firstColor;
}

export function buildReviewTree({
    boardSize,
    moves,
    review,
    side,
    sharedVariations = [],
    ownLine,
    showLine = () => true,
}: {
    boardSize: number;
    moves: Move[];
    review: PublicReview | null;
    side: ReviewSide;
    sharedVariations?: SharedVariation[];
    /** On a review line's own page: where the line leaves the game, and its kind, title and comments, shown on its
     * moves as on the game's page. */
    ownLine?: { from: number; kind: "better" | "after"; title: string | null; comments: string[] };
    /** Whether to draw a key moment's line; the viewer can hide them (the moment's title and comment stay). */
    showLine?: (moveNumber: number, kind: "better" | "after") => boolean;
}): ReviewTree {
    const mainIds: number[] = [];
    const momentIds: number[] = [];
    const firstColor: Stone = moves[0]?.color ?? "B";

    const tree = new GameTree().mutate((draft) => {
        mainIds.push(draft.root.id);
        for (const move of moves) {
            const id = draft.appendNode(mainIds[mainIds.length - 1], moveData(move), { disableMerging: true });
            if (id === null) break;
            mainIds.push(id);
        }

        const addLine = (
            parentId: number,
            points: string[],
            comments: string[],
            color: Stone,
            kind: VariationKind,
            title: string
        ) => {
            let parent = parentId;
            let turn = color;
            points.forEach((point, i) => {
                const vertex = gtpToVertex(point, boardSize);
                const data: NodeData = { [turn]: [vertex ? sgfPoint(vertex.x, vertex.y) : ""], GV: [kind] };
                if (i === 0) data.N = [title];
                if (comments[i]) data.C = [comments[i]];
                const id = draft.appendNode(parent, data, { disableMerging: true });
                if (id === null) return;
                parent = id;
                turn = other(turn);
            });
        };

        for (const m of review ? readMoments(review, side) : []) {
            const playedId = mainIds[m.moveNumber];
            const beforeId = mainIds[m.moveNumber - 1];
            if (playedId === undefined || beforeId === undefined) continue;

            const placed = placeNote(m.note ?? "", m.better, m.after, m.played);
            const node = draft.get(playedId);
            if (node) {
                if (m.title) node.data.N = [m.title];
                if (placed.played) node.data.C = [placed.played];
            }
            momentIds.push(playedId);

            const mover = colorAfter(moves, m.moveNumber - 1, firstColor);
            // both lines belong to the moment, so they carry its title; their colour tells them apart
            if (showLine(m.moveNumber, "better")) {
                addLine(beforeId, m.better, placed.better, mover, "better", m.title ?? "The better move");
            }
            if (showLine(m.moveNumber, "after")) {
                addLine(playedId, m.after, placed.after, other(mover), "after",
                    m.title ?? (m.played ? `What ${m.played} allows` : "What the move played allows"));
            }
        }

        if (ownLine) {
            for (let i = ownLine.from + 1; i < mainIds.length; i++) {
                const node = draft.get(mainIds[i]);
                if (!node) continue;
                node.data.GV = [ownLine.kind];
                if (i === ownLine.from + 1 && ownLine.title) node.data.N = [ownLine.title];
                const comment = ownLine.comments[i - ownLine.from - 1];
                if (comment) node.data.C = [comment];
            }
        }

        // variations people shared from this game, as grey branches; ones that start alike share their first moves
        for (const v of sharedVariations) {
            let parent = mainIds[v.baseMoveCount];
            if (parent === undefined) continue;
            v.moves.forEach((move) => {
                const data = moveData(move);
                const color = move.color;
                // follow a move already in the tree (the game's, a review line's, another shared variation's)
                const same = draft
                    .get(parent)
                    ?.children.find((c) => c.data[color]?.[0] === data[color][0]);
                if (same) {
                    parent = same.id;
                    return;
                }
                const node: NodeData = { ...data, GV: ["shared"] };
                if (draft.get(parent)?.data.GV?.[0] !== "shared") node.N = ["A shared variation"];
                node.SL = [v.slug];
                const id = draft.appendNode(parent, node, { disableMerging: true });
                if (id !== null) parent = id;
            });
        }
    });

    const last = mainIds[mainIds.length - 1];
    const stops = [mainIds[0], ...momentIds, last].filter((id, i, all) => all.indexOf(id) === i);

    return { tree, mainIds, stops };
}

/** The nodes from the root to `id`, root first. */
export function pathTo(tree: GameTree, id: number): GameTreeNode[] {
    const path: GameTreeNode[] = [];
    let node = tree.get(id);
    while (node) {
        path.unshift(node);
        node = node.parentId === null ? null : tree.get(node.parentId);
    }
    return path;
}

function nodeMove(node: GameTreeNode, boardSize: number): Move | null {
    for (const color of ["B", "W"] as const) {
        const value = node.data[color]?.[0];
        if (value === undefined) continue;
        const point = String(value);
        if (point.length !== 2) return { type: "pass", color };
        const x = SGF_LETTERS.indexOf(point[0]);
        const y = SGF_LETTERS.indexOf(point[1]);
        return x >= 0 && y >= 0 && x < boardSize && y < boardSize ? { type: "play", x, y, color } : { type: "pass", color };
    }
    return null;
}

/** The moves played to reach `id`, and how many of them are a variation's (the last ones). */
export function movesTo(tree: GameTree, id: number, boardSize: number) {
    const moves: Move[] = [];
    let variationMoves = 0;
    for (const node of pathTo(tree, id)) {
        const move = nodeMove(node, boardSize);
        if (!move) continue;
        moves.push(move);
        if (!tree.onMainLine(node.id)) variationMoves += 1;
    }
    return { moves, variationMoves };
}

export function nodeInfo(tree: GameTree, id: number): TreeNodeInfo {
    const node = tree.get(id);
    const kind = (node?.data.GV?.[0] as VariationKind | undefined) ?? "main";
    const level = tree.getLevel(id) ?? 0;
    let number = level;
    let titled = node;
    if (kind !== "main") {
        // a variation's moves all carry its title, which its first move holds
        number = 0;
        let cur = node;
        while (cur && cur.data.GV?.[0] === kind) {
            number += 1;
            titled = cur;
            cur = cur.parentId === null ? null : tree.get(cur.parentId);
        }
    }
    return {
        kind,
        number,
        title: titled?.data.N?.[0] !== undefined ? String(titled.data.N[0]) : null,
        comment: node?.data.C?.[0] !== undefined ? String(node.data.C[0]) : null,
        sharedSlug: node?.data.SL?.[0] !== undefined ? String(node.data.SL[0]) : null,
        labels: (node?.data.LB ?? []).flatMap((value) => {
            const [point, label] = String(value).split(":");
            const x = SGF_LETTERS.indexOf(point?.[0] ?? "");
            const y = SGF_LETTERS.indexOf(point?.[1] ?? "");
            return point?.length === 2 && x >= 0 && y >= 0 && label ? [{ x, y, label }] : [];
        }),
    };
}

/** How many game moves lead to `id`, counting a variation's moves from where it leaves the game. */
export function mainIndexOf({ tree, mainIds }: ReviewTree, id: number) {
    let node = tree.get(id);
    while (node && !tree.onMainLine(node.id)) {
        node = node.parentId === null ? null : tree.get(node.parentId);
    }
    return node ? mainIds.indexOf(node.id) : 0;
}

export function nextNode(rt: ReviewTree, id: number) {
    return rt.tree.get(id)?.children[0]?.id ?? null;
}

export function previousNode(rt: ReviewTree, id: number) {
    return rt.tree.get(id)?.parentId ?? null;
}

/** The next stop after `id`; from inside a variation, the next stop after the move it belongs to. */
export function nextStop(rt: ReviewTree, id: number) {
    const index = mainIndexOf(rt, id) + (rt.tree.onMainLine(id) ? 0 : 1);
    return rt.stops.find((stop) => rt.mainIds.indexOf(stop) > index && stop !== id) ?? null;
}

/** The stop before `id`; from inside a variation, back to the key moment it belongs to. */
export function previousStop(rt: ReviewTree, id: number) {
    if (!rt.tree.onMainLine(id)) {
        const index = mainIndexOf(rt, id);
        const kind = rt.tree.get(id)?.data.GV?.[0];
        // "after" lines leave the game after the moment's move; the others are played instead of it
        const moment = rt.mainIds[kind === "after" ? index : index + 1] ?? rt.mainIds[index];
        return moment ?? null;
    }
    const index = rt.mainIds.indexOf(id);
    const before = rt.stops.filter((stop) => rt.mainIds.indexOf(stop) < index);
    return before.length > 0 ? before[before.length - 1] : null;
}

/** The lines at a game move: the move itself, the lines played instead of it, then the lines after it. */
function linesAt(rt: ReviewTree, anchor: number) {
    const node = rt.tree.get(anchor);
    if (!node) return [anchor];
    const parent = node.parentId === null ? null : rt.tree.get(node.parentId);
    const instead = (parent?.children ?? []).filter((c) => c.id !== anchor && !rt.tree.onMainLine(c.id));
    const after = node.children.filter((c) => !rt.tree.onMainLine(c.id));
    // each line, then the lines that branch off it, in order along it
    const withBranches = (rootId: number): number[] => {
        const out = [rootId];
        let cur = rt.tree.get(rootId);
        while (cur) {
            for (const child of cur.children.slice(1)) out.push(...withBranches(child.id));
            cur = cur.children[0] ? rt.tree.get(cur.children[0].id) : null;
        }
        return out;
    };
    return [anchor, ...[...instead, ...after].flatMap((c) => withBranches(c.id))];
}

/** The next line to look at near `id`, cycling back to the game: from a game move, the lines played instead of it
 * and after it; from inside a line, the next of those beside it. Null when there is none. */
export function nextLine(rt: ReviewTree, id: number) {
    let anchor = id;
    let root = id;
    if (!rt.tree.onMainLine(id)) {
        let node = rt.tree.get(id);
        while (node && node.parentId !== null && !rt.tree.onMainLine(node.parentId)) node = rt.tree.get(node.parentId);
        if (!node || node.parentId === null) return null;
        root = node.id;
        const mainChild = rt.mainIds[rt.mainIds.indexOf(node.parentId) + 1];
        anchor = node.data.GV?.[0] === "after" || mainChild === undefined ? node.parentId : mainChild;
    }
    const lines = linesAt(rt, anchor);
    if (lines.length < 2) return null;
    // the line `id` is on: the nearest of them at or above it
    let on = rt.tree.get(id);
    while (on && on.id !== root && !lines.includes(on.id)) on = on.parentId === null ? null : rt.tree.get(on.parentId);
    return lines[(lines.indexOf(on?.id ?? root) + 1) % lines.length];
}

export function hasVariations(rt: ReviewTree) {
    return rt.mainIds.some((id) => (rt.tree.get(id)?.children.length ?? 0) > 1);
}

