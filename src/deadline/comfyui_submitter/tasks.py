# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Plans how a workflow's lists run as Deadline Cloud tasks. A list is the values of an Int Values,
Float Values or Text Values node, the items of a core Create List, or the images that a core Load
Image (from Folder) loads. Locally, ComfyUI runs the nodes after a list once for each item, all in
one queued run, and a node that two lists meet at pairs them in order, repeating the shorter
list's last item. Combine Values makes every combination of its lists instead.

The farm renders exactly what a local run renders, split into tasks: each item, or each
combination, is a task of the job's RunWorkflow step, and its values are added to every Save
node's file name prefix, locally too, so the names match. A workflow whose lists can't be split
that way, such as lists in branches that never meet, runs as one task, as it would locally.

It doesn't import ComfyUI. The caller says which node types take or make whole lists.
"""

from __future__ import annotations

import collections
import copy
import itertools
import math
import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeGuard

from .submit import (
    SubmitError,
    _UiNodes,
    input_path,
    list_input_folders,
    without_submitter_meta,
)
from .values import (
    COMBINE_NAMES,
    COMBINE_VALUES,
    DISPLAY_NAMES,
    FLOAT_VALUES,
    INT_VALUES,
    LIST,
    MAX_VALUES,
    TEXT_VALUES,
    combinations,
    float_values,
    format_value,
    int_values,
    text_values,
)

CREATE_LIST = "CreateList"
FOLDER_LOADER = "LoadImageDataSetFromFolder"
# The images Load Image (from Folder) loads, by the end of their names in lowercase.
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
VALUE_NODES = (INT_VALUES, FLOAT_VALUES, TEXT_VALUES)
DEADLINE_NODES = (*VALUE_NODES, COMBINE_VALUES)
SOURCE_NODES = (*VALUE_NODES, CREATE_LIST, FOLDER_LOADER)
# The titles ComfyUI gives these nodes. Any other title is one the customer gave.
DEFAULT_TITLES = {
    **DISPLAY_NAMES,
    CREATE_LIST: "Create List",
    FOLDER_LOADER: "Load Image (from Folder)",
}

# OpenJD allows 16 task parameters in a step.
MAX_TASK_PARAMETERS = 16
# The most tasks a job can run. The panel shows the planning error over it.
MAX_TASKS = 10_000
# The most values OpenJD takes in a task parameter's list. A range expression can hold more.
MAX_RANGE_LIST = 1024
# The longest name of a task parameter, which file names show too.
MAX_NAME = 32
# File names are at most 255 bytes, so names give way to the values alone past this length.
MAX_SUFFIX = 100
# The most items a local run names. More than this run with ComfyUI's own names.
MAX_LOCAL_ITEMS = MAX_VALUES

# The _meta keys the submitter writes for the job template's task script, which
# test_template_script.py keeps in step with it. A workflow's own deadline_* keys are dropped.
TASK_META = "deadline_task"
TYPE_META = "deadline_type"
VALUES_META = "deadline_values"
NAMES_META = "deadline_names"
ITEMS_META = "deadline_items"
FILES_META = "deadline_files"
COMBINE_META = "deadline_combine"
# On a Save node that no list reaches: only the first task saves it, with ComfyUI's own names.
ONCE_META = "deadline_once"
# Marks the nodes the submitter adds, so a prompt it changed isn't named again.
LOCAL_META = "deadline_added"
# The line in a job template's task script that says it reads each task's values from its
# NAME=VALUE arguments. A template without it runs the workflow as one task.
TASK_VALUES_PLACEHOLDER = "TASK_VALUES = {}"
_PLACEHOLDER_LINE = re.compile(rf"^[ \t]*{re.escape(TASK_VALUES_PLACEHOLDER)}[ \t]*$", re.MULTILINE)

# The INT task parameter values OpenJD runs: on a worker, a bigger one fails the task.
_MIN_TASK_INT = -(2**63)
_MAX_TASK_INT = 2**63 - 1
# Core Create List takes up to 10 items, so a longer list is a Create List of Create Lists.
_CREATE_LIST_ITEMS = 10
_CREATE_LIST_INPUT = re.compile(r"(inputs\.)?input([0-9]{1,9})", re.ASCII)
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*", re.ASCII)
# OpenJD reads these in a STRING value as a template expression.
_EXPRESSION = re.compile(r"\{\{|\}\}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# Says whether a node type takes its inputs as whole lists, and which of its outputs are lists,
# as ComfyUI's INPUT_IS_LIST and OUTPUT_IS_LIST say.
ListIO = Callable[[str], tuple[bool, Sequence[bool]]]
# The lowest and highest value a node type's number input takes, either None for no limit, or
# None when the input isn't a number.
FieldLimits = Callable[[str, str], tuple[Any, Any] | None]


def _no_lists(class_type: str) -> tuple[bool, Sequence[bool]]:
    return False, ()


# ---------------------------------------------------------------------------------------------
# What runs: each node's runs, as the lists they follow


@dataclass(frozen=True)
class Leaf:
    """A list: one run for each of its items."""

    source: str


@dataclass(frozen=True)
class Const:
    """Something that isn't a list, wired into Combine Values: one item."""


@dataclass(frozen=True)
class Zip:
    """Lists that meet at a node, paired in order: the shorter ones repeat their last item."""

    parts: tuple[Shape, ...]


@dataclass(frozen=True)
class Product:
    """Combine Values: every combination of its lists, the first changing slowest."""

    parts: tuple[Shape, ...]


Shape = Leaf | Const | Zip | Product


class _NotSplit(Exception):
    """Why the workflow's lists can't be split into tasks that match a local run."""


@dataclass
class Source:
    """A list whose items are tasks."""

    node_id: str
    class_type: str
    # Names the node in messages, such as "Int Values #12".
    label: str
    # The task parameter's type and its value for each item, as strings.
    type: str
    values: list[str]
    # What file names show for each item.
    names: list[str]
    # A value node's values, which the task script puts in the workflow.
    items: list[Any] | None = None
    # A folder's images, as paths in the input directory.
    files: list[str] | None = None
    # The task parameter's name.
    name: str = ""

    @property
    def count(self) -> int:
        return len(self.values)


@dataclass
class TaskParameter:
    """A task parameter of the job's RunWorkflow step."""

    name: str
    type: str
    # A list of values, or an INT range expression such as "1-2000".
    range: list[Any] | str

    def definition(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type, "range": self.range}


@dataclass
class TaskPlan:
    """How a workflow runs as tasks."""

    # The workflow to submit: marked for the task script, without value nodes it doesn't split.
    workflow: dict[str, Any]
    # The number of tasks.
    count: int = 1
    parameters: list[TaskParameter] = field(default_factory=list)
    # The OpenJD combination expression, when there's more than one parameter.
    combination: str | None = None
    warnings: list[str] = field(default_factory=list)
    # The lists, in parameter order.
    sources: list[Source] = field(default_factory=list)
    # Whether the lists split into tasks, even when the job template can't run them as tasks.
    splits: bool = False
    # PAIRING_WARNING when lists run in pairs, which warnings has too, or None.
    pairing_warning: str | None = None


def _is_link(value: Any) -> TypeGuard[list[Any]]:
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], (str, int))
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def _title(node: Mapping[str, Any]) -> str:
    meta = node.get("_meta")
    title = meta.get("title") if isinstance(meta, dict) else None
    class_type = str(node.get("class_type"))
    return str(title) if title else DEFAULT_TITLES.get(class_type, class_type)


def _label(node_id: str, node: Mapping[str, Any]) -> str:
    return f"{_title(node)} #{node_id}"


def _renamed_title(node: Mapping[str, Any]) -> str | None:
    """The title the customer gave a node, if they renamed it."""
    meta = node.get("_meta")
    title = meta.get("title") if isinstance(meta, dict) else None
    default = DEFAULT_TITLES.get(str(node.get("class_type")))
    if not isinstance(title, str) or not title.strip() or title == default:
        return None
    return title.strip()


def _identifier(text: str) -> str:
    """text as an OpenJD identifier, which file names show too: letters, digits and _."""
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")[:MAX_NAME].rstrip("_")
    return "_" + name[: MAX_NAME - 1] if name[:1].isdigit() else name


class _Sizes:
    """How many runs each shape makes, from its lists' item counts, remembered per workflow."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self._memo: dict[Shape, int] = {}

    def __call__(self, shape: Shape) -> int:
        if isinstance(shape, Leaf):
            return self.counts[shape.source]
        if isinstance(shape, Const):
            return 1
        if shape not in self._memo:
            sizes = [self(part) for part in shape.parts]
            self._memo[shape] = max(sizes) if isinstance(shape, Zip) else math.prod(sizes)
        return self._memo[shape]


def _indices(shape: Shape, run: int, out: dict[str, int], size: _Sizes) -> bool:
    """
    Adds the item of each list that a run uses to out. False when a list would need two different
    items in the same run.
    """
    if isinstance(shape, Leaf):
        return out.setdefault(shape.source, run) == run
    if isinstance(shape, Const):
        return True
    if isinstance(shape, Zip):
        return all(_indices(part, min(run, size(part) - 1), out, size) for part in shape.parts)
    for part in reversed(shape.parts):
        count = size(part)
        if not _indices(part, run % count, out, size):
            return False
        run //= count
    return True


def _leaves(shape: Shape) -> list[str]:
    """The lists in a shape, in order, as often as they're in it."""
    if isinstance(shape, Leaf):
        return [shape.source]
    if isinstance(shape, Const):
        return []
    return [source for part in shape.parts for source in _leaves(part)]


def _zip(shapes: Iterable[Shape]) -> Shape | None:
    """Lists meeting at a node. Nested pairings flatten, and the same one counts once."""
    parts: list[Shape] = []
    for shape in shapes:
        for part in shape.parts if isinstance(shape, Zip) else (shape,):
            if part not in parts:
                parts.append(part)
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else Zip(tuple(parts))


# ---------------------------------------------------------------------------------------------
# Reading the workflow


def _folder_images(directory: Path) -> list[str]:
    """
    The images Load Image (from Folder) loads from a folder, in the order it loads them: the
    order the file system lists them in, which ComfyUI doesn't sort.
    """
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return [name for name in names if name.lower().endswith(IMAGE_EXTENSIONS)]


def _image_names(files: list[str]) -> list[str]:
    """
    What file names and Deadline Cloud monitor show for each image: its file name without its
    extension, or with it when another image has the same name. Each is unique, and OpenJD can
    hold it.
    """
    stems = [os.path.splitext(name)[0] or name for name in files]
    counts = collections.Counter(stems)
    names = [stem if counts[stem] == 1 else name for stem, name in zip(stems, files)]
    safe = [_CONTROL.sub("_", _EXPRESSION.sub("_", name))[:200] or "_" for name in names]
    seen: set[str] = set()
    unique = []
    for number, name in enumerate(safe, start=1):
        if name in seen:
            name = f"{name}-{number}"
        seen.add(name)
        unique.append(name)
    return unique


class _Analyzer:
    """Works out how many runs each node of an API workflow makes, and from which lists."""

    def __init__(
        self,
        workflow: dict[str, Any],
        input_dir: Path | None,
        list_io: ListIO | None,
        ui_workflow: Any = None,
    ):
        self.workflow = workflow
        # The UI-format workflow, which keeps a node's title only when the customer changed it.
        self.ui = _UiNodes(ui_workflow) if isinstance(ui_workflow, dict) else None
        self.input_dir = Path(os.path.abspath(input_dir)) if input_dir else None
        self.list_io = list_io or _no_lists
        self.sources: dict[str, Source] = {}
        self.size = _Sizes()
        # The Combine Values node each combination comes from, to name it in messages.
        self.combines: dict[Shape, str] = {}
        self.warnings: list[str] = []
        self.shapes: dict[str, Shape | None] = {}
        self.visiting: set[str] = set()
        self._folders: dict[Path, Any] | None = None
        # Each node's consumers, by output: (consumer, input name), in workflow order.
        self.consumers: dict[tuple[str, int], list[tuple[str, str]]] = {}
        for node_id, node in workflow.items():
            for key, value in (node.get("inputs") or {}).items():
                if _is_link(value):
                    self.consumers.setdefault((str(value[0]), value[1]), []).append(
                        (str(node_id), key)
                    )

    # Lists

    def _literal_inputs(self, node_id: str, node: dict[str, Any], names: Iterable[str]) -> None:
        for name in names:
            if _is_link((node.get("inputs") or {}).get(name)):
                raise _NotSplit(
                    f"the {name} of {_label(node_id, node)} is wired from another node, so its "
                    "values aren't known until it runs"
                )

    def value_source(self, node_id: str, node: dict[str, Any]) -> Source:
        """A value node's list. Raises SubmitError when its values are invalid."""
        inputs = node.get("inputs") or {}
        class_type = node["class_type"]
        if class_type == TEXT_VALUES:
            used: tuple[str, ...] = ("values",)
        elif inputs.get("mode") == LIST:
            used = ("mode", "values")
        else:
            used = ("mode", "start", "end", "step")
        self._literal_inputs(node_id, node, used)
        try:
            if class_type == INT_VALUES:
                items: list[Any] = int_values(*(inputs.get(name) for name in _NUMBER_INPUTS))
            elif class_type == FLOAT_VALUES:
                items = float_values(*(inputs.get(name) for name in _NUMBER_INPUTS))
            else:
                items = text_values(inputs.get("values"))
        except ValueError as e:
            raise SubmitError(f"{e} See {_label(node_id, node)}.") from None
        label = _label(node_id, node)
        if class_type == TEXT_VALUES:
            # Text values are named by their line: the prompts would make long names.
            numbers = [str(number) for number in range(1, len(items) + 1)]
            return Source(node_id, class_type, label, "INT", numbers, numbers, items)
        shown = [format_value(item) for item in items]
        # A float is a STRING task parameter, so Deadline Cloud monitor shows it as written, with
        # its decimal point, as in cfg=5.0, however the service would write a FLOAT. OpenJD runs
        # INT values that fit in 64-bit signed integers, so bigger seeds are STRING too.
        fits = class_type == INT_VALUES and all(
            _MIN_TASK_INT <= item <= _MAX_TASK_INT for item in items
        )
        kind = "INT" if fits else "STRING"
        return Source(node_id, class_type, label, kind, shown, list(shown), items)

    def create_list_source(self, node_id: str, node: dict[str, Any]) -> Source:
        inputs = node.get("inputs") or {}
        keys = [key for key in inputs if _CREATE_LIST_INPUT.fullmatch(str(key))]
        if not keys:
            raise _NotSplit(f"{_label(node_id, node)} has no items")
        for key in keys:
            value = inputs[key]
            if _is_link(value) and self.output_shape(str(value[0]), value[1]) is not None:
                raise _NotSplit(f"{_label(node_id, node)} puts lists together")
        numbers = [str(number) for number in range(1, len(keys) + 1)]
        return Source(node_id, CREATE_LIST, _label(node_id, node), "INT", numbers, numbers)

    def folder_source(self, node_id: str, node: dict[str, Any]) -> Source:
        self._literal_inputs(node_id, node, ("folder",))
        folder = (node.get("inputs") or {}).get("folder")
        label = f"{_title(node)} #{node_id}"
        directory = input_path(self.input_dir, folder) if self.input_dir else None
        if directory is None or self.input_dir is None or not directory.is_dir():
            raise _NotSplit(f"the folder of {label} isn't in ComfyUI's input folder")
        if self._folders is None:
            self._folders = list_input_folders(self.workflow, self.input_dir)
        listing = self._folders.get(directory)
        if listing is None:
            # input_folders leaves out a folder that leads outside the input folder.
            raise _NotSplit(
                f"the folder of {label} leads outside ComfyUI's input folder, so it isn't attached"
            )
        if listing.too_big:
            raise _NotSplit(f"the folder of {label} is too big to attach: it {listing.too_big}")
        attached = {path.name for path in listing.files if path.parent == directory}
        loaded = _folder_images(directory)
        images = [name for name in loaded if name in attached]
        if not images:
            raise _NotSplit(f"the folder of {label} has no images to attach")
        if len(images) < len(loaded):
            self.warnings.append(
                f"{len(loaded) - len(images)} images in the folder of {label} lead outside "
                "ComfyUI's input folder, so they aren't attached or run on Deadline Cloud."
            )
        # Relative to the input directory, which the job maps, however the workflow names it.
        relative = directory.relative_to(self.input_dir).as_posix()
        files = [f"{relative}/{name}" for name in images]
        names = _image_names(images)
        if len(names) > MAX_RANGE_LIST:
            # OpenJD lists at most 1,024 strings, so a bigger folder's tasks are numbered.
            numbers = [str(number) for number in range(1, len(names) + 1)]
            return Source(node_id, FOLDER_LOADER, label, "INT", numbers, names, files=files)
        return Source(node_id, FOLDER_LOADER, label, "STRING", list(names), names, files=files)

    # Shapes

    def output_shape(self, node_id: str, output: int) -> Shape | None:
        """The runs that one of a node's outputs makes, or None when it isn't a list."""
        node = self.workflow.get(node_id)
        if not isinstance(node, dict):
            return None
        class_type = str(node.get("class_type"))
        if class_type not in (*SOURCE_NODES, COMBINE_VALUES):
            _, outputs = self.list_io(class_type)
            if output < len(outputs) and outputs[output]:
                raise _NotSplit(
                    f"{_label(node_id, node)} makes a list that Deadline Cloud doesn't know the "
                    "items of"
                )
        return self.node_shape(node_id)

    def node_shape(self, node_id: str) -> Shape | None:
        """
        The runs a node makes. The nodes before it are worked out first, from the furthest back,
        without recursion, so a long chain of nodes doesn't reach Python's recursion limit.
        """
        stack = [(node_id, False)]
        while stack:
            current, inputs_done = stack.pop()
            if current in self.shapes:
                continue
            if inputs_done:
                self.visiting.discard(current)
                self.shapes[current] = self._node_shape(current, self.workflow[current])
                continue
            # A node whose inputs are still being worked out is one this node comes before.
            if current in self.visiting:
                raise _NotSplit(f"node #{current} is in a loop")
            self.visiting.add(current)
            stack.append((current, True))
            for value in (self.workflow[current].get("inputs") or {}).values():
                if _is_link(value):
                    upstream = str(value[0])
                    if (
                        isinstance(self.workflow.get(upstream), dict)
                        and upstream not in self.shapes
                    ):
                        if upstream in self.visiting:
                            raise _NotSplit(f"node #{upstream} is in a loop")
                        stack.append((upstream, False))
        return self.shapes[node_id]

    def _node_shape(self, node_id: str, node: dict[str, Any]) -> Shape | None:
        class_type = str(node.get("class_type"))
        inputs = node.get("inputs") or {}
        source = None
        if class_type in VALUE_NODES:
            source = self.value_source(node_id, node)
        elif class_type == CREATE_LIST:
            source = self.create_list_source(node_id, node)
        elif class_type == FOLDER_LOADER:
            source = self.folder_source(node_id, node)
        if source is not None:
            self.sources[node_id] = source
            self.size.counts[node_id] = source.count
            return Leaf(node_id)
        if class_type == COMBINE_VALUES:
            parts: list[Shape] = []
            for name in COMBINE_NAMES:
                value = inputs.get(name)
                if _is_link(value):
                    shape = self.output_shape(str(value[0]), value[1])
                    parts.append(Const() if shape is None else shape)
            if not parts:
                raise _NotSplit(f"{_label(node_id, node)} has no lists")
            if len(parts) == 1:
                return parts[0]
            product = Product(tuple(parts))
            self.combines.setdefault(product, node_id)
            return product
        shapes = [
            shape
            for value in inputs.values()
            if _is_link(value) and (shape := self.output_shape(str(value[0]), value[1])) is not None
        ]
        takes_lists, _ = self.list_io(class_type)
        if takes_lists and shapes:
            raise _NotSplit(f"{_label(node_id, node)} takes a whole list at once")
        return _zip(shapes)

    def literal_fields(
        self, node_id: str, output: int = 0, depth: int = 0
    ) -> Iterable[tuple[str, str]]:
        """
        The (node, input) pairs that the task script writes a value node's values into: what it
        connects to, followed through the Combine Values that the task script replaces.
        """
        for consumer, key in self.consumers.get((node_id, output), []):
            node = self.workflow.get(consumer) or {}
            if node.get("class_type") == COMBINE_VALUES and key in COMBINE_NAMES:
                if self.shapes.get(consumer) is not None and depth < 32:
                    yield from self.literal_fields(consumer, COMBINE_NAMES.index(key), depth + 1)
            else:
                yield consumer, key

    # Names

    def renamed_title(self, node_id: str, node: Mapping[str, Any]) -> str | None:
        """
        The title the customer gave a node, if they renamed it. The UI-format workflow keeps a
        title only when it isn't the node's own, which a localized frontend translates, so a
        Create List called Crear lista in Spanish isn't renamed. Without it, the title is compared
        with the English one.
        """
        ui_node = self.ui.find(node_id) if self.ui is not None else None
        if ui_node is None:
            return _renamed_title(node)
        if not isinstance(ui_node.get("title"), str) or not ui_node["title"].strip():
            return None
        meta = node.get("_meta")
        title = meta.get("title") if isinstance(meta, dict) else None
        return (title if isinstance(title, str) and title.strip() else ui_node["title"]).strip()

    def field_name(self, node_id: str, output: int = 0, depth: int = 0) -> str | None:
        """The input field that a node's output connects to, followed through Combine Values."""
        for consumer, key in self.consumers.get((node_id, output), []):
            node = self.workflow.get(consumer) or {}
            if node.get("class_type") == COMBINE_VALUES and key in COMBINE_NAMES and depth < 32:
                name = self.field_name(consumer, COMBINE_NAMES.index(key), depth + 1)
                if name:
                    return name
            elif not str(key).startswith("filename_prefix"):
                return str(key)
        return None

    def name_sources(self, order: list[str]) -> None:
        """Names each list's task parameter: its node's given title, or the field it changes."""
        taken: set[str] = set()
        fallback = {
            INT_VALUES: "int",
            FLOAT_VALUES: "float",
            TEXT_VALUES: "text",
            CREATE_LIST: "item",
            FOLDER_LOADER: "image",
        }
        for node_id in order:
            source = self.sources[node_id]
            node = self.workflow[node_id]
            title = self.renamed_title(node_id, node)
            name = _identifier(title) if title else ""
            name = name or _identifier(self.field_name(node_id) or "")
            name = name or fallback[source.class_type]
            unique, number = name, 2
            while unique in taken:
                suffix = f"_{number}"
                unique, number = name[: MAX_NAME - len(suffix)] + suffix, number + 1
            taken.add(unique)
            source.name = unique


_NUMBER_INPUTS = ("mode", "start", "end", "step", "values")


@dataclass
class _Analysis:
    analyzer: _Analyzer
    # All the runs the Save nodes make, when they can be split into tasks.
    shape: Shape | None = None
    # Why they can't, or None.
    reason: str | None = None
    # The lists, in task parameter order.
    order: list[str] = field(default_factory=list)
    count: int = 1
    # The Save nodes that no list reaches, which a local run saves once, and the job's first task.
    once: list[str] = field(default_factory=list)


def _saves(workflow: Mapping[str, Any]) -> list[str]:
    """The nodes that save files with a file name prefix, such as Save Image."""
    return [
        str(node_id)
        for node_id, node in workflow.items()
        if isinstance(node, dict) and "filename_prefix" in (node.get("inputs") or {})
    ]


def _analyze(
    workflow: dict[str, Any],
    input_dir: Path | None,
    list_io: ListIO | None,
    max_items: int,
    ui_workflow: Any = None,
) -> _Analysis:
    """
    Works out whether the lists that reach the Save nodes split into tasks that match a local
    run. Raises SubmitError for a value node whose values are invalid.
    """
    analyzer = _Analyzer(workflow, input_dir, list_io, ui_workflow)
    analysis = _Analysis(analyzer)
    saves = _saves(workflow)
    try:
        shapes = {save: analyzer.node_shape(save) for save in saves}
        listed = {save: shape for save, shape in shapes.items() if shape is not None}
        if not listed:
            return analysis
        analysis.once = [save for save in saves if shapes[save] is None]
        shape = _zip(listed.values())
        assert shape is not None
        size = analyzer.size
        count = size(shape)
        for save, save_shape in listed.items():
            if size(save_shape) != count:
                raise _NotSplit(
                    f"{_label(save, workflow[save])} saves {size(save_shape):,} times and "
                    f"the workflow's lists make {count:,} runs, as happens with lists in "
                    "branches that never meet"
                )
        order = list(dict.fromkeys(_leaves(shape)))
        analyzer.name_sources(order)
        if count <= max_items:
            sources = analyzer.sources
            seen: set[tuple[str, ...]] = set()
            for run in range(count):
                items: dict[str, int] = {}
                if not _indices(shape, run, items, size):
                    raise _NotSplit(
                        "a list is used with two different items in the same run, such as "
                        "directly and through Combine Values"
                    )
                # A task finds its items by their values, and names its files by them, so two
                # tasks with the same values would write files with the same names, where a local
                # run numbers them. It also tells the first task, which alone saves the Save nodes
                # that no list reaches, from any other.
                values = tuple(sources[source].values[items[source]] for source in order)
                if values in seen:
                    shown = ", ".join(
                        f"{sources[source].name}={value}" for source, value in zip(order, values)
                    )
                    raise _NotSplit(
                        f"two of its tasks would have the same values ({shown}), and so files "
                        "with the same names"
                    )
                seen.add(values)
    except _NotSplit as e:
        analysis.reason = str(e)
        return analysis
    analysis.shape, analysis.order, analysis.count = shape, order, count
    return analysis


# ---------------------------------------------------------------------------------------------
# Task parameters


def _range(values: list[str], source: Source) -> list[Any] | str:
    """
    A list's task parameter range: a list, or for more than OpenJD lists, a range expression.
    Raises SubmitError when it can't be either.
    """
    kind = source.type
    if len(values) <= MAX_RANGE_LIST:
        if kind == "INT":
            return [int(value) for value in values]
        return list(values)
    numbers = [int(value) for value in values] if kind == "INT" else []
    step = numbers[1] - numbers[0] if len(numbers) > 1 else 0
    if step and all(b - a == step for a, b in itertools.pairwise(numbers)):
        return f"{numbers[0]}-{numbers[-1]}" + (f":{step}" if step != 1 else "")
    limit = f"{MAX_RANGE_LIST:,}"
    if values != source.values:
        # Paired with a longer list, or listed task by task.
        raise SubmitError(
            f"{source.label} is paired with other lists in {len(values):,} tasks, and Deadline "
            f"Cloud can pair lists in at most {limit} tasks. Combine the lists with Combine "
            f"Values, or use at most {limit} values."
        )
    if source.class_type == INT_VALUES:
        advice = f"Use Range mode, or at most {limit} values."
    elif source.class_type == FOLDER_LOADER:
        advice = f"Use a folder of at most {limit} images."
    else:
        advice = f"Use at most {limit} values."
    raise SubmitError(
        f"{source.label} has {len(values):,} values, and Deadline Cloud lists at most {limit} "
        f"values of a list in tasks. {advice}"
    )


def _expression(
    shape: Shape,
    sources: Mapping[str, Source],
    ranges: dict[str, list[str]],
    size: _Sizes,
    pad: int = 0,
) -> str | None:
    """
    The OpenJD combination expression for a shape, filling in each list's values in ranges, or
    None when it can't say it compactly.
    """
    if isinstance(shape, Leaf):
        values = sources[shape.source].values
        ranges[shape.source] = values + values[-1:] * (pad - len(values))
        return sources[shape.source].name
    if isinstance(shape, Const):
        return ""
    if isinstance(shape, Product):
        if pad > size(shape):
            return None
        parts: list[Shape] = []
        for part in shape.parts:
            parts.extend(part.parts if isinstance(part, Product) else (part,))
        texts = [_expression(part, sources, ranges, size) for part in parts]
        if any(text is None for text in texts):
            return None
        return " * ".join(text for text in texts if text)
    if pad > size(shape):
        return None
    count = size(shape)
    texts = [_expression(part, sources, ranges, size, count) for part in shape.parts]
    if any(text is None for text in texts):
        return None
    shown = [text for text in texts if text]
    return shown[0] if len(shown) == 1 else "(" + ", ".join(shown) + ")"


def _parameters(analysis: _Analysis) -> tuple[list[TaskParameter], str | None]:
    """The task parameters and their combination. Raises SubmitError over OpenJD's limits."""
    shape = analysis.shape
    assert shape is not None
    sources = analysis.analyzer.sources
    ranges: dict[str, list[str]] = {}
    leaves = _leaves(shape)
    size = analysis.analyzer.size
    expression = (
        _expression(shape, sources, ranges, size) if len(leaves) == len(set(leaves)) else None
    )
    if expression is None:
        # Every task's values, listed: OpenJD pairs the lists in order.
        ranges = {node_id: [] for node_id in analysis.order}
        for run in range(analysis.count):
            items: dict[str, int] = {}
            _indices(shape, run, items, size)
            for node_id in analysis.order:
                ranges[node_id].append(sources[node_id].values[items[node_id]])
        names = [sources[node_id].name for node_id in analysis.order]
        expression = names[0] if len(names) == 1 else "(" + ", ".join(names) + ")"
    parameters = [
        TaskParameter(
            sources[node_id].name,
            sources[node_id].type,
            _range(ranges[node_id], sources[node_id]),
        )
        for node_id in analysis.order
    ]
    return parameters, expression if len(parameters) > 1 else None


def name_suffix(names: Sequence[tuple[str, str]]) -> str:
    """
    What a task's values add to each Save node's file name prefix, such as _seed-1_cfg-6.5. The
    job template's task script makes the same.
    """
    suffix = "".join(f"_{name}-{value}" for name, value in names)
    if len(suffix) > MAX_SUFFIX:
        suffix = "_items-" + "-".join(value for _, value in names)
    return suffix


def run_names(analysis: _Analysis) -> list[list[tuple[str, str]]]:
    """Each run's list names and values, in task parameter order."""
    assert analysis.shape is not None
    sources = analysis.analyzer.sources
    runs = []
    for run in range(analysis.count):
        items: dict[str, int] = {}
        _indices(analysis.shape, run, items, analysis.analyzer.size)
        runs.append([(sources[s].name, sources[s].names[items[s]]) for s in analysis.order])
    return runs


# ---------------------------------------------------------------------------------------------
# The workflow that's submitted


def _create_lists(items: Sequence[Any], root: str, title: str, workflow: dict[str, Any]) -> None:
    """
    Adds core Create List nodes to workflow that output items as a list, with the last one as
    root. Create List takes up to 10 items, so a longer list is a Create List of Create Lists.
    """
    number = 0

    def add(chunk: Sequence[Any], node_id: str) -> None:
        nonlocal number
        if len(chunk) <= _CREATE_LIST_ITEMS:
            parts: list[Any] = list(chunk)
        else:
            size = math.ceil(len(chunk) / _CREATE_LIST_ITEMS)
            parts = []
            for start in range(0, len(chunk), size):
                number += 1
                child = f"{root}_list{number}"
                add(chunk[start : start + size], child)
                parts.append([child, 0])
        workflow[node_id] = {
            "class_type": CREATE_LIST,
            "inputs": {f"inputs.input{i}": part for i, part in enumerate(parts)},
            # Marked so the extension doesn't name a run of it again, on a worker that has it.
            "_meta": {"title": title, LOCAL_META: True},
        }

    add(list(items), root)


def _value_items(analyzer: _Analyzer, node_id: str) -> list[Any]:
    """A value node's values, for a Create List that holds them. Raises SubmitError."""
    node = analyzer.workflow[node_id]
    try:
        source = analyzer.sources.get(node_id) or analyzer.value_source(node_id, node)
    except _NotSplit as e:
        raise SubmitError(
            f"Deadline Cloud can't run this workflow, since {e}. Type the node's values on it."
        ) from None
    assert source.items is not None
    return source.items


def _combine_columns(analyzer: _Analyzer, node_id: str, depth: int = 0) -> dict[int, list[Any]]:
    """
    The values of each of a Combine Values node's outputs, when its lists are value nodes or other
    Combine Values. Raises SubmitError.
    """
    node = analyzer.workflow[node_id]
    lists: dict[int, list[Any]] = {}
    for index, name in enumerate(COMBINE_NAMES):
        value = (node.get("inputs") or {}).get(name)
        if not _is_link(value):
            continue
        upstream = analyzer.workflow.get(str(value[0])) or {}
        if upstream.get("class_type") in VALUE_NODES:
            lists[index] = _value_items(analyzer, str(value[0]))
        elif upstream.get("class_type") == COMBINE_VALUES and depth < 32:
            columns = _combine_columns(analyzer, str(value[0]), depth + 1)
            lists[index] = columns.get(value[1], [])
        else:
            raise SubmitError(
                f"{_label(node_id, node)} combines a list that isn't from Int Values, Float "
                "Values, Text Values or Combine Values, so Deadline Cloud can't run it as one "
                "task without the node."
            )
    return dict(zip(lists, combinations(list(lists.values()))))


def _replace_value_nodes(analyzer: _Analyzer, keep: Iterable[str]) -> None:
    """
    Replaces the value nodes and Combine Values that aren't in keep with core Create List nodes
    that hold the same values, so workers don't need the Deadline Cloud nodes to run them. Nodes
    nothing uses are removed. Raises SubmitError.
    """
    workflow = analyzer.workflow
    kept = set(keep)
    replaced = [
        node_id
        for node_id, node in workflow.items()
        if node.get("class_type") in DEADLINE_NODES and node_id not in kept
    ]
    # Combine Values first, while the value nodes it reads are still there.
    replaced.sort(key=lambda node_id: workflow[node_id]["class_type"] != COMBINE_VALUES)
    columns = {
        node_id: _combine_columns(analyzer, node_id)
        for node_id in replaced
        if workflow[node_id]["class_type"] == COMBINE_VALUES
        and any(analyzer.consumers.get((node_id, i)) for i in range(len(COMBINE_NAMES)))
    }
    items = {
        node_id: _value_items(analyzer, node_id)
        for node_id in replaced
        if workflow[node_id]["class_type"] in VALUE_NODES and analyzer.consumers.get((node_id, 0))
    }
    for node_id in replaced:
        node = workflow.pop(node_id)
        title = _title(node)
        if node_id in items:
            # The Create List takes the node's ID, so what it connects to stays connected.
            _create_lists(items[node_id], node_id, title, workflow)
        for index, values in columns.get(node_id, {}).items():
            consumers = analyzer.consumers.get((node_id, index))
            if not consumers:
                continue
            root = f"{node_id}_{COMBINE_NAMES[index]}"
            _create_lists(values, root, f"{title} {COMBINE_NAMES[index]}", workflow)
            for consumer, key in consumers:
                if consumer in workflow:
                    workflow[consumer]["inputs"][key] = [root, 0]
    # A value node that only a replaced Combine Values used leaves a Create List nothing uses.
    while True:
        used = {
            str(value[0])
            for node in workflow.values()
            for value in (node.get("inputs") or {}).values()
            if _is_link(value)
        }
        unused = [
            node_id
            for node_id, node in workflow.items()
            if (node.get("_meta") or {}).get(LOCAL_META) and node_id not in used
        ]
        if not unused:
            return
        for node_id in unused:
            del workflow[node_id]


def _mark(analysis: _Analysis) -> None:
    """Marks the lists and Combine Values that the task script splits, with each task's values."""
    workflow = analysis.analyzer.workflow
    sources = analysis.analyzer.sources
    for node_id in analysis.order:
        source = sources[node_id]
        meta = workflow[node_id].setdefault("_meta", {})
        meta.update(
            {
                TASK_META: source.name,
                TYPE_META: source.type,
                VALUES_META: source.values,
                NAMES_META: source.names,
            }
        )
        if source.items is not None:
            meta[ITEMS_META] = source.items
        if source.files is not None:
            meta[FILES_META] = source.files
    for node_id in _combined(analysis):
        workflow[node_id].setdefault("_meta", {})[COMBINE_META] = True
    for node_id in analysis.once:
        workflow[node_id].setdefault("_meta", {})[ONCE_META] = True


def _combined(analysis: _Analysis) -> list[str]:
    """The Combine Values nodes that the split lists go through."""
    return [
        node_id
        for node_id, shape in analysis.analyzer.shapes.items()
        if analysis.analyzer.workflow[node_id].get("class_type") == COMBINE_VALUES
        and shape is not None
    ]


# The panel's warning, in the side panel and the quick submit popover, when lists run in pairs.
PAIRING_WARNING = (
    "Your lists are matched one to one (first with first, second with second), not in every "
    "combination. To run every combination, connect them through a Combine Values custom node."
)


def _runs_in_pairs(shape: Shape, size: _Sizes) -> bool:
    """
    Whether two or more lists meet outside Combine Values, where ComfyUI pairs them in order
    rather than making every combination. This is the one place that decides when the panel
    warns, such as only when their lengths differ.
    """
    if isinstance(shape, Zip):
        return True
    if isinstance(shape, Product):
        return any(_runs_in_pairs(part, size) for part in shape.parts)
    return False


def _check_limits(analysis: _Analysis, limits: FieldLimits) -> None:
    """
    Refuses a value outside the limits of a field the task script writes it into. A local run
    passes it through a link, which ComfyUI doesn't check, but a worker checks the value the task
    script writes. Raises SubmitError.
    """
    analyzer = analysis.analyzer
    for node_id in analysis.order:
        source = analyzer.sources[node_id]
        if source.class_type not in (INT_VALUES, FLOAT_VALUES) or source.items is None:
            continue
        for consumer, key in dict.fromkeys(analyzer.literal_fields(node_id)):
            node = analyzer.workflow[consumer]
            bounds = limits(str(node.get("class_type")), key)
            if bounds is None:
                continue
            low, high = bounds
            for value, shown in zip(source.items, source.names):
                too_low = low is not None and value < low
                if too_low or (high is not None and value > high):
                    limit = f"at least {low}" if too_low else f"at most {high}"
                    raise SubmitError(
                        f"{source.label} has {shown}, and the {key} of {_label(consumer, node)} "
                        f"takes {limit}. Change the value, or the task fails on Deadline Cloud."
                    )


def plan_tasks(
    api_workflow: dict[str, Any],
    input_dir: Path | str | None = None,
    list_io: ListIO | None = None,
    *,
    split: bool = True,
    limits: FieldLimits | None = None,
    ui_workflow: Any = None,
) -> TaskPlan:
    """
    Plans the tasks of a workflow: a task for each item of its lists, or each combination, as the
    job template's task script runs them, or one task when they can't be split to match a local
    run, or split is False because the job template can't. Raises SubmitError over the limits.
    """
    # The task script follows the submitter's _meta keys, so a shared workflow's own could make it
    # split a list, or load files, that the panel never showed.
    workflow = without_submitter_meta(api_workflow)
    analysis = _analyze(
        workflow, Path(input_dir) if input_dir else None, list_io, MAX_LOCAL_ITEMS, ui_workflow
    )
    analyzer = analysis.analyzer
    plan = TaskPlan(workflow, warnings=analyzer.warnings, splits=analysis.shape is not None)
    if analysis.shape is not None and _runs_in_pairs(analysis.shape, analyzer.size):
        plan.pairing_warning = PAIRING_WARNING
        plan.warnings.append(PAIRING_WARNING)
    if analysis.reason:
        plan.warnings.append(
            f"Deadline Cloud runs this workflow as one task, which runs all of its lists as "
            f"ComfyUI does locally, since {analysis.reason}. Its outputs have ComfyUI's own names."
        )
    if analysis.shape is None or not split:
        _replace_value_nodes(analyzer, ())
        if analysis.shape is not None and analysis.count <= MAX_LOCAL_ITEMS:
            # The job template runs it as one task, so the workflow names each run's outputs as
            # a local run does, with core nodes.
            plan.workflow = _name_saves(analyzer.workflow, analysis, core=True) or plan.workflow
        return plan
    sources = [analyzer.sources[node_id] for node_id in analysis.order]
    if len(sources) > MAX_TASK_PARAMETERS:
        labels = [source.label for source in sources]
        shown = ", ".join(labels[:5]) + (f", and {len(labels) - 5} more" if len(labels) > 5 else "")
        raise SubmitError(
            f"This workflow has {len(sources)} lists to run as tasks, and a Deadline Cloud job can "
            f"have at most {MAX_TASK_PARAMETERS}: {shown}. Use fewer lists."
        )
    if analysis.count > MAX_TASKS:
        raise SubmitError(
            f"This workflow's lists make {analysis.count:,} tasks, over the limit of "
            f"{MAX_TASKS:,} for a job. Use fewer values."
        )
    if limits is not None:
        _check_limits(analysis, limits)
    plan.parameters, plan.combination = _parameters(analysis)
    plan.count, plan.sources = analysis.count, sources
    _mark(analysis)
    _replace_value_nodes(analyzer, [*analysis.order, *_combined(analysis)])
    return plan


def _name_saves(
    workflow: dict[str, Any], analysis: _Analysis, *, core: bool
) -> dict[str, Any] | None:
    """
    workflow with each Save node's file name prefix made a list of a prefix for each run, with
    that run's values added as the job's tasks add them. core makes the lists with core Create
    List nodes, which workers have, rather than Text Values. None when a prefix can't be a list.
    """
    if not analysis.order:
        # Combine Values of things that aren't lists runs once, and its tasks add nothing.
        return None
    suffixes = [name_suffix(names) for names in run_names(analysis)]
    named = copy.deepcopy(workflow)
    title = "Deadline Cloud file names"

    def add_list(values: list[str], node_id: str) -> None:
        if core:
            _create_lists(values, node_id, title, named)
        else:
            # Text Values reads a line for each value.
            named[node_id] = {
                "class_type": TEXT_VALUES,
                "inputs": {"values": "\n".join(values)},
                "_meta": {"title": title, LOCAL_META: True},
            }

    saves = [save for save in _saves(analysis.analyzer.workflow) if save not in analysis.once]
    for number, save in enumerate(saves):
        inputs = named[save]["inputs"]
        prefix = inputs["filename_prefix"]
        node_id = f"deadline_names_{number}"
        if isinstance(prefix, str):
            prefixes = [prefix + suffix for suffix in suffixes]
            if not core and any(
                re.search(r"[\r\n]", text) or not text.strip(" \t") for text in prefixes
            ):
                return None
            add_list(prefixes, node_id)
            inputs["filename_prefix"] = [node_id, 0]
        elif _is_link(prefix):
            add_list(suffixes, node_id)
            joined = f"deadline_prefix_{number}"
            named[joined] = {
                "class_type": "StringConcatenate",
                "inputs": {"string_a": prefix, "string_b": [node_id, 0], "delimiter": ""},
                "_meta": {"title": title, LOCAL_META: True},
            }
            inputs["filename_prefix"] = [joined, 0]
        else:
            continue
        # So the extension, on a worker that has it, doesn't name them again.
        named[save].setdefault("_meta", {})["deadline_named"] = True
    return named


def name_local_outputs(
    prompt: dict[str, Any],
    input_dir: Path | str | None = None,
    list_io: ListIO | None = None,
    *,
    ui_workflow: Any = None,
    core: bool = False,
) -> dict[str, Any] | None:
    """
    The prompt with each Save node's file name prefix made a list of a prefix for each run, with
    that run's values added as the job's tasks add them, so a local run's outputs are named like
    the farm's. None when the prompt's lists don't split into tasks, which leaves its names as
    ComfyUI makes them. core makes the prefixes with core Create List nodes, for a ComfyUI
    where the Deadline Cloud nodes didn't load. Raises SubmitError for invalid values.
    """
    workflow = copy.deepcopy(prompt)
    analysis = _analyze(
        workflow, Path(input_dir) if input_dir else None, list_io, MAX_LOCAL_ITEMS, ui_workflow
    )
    if analysis.shape is None or analysis.count > MAX_LOCAL_ITEMS:
        return None
    return _name_saves(prompt, analysis, core=core)


# ---------------------------------------------------------------------------------------------
# The job template


def task_values_step(job_template: Mapping[str, Any]) -> dict[str, Any] | None:
    """The step whose task script has the line that reads each task's values, if any."""
    for step in job_template.get("steps") or []:
        if not isinstance(step, dict):
            continue
        files = (step.get("script") or {}).get("embeddedFiles") or []
        if any(
            isinstance(file, dict) and _PLACEHOLDER_LINE.search(str(file.get("data", "")))
            for file in files
        ):
            return step
    return None


def _has_task_parameters(step: Mapping[str, Any]) -> bool:
    space = step.get("parameterSpace")
    return isinstance(space, dict) and bool(space.get("taskParameterDefinitions"))


def supports_tasks(job_template: Mapping[str, Any]) -> bool:
    """
    Whether the submitter can add a workflow's lists to a job template as task parameters: its
    task script has the line that reads each task's values, and that step has no task parameters
    of its own, which the lists would have to fit around.
    """
    step = task_values_step(job_template)
    return step is not None and not _has_task_parameters(step)


def add_task_parameters(job_template: dict[str, Any], plan: TaskPlan) -> dict[str, Any]:
    """
    A copy of a job template with the plan's task parameters in the step whose task script reads
    them. The task script gets each task's values as NAME=VALUE arguments, so no value is written
    into its code. A studio template's other steps are left as they are.
    """
    template = copy.deepcopy(job_template)
    step = task_values_step(template)
    if step is None or not plan.parameters:
        return template
    on_run = step.setdefault("script", {}).setdefault("actions", {}).setdefault("onRun", {})
    on_run.setdefault("args", []).extend(
        f"{parameter.name}={{{{Task.Param.{parameter.name}}}}}" for parameter in plan.parameters
    )
    space: dict[str, Any] = {
        "taskParameterDefinitions": [parameter.definition() for parameter in plan.parameters]
    }
    if plan.combination:
        space["combination"] = plan.combination
    step["parameterSpace"] = space
    return template
