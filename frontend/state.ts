import { reactive } from "vue";

/** A field of a kind of step, as Python's STEP_KINDS. */
export interface FieldSpec {
  key: string;
  label: string;
  type: "name" | "role" | "side" | "plane" | "point" | "pivot" | "place" | "direction" | "axis" | "expression" | "bool" | "choice" | "tag" | "roles";
  /** The group the field is shown in: "Apply on", "Where", "Size", ... */
  section: string;
  unit: string;
  help: string;
  /** For a choice: [value, label] */
  options: [string, string][];
}

export interface StepKind {
  label: string;
  help: string;
  /** "geometry", "measure", "beams" or "processing" */
  category: string;
  /** What the step makes for later steps: "plane", "point", "number", or null */
  makes: string | null;
  fields: FieldSpec[];
}

export interface Step {
  id: string;
  kind: string;
  label: string;
  condition: string;
  suppressed: boolean;
  fields: Record<string, string | boolean | string[]>;
}

export interface Parameter {
  name: string;
  expression: string;
  kind: string;
  exposed: boolean;
  description: string;
  /** Its range, for the slider and the joint's check: a number, or "" for none */
  min: string;
  max: string;
}

/** A measured distance, drawn as a dimension: its ends in viewer units. */
export interface Dimension {
  id: string;
  a: number[];
  b: number[];
  text: string;
  selected: boolean;
  /** Whether its layer is ghosted */
  ghost: boolean;
}

/** The joint run on other test beams or parameter values (Python's trials). */
export interface Trial {
  id: string;
  /** "Angle", "Slope", "Size" or "Parameters" */
  group: string;
  label: string;
  status: "ok" | "error" | "warning";
  /** The step that failed, if one did */
  step: string | null;
  message: string;
}

export interface TestBeam {
  start: number[];
  end: number[];
  width: number;
  height: number;
  normal: number[];
  /** The role of the beam its reference side faces */
  faces: string;
}

export interface Design {
  version: number;
  name: string;
  description: string;
  topology: string;
  roles: string[];
  beams: TestBeam[];
  parameters: Parameter[];
  steps: Step[];
  marker: number | null;
}

/** "ok", "error", "inactive" (its condition was false), "not_reached" (after an error), "skipped" */
export type Status = "ok" | "error" | "inactive" | "not_reached" | "skipped";

/** What Python sends after each change. */
export interface DesignerState {
  design: Design;
  selected: string | null;
  canUndo: boolean;
  canRedo: boolean;
  status: Record<string, Status>;
  errors: Record<string, string>;
  values: Record<string, string>;
  /** The worked-out value of each expression field of each step: step id -> field -> value */
  stepValues: Record<string, Record<string, string>>;
  /** What the measure steps came to: step id -> value */
  results: Record<string, string>;
  /** Where the point steps are: step id -> "x, y, z" */
  points: Record<string, string>;
  error: string | null;
  topology: string | null;
  topologyWarning: string | null;
  code: string;
  lines: Record<string, [number, number]>;
  fileName: string;
  /** What each step uses by name: parameters, measurements, earlier planes and points */
  uses: Record<string, string[]>;
  /** What each step's reference fields may name: [value, label, type] */
  references: Record<string, [string, string, string][]>;
  /** The measured distances, as dimensions in the view (none while their layer is hidden) */
  dimensions: Dimension[];
  /** The selected step's BTLx processings: their values, as a carpenter reads them */
  machining: { beam: string; kind: string; values: [string, string][] }[];
  trials: Trial[];
  /** Whether the timeline changed since the trials ran */
  trialsStale: boolean;
  /** The fastener anchors the joint published: step id -> its anchor */
  anchors: Record<string, { kind: "FACE" | "AXIS" | "POINT"; role: string; beams: string[] }>;
  /** The fastener designer's fastener, tried on the joint (Fastener panel) */
  fastener: FastenerTry;
  vocabulary: {
    stepKinds: Record<string, StepKind>;
    parameterKinds: Record<string, string>;
    sides: Record<string, string>;
    categories: Record<string, { label: string; help: string }>;
    /** The order of the dicts' keys, which the trip from Python doesn't keep */
    order: { categories: string[]; stepKinds: string[]; topologies: string[]; sides: string[] };
    topologies: Record<string, string>;
    measurements: Record<string, string>;
    functions: Record<string, string>;
    /** Joints to start from: [key, label, what it is] */
    templates: [string, string, string][];
  };
}

/** The Fastener panel: the fastener designer's fastener, and the joint's anchors it may go on. */
export interface FastenerTry {
  /** Whether the app has a fastener designer */
  designer: boolean;
  /** Whether it is tried on the joint */
  shown: boolean;
  summary: { name: string; kind: string; kindLabel: string; accepts: string[]; errors: string[] } | null;
  /** Each anchor: whether the fastener binds to its kind (fits), and is on it */
  anchors: { id: string; label: string; role: string; kind: string; fits: boolean; on: boolean }[];
  problem: string | null;
  /** How many parts it has, and how many features it made on the beams */
  parts: number;
  features: number;
}

/** A field being picked in the view (see picking.ts). */
export interface Picking {
  stepId: string;
  field: string;
  /** The field's type: plane, point, ..., or "side" (a long side of `beam`) */
  type: string;
  beam?: string;
  /** What is under the pointer, as Python names it */
  label: string;
}

/** The designer, as Python last sent it, and the way to talk back. */
export const designer = reactive<{
  state: DesignerState | null;
  /** Counts the states received: fields put back Python's value after each one. */
  version: number;
  send: (action: string, data?: unknown) => void;
  /** The field being picked in the view, if one is */
  picking: Picking | null;
  /** Whether the trials are running */
  testing: boolean;
  /** The URL of a tab showing workspace `id` (the viewer's `workspaceUrl`) */
  workspaceUrl: (id: string) => string;
}>({
  state: null,
  version: 0,
  send: () => {},
  picking: null,
  testing: false,
  workspaceUrl: (id) => `?workspace=${encodeURIComponent(id)}`,
});

/** The colours of the beams in the view, by role (as Python's display.BEAM_COLORS). */
export const BEAM_COLORS = ["#e1bc6a", "#8fb8de", "#9fcf8a", "#d9a0c8", "#c9a37e", "#8fd0c9"];

export function roleColor(role: string): string {
  const index = designer.state?.design.roles.indexOf(role) ?? -1;
  return index < 0 ? "#999" : BEAM_COLORS[index % BEAM_COLORS.length];
}

/** Highlights a beam's side or a plane (as a plane field's value) in the view; null clears it. */
export function hover(ref: string | null): void {
  send("hover", { ref });
}

export function send(action: string, data?: unknown): void {
  designer.send(action, data);
}

/** The selected step, if any. */
export function selectedStep(): Step | null {
  const state = designer.state;
  if (!state?.selected) return null;
  return state.design.steps.find((step) => step.id === state.selected) ?? null;
}

/** Downloads `source` as a file named `name`. */
export function download(name: string, source: string): void {
  const url = URL.createObjectURL(new Blob([source], { type: "text/x-python" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Asks for a .py file and sends it to Python to open. */
export function openFile(): void {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = ".py,text/x-python";
  input.onchange = async () => {
    const file = input.files?.[0];
    if (!file) return;
    send("open", { name: file.name, source: await file.text() });
  };
  input.click();
}
