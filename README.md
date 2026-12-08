# compas_threejs_joints: the Joint Designer

Design a [compas_timber](https://github.com/gramaziokohler/compas_timber) joint on a
timeline, in the compas_threejs viewer, and get it as a Python file: a `Joint` subclass you
use like compas_timber's own (`MyJoint.create(model, main_beam, cross_beam, mill_depth=20)`).

```bash
uv sync
npm install && npm run build          # both frontends, into src/compas_threejs_joints/static/joint|fastener/
uv run python app.py                                   # a new joint
uv run python app.py examples/notched_t_butt_joint.py  # open a file it made
```

## How it works

A compas_timber joint is a recipe. It knows its beams by role (`main_beam`, `cross_beam`),
finds their sides from how they meet (`beam_ref_side_incidence`), extends the blanks in
`add_extensions`, then adds BTLx processings in `add_features`. The designer builds the
same recipe:

| Part | In the designer | In the file |
| --- | --- | --- |
| Setup | class name, topology, the beams: roles, sections, which beam each one's reference side faces | the class, `SUPPORTED_TOPOLOGY`, role properties, `<role>_ref_side_index` |
| Parameters | `mill_depth = 20`, `clearance = main_beam.width / 10` | arguments of `__init__` (*Argument*) or properties |
| Geometry and measurements | the timeline's steps that make something (below) | one property each, named as in the step |
| Beams | the timeline's extensions | `add_extensions` |
| Processings | the timeline's BTLx processings | `add_features`, one numbered comment per step |

The **+** in the timeline opens the steps by category (type to find one):

| Category | Steps | What they make or do |
| --- | --- | --- |
| Geometry | Plane on a side, Move plane, Rotate plane, Plane at a point, Plane through 3 points, Halfway plane (a miter), Point, Line meets plane, Point on plane | a plane or a point, named, for later steps |
| Measure | Distance (points, planes), Angle (directions) | a number, named: later steps use it in expressions (`distance_1 / 2`) |
| Beams | Extend to plane, Extend by | longer blanks |
| Processings | Cut, Double cut, Lap, Pocket, Slot, Drilling, Tenon & mortise | the features |

**New** starts from an empty T joint or from a usual joint: T butt, notched T butt, tenon
and mortise, pegged tenon, L butt, L miter, X half lap. Each is a timeline of ordinary
steps, to change.

A step names geometry by picking it: a beam's side, its axis (it always points toward the
joint, however the beam was drawn), an end of its axis, the joint, a world axis, or a plane
or point an earlier step made. A measurement can be used by the steps after it, not by
parameters (they come before the timeline).

**Two beams or more.** *Add a beam* in the Joint panel; with three or more the topology is
Y or K, and the joint's `location` is where the first two beams' axes meet.

Any number field takes an expression: parameters, measurements made before,
`main_beam.width`/`.height`/`.side_depth`, `angle` (between the first two beams), `min`,
`max`, `sqrt`, `sin` (degrees). A step can have a condition (*Only if* `mill_depth > 0`), be
suppressed, or be rolled back with the timeline's marker.

**The Step panel** starts with *Apply on*, the beam the step works on, in that beam's
colour. Planes are picked by name ("cross_beam · Reference side", or a plane made
earlier), and pointing at one in the list highlights it in the view. Sizes show what they
come to (`= 80 mm`). A cut keeps *the rest of the beam* by default, whichever way its
plane's normal points.

**Pick in the view.** The crosshair next to a field picks its value in the view: the side
of a beam under the pointer (or, for a point, the joint or the axis end nearest it), a plane
or a point drawn by an earlier step. What is under the pointer is highlighted and named in
the field; a click sets it, Esc stops. For a direction, Shift+click takes a beam's axis.

**Sliders.** A length, angle or number parameter has a slider: drag it and the joint
follows. Its minimum and maximum (either may stay empty) are the slider's ends and are
checked: the generated `__init__` raises a `ValueError` for a value outside them, and the
docstring says them. A drag is one Undo step.

**Trials.** The Trials panel runs the joint on other beams: the second beam at 30° to 150°,
the first sloped ±15° and ±30°, each beam half and one and a half times as thick, and each
parameter at its minimum and maximum. It says which work and, for the others, which step
fails and why. Click one to see it on the test beams. They only catch errors: a lap that is
too narrow at 30° still "works".

**Dimensions and machining values.** Each Distance step is drawn as a dimension with its
value (click it to select the step), on the Dimensions layer. The Step panel lists the BTLx
values of the selected step's processings (StartX, Angle, Depth, ...), as a carpenter's
machine gets them.

**The preview runs the generated file.** Each change writes the code again, runs it on the
test beams, and shows the result. What you see is what the file does. Each line of code
knows its step, so an error is shown on the step that caused it, and the steps after it
still run.

**The test beams move freely.** Pick one and move or turn it with the gizmo, or type its
start, end and section. If the beams no longer meet as the topology says, the Joint panel
warns.

**Layers.** The Layers panel (top right) shows or hides each test beam, the planes, the
points and what the selected step shows (its processing and the sides it names). The ghost
makes a layer see-through; the target shows one layer alone. It is the Layers plugin of
`compas_threejs_plugins`, passed to the designer: `JointDesigner(layers=layers)`.

**Fastener anchors and fasteners.** compas_timber splits a fastener in two: the joint
publishes *anchors* (where a fastener may go: a FACE, an AXIS or a POINT, each with a frame),
and a `FastenerSystem` (screws, a dowel, a plate) is the recipe, which knows no joint. The
designer does the same:

- *+ › Fastener anchors* adds anchor steps: a face (a square on a plane, its x-axis along a
  direction), an axis (a line through a point, entering the wood at a plane, its z pointing
  out of the wood) or a point. Each has a role (`face_1`) and the beams it is on. The joint's
  file gets a `fastener_anchors` property, as `TButtJoint` has.
- *Design a fastener* (Fastener panel) opens the fastener designer in a tab of its own. It
  shows the system on one anchor on a block of timber, with what it drills or recesses, and
  saves it as its own Python file: a function returning the system, plus `FASTENER_DESIGN`.
- *Try it on the joint* binds that fastener to the joint's anchors of the kinds it takes
  (each can be turned off) and shows its parts and what it machines in the test beams, on
  the Fastener layer. The joint's file stays fastener-free.

**Files open again.** A file ends with `JOINT_DESIGN`, the design as plain data. *Open*
reads only that (`ast.literal_eval`), never running the file. Saving writes the whole file
again, so edits made by hand are lost then; the file's docstring says so.

## Python

```python
from compas_threejs_joints import generate, load, save

design = load("examples/notched_t_butt_joint.py")
design["parameters"][0]["expression"] = "30"
save(design, "examples")  # examples/notched_t_butt_joint.py
print(generate(design).source)
```

The fastener designer is a plugin of its own, its tab opened from the joint's:

```python
fasteners = FastenerDesigner(plugins=[essentials])  # the plugins its tab shows too
designer = JointDesigner(layers=layers, fasteners=fasteners)
app.plugins = [essentials, layers, designer, fasteners]
```

## Not yet

- Free contour, step joint, bird's mouth, dovetail; rounded tenons (they fail in the
  preview's Brep backend, so *Square* is the default).
- Fasteners: anchors with an x-axis turned by an angle; a screw pattern in rows and columns;
  fasteners with their own parameters (a screw length from the beams' sizes); the trials
  don't try the fastener.
- I joints.
- Angle dimensions; dimensions of a processing's own sizes.
- Trials of more than the first two beams' angle.
