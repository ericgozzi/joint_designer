<template>
  <span ref="anchor" class="jd-new-anchor">
    <ToolbarButton tooltip="New joint: empty, or from a usual joint" :active="open" @click="toggle">
      <FilePlus />
    </ToolbarButton>
  </span>
  <Teleport to="body">
    <div v-if="open" class="jd-picker-backdrop" @click="open = false" />
    <div v-if="open" class="theme jd-new-menu" :style="place" role="menu" @keydown.escape="open = false">
      <small class="jd-new-title">Start a new joint from</small>
      <button v-for="[key, label, text] in templates" :key="key" type="button" role="menuitem" @click="start(key)">
        <strong>{{ label }}</strong>
        <span>{{ text }}</span>
      </button>
      <small class="jd-new-foot">Each is a timeline of ordinary steps: change any of them. Undo brings back the joint you had.</small>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
/** The toolbar's New button: a menu of the joints to start from (Python's templates). */
import { ToolbarButton } from "@compas-dev/compas-threejs-ts";
import { FilePlus } from "lucide-vue-next";
import { computed, ref } from "vue";

import { designer, send } from "./state";

const open = ref(false);
const anchor = ref<HTMLElement>();
const place = ref<Record<string, string>>({});
const templates = computed(() => designer.state?.vocabulary.templates ?? [["blank", "Empty T joint", ""]]);

function toggle() {
  if (open.value) {
    open.value = false;
    return;
  }
  const rect = anchor.value!.getBoundingClientRect();
  place.value = { left: `${rect.right + 8}px`, top: `${Math.max(8, rect.top - 8)}px` };
  open.value = true;
}

function start(key: string) {
  open.value = false;
  send("new", { template: key });
}
</script>
