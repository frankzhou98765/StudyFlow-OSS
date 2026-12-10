import type {ObjectDirective} from 'vue';

type Pending = {started: boolean; active: boolean; click: (event: MouseEvent) => void};
const requests = new WeakMap<HTMLElement, Pending>();
const labels: Record<string, string> = {
  load: '正在读取…', save: '正在保存…', stop: '正在停止…', recover: '正在恢复…',
  danger: '正在删除…', abandon: '正在处理…', restore: '正在恢复…',
};
export const actionPending: ObjectDirective<HTMLElement, unknown> = {
  mounted(el) {
    const state: Pending = {started: false, active: false, click(event) {
      if (state.active) {event.preventDefault(); event.stopImmediatePropagation(); return;}
      state.started = true;
      // Native form submission follows click propagation. Vue updates the fieldset before this task ends.
      setTimeout(() => { if (!state.active) state.started = false; }, 0);
    }};
    requests.set(el, state);
    el.addEventListener('click', state.click, true);
  },
  updated(el, {value}) {
    const state = requests.get(el)!;
    if (value && state.started && !state.active) {
      state.active = true;
      el.setAttribute('aria-busy', 'true');
      el.dataset.pendingText = labels[el.dataset.action || ''] || '正在处理…';
    } else if (!value && state.active) {
      state.active = state.started = false;
      el.removeAttribute('aria-busy');
      delete el.dataset.pendingText;
    }
  },
  beforeUnmount(el) { const state = requests.get(el); if (state) el.removeEventListener('click',state.click,true); requests.delete(el); },
};

// Only a reviewed opener or closer supplies motion. Saves and links commit immediately.
let surfaceAction = '';
let launchButton: HTMLElement | null = null;
export function surfaceOpener(){ return surfaceAction==='open'?launchButton:null; }
export function resumeSurfaceOpen(button:HTMLElement|null) {
  if (!button?.isConnected) return;
  launchButton=button;
  remember('open');
}
let expiry: ReturnType<typeof setTimeout>;
export function surfaceIntent() { return surfaceAction; }
function remember(action: string) {
  clearTimeout(expiry);
  surfaceAction = action;
  expiry = setTimeout(() => { surfaceAction = ''; }, 0);
}
export function listenForSurfaceActions() {
  document.addEventListener('click', event => {
    const el = event.target instanceof Element ? event.target : null;
    const action = el?.closest<HTMLElement>('[data-action]')?.dataset.action;
    const dismiss = el?.matches('.modal-backdrop');
    launchButton=action==='open'?el?.closest<HTMLElement>('[data-action]')||null:null;
    remember(action || (dismiss ? 'close' : ''));
  }, true);
  document.addEventListener('keydown', event => { if (event.key === 'Escape') remember('close'); }, true);
}
