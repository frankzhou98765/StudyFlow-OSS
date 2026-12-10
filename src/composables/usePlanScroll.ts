import {nextTick,onMounted,onUnmounted,watch} from 'vue';
import {useRoute} from 'vue-router';
import {planScope} from '../planCache';
import type {Goal} from '../types';

export function focusPlanDay(root:HTMLElement|null, day:string) {
  const target = root?.querySelector<HTMLElement>(`[data-plan-day="${CSS.escape(day)}"]`)
    ?? root?.querySelector<HTMLElement>('[data-plan-empty]');
  if (!target) return;
  target.focus({preventScroll:true});
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  target.scrollIntoView({block:'nearest', behavior:reducedMotion ? 'instant' : 'smooth'});
}

export function usePlanScroll(goal:()=>Goal|undefined,ready:()=>boolean){
  const route=useRoute();
  let main:HTMLElement|null=null,restored='';
  function scope(){const g=goal();return g&&route.name==='study-plan'&&route.params.setId===g.study_set_id?planScope(g.study_set_id,g.id):null;}
  function remember(){const s=scope();if(main&&s&&restored===s.goalId)s.scroll=main.scrollTop;}
  async function restore(){
    const s=scope();if(!s){restored='';return;}
    if(!main||restored===s.goalId||!ready())return;
    await nextTick();
    if(scope()===s&&main){if(!route.query.task)main.scrollTop=s.scroll;restored=s.goalId;}
  }
  onMounted(()=>{main=document.getElementById('workspace-content');main?.addEventListener('scroll',remember);void restore();});
  watch([goal,ready],restore,{flush:'post'});
  onUnmounted(()=>{main?.removeEventListener('scroll',remember);main=null;});
}
