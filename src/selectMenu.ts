import type {ObjectDirective} from 'vue';

let serial = 0;
const instances = new WeakMap<HTMLSelectElement, () => void>();
type OptionFormatter = (label: string) => {name: string; detail: string};
export const selectMenu: ObjectDirective<HTMLSelectElement, OptionFormatter | undefined> = {
  mounted(select, {value: formatOption}) {
    if (select.multiple || select.size > 1 || (!formatOption && CSS.supports('appearance', 'base-select') && CSS.supports('selector(::picker(select))'))) return;
    const list = document.createElement('ul');
    list.className = 'action-options';
    list.id = 'action-options-' + ++serial;
    list.setAttribute('role', 'listbox');
    list.setAttribute('popover', 'manual');
    let active = -1, prefix = '', lastKey = 0;
    const listeners = new AbortController();
    let opening: AbortController | null = null;
    function close() {
      opening?.abort(); opening = null;
      if (list.isConnected) {
        if (list.hidePopover && list.matches(':popover-open')) list.hidePopover();
        list.remove();
      }
      select.setAttribute('aria-expanded','false');
      select.removeAttribute('aria-controls');
      select.removeAttribute('aria-activedescendant');
    }
    function position() {
      if (!select.getClientRects().length) {close();return;}
      const rect = select.getBoundingClientRect();
      const bounds = formatOption ? select.closest('[data-select-boundary]')?.getBoundingClientRect() : undefined;
      if (bounds && (rect.bottom <= bounds.top || rect.top >= bounds.bottom)) {close();return;}
      list.style.width = rect.width+'px';
      const gap = formatOption ? 6 : 4, limit = formatOption ? 252 : 300;
      const below = Math.min(innerHeight, bounds?.bottom ?? innerHeight) - rect.bottom - gap - 4;
      const above = rect.top - Math.max(0, bounds?.top ?? 0) - gap - 4;
      const flip = formatOption ? below < Math.min(limit, list.scrollHeight+2) && above > below : below < 170 && rect.top > below;
      Object.assign(list.style, {left: rect.left+'px', maxHeight: Math.max(formatOption ? 0 : 40, Math.min(limit, flip ? above : below))+'px',
        top: flip ? 'auto' : (rect.bottom+gap)+'px', bottom: flip ? (innerHeight-rect.top+gap)+'px' : 'auto'});
    }
    function available(index: number) {return !!select.options[index] && !select.options[index].matches(':disabled, [hidden], [hidden] option');}
    function highlight(index: number) {
      if (!available(index)) return;
      list.querySelector('[data-active]')?.removeAttribute('data-active');
      active = index;
      const item = list.children[index] as HTMLElement;
      item.dataset.active = '';
      select.setAttribute('aria-activedescendant', item.id);
      item.scrollIntoView({block:'nearest'});
    }
    function choose(index: number) {
      if (!available(index)) return;
      if (select.selectedIndex !== index) {
        select.selectedIndex = index;
        select.dispatchEvent(new Event('input', {bubbles:true}));
        select.dispatchEvent(new Event('change', {bubbles:true}));
      }
      close();
    }
    function open() {
      if (opening || select.disabled) return;
      opening = new AbortController();
      const signal = opening.signal;
      const owner = select.labels?.[0]?.cloneNode(true) as HTMLElement | undefined;
      owner?.querySelectorAll('select,input,textarea,button,.action-options').forEach(el=>el.remove());
      const label = select.getAttribute('aria-label') || owner?.textContent?.trim() || '选项';
      list.setAttribute('aria-label',label);
      list.replaceChildren(...Array.from(select.options, (option,i) => {
        const li = document.createElement('li');
        li.id = list.id+'-'+i; li.setAttribute('role','option');
        li.setAttribute('aria-selected',String(i===select.selectedIndex));
        li.setAttribute('aria-disabled',String(!available(i)));
        li.hidden = option.hidden || !!option.closest('optgroup[hidden]');
        const group = option.closest('optgroup');
        const label = (group ? group.label+' · ' : '') + option.label;
        if (formatOption) {
          const {name, detail} = formatOption(label);
          const copy = document.createElement('span');
          copy.textContent = name;
          if (detail) {
            const secondary = document.createElement('small');
            secondary.textContent = detail;
            copy.append(secondary);
          }
          li.append(copy);
          li.setAttribute('aria-label', label);
        } else li.textContent = label;
        li.addEventListener('mousedown',event=>event.preventDefault());
        li.addEventListener('click',event=>{event.preventDefault();choose(i);});
        return li;
      }));
      select.parentElement!.insertAdjacentElement('beforeend',list);
      if (list.showPopover) list.showPopover();
      position();
      if (!opening) return;
      select.setAttribute('aria-expanded','true');
      select.setAttribute('aria-controls',list.id);
      highlight(available(select.selectedIndex) ? select.selectedIndex : Array.from(select.options).findIndex((_,i)=>available(i)));
      window.addEventListener('resize',position,{signal});
      window.addEventListener('scroll',event=>{if(!(event.target instanceof Node) || !list.contains(event.target))position();},{capture:true,signal});
      document.addEventListener('pointerdown',event=>{if (event.target!==select&&!list.contains(event.target as Node))close();},{capture:true,signal});
    }
    const {signal} = listeners;
    select.setAttribute('aria-expanded','false');
    select.addEventListener('pointerdown',event=>{
      if (event.button!==0) return;
      event.preventDefault(); select.focus(); if(opening) close(); else open();
    },{signal});
    select.addEventListener('blur',close,{signal});
    select.addEventListener('keydown',event=>{
      const key = event.key;
      if (key==='Tab') {close();return;}
      if (key==='Escape') {if(opening){event.preventDefault();event.stopPropagation();close();}return;}
      if (['Enter',' ','F4'].includes(key)) {event.preventDefault();if (opening) choose(active); else open();return;}
      const direction = key==='ArrowDown'||key==='Home'?1:-1;
      const moving = ['ArrowDown','ArrowUp','Home','End'].includes(key);
      if (!moving && (key.length!==1 || event.altKey || event.ctrlKey || event.metaKey)) return;
      event.preventDefault(); open();
      if (moving) {
        let i = key==='Home'?0:key==='End'?select.length-1:active+direction;
        while(i>=0 && i<select.length && !available(i)) i+=direction;
        highlight(i);
      } else {
        const now=performance.now();prefix=(now-lastKey<650?prefix:'')+key.toLocaleLowerCase();lastKey=now;
        highlight(Array.from(select.options).findIndex((opt,i)=>available(i)&&opt.label.toLocaleLowerCase().startsWith(prefix)));
      }
    },{signal});
    const observer = new MutationObserver(close);
    observer.observe(select, {childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['disabled','hidden','label']});
    instances.set(select,()=>{close();listeners.abort();observer.disconnect();});
  },
  beforeUnmount(select) {instances.get(select)?.();instances.delete(select);},
};
