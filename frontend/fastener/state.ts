import { reactive } from "vue";

import { designer } from "../state";

/** A screw of a screw pattern: its place in the anchor's frame (mm), tilt (degrees). */
export interface ScrewSpec {
  diameter: number;
  length: number;
  x: number;
  y: number;
  z: number;
  tilt: number;
  precise: boolean;
}

export interface FastenerDesign {
  version: number;
  name: string;
  description: string;
  kind: "screws" | "dowel" | "plate";
  screws: ScrewSpec[];
  dowel: Record<string, number>;
  plate: Record<string, number>;
}

/** A number of a kind of fastener, as Python's SCREW_FIELDS, ... */
export interface NumberSpec {
  key: string;
  label: string;
  unit: string;
  min: number | null;
}

/** What Python's FastenerDesigner sends after each change. */
export interface FastenerState {
  design: FastenerDesign;
  /** What is wrong: "name", "screws.0.diameter", ... -> message */
  errors: Record<string, string>;
  /** Why it can't be bound or made, if it can't */
  problem: string | null;
  /** Its parts, and what they make on the test block: "Screw x2", "Drilling x2" */
  parts: string[];
  features: string[];
  accepts: string[];
  canUndo: boolean;
  canRedo: boolean;
  code: string;
  fileName: string;
  vocabulary: {
    kinds: { key: string; label: string; help: string; accepts: string[] }[];
    screw: NumberSpec[];
    dowel: NumberSpec[];
    plate: NumberSpec[];
  };
}

export const fastener = reactive<{ state: FastenerState | null; send: (action: string, data?: unknown) => void }>({
  state: null,
  send: () => {},
});

export function send(action: string, data?: unknown): void {
  fastener.send(action, data);
}

/** A new state came: text fields put back Python's values (they watch `designer.version`). */
export function received(state: FastenerState): void {
  fastener.state = state;
  designer.version += 1;
}
