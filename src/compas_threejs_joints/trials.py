"""Trials: the joint run on other test beams, to see where it stops working.

A joint drawn on one pair of beams at 90° may fail at 60°, or on a thinner beam. `trials`
runs the generated joint on variations of the design's test beams - the second beam turned
to other angles, the first sloped, each beam thinner and thicker - and on each parameter's
minimum and maximum, and says which work and, for those that don't, which step fails.
"""

import copy
import math

from compas.geometry import Point
from compas.geometry import Rotation
from compas.geometry import Vector
from compas.geometry import intersection_line_line

from . import display
from .codegen import generate
from .design import parameter_range
from .runtime import run

#: The angles between the first two beams to try, in degrees
ANGLES = (30, 45, 60, 75, 90, 105, 120, 135, 150)
#: How much the first beam is sloped, in degrees (around the second beam's axis)
SLOPES = (-30, -15, 15, 30)
#: The section factors to try on each beam
SIZES = ((0.5, "half as thick"), (1.5, "half again as thick"))


def _pivot(beams):
    """Where the first two beams' axes meet (the middle of their closest points), in mm."""
    a, b = (Point(*beams[0]["start"]), Point(*beams[0]["end"])), (Point(*beams[1]["start"]), Point(*beams[1]["end"]))
    found = intersection_line_line(a, b)
    if not found or found[0] is None:
        return Point(*beams[0]["end"])
    p, q = Point(*found[0]), Point(*found[1])
    return (p + q) * 0.5


def _away(beam, pivot):
    """The direction from `pivot` to the beam's farther end."""
    start, end = Point(*beam["start"]), Point(*beam["end"])
    far = start if pivot.distance_to_point(start) > pivot.distance_to_point(end) else end
    vector = far - pivot
    return vector.unitized() if vector.length > 1e-6 else Vector(*beam["end"]) - Vector(*beam["start"])


def _turned(beam, rotation):
    beam = copy.deepcopy(beam)
    beam["start"] = [round(v, 3) for v in Point(*beam["start"]).transformed(rotation)]
    beam["end"] = [round(v, 3) for v in Point(*beam["end"]).transformed(rotation)]
    beam["normal"] = [round(v, 6) for v in Vector(*beam["normal"]).transformed(rotation)]
    return beam


def angle_between(beams):
    """The angle between the first two beams, from where they meet to their far ends, in degrees."""
    pivot = _pivot(beams)
    return math.degrees(_away(beams[0], pivot).angle(_away(beams[1], pivot)))


def variations(design):
    """The test beams to try: ``[(group, label, beams)]``."""
    beams = design["beams"]
    roles = design["roles"]
    result = []
    pivot = _pivot(beams)
    u, v = _away(beams[0], pivot), _away(beams[1], pivot)
    axis = u.cross(v)
    if axis.length < 1e-6:
        axis = Vector(*beams[0]["normal"])
    axis.unitize()
    now = math.degrees(u.angle(v))
    for angle in ANGLES:
        if abs(angle - now) < 0.5:
            continue
        rotation = Rotation.from_axis_and_angle(axis, math.radians(angle - now), point=pivot)
        turned = [beams[0], _turned(beams[1], rotation), *beams[2:]]
        result.append(("Angle", f"{angle}° between {roles[0]} and {roles[1]}", turned))
    for slope in SLOPES:
        rotation = Rotation.from_axis_and_angle(v, math.radians(slope), point=pivot)
        sloped = [_turned(beams[0], rotation), *beams[1:]]
        result.append(("Slope", f"{roles[0]} sloped {slope:+d}°", sloped))
    for index, role in enumerate(roles):
        for factor, words in SIZES:
            sized = copy.deepcopy(beams)
            sized[index]["width"] = round(beams[index]["width"] * factor, 1)
            sized[index]["height"] = round(beams[index]["height"] * factor, 1)
            label = f"{role} {sized[index]['width']:g} × {sized[index]['height']:g} ({words})"
            result.append(("Size", label, sized))
    return result


def _outcome(design, generated=None):
    """Runs the joint on `design`'s test beams: ``(status, step label or None, message)``,
    status "ok", "error" or "warning" (the beams no longer meet as the topology says)."""
    generated = generated or generate(design, until_marker=True)
    preview = run(generated, design)
    labels = {step["id"]: step["label"] for step in design["steps"]}
    if preview.error:
        return "error", None, preview.error.splitlines()[0]
    for owner, message in preview.errors.items():
        if preview.status.get(owner) == "error":
            return "error", labels.get(owner, owner.removeprefix("param:")), message
    step_of = {id(feature): step_id for step_id, features in preview.features.items() for _, feature in features}
    for beam in preview.beams:
        _, failures = display.beam_mesh(beam)
        for feature, message in failures:
            step_id = step_of.get(id(feature))
            return "error", labels.get(step_id, "a processing"), f"The feature can't be made on {beam.name}: {message}"
    if preview.topology_warning:
        return "warning", None, preview.topology_warning
    return "ok", None, ""


def trials(design):
    """Runs the joint on each variation, and with each parameter at its minimum and maximum.

    Returns ``[{"id", "group", "label", "status", "step", "message", "beams", "parameter"}]``,
    in the order of `variations`, then the parameters'.
    """
    generated = generate(design, until_marker=True)
    result = []
    for number, (group, label, beams) in enumerate(variations(design)):
        varied = copy.deepcopy(design)
        varied["beams"] = beams
        status, step, message = _outcome(varied, generated)
        result.append({"id": f"t{number}", "group": group, "label": label, "status": status, "step": step, "message": message, "beams": beams, "parameter": None})
    for parameter in design["parameters"]:
        if parameter["kind"] == "bool":
            continue
        try:
            bounds = parameter_range(parameter)
        except ValueError:
            continue
        for word, bound in zip(("minimum", "maximum"), bounds):
            if bound is None:
                continue
            varied = copy.deepcopy(design)
            text = f"{bound:g}"
            next(p for p in varied["parameters"] if p["name"] == parameter["name"])["expression"] = text
            status, step, message = _outcome(varied)
            result.append(
                {
                    "id": f"t{len(result)}",
                    "group": "Parameters",
                    "label": f"{parameter['name']} = {text} (its {word})",
                    "status": status,
                    "step": step,
                    "message": message,
                    "beams": None,
                    "parameter": [parameter["name"], text],
                }
            )
    return result
