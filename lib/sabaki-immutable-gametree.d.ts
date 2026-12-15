// Types for the parts of @sabaki/immutable-gametree this app uses (the package ships none).
declare module "@sabaki/immutable-gametree" {
    export type NodeData = Record<string, (string | number)[]>;

    export type GameTreeNode = {
        id: number;
        data: NodeData;
        parentId: number | null;
        children: GameTreeNode[];
    };

    export type Draft = {
        root: GameTreeNode;
        get(id: number): GameTreeNode | null;
        appendNode(parentId: number, data: NodeData, options?: { disableMerging?: boolean }): number | null;
    };

    export default class GameTree {
        constructor(options?: { getId?: () => number; root?: Partial<GameTreeNode> });
        root: GameTreeNode;
        get(id: number): GameTreeNode | null;
        mutate(mutator: (draft: Draft) => void): GameTree;
        onMainLine(id: number): boolean;
        getLevel(id: number): number | null;
        listMainNodes(): Iterable<GameTreeNode>;
        getSequence(id: number): Iterable<GameTreeNode>;
    }
}
