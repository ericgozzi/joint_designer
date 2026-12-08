"""The catalogue of steps: every kind works, measurements are reused, and joints of more beams."""

import pytest

from compas_threejs_joints.catalogue import CATEGORIES
from compas_threejs_joints.catalogue import STEP_KINDS
from compas_threejs_joints.codegen import generate
from compas_threejs_joints.design import check
from compas_threejs_joints.design import default_design
from compas_threejs_joints.design import new_beam
from compas_threejs_joints.design import new_parameter
from compas_threejs_joints.design import new_step
from compas_threejs_joints.design import normalized
from compas_threejs_joints.design import remove_role
from compas_threejs_joints.runtime import run


def add(design, kind, **fields):
    step = new_step(kind, design)
    step["fields"].update(fields)
    design["steps"].append(step)
    return step


def ran(design):
    preview = run(generate(design, until_marker=True), design)
    assert preview.error is None, preview.error
    return preview


def test_every_kind_has_a_category_and_its_fields_are_known():
    for kind, spec in STEP_KINDS.items():
        assert spec["category"] in CATEGORIES, kind
        assert spec["fields"], kind


@pytest.mark.parametrize("kind", [kind for kind, spec in STEP_KINDS.items() if spec["category"] in ("geometry", "measure")])
def test_geometry_and_measures_work_as_they_start(kind):
    design = default_design()
    step = add(design, kind)
    preview = ran(design)
    assert preview.status[step["id"]] == "ok", preview.errors


@pytest.mark.parametrize("kind", ["extend_by", "cut", "lap", "pocket", "slot", "drilling", "tenon"])
def test_beams_and_processings_work_as_they_start(kind):
    design = default_design()
    step = add(design, kind)
    preview = ran(design)
    assert preview.status[step["id"]] == "ok", preview.errors
    if kind != "extend_by":
        assert preview.features[step["id"]]


def test_tenon_makes_a_tenon_and_its_mortise():
    design = default_design()
    step = add(design, "tenon")
    preview = ran(design)
    beams = [beam.name for beam, _ in preview.features[step["id"]]]
    assert beams == ["main_beam", "cross_beam"]


def test_double_cut_with_two_planes_through_the_beam():
    design = default_design()
    # two planes through the point where main_beam's axis meets cross_beam's side, turned
    # 30 degrees each way around the cross beam's front normal (vertical)
    meet = add(design, "intersection")
    face = add(design, "plane_at", point=f"@{meet['fields']['name']}", normal="cross_beam.ref")
    left = add(design, "rotate", base=f"@{face['fields']['name']}", angle="30", axis="cross_beam.front")
    right = add(design, "rotate", base=f"@{face['fields']['name']}", angle="-30", axis="cross_beam.front")
    cut = add(design, "double_cut", plane_a=f"@{left['fields']['name']}", plane_b=f"@{right['fields']['name']}")
    preview = ran(design)
    assert preview.status[cut["id"]] == "ok", preview.errors


def test_a_measurement_is_used_by_name_in_later_steps():
    design = default_design()
    depth = add(design, "distance")  # cross_beam's ref to opp: its depth across, 100
    assert depth["fields"]["name"] == "distance_1"
    moved = add(design, "move", distance="distance_1 / 4")
    preview = ran(design)
    assert preview.results[depth["id"]] == pytest.approx(100)
    assert preview.step_values[moved["id"]]["distance"] == pytest.approx(25)
    assert "def distance_1(self):" in generate(design).source


def test_a_measurement_is_not_usable_before_it_is_made():
    design = default_design()
    early = add(design, "move", distance="distance_1")
    add(design, "distance")
    checked = check(design)
    assert "measured after this step" in checked.errors[early["id"]]


def test_parameters_cannot_use_measurements():
    design = default_design()
    add(design, "distance")
    parameter = new_parameter(design)
    parameter["expression"] = "distance_1 * 2"
    design["parameters"].append(parameter)
    checked = check(design)
    assert "can't use steps' results" in checked.errors[f"param:{parameter['name']}"]


def test_a_reference_of_the_wrong_kind_is_refused():
    design = default_design()
    point = add(design, "point")
    cut = add(design, "cut", plane=f"@{point['fields']['name']}")
    checked = check(design)
    assert "is a point; choose a side or plane" in checked.errors[cut["id"]]


def test_renaming_a_measurement_renames_its_uses():
    from compas_threejs_joints.design import rename_references

    design = default_design()
    add(design, "distance")
    moved = add(design, "move", distance="distance_1 / 4")
    rename_references(design, "distance_1", "depth")
    assert moved["fields"]["distance"] == "depth / 4"


def _three_beams(topology="K"):
    design = default_design()
    role, spec = new_beam(design)
    design["roles"].append(role)
    design["beams"].append(spec)
    design["topology"] = topology
    return design, role


def test_a_k_joint_of_three_beams():
    design, third = _three_beams()
    add(design, "lap")
    lap = add(design, "lap", plane=f"{third}.ref", width=f"{third}.side_depth")
    cut = add(design, "cut", beam=third, plane="cross_beam.ref")
    preview = ran(design)
    assert {preview.status[s["id"]] for s in design["steps"]} == {"ok"}, preview.errors
    source = generate(design).source
    assert "MAX_ELEMENT_COUNT = 3" in source
    assert "return self.elements[2]" in source
    assert "def location(self):" in source
    assert preview.features[lap["id"]] and preview.features[cut["id"]]


def test_two_beam_topologies_need_two_beams():
    design, _ = _three_beams("T")
    assert any("between 2 beams" in error for error in check(design).design_errors)
    design, _ = _three_beams("K")
    remove_role(design, 2)
    assert any("at least 3 beams" in error for error in check(design).design_errors)


def test_removing_a_beam_moves_what_faced_it():
    design, third = _three_beams()
    design["beams"][0]["faces"] = third
    remove_role(design, 2)
    assert design["beams"][0]["faces"] == "cross_beam"
    with pytest.raises(ValueError):
        remove_role(design, 1)


def test_an_old_design_gets_its_faces():
    design = default_design()
    for beam in design["beams"]:
        del beam["faces"]
    design = normalized(design)
    assert [beam["faces"] for beam in design["beams"]] == ["cross_beam", "main_beam"]
