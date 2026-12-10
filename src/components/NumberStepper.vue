<script setup lang="ts">
import {onMounted, onUpdated, onBeforeUnmount, ref, useId} from 'vue';
import {Minus, Plus} from 'lucide-vue-next';

const control = ref<HTMLElement | null>(null);
const hintId = useId();
const error = ref('');
const lower = ref(false), upper = ref(false);
let input: HTMLInputElement;
let observer: MutationObserver;
let touched = false;
function edit() { touched = true; sync(); }

function sync() {
  if (!input) return;
  const value = input.valueAsNumber;
  lower.value = input.disabled || input.readOnly || (input.min !== '' && value <= Number(input.min));
  upper.value = input.disabled || input.readOnly || (input.max !== '' && value >= Number(input.max));
  const invalid = touched && !input.validity.valid;
  error.value = invalid ? input.validationMessage : '';
  if (invalid) {
    input.setAttribute('aria-invalid', 'true');
    const ids = new Set((input.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean));
    ids.add(hintId);
    input.setAttribute('aria-describedby', [...ids].join(' '));
  } else if (input.getAttribute('aria-describedby')?.split(/\s+/).includes(hintId)) {
    const ids = input.getAttribute('aria-describedby')!.split(/\s+/).filter(id => id !== hintId);
    if (ids.length) input.setAttribute('aria-describedby', ids.join(' '));
    else input.removeAttribute('aria-describedby');
    input.removeAttribute('aria-invalid');
  }
}
function validate() { touched = true; sync(); }
function step(direction: number) {
  if (input.disabled || input.readOnly) return;
  const before = input.value;
  if (direction > 0) input.stepUp(); else input.stepDown();
  if (input.value !== before) {
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.dispatchEvent(new Event('change', {bubbles: true}));
  }
  input.focus({preventScroll: true});
  sync();
}
onMounted(() => {
  input = control.value!.querySelector('input')!;
  // Keep the native field's name independent of the adjacent buttons and validation message.
  if (!input.hasAttribute('aria-label') && !input.hasAttribute('aria-labelledby') && input.labels?.length) {
    const label = input.labels[0].cloneNode(true) as HTMLElement;
    label.querySelectorAll('.number-stepper').forEach(field => field.remove());
    const name = label.textContent?.trim();
    if (name) input.setAttribute('aria-label', name);
  }
  input.addEventListener('input', edit);
  input.addEventListener('blur', validate);
  input.addEventListener('invalid', validate);
  observer = new MutationObserver(sync);
  observer.observe(input, {attributes: true, attributeFilter: ['disabled','readonly','min','max','step','value']});
  sync();
});
onUpdated(sync);
onBeforeUnmount(() => {
  observer?.disconnect();
  input?.removeEventListener('input', edit);
  input?.removeEventListener('blur', validate);
  input?.removeEventListener('invalid', validate);
});
</script>
<template>
  <span ref="control" class="number-stepper">
    <span class="number-stepper-field">
      <slot/>
      <button class="number-less" type="button" tabindex="-1" aria-label="减少数值" :disabled="lower" @mousedown.prevent @click.prevent="step(-1)"><Minus :size="15" aria-hidden="true"/></button>
      <button class="number-more" type="button" tabindex="-1" aria-label="增加数值" :disabled="upper" @mousedown.prevent @click.prevent="step(1)"><Plus :size="15" aria-hidden="true"/></button>
    </span>
    <small v-if="error" :id="hintId" class="number-error" role="status">{{ error }}</small>
  </span>
</template>
