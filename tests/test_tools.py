"""The designer's tools: templates, picking in the view, trials, parameter ranges, dimensions."""

import json

import pytest
from compas_threejs.viewer import App

from compas_threejs_joints import JointDesigner
from compas_threejs_joints.codegen import generate
from compas_threejs_joints.design import check
from compas_threejs_joints.design import default_design
from compas_threejs_joints.design import new_step
from compas_threejs_joints.runtime import load_class
from compas_threejs_joints.runtime import make_beams
from compas_threejs_joints.runtime import run
from compas_threejs_joints.templates import TEMPLATES
from compas_threejs_joints.templates import template
from compas_threejs_joints.trials import angle_between
from compas_threejs_joints.trials import trials
from compas_threejs_joints.trials import variations


def receive(app, action, data=None):
    message = {"dispatch": "plugin", "plugin": "joint_designer", "action": action, "data": data}
    app.on_message(json.dumps(message).encode("utf-8"))


def designer_app():
    app = App()
    designer = JointDesigner()
    app.plugins = [designer]
    receive(app, "ready")
    return app, designer


def state_of(designer):
    return designer.document.state


# ---- templates ------------------------------------------------------------------------------


@pytest.mark.parametrize("key", list(TEMPLATES))
def test_every_template_runs_without_a_problem(key):
    design = template(key)
    preview = run(generate(design, until_marker=True), design)
    assert preview.error is None, preview.error
    assert all(status == "ok" for status in preview.status.values()), preview.errors
    assert preview.topology == design["topology"] and preview.topology_warning is None


def test_new_from_a_template_is_undoable():
    app, designer = designer_app()
    receive(app, "new", {"template": "l_miter"})
    design = state_of(designer)["design"]
    assert design["name"] == "LMiterJoint" and design["topology"] == "L"
    assert design["steps"][0]["kind"] == "halfway"
    receive(app, "undo")
    assert state_of(designer)["design"]["name"] == "MyJoint"
    assert ["l_miter", "L miter"] == state_of(designer)["vocabulary"]["templates"][6][:2]


def test_the_halfway_plane_is_a_miter():
    design = template("l_miter")
    preview = run(generate(design, until_marker=True), design)
    plane = preview.planes[design["steps"][0]["id"]]
    # between main_beam (toward the joint: -y) and cross_beam (toward the joint: -x)
    assert [round(v, 3) for v in plane.normal.unitized()] == [round(v, 3) for v in [0.7071, -0.7071, 0]]


# ---- parameter ranges -------------------------------------------------------------------------


def test_a_parameter_range_is_checked_in_the_joint_and_in_the_design():
    design = template("notched_t_butt")
    design["parameters"][0].update(min="0", max="40")
    generated = generate(design)
    assert "if not 0 <= mill_depth <= 40:" in generated.source
    assert "From 0 to 40." in generated.source
    joint = load_class(generated)
    with pytest.raises(ValueError, match="mill_depth must be from 0 to 40, not 50"):
        joint(*make_beams(design), mill_depth=50)
    design["parameters"][0]["expression"] = "50"
    assert check(design).errors["param:mill_depth"] == "50 is above its maximum, 40"
    design["parameters"][0].update(expression="20", min="30")
    assert "above the maximum" not in str(check(design).errors)
    design["parameters"][0].update(min="50")
    assert check(design).errors["param:mill_depth"] == "The minimum (50) is above the maximum (40)"


def test_a_slider_drag_is_one_undo_step():
    app, designer = designer_app()
    receive(app, "new", {"template": "notched_t_butt"})
    undo = len(designer.document.undo)
    for value in ("21", "22", "23"):
        receive(app, "set_parameter", {"index": 0, "field": "expression", "value": value, "merge": "slide:0"})
    assert len(designer.document.undo) == undo + 1
    receive(app, "undo")
    assert state_of(designer)["design"]["parameters"][0]["expression"] == "20"


# ---- trials -----------------------------------------------------------------------------------


def test_variations_turn_slope_and_resize_the_beams():
    design = default_design()
    found = variations(design)
    angles = [label for group, label, _ in found if group == "Angle"]
    assert len(angles) == 8 and "90°" not in " ".join(angles)  # 90° is the beams as they are
    turned = next(beams for group, label, beams in found if label.startswith("60°"))
    assert round(angle_between(turned)) == 60
    assert {group for group, _, _ in found} == {"Angle", "Slope", "Size"}


def test_trials_find_where_a_joint_stops_working():
    design = template("pegged_tenon")
    design["parameters"][0].update(min="0", max="80")
    found = trials(design)
    by_label = {trial["label"]: trial for trial in found}
    assert by_label["main_beam sloped +30°"]["status"] == "error"
    assert by_label["main_beam sloped +30°"]["step"] == "Peg hole in main beam"
    assert by_label["60° between main_beam and cross_beam"]["status"] == "ok"
    assert by_label["tenon_length = 0 (its minimum)"]["status"] == "error"


def test_a_trial_is_shown_on_the_test_beams():
    app, designer = designer_app()
    receive(app, "run_trials")
    state = state_of(designer)
    assert state["trials"] and not state["trialsStale"]
    sixty = next(trial for trial in state["trials"] if trial["label"].startswith("60°"))
    receive(app, "show_trial", {"id": sixty["id"]})
    assert round(angle_between(designer.document.design["beams"])) == 60
    assert not state_of(designer)["trialsStale"]  # the beams moved, the timeline didn't
    receive(app, "show_trial", {"id": "tested"})
    assert round(angle_between(designer.document.design["beams"])) == 90
    receive(app, "add_step", {"kind": "cut"})
    assert state_of(designer)["trialsStale"]


# ---- picking in the view ----------------------------------------------------------------------


def pick(app, designer, step_id, field, type_, point_mm, beam_index=1, **extra):
    guid = designer.document.beam_guids[beam_index]
    hit = {"guid": guid, "point": [value / 1000 for value in point_mm]}
    receive(app, "pick", {"stepId": step_id, "field": field, "type": type_, "hits": [hit], **extra})


def test_picking_a_side_of_a_beam_sets_a_plane_field():
    app, designer = designer_app()
    receive(app, "add_step", {"kind": "cut"})
    step = state_of(designer)["selected"]
    # cross_beam: 100 wide (y), 200 high (z), along x; its ref side faces main_beam (+y)
    pick(app, designer, step, "plane", "plane", [100, -50, 0])
    assert designer.document.design["steps"][0]["fields"]["plane"] == "cross_beam.opp"
    pick(app, designer, step, "plane", "plane", [100, 50, 0])
    assert designer.document.design["steps"][0]["fields"]["plane"] == "cross_beam.ref"


def test_picking_a_long_side_and_a_point():
    app, designer = designer_app()
    receive(app, "add_step", {"kind": "lap"})
    step = state_of(designer)["selected"]
    pick(app, designer, step, "side", "side", [100, 0, 100], beam="cross_beam")  # its top
    assert designer.document.design["steps"][0]["fields"]["side"] == "front"
    receive(app, "add_step", {"kind": "point"})
    point_step = state_of(designer)["selected"]
    pick(app, designer, point_step, "base", "point", [0, 600, 0], beam_index=0)  # main_beam's far end
    assert designer.document.design["steps"][1]["fields"]["base"] == "main_beam.far_point"


def test_picking_a_plane_made_before_and_hovering():
    app, designer = designer_app()
    receive(app, "add_step", {"kind": "plane"})  # plane_1, on cross_beam.ref
    receive(app, "add_step", {"kind": "cut"})
    cut = state_of(designer)["selected"]
    drawn = next(guid for guid, ref in designer.document.drawn.items() if ref == "@plane_1")
    hits = [{"guid": drawn, "point": [0, 0.05, 0]}]
    receive(app, "pick_hover", {"stepId": cut, "field": "plane", "type": "plane", "hits": hits})
    assert designer.document.hover_ref == "@plane_1"
    receive(app, "pick", {"stepId": cut, "field": "plane", "type": "plane", "hits": hits})
    assert designer.document.design["steps"][1]["fields"]["plane"] == "@plane_1"


def test_a_pick_that_cant_go_in_the_field_changes_nothing():
    app, designer = designer_app()
    receive(app, "add_step", {"kind": "lap"})
    step = state_of(designer)["selected"]
    pick(app, designer, step, "side", "side", [0, 600, 80], beam_index=0, beam="cross_beam")  # main_beam: not the lap's
    assert designer.document.design["steps"][0]["fields"]["side"] == "ref"


# ---- dimensions and machining values ----------------------------------------------------------


def test_a_distance_is_a_dimension_and_a_cut_shows_its_btlx_values():
    app, designer = designer_app()
    receive(app, "add_step", {"kind": "distance"})  # cross_beam.ref to .opp: 100
    dimensions = state_of(designer)["dimensions"]
    assert len(dimensions) == 1 and dimensions[0]["text"] == "distance_1 = 100 mm"
    a, b = dimensions[0]["a"], dimensions[0]["b"]
    assert abs(sum((p - q) ** 2 for p, q in zip(a, b)) ** 0.5 - 0.1) < 1e-6
    receive(app, "add_step", {"kind": "cut"})
    machining = state_of(designer)["machining"]
    assert machining[0]["beam"] == "main_beam" and machining[0]["kind"] == "JackRafterCut"
    assert dict(machining[0]["values"])["Angle"] == "90"


def test_a_halfway_plane_needs_two_different_directions():
    design = default_design()
    step = new_step("halfway", design)
    step["fields"]["b"] = step["fields"]["a"]
    design["steps"].append(step)
    assert check(design).errors[step["id"]] == "The two directions are the same: choose two different ones"
