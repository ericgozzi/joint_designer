"""The Joint Designer: design a compas_timber joint on a timeline, save it as a Python file.

python app.py                                   # a new joint
python app.py examples/notched_t_butt_joint.py  # open a file it made
python app.py --port 9021 --no-browser
"""

import argparse

from compas_threejs.viewer import App
from compas_threejs_essentials import Essentials
from compas_threejs_layers import Layers

from compas_threejs_joints import FastenerDesigner
from compas_threejs_joints import JointDesigner

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("file", nargs="?", help="a joint file (.py) the designer made")
parser.add_argument("--port", type=int, default=9001)
parser.add_argument("--no-browser", action="store_true")
args = parser.parse_args()

app = App(websocket_port=args.port)
# Layers: show, hide or see through each test beam, the planes, the points, the selected step
layers = Layers(controls=("visible", "ghost", "isolate", "count"))
essentials = Essentials()  # the gizmo that moves and turns the test beams
# The fastener designer: a tab of its own, opened from the joint's Fastener panel
fasteners = FastenerDesigner(plugins=[essentials])
designer = JointDesigner(layers=layers, fasteners=fasteners)
app.plugins = [essentials, layers, designer, fasteners]

if args.file:
    designer.load(args.file)

app.start(show=not args.no_browser)
