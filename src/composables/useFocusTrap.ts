import {surfaceOpener} from '../actionControls';
import { nextTick, onUnmounted, watch, type Ref } from 'vue';
export function useFocusTrap(open:Ref<boolean>, element:Ref<HTMLElement|null>, close:()=>void, initialFocus?:()=>HTMLElement|null, trapFocus:Ref<boolean>=open) {
  let previous:HTMLElement|null=null;
  const controls=()=>Array.from(element.value?.querySelectorAll<HTMLElement>('button:not(:disabled,[tabindex="-1"]), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]')||[]).filter(el=>el.getClientRects().length);
  function keydown(event:KeyboardEvent) {
    if(!open.value||event.defaultPrevented||!element.value?.getClientRects().length||(element.value.querySelector('dialog:modal, [popover]:popover-open, .action-options') || (CSS.supports('selector(select:open)')&&element.value.querySelector('select:open'))))return;
    if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close();}
    if(event.key==='Tab'&&trapFocus.value){
      const items=controls(), first=items[0], last=items.at(-1);
      if(!first){event.preventDefault();return;}
      if(event.shiftKey&&(!element.value?.contains(document.activeElement)||document.activeElement===first)){event.preventDefault();last?.focus();}
      else if(!event.shiftKey&&(!element.value?.contains(document.activeElement)||document.activeElement===last)){event.preventDefault();first.focus();}
    }
  }
  watch(open,async value=>{if(value){previous=surfaceOpener()||document.activeElement as HTMLElement;await nextTick();(initialFocus?.()||controls()[0])?.focus({preventScroll:!trapFocus.value});}else if(previous?.isConnected){await nextTick();previous.focus();}}, {immediate:true});
  window.addEventListener('keydown',keydown,true);
  onUnmounted(()=>window.removeEventListener('keydown',keydown,true));
  return () => { if (previous?.isConnected && !open.value) previous.focus({preventScroll:true}); };
}
