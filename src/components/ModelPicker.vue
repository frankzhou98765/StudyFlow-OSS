<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue';
import {Check,ChevronLeft,ChevronRight,RotateCcw,Zap} from 'lucide-vue-next';
import {accountUser} from '../accountState';
import {reducedMotion} from '../disclosureMotion';
import {models,currentModel,depth,selected,depthLabels,loadModels,catalogError,chooseDepth,chooseModel} from '../personalModels';
import ModelLogo from './ModelLogo.vue';

const chip=ref<HTMLButtonElement>(),panel=ref<HTMLElement>(),modelButton=ref<HTMLButtonElement>();
const view=ref<'depth'|'models'|null>(null),position=ref({right:'8px',bottom:'8px','--picker-limit':'70vh'});
let heightMotion: Animation | undefined;
const levels=computed(()=>currentModel.value?.levels||[]);
const index=computed(()=>Math.max(0,levels.value.indexOf(depth.value)));
const fraction=computed(()=>100*index.value/Math.max(1,levels.value.length-1)+'%');
const options=computed(()=>models.value.length?[{id:'default',model:models.value[0]},...models.value.map(model=>({id:model.id,model}))]:[]);
function place(){
  if(!view.value||!chip.value)return;
  const box=chip.value.getBoundingClientRect();
  const bottom=Math.max(8,innerHeight-box.top+6);
  position.value={right:Math.max(8,Math.min(innerWidth-230,innerWidth-box.right))+'px',bottom:bottom+'px','--picker-limit':Math.max(76,innerHeight-bottom-8)+'px'};
}
async function show(value:'depth'|'models'){
  const from = view.value && view.value !== value ? panel.value?.offsetHeight : undefined;
  if (from !== undefined) heightMotion?.cancel();
  view.value=value;place();await nextTick();
  const popup = panel.value;
  if (!popup || view.value !== value) return;
  if (from !== undefined && !reducedMotion() && popup.animate) {
    const to = popup.offsetHeight;
    heightMotion = popup.animate([{height: from + 'px'}, {height: to + 'px'}], {
      duration: value === 'models' ? 180 : 150, easing: 'cubic-bezier(.2,0,.2,1)'
    });
  }
  if(value==='models'){
    const row=panel.value?.querySelector<HTMLElement>('[aria-selected="true"]')||panel.value?.querySelector<HTMLElement>('[role="option"]');
    row?.focus({preventScroll:true});row?.scrollIntoView({block:'nearest'});
  }else modelButton.value?.focus({preventScroll:true});
}
function close(focus=false){
  heightMotion?.cancel();
  heightMotion = undefined;
  view.value=null;
  if(focus)chip.value?.focus({preventScroll:true});
}
function outside(event:PointerEvent){if(!chip.value?.contains(event.target as Node)&&!panel.value?.contains(event.target as Node))close();}
function keys(event:KeyboardEvent){
  if(event.key==='Escape'){event.preventDefault();if(view.value==='models'&&currentModel.value)void show('depth');else close(true);return;}
  if(view.value!=='models'||!['ArrowUp','ArrowDown','Home','End'].includes(event.key))return;
  const rows=Array.from(panel.value?.querySelectorAll<HTMLElement>('[role="option"]')||[]);
  const at=rows.indexOf(document.activeElement as HTMLElement);
  const to=event.key==='Home'?0:event.key==='End'?rows.length-1:(at+(event.key==='ArrowDown'?1:-1)+rows.length)%rows.length;
  event.preventDefault();rows[to]?.focus();
}
function choose(id:string){chooseModel(id);void show('depth');}
function slide(event:Event){const value=levels.value[Number((event.target as HTMLInputElement).value)];if(value)chooseDepth(value);}
function blur(event:FocusEvent){const next=event.relatedTarget as Node|null;if(next&&!panel.value?.contains(next)&&next!==chip.value)close();}
watch(()=>accountUser.value?.id,()=>{close();void loadModels(true);});
watch(models,()=>{if(!models.value.length)close();else if(view.value==='depth'&&!currentModel.value)void show('models');});
onMounted(()=>{void loadModels(true);document.addEventListener('pointerdown',outside,true);window.addEventListener('resize',place);window.addEventListener('scroll',place,true);});
onUnmounted(()=>{document.removeEventListener('pointerdown',outside,true);window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);});
</script>
<template>
  <button v-if="models.length" ref="chip" class="model-chip" type="button" :aria-label="(currentModel?.name||'选择模型')+'，思考深度'+depthLabels[depth]" aria-haspopup="dialog" :aria-expanded="!!view" @click="view?close():show(currentModel?'depth':'models')" @keydown.down.prevent="show(currentModel?'depth':'models')">
    <ModelLogo v-if="currentModel" :provider="currentModel.provider"/><span>{{ currentModel?.name||'选择模型' }}</span><small v-if="currentModel">{{ depthLabels[depth] }}</small>
  </button>
  <small v-else class="empty-model" role="status">{{ catalogError||'暂无可用模型' }}</small>
  <Teleport to="body"><div v-if="view" ref="panel" class="model-popup" :style="position" role="dialog" :aria-label="view==='depth'?'思考深度':'选择模型'" @keydown="keys" @focusout="blur">
    <div v-if="currentModel" class="picker-page depth-page" :inert="view!=='depth'">
      <div class="depth-head">
        <button type="button" aria-label="最低思考档位" title="最低思考档位" @click="chooseDepth(levels[0])"><Zap :size="14"/></button>
        <div><strong aria-live="polite">{{ depthLabels[depth] }}</strong><button ref="modelButton" type="button" aria-label="选择模型" @click="show('models')">{{ currentModel.name }} <ChevronRight :size="12"/></button></div>
        <button type="button" aria-label="恢复自动" title="恢复自动" @click="chooseDepth('auto')"><RotateCcw :size="14"/></button>
      </div>
      <div class="depth-slider" :class="{automatic:depth==='auto'}" :style="{'--fraction':fraction}">
        <div class="track"><div class="track-inner"><i/><b v-for="(item,i) in levels" :key="item" :style="{left:(100*i/(levels.length-1))+'%'}"/><em/></div></div>
        <input type="range" min="0" :max="levels.length-1" step="1" :value="index" aria-label="思考深度" :aria-valuetext="depthLabels[depth]" @input="slide" @pointerup="slide" @keydown.home.prevent="chooseDepth(levels[0])" @keydown.end.prevent="chooseDepth(levels[levels.length-1])">
      </div>
    </div>
    <div class="picker-page models-page" :inert="view!=='models'">
      <button type="button" class="list-heading" :disabled="!currentModel" aria-label="返回思考深度" @click="show('depth')"><ChevronLeft v-if="currentModel" :size="13"/>选择模型</button>
      <div role="listbox" aria-label="可用模型"><button v-for="item in options" :key="item.id" type="button" role="option" :aria-selected="selected===item.id" :tabindex="selected===item.id?0:-1" class="model-option" @click="choose(item.id)">
        <ModelLogo :provider="item.model.provider"/><span>{{ item.id==='default'?'默认':item.model.name }}<small v-if="item.id==='default'">{{ item.model.name }}</small></span><Check v-if="selected===item.id" :size="14"/>
      </button></div>
    </div>
  </div></Teleport>
</template>
<style scoped>
.model-chip{display:inline-flex;align-items:center;gap:5px;min-width:0;max-width:min(195px,46vw);height:27px;padding:0 8px;border:1px solid var(--border);border-radius:99px;background:var(--surface-muted);color:var(--text);font-size:12px;white-space:nowrap}
@media(max-width:380px){.model-chip{max-width:clamp(75px,calc(100vw - 218px),145px);padding-inline:5px;gap:3px}}
.model-chip>span:not(.model-logo){overflow:hidden;text-overflow:ellipsis}.model-chip small,.empty-model{color:var(--muted);font-size:11px}.model-chip:focus-visible,.model-popup button:focus-visible{outline:2px solid #9aa99e;outline-offset:1px}
.model-popup{position:fixed;z-index:1100;width:min(218px,calc(100vw - 16px));max-height:var(--picker-limit);box-sizing:border-box;overflow:clip;color:#f1f2ee;background:#292b29;border:1px solid #464846;border-radius:13px;box-shadow:0 8px 24px #0003;color-scheme:dark;transform-origin:bottom right}
.picker-page{box-sizing:border-box;max-height:calc(var(--picker-limit) - 2px);overflow-y:auto;overscroll-behavior:contain;padding:8px}
.picker-page[inert]{position:absolute;inset:0 0 auto;visibility:hidden;opacity:0;transform:translateX(var(--page-offset))}
.depth-page{--page-offset:-7px}.models-page{--page-offset:7px}
@media (prefers-reduced-motion:no-preference){
  .model-popup{animation:picker-appear 140ms cubic-bezier(.2,0,.2,1)}
  .picker-page{transition:opacity 150ms ease-out,transform 180ms cubic-bezier(.2,0,.2,1)}
  .picker-page[inert]{transition:opacity 90ms ease-out,transform 150ms ease-out,visibility 0s 150ms}
  @keyframes picker-appear{from{opacity:0;transform:translateY(3px) scale(.98)}to{opacity:1;transform:none}}
}
.model-popup button{border:0;background:transparent;color:inherit;font:inherit;cursor:pointer}.model-popup button:hover{background:#3b3d3b}.depth-head{display:grid;grid-template-columns:23px minmax(0,1fr) 23px;gap:2px;text-align:center}
.depth-head>button{width:23px;height:23px;display:grid;place-items:center;color:#b4b8b3;border-radius:6px}.depth-head strong{display:block;font-size:14px;line-height:20px}.depth-head div button{display:inline-flex;align-items:center;padding:1px 2px;color:#c1c4bf;font-size:11.5px;border-radius:4px}
.depth-slider{position:relative;height:25px;margin:7px 3px 2px}.track{position:absolute;inset:4px 0;background:#494b49;border-radius:99px}.track-inner{position:absolute;inset:0 10px}.track i,.track b,.track em{position:absolute}.track i{left:-10px;width:calc(10px + var(--fraction));height:100%;background:#f1f2ee;border-radius:99px}.track b{width:3px;height:3px;background:#858785;border-radius:50%;top:50%;transform:translate(-50%,-50%)}.track em{width:21px;height:21px;left:var(--fraction);top:50%;transform:translate(-50%,-50%);border-radius:50%;background:white}.automatic .track :is(i,em){visibility:hidden}
.depth-slider input{position:absolute;inset:0;margin:0;width:100%;height:100%;opacity:0;cursor:pointer}.depth-slider:focus-within .track{outline:1px solid #d5dbd4;outline-offset:2px}
.list-heading,.model-option{display:flex;align-items:center;gap:7px;border-radius:6px;text-align:left}.model-popup .list-heading{padding:3px 6px;margin-bottom:4px;color:#bfc4be;font-size:12px}.model-popup .model-option{width:100%;min-height:29px;padding:4px 7px;font-size:12.5px}.model-option small{display:block;font-size:10.5px;color:#b7bbb5}.model-option .model-logo{width:19px;height:19px}.model-option svg{margin-left:auto}.model-option[aria-selected=true]{background:#353735}
</style>
