import {ref} from 'vue';
export interface AccountUser{id:string;username:string;name:string;role?:'user'|'admin'|'owner';kind?:'user'|'guest'}
export const accountUser=ref<AccountUser|null>(null),accountsEnabled=ref(false),registrationOpen=ref(false);
let csrf='';
let verifiedSignal='';
export function rememberAccount(value:{enabled:boolean;user:AccountUser|null;csrf:string|null;registration_open?:boolean}){accountsEnabled.value=value.enabled;accountUser.value=value.user;csrf=value.csrf||'';verifiedSignal=accountSignal();if(value.registration_open!==undefined)registrationOpen.value=value.registration_open;}
export function accountHeaders():Record<string,string>{return accountUser.value?{'X-Workspace-User':accountUser.value.id,'X-Session-Token':csrf}:{};}
export async function accountRequest<T>(path:string,body?:unknown,method?:string):Promise<T>{
 let response:Response;
 const owner=accountUser.value?.id;
 try{response=await fetch('/api/auth'+path,{method:method||(body===undefined?'GET':'POST'),headers:{'Content-Type':'application/json',...accountHeaders()},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(15000),cache:'no-store'});}
 catch{throw Error(path==='/register'?'未能确认注册结果，请先核对账号状态。':'暂时无法连接，请检查网络后重试。');}
 const payload=await response.json();
 if(!['/status','/login','/register','/guest'].includes(path)&&!sameWorkspace(owner||''))throw Error('当前学习空间已切换，请重新核对身份。');
 if(!response.ok)throw new AccountError(typeof payload.detail==='string'?payload.detail:payload.error?.message||'账号操作失败，请稍后重试',response.status);
 return payload.data;
}
export class AccountError extends Error {constructor(message:string,public status:number){super(message);}}
function accountSignal(){try{return localStorage.getItem('zhixu.auth.changed')||'';}catch{return '';}}
export function sameWorkspace(owner:string){
  if((accountUser.value?.id||'')!==owner)return false;
  const signal=accountSignal();
  return !accountsEnabled.value||signal===verifiedSignal||signal.split(':')[0]===owner;
}
export function announceAccountChange(id=accountUser.value?.id||''){try{localStorage.setItem('zhixu.auth.changed',id+':'+crypto.randomUUID());}catch{}}
export async function signOut(){await accountRequest('/logout',{});announceAccountChange('');location.replace('/');}
export async function adminRequest<T>(path:string,body?:unknown,method?:string):Promise<T>{
 const response=await fetch('/api/admin'+path,{method:method||(body===undefined?'GET':'POST'),headers:{'Content-Type':'application/json',...accountHeaders()},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
 const payload=await response.json();if(!response.ok)throw Error(payload.detail||payload.error?.message||'管理操作未完成');return payload.data;
}
