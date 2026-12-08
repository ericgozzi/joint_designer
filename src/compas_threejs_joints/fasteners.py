"""Fasteners: a fastener system designed as plain data, written as a Python file.

compas_timber splits a fastener in two. A joint publishes *anchors* - where a fastener may
attach (`FastenerAnchor`: a FACE, an AXIS or a POINT, with a frame). A `FastenerSystem` is
the recipe - screws, a dowel, a plate - that knows nothing of any joint: `system.bind(anchors)`
makes a `Fastener` at those anchors, and `fastener.apply_fastening_features()` drills or
recesses the beams.

The Joint Designer designs anchors as timeline steps (the joint's `fastener_anchors`). This
module designs the system, a separate file: a function returning it, e.g. ::

    def pair_of_screws():
        screws = [Screw(8, 120, placement_frame=...), ...]
        return ScrewFastenerSystem(screws, name="PairOfScrews")

A fastener design is a dict:

- ``name``: the system's name, ``PairOfScrews`` (its function: ``pair_of_screws``);
- ``kind``: ``"screws"``, ``"dowel"`` or ``"plate"``, and that kind's numbers, in mm and
  degrees: ``screws``, a list of ``{diameter, length, x, y, z, tilt, precise}`` (a screw's
  place in the anchor's frame: x, y across, z along - negative is deeper - and tilted around
  the frame's x-axis); ``dowel`` ``{diameter, length}``; ``plate`` ``{width, height,
  thickness, recess, recess_offset}``.
"""

import ast
import copy
import datetime
import math
import re

from compas.geometry import Frame
from compas.geometry import Line
from compas.geometry import Point
from compas.geometry import Vector

from .codegen import TAG
from .codegen import literal
from .codegen import version
from .expressions import is_identifier

FASTENER_VERSION = 1

#: Kinds of fastener: kind -> (label, what it is, the anchor kinds it binds to)
FASTENER_KINDS = {
    "screws": ("Screws", "A pattern of screws at each anchor, placed in the anchor's frame.", ("AXIS", "POINT")),
    "dowel": ("Dowel", "One dowel at each anchor, along its axis.", ("AXIS",)),
    "plate": ("Plate", "One rectangular plate at each anchor, on the face; it may be recessed into the wood.", ("FACE",)),
}

#: The numbers of each kind: key -> (label, unit, smallest allowed or None)
SCREW_FIELDS = {
    "diameter": ("Diameter", "mm", 0.1),
    "length": ("Length", "mm", 0.1),
    "x": ("x", "mm", None),
    "y": ("y", "mm", None),
    "z": ("Depth (z)", "mm", None),
    "tilt": ("Tilt", "°", None),
}
DOWEL_FIELDS = {"diameter": ("Diameter", "mm", 0.1), "length": ("Length", "mm", 0.1)}
PLATE_FIELDS = {
    "width": ("Width (x)", "mm", 0.1),
    "height": ("Height (y)", "mm", 0.1),
    "thickness": ("Thickness", "mm", 0.1),
    "recess": ("Recess depth", "mm", 0),
    "recess_offset": ("Recess offset", "mm", None),
}


class NotAFastenerError(ValueError):
    """A file the fastener designer can't open."""


def default_screw(x=0.0, y=0.0):
    return {"diameter": 8, "length": 120, "x": x, "y": y, "z": 0, "tilt": 0, "precise": False}


def default_fastener(kind="screws") -> dict:
    """A new fastener design of `kind`."""
    names = {"screws": "MyScrews", "dowel": "MyDowel", "plate": "MyPlate"}
    return {
        "version": FASTENER_VERSION,
        "name": names.get(kind, "MyFastener"),
        "description": "",
        "kind": kind,
        "screws": [default_screw()],
        "dowel": {"diameter": 16, "length": 140},
        "plate": {"width": 200, "height": 120, "thickness": 6, "recess": 0, "recess_offset": 0},
    }


def normalized_fastener(data: dict) -> dict:
    """A copy of a fastener design, with what is missing filled in."""
    design = default_fastener(data.get("kind", "screws"))
    design.update(copy.deepcopy(data))
    design["version"] = FASTENER_VERSION
    for key in ("dowel", "plate"):
        merged = default_fastener()[key]
        merged.update(design.get(key) or {})
        design[key] = merged
    design["screws"] = [{**default_screw(), **screw} for screw in design.get("screws") or []]
    return design


def accepts(design) -> tuple:
    """The anchor kinds a design's system binds to: ("AXIS", "POINT"), ..."""
    return FASTENER_KINDS[design["kind"]][2]


def function_name(design) -> str:
    """The function returning the system: ``PairOfScrews`` -> ``pair_of_screws``."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", design["name"]).lower()


def file_name(design) -> str:
    return f"{function_name(design)}.py"


def check_fastener(design) -> dict:
    """What is wrong with a fastener design: ``{where: message}`` - "name", "screws.0.diameter", ..."""
    errors = {}
    if not is_identifier(design.get("name", "")) or not design["name"][:1].isupper():
        errors["name"] = "A class-like name, e.g. PairOfScrews"
    if design.get("kind") not in FASTENER_KINDS:
        errors["kind"] = f"One of {', '.join(FASTENER_KINDS)}"
        return errors

    def numbers(values, fields, where):
        for key, (label, _, smallest) in fields.items():
            value = values.get(key)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                errors[f"{where}.{key}"] = f"{label}: a number"
            elif smallest is not None and value < smallest:
                errors[f"{where}.{key}"] = f"{label}: at least {smallest:g}" if smallest else f"{label}: not below 0"

    if design["kind"] == "screws":
        if not design["screws"]:
            errors["screws"] = "Add a screw"
        for index, screw in enumerate(design["screws"]):
            numbers(screw, SCREW_FIELDS, f"screws.{index}")
    elif design["kind"] == "dowel":
        numbers(design["dowel"], DOWEL_FIELDS, "dowel")
    else:
        numbers(design["plate"], PLATE_FIELDS, "plate")
    return errors


# ---- the file ---------------------------------------------------------------------------------


def _number(value) -> str:
    return repr(int(value)) if float(value).is_integer() else repr(round(float(value), 6))


def _screw_code(screw) -> tuple:
    """A screw as code, and the imports it needs."""
    imports = set()
    args = [_number(screw["diameter"]), _number(screw["length"])]
    x, y, z, tilt = (screw[key] for key in ("x", "y", "z", "tilt"))
    if any((x, y, z, tilt)):
        imports |= {"from compas.geometry import Frame", "from compas.geometry import Point", "from compas.geometry import Vector"}
        if tilt:
            imports.add("import math")
            yaxis = f"Vector(0, math.cos(math.radians({_number(tilt)})), math.sin(math.radians({_number(tilt)})))"
        else:
            yaxis = "Vector.Yaxis()"
        args.append(f"placement_frame=Frame(Point({_number(x)}, {_number(y)}, {_number(z)}), Vector.Xaxis(), {yaxis})")
    if screw.get("precise"):
        args.append("precise=True")
    return f"Screw({', '.join(args)})", imports


def _describe(design) -> str:
    kind = design["kind"]
    if kind == "screws":
        parts = []
        for screw in design["screws"]:
            text = f"Ø{_number(screw['diameter'])}x{_number(screw['length'])}"
            if screw["x"] or screw["y"]:
                text += f" at ({_number(screw['x'])}, {_number(screw['y'])})"
            if screw["tilt"]:
                text += f" tilted {_number(screw['tilt'])}°"
            parts.append(text)
        return f"{len(parts)} screw{'s' if len(parts) != 1 else ''} at each anchor: " + ", ".join(parts) + "."
    if kind == "dowel":
        dowel = design["dowel"]
        return f"A Ø{_number(dowel['diameter'])}x{_number(dowel['length'])} dowel at each anchor."
    plate = design["plate"]
    text = f"A {_number(plate['width'])} x {_number(plate['height'])} x {_number(plate['thickness'])} plate at each anchor"
    return text + (f", recessed {_number(plate['recess'])} into the wood." if plate["recess"] else ".")


def fastener_source(design, today=None) -> str:
    """The fastener design as a Python file: a function returning its FastenerSystem, then
    ``FASTENER_DESIGN``, which the designer reads to open it again."""
    today = today or datetime.date.today()
    name, function = design["name"], function_name(design)
    description = design.get("description", "").strip() or _describe(design)
    kinds = " or ".join(accepts(design))
    imports = set()
    body = []
    if design["kind"] == "screws":
        imports |= {"from compas_timber.fasteners import Screw", "from compas_timber.fasteners import ScrewFastenerSystem"}
        body.append("screws = [")
        for screw in design["screws"]:
            code, needs = _screw_code(screw)
            imports |= needs
            body.append(f"    {code},")
        body.append("]")
        body.append(f'return ScrewFastenerSystem(screws, name="{name}")')
    elif design["kind"] == "dowel":
        imports.add("from compas_timber.fasteners import DowelFastenerSystem")
        dowel = design["dowel"]
        body.append(f'return DowelFastenerSystem({_number(dowel["diameter"])}, {_number(dowel["length"])}, name="{name}")')
    else:
        imports.add("from compas_timber.fasteners import PlateFastenerSystem")
        plate = design["plate"]
        args = [_number(plate[key]) for key in ("width", "height", "thickness")]
        if plate["recess"]:
            args.append(f"recess={_number(plate['recess'])}")
        if plate["recess_offset"]:
            args.append(f"recess_offset={_number(plate['recess_offset'])}")
        body.append(f'return PlateFastenerSystem({", ".join(args)}, name="{name}")')

    lines = [
        f'"""{name}: {description.splitlines()[0]}',
        "",
        f"{TAG}'s fastener designer (compas_threejs_joints {version()}) on {today.isoformat()}.",
        f"A compas_timber fastener system: it binds to a joint's {kinds} anchors, e.g. ::",
        "",
        f"    system = {function}()",
        f'    fastener = system.bind(joint.fastener_anchors.of_kind(AnchorKind.{accepts(design)[0]}))',
        "    model.add_fastener(fastener, joint.elements)",
        "    fastener.apply_fastening_features()",
        "",
        "To change it, open this file in the fastener designer. It reads FASTENER_DESIGN at the end",
        "of the file and writes the whole file again, so changes made here by hand are lost then.",
        '"""',
        "",
    ]
    standard = sorted(i for i in imports if i.startswith("import "))
    third = sorted(i for i in imports if i.startswith("from "))
    lines += standard + ([""] if standard else []) + third + ["", ""]
    lines.append(f"def {function}():")
    lines.append(f'    """{_describe(design)}"""')
    lines += [f"    {line}" for line in body]
    lines += ["", "", "# The design this file was generated from: the fastener designer opens the file with it."]
    lines.append(f"FASTENER_DESIGN = {literal(design)}")
    return "\n".join(lines) + "\n"


def read_fastener(source: str) -> dict:
    """The fastener design in a generated file's text: its ``FASTENER_DESIGN``, read as a
    literal (the file is not run)."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        raise NotAFastenerError(f"Not a Python file: {error.msg} (line {error.lineno})") from None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "FASTENER_DESIGN" for t in node.targets):
            try:
                design = ast.literal_eval(node.value)
            except ValueError:
                raise NotAFastenerError("FASTENER_DESIGN is not plain data") from None
            if not isinstance(design, dict) or "kind" not in design:
                raise NotAFastenerError("FASTENER_DESIGN is not a fastener's design")
            if design.get("version", FASTENER_VERSION) > FASTENER_VERSION:
                raise NotAFastenerError("Made by a newer fastener designer")
            return normalized_fastener(design)
    raise NotAFastenerError("Not made by the fastener designer: it has no FASTENER_DESIGN")


def load_system(design):
    """The FastenerSystem of a design, made by running its generated file's function (only
    the designer's own generated code is run, never a file's)."""
    namespace = {"__name__": "compas_threejs_joints.fastener_preview"}
    exec(compile(fastener_source(design), "<fastener>", "exec"), namespace)
    return namespace[function_name(design)]()


# ---- previews ---------------------------------------------------------------------------------


def bind(system, anchors):
    """Binds `system` to `anchors` and applies its features to their beams: ``(fastener,
    problem)``, problem a message (the fastener None) if it can't be bound."""
    try:
        fastener = system.bind(anchors)
        fastener.apply_fastening_features()
    except Exception as error:
        return None, str(error) or type(error).__name__
    return fastener, None


def test_block(design):
    """What the fastener tab shows it on: a block of timber and one anchor of the kind the
    system takes, on the block's top face (its z out of the wood): ``(beam, anchor)``."""
    from compas_timber.elements import Beam
    from compas_timber.fasteners import AnchorKind
    from compas_timber.fasteners import FastenerAnchor

    size = 160.0
    if design["kind"] == "plate":
        size = max(160.0, design["plate"]["height"] + 40)
    elif design["kind"] == "screws":
        size = max([160.0] + [screw["length"] + 40 for screw in design["screws"]])
    elif design["kind"] == "dowel":
        size = max(160.0, design["dowel"]["length"] + 40)
    length = 600.0
    if design["kind"] == "plate":
        length = max(length, design["plate"]["width"] + 200)
    beam = Beam.from_centerline(Line(Point(-length / 2, 0, 0), Point(length / 2, 0, 0)), size, size, z_vector=Vector(0, 0, 1))
    beam.name = "test block"
    top = next(index for index, side in enumerate(beam.ref_sides[:4]) if side.normal.dot(Vector(0, 0, 1)) > 0.99)
    kind = accepts(design)[0]
    frame = Frame(Point(0, 0, size / 2), Vector(1, 0, 0), Vector(0, 1, 0))
    anchor = FastenerAnchor(frame, getattr(AnchorKind, kind), [beam], ref_side_index=top, role="test")
    return beam, anchor


__all__ = [
    "FASTENER_KINDS",
    "NotAFastenerError",
    "accepts",
    "bind",
    "check_fastener",
    "default_fastener",
    "fastener_source",
    "file_name",
    "load_system",
    "normalized_fastener",
    "read_fastener",
    "test_block",
]
