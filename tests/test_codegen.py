import ast
import datetime

import pytest
from compas_timber.connections import TButtJoint
from compas_timber.model import TimberModel

from compas_threejs_joints.codegen import generate
from compas_threejs_joints.design import check
from compas_threejs_joints.design import default_design
from compas_threejs_joints.design import new_parameter
from compas_threejs_joints.design import new_step
from compas_threejs_joints.design import normalized
from compas_threejs_joints.design import rename_parameter
from compas_threejs_joints.runtime import load_class
from compas_threejs_joints.runtime import make_beams
from compas_threejs_joints.runtime import run


def t_butt_design():
    """compas_timber's TButtJoint with a mill depth, made with the designer's steps."""
    design = default_design()
    design["name"] = "DesignedTButtJoint"
    design["description"] = "The end of main_beam butts against cross_beam, which gets a lap."
    design["parameters"] = [
        {"name": "mill_depth", "expression": "20", "kind": "length", "exposed": True, "description": "Depth of the lap in cross_beam"},
    ]
    design["steps"] = [
        {"id": "s1", "kind": "plane", "label": "Butt plane", "condition": "", "suppressed": False,
         "fields": {"name": "butt_plane", "base": "cross_beam.ref", "offset": "mill_depth", "tilt": "0", "flip": True}},
        {"id": "s2", "kind": "extend", "label": "Extend main beam", "condition": "", "suppressed": False,
         "fields": {"beam": "main_beam", "plane": "@butt_plane"}},
        {"id": "s3", "kind": "cut", "label": "Cut main beam", "condition": "", "suppressed": False,
         "fields": {"beam": "main_beam", "plane": "@butt_plane", "side": "ref"}},
        {"id": "s4", "kind": "lap", "label": "Lap in cross beam", "condition": "mill_depth > 0", "suppressed": False,
         "fields": {"beam": "cross_beam", "plane": "main_beam.ref", "width": "main_beam.side_depth", "depth": "mill_depth", "side": "ref"}},
    ]  # fmt: skip
    return normalized(design)


def params(beam):
    return [(type(f).__name__.replace("Proxy", ""), f.params.as_dict() if hasattr(f, "params") else None) for f in beam.features]


def test_generated_t_butt_matches_compas_timber():
    design = t_butt_design()
    generated = generate(design, today=datetime.date(2026, 12, 7))
    ast.parse(generated.source)
    cls = load_class(generated)

    beams = make_beams(design)
    model = TimberModel()
    for beam in beams:
        model.add_element(beam)
    cls.create(model, *beams, mill_depth=20)
    assert not model.process_joinery()
    designed = [params(beam) for beam in beams]

    beams = make_beams(design)
    model = TimberModel()
    for beam in beams:
        model.add_element(beam)
    TButtJoint.create(model, *beams, mill_depth=20)
    assert not model.process_joinery()
    original = [params(beam) for beam in beams]

    # JackRafterCutProxy only becomes a JackRafterCut (with params) when unproxied
    designed = [[(name, p) for name, p in beam] for beam in designed]
    assert [[name for name, _ in beam] for beam in designed] == [[name for name, _ in beam] for beam in original]
    assert designed[1] == original[1]  # the lap in cross_beam


def test_preview_says_what_each_step_did():
    design = t_butt_design()
    preview = run(generate(design, until_marker=True), design)
    assert preview.error is None, preview.error
    assert preview.topology == "T" and preview.topology_warning is None
    assert preview.status == {"s1": "ok", "s2": "ok", "s3": "ok", "s4": "ok", "param:mill_depth": "ok"}
    assert [type(f).__name__ for _, f in preview.features["s3"]] == ["JackRafterCutProxy"]
    assert [type(f).__name__ for _, f in preview.features["s4"]] == ["Lap"]
    assert preview.values["mill_depth"] == 20
    assert "s1" in preview.planes


def test_a_false_condition_leaves_its_step_out():
    design = t_butt_design()
    design["parameters"][0]["expression"] = "0"
    preview = run(generate(design, until_marker=True), design)
    assert preview.status["s4"] == "inactive"
    assert "s4" not in preview.features


def test_an_error_is_given_to_its_step_and_the_rest_still_runs():
    design = t_butt_design()
    design["steps"][3]["fields"]["width"] = "main_beam.colour"
    preview = run(generate(design, until_marker=True), design)
    assert preview.status["s4"] == "error"
    assert "colour" in preview.errors["s4"]
    assert preview.status["s3"] == "ok"


def test_a_step_using_a_broken_plane_is_left_out():
    design = t_butt_design()
    design["steps"][0]["fields"]["offset"] = "nope"
    checked = check(design)
    assert "s1" in checked.errors
    assert "s2" in checked.errors and "butt_plane" in checked.errors["s2"]


def test_a_runtime_error_in_a_plane_is_blamed_on_the_plane():
    design = t_butt_design()
    design["parameters"].append({"name": "zero", "expression": "0", "kind": "number", "exposed": False, "description": ""})
    design["steps"][0]["fields"]["offset"] = "mill_depth / zero"
    preview = run(generate(design, until_marker=True), design)
    assert preview.status["s1"] == "error"
    assert "division" in preview.errors["s1"]


def test_parameters_in_a_cycle_are_errors():
    design = default_design()
    design["parameters"] = [
        {"name": "a", "expression": "b + 1", "kind": "length", "exposed": True, "description": ""},
        {"name": "b", "expression": "a * 2", "kind": "length", "exposed": False, "description": ""},
        {"name": "c", "expression": "main_beam.width / 2", "kind": "length", "exposed": True, "description": ""},
    ]
    checked = check(design)
    assert set(checked.errors) == {"param:a", "param:b"}
    generated = generate(design)
    cls = load_class(generated)
    beams = make_beams(design)
    joint = cls(*beams)
    assert joint.c == 40
    joint.c = 3
    assert joint.c == 3 and joint.__data__["c"] == 3


def test_marker_and_suppressed_steps_are_left_out_of_the_preview_only():
    design = t_butt_design()
    design["marker"] = 2
    design["steps"][0]["suppressed"] = False
    preview_code = generate(design, until_marker=True).source
    saved = generate(design).source
    assert "Lap.from_plane_and_beam" not in preview_code
    assert "Lap.from_plane_and_beam" in saved


def test_every_kind_of_step_generates_running_code():
    design = t_butt_design()
    for kind in ("plane", "extend", "cut", "lap", "pocket"):
        design["steps"].append(new_step(kind, design))
    design["parameters"].append(new_parameter(design, "angle"))
    pocket = design["steps"][-1]["fields"]
    pocket.update(top="cross_beam.ref", bottom="@butt_plane", side_a="main_beam.ref", side_b="main_beam.opp", end_a="main_beam.front", end_b="main_beam.back")
    design["steps"][-2]["fields"].update(width="30", depth="10")
    design["steps"][4]["fields"].update(base="main_beam.joint_end", tilt="param_2 + angle / 10")
    generated = generate(design, until_marker=True)
    preview = run(generated, design)
    assert preview.error is None, preview.error
    assert "def main_beam_joint_end" in generated.source
    assert "def angle" in generated.source
    pocket_id = design["steps"][-1]["id"]
    assert preview.status[pocket_id] == "ok", preview.errors


def test_renaming_a_parameter_renames_its_uses():
    design = t_butt_design()
    rename_parameter(design, "mill_depth", "depth")
    assert design["steps"][0]["fields"]["offset"] == "depth"
    assert design["steps"][3]["condition"] == "depth > 0"
    assert design["steps"][3]["fields"]["width"] == "main_beam.side_depth"  # not a parameter


@pytest.mark.parametrize("text", ["__import__('os')", "main_beam.__class__", "'text'", "lambda: 1", "[1, 2]"])
def test_expressions_only_allow_arithmetic(text):
    design = default_design()
    design["parameters"] = [{"name": "bad", "expression": text, "kind": "length", "exposed": True, "description": ""}]
    assert "param:bad" in check(design).errors


def test_a_saved_file_opens_again(tmp_path):
    from compas_threejs_joints.files import NotADesignError
    from compas_threejs_joints.files import file_name
    from compas_threejs_joints.files import load
    from compas_threejs_joints.files import read_design
    from compas_threejs_joints.files import save

    design = t_butt_design()
    path = save(design, tmp_path)
    assert path.name == file_name(design) == "designed_t_butt_joint.py"
    assert load(path) == design
    with pytest.raises(NotADesignError):
        read_design("import os\nos.remove('x')\n")
    with pytest.raises(NotADesignError):
        read_design("JOINT_DESIGN = make()\n")


def test_pocket_problem_in_words():
    design = default_design()
    for kind in ("plane", "pocket"):
        design["steps"].append(new_step(kind, design))
    preview = run(generate(design, until_marker=True), design)
    assert "Top and Bottom are the same plane" in preview.errors[design["steps"][1]["id"]]
    design["steps"][0]["fields"]["offset"] = "30"
    preview = run(generate(design, until_marker=True), design)
    assert preview.status[design["steps"][1]["id"]] == "ok"


def _move_design():
    design = default_design()
    parameter = new_parameter(design)
    parameter.update(name="mill_depth", expression="30")
    design["parameters"].append(parameter)
    for kind in ("move", "move"):
        design["steps"].append(new_step(kind, design))
    turned = design["steps"][1]
    turned["fields"].update(base="main_beam.ref", angle="15", axis="main_beam.axis", distance="0")
    return design


def test_move_plane_goes_into_the_beam():
    design = _move_design()
    deeper = design["steps"][0]
    assert deeper["fields"]["distance"] == "mill_depth"
    assert deeper["fields"]["along"] == "-normal"
    preview = run(generate(design, until_marker=True), design)
    assert set(preview.status.values()) == {"ok"}, preview.errors
    side = preview.joint.cross_beam.ref_sides[preview.joint.cross_beam_ref_side_index]
    plane = preview.planes[deeper["id"]]
    depth = side.normal.dot(side.point - plane.point)
    assert depth == pytest.approx(30)  # moved mill_depth into the cross beam


def test_move_plane_axis_points_toward_the_joint():
    """Turning around a beam's axis gives the same plane whichever way the beam was drawn."""
    design = _move_design()
    turned = design["steps"][1]["id"]
    one = run(generate(design, until_marker=True), design).planes[turned]
    beam = design["beams"][0]
    beam["start"], beam["end"] = beam["end"], beam["start"]
    other = run(generate(design, until_marker=True), design).planes[turned]
    assert one.normal.dot(other.normal) == pytest.approx(1)
    assert one.normal.dot(other.point - one.point) == pytest.approx(0, abs=1e-6)
