import type { Stage } from './workspaceApi';
import type { RequirementVersion } from './requirementsApi';
export interface RouteModule {
 id:string;name:string;kind:'subject'|'technology';requirement_ids:string[];rationale:string;
 baseline:string;gap:string;priority:'high'|'normal'|'low';
}
export interface RouteContent {title:string;overview:string;modules:RouteModule[];stages:Stage[];cautions:string[]}
export interface RouteDraft {
 id:string;set_id:string;profile_id:string;source_version:RequirementVersion;content:RouteContent|null;
 revision:number;content_hash:string|null;source_current:boolean;origin:'manual'|'model';operation_id:string|null;
 confirmation:{id:string;number:number;content_hash:string;confirmed_at:string}|null;
 versions:{id:string;number:number;content:RouteContent;confirmed_at:string;source_version_id:string}[];
 metrics:{model:string;elapsed_ms:number;usage:Record<string,number>}|null;
 issues:{blocking:boolean;message:string}[];total_minutes:number;theoretical_capacity:number;capacity_gap:number;
 updated_at:string;
}
export function fingerprint(value:unknown):string {
 return JSON.stringify(value,(_key,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a<b?-1:a>b?1:0)):v);
}
export function clone<T>(value:T):T{return JSON.parse(JSON.stringify(value));}
export function newModule():RouteModule{return{id:crypto.randomUUID(),name:'',kind:'technology',requirement_ids:[],rationale:'',baseline:'',gap:'',priority:'normal'};}
export function newStage(moduleId:string):Stage{return{id:crypto.randomUUID(),module_id:moduleId,name:'',outcome:'',acceptance:'',minutes:60,dependencies:[],kind:'learn'};}
