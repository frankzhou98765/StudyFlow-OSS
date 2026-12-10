import type {Availability} from './availability';
import type {SqliteExample} from './sqliteExample';
import type {Task} from './types';
export interface PlanningRange {rest_dates?:string[];day_unit?:'calendar'|'study';scope:'week'|'month'|'stage'|'full'|'custom';start_date:string;end_date:string;days:number;stage_id?:string|null;stage_index?:number|null;long_term_forecast?:boolean;clipped_to_deadline?:boolean}
export interface LearningBlock {completion_standard?:string;exam_subject?:string;plan_item_id?:string;subject?:string;prerequisites?:Record<string,string>;estimate_known?:boolean;exercise_example?:SqliteExample;module:number|null;stage:number;topic:string;content:string;steps?:Task['steps'];minutes:number;kind:'learn'|'practice'|'review';repeat_reason?:string;intent?:'new'|'continue'|'review'|'routine';source_task_id?:string;requires_units?:string[];source_cell?:string}
export interface LearningDay {day:number;kind:'study'|'review'|'rest'|'preserved';note:string;blocks:LearningBlock[]}
export interface LearningProposal {granularity?:'route'|'week'|'day';undated_route?:boolean;estimated_end?:boolean;excluded_dates?:string[];week_themes?:{start:string;theme:string}[];
 source_context?:{target:Record<string,string>;notice:string;sources:{scope?:{year?:number|null;exam_year?:number|null;admission_year?:number|null;course_year?:number|null;textbook_edition?:string;valid_until?:string};source_id:string;title:string;url:string;status:'reference'|'unknown'|'conflict'|'scoped';quote_matched:boolean;message:string}[]};
 goal:Availability&{title:string;outcome:string;start_date:string;end_date:string;fixed_deadline?:string|null;daily_minutes:number;weekdays:number[]};
 known:string[];assumptions:string[];explanation:string;detail:'concise'|'full';
 modules:{name:string;exam_subject?:string;weekly_minutes:number;method:string}[];
 stages:{name:string;start_day:number;end_day:number;focus:string;modules:number[]}[];
 paths?:{stage:number;module:number;topics:string[]}[];
 window_start:string;window_days:number;days:LearningDay[];
 recurring:{from_day:number;to_day:number;weekdays:number[];block:LearningBlock}[];
 review_rule:string;
}
export type LearningRoute=Omit<LearningProposal,'days'|'recurring'>;
export interface TeachingReviewScope {version:string;start:string;end:string;days:number;field_count:number;batches:number;meaning:string}
export interface ProposalRecord {fill_gaps?:boolean;confirmation_preview?:boolean;superseded_by?:string;owner_session_id?:string;partial_range?:{ready:number;requested:number;next_start:string;requested_end:string};draft_review?:{status:string;total?:number;checked?:number;operation_id?:string;issues?:{location:string;reason:string;needs_evidence:boolean;suggestion?:string|null}[]};teaching_review_scope?:TeachingReviewScope;planning_scope_request?:PlanningRange;id:string;revision:number;status:'draft'|'saved';data:LearningProposal;target_goal_id:string|null;goal_id:string|null;operation_id?:string;save_mode?:'new_plan'|'update_current';replacement_goal_id?:string}
export interface ProposalWarning {
  kind?:'cross_window_repeat'|'stage_regression'|'missing_progress_source'|'topic_similarity'|'review_calendar'|'estimated_load'|'estimated_clock_overlap';
  severity?:'warning'|'error';module:string;dates:string[];message:string;content?:string;previous_content?:string;previous_dates?:string[];previous_status?:'pending'|'partial'|'done';
  total_estimated_minutes?:number;reference_minutes?:number;shared_reference_minutes?:number|null;contributors?:{kind:string;title:string;minutes:number}[];
}
export interface PreviewTask {
 completion_standard?:string;exam_subject?:string;
 title:string;description:string;date:string;subject?:string;minutes:number;estimate_known?:boolean;
 learning_topic?:string;exercise_example?:SqliteExample;steps?:Task['steps'];
}
export interface ProposalChange {
 source:{day:number;block:number};before:PreviewTask|null;after:PreviewTask;
 prerequisites?:{item_id:string;title:string;reason:string}[];
 allocations?:{id:string;date:string;start_time?:string;end_time?:string}[];
}
export interface ProposalPreview {preview_hash?:string;proposal:ProposalRecord;content_hash:string;calendar_revision:number;can_publish:boolean;error:string|{message:string;details?:{date?:string;required?:number;available?:number;scope?:string;contributors?:{kind:string;title:string;minutes:number}[]}}|null;task_count?:number;warnings?:ProposalWarning[];current_goal?:{id:string;title:string;can_update:boolean}|null;impact:ProposalChange[]}
export type TaskEdits=Record<string,Partial<Pick<LearningBlock,'content'|'topic'|'minutes'|'completion_standard'>>>;
export const changeKey=(row:ProposalChange)=>row.source.day+'/'+row.source.block;

export interface SavedWeekSummary {date:string;total:number|null;weeks:number}
export interface AgendaDay {date:string; count:number; minutes:number|null; empty?:string; outside?:boolean; done?:number}
export function weekDates(start:string,week:number){
 return Array.from({length:7},(_,i)=>proposalDate(start,(week-1)*7+i));
}
export function weekDayName(date:string){return '周'+'日一二三四五六'[new Date(date+'T00:00:00Z').getUTCDay()];}
export function changedWeeks(preview:ProposalPreview|null) {
 const weeks=new Map<number,Map<string,ProposalChange[]>>();
 if(!preview)return {start:'',weeks};
 const ordered=[...preview.impact].sort((a,b)=>a.after.date.localeCompare(b.after.date));
 const start=[preview.proposal.data.goal.start_date,ordered[0]?.after.date].filter(Boolean).sort()[0];
 for(const row of ordered){
   const date=row.after.date,week=Math.floor(proposalOffset(start,date)/7)+1;
   if(!weeks.has(week))weeks.set(week,new Map());
   const days=weeks.get(week)!;
   if(!days.has(date))days.set(date,[]);
   days.get(date)!.push(row);
 }
 return {start,weeks};
}

// Coordinates address the unfiltered, expanded source in this preview's exact draft revision.
export function applyTaskEdits(preview:ProposalPreview,edits:TaskEdits):LearningProposal {
 const data:LearningProposal=JSON.parse(JSON.stringify(preview.proposal.data));
 if(!Object.keys(edits).length)return data;
 if(data.recurring.length){data.days=JSON.parse(JSON.stringify(proposalDays(data)));data.recurring=[];}
 const byDay=new Map(data.days.map(day=>[day.day,day]));
 for(const row of preview.impact){
   const edit=edits[changeKey(row)];
   if(edit)Object.assign(byDay.get(row.source.day)!.blocks[row.source.block],edit);
 }
 return data;
}
export function proposalDate(start:string,day:number){const d=new Date(start+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+day);return Number.isFinite(d.getTime())?d.toISOString().slice(0,10):'';}
export function proposalOffset(start:string,day:string){return Math.round((Date.parse(day)-Date.parse(start))/86400000);}
export function proposalDays(p:LearningProposal,from=0,to=p.window_days){return Array.from({length:Math.max(0,Math.min(to,p.window_days)-from)},(_,offset)=>{const i=from+offset;const rules=p.recurring.filter(r=>r.from_day<=i&&i<=r.to_day&&r.weekdays.includes(new Date(proposalDate(p.window_start,i)+'T00:00:00Z').getUTCDay()||7)).map(r=>r.block);const day=p.days.find(d=>d.day===i)||{day:i,kind:rules.length?'study' as const:'rest' as const,note:'',blocks:[]};return {...day,blocks:[...day.blocks,...rules]};});}
