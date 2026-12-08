"""The fastener designer plugin: a fastener system designed in its own browser tab.

The Joint Designer's Fastener panel opens it (the "fastener" workspace). It shows the system
bound to one anchor on a block of timber - the parts, and what they drill or recess - and
writes the system as a Python file (see `fasteners`). The joint tab tries the same system on
the joint's own anchors: it asks this plugin for the session's fastener design.
"""

import copy
import math
from pathlib import Path

from compas.geometry import Point
from compas.geometry import Vector
from compas_threejs.metadata import Metadata
from compas_threejs.viewer import Plugin
from compas_threejs.viewer import action
from compas_threejs.viewer import per_session

from . import display
from .fasteners import DOWEL_FIELDS
from .fasteners import FASTENER_KINDS
from .fasteners import PLATE_FIELDS
from .fasteners import SCREW_FIELDS
from .fasteners import NotAFastenerError
from .fasteners import accepts
from .fasteners import bind
from .fasteners import check_fastener
from .fasteners import default_fastener
from .fasteners import default_screw
from .fasteners import fastener_source
from .fasteners import file_name
from .fasteners import load_system
from .fasteners import normalized_fastener
from .fasteners import read_fastener
from .fasteners import test_block

#: The workspace (browser tab) the fastener designer works in
WORKSPACE = "fastener"
HISTORY = 100


class _Document:
    """One session's fastener design."""

    def __init__(self):
        self.design = None
        self.undo = []
        self.redo = []
        self.merging = None
        self.shown = []  # what is in the fastener tab's view, removed on each redraw
        self.framed = False
        self.state = None


class FastenerDesigner(Plugin):
    """Designs a compas_timber fastener system - screws, a dowel, a plate - in its own tab.

    Parameters
    ----------
    design : dict, optional
        The fastener design to start with (see `fasteners`); a pair of screws by default.
    plugins : list, optional
        Other plugins of the app that the fastener tab shows too (e.g. Essentials, for the camera).

    Examples
    --------
    >>> fasteners = FastenerDesigner(plugins=[essentials])
    >>> designer = JointDesigner(layers=layers, fasteners=fasteners)
    >>> app.plugins = [essentials, layers, designer, fasteners]
    """

    name = "fastener_designer"
    static = Path(__file__).parent / "static" / "fastener"
    ids = ("fastener_file", "fastener_history", "fastener", "fastener_code")
    in_main = False  # the joint tab opens it in a tab of its own

    _document = per_session(_Document)

    def __init__(self, design=None, plugins=()):
        super().__init__()
        self._initial = normalized_fastener(design) if design else default_fastener("screws")
        self._also = list(plugins)
        self._listeners = []

    def new_workspace(self, workspace):
        if workspace.workspace_id == WORKSPACE:
            workspace.plugins = [plugin for plugin in self._also if plugin in self.app.plugins] + [self]
            workspace.add_default_lighting()  # only the main workspace has lights of its own

    def on_change(self, callback):
        """Calls ``callback()`` after each change of the session's fastener design (the joint
        tab shows it again)."""
        self._listeners.append(callback)
        return callback

    # ---- the design, for scripts and the joint tab -----------------------------------------------

    @property
    def document(self) -> _Document:
        document = self._document
        if document.design is None:
            document.design = copy.deepcopy(self._initial)
        return document

    @property
    def design(self) -> dict:
        """The session's fastener design (a copy)."""
        return copy.deepcopy(self.document.design)

    @design.setter
    def design(self, design):
        self.document.design = normalized_fastener(design)

    @property
    def source(self) -> str:
        """The design's Python file."""
        return fastener_source(self.document.design)

    def load(self, path):
        """Opens a fastener file the designer made."""
        self.design = read_fastener(Path(path).read_text(encoding="utf-8"))

    def save(self, path):
        """Writes the fastener's Python file to `path` (a file, or a folder); returns its path."""
        path = Path(path)
        if path.is_dir():
            path = path / file_name(self.document.design)
        path.write_text(self.source, encoding="utf-8")
        return path

    def system(self):
        """The session's FastenerSystem, or None if the design has errors."""
        design = self.document.design
        if check_fastener(design):
            return None
        return load_system(design)

    def summary(self) -> dict:
        """What the joint tab shows of the fastener: name, kind, what it binds to, errors."""
        design = self.document.design
        label = FASTENER_KINDS[design["kind"]][0]
        return {
            "name": design["name"],
            "kind": design["kind"],
            "kindLabel": label,
            "accepts": list(accepts(design)),
            "errors": list(check_fastener(design).values()),
        }

    # ---- editing -----------------------------------------------------------------------------------

    def _edit(self, workspace, change, merge=None):
        document = self.document
        before = copy.deepcopy(document.design)
        try:
            change(document.design)
        except (ValueError, KeyError, IndexError, TypeError) as error:
            document.design = before
            self.notify(str(error), "warning", workspace=workspace)
            return
        if document.design != before:
            if not (merge and merge == document.merging and document.undo):
                document.undo.append(before)
                del document.undo[:-HISTORY]
            document.redo.clear()
        document.merging = merge
        self._refresh(workspace)
        if document.design != before:
            self._changed()

    def _changed(self):
        for callback in self._listeners:
            callback()

    @action("ready")
    def _ready(self, data, workspace):
        self._refresh(workspace)

    @action("set")
    def _set(self, data, workspace):
        """Sets one value: ``field`` is "name", "description", "kind", or a number's path:
        "screws.0.x", "screws.0.precise", "dowel.diameter", "plate.recess", ..."""
        field, value = data["field"], data["value"]

        def change(design):
            if field in ("name", "description"):
                design[field] = str(value).strip() if field == "name" else str(value)
            elif field == "kind":
                if value not in FASTENER_KINDS:
                    raise ValueError(f"Unknown kind {value!r}")
                if design["name"] == default_fastener(design["kind"])["name"]:
                    design["name"] = default_fastener(value)["name"]
                design["kind"] = value
            else:
                parts = field.split(".")
                if parts[0] == "screws" and len(parts) == 3:
                    target, key, fields = design["screws"][int(parts[1])], parts[2], {**SCREW_FIELDS, "precise": None}
                elif parts[0] in ("dowel", "plate") and len(parts) == 2:
                    target, key, fields = design[parts[0]], parts[1], DOWEL_FIELDS if parts[0] == "dowel" else PLATE_FIELDS
                else:
                    raise ValueError(f"Unknown field {field!r}")
                if key not in fields:
                    raise ValueError(f"Unknown field {field!r}")
                if key == "precise":
                    target[key] = bool(value)
                else:
                    number = float(value)
                    if not math.isfinite(number):
                        raise ValueError("A number")
                    target[key] = int(number) if number.is_integer() else number

        self._edit(workspace, change, merge=data.get("merge"))

    @action("add_screw")
    def _add_screw(self, data, workspace):
        def change(design):
            screws = design["screws"]
            last = screws[-1] if screws else default_screw()
            screws.append({**copy.deepcopy(last), "x": last["x"] + 3 * last["diameter"]})

        self._edit(workspace, change)

    @action("remove_screw")
    def _remove_screw(self, data, workspace):
        self._edit(workspace, lambda design: design["screws"].pop(int(data["index"])))

    @action("undo")
    def _undo(self, data, workspace):
        document = self.document
        if document.undo:
            document.redo.append(document.design)
            document.design = document.undo.pop()
            self._refresh(workspace)
            self._changed()

    @action("redo")
    def _redo(self, data, workspace):
        document = self.document
        if document.redo:
            document.undo.append(document.design)
            document.design = document.redo.pop()
            self._refresh(workspace)
            self._changed()

    @action("new")
    def _new(self, data, workspace):
        kind = (data or {}).get("kind") or "screws"
        if kind not in FASTENER_KINDS:
            self.notify(f"Unknown kind {kind!r}", "warning", workspace=workspace)
            return
        started = default_fastener(kind)
        self.document.framed = False
        self._edit(workspace, lambda design: (design.clear(), design.update(started)))

    @action("open")
    def _open(self, data, workspace):
        try:
            opened = read_fastener(data["source"])
        except NotAFastenerError as error:
            self.notify(f"Can't open {data.get('name', 'the file')}: {error}", "error", workspace=workspace)
            return
        self.document.framed = False
        self._edit(workspace, lambda design: (design.clear(), design.update(opened)))
        self.notify(f"Opened {opened['name']}", "success", workspace=workspace)

    @action("save")
    def _save(self, data, workspace):
        design = self.document.design
        self.send("download", {"name": file_name(design), "source": fastener_source(design)}, workspace=workspace)

    # ---- showing it --------------------------------------------------------------------------------

    def _refresh(self, workspace):
        """Shows the fastener on the test block, and sends the tab its state."""
        document = self.document
        design = document.design
        errors = check_fastener(design)
        problem, parts, features = None, [], []
        for geometry in document.shown:
            workspace.remove_object(geometry)
        document.shown = []
        workspace.show_edges = True
        beam, anchor = test_block(design)
        if not errors:
            try:
                system = load_system(design)
            except Exception as error:
                system, problem = None, str(error) or type(error).__name__
            if system is not None:
                fastener, problem = bind(system, [anchor])
                if fastener is not None:
                    parts = list(fastener.all_parts)
        mesh, failures = display.beam_mesh(beam)
        for _feature, message in failures:
            problem = problem or f"Can't make it in the wood: {message}"
        features = [display.feature_kind(feature) for feature in beam.features]
        self._show(workspace, mesh, display.material(display.BEAM_COLORS[0], 0.55), "test block")
        size = 0.5 * min(beam.width, beam.height)
        for geometry, what in display.anchor_glyphs(anchor, size):
            self._show(workspace, geometry, display.material(display.ANCHOR_COLOR, 0.5 if what == "face" else 1.0), f"anchor: {what}")
        for part in parts:
            part_mesh = display.part_mesh(part)
            if part_mesh is not None:
                self._show(workspace, part_mesh, display.material(display.FASTENER_COLOR, 1.0), type(part).__name__)
        if not document.framed:
            target = Point(0, 0, beam.height / 2)
            extent = max(beam.length / 2, beam.height)
            eye = target + Vector(0.9, -1.4, 1.1).unitized() * extent * 2.0
            workspace.set_view(eye.scaled(display.SCALE), target.scaled(display.SCALE))
            document.framed = True
        document.state = {
            "design": design,
            "errors": errors,
            "problem": problem,
            "parts": _counted(type(part).__name__ for part in parts),
            "features": _counted(features),
            "accepts": list(accepts(design)),
            "canUndo": bool(document.undo),
            "canRedo": bool(document.redo),
            "code": fastener_source(design),
            "fileName": file_name(design),
            "vocabulary": vocabulary(),
        }
        self.send_all("state", document.state, key="state")

    def _show(self, workspace, geometry, material, name):
        geometry.name = name
        workspace.add_geometry(geometry, material, metadata=Metadata(name=name))
        self.document.shown.append(geometry)


def _counted(names) -> list:
    """``["Screw", "Screw"]`` -> ``["Screw x2"]``."""
    counts = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return [name if count == 1 else f"{name} x{count}" for name, count in counts.items()]


def vocabulary() -> dict:
    """What the fastener tab's forms need: the kinds, and each kind's numbers."""

    def fields(spec):
        return [{"key": key, "label": label, "unit": unit, "min": smallest} for key, (label, unit, smallest) in spec.items()]

    return {
        "kinds": [{"key": key, "label": label, "help": text, "accepts": list(kinds)} for key, (label, text, kinds) in FASTENER_KINDS.items()],
        "screw": fields(SCREW_FIELDS),
        "dowel": fields(DOWEL_FIELDS),
        "plate": fields(PLATE_FIELDS),
    }
