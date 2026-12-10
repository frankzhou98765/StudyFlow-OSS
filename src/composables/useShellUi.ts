import { computed, onUnmounted, ref, watch, type Ref } from 'vue';

function preference(key:string) { try { const value=localStorage.getItem(key); return value===null?null:value==='true'; } catch { return null; } }
function panelPreference(key:string,min:number,max:number){try{const raw=localStorage.getItem(key),value=raw===null?NaN:Number(raw);return Number.isFinite(value)&&value>=min&&value<=max?value:null;}catch{return null;}}
export function useShellUi(available:Ref<boolean>) {
  const width=ref(window.innerWidth);
  const leftPreference=ref(preference('zhixu.sidebar.collapsed'));
  const rightPreference=ref(preference('zhixu.assistant.open'));
  const mobileNav=ref(width.value<768&&(preference('zhixu.drawer.navigation')??false));
  const overlayAssistant=ref(width.value<1024&&(preference('zhixu.drawer.assistant')??false));
  const isMobile=computed(()=>width.value<768), assistantOverlay=computed(()=>width.value<1024);
  const collapsed=computed(()=>!isMobile.value&&(leftPreference.value??width.value<1024));
  const assistantOpen=computed(()=>assistantOverlay.value?overlayAssistant.value:(rightPreference.value??false));
  const preferredLeft=ref(panelPreference('zhixu.sidebar.width',196,360)??196);
  const preferredRight=ref(panelPreference('zhixu.assistant.width',280,640));
  const docked=computed(()=>available.value&&!assistantOverlay.value),resizing=ref(false),transitioning=ref(false);
  const leftPreview=ref<number|null>(null),rightPreview=ref<number|null>(null);
  const assistantSpace=computed(()=>docked.value&&assistantOpen.value?280:0);
  const leftWidth=computed(()=>isMobile.value?0:leftPreview.value!==null
    ?Math.min(leftPreview.value,Math.max(68,width.value-480-assistantSpace.value))
    :collapsed.value?68:Math.min(preferredLeft.value,Math.max(196,width.value-480-assistantSpace.value)));
  const rightWidth=computed(()=>!docked.value||!assistantOpen.value?0:rightPreview.value!==null
    ?Math.max(0,Math.min(rightPreview.value,width.value-leftWidth.value-480))
    :Math.max(280,Math.min(preferredRight.value??(width.value>=1440?340:320),width.value-leftWidth.value-480)));
  const leftMax=computed(()=>Math.max(196,Math.min(360,width.value-480-rightWidth.value)));
  const rightMax=computed(()=>Math.max(280,Math.min(640,width.value-480-leftWidth.value)));
  const leftExpand=computed(()=>Math.min(196,leftMax.value));
  const panelStyle=computed(()=>({'--left-width':leftWidth.value+'px','--right-width':rightWidth.value+'px'}));
  let transitionTimer:ReturnType<typeof setTimeout>|undefined;
  let viewportChanging=false;
  let snapshot:{left:boolean|null;right:boolean|null;leftWidth:number;rightWidth:number|null}|null=null;
  function animate(){
    if(viewportChanging||resizing.value)return;
    clearTimeout(transitionTimer);transitioning.value=true;
    transitionTimer=setTimeout(()=>{transitioning.value=false;},520);
  }
  watch([collapsed,()=>docked.value&&assistantOpen.value],animate,{flush:'sync'});
  // Preview widths while held; change presentation only when the gesture commits.
  function resizeLeft(value:number){
    if(resizing.value){leftPreview.value=Math.max(68,Math.min(leftMax.value,value));return;}
    if(collapsed.value){if(value<leftExpand.value)return;leftPreference.value=false;}
    else if(value<=180){leftPreference.value=true;return;}
    preferredLeft.value=Math.max(196,Math.min(leftMax.value,value));
  }
  function resizeRight(value:number){
    if(resizing.value){rightPreview.value=Math.max(0,Math.min(rightMax.value,value));return;}
    if(value<=260){rightPreference.value=false;return;}
    preferredRight.value=Math.max(280,Math.min(rightMax.value,value));
  }
  function dragging(value:boolean){
    resizing.value=value;
    if(value){
      clearTimeout(transitionTimer);transitioning.value=false;
      snapshot={left:leftPreference.value,right:rightPreference.value,leftWidth:preferredLeft.value,rightWidth:preferredRight.value};
    }
    else snapshot=null;
  }
  function cancelResize(){
    leftPreview.value=null;rightPreview.value=null;
    if(!snapshot)return;
    preferredLeft.value=snapshot.leftWidth;preferredRight.value=snapshot.rightWidth;
    leftPreference.value=snapshot.left;rightPreference.value=snapshot.right;
  }
  function save(key:string,value:boolean) { try { localStorage.setItem(key,String(value)); } catch {} }
  function saveWidths(){
    const left=leftPreview.value,right=rightPreview.value;
    if(left!==null||right!==null){
      resizing.value=false;animate();
      leftPreview.value=null;rightPreview.value=null;
      if(left!==null)resizeLeft(left);
      if(right!==null)resizeRight(right);
    }
    try{localStorage.setItem('zhixu.sidebar.width',String(preferredLeft.value));if(preferredRight.value!==null)localStorage.setItem('zhixu.assistant.width',String(preferredRight.value));}catch{}
    if(leftPreference.value!==null)save('zhixu.sidebar.collapsed',leftPreference.value);
    if(rightPreference.value!==null)save('zhixu.assistant.open',rightPreference.value);
  }
  function toggleNav() { if(isMobile.value){mobileNav.value=!mobileNav.value;overlayAssistant.value=false;}else{leftPreference.value=!collapsed.value;save('zhixu.sidebar.collapsed',leftPreference.value);} }
  function toggleAssistant() { if(assistantOverlay.value){overlayAssistant.value=!overlayAssistant.value;mobileNav.value=false;}else{rightPreference.value=!assistantOpen.value;save('zhixu.assistant.open',rightPreference.value);} }
  function closeAssistant() {if(assistantOverlay.value)overlayAssistant.value=false;else{rightPreference.value=false;save('zhixu.assistant.open',false);}}
  function openAssistant() {mobileNav.value=false;if(assistantOverlay.value)overlayAssistant.value=true;else{rightPreference.value=true;save('zhixu.assistant.open',true);}}
  function resize(){viewportChanging=true;clearTimeout(transitionTimer);transitioning.value=false;width.value=window.innerWidth;viewportChanging=false;}
  window.addEventListener('resize',resize);
  watch(isMobile,()=>{mobileNav.value=false;});
  watch(assistantOverlay,()=>{overlayAssistant.value=false;});
  watch(mobileNav,value=>save('zhixu.drawer.navigation',value));
  watch(overlayAssistant,value=>save('zhixu.drawer.assistant',value));
  onUnmounted(()=>{window.removeEventListener('resize',resize);clearTimeout(transitionTimer);});
  return {isMobile,assistantOverlay,collapsed,assistantOpen,mobileNav,toggleNav,toggleAssistant,openAssistant,closeAssistant,overlayAssistant,leftWidth,rightWidth,leftMax,rightMax,leftExpand,panelStyle,resizeLeft,resizeRight,saveWidths,resizing,transitioning,dragging,cancelResize,docked};
}
