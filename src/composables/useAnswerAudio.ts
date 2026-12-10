import {onScopeDispose,ref} from 'vue';
import {selectionForSend} from '../personalModels';
import {workspaceApi as api} from '../workspaceApi';

export function useAnswerAudio(setId:string){
  const active=ref(''),phase=ref<'loading'|'playing'|'paused'>('paused'),error=ref('');
  let audio:HTMLAudioElement|undefined,url='',version=0;
  function release(){if(audio){audio.onended=null;audio.onerror=null;audio.pause();audio.removeAttribute('src');audio=undefined;}if(url){URL.revokeObjectURL(url);url='';}}
  function stop(){version++;release();active.value='';phase.value='paused';}
  async function toggle(session:string,id:string){
    if(active.value===id&&audio){
      if(phase.value==='playing'){audio.pause();phase.value='paused';}
      else{try{await audio.play();phase.value='playing';}catch{error.value='无法播放这段音频。';stop();}}return;
    }
    if(active.value===id&&phase.value==='loading'){stop();return;}
    stop();const seq=version;active.value=id;phase.value='loading';error.value='';
    async function playPart(part:number){
      try{
        const data=await api<{audio:string;more:boolean}>('/study-sets/'+setId+'/chat-tools/read-aloud','POST',
          {session_id:session,operation_id:id,part,model_selection:await selectionForSend()});
        if(seq!==version)return;
        release();
        const bytes=Uint8Array.from(atob(data.audio),x=>x.charCodeAt(0));
        url=URL.createObjectURL(new Blob([bytes],{type:'audio/wav'}));const player=audio=new Audio(url);
        player.onended=()=>{if(seq===version){if(data.more){phase.value='loading';void playPart(part+1);}else stop();}};
        player.onerror=()=>{if(seq===version){stop();error.value='无法播放这段音频。';}};
        await player.play();if(seq===version)phase.value='playing';
      }catch(e){if(seq===version){stop();error.value=(e as Error).message;}}
    }
    await playPart(0);
  }
  onScopeDispose(stop);return {active,phase,error,toggle,stop};
}
