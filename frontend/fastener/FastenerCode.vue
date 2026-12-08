<template>
  <div v-if="state" class="jd-panel">
    <div class="jd-actions">
      <button title="Copy the code" @click="copy"><Copy class="size-4" /> {{ copied ? "Copied" : "Copy" }}</button>
      <button :title="`Save as ${state.fileName}`" @click="send('save')"><Download class="size-4" /> {{ state.fileName }}</button>
    </div>
    <pre class="jd-source"><code><span v-for="(line, index) in lines" :key="index" class="jd-line"><span class="jd-line-number">{{ index + 1 }}</span>{{ line }}
</span></code></pre>
  </div>
</template>

<script setup lang="ts">
/** The fastener's Python file, as Save writes it. */
import { Copy, Download } from "lucide-vue-next";
import { computed, ref } from "vue";

import { fastener, send } from "./state";

const state = computed(() => fastener.state);
const lines = computed(() => state.value?.code.replace(/\n$/, "").split("\n") ?? []);
const copied = ref(false);

async function copy() {
  if (!state.value) return;
  await navigator.clipboard.writeText(state.value.code);
  copied.value = true;
  setTimeout(() => (copied.value = false), 1500);
}
</script>
