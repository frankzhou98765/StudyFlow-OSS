import {nextTick, type ObjectDirective} from 'vue';

const easing = 'cubic-bezier(.2, 0, .2, 1)';
export const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// Keep native details open through the exit so lazy Vue children remain available to animate.
const cleanups = new WeakMap<HTMLDetailsElement, () => void>();
export const fold: ObjectDirective<HTMLDetailsElement> = {
  mounted(el, {modifiers}) {
    const summary = el.querySelector<HTMLElement>(':scope > summary');
    if (!summary) return;
    const times = modifiers.goals ? [240, 180] : modifiers.tree ? [120, 100] : [160, 120];
    const goalBody = modifiers.goals ? el.querySelector<HTMLElement>('.calendar-goal-content') : null;
    let motion: Animation | undefined;
    let bodyMotion: Animation | undefined;
    let target: boolean | null = null;
    let sequence = 0;
    function reset() {
      motion?.cancel();
      bodyMotion?.cancel();
      motion = undefined;
      bodyMotion = undefined;
      if (goalBody) goalBody.inert = false;
      target = null;
      delete el.dataset.foldState;
      el.style.removeProperty('height');
      summary?.removeAttribute('aria-expanded');
    }
    function click(event: MouseEvent) {
      if (event.defaultPrevented || event.button !== 0 || !(event.target instanceof Element) ||
          event.target.closest('button,a[href],input,select,textarea,label,[contenteditable=true]')) return;
      const opening = !(target ?? el.open);
      const from = el.getBoundingClientRect().height;
      const fromOpacity = goalBody && el.open ? Number(getComputedStyle(goalBody).opacity) : 0;
      const ticket = ++sequence;
      event.preventDefault();
      reset();
      if (reducedMotion() || !el.animate) { el.open = opening; return; }
      target = opening;
      el.dataset.foldState = opening ? 'opening' : 'closing';
      summary!.setAttribute('aria-expanded', String(opening));
      if (goalBody) goalBody.inert = !opening;
      const start = async () => {
        await nextTick();
        if (ticket !== sequence || !el.isConnected) return;
        el.style.height = '';
        if (!opening) el.dataset.measureClosed = '';
        const to = el.getBoundingClientRect().height;
        delete el.dataset.measureClosed;
        const timing: KeyframeAnimationOptions = {duration: times[opening ? 0 : 1], easing, fill: 'both'};
        const animation = el.animate([{height: from + 'px'}, {height: to + 'px'}], timing);
        if (goalBody) {
          const toOpacity = opening ? 1 : 0;
          bodyMotion = goalBody.animate([fromOpacity,toOpacity].map(opacity =>
            ({opacity,transform:'translateY('+(-3*(1-opacity))+'px)'})), timing);
        }
        motion = animation;
        animation.onfinish = () => {
          if (ticket !== sequence) return;
          el.open = opening;
          reset();
        };
      };
      if (opening && !el.open) {
        el.style.height = from + 'px';
        el.addEventListener('toggle', () => void start(), {once: true});
        el.open = true;
      } else void start();
    }
    summary.addEventListener('click', click);
    cleanups.set(el, () => { sequence++; reset(); summary.removeEventListener('click', click); });
  },
  beforeUnmount(el) { cleanups.get(el)?.(); cleanups.delete(el); },
};

export function showSurface(dialog: HTMLDialogElement, drawer = true) {
  if (dialog.open) return;
  dialog.showModal();
  if (reducedMotion()) return;
  const away=getComputedStyle(dialog).getPropertyValue('--drawer-away').trim()||'translateX(100%)';
  dialog.animate(drawer ? [{transform:away}, {transform:'none'}] : [{opacity:0}, {opacity:1}],
    {duration: drawer ? 180 : 120, easing});
}
export function dismissSurface(dialog: HTMLDialogElement | null, closed: () => void, drawer = true) {
  if (!dialog?.open || reducedMotion()) { closed(); return; }
  if (dialog.hasAttribute('data-leaving')) return;
  dialog.dataset.leaving = '';
  const current = getComputedStyle(dialog);
  const frames = drawer ? [{transform:current.transform}, {transform:current.getPropertyValue('--drawer-away').trim()||'translateX(100%)'}] : [{opacity:current.opacity}, {opacity:0}];
  const animation = dialog.animate(frames, {duration: drawer ? 140 : 100, easing, fill:'forwards'});
  animation.onfinish = () => { delete dialog.dataset.leaving; closed(); animation.cancel(); };
}
