import {Monitor, Moon, Sun} from 'lucide-vue-next';
import { ref } from 'vue';
export type Theme = 'light'|'dark'|'system';
export const theme=ref<Theme>('system');
export const themeOptions = [{id:'system',name:'跟随系统',icon:Monitor},{id:'light',name:'浅色',icon:Sun},{id:'dark',name:'深色',icon:Moon}] as const;
const media=window.matchMedia('(prefers-color-scheme: dark)');
export function applyTheme() { document.documentElement.dataset.theme=theme.value==='system'?(media.matches?'dark':'light'):theme.value; }
export function setTheme(value:Theme) { theme.value=value; try { localStorage.setItem('zhixu.theme.v1',value); } catch {} applyTheme(); }
export function initializeTheme() { try { const value=localStorage.getItem('zhixu.theme.v1'); if(value==='light'||value==='dark'||value==='system') theme.value=value; } catch {} applyTheme(); media.addEventListener('change',()=>{if(theme.value==='system')applyTheme();}); }
