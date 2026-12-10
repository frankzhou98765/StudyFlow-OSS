import { onUnmounted, ref } from 'vue';
import { defaultTimer, type TimerConfig, type TimerLibrary, type TimerPreference, type TimerPreset } from '../focus';
import { userStorage } from '../userStorage';
import { workspaceApi } from '../workspaceApi';

export function useTimerPreferences(notify:()=>void) {
  const settings=ref<TimerPreference>({...defaultTimer}), presets=ref<TimerPreset[]>([]);
  const pending=ref(false), ready=ref(false), error=ref('');
  let generation=0, alive=true, queue=Promise.resolve(true);
  let createReceipt:{body:string;key:string}|undefined;
  async function load() {
    while(pending.value&&alive)await queue;
    if(!alive)return;
    const read=++generation;
    try {
      const data=await workspaceApi<TimerLibrary>('/focus/preferences');
      if(read!==generation||!alive)return;
      settings.value=data.config;presets.value=data.presets;ready.value=true;error.value='';
      if(!data.configured){
        let old;
        try {old=JSON.parse(userStorage.getItem('zhixu.focus.preferences')||'null');} catch {return;}
        if(old&&Number.isInteger(old.focus_minutes)&&old.focus_minutes>=1&&old.focus_minutes<=120&&Number.isInteger(old.break_minutes)&&old.break_minutes>=1&&old.break_minutes<=30){
          const same=old.focus_minutes===data.config.focus_minutes&&old.break_minutes===data.config.break_minutes;
          await update({...data.config,focus_minutes:old.focus_minutes,break_minutes:old.break_minutes,preset_id:same?data.config.preset_id:null});
        }
      }
    } catch(e){if(read===generation&&alive)error.value=(e as Error).message;}
  }
  function update(value:TimerPreference) {
    const read=++generation,config={...value};settings.value=config;pending.value=true;error.value='';
    queue=queue.then(async()=>{
      if(!alive)return false;
      try {
        await workspaceApi('/focus/preferences','PATCH',config);
        if(read===generation&&alive)notify();
        return true;
      }catch(e){if(read===generation&&alive)error.value=(e as Error).message;return false;}
      finally{if(read===generation&&alive)pending.value=false;}
    });
    return queue;
  }
  async function create(value:TimerConfig&{name:string}) {
    const body=JSON.stringify(value);
    if(createReceipt?.body!==body)createReceipt={body,key:crypto.randomUUID()};
    error.value='';
    try {
      const preset=await workspaceApi<TimerPreset>('/focus/presets','POST',value,createReceipt.key);
      if(!alive)return false;
      presets.value=[...presets.value.filter(p=>p.id!==preset.id),preset];createReceipt=undefined;notify();return true;
    }catch(e){if(alive)error.value=(e as Error).message;return false;}
  }
  onUnmounted(()=>{alive=false;++generation;});
  return {settings,presets,pending,ready,error,load,update,create};
}
