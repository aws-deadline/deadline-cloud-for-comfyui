// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// Runs the real deadline_values.js against nodes that lay themselves out like LiteGraph's: a row for
// each slot pair, and each visible widget's height. The frontend sizes a new node for every slot
// and widget its definition has before calling nodeCreated, as LiteGraph does. Prints what each
// scenario measured as JSON, for test_value_nodes_frontend.py to check.
import { app } from "./scripts/app.js";

const SLOT = 20;
const WIDGET = 20;
const PADDING = 8;

class FakeNode {
  constructor(classType, inputs, outputs, widgets) {
    this.id = Math.floor(Math.random() * 1e6);
    this.type = classType;
    this.comfyClass = classType;
    this.inputs = inputs.map((name) => ({ name, type: "*", link: null }));
    this.outputs = outputs.map((name) => ({ name, type: "*", links: null }));
    this.widgets = widgets.map((name) => ({ name, value: name === "mode" ? "Range" : 1, options: {} }));
    this.graph = null;
    this.size = [140, 0];
    this.size = this.computeSize();
  }
  computeSize() {
    const rows = Math.max(this.inputs.length, this.outputs.length, 1) * SLOT;
    const widgets = this.widgets
      .filter((widget) => !widget.hidden)
      .reduce((height, widget) => height + (widget.computeSize?.(this.size[0])[1] ?? WIDGET), 0);
    return [210, rows + widgets + PADDING];
  }
  addCustomWidget(widget) {
    this.widgets.push(widget);
    return widget;
  }
  setSize(size) {
    if (!this.graph && this.mustBeInGraphToResize) {
      throw new Error("NullGraphError");
    }
    this.size = [...size];
  }
  setDirtyCanvas() {
    if (!this.graph) {
      throw new Error("NullGraphError: Attempted to access LGraph reference that was null");
    }
  }
}

await import("./extension/web/deadline_values.js");
const [extension] = app.extensions;
const height = (node) => ({ height: node.size[1], content: node.computeSize()[1] });
function add(node) {
  node.graph = app.graph;
  app.graph._nodes.push(node);
  node.onAdded?.(app.graph);
}

const result = {};
// A new Int Values, as the search box or the node library makes it: nodeCreated runs before the
// node is in a graph. It hides values in Range mode, so it's as tall as the widgets it shows.
const ints = new FakeNode("DeadlineIntValues", [], ["INT"], ["mode", "start", "end", "step", "values"]);
extension.nodeCreated(ints);
result.intCreated = { ...height(ints), hidden: ints.widgets.filter((w) => w.hidden).map((w) => w.name) };
add(ints);
result.intAdded = height(ints);
const texts = new FakeNode("DeadlineTextValues", [], ["STRING"], ["values"]);
extension.nodeCreated(texts);
result.textCreated = height(texts);
// A pasted, cloned or subgraphed Int Values in List mode: LiteGraph creates the node, which starts
// in Range mode, then restores its widget values and calls onConfigure.
const pasted = new FakeNode("DeadlineIntValues", [], ["INT"], ["mode", "start", "end", "step", "values"]);
extension.nodeCreated(pasted);
pasted.widgets.find((w) => w.name === "mode").value = "List";
pasted.widgets.find((w) => w.name === "values").value = "42, 7";
pasted.onConfigure?.({});
result.pastedList = { ...height(pasted), shown: pasted.widgets.filter((w) => !w.hidden && w.name !== "preview").map((w) => w.name) };
// The preview is worked out again when the widget values change, and only then.
const floats = new FakeNode("DeadlineFloatValues", [], ["FLOAT"], ["mode", "start", "end", "step", "values"]);
const set = (node, name, value) => (node.widgets.find((w) => w.name === name).value = value);
set(floats, "start", 0);
set(floats, "end", 999.99);
set(floats, "step", 0.01);
set(floats, "values", "");
extension.nodeCreated(floats);
const preview = floats.widgets.find((w) => w.name === "preview");
let drawn = null;
const ctx = { save() {}, restore() {}, measureText: (t) => ({ width: t.length }), fillText: (t) => (drawn = t) };
preview.draw(ctx, floats, 1000, 0, 20);
const firstText = drawn;
preview.draw(ctx, floats, 1000, 0, 20);
const againText = drawn;
set(floats, "end", 1.0);
preview.draw(ctx, floats, 1000, 0, 20);
result.preview = { firstText, againText, changedText: drawn };
// What's wrong with a node's values is drawn in ComfyUI's error red: the color palette's error text,
// or LiteGraph's node error color without one. A valid list is the widgets' secondary text.
globalThis.LiteGraph = { WIDGET_SECONDARY_TEXT_COLOR: "#999", NODE_ERROR_COLOUR: "#E00" };
const painted = { save() {}, restore() {}, measureText: (t) => ({ width: t.length }), fillText(t) { this.drawn = [t, this.fillStyle]; } };
const repeated = new FakeNode("DeadlineIntValues", [], ["INT"], ["mode", "start", "end", "step", "values"]);
set(repeated, "mode", "List");
set(repeated, "values", "1, 2, 1");
extension.nodeCreated(repeated);
const line = () => {
  repeated.widgets.find((w) => w.name === "preview").draw(painted, repeated, 1000, 0, 20);
  return painted.drawn;
};
result.colors = { withoutTheme: line() };
globalThis.document = { documentElement: {} };
globalThis.getComputedStyle = () => ({ getPropertyValue: (name) => (name === "--error-text" ? " #ff4444" : "") });
result.colors.withTheme = line();
set(repeated, "values", "1, 2");
result.colors.valid = line();
delete globalThis.LiteGraph;
delete globalThis.document;
delete globalThis.getComputedStyle;
console.log(JSON.stringify(result));
