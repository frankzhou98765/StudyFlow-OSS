import {onScopeDispose, ref, watch} from 'vue';
import {accountUser} from '../accountState';
import {selectionForSend} from '../personalModels';
import {bootstrap} from '../workspaceApi';
import workletUrl from '../voice-pcm.js?url&no-inline';

type Mode = 'dictation' | 'call';
type Phase = 'idle' | 'permission' | 'connecting' | 'listening' | 'recognizing' | 'thinking' | 'speaking';
type Recording = {
  mode: Mode;
  context: AudioContext;
  stream?: MediaStream;
  input?: MediaStreamAudioSourceNode;
  worklet?: AudioWorkletNode;
  playback?: AudioBufferSourceNode;
  socket?: WebSocket;
  timeout?: number;
  frames: Float32Array[];
  lead: Float32Array[];
  quiet: number;
  voiced: number;
  waiting: number;
};

const rate = 16000;

function wav(frames: Float32Array[]): ArrayBuffer {
  const size = frames.reduce((sum, frame) => sum + frame.length * 2, 0);
  const buffer = new ArrayBuffer(44 + size), view = new DataView(buffer);
  view.setUint32(0, 0x52494646); // RIFF
  view.setUint32(4, size + 36, true);
  view.setUint32(8, 0x57415645); // WAVE
  view.setUint32(12, 0x666d7420); // fmt
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  view.setUint32(36, 0x64617461); // data
  view.setUint32(40, size, true);
  let offset = 44;
  for (const frame of frames) for (const value of frame) {
    view.setInt16(offset, Math.max(-1, Math.min(1, value)) * 32767, true);
    offset += 2;
  }
  return buffer;
}

export function useChatVoice(setId: string, sessionId: () => string | undefined, onDictation: (text: string) => void, options?:()=>{cloud:boolean;sourceIds:string[]}) {
  const mode = ref<Mode|null>(null), phase = ref<Phase>('idle'), muted = ref(false);
  const error = ref(''), notice = ref(''), heard = ref(''), answer = ref('');
  let recording: Recording|undefined;

  function stopPlayback(current: Recording) {
    const source = current.playback;
    if (!source) return;
    current.playback = undefined;
    source.onended = null;
    source.stop();
    source.disconnect();
  }

  function stop(message = '') {
    const current = recording;
    recording = undefined;
    mode.value = null;
    phase.value = 'idle';
    muted.value = false;
    error.value = '';
    heard.value = '';
    answer.value = '';
    notice.value = message;
    if (!current) return;
    clearTimeout(current.timeout);
    stopPlayback(current);
    current.stream?.getTracks().forEach(track => track.stop());
    current.input?.disconnect();
    if (current.worklet) {
      current.worklet.port.onmessage = null;
      current.worklet.port.close();
      current.worklet.disconnect();
    }
    current.socket?.close();
    void current.context.close().catch(() => {});
  }

  function fail(message: string) {
    stop();
    error.value = message;
  }

  function submit(current: Recording) {
    if (recording !== current || phase.value !== 'listening' || muted.value) return;
    const socket = current.socket;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      fail('语音连接已中断，请重新连接。');
      return;
    }
    if (!current.frames.length) {
      stop('没有听到清晰的语音。');
      return;
    }
    phase.value = 'recognizing';
    notice.value = '';
    if (current.mode === 'dictation') current.stream?.getTracks().forEach(track => track.stop());
    socket.send(wav(current.frames));
    current.frames = [];
    current.lead = [];
    current.quiet = 0;
    current.waiting = 0;
  }

  function capture(current: Recording, frame: Float32Array) {
    if (recording !== current || muted.value || (phase.value !== 'listening' && phase.value !== 'speaking')) return;
    const rms = Math.sqrt(frame.reduce((sum, value) => sum + value * value, 0) / frame.length);
    // shortcut: fixed speech level with browser noise suppression, use a calibrated VAD for noisy environments.
    const speaking = rms >= .014;
    if (phase.value === 'speaking') {
      // Two 100 ms frames filter isolated spikes before stopping the reply.
      current.voiced = speaking ? current.voiced + 1 : 0;
      if (current.voiced >= 2) {
        stopPlayback(current);
        phase.value = 'listening';
        notice.value = '已打断播报，正在听你说。';
      }
    }
    if (phase.value === 'speaking' || (!speaking && !current.frames.length)) {
      current.lead = [...current.lead.slice(-2), frame];
      if (current.mode === 'dictation' && ++current.waiting >= 150) stop('没有听到清晰的语音。');
      return;
    }
    if (!current.frames.length) current.frames = current.lead;
    current.frames.push(frame);
    current.quiet = speaking ? 0 : current.quiet + 1;
    if (current.quiet >= 8 || current.frames.length >= 195) submit(current);
  }

  async function play(current: Recording, bytes: ArrayBuffer) {
    const audio = await current.context.decodeAudioData(bytes);
    if (recording !== current) return;
    current.voiced = 0;
    const source = current.context.createBufferSource();
    source.buffer = audio;
    source.connect(current.context.destination);
    source.onended = () => {
      if (current.playback !== source) return;
      current.playback = undefined;
      source.disconnect();
      if (recording === current) phase.value = 'listening';
    };
    source.start();
    current.playback = source;
    phase.value = 'speaking';
  }

  async function start(kind: Mode) {
    if (recording) return;
    error.value = '';
    notice.value = '';
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
      fail('当前浏览器或访问地址无法使用麦克风。请在支持麦克风的浏览器中打开知序。');
      return;
    }
    const sid = sessionId(), tools=options?.();
    let current: Recording|undefined;
    try {
      const context = new AudioContext({sampleRate: rate});
      const live: Recording = {mode: kind, context, frames: [], lead: [], quiet: 0, voiced: 0, waiting: 0};
      recording = current = live;
      mode.value = kind;
      phase.value = 'permission';
      const resume = context.resume();
      void resume.catch(() => {});
      const stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}});
      if (recording !== live) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      live.stream = stream;
      for (const track of stream.getAudioTracks()) track.onended = () => {
        if (recording === live) fail('麦克风已断开，请重新连接。');
      };
      phase.value = 'connecting';
      if (context.sampleRate !== rate || !context.audioWorklet) throw Error('当前浏览器无法启动语音录音。');
      const [boot,selection] = await Promise.all([bootstrap(false), kind==='call'||tools?.cloud?selectionForSend():undefined, context.audioWorklet.addModule(workletUrl), resume]);
      if (recording !== live) return;
      const input = live.input = context.createMediaStreamSource(stream);
      const worklet = live.worklet = new AudioWorkletNode(context, 'zhixu-voice-pcm');
      input.connect(worklet).connect(context.destination);
      worklet.port.onmessage = event => capture(live, event.data as Float32Array);
      worklet.onprocessorerror = () => { if (recording === live) fail('麦克风录音中断，请重试。'); };
      const url = new URL('/api/v1/study-sets/'+encodeURIComponent(setId)+'/voice', location.href);
      url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const socket = live.socket = new WebSocket(url);
      socket.binaryType = 'arraybuffer';
      live.timeout = window.setTimeout(() => {
        if (recording === live) fail('语音服务连接超时，请重试。');
      }, 12000);
      socket.onopen = () => {
        if (recording === live) socket.send(JSON.stringify({csrf: boot.token, mode: kind, session_id: sid ?? null, model_selection: selection, ...(tools?.cloud?{speech:'deepseek',source_ids:tools.sourceIds}:{})}));
      };
      socket.onclose = () => {
        if (recording === live) fail('语音连接已断开，请重新连接。');
      };
      socket.onmessage = async event => {
        if (recording !== live) return;
        try {
          if (event.data instanceof ArrayBuffer) {
            await play(live, event.data);
            return;
          }
          const message = JSON.parse(event.data) as {type: string; text?: string; message?: string; fatal?: boolean};
          if (message.type === 'ready') {
            clearTimeout(live.timeout);
            phase.value = 'listening';
          } else if (message.type === 'heard' && message.text) {
            if (kind === 'dictation') {
              const text = message.text;
              stop('听写已加入草稿。');
              onDictation(text);
            } else {
              heard.value = message.text;
              answer.value = '';
              phase.value = 'thinking';
            }
          } else if (message.type === 'reply') {
            answer.value = message.text || '';
          } else if (message.type === 'empty') {
            if (kind === 'dictation') stop('没有听清，请再试一次。');
            else {
              notice.value = '没有听清，请再说一次。';
              phase.value = 'listening';
            }
          } else if (message.type === 'error') {
            if (message.fatal || kind === 'dictation' || phase.value === 'connecting') fail(message.message || '语音服务暂不可用。');
            else {
              notice.value = message.message || '本轮语音没有完成。';
              phase.value = 'listening';
            }
          }
        } catch {
          if (recording === live) fail('无法播放语音回复，请重新连接。');
        }
      };
    } catch (reason) {
      if (recording !== current) return;
      const issue = reason as Error;
      if (['NotAllowedError', 'SecurityError'].includes(issue.name)) fail('麦克风权限未允许。请在浏览器的站点设置中允许麦克风后重试。');
      else if (issue.name === 'NotFoundError') fail('没有找到麦克风，请连接麦克风后重试。');
      else if (issue.name === 'NotReadableError') fail('无法打开麦克风，请检查系统权限或关闭正在使用麦克风的程序。');
      else fail(issue.message || '无法启动语音，请重试。');
    }
  }

  function dictation() {
    const current = recording;
    if (!current) void start('dictation');
    else if (current.mode === 'dictation') {
      if (phase.value === 'listening') submit(current);
      else stop('已结束听写。');
    }
  }

  function toggleMute() {
    const current = recording;
    if (current?.mode !== 'call' || !current.stream) return;
    muted.value = !muted.value;
    current.stream.getAudioTracks().forEach(track => { track.enabled = !muted.value; });
    current.frames = [];
    current.lead = [];
    current.quiet = 0;
    current.voiced = 0;
  }

  watch(() => accountUser.value?.id, () => stop(), {flush: 'sync'});
  const pageHide = () => stop();
  window.addEventListener('pagehide', pageHide);
  onScopeDispose(() => { window.removeEventListener('pagehide', pageHide); stop(); });
  return {mode, phase, muted, error, notice, heard, answer, dictation, startCall: () => start('call'), toggleMute, stop};
}
