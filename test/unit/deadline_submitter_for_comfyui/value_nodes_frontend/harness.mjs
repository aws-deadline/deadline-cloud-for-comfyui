// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// Runs the real deadline_values.js against nodes that lay themselves out like LiteGraph's: a row for
// each slot pair, and each visible widget's height. The frontend sizes a new node for every slot
// and widget its definition has before calling nodeCreated, as LiteGraph does. Prints what each
// scenario measured as JSON, for test_value_nodes_frontend.py to check.
import { app } from "./scripts/app.js";

const SLOT = 20;
const WIDGET = 20;
const PADDING = 8;
const NAMES = "abcdefghijklmnop".split("");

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
  addInput(name, type) {
    const slot = { name, type, link: null };
    this.inputs.push(slot);
    return slot;
  }
  addOutput(name, type) {
    const slot = { name, type, links: null };
    this.outputs.push(slot);
    return slot;
  }
  removeInput(slot) {
    this.inputs.splice(slot, 1);
  }
  removeOutput(slot) {
    this.outputs.splice(slot, 1);
  }
  addCustomWidget(widget) {
    this.widgets.push(widget);
    return widget;
  }
  getInputNode() {
    return null;
  }
  getInputLink(slot) {
    return this.inputs[slot]?.link != null ? { origin_id: 1, origin_slot: 0, type: "INT" } : null;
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
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const height = (node) => ({ height: node.size[1], content: node.computeSize()[1] });
const slots = (node) => ({ inputs: node.inputs.map((s) => s.name), outputs: node.outputs.map((s) => `${s.name}:${s.type}`) });
function add(node) {
  node.graph = app.graph;
  app.graph._nodes.push(node);
  node.onAdded?.(app.graph);
}

const result = {};
// A new Combine Values, as the search box or the node library makes it: nodeCreated runs before
// the node is in a graph.
const combine = new FakeNode("DeadlineCombineValues", NAMES, NAMES, []);
result.combineDefined = height(combine);
extension.nodeCreated(combine);
result.combineCreated = { ...height(combine), ...slots(combine) };
add(combine);
result.combineAdded = height(combine);
// Connecting a list to a adds b, and the node grows with it.
combine.inputs[0].link = 7;
combine.onConnectionsChange?.(1, 0, true);
await settle();
result.combineConnected = { ...height(combine), ...slots(combine) };
// A workflow saved with a node taller than its slots, as an earlier build left it.
const saved = new FakeNode("DeadlineCombineValues", ["a"], ["a"], []);
extension.nodeCreated(saved);
add(saved);
saved.size = [225, 400];
extension.loadedGraphNode(saved);
result.combineLoadedTall = height(saved);
// Int Values hides values in Range mode, so it's as tall as the widgets it shows.
const ints = new FakeNode("DeadlineIntValues", [], ["INT"], ["mode", "start", "end", "step", "values"]);
extension.nodeCreated(ints);
result.intCreated = { ...height(ints), hidden: ints.widgets.filter((w) => w.hidden).map((w) => w.name) };
add(ints);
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
// The preview is worked out once for each set of widget values, not on every draw.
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
let started = performance.now();
preview.draw(ctx, floats, 1000, 0, 20);
const first = performance.now() - started;
const firstText = drawn;
started = performance.now();
for (let i = 0; i < 200; i++) preview.draw(ctx, floats, 1000, 0, 20);
const cached = (performance.now() - started) / 200;
set(floats, "end", 1.0);
preview.draw(ctx, floats, 1000, 0, 20);
result.previewCache = { first, cached, firstText, changedText: drawn };
console.log(JSON.stringify(result));
