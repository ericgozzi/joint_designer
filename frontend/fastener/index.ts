import { definePlugin, ToolbarButton, useShortcuts } from "@compas-dev/compas-threejs-ts";
import { Download, FilePlus, FolderOpen, Redo2, Undo2 } from "lucide-vue-next";
import { defineComponent, h, type Component } from "vue";

import "../style.css";
import { download } from "../state";
import FastenerCode from "./FastenerCode.vue";
import FastenerForm from "./FastenerForm.vue";
import { fastener, received, send, type FastenerState } from "./state";

function button(name: string, tooltip: string, icon: Component, click: () => void, disabled = () => false): Component {
  return defineComponent({
    name,
    setup: () => () => h(ToolbarButton, { tooltip, disabled: disabled(), onClick: click }, () => h(icon)),
  });
}

/** Asks for a fastener file (.py) and sends it to Python to open. */
function openFile(): void {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = ".py,text/x-python";
  input.onchange = async () => {
    const file = input.files?.[0];
    if (file) send("open", { name: file.name, source: await file.text() });
  };
  input.click();
}

const UndoButton = defineComponent({
  name: "FastenerUndoButton",
  setup() {
    useShortcuts({
      z: (event) => {
        if (!(event.ctrlKey || event.metaKey)) return;
        event.preventDefault();
        send(event.shiftKey ? "redo" : "undo");
      },
      y: (event) => {
        if (!(event.ctrlKey || event.metaKey)) return;
        event.preventDefault();
        send("redo");
      },
    });
    return () => h(ToolbarButton, { tooltip: "Undo", shortcut: "Ctrl+Z", disabled: !fastener.state?.canUndo, onClick: () => send("undo") }, () => h(Undo2));
  },
});

/** The fastener designer (Python's FastenerDesigner), in the tab the Joint Designer opens. */
export default definePlugin({
  name: "fastener_designer",
  title: "Fastener Designer",
  groups: {
    fastener_file: {
      new: button("FastenerNewButton", "A new fastener of the same kind", FilePlus, () => send("new", { kind: fastener.state?.design.kind })),
      open: button("FastenerOpenButton", "Open a fastener file (.py) made by the designer", FolderOpen, openFile),
      save: button("FastenerSaveButton", "Save the fastener as a Python file", Download, () => send("save")),
    },
    fastener_history: {
      undo: UndoButton,
      redo: button("FastenerRedoButton", "Redo", Redo2, () => send("redo"), () => !fastener.state?.canRedo),
    },
  },
  panels: {
    fastener: { component: FastenerForm, title: "Fastener", side: "left" },
    fastener_code: { component: FastenerCode, title: "Code", folded: true },
  },
  setup(viewer) {
    const channel = viewer.channel("fastener_designer");
    fastener.send = (action, data) => channel.send(action, data);
    const unlisten = [
      channel.on("state", (data) => received(data as FastenerState)),
      channel.on("download", (data) => {
        const file = data as { name: string; source: string };
        download(file.name, file.source);
      }),
    ];
    // Ask until the first state comes: what is sent before the connection opens is dropped.
    const asking = window.setInterval(() => {
      if (fastener.state) window.clearInterval(asking);
      else channel.send("ready");
    }, 400);
    channel.send("ready");
    return () => {
      window.clearInterval(asking);
      unlisten.forEach((off) => off());
    };
  },
});
