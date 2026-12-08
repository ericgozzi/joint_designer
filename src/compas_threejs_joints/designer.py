"""The Joint Designer plugin: the design's timeline, parameters and beams in the viewer.

Python owns the design. The browser asks for changes (``add_step``, ``set_parameter``, a
gizmo move of a test beam, ...); after each, the designer generates the joint's code, runs
it on the test beams, shows the result and sends the browser the new state.
"""

import copy
import uuid
from pathlib import Path

from compas.geometry import Plane
from compas.geometry import Point
from compas.geometry import Vector
from compas_threejs.metadata import Metadata
from compas_threejs.viewer import Plugin
from compas_threejs.viewer import action
from compas_threejs.viewer import per_session

from . import display
from .catalogue import BEAM_POINTS
from .catalogue import CATEGORIES
from .catalogue import JOINT
from .catalogue import REFERENCE_TYPES
from .catalogue import makes
from .codegen import generate
from .design import ACCEPTS
from .design import AXIS
from .design import LONG_SIDES
from .design import PARAMETER_KINDS
from .design import REFERENCE_KINDS
from .design import SIDES
from .design import STEP_KINDS
from .design import TOPOLOGIES
from .design import default_design
from .design import new_beam
from .design import new_parameter
from .design import new_step
from .design import normalized
from .design import references
from .design import remove_role
from .design import rename_parameter
from .design import rename_references
from .design import rename_role
from .design import side_index
from .design import side_of
from .fasteners import bind
from .files import NotADesignError
from .files import file_name
from .files import load
from .files import read_design
from .files import save
from .runtime import run
from .templates import TEMPLATES
from .templates import template
from .trials import trials

#: How many changes Undo goes back
HISTORY = 100

#: The layers the designer gives a Layers plugin: one per test beam ("beam:" + its role), then these
BEAM_LAYER = "beam:"
PLANES_LAYER = "planes"
POINTS_LAYER = "points"
STEP_LAYER = "selected_step"
DIMENSIONS_LAYER = "dimensions"
ANCHORS_LAYER = "anchors"
FASTENER_LAYER = "fastener"
BEAM_OPACITY = 0.75
GHOST_OPACITY = 0.2


def _ghosted(opacity, layer):
    """`opacity`, lower if the layer ((shown, ghosted)) is ghosted."""
    return min(opacity, 0.1) if layer[1] else opacity


class _Document:
    """One session's design and what the designer shows of it."""

    def __init__(self):
        self.design = None
        self.selected = None  # a step id
        self.undo = []
        self.redo = []
        self.beam_guids = {}  # beam index -> guid of its mesh in the viewer
        self.beam_materials = {}  # beam index -> its mesh's material (ghosted with its layer)
        self.hidden_beams = set()  # beam indexes hidden by their layer
        self.shown = []  # what else is in the viewer, removed on each redraw
        self.framed = False  # whether the camera looks at the beams yet
        self.preview = None  # the last run
        self.hovered = []  # the highlight of the reference the pointer is on, in a list
        self.state = None  # the last state sent
        self.drawn = {}  # guid of a drawn plane, point or side -> the reference it shows
        self.hover_ref = None  # the reference highlighted, while picking
        self.trials = None  # the last trials (see `trials`), and what they were run on
        self.trials_of = None
        self.trial_beams = None
        self.merging = None  # the key of the last edit, if edits with that key make one undo step
        self.fastener_shown = False  # whether the fastener designer's fastener is tried on the joint
        self.fastener_off = set()  # anchor roles the fastener is not tried on
        self.fastener = None  # the last try: see `_fasten`


class JointDesigner(Plugin):
    """Designs a compas_timber joint on a timeline, and writes it as a Python file.

    Parameters
    ----------
    design : dict, optional
        The design to start with (as `design`); a new T joint by default.
    layers : compas_threejs_layers.Layers, optional
        A Layers plugin of the same app: its panel then shows and hides (or ghosts) each test
        beam, the planes, the points and what the selected step shows.
    fasteners : FastenerDesigner, optional
        A FastenerDesigner of the same app: the Fastener panel opens it in a tab of its own,
        and tries its fastener on the joint's fastener anchors.

    Examples
    --------
    >>> layers = Layers(controls=("visible", "ghost", "isolate", "count"))
    >>> designer = JointDesigner(layers=layers)
    >>> app.plugins = [Essentials(), layers, designer]  # Essentials: the gizmo that moves the beams
    >>> designer.load("notched_t_butt_joint.py")  # a file it made
    >>> app.start()
    """

    name = "joint_designer"
    static = Path(__file__).parent / "static" / "joint"
    ids = ("file", "new", "open", "save", "history", "undo", "redo", "timeline", "setup", "parameters", "step", "fastener", "trials", "code")

    # Each session (browser) designs its own joint
    _document = per_session(_Document)

    def __init__(self, design=None, layers=None, fasteners=None):
        super().__init__()
        self._initial = normalized(design) if design else default_design()
        self.layers = layers
        if layers is not None:
            layers.on_change(self._layer_changed)
        self.fasteners = fasteners
        if fasteners is not None:
            fasteners.on_change(self._fastener_changed)

    def attached(self):
        super().attached()
        self.app.on_object_transform(self._moved)

    # ---- the design, for scripts ---------------------------------------------------------

    @property
    def document(self) -> _Document:
        document = self._document
        if document.design is None:
            document.design = copy.deepcopy(self._initial)
        return document

    @property
    def design(self) -> dict:
        """The design (a copy): see `compas_threejs_joints.design`."""
        return copy.deepcopy(self.document.design)

    @design.setter
    def design(self, design):
        self.document.design = normalized(design)
        self.document.selected = None

    @property
    def source(self) -> str:
        """The design's Python file, as `save` writes it."""
        return generate(self.document.design).source

    def load(self, path):
        """Opens a file the designer made."""
        self.design = load(path)

    def save(self, path):
        """Writes the joint's Python file to `path` (a file, or a folder); returns its path."""
        return save(self.document.design, path)

    # ---- editing ---------------------------------------------------------------------------

    def _edit(self, workspace, change, merge=None):
        """Changes the design with `change(design)`, undoably, and shows the result. Edits
        one after the other with the same `merge` key (a slider dragged) are one undo step."""
        document = self.document
        before = copy.deepcopy(document.design)
        try:
            change(document.design)
        except (ValueError, KeyError, IndexError) as error:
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

    def _step(self, step_id):
        for index, step in enumerate(self.document.design["steps"]):
            if step["id"] == step_id:
                return index, step
        raise KeyError(f"No step {step_id!r}")

    @action("ready")
    def _ready(self, data, workspace):
        self._refresh(workspace)

    @action("select")
    def _select(self, data, workspace):
        self.document.selected = data.get("id") if data else None
        self._refresh(workspace)

    @action("set_design")
    def _set_design(self, data, workspace):
        field, value = data["field"], data["value"]

        def change(design):
            if field == "roles":
                new = [str(role).strip() for role in value]
                for old, role in zip(list(design["roles"]), new):
                    if old != role:
                        if role in design["roles"]:
                            raise ValueError(f"{role!r} is another beam's role")
                        rename_role(design, old, role)
            elif field == "faces":
                index, role = value
                if role not in design["roles"] or role == design["roles"][index]:
                    raise ValueError("A beam faces another beam")
                design["beams"][index]["faces"] = role
            elif field in ("name", "description", "topology"):
                if field == "topology" and value not in TOPOLOGIES:
                    raise ValueError(f"Unknown topology {value!r}")
                design[field] = str(value).strip() if field == "name" else value
            else:
                raise ValueError(f"Unknown field {field!r}")

        self._edit(workspace, change)

    @action("add_parameter")
    def _add_parameter(self, data, workspace):
        kind = (data or {}).get("kind", "length")

        def change(design):
            design["parameters"].append(new_parameter(design, kind))

        self._edit(workspace, change)

    @action("set_parameter")
    def _set_parameter(self, data, workspace):
        index, field, value = data["index"], data["field"], data["value"]

        def change(design):
            parameter = design["parameters"][index]
            if field == "name":
                value_ = str(value).strip()
                rename_parameter(design, parameter["name"], value_)
                parameter["name"] = value_
            elif field == "kind":
                if value not in PARAMETER_KINDS:
                    raise ValueError(f"Unknown kind {value!r}")
                parameter["kind"] = value
            elif field in ("expression", "description"):
                parameter[field] = str(value)
            elif field in ("min", "max"):
                parameter[field] = str(value).strip()
            elif field == "range":
                parameter["min"], parameter["max"] = (str(v).strip() for v in value)
            elif field == "exposed":
                parameter["exposed"] = bool(value)
            else:
                raise ValueError(f"Unknown field {field!r}")

        self._edit(workspace, change, merge=data.get("merge"))

    @action("remove_parameter")
    def _remove_parameter(self, data, workspace):
        self._edit(workspace, lambda design: design["parameters"].pop(data["index"]))

    @action("move_parameter")
    def _move_parameter(self, data, workspace):
        def change(design):
            parameters = design["parameters"]
            index, to = data["index"], data["index"] + data["delta"]
            if 0 <= to < len(parameters):
                parameters.insert(to, parameters.pop(index))

        self._edit(workspace, change)

    @action("add_step")
    def _add_step(self, data, workspace):
        document = self.document
        added = {}

        def change(design):
            steps = design["steps"]
            marker = design.get("marker")
            if document.selected and any(s["id"] == document.selected for s in steps):
                position = self._step(document.selected)[0] + 1
            else:
                position = marker if marker is not None else len(steps)
            step = new_step(data["kind"], design, position)  # from the planes before it
            steps.insert(position, step)
            if marker is not None and position <= marker:
                design["marker"] = marker + 1
            added["id"] = step["id"]

        self._edit(workspace, change)
        if added:
            document.selected = added["id"]
            self._refresh(workspace)

    @action("set_step")
    def _set_step(self, data, workspace):
        step_id, field, value = data["id"], data["field"], data["value"]

        def change(design):
            _, step = self._step(step_id)
            if field == "label":
                step["label"] = str(value).strip() or STEP_KINDS[step["kind"]]["label"]
            elif field == "condition":
                step["condition"] = str(value)
            elif field == "suppressed":
                step["suppressed"] = bool(value)
            elif field in step["fields"]:
                new = value
                if field == "name" and step["kind"] in REFERENCE_KINDS:
                    new = str(value).strip()
                    rename_references(design, step["fields"]["name"], new)
                step["fields"][field] = new
            else:
                raise ValueError(f"Unknown field {field!r}")

        self._edit(workspace, change)

    @action("remove_step")
    def _remove_step(self, data, workspace):
        document = self.document

        def change(design):
            index, _ = self._step(data["id"])
            design["steps"].pop(index)
            marker = design.get("marker")
            if marker is not None and index < marker:
                design["marker"] = marker - 1
            if design.get("marker") is not None and design["marker"] >= len(design["steps"]):
                design["marker"] = None

        if document.selected == data["id"]:
            document.selected = None
        self._edit(workspace, change)

    @action("move_step")
    def _move_step(self, data, workspace):
        def change(design):
            index, _ = self._step(data["id"])
            steps = design["steps"]
            to = max(0, min(len(steps) - 1, data["to"]))
            steps.insert(to, steps.pop(index))

        self._edit(workspace, change)

    @action("set_marker")
    def _set_marker(self, data, workspace):
        def change(design):
            marker = data.get("index")
            design["marker"] = None if marker is None or marker >= len(design["steps"]) else max(0, int(marker))

        self._edit(workspace, change)

    @action("add_beam")
    def _add_beam(self, data, workspace):
        def change(design):
            role, spec = new_beam(design)
            design["roles"].append(role)
            design["beams"].append(spec)
            if len(design["roles"]) == 3 and design["topology"] in ("L", "T", "X"):
                design["topology"] = "Y" if design["topology"] == "L" else "K"

        self._edit(workspace, change)
        self.notify("Beam added: move it with the gizmo or type its ends in the Joint panel", "info", workspace=workspace)

    @action("remove_beam")
    def _remove_beam(self, data, workspace):
        index = int(data["index"])

        def change(design):
            remove_role(design, index)
            if len(design["roles"]) == 2 and design["topology"] in ("Y", "K"):
                design["topology"] = "L" if design["topology"] == "Y" else "T"

        self._edit(workspace, change)

    @action("set_beam")
    def _set_beam(self, data, workspace):
        index, field, value = data["index"], data["field"], data["value"]

        def change(design):
            beam = design["beams"][index]
            if field in ("width", "height"):
                if float(value) <= 0:
                    raise ValueError("A beam's width and height must be more than 0")
                beam[field] = float(value)
            elif field in ("start", "end", "normal"):
                point = [float(v) for v in value]
                if len(point) != 3:
                    raise ValueError("Three numbers: x, y, z")
                beam[field] = point
                if Point(*beam["start"]).distance_to_point(Point(*beam["end"])) < 1:
                    raise ValueError("A beam's start and end can't be the same point")
            else:
                raise ValueError(f"Unknown field {field!r}")

        self._edit(workspace, change)

    def _moved(self, geometry, transformation, workspace):
        """A test beam moved with the gizmo: the design's beam moves, as the viewer's did."""
        document = self.document
        guid = str(geometry.guid)
        index = next((i for i, g in document.beam_guids.items() if g == guid), None)
        if index is None:
            return
        matrix = [list(row) for row in transformation.matrix]
        for row in range(3):
            matrix[row][3] /= display.SCALE  # the move in mm

        def moved(point):
            x, y, z = point
            return [round(sum(matrix[r][c] * v for c, v in enumerate((x, y, z, 1.0))), 2) for r in range(3)]

        def turned(vector):
            result = Vector(*[sum(matrix[r][c] * v for c, v in enumerate(vector)) for r in range(3)])
            return [round(v, 6) for v in result.unitized()]

        def change(design):
            beam = design["beams"][index]
            beam["start"] = moved(beam["start"])
            beam["end"] = moved(beam["end"])
            beam["normal"] = turned(beam["normal"])

        self._edit(workspace, change)

    @action("undo")
    def _undo(self, data, workspace):
        document = self.document
        if document.undo:
            document.redo.append(document.design)
            document.design = document.undo.pop()
            self._refresh(workspace)

    @action("redo")
    def _redo(self, data, workspace):
        document = self.document
        if document.redo:
            document.undo.append(document.design)
            document.design = document.redo.pop()
            self._refresh(workspace)

    @action("new")
    def _new(self, data, workspace):
        """A new design: empty, or from a template (``{"template": key}``, see `templates`)."""
        key = (data or {}).get("template") or "blank"
        try:
            started = template(key) if key != "blank" else default_design()
        except ValueError as error:
            self.notify(str(error), "warning", workspace=workspace)
            return
        self.document.selected = None
        self.document.framed = False
        self.document.trials = None
        self._edit(workspace, lambda design: (design.clear(), design.update(started)))

    @action("open")
    def _open(self, data, workspace):
        try:
            opened = read_design(data["source"])
        except NotADesignError as error:
            self.notify(f"Can't open {data.get('name', 'the file')}: {error}", "error", workspace=workspace)
            return
        self.document.selected = None
        self.document.framed = False
        self._edit(workspace, lambda design: (design.clear(), design.update(opened)))
        self.notify(f"Opened {opened['name']}", "success", workspace=workspace)

    @action("save")
    def _save(self, data, workspace):
        design = self.document.design
        self.send("download", {"name": file_name(design), "source": generate(design).source}, workspace=workspace)

    # ---- showing it ------------------------------------------------------------------------

    def _refresh(self, workspace):
        document = self.document
        design = document.design
        if document.selected and not any(step["id"] == document.selected for step in design["steps"]):
            document.selected = None
        preview = run(generate(design, until_marker=True), design)
        document.preview = preview
        document.fastener = self._fasten(preview)
        failed = self._draw(workspace, preview)
        for step_id, message in failed.items():
            preview.status[step_id] = "error"
            preview.errors[step_id] = message
        saved = generate(design)
        document.state = self._state(preview, saved)
        self.send_all("state", document.state, key="state")

    def _draw(self, workspace, preview) -> dict:
        """Shows the beams, the planes and the selected step; returns the steps whose
        features failed to apply: step id -> message."""
        document = self.document
        design = document.design
        for geometry in document.shown + document.hovered:
            workspace.remove_object(geometry)
        document.shown = []
        document.hovered = []
        document.drawn = {}
        workspace.show_edges = True
        self._sync_layers(design, preview)

        step_of = {}  # id(feature) -> step id
        for step_id, features in preview.features.items():
            for _beam, feature in features:
                step_of[id(feature)] = step_id

        failed = {}
        for index, (role, beam) in enumerate(zip(design["roles"], preview.beams)):
            mesh, failures = display.beam_mesh(beam)
            for feature, message in failures:
                step_id = step_of.get(id(feature))
                if step_id:
                    failed[step_id] = f"The feature can't be made on {role}: {message}"
                elif document.fastener and id(feature) in document.fastener["features"] and not document.fastener["problem"]:
                    document.fastener["problem"] = f"What it makes can't be made on {role}: {message}"
            metadata = Metadata(role=role, width=beam.width, height=beam.height, length=round(beam.length, 1))
            guid = document.beam_guids.get(index)
            shown, ghost = self._layer(f"{BEAM_LAYER}{role}")
            opacity = GHOST_OPACITY if ghost else BEAM_OPACITY
            if guid is None or guid not in workspace.state.geometry:
                material = display.material(display.BEAM_COLORS[index % len(display.BEAM_COLORS)], opacity)
                workspace.add_geometry(mesh, material, metadata=metadata)
                document.beam_guids[index] = str(mesh.guid)
                document.beam_materials[index] = material
                document.hidden_beams.discard(index)
            else:
                mesh._guid = uuid.UUID(guid)  # the same object in the viewer: it stays selected
                workspace.update_geometry(mesh)
                workspace.state.register_geometry(guid, mesh, metadata)  # a gizmo move moves this one
                material = document.beam_materials.get(index)
                if material is not None and material.opacity != opacity:
                    material.opacity = opacity
                    material.transparent = True
                    workspace.update_material(material)
            if shown and index in document.hidden_beams:
                workspace.show_geometry(mesh)
                document.hidden_beams.discard(index)
            elif not shown:
                workspace.hide_geometry(mesh)
                document.hidden_beams.add(index)

        for index in [i for i in document.beam_guids if i >= len(preview.beams)]:  # removed beams
            guid = document.beam_guids.pop(index)
            document.beam_materials.pop(index, None)
            document.hidden_beams.discard(index)
            gone = workspace.state.geometry.get(guid) if hasattr(workspace.state, "geometry") else None
            if gone is not None:
                workspace.remove_object(gone)

        if not document.framed:
            self._frame(workspace, design)
            document.framed = True

        try:
            location = preview.joint.location if preview.joint else None
        except Exception:
            location = None

        selected = document.selected
        planes = self._layer(PLANES_LAYER)
        points = self._layer(POINTS_LAYER)
        step_layer = self._layer(STEP_LAYER)
        for step, _fields in preview_steps(design):
            step_id = step["id"]
            if step["kind"] in REFERENCE_KINDS and step_id in preview.planes and planes[0]:
                is_selected = step_id == selected
                size = 1.8 * max(max(spec["width"], spec["height"]) for spec in design["beams"])
                mesh = display.plane_mesh(preview.planes[step_id], size, around=location)
                color = display.SELECTED_COLOR if is_selected else display.PLANE_COLOR
                made = f"@{step['fields'].get('name')}"
                self._show(workspace, mesh, display.material(color, _ghosted(0.45 if is_selected else 0.15, planes)), name=step["label"], ref=made)
                arrow = display.plane_arrow(preview.planes[step_id], size, around=location)
                self._show(workspace, arrow, display.material(color, _ghosted(1.0, planes)), name=f"{step['label']}: normal", ref=made)
            if step_id in preview.points and points[0]:
                is_selected = step_id == selected
                radius = 0.12 * min(min(spec["width"], spec["height"]) for spec in design["beams"])
                color = display.SELECTED_COLOR if is_selected else display.POINT_COLOR
                made = f"@{step['fields'].get('name')}"
                self._show(workspace, display.point_mesh(preview.points[step_id], radius), display.material(color, _ghosted(0.9, points)), name=step["label"], ref=made)
            if step_id == selected and step_layer[0]:
                for beam, feature in preview.features.get(step_id, []):
                    mesh = display.feature_mesh(feature, beam)
                    if mesh is not None:
                        kind = display.feature_kind(feature)
                        color = display.FEATURE_COLORS.get(kind, (kind, display.SELECTED_COLOR))[1]
                        self._show(workspace, mesh, display.material(color, _ghosted(0.55, step_layer)), name=f"{step['label']}: {kind}")
                self._show_sides(workspace, step, preview, _ghosted(0.6, step_layer))
        self._draw_anchors(workspace, preview)
        self._draw_fastener(workspace)
        return failed

    def _draw_anchors(self, workspace, preview):
        """Draws each fastener anchor: a square on a face, a line along an axis, a ball."""
        shown, ghost = self._layer(ANCHORS_LAYER)
        if not shown or not preview.anchors:
            return
        design = self.document.design
        size = 0.5 * min(min(spec["width"], spec["height"]) for spec in design["beams"])
        labels = {step["id"]: step["label"] for step in design["steps"]}
        for step_id, anchor in preview.anchors.items():
            color = display.SELECTED_COLOR if step_id == self.document.selected else display.ANCHOR_COLOR
            for geometry, what in display.anchor_glyphs(anchor, size):
                opacity = 0.45 if what == "face" else 1.0
                self._show(workspace, geometry, display.material(color, _ghosted(opacity, (shown, ghost))), name=f"{labels.get(step_id, 'Anchor')}: {anchor.role}")

    def _draw_fastener(self, workspace):
        """Draws the fastener tried on the joint: its screws, dowels or plates."""
        fastener = self.document.fastener
        shown, ghost = self._layer(FASTENER_LAYER)
        if not shown or not fastener:
            return
        for part in fastener["parts"]:
            mesh = display.part_mesh(part)
            if mesh is not None:
                self._show(workspace, mesh, display.material(display.FASTENER_COLOR, _ghosted(1.0, (shown, ghost))), name=type(part).__name__)

    # ---- fasteners ---------------------------------------------------------------------------

    def _fasten(self, preview):
        """Tries the fastener designer's fastener on the joint's anchors (those it binds to, and
        not turned off): binds it and applies what it drills or recesses to the test beams.
        Returns ``{"parts", "features", "problem", "on"}`` (features: ids of what it added to
        the beams; on: the anchor roles it is on), or None when not tried."""
        document = self.document
        if self.fasteners is None or not document.fastener_shown:
            return None
        result = {"parts": [], "features": set(), "problem": None, "on": []}
        summary = self.fasteners.summary()
        if summary["errors"]:
            result["problem"] = f"The fastener has errors: {summary['errors'][0]}"
            return result
        kinds = set(summary["accepts"])
        anchors = [anchor for anchor in preview.anchors.values() if _kind(anchor) in kinds and anchor.role not in document.fastener_off]
        if not anchors:
            wanted = " or ".join(kind.title() for kind in summary["accepts"])
            result["problem"] = f"No anchor to put it on: it takes {wanted} anchors" + ("" if preview.anchors else " - add a step from Fastener anchors")
            return result
        try:
            system = self.fasteners.system()
        except Exception as error:
            result["problem"] = str(error) or type(error).__name__
            return result
        before = {id(feature) for beam in preview.beams for feature in beam.features}
        fastener, problem = bind(system, anchors)
        result["features"] = {id(feature) for beam in preview.beams for feature in beam.features} - before
        if fastener is None:
            result["problem"] = problem
            return result
        result["parts"] = list(fastener.all_parts)
        result["on"] = [anchor.role for anchor in anchors]
        return result

    def _fastener_changed(self):
        """The fastener designer's fastener changed: the joint tab shows it again."""
        document = self.document
        if document.preview is not None and document.fastener_shown:
            self._refresh(self.app.get_workspace("main"))

    @action("fastener_show")
    def _fastener_show(self, data, workspace):
        self.document.fastener_shown = bool((data or {}).get("on"))
        self._refresh(workspace)

    @action("fastener_anchor")
    def _fastener_anchor(self, data, workspace):
        """Turns the fastener on or off at one anchor (``role``)."""
        off = self.document.fastener_off
        if data.get("on"):
            off.discard(data["role"])
        else:
            off.add(data["role"])
        self._refresh(workspace)

    def _fastener_state(self, preview):
        """The Fastener panel's state: the fastener and where it can go."""
        document = self.document
        design = document.design
        labels = {step["id"]: step["label"] for step in design["steps"]}
        summary = self.fasteners.summary() if self.fasteners else None
        kinds = set(summary["accepts"]) if summary else set()
        anchors = [
            {
                "id": step_id,
                "label": labels.get(step_id, ""),
                "role": anchor.role,
                "kind": _kind(anchor),
                "fits": _kind(anchor) in kinds,
                "on": anchor.role not in document.fastener_off,
            }
            for step_id, anchor in preview.anchors.items()
        ]
        tried = document.fastener
        return {
            "designer": self.fasteners is not None,
            "shown": document.fastener_shown,
            "summary": summary,
            "anchors": anchors,
            "problem": tried["problem"] if tried else None,
            "parts": len(tried["parts"]) if tried else 0,
            "features": len(tried["features"]) if tried else 0,
        }

    # ---- layers ----------------------------------------------------------------------------

    def _sync_layers(self, design, preview):
        """Gives the Layers panel (if there is one) a layer per test beam, then Planes,
        Points and Selected step, with how many objects each shows."""
        layers = self.layers
        if layers is None:
            return
        wanted = [(f"{BEAM_LAYER}{role}", role, display.BEAM_COLORS[index % len(display.BEAM_COLORS)]) for index, role in enumerate(design["roles"])]
        wanted += [
            (PLANES_LAYER, "Planes", display.PLANE_COLOR),
            (POINTS_LAYER, "Points", display.POINT_COLOR),
            (STEP_LAYER, "Selected step", display.SELECTED_COLOR),
            (DIMENSIONS_LAYER, "Dimensions", display.DIMENSION_COLOR),
            (ANCHORS_LAYER, "Fastener anchors", display.ANCHOR_COLOR),
        ]
        if self.fasteners is not None:
            wanted.append((FASTENER_LAYER, "Fastener", display.FASTENER_COLOR))
        present = [layer.name for layer in layers.layers]
        if present != [name for name, _, _ in wanted]:
            # rebuilt in order (a beam added or renamed): each keeps how it showed
            kept = {layer.name: (layer.visible, layer.ghost) for layer in layers.layers}
            for name in present:
                layers.remove_layer(name)
            for name, label, color in wanted:
                visible, ghost = kept.get(name, (True, False))
                layers.add_layer(name, label, color, visible=visible, ghost=ghost)
        else:
            for (name, label, color), layer in zip(wanted, layers.layers):
                if layer.label != label or layer.color.hex.lower() != color.lower():
                    layers.add_layer(name, label, color, visible=layer.visible, ghost=layer.ghost)
        selected = self.document.selected
        for index, role in enumerate(design["roles"]):
            layers.set_count(f"{BEAM_LAYER}{role}", 1)
        layers.set_count(PLANES_LAYER, sum(1 for step, _ in preview_steps(design) if step["kind"] in REFERENCE_KINDS and step["id"] in preview.planes))
        layers.set_count(POINTS_LAYER, sum(1 for step, _ in preview_steps(design) if step["id"] in preview.points))
        layers.set_count(STEP_LAYER, len(preview.features.get(selected, [])) if selected else 0)
        layers.set_count(DIMENSIONS_LAYER, sum(1 for step, _ in preview_steps(design) if step["kind"] == "distance" and step["id"] in preview.results))
        layers.set_count(ANCHORS_LAYER, len(preview.anchors))
        if self.fasteners is not None:
            layers.set_count(FASTENER_LAYER, len(self.document.fastener["parts"]) if self.document.fastener else 0)

    def _layer(self, name):
        """(shown, ghosted) for layer `name`: (True, False) without a Layers plugin."""
        layers = self.layers
        if layers is None:
            return True, False
        try:
            layer = layers.layer(name)
        except KeyError:
            return True, False
        return layer.visible, layer.ghost

    def _layer_changed(self, layer):
        """A layer changed in the panel: everything is drawn again, as the layers now have it."""
        document = self.document
        if document.preview is None:
            return
        self._draw(self.app.main, document.preview)
        if document.state is not None and layer.name == DIMENSIONS_LAYER:
            document.state = {**document.state, "dimensions": self._dimensions(document.preview) if layer.visible else []}
            self.send_all("state", document.state, key="state")

    def _frame(self, workspace, design):
        """Points the camera at the test beams, from the front right, above."""
        points = [Point(*spec[end]) for spec in design["beams"] for end in ("start", "end")]
        target = Point(*[sum(p[i] for p in points) / len(points) for i in range(3)])
        extent = max(target.distance_to_point(p) for p in points) + max(max(s["width"], s["height"]) for s in design["beams"])
        # from the first beam's side (where it comes from), a little to the right, above
        spec = design["beams"][0]
        middle = (Point(*spec["start"]) + Point(*spec["end"])) * 0.5
        away = Vector(middle[0] - target[0], middle[1] - target[1], 0)
        away = away.unitized() if away.length > 1e-6 else Vector(0, -1, 0)
        right = Vector(0, 0, 1).cross(away)
        direction = (away * 1.0 + right * 0.8 + Vector(0, 0, 0.9)).unitized() * (extent * 2.2)
        workspace.set_view((target + direction).scaled(display.SCALE), target.scaled(display.SCALE))

    @action("hover")
    def _hover(self, data, workspace):
        """Highlights what a reference names (``ref``, as a field's value: a side, a plane, a
        point, an axis) while the pointer is on it in the Step panel; None clears it."""
        document = self.document
        for geometry in document.hovered:
            workspace.remove_object(geometry)
            document.drawn.pop(str(geometry.guid), None)
        document.hovered = []
        ref = (data or {}).get("ref")
        geometry = self._reference_geometry(ref) if ref else None
        if geometry is None:
            return
        geometry.name = "Pointed at"
        workspace.add_geometry(geometry, display.material(display.HOVER_COLOR, 0.8))
        document.hovered.append(geometry)
        document.drawn[str(geometry.guid)] = ref

    # ---- picking in the view ----------------------------------------------------------------

    @action("pick_hover")
    def _pick_hover(self, data, workspace):
        """While picking a field's value in the view: highlights what is under the pointer
        (``hits``: ``[{guid, point}]``, nearest first, in viewer units) and says what it is."""
        ref = self._picked(data)
        if ref != self.document.hover_ref:
            self.document.hover_ref = ref
            self._hover({"ref": ref if ref is None or data.get("type") != "side" else f"{data.get('beam')}.{ref}"}, workspace)
        self.send("pick_hover", {"ref": ref, "label": self._label(ref, data)}, workspace=workspace)

    @action("pick")
    def _pick(self, data, workspace):
        """Picks a field's value in the view: sets field ``field`` of step ``stepId`` to what was
        clicked (``hits`` as `_pick_hover`), if that can go in the field."""
        ref = self._picked(data)
        self.document.hover_ref = None
        self._hover({"ref": None}, workspace)
        if ref is None:
            self.notify(_NOTHING_TO_PICK.get(data.get("type"), "Nothing there can go in that field"), "warning", workspace=workspace)
            self.send("pick_hover", {"ref": None, "label": ""}, workspace=workspace)
            return
        self._set_step({"id": data["stepId"], "field": data["field"], "value": ref}, workspace)

    def _picked(self, data):
        """What a pick names, as the field's value, or None: the first hit that names
        something the field can take."""
        data = data or {}
        for hit in data.get("hits") or []:
            ref = self._ref_at(hit.get("guid"), hit.get("point"), data)
            if ref is not None:
                return ref
        return None

    def _ref_at(self, guid, point, data):
        document = self.document
        design = document.design
        preview = document.preview
        joint = preview.joint if preview else None
        type_ = data.get("type")
        if joint is None or not guid or point is None:
            return None
        at = Point(*[value / display.SCALE for value in point])
        beam_index = next((index for index, shown in document.beam_guids.items() if shown == guid), None)
        if beam_index is not None and beam_index < len(design["roles"]):
            role = design["roles"][beam_index]
            if type_ == "side":
                if role != data.get("beam"):
                    return None
                key = self._nearest_side(joint, role, at, LONG_SIDES)
                return key
            if type_ in ("direction", "axis") and data.get("shift"):
                ref = f"{role}.{AXIS}"
            elif type_ in ("point", "pivot"):
                ref = self._nearest_point(joint, role, at)
            else:
                key = self._nearest_side(joint, role, at, tuple(SIDES))
                ref = f"{role}.{key}" if key else None
        else:
            ref = document.drawn.get(guid)
            if type_ == "side":
                side = side_of(ref) if ref else None
                return side[1] if side and side[0] == data.get("beam") and side[1] in LONG_SIDES else None
        if ref is None:
            return None
        allowed = {value for value, _, kind in references(design, data.get("stepId")) if kind in ACCEPTS.get(type_, ())}
        return ref if ref in allowed else None

    @staticmethod
    def _nearest_side(joint, role, point, keys):
        """The side (of `keys`) of beam `role` nearest `point`."""
        beam = getattr(joint, role)
        best, distance = None, None
        for key in keys:
            index = side_index(joint, role, key)
            if index is None:
                continue
            plane = Plane.from_frame(beam.ref_sides[index])
            gap = abs(plane.normal.dot(point - plane.point))
            if distance is None or gap < distance:
                best, distance = key, gap
        return best

    @staticmethod
    def _nearest_point(joint, role, point):
        """Of the joint and beam `role`'s axis ends, the one nearest `point`."""
        beam = getattr(joint, role)
        try:
            location = joint.location
            near, _ = beam.endpoint_closest_to_point(location)
        except Exception:
            return None
        start, end = beam.centerline.start, beam.centerline.end
        points = {
            JOINT: location,
            f"{role}.joint_point": start if near == "start" else end,
            f"{role}.far_point": end if near == "start" else start,
        }
        return min(points, key=lambda ref: point.distance_to_point(points[ref]))

    def _label(self, ref, data):
        """How the Step panel names `ref`: "cross_beam: Front side", "Move plane 1"."""
        if ref is None:
            return ""
        if data.get("type") == "side":
            return f"{data.get('beam')}: {SIDES.get(ref, ref)}"
        for value, label, _ in references(self.document.design, data.get("stepId")):
            if value == ref:
                return label
        return ref

    # ---- trials ------------------------------------------------------------------------------

    @action("run_trials")
    def _run_trials(self, data, workspace):
        """Runs the joint on other test beams and parameter values (see `trials`)."""
        document = self.document
        document.trials = trials(document.design)
        document.trials_of = _trial_key(document.design)
        document.trial_beams = copy.deepcopy(document.design["beams"])
        self._refresh(workspace)
        failed = sum(1 for trial in document.trials if trial["status"] != "ok")
        if failed:
            self.notify(f"{failed} of {len(document.trials)} trials have a problem", "warning", workspace=workspace)
        else:
            self.notify(f"All {len(document.trials)} trials work", "success", workspace=workspace)

    @action("show_trial")
    def _show_trial(self, data, workspace):
        """Puts a trial's beams (or parameter value) on the test beams, undoably; ``"tested"``
        puts back the beams the trials were run on."""
        document = self.document
        trial_id = (data or {}).get("id")
        if trial_id == "tested":
            beams = document.trial_beams
            if beams:
                self._edit(workspace, lambda design: design.__setitem__("beams", copy.deepcopy(beams)))
            return
        trial = next((t for t in document.trials or [] if t["id"] == trial_id), None)
        if trial is None:
            return
        if trial["beams"] is not None:
            self._edit(workspace, lambda design: design.__setitem__("beams", copy.deepcopy(trial["beams"])))
        elif trial["parameter"]:
            name, value = trial["parameter"]

            def change(design):
                next(p for p in design["parameters"] if p["name"] == name)["expression"] = value

            self._edit(workspace, change)

    # ---- dimensions ------------------------------------------------------------------------

    def _resolve(self, ref):
        """What `ref` names in the last preview, in mm: a Plane, a Point, or None."""
        preview = self.document.preview
        joint = preview.joint if preview else None
        if joint is None or not ref:
            return None
        try:
            location = joint.location
        except Exception:
            return None
        if ref == JOINT:
            return location
        if ref.startswith("@"):
            step = next((s for s in self.document.design["steps"] if makes(s["kind"]) and s["fields"].get("name") == ref[1:]), None)
            if step is None:
                return None
            return preview.planes.get(step["id"]) or preview.points.get(step["id"])
        side = side_of(ref)
        if side is None or side[0] not in self.document.design["roles"]:
            return None
        role, key = side
        beam = getattr(joint, role)
        if key in BEAM_POINTS:
            return self._nearest_point_of(joint, role, key)
        if key in SIDES:
            index = side_index(joint, role, key)
            return None if index is None else Plane.from_frame(beam.ref_sides[index])
        return None

    @staticmethod
    def _nearest_point_of(joint, role, key):
        beam = getattr(joint, role)
        near, _ = beam.endpoint_closest_to_point(joint.location)
        at_start = (near == "start") == (key == "joint_point")
        return beam.centerline.start if at_start else beam.centerline.end

    def _dimensions(self, preview):
        """Each measured distance as a dimension: ``{"id", "a", "b", "text", "selected"}``,
        its ends in viewer units."""
        document = self.document
        result = []
        if preview.joint is None:
            return result
        try:
            location = preview.joint.location
        except Exception:
            return result
        for step, _ in preview_steps(document.design):
            if step["kind"] != "distance" or step["id"] not in preview.results:
                continue
            start, end = self._resolve(step["fields"].get("start")), self._resolve(step["fields"].get("end"))
            if start is None or end is None:
                continue
            if isinstance(start, Plane) and isinstance(end, Plane):
                a = start.closest_point(location)
                b = _projected(a, end)
            elif isinstance(start, Plane):
                a, b = _projected(end, start), end
            elif isinstance(end, Plane):
                a, b = start, _projected(start, end)
            else:
                a, b = start, end
            name = step["fields"].get("name") or step["label"]
            result.append(
                {
                    "id": step["id"],
                    "a": [value * display.SCALE for value in a],
                    "b": [value * display.SCALE for value in b],
                    "text": f"{name} = {_formatted(preview.results[step['id']])} mm",
                    "selected": step["id"] == document.selected,
                    "ghost": self._layer(DIMENSIONS_LAYER)[1],
                }
            )
        return result

    def _reference_geometry(self, ref):
        """What `ref` names in the last preview, drawn: a side or plane (a square), a point (a
        ball), a beam's axis (a line toward the joint), or None."""
        document = self.document
        preview = document.preview
        if preview is None or preview.joint is None:
            return None
        joint = preview.joint
        design = document.design
        size = 1.8 * max(max(spec["width"], spec["height"]) for spec in design["beams"])
        radius = 0.15 * min(min(spec["width"], spec["height"]) for spec in design["beams"])
        try:
            location = joint.location
        except Exception:
            return None
        if ref == JOINT:
            return display.point_mesh(location, radius)
        if ref.startswith("@"):
            step = next((s for s in design["steps"] if makes(s["kind"]) and s["fields"].get("name") == ref[1:]), None)
            if step is None:
                return None
            if step["id"] in preview.planes:
                return display.plane_mesh(preview.planes[step["id"]], size, around=location)
            if step["id"] in preview.points:
                return display.point_mesh(preview.points[step["id"]], radius)
            return None
        side = side_of(ref)
        if side is None or side[0] not in design["roles"]:
            return None
        role, key = side
        beam = getattr(joint, role)
        if key == AXIS:
            return display.axis_arrow(joint, beam)
        if key in BEAM_POINTS:
            near, _ = beam.endpoint_closest_to_point(location)
            at_start = (near == "start") == (key == "joint_point")
            return display.point_mesh(beam.centerline.start if at_start else beam.centerline.end, radius)
        if key in SIDES:
            index = side_index(joint, role, key)
            return None if index is None else display.side_mesh(beam, index)
        return None

    def _show_sides(self, workspace, step, preview, opacity=0.6):
        """Highlights what the selected step names: sides, planes, points, axes."""
        roles = self.document.design["roles"]
        spec = STEP_KINDS.get(step["kind"], {"fields": []})
        refs = []
        for field in spec["fields"]:
            value = step["fields"].get(field.key)
            if field.type in REFERENCE_TYPES and isinstance(value, str) and value:
                refs.append(value)
            elif field.type == "side" and value in LONG_SIDES and step["fields"].get("beam") in roles:
                refs.append(f"{step['fields']['beam']}.{value}")
        for ref in dict.fromkeys(refs):
            if ref.startswith("@"):
                continue  # drawn already, highlighted as selected only when it is this step
            geometry = self._reference_geometry(ref)
            if geometry is not None:
                self._show(workspace, geometry, display.material(display.SIDE_COLOR, opacity), name=ref, ref=ref)

    def _show(self, workspace, mesh, material, name, ref=None):
        """Draws `mesh` until the next redraw; picking it in the view names `ref`."""
        mesh.name = name
        workspace.add_geometry(mesh, material, metadata=Metadata(name=name))
        self.document.shown.append(mesh)
        if ref:
            self.document.drawn[str(mesh.guid)] = ref

    def _state(self, preview, saved) -> dict:
        document = self.document
        design = document.design
        values = {}
        for name, value in preview.values.items():
            values[name] = _formatted(value)
        return {
            "design": design,
            "selected": document.selected,
            "canUndo": bool(document.undo),
            "canRedo": bool(document.redo),
            "status": preview.status,
            "errors": preview.errors,
            "values": values,
            "stepValues": {step_id: {key: _formatted(value) for key, value in fields.items()} for step_id, fields in preview.step_values.items()},
            "results": {step_id: _formatted(value) for step_id, value in preview.results.items()},
            "points": {step_id: ", ".join(f"{v:.1f}" for v in point) for step_id, point in preview.points.items()},
            "error": preview.error,
            "topology": preview.topology,
            "topologyWarning": preview.topology_warning,
            "code": saved.source,
            "lines": {owner: list(span) for owner, span in saved.lines.items()},
            "fileName": file_name(design),
            "references": {step["id"]: references(design, step["id"]) for step in design["steps"]},
            "uses": _uses(saved.checked),
            "dimensions": self._dimensions(preview) if self._layer(DIMENSIONS_LAYER)[0] else [],
            "machining": _machining(preview, document.selected),
            "trials": [{key: trial[key] for key in ("id", "group", "label", "status", "step", "message")} for trial in document.trials or []],
            "trialsStale": document.trials is not None and document.trials_of != _trial_key(design),
            "anchors": {step_id: {"kind": _kind(anchor), "role": anchor.role, "beams": [beam.name for beam in anchor.elements]} for step_id, anchor in preview.anchors.items()},
            "fastener": self._fastener_state(preview),
            "vocabulary": vocabulary(),
        }


def preview_steps(design):
    """The steps the preview runs: not suppressed, before the marker."""
    marker = design.get("marker")
    for index, step in enumerate(design["steps"]):
        if step.get("suppressed") or (marker is not None and index >= marker):
            continue
        yield step, None


def vocabulary() -> dict:
    """What the browser needs to draw the forms: kinds of step and parameter, sides, topologies."""
    from .expressions import FUNCTIONS
    from .expressions import MEASUREMENTS

    return {
        "stepKinds": {
            kind: {
                "label": spec["label"],
                "help": spec["help"],
                "category": spec["category"],
                "makes": spec.get("makes"),
                "fields": [
                    {
                        "key": field.key,
                        "label": field.label,
                        "type": field.type,
                        "section": field.section,
                        "unit": field.unit,
                        "help": field.help,
                        "options": [list(option) for option in field.options],
                    }
                    for field in spec["fields"]
                ],
            }
            for kind, spec in STEP_KINDS.items()
        },
        "parameterKinds": PARAMETER_KINDS,
        "sides": {key: SIDES[key] for key in LONG_SIDES},
        "categories": {key: {"label": label, "help": text} for key, (label, text) in CATEGORIES.items()},
        # the dicts' order may not survive the trip to the browser
        "order": {
            "categories": list(CATEGORIES),
            "stepKinds": list(STEP_KINDS),
            "topologies": list(TOPOLOGIES),
            "sides": list(LONG_SIDES),
        },
        "topologies": {key: label for key, (label, _, _) in TOPOLOGIES.items()},
        "measurements": {key: text for key, (text, _) in MEASUREMENTS.items()},
        "functions": {key: text for key, (_, text) in FUNCTIONS.items()},
        "templates": [[key, label, text] for key, (label, text, _) in TEMPLATES.items()],
    }


def _uses(checked) -> dict:
    """What each usable step uses by name: step id -> the parameters, measurements and
    planes or points of earlier steps, in the order they appear."""
    result = {}
    for step, expressions in checked.steps:
        names = []
        for value in step["fields"].values():
            if isinstance(value, str) and value.startswith("@"):
                names.append(value[1:])
        for expression in expressions.values():
            names.extend(sorted(expression.parameters))
        result[step["id"]] = list(dict.fromkeys(names))
    return result


def _kind(anchor) -> str:
    """An anchor's kind: "FACE", "AXIS" or "POINT"."""
    return getattr(anchor.kind, "name", str(anchor.kind))


def _formatted(value):
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return f"{value:.6g}" if isinstance(value, float) else str(value)
    return str(value)


#: What a pick in the view says when nothing there can go in the field
_NOTHING_TO_PICK = {
    "side": "Click a long side of that beam",
    "plane": "Click a side of a beam, or a plane",
    "place": "Click a side of a beam, a plane or a point",
    "point": "Click a beam near the point you want (the joint, or an end of its axis), or a point",
    "pivot": "Click a beam near the point you want, or a point",
    "direction": "Click a side of a beam or a plane (its normal); Shift+click a beam for its axis",
    "axis": "Click a side of a beam or a plane (its normal); Shift+click a beam for its axis",
}


def _projected(point, plane):
    """`point` moved onto `plane`, square to it."""
    normal = plane.normal.unitized()
    return point - normal * normal.dot(point - plane.point)


def _trial_key(design):
    """What the trials depend on, but the test beams (showing a trial moves them)."""
    import json

    return json.dumps({key: design[key] for key in ("topology", "roles", "parameters", "steps", "marker")}, sort_keys=True)


def _machining(preview, step_id):
    """What the BTLx processings of a step say, for the carpenter: ``[{"beam", "kind", "values": [[name, value]]}]``."""
    result = []
    for beam, feature in preview.features.get(step_id, []) if step_id else []:
        try:
            values = feature.params.as_dict()
        except Exception:
            continue
        shown = []
        for name, value in values.items():
            try:
                value = f"{float(value):g}"
            except (TypeError, ValueError):
                value = str(value)
            shown.append([name, value])
        result.append({"beam": beam.name, "kind": display.feature_kind(feature), "values": shown})
    return result
