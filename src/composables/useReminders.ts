import {userStorageKey} from '../userStorage';
import { inject, onMounted, onUnmounted, provide, ref, type InjectionKey } from 'vue';
import { useRouter } from 'vue-router';
import { workspaceApi } from '../workspaceApi';
import { reminderLink, type ReminderDelivery, type ReminderReply, type ReminderSource } from '../reminders';
import { useTaskFocus } from './useTaskFocus';

function createReminders(focus:ReturnType<typeof useTaskFocus>) {
  const router=useRouter(),clientId=crypto.randomUUID();
  const open=ref(false),seed=ref<ReminderSource|null>(null),delivery=ref<ReminderDelivery|null>(null);
  const busy=ref(false),error=ref(''),syncError=ref(''),changed=ref(0);
  const preferences=ref({enabled:true,sound:false,revision:1}),audioReady=ref(false);
  let interval:ReturnType<typeof setInterval>|undefined,channel:BroadcastChannel|undefined,reading=false,epoch=0;
  let audio:AudioContext|undefined,lastSound='',alive=true;
  async function activateSound() {
    audio??=new AudioContext();
    await audio.resume();audioReady.value=audio.state==='running';
    if(!audioReady.value)throw new Error('声音未能启用，请再次点击试音。');
    beep();
  }
  function beep() {
    if(!audio||audio.state!=='running'){audioReady.value=false;return;}
    const oscillator=audio.createOscillator(),gain=audio.createGain();
    oscillator.frequency.value=740;gain.gain.setValueAtTime(.06,audio.currentTime);
    gain.gain.exponentialRampToValueAtTime(.001,audio.currentTime+.35);
    oscillator.connect(gain);gain.connect(audio.destination);oscillator.start();oscillator.stop(audio.currentTime+.35);
  }
  async function sync() {
    if(reading||busy.value||document.hidden||!navigator.onLine)return;
    reading=true;const ticket=epoch;
    try{
      const probe=await workspaceApi<{ready:boolean;settings:ReminderReply['settings']}>('/reminder-deliveries/pending?client_id='+encodeURIComponent(clientId));
      if(ticket!==epoch||!alive||document.hidden)return;
      const result=probe.ready?await workspaceApi<ReminderReply>('/reminder-deliveries/claim','POST',{client_id:clientId}):{delivery:null,settings:probe.settings};
      if(ticket!==epoch||!alive||document.hidden)return;
      preferences.value=result.settings;delivery.value=result.delivery;syncError.value='';
      if(result.delivery&&result.settings.sound&&lastSound!==result.delivery.id+':'+result.delivery.revision){beep();lastSound=result.delivery.id+':'+result.delivery.revision;}
    }catch{if(alive){delivery.value=null;syncError.value='提醒暂未连接，恢复网络后自动重试。';}}
    finally{reading=false;}
  }
  async function savePreference(key:'enabled'|'sound',value:boolean){
    const before=preferences.value;
    const result=await workspaceApi<ReminderReply['settings']>('/reminder-settings','PATCH',{enabled:before.enabled,sound:before.sound,[key]:value,expected_revision:before.revision});
    preferences.value=result;
  }
  function show(source:ReminderSource|null=null){seed.value=source;open.value=true;}
  function notify(){++epoch;delivery.value=null;changed.value++;channel?.postMessage('changed');void sync();}
  async function act(action:'start'|'snooze'|'dismiss',minutes=10) {
    const item=delivery.value;if(!item||busy.value)return;
    busy.value=true;error.value='';++epoch;
    try{
      const key=crypto.randomUUID(),body={client_id:clientId,expected_revision:item.revision,action,minutes};
      let result:{target:ReminderDelivery|null};
      try{result=await workspaceApi('/reminder-deliveries/'+item.id+'/actions','POST',body,key);}
      catch(e){if(!(e instanceof TypeError)&&!(e instanceof DOMException&&e.name==='AbortError'))throw e;result=await workspaceApi('/reminder-deliveries/'+item.id+'/actions','POST',body,key);}
      delivery.value=null;changed.value++;channel?.postMessage('changed');
      if(result.target){
        const target=result.target;open.value=false;
        await router.push(reminderLink(target));
        if(target.task_id&&target.goal_id)await focus.requestStart({goal_id:target.goal_id,task_id:target.task_id,title:target.title,set_name:target.set_name});
      }
    }catch(e){error.value=(e as Error).message;}
    finally{busy.value=false;void sync();}
  }
  function visible(){if(document.hidden){++epoch;delivery.value=null;}else void sync();}
  function offline(){++epoch;delivery.value=null;syncError.value='当前离线，学习提醒将在恢复网络后重新检查。';}
  onMounted(()=>{
    void sync();interval=setInterval(()=>{void sync();},10000);
    if(typeof BroadcastChannel!=='undefined'){channel=new BroadcastChannel(userStorageKey('zhixu.reminders'));channel.onmessage=()=>{++epoch;delivery.value=null;changed.value++;void sync();};}
    document.addEventListener('visibilitychange',visible);window.addEventListener('online',visible);window.addEventListener('offline',offline);
  });
  onUnmounted(()=>{alive=false;++epoch;clearInterval(interval);channel?.close();void audio?.close();document.removeEventListener('visibilitychange',visible);window.removeEventListener('online',visible);window.removeEventListener('offline',offline);});
  return {open,seed,delivery,busy,error,syncError,changed,preferences,audioReady,activateSound,savePreference,show,notify,sync,act};
}
const key:InjectionKey<ReturnType<typeof createReminders>>=Symbol('reminders');
export function provideReminders(focus:ReturnType<typeof useTaskFocus>){const value=createReminders(focus);provide(key,value);return value;}
export function useReminders(){const value=inject(key);if(!value)throw new Error('Reminder provider missing');return value;}
