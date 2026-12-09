// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// The value nodes' frontend: Int Values and Float Values show only the widgets of their mode, and
// each node shows a preview line of what it makes.
import { app, type GraphNode, type NodeWidget } from "../../scripts/app.js";
import { LIST, valuePreview, type ValuePreview } from "./value_preview.js";

const INT_VALUES = "DeadlineIntValues";
const FLOAT_VALUES = "DeadlineFloatValues";
const TEXT_VALUES = "DeadlineTextValues";
const VALUE_NODES = new Set([INT_VALUES, FLOAT_VALUES, TEXT_VALUES]);
const RANGE_WIDGETS = new Set(["start", "end", "step"]);
const VALUE_WIDGETS = ["mode", "start", "end", "step", "values"];
const PREVIEW = "preview";
const PREVIEW_TYPE = "deadline_values_preview";
const PREVIEW_HEIGHT = 20;

function classOf(node: GraphNode | null | undefined): string | undefined {
  return node?.comfyClass ?? node?.type;
}

function graphNodes(): GraphNode[] {
  return app.graph?._nodes ?? app.graph?.nodes ?? [];
}

function widgetValues(node: GraphNode): Record<string, unknown> {
  return Object.fromEntries((node.widgets ?? []).map((widget) => [widget.name, widget.value]));
}

// Each value node's last preview, with the widget values it's from. The canvas draws a node many
// times a second, and a long range takes milliseconds to work out, so it's worked out again only
// when the widgets change.
const previews = new WeakMap<GraphNode, ValuePreview & { key: string }>();

function describe(node: GraphNode): ValuePreview {
  const values = widgetValues(node);
  const key = JSON.stringify([values.mode, values.start, values.end, values.step, values.values]);
  let preview = previews.get(node);
  if (preview?.key !== key) {
    preview = { key, ...valuePreview(classOf(node) ?? "", values) };
    previews.set(node, preview);
  }
  return preview;
}

// A node's preview line, and whether it says what's wrong with the node's values.
function previewLine(node: GraphNode): { text: string; error: boolean } {
  const { count, text } = describe(node);
  return { text, error: count === null };
}

interface CanvasColors {
  WIDGET_SECONDARY_TEXT_COLOR?: string;
  NODE_SUBTEXT_SIZE?: number;
  NODE_ERROR_COLOUR?: string;
}

// The red ComfyUI shows errors in: its color palette's error text, which follows the theme, or
// else the color LiteGraph outlines a node with errors in.
function errorColor(colors: CanvasColors): string {
  const root = globalThis.document?.documentElement;
  const themed = root ? getComputedStyle(root).getPropertyValue("--error-text").trim() : "";
  return themed || colors.NODE_ERROR_COLOUR || "#E00";
}

// The preview line, drawn like a widget's secondary text, or in red when it says what's wrong. It
// follows the widgets each time it's drawn, so it's always current, and it isn't saved in the
// workflow or sent in the prompt.
function addPreview(node: GraphNode) {
  if (node.widgets?.some((widget) => widget.name === PREVIEW)) {
    return;
  }
  node.addCustomWidget({
    name: PREVIEW,
    type: PREVIEW_TYPE,
    value: "",
    serialize: false,
    options: { serialize: false },
    draw(ctx, drawn, width, y, height) {
      const colors = (globalThis as { LiteGraph?: CanvasColors }).LiteGraph ?? {};
      const line = previewLine(drawn);
      let text = line.text;
      const margin = 15;
      ctx.save();
      ctx.font = `${colors.NODE_SUBTEXT_SIZE ?? 12}px Inter, Arial, sans-serif`;
      // What's wrong with the values is in ComfyUI's error red, not a widget's secondary text.
      ctx.fillStyle = line.error ? errorColor(colors) : (colors.WIDGET_SECONDARY_TEXT_COLOR ?? "#999");
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const room = Math.max(0, width - margin * 2);
      if (ctx.measureText(text).width > room) {
        while (text.length > 1 && ctx.measureText(`${text}…`).width > room) {
          text = text.slice(0, -1);
        }
        text += "…";
      }
      ctx.fillText(text, margin, y + (height || PREVIEW_HEIGHT) / 2);
      ctx.restore();
    },
    computeSize(width?: number): [number, number] {
      return [width ?? 0, PREVIEW_HEIGHT];
    },
  });
}

// Redraws every value node's preview.
function refreshPreviews() {
  for (const node of graphNodes()) {
    if (VALUE_NODES.has(classOf(node) ?? "")) {
      node.widgets?.find((widget) => widget.name === PREVIEW)?.triggerDraw?.();
    }
  }
  graphNodes()[0]?.setDirtyCanvas(true, true);
}

// Resizes a node to the height of its visible slots and widgets, and redraws it. The frontend sizes
// a new node for every slot and widget its definition has, before nodeCreated hides some, so this
// runs at once, even before the node is in a graph: whatever records its size next, such as the
// Vue node view's layout, gets the right one.
function relayout(node: GraphNode) {
  const [width] = node.size;
  const [, height] = node.computeSize();
  node.setSize([width, height]);
  if (node.graph) {
    node.setDirtyCanvas(true, true);
  }
}

// Int Values and Float Values show start, end and step for Range, and values for List.
function showMode(node: GraphNode) {
  const list = node.widgets?.find((widget) => widget.name === "mode")?.value === LIST;
  for (const widget of node.widgets ?? []) {
    const hidden = RANGE_WIDGETS.has(widget.name) ? list : widget.name === "values" ? !list : false;
    if (widget.hidden !== hidden) {
      widget.hidden = hidden;
      if (widget.options) {
        widget.options.hidden = hidden;
      }
    }
  }
  relayout(node);
}

// Runs after a node's saved slots and widget values are restored, as when a workflow loads, or the
// node is pasted, cloned with Alt-drag or put into a subgraph, which loadedGraphNode doesn't cover.
function afterConfigure(node: GraphNode, after: () => void) {
  const onConfigure = node.onConfigure;
  node.onConfigure = function (this: GraphNode, ...args: unknown[]) {
    const result = onConfigure?.apply(this, args);
    after();
    return result;
  };
}

// Lays a new node out again once it's in a graph, which can draw it.
function relayoutWhenAdded(node: GraphNode) {
  const onAdded = node.onAdded;
  node.onAdded = function (this: GraphNode, ...args: unknown[]) {
    const result = onAdded?.apply(this, args);
    relayout(node);
    return result;
  };
}

function chain(widget: NodeWidget, after: () => void) {
  const callback = widget.callback;
  widget.callback = function (this: unknown, ...args: unknown[]) {
    const result = callback?.apply(this, args);
    after();
    return result;
  };
}

function setUpValueNode(node: GraphNode) {
  const hasMode = classOf(node) !== TEXT_VALUES;
  for (const widget of node.widgets ?? []) {
    if (!VALUE_WIDGETS.includes(widget.name)) {
      continue;
    }
    chain(widget, () => {
      if (hasMode && widget.name === "mode") {
        showMode(node);
      }
      refreshPreviews();
    });
  }
  addPreview(node);
  if (hasMode) {
    showMode(node);
    // A pasted node in List mode gets its mode only now.
    afterConfigure(node, () => showMode(node));
  } else {
    relayout(node);
  }
  relayoutWhenAdded(node);
}

app.registerExtension({
  name: "DeadlineCloud.ValueNodes",
  nodeCreated(node) {
    const classType = classOf(node);
    if (classType && VALUE_NODES.has(classType)) {
      setUpValueNode(node);
    }
  },
  loadedGraphNode(node) {
    const classType = classOf(node);
    if (classType === INT_VALUES || classType === FLOAT_VALUES) {
      showMode(node);
    }
  },
  afterConfigureGraph() {
    refreshPreviews();
  },
});
