import {computed, ref, watch} from 'vue';
import {accountUser} from './accountState';
import {workspaceApi} from './workspaceApi';

export type Depth = 'auto'|'off'|'on'|'low'|'medium'|'high'|'max';
export type ModelSelection = {model:string;depth:Depth};
export type PersonalModel = {id:string;name:string;provider:string;levels:Depth[]};
export type Provider = {id:string;name:string;suffix:string|null;revision:string|null;count:number};
export type ModelCatalog = {providers:Provider[];models:PersonalModel[]};
export const depthLabels:Record<Depth,string>={auto:'自动',off:'Off',on:'On',low:'Low',medium:'Medium',high:'High',max:'Max'};
export const providers=ref<Provider[]>([]),models=ref<PersonalModel[]>([]);
export const selected=ref<string|null>('default'),depth=ref<Depth>('auto'),catalogError=ref('');
export const currentModel=computed(()=>selected.value==='default'?models.value[0]:models.value.find(m=>m.id===selected.value));
const account=()=>accountUser.value?.id||'local';
const storageKey=()=> 'zhixu.model-choice.'+account();
let loaded=false, load:Promise<void>|null=null, generation=0;

function readChoice(){
  selected.value='default';depth.value='auto';
  try{
    const raw=localStorage.getItem(storageKey());
    if(raw){const choice=JSON.parse(raw);selected.value=typeof choice.model==='string'?choice.model:null;depth.value=Object.prototype.hasOwnProperty.call(depthLabels,choice.depth)?choice.depth:'auto';}
  }catch{}
}
function remember(){
  try{localStorage.setItem(storageKey(),JSON.stringify({model:selected.value,depth:depth.value}));}catch{}
}
function reconcile(){
  if(selected.value&&selected.value!=='default'&&!currentModel.value)selected.value=null;
  if(!currentModel.value?.levels.includes(depth.value))depth.value='auto';
}
function accept(data:ModelCatalog){
  providers.value=data.providers;models.value=data.models;
  reconcile();remember();loaded=true;catalogError.value='';
}
watch(account,()=>{generation++;load=null;loaded=false;providers.value=[];models.value=[];catalogError.value='';readChoice();},{immediate:true,flush:'sync'});
export function loadModels(refresh=false){
  if(load)return load;
  if(loaded&&!refresh)return Promise.resolve();
  const seq=++generation;
  load=workspaceApi<ModelCatalog>('/personal-models').then(data=>{if(seq===generation)accept(data);}).catch(e=>{
    if(seq===generation){catalogError.value=(e as Error).message;models.value=[];loaded=false;}
  }).finally(()=>{if(seq===generation)load=null;});
  return load;
}
export async function changeKey(provider:Provider,key?:string){
  const seq=++generation;load=null;
  const data=await workspaceApi<ModelCatalog>('/personal-models/'+provider.id,key===undefined?'DELETE':'PUT',
    key===undefined?{revision:provider.revision}:{revision:provider.revision,api_key:key});
  if(seq===generation)accept(data);
}
export function chooseModel(id:string){selected.value=id;reconcile();remember();}
export function chooseDepth(value:Depth){
  if(value==='auto'||currentModel.value?.levels.includes(value)){depth.value=value;remember();}
}
export async function selectionForSend():Promise<ModelSelection>{
  await loadModels();const model=currentModel.value;
  if(!model)throw Error(catalogError.value||'暂无可用模型');
  return {model:model.id,depth:depth.value};
}
