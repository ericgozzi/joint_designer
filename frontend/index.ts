import { definePlugin, type PanelOptions } from "@compas-dev/compas-threejs-ts";

import "./style.css";
import { fileButtons, historyButtons } from "./buttons";
import CodePanel from "./CodePanel.vue";
import FastenerPanel from "./FastenerPanel.vue";
import ParametersPanel from "./ParametersPanel.vue";
import SetupPanel from "./SetupPanel.vue";
import { useDimensions } from "./dimensions";
import { usePickingViewer } from "./picking";
import { designer, download, type DesignerState } from "./state";
import StepPanel from "./StepPanel.vue";
import TimelinePanel from "./TimelinePanel.vue";
import TrialsPanel from "./TrialsPanel.vue";

// The viewer lays panels out along the bottom too; the packed typings only know left/right.
const bottom = "bottom" as PanelOptions["side"];

/** The Joint Designer (Python's JointDesigner). Python owns the design: the panels send
 * what the user changes, and show the state Python sends back after each change. */
export default definePlugin({
  name: "joint_designer",
  title: "Joint Designer",
  groups: {
    file: fileButtons,
    history: historyButtons,
  },
  panels: {
    setup: { component: SetupPanel, title: "Joint", side: "left" },
    parameters: { component: ParametersPanel, title: "Parameters", side: "left" },
    timeline: { component: TimelinePanel, side: bottom },
    step: { component: StepPanel, title: "Step" },
    fastener: { component: FastenerPanel, title: "Fastener", folded: true },
    trials: { component: TrialsPanel, title: "Trials", folded: true },
    code: { component: CodePanel, title: "Code", folded: true },
  },
  setup(viewer) {
    const channel = viewer.channel("joint_designer");
    designer.send = (action, data) => channel.send(action, data);
    designer.workspaceUrl = (id) => viewer.workspaceUrl(id);
    const unlisten = [
      channel.on("state", (data) => {
        designer.state = data as DesignerState | null;
        designer.version += 1;
        designer.testing = false;
      }),
      channel.on("download", (data) => {
        const file = data as { name: string; source: string };
        download(file.name, file.source);
      }),
      channel.on("pick_hover", (data) => {
        if (designer.picking) designer.picking.label = (data as { label: string }).label;
      }),
      usePickingViewer(viewer),
      useDimensions(viewer),
    ];
    // Python draws the beams and sends its state once the plugin listens. The viewer drops
    // what is sent before its connection is open, so ask until the first state comes.
    const asking = window.setInterval(() => {
      if (designer.state) window.clearInterval(asking);
      else channel.send("ready");
    }, 400);
    channel.send("ready");
    return () => {
      window.clearInterval(asking);
      unlisten.forEach((off) => off());
    };
  },
});
