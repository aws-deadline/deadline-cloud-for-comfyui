// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// Types for the frontend app module ComfyUI supplies at /scripts/app.js.

declare module "*/scripts/app.js" {
  export interface ToastMessage {
    severity: "success" | "info" | "warn" | "error";
    summary: string;
    detail: string;
    life?: number;
  }

  export interface SidebarTab {
    id: string;
    icon: string;
    title: string;
    tooltip: string;
    type: "custom";
    render: (element: HTMLElement) => void;
    destroy?: () => void;
  }

  export interface ExtensionManager {
    registerSidebarTab(tab: SidebarTab): void;
    toast: { add(message: ToastMessage): void };
    workflow?: {
      activeWorkflow?: {
        filename?: string;
        path?: string;
        // Unsaved changes, and whether the workflow was ever saved to a file.
        isModified?: boolean;
        isTemporary?: boolean;
      } | null;
      // The workflows open in tabs.
      openWorkflows?: { path?: string }[];
    };
    sidebarTab?: { activeSidebarTabId?: string | null };
    command: { execute(id: string): void };
  }

  export interface Command {
    id: string;
    label: string;
    icon: string;
    function: () => void;
  }

  // The parts of LiteGraph's nodes and widgets that the value nodes' extension uses.
  export interface NodeWidget {
    name: string;
    type?: string;
    value?: unknown;
    hidden?: boolean;
    serialize?: boolean;
    options?: Record<string, unknown>;
    callback?: (...args: unknown[]) => unknown;
    // Redraws a canvas widget that Vue nodes show in their own canvas.
    triggerDraw?: () => void;
    draw?(ctx: CanvasRenderingContext2D, node: GraphNode, width: number, y: number, height: number): void;
    computeSize?(width?: number): [number, number];
  }

  export interface GraphNode {
    id: number | string;
    type?: string;
    comfyClass?: string;
    title?: string;
    size: [number, number];
    widgets?: NodeWidget[];
    graph?: Graph | null;
    addCustomWidget(widget: NodeWidget): NodeWidget;
    computeSize(): [number, number];
    setSize(size: [number, number]): void;
    setDirtyCanvas(foreground: boolean, background?: boolean): void;
    // Called once the node is in a graph.
    onAdded?: (...args: unknown[]) => unknown;
    onConfigure?: (...args: unknown[]) => unknown;
  }

  export interface Graph {
    // LiteGraph's node list, which newer frontends also expose as nodes.
    _nodes?: GraphNode[];
    nodes?: GraphNode[];
  }

  export interface ComfyExtension {
    name: string;
    // Called for every node the graph creates, before a loaded node's saved slots and values are
    // restored, and for each loaded node once they are.
    nodeCreated?(node: GraphNode): void;
    loadedGraphNode?(node: GraphNode): void;
    commands?: Command[];
    menuCommands?: { path: string[]; commands: string[] }[];
    actionBarButtons?: {
      icon: string;
      label: string;
      tooltip: string;
      // Classes that the frontend adds to the button.
      class?: string;
      onClick: () => void;
    }[];
    setup?(): void;
    afterConfigureGraph?(): void;
  }

  // graphToPrompt returns the workflow in API format as output, and in UI format as workflow.
  export interface GraphPrompt {
    output: Record<string, unknown>;
    workflow: Record<string, unknown>;
  }

  export interface ComfyApp {
    extensionManager: ExtensionManager;
    // The open workflow. ComfyUI saves its extra with it.
    graph: Graph & { extra: Record<string, unknown> };
    registerExtension(extension: ComfyExtension): void;
    graphToPrompt(): Promise<GraphPrompt>;
  }

  export const app: ComfyApp;
}
