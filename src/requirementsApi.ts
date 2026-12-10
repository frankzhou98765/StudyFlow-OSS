export type TargetType='general'|'job'|'postgraduate';
export const categories={required:'必需技能',bonus:'加分技能',eligibility:'学历／经验条件',preliminary:'初试科目',interview:'复试要求',scope:'学习／考试范围',reference:'参考资料',date:'重要日期',other:'待分类'};
export const origins={source:'资料明确记载',user:'用户补充',suggestion:'规划建议',unverified:'尚待核实'};
export interface TargetSource{id:string;title:string;url:string;year:number|null;checked_on:string|null;availability:'unknown'|'accessible'|'unavailable';applicability:'pending'|'matches'|'conflict'|'excluded';school:string;major_code:string;role:string;text:string}
export interface TargetRequirement{id:string;name:string;content:string;category:keyof typeof categories;origin:keyof typeof origins;source_id:string|null;quote:string;code:string;baseline:string;gap:string;conflict_note:string}
export interface TargetFields{
 type:TargetType;title:string;baseline:string;achievements:string;available_from:string|null;period_end:string|null;daily_minutes:number|null;weekdays:number[];target_date:string|null;
 job:{role:string;company:string;direction:string;career_stage:'unknown'|'campus'|'experienced'};
 exam:{year:number|null;school:string;department:string;major:string;major_code:string;degree:'unknown'|'academic'|'professional';study_mode:'unknown'|'full_time'|'part_time';admission_route:string};
 sources:TargetSource[];requirements:TargetRequirement[];open_questions:string;
}
export interface TargetIssue{code:string;message:string;blocking:boolean}
export interface RequirementVersion{id:string;number:number;content_hash:string;confirmed_at:string;fields:TargetFields;issues:TargetIssue[];verification:string}
export interface RequirementProfile{id:string;set_id:string;revision:number;fields:TargetFields;content_hash:string;issues:TargetIssue[];confirmation:{id:string;number:number;content_hash:string;confirmed_at:string}|null;versions:RequirementVersion[];verification:string;updated_at:string}
export function emptyTarget(type:TargetType='general'):TargetFields{return {type,title:'',baseline:'',achievements:'',available_from:null,period_end:null,daily_minutes:null,weekdays:[],target_date:null,job:{role:'',company:'',direction:'',career_stage:'unknown'},exam:{year:null,school:'',department:'',major:'',major_code:'',degree:'unknown',study_mode:'unknown',admission_route:''},sources:[],requirements:[],open_questions:''};}
export function newSource():TargetSource{return{id:crypto.randomUUID(),title:'',url:'',year:null,checked_on:null,availability:'unknown',applicability:'pending',school:'',major_code:'',role:'',text:''};}
export function newRequirement():TargetRequirement{return{id:crypto.randomUUID(),name:'',content:'',category:'other',origin:'user',source_id:null,quote:'',code:'',baseline:'',gap:'',conflict_note:''};}
