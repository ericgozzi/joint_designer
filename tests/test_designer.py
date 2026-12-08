import json

import compas_pb
from compas.geometry import Translation
from compas_threejs.viewer import App

from compas_threejs_joints import JointDesigner
from compas_threejs_joints import read_design


def receive(app, action, data=None):
    """Delivers a message as the frontend's `channel.send(action, data)` would."""
    message = {"dispatch": "plugin", "plugin": "joint_designer", "action": action, "data": data}
    app.on_message(json.dumps(message).encode("utf-8"))


def sent(app, action):
    """The last message `action` the plugin sent."""
    for item in reversed(app.outbox._queue):
        try:
            message = compas_pb.pb_load_bts(item[0])
        except Exception:
            continue
        if isinstance(message, dict) and message.get("action") == action:
            return message["data"]
    return None


def state_of(app):
    """The state the designer last sent the browser."""
    return app.get_plugin("joint_designer").document.state


def designer_app():
    app = App()
    designer = JointDesigner()
    app.plugins = [designer]
    return app, designer


def test_ready_sends_the_state_and_draws_the_beams():
    app, designer = designer_app()
    receive(app, "ready")
    state = state_of(app)
    assert state["design"]["topology"] == "T"
    assert state["topology"] == "T" and state["topologyWarning"] is None
    assert "class MyJoint(Joint):" in state["code"]
    assert len(designer.document.beam_guids) == 2


def test_a_t_butt_made_from_the_browser():
    app, designer = designer_app()
    receive(app, "ready")
    receive(app, "add_parameter", {"kind": "length"})
    receive(app, "set_parameter", {"index": 0, "field": "name", "value": "mill_depth"})
    receive(app, "set_parameter", {"index": 0, "field": "expression", "value": "20"})
    receive(app, "add_step", {"kind": "plane"})
    plane = state_of(app)["selected"]
    receive(app, "set_step", {"id": plane, "field": "name", "value": "butt_plane"})
    receive(app, "set_step", {"id": plane, "field": "offset", "value": "mill_depth"})
    receive(app, "set_step", {"id": plane, "field": "flip", "value": True})
    receive(app, "add_step", {"kind": "extend"})
    receive(app, "add_step", {"kind": "cut"})
    receive(app, "add_step", {"kind": "lap"})
    lap = state_of(app)["selected"]
    for field, value in (("beam", "cross_beam"), ("plane", "main_beam.ref"), ("width", "main_beam.side_depth"), ("depth", "mill_depth")):
        receive(app, "set_step", {"id": lap, "field": field, "value": value})
    state = state_of(app)
    assert state["errors"] == {}
    assert set(state["status"].values()) == {"ok"}, state["status"]
    assert state["values"] == {"mill_depth": "20"}
    # new steps used the plane before them
    assert [s["fields"].get("plane") for s in state["design"]["steps"][1:3]] == ["@butt_plane", "@butt_plane"]

    # renaming the parameter renames its uses
    receive(app, "set_parameter", {"index": 0, "field": "name", "value": "depth"})
    state = state_of(app)
    assert state["design"]["steps"][0]["fields"]["offset"] == "depth"
    assert set(state["status"].values()) == {"ok"}

    receive(app, "save")
    download = sent(app, "download")
    assert download["name"] == "my_joint.py"
    assert read_design(download["source"]) == designer.design

    receive(app, "undo")
    assert state_of(app)["design"]["parameters"][0]["name"] == "mill_depth"
    receive(app, "redo")
    assert state_of(app)["design"]["parameters"][0]["name"] == "depth"


def test_moving_a_beam_with_the_gizmo_moves_it_in_the_design():
    app, designer = designer_app()
    receive(app, "ready")
    guid = designer.document.beam_guids[0]
    geometry = app.find_geometry(guid)
    for callback in app._transform_callbacks:
        callback(geometry, Translation.from_vector([0.1, 0, 0]), app.main)  # 0.1 m in the viewer
    beam = designer.design["beams"][0]
    assert beam["start"] == [100, 900, 0] and beam["end"] == [100, 0, 0]
    # still a T: main_beam's end on cross_beam's side
    assert state_of(app)["topologyWarning"] is None
    assert designer.document.beam_guids[0] == guid  # the same object in the viewer


def test_moving_the_beams_apart_warns():
    app, _ = designer_app()
    receive(app, "ready")
    receive(app, "set_beam", {"index": 0, "field": "end", "value": [0, 500, 0]})
    assert "don't meet" in state_of(app)["topologyWarning"]


def test_a_bad_file_is_not_opened():
    app, designer = designer_app()
    receive(app, "ready")
    receive(app, "open", {"name": "evil.py", "source": "import os\n"})
    assert designer.design["name"] == "MyJoint"


def test_marker_and_removal():
    app, designer = designer_app()
    receive(app, "ready")
    for kind in ("plane", "cut", "cut"):
        receive(app, "select", None)
        receive(app, "add_step", {"kind": kind})
    receive(app, "set_marker", {"index": 1})
    state = state_of(app)
    ids = [s["id"] for s in state["design"]["steps"]]
    assert state["status"][ids[1]] == "skipped" and state["status"][ids[0]] == "ok"
    receive(app, "remove_step", {"id": ids[0]})
    assert designer.design["marker"] == 0


def test_beams_added_and_removed_from_the_browser():
    app, designer = designer_app()
    receive(app, "ready")
    receive(app, "add_beam")
    state = state_of(app)
    assert state["design"]["roles"] == ["main_beam", "cross_beam", "beam_3"]
    assert state["design"]["topology"] == "K"  # a T with a third beam
    assert state["error"] is None and state["topologyWarning"] is None
    assert len(designer.document.beam_guids) == 3
    receive(app, "set_design", {"field": "faces", "value": [2, "main_beam"]})
    assert state_of(app)["design"]["beams"][2]["faces"] == "main_beam"
    receive(app, "remove_beam", {"index": 2})
    state = state_of(app)
    assert state["design"]["roles"] == ["main_beam", "cross_beam"]
    assert state["design"]["topology"] == "T"
    assert len(designer.document.beam_guids) == 2


def test_the_vocabulary_keeps_the_catalogue_in_order():
    app, _ = designer_app()
    receive(app, "ready")
    vocabulary = state_of(app)["vocabulary"]
    assert vocabulary["order"]["categories"] == ["geometry", "measure", "beams", "processing", "fasteners"]
    assert vocabulary["order"]["stepKinds"][0] == "plane"
    assert all(vocabulary["stepKinds"][kind]["category"] in vocabulary["categories"] for kind in vocabulary["order"]["stepKinds"])


def test_the_layers_panel_shows_and_hides_what_the_designer_draws():
    from compas_threejs_layers import Layers

    app = App()
    layers = Layers(controls=("visible", "ghost", "isolate", "count"))
    designer = JointDesigner(layers=layers)
    app.plugins = [designer, layers]
    receive(app, "ready")
    assert [layer.name for layer in layers.layers] == ["beam:main_beam", "beam:cross_beam", "planes", "points", "selected_step", "dimensions", "anchors"]
    assert [layer.label for layer in layers.layers][:2] == ["main_beam", "cross_beam"]

    receive(app, "add_step", {"kind": "plane"})
    assert layers.count("planes") == 1
    shown = len(designer.document.shown)

    # hidden in the panel: the plane isn't drawn, the beam is hidden
    def panel(action, data):
        message = {"dispatch": "plugin", "plugin": "layers", "action": action, "data": data}
        app.on_message(json.dumps(message).encode("utf-8"))

    panel("set_visible", {"layer": "planes", "visible": False})
    assert len(designer.document.shown) == shown - 2  # the plane and its normal
    panel("set_visible", {"layer": "beam:main_beam", "visible": False})
    assert designer.document.hidden_beams == {0}
    panel("set_ghost", {"layer": "beam:cross_beam", "ghost": True})
    assert designer.document.beam_materials[1].opacity < 0.5

    # a beam added: its layer comes before Planes, and the others keep how they show
    receive(app, "add_beam")
    names = [layer.name for layer in layers.layers]
    assert names[:3] == ["beam:main_beam", "beam:cross_beam", "beam:beam_3"] and names[3] == "planes"
    assert not layers.is_visible("planes") and not layers.is_visible("beam:main_beam")
    assert layers.is_ghost("beam:cross_beam")
