"""Fastener anchors in the joint, the fastener designer, and the fastener tried on the joint."""

import json

from compas_threejs.viewer import App

from compas_threejs_joints import FastenerDesigner
from compas_threejs_joints import JointDesigner
from compas_threejs_joints import generate
from compas_threejs_joints.design import check
from compas_threejs_joints.design import new_step
from compas_threejs_joints.design import remove_role
from compas_threejs_joints.design import rename_role
from compas_threejs_joints.fasteners import FASTENER_KINDS
from compas_threejs_joints.fasteners import bind
from compas_threejs_joints.fasteners import check_fastener
from compas_threejs_joints.fasteners import default_fastener
from compas_threejs_joints.fasteners import default_screw
from compas_threejs_joints.fasteners import fastener_source
from compas_threejs_joints.fasteners import load_system
from compas_threejs_joints.fasteners import normalized_fastener
from compas_threejs_joints.fasteners import read_fastener
from compas_threejs_joints.fasteners import test_block as block_of
from compas_threejs_joints.runtime import run
from compas_threejs_joints.templates import template


def with_anchors():
    """The T butt template with a face anchor and an axis anchor, as TButtJoint has them."""
    design = template("t_butt")
    for kind in ("face_anchor", "axis_anchor"):
        design["steps"].append(new_step(kind, design, len(design["steps"])))
    return design


def receive(app, plugin, action, data=None):
    message = {"dispatch": "plugin", "plugin": plugin, "action": action, "data": data}
    app.on_message(json.dumps(message).encode("utf-8"))


def test_anchor_steps_publish_fastener_anchors_like_t_butt_joint():
    design = with_anchors()
    preview = run(generate(design), design)
    assert preview.error is None, preview.errors
    anchors = {anchor.role: anchor for anchor in preview.anchors.values()}
    assert set(anchors) == {"face_1", "axis_1"}
    face, axis = anchors["face_1"], anchors["axis_1"]
    assert face.kind.name == "FACE" and axis.kind.name == "AXIS"
    assert all(status == "ok" for status in preview.status.values())
    # the axis anchor's z points out of the wood, away from the main beam
    assert axis.frame.zaxis.dot(axis.frame.point - preview.joint.main_beam.centerline.midpoint) > 0
    assert "def fastener_anchors(self):" in generate(design).source


def test_two_anchors_cannot_share_a_role():
    design = with_anchors()
    design["steps"][-1]["fields"]["anchor_role"] = "face_1"
    errors = check(design).errors
    assert any("another anchor" in message for message in errors.values())


def test_anchors_follow_a_renamed_or_removed_beam():
    design = with_anchors()
    rename_role(design, "cross_beam", "post")
    anchor = next(step for step in design["steps"] if step["kind"] == "face_anchor")
    assert "post" in anchor["fields"]["beams"]
    design["roles"].append("third")
    design["beams"].append(dict(design["beams"][0]))
    anchor["fields"]["beams"].append("third")
    remove_role(design, 2)
    assert "third" not in anchor["fields"]["beams"]


def test_a_fastener_file_opens_again_and_makes_its_system():
    for kind in FASTENER_KINDS:
        design = default_fastener(kind)
        if kind == "screws":
            design["screws"].append({**default_screw(30, 0), "tilt": 15})
        assert check_fastener(design) == {}
        source = fastener_source(design)
        compile(source, "fastener.py", "exec")
        assert read_fastener(source) == normalized_fastener(design)
        beam, anchor = block_of(design)
        fastener, problem = bind(load_system(design), [anchor])
        assert problem is None and fastener.all_parts
        assert bool(beam.features) == (kind != "plate"), kind  # a plate makes nothing unless recessed


def test_the_fastener_designer_checks_names_and_numbers():
    design = default_fastener("plate")
    design["name"] = "plate"
    design["plate"]["thickness"] = 0
    errors = check_fastener(design)
    assert "name" in errors and "plate.thickness" in errors


def fastened_app():
    app = App()
    fasteners = FastenerDesigner()
    designer = JointDesigner(design=with_anchors(), fasteners=fasteners)
    app.plugins = [designer, fasteners]
    return app, designer, fasteners


def test_the_fastener_tab_is_a_workspace_of_its_own():
    app, designer, fasteners = fastened_app()
    assert fasteners not in app.main.plugins
    tab = app._tab_workspace("fastener")
    assert tab.plugins == [fasteners]


def test_the_joint_tab_tries_the_fastener_on_its_anchors():
    app, designer, fasteners = fastened_app()
    receive(app, "joint_designer", "ready")
    assert designer.document.state["fastener"]["shown"] is False
    receive(app, "joint_designer", "fastener_show", {"on": True})
    state = designer.document.state["fastener"]
    assert state["summary"]["kind"] == "screws"
    assert state["problem"] is None, state
    assert state["parts"] >= 1 and state["features"] >= 1
    axis = next(anchor for anchor in state["anchors"] if anchor["kind"] == "AXIS")
    face = next(anchor for anchor in state["anchors"] if anchor["kind"] == "FACE")
    assert axis["fits"] and not face["fits"]

    # a plate, designed in the fastener tab, goes on the face anchor
    tab = app._tab_workspace("fastener")
    fasteners.handle("set", {"field": "kind", "value": "plate"}, tab)
    state = designer.document.state["fastener"]
    assert state["summary"]["kind"] == "plate"
    assert state["problem"] is None, state
    assert state["parts"] == 1

    # turned off at its only anchor: nothing to put it on
    receive(app, "joint_designer", "fastener_anchor", {"role": face["role"], "on": False})
    assert "No anchor" in designer.document.state["fastener"]["problem"]

