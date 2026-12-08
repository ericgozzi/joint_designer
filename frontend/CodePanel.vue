<template>
  <div v-if="state" class="jd-panel">
    <Teleport to="body" :disabled="!expanded">
    <div :class="expanded ? 'theme jd-code-overlay' : 'jd-code'">
    <div class="jd-actions">
      <button :title="expanded ? 'Back into the panel (Esc)' : 'Show it large'" @click="expanded = !expanded">
        <Minimize2 v-if="expanded" class="size-4" /><Maximize2 v-else class="size-4" />
        {{ expanded ? "Close" : "Expand" }}
      </button>
      <button title="Copy the code" @click="copy"><Copy class="size-4" /> {{ copied ? "Copied" : "Copy" }}</button>
      <button :title="`Save as ${state.fileName}`" @click="send('save')"><Download class="size-4" /> {{ state.fileName }}</button>
    </div>
    <pre ref="pre" class="jd-source"><code><span
      v-for="(line, index) in lines"
      :key="index"
      class="jd-line"
      :class="{ 'jd-line-selected': isSelected(index + 1) }"
    ><span class="jd-line-number">{{ index + 1 }}</span>{{ line }}
</span></code></pre>
    </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { Copy, Download, Maximize2, Minimize2 } from "lucide-vue-next";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { designer, send } from "./state";

const state = computed(() => designer.state);
const lines = computed(() => state.value?.code.replace(/\n$/, "").split("\n") ?? []);
const span = computed(() => {
  const selected = state.value?.selected;
  return selected ? state.value?.lines[selected] : undefined;
});
const pre = ref<HTMLElement | null>(null);
const copied = ref(false);
const expanded = ref(false);

function escape(event: KeyboardEvent) {
  if (event.key === "Escape") expanded.value = false;
}
onMounted(() => window.addEventListener("keydown", escape));
onBeforeUnmount(() => window.removeEventListener("keydown", escape));

function isSelected(line: number) {
  return Boolean(span.value && line >= span.value[0] && line <= span.value[1]);
}

/** The selected step's lines come into view. */
watch([span, expanded], async ([value]) => {
  if (!value) return;
  await nextTick();
  const line = pre.value?.querySelector(".jd-line-selected") as HTMLElement | null;
  line?.scrollIntoView({ block: "center", behavior: "smooth" });
});

async function copy() {
  if (!state.value) return;
  await navigator.clipboard.writeText(state.value.code);
  copied.value = true;
  setTimeout(() => (copied.value = false), 1200);
}
</script>
