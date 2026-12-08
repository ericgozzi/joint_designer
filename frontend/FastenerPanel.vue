<template>
  <div v-if="state" class="jd-panel">
    <p class="jd-hint">
      Anchors (+ › Fastener anchors) are where a fastener may go: a face, an axis, a point.
      The joint's file publishes them as <code>fastener_anchors</code>. A fastener is designed
      on its own, in its own tab, and binds to the anchors of the kind it takes.
    </p>
    <template v-if="fastener.designer">
      <div class="jd-actions">
        <button class="jd-primary" title="Design the fastener in a tab of its own" @click="openTab">
          <ExternalLink class="size-4" /> Design a fastener
        </button>
      </div>
      <div v-if="summary" class="jd-fastener-summary">
        <strong>{{ summary.name }}</strong>
        <span>{{ summary.kindLabel }}, on {{ summary.accepts.map(kindLabel).join(" or ") }} anchors</span>
      </div>
      <label class="jd-check">
        <input type="checkbox" :checked="fastener.shown" @change="send('fastener_show', { on: ($event.target as HTMLInputElement).checked })" />
        Try it on the joint
      </label>
      <template v-if="fastener.shown">
        <p v-if="fastener.problem" class="jd-error" role="alert">{{ fastener.problem }}</p>
        <p v-else class="jd-note">
          {{ fastener.parts }} part{{ fastener.parts === 1 ? "" : "s" }};
          {{ fastener.features ? `${fastener.features} feature${fastener.features === 1 ? "" : "s"} on the beams` : "nothing machined in the beams" }}.
        </p>
      </template>
    </template>

    <section class="jd-section">
      <h4>Anchors</h4>
      <p v-if="!fastener.anchors.length" class="jd-hint">None yet: add one from + › Fastener anchors.</p>
      <div v-for="anchor in fastener.anchors" :key="anchor.id" class="jd-anchor" :class="{ 'jd-anchor-selected': anchor.id === state.selected }">
        <input
          v-if="fastener.designer"
          type="checkbox"
          :checked="anchor.fits && anchor.on"
          :disabled="!anchor.fits"
          :title="anchor.fits ? 'Put the fastener here' : `The fastener doesn't take ${kindLabel(anchor.kind)} anchors`"
          @change="send('fastener_anchor', { role: anchor.role, on: ($event.target as HTMLInputElement).checked })"
        />
        <button type="button" class="jd-anchor-name" title="Select its step" @click="send('select', { id: anchor.id })">
          <code>{{ anchor.role }}</code>
          <small>{{ kindLabel(anchor.kind) }} · {{ anchor.label }}</small>
        </button>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
/** Fastener anchors of the joint, and the fastener designer's fastener tried on them. */
import { ExternalLink } from "lucide-vue-next";
import { computed } from "vue";

import { designer, send } from "./state";

const state = computed(() => designer.state);
const fastener = computed(() => state.value!.fastener);
const summary = computed(() => fastener.value.summary);

const KINDS: Record<string, string> = { FACE: "Face", AXIS: "Axis", POINT: "Point" };
function kindLabel(kind: string) {
  return KINDS[kind] ?? kind;
}

function openTab() {
  window.open(designer.workspaceUrl("fastener"), "_blank");
  if (!fastener.value.shown) send("fastener_show", { on: true });
}
</script>
