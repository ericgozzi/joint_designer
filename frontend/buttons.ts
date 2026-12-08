import { ToolbarButton, useShortcuts } from "@compas-dev/compas-threejs-ts";
import { Download, FolderOpen, Redo2, Undo2 } from "lucide-vue-next";
import { defineComponent, h, type Component } from "vue";

import NewButton from "./NewButton.vue";
import { designer, openFile, send } from "./state";

function button(name: string, tooltip: string, icon: Component, click: () => void, disabled = () => false): Component {
  return defineComponent({
    name,
    setup: () => () => h(ToolbarButton, { tooltip, disabled: disabled(), onClick: click }, () => h(icon)),
  });
}

/** Undo with Ctrl+Z, redo with Ctrl+Y or Ctrl+Shift+Z - outside text fields. */
const UndoButton = defineComponent({
  name: "UndoButton",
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
    return () =>
      h(ToolbarButton, { tooltip: "Undo", shortcut: "Ctrl+Z", disabled: !designer.state?.canUndo, onClick: () => send("undo") }, () => h(Undo2));
  },
});

export const fileButtons: Record<string, Component> = {
  new: NewButton,
  open: button("OpenButton", "Open a joint file (.py) made by the designer", FolderOpen, openFile),
  save: button("SaveButton", "Save the joint as a Python file", Download, () => send("save")),
};

export const historyButtons: Record<string, Component> = {
  undo: UndoButton,
  redo: button("RedoButton", "Redo", Redo2, () => send("redo"), () => !designer.state?.canRedo),
};
