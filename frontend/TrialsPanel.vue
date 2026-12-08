<template>
  <div v-if="state" class="jd-panel">
    <p class="jd-hint">
      Runs the joint on other beams: the second beam at other angles, the first sloped, each
      beam thinner and thicker, and each parameter at its minimum and maximum. Click one to
      see it on the test beams (Undo, or the button below, puts them back).
    </p>
    <div class="jd-actions">
      <button class="jd-primary" :disabled="designer.testing" @click="runTrials">
        <LoaderCircle v-if="designer.testing" class="size-4 jd-spin" />
        <FlaskConical v-else class="size-4" />
        {{ designer.testing ? "Trying…" : state.trials.length ? "Try again" : "Try other beams" }}
      </button>
      <button v-if="state.trials.length" title="Put back the test beams the trials were run on" @click="send('show_trial', { id: 'tested' })">
        <Undo2 class="size-4" /> Beams tested
      </button>
    </div>
    <p v-if="state.trials.length" class="jd-trials-summary" :class="{ 'jd-trials-bad': failed > 0 }">
      {{ failed ? `${failed} of ${state.trials.length} have a problem` : `All ${state.trials.length} work` }}
    </p>
    <p v-if="state.trialsStale" class="jd-note">The timeline changed since: try again.</p>
    <section v-for="group in groups" :key="group.name" class="jd-trials-group">
      <h4>{{ group.name }}</h4>
      <button
        v-for="trial in group.trials"
        :key="trial.id"
        type="button"
        class="jd-trial"
        :class="`jd-trial-${trial.status}`"
        :title="trial.message || 'Show it on the test beams'"
        @click="send('show_trial', { id: trial.id })"
      >
        <CircleCheck v-if="trial.status === 'ok'" class="size-4 jd-trial-icon" />
        <TriangleAlert v-else-if="trial.status === 'warning'" class="size-4 jd-trial-icon" />
        <CircleX v-else class="size-4 jd-trial-icon" />
        <span class="jd-trial-text">
          {{ trial.label }}
          <small v-if="trial.status !== 'ok'">{{ trial.step ? `${trial.step}: ` : "" }}{{ trial.message }}</small>
        </span>
      </button>
    </section>
  </div>
</template>

<script setup lang="ts">
/** The joint tried on other test beams and parameter values (Python's `trials`). */
import { CircleCheck, CircleX, FlaskConical, LoaderCircle, TriangleAlert, Undo2 } from "lucide-vue-next";
import { computed } from "vue";

import { designer, send, type Trial } from "./state";

const state = computed(() => designer.state);
const failed = computed(() => state.value?.trials.filter((trial) => trial.status !== "ok").length ?? 0);

const groups = computed(() => {
  const result: { name: string; trials: Trial[] }[] = [];
  for (const trial of state.value?.trials ?? []) {
    let group = result.find((g) => g.name === trial.group);
    if (!group) result.push((group = { name: trial.group, trials: [] }));
    group.trials.push(trial);
  }
  return result;
});

function runTrials() {
  designer.testing = true;
  send("run_trials");
}
</script>
