<template>
  <div v-if="state" class="jd-panel">
    <p class="jd-hint">
      A fastener system: the recipe of a fastener, apart from any joint. It binds to a joint's
      anchors of the kinds it takes, and is shown here on one anchor on a block of timber, its
      z-axis out of the wood. The joint tab tries it on the joint (Fastener panel).
    </p>

    <section class="jd-section">
      <h4>Fastener</h4>
      <label class="jd-field">
        <span>Name</span>
        <TextField :model-value="design.name" mono :invalid="Boolean(state.errors.name)" title="A class-like name: the system's name; its function is the snake_case of it" @commit="set('name', $event)" />
        <small v-if="state.errors.name" class="jd-error">{{ state.errors.name }}</small>
      </label>
      <label class="jd-field">
        <span>Description</span>
        <TextField :model-value="design.description" placeholder="what it is, for the file's docstring" @commit="set('description', $event)" />
      </label>
      <div class="jd-segments" role="radiogroup" aria-label="Kind">
        <button
          v-for="kind in state.vocabulary.kinds"
          :key="kind.key"
          type="button"
          role="radio"
          :aria-checked="kind.key === design.kind"
          :class="{ 'jd-picked': kind.key === design.kind }"
          :title="`${kind.help} Binds to ${kind.accepts.join(' or ')} anchors.`"
          @click="kind.key !== design.kind && set('kind', kind.key)"
        >
          {{ kind.label }}
        </button>
      </div>
      <p class="jd-hint">{{ currentKind?.help }} Binds to {{ state.accepts.join(" or ") }} anchors.</p>
    </section>

    <section v-if="design.kind === 'screws'" class="jd-section">
      <h4>Screws</h4>
      <p class="jd-hint">Each in the anchor's frame: x and y across, z along it (negative is deeper), tilted around x. A screw goes in along −z.</p>
      <small v-if="state.errors.screws" class="jd-error">{{ state.errors.screws }}</small>
      <div v-for="(screw, index) in design.screws" :key="index" class="jd-screw">
        <header>
          <strong>Screw {{ index + 1 }}</strong>
          <button class="jd-icon-button jd-danger" title="Remove the screw" @click="send('remove_screw', { index })"><Trash2 class="size-4" /></button>
        </header>
        <div class="jd-grid">
          <label v-for="spec in state.vocabulary.screw" :key="spec.key" class="jd-field">
            <span>{{ spec.label }}</span>
            <span class="jd-row">
              <TextField
                class="jd-grow"
                mono
                :model-value="screw[spec.key as keyof ScrewSpec] as number"
                :invalid="Boolean(state.errors[`screws.${index}.${spec.key}`])"
                :title="state.errors[`screws.${index}.${spec.key}`] || spec.label"
                @commit="set(`screws.${index}.${spec.key}`, $event)"
              />
              <span class="jd-unit">{{ spec.unit }}</span>
            </span>
          </label>
        </div>
        <label class="jd-check" title="A precise screw drills its full outline, thread and head, instead of a pilot hole">
          <input type="checkbox" :checked="screw.precise" @change="set(`screws.${index}.precise`, ($event.target as HTMLInputElement).checked)" />
          Precise hole
        </label>
      </div>
      <div class="jd-actions">
        <button title="Another screw, next to the last one" @click="send('add_screw')"><Plus class="size-4" /> Screw</button>
      </div>
    </section>

    <section v-else class="jd-section">
      <h4>{{ design.kind === "dowel" ? "Dowel" : "Plate" }}</h4>
      <div class="jd-grid">
        <label v-for="spec in numbers" :key="spec.key" class="jd-field">
          <span>{{ spec.label }}</span>
          <span class="jd-row">
            <TextField
              class="jd-grow"
              mono
              :model-value="design[design.kind][spec.key]"
              :invalid="Boolean(state.errors[`${design.kind}.${spec.key}`])"
              :title="state.errors[`${design.kind}.${spec.key}`] || spec.label"
              @commit="set(`${design.kind}.${spec.key}`, $event)"
            />
            <span class="jd-unit">{{ spec.unit }}</span>
          </span>
        </label>
      </div>
    </section>

    <section class="jd-section">
      <h4>On the test block</h4>
      <p v-if="Object.keys(state.errors).length" class="jd-error" role="alert">Not shown: {{ Object.values(state.errors)[0] }}</p>
      <p v-else-if="state.problem" class="jd-error" role="alert">{{ state.problem }}</p>
      <template v-else>
        <p class="jd-note">Parts: {{ state.parts.join(", ") || "none" }}</p>
        <p class="jd-note">In the wood: {{ state.features.join(", ") || "nothing machined" }}</p>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts">
/** The fastener design's form (Python's FastenerDesigner). */
import { Plus, Trash2 } from "lucide-vue-next";
import { computed } from "vue";

import TextField from "../TextField.vue";
import { fastener, send, type ScrewSpec } from "./state";

const state = computed(() => fastener.state);
const design = computed(() => state.value!.design);
const currentKind = computed(() => state.value?.vocabulary.kinds.find((kind) => kind.key === design.value.kind));
const numbers = computed(() => (design.value.kind === "dowel" ? state.value!.vocabulary.dowel : state.value!.vocabulary.plate));

function set(field: string, value: unknown) {
  send("set", { field, value });
}
</script>
