import type {Availability} from './availability';
import type {SqliteExample} from './sqliteExample';
import type { PlanningScope, TargetContext } from './planningTypes';
import type { CourseCatalog } from './courseTypes';
import type { LearningProposal,PlanningRange } from './learningProposal';
export interface Goal extends Availability { expected_completion_date?:string; subject_completion_dates?:Record<string,string>; id: string; title: string; subject: string; level: string; start_date: string; end_date: string; daily_minutes: number; is_sample: boolean; study_set_id:string; participates?:boolean;replaces_goal_id?:string;allow_overload?:boolean; summary?:{fixed_deadline?:string|null;fixed_deadline_label?:string;available_weekdays?:number[]} }
export interface Task {completion_standard?:string;daily_task?:string;exam_subject?:string;description_preview?:string;steps?:{content:string;minutes?:number|null}[];dependency_reasons?:Record<string,string>;subject?:string;rollover_conflict?:string;estimate_known?:boolean;exercise_example?:SqliteExample;proposal_block?:boolean;learning_topic?:string;repeat_reason?:string; id: string; date: string | null; unscheduled?:boolean; manual_task?:boolean; title: string; description: string; minutes: number; phase: number; phase_id?:string; module_id?:string; course_node_id?:string|null;requirement_ids?:string[];dependencies?:string[]; kind: 'learn' | 'practice' | 'review'; status: 'pending' | 'partial' | 'done'; actual_minutes: number }
export interface CurriculumSource {id:string;title:string;url:string;excerpt:string}
export interface CurriculumModule {exam_subject?:string;id:string;name:string;kind:'subject'|'technology';requirements:string;baseline:string;priority:'high'|'normal'|'low';estimated_minutes:number;sources:CurriculumSource[]}
export interface PlanStage {scheduled_start_date?:string;scheduled_end_date?:string;id:string;name:string;outcome?:string;acceptance?:string;minutes?:number;dependencies?:string[];kind?:Task['kind'];module_id?:string|null;course_node_id?:string|null;requirement_ids?:string[]}
export interface PlanAllocation {id:string;task_id:string;date:string;minutes:number;order:number;start_time?:string|null;end_time?:string|null}
export interface Checkin { recorded_on?:string; id: string; task_id: string; date: string; actual_minutes: number; difficulty?: number|null; note: string; status: Task['status'] }
export interface Version { parent_version_id?:string; id: string; number: number; created_at: string; reason: string; daily_minutes: number; end_date: string }
export interface PlanCoverage {
 start:string;end:string;first_scheduled:string|null;last_scheduled:string|null;
 months:{month:string;scheduled_days:number;missing_days:number;unknown_days:number;first_missing:string|null;last_missing:string|null}[];
}
export interface State {active_version_id?:string;plan_coverage?:PlanCoverage|null;learning_calendar?:{start:string;end:string;themes:{start:string;theme:string}[]};schedule_warnings?:{message:string}[];planning_windows?:(PlanningRange&{proposal_id:string;saved_at:string})[];learning_proposal?:LearningProposal;proposal_origin?:{session_id:string;proposal_id:string}; goal: Goal; tasks: Task[]; checkins: Checkin[]; versions: Version[]; revision: number; mode: 'demo' | 'llm'; today: string; planning_version?:number; stages?:PlanStage[]; allocations?:PlanAllocation[]; modules?:CurriculumModule[];course_catalog?:CourseCatalog;outline_ref?:{planning_scope?:PlanningScope;target_context?:TargetContext} }
export interface Draft { id: string; summary: string; daily_minutes: number; end_date: string; trace: string[]; changes: {before: Task | null; after: Task}[]; daily_totals?:{date:string;before:number;after:number;capacity:number}[] }
export interface FeedbackEvidence {id:string;title:string;detail:string;task_id?:string;difficulty?:number;actual_minutes?:number;source?:string}
export interface FeedbackAdjustment {
 date_policy?:string;
 phase_adjustment_available?:boolean;
 conflict_details?:{date:string;required:number;available:number;scope:string;contributors:{title:string;minutes:number}[]};
 phase_impact?:{shift_days:number;shifted_tasks:number;deadline_before:string;deadline_after:string;fixed_deadline?:string|null;warning:string;phases:{id:string;name:string;before:{start_date:string;end_date:string};after:{start_date:string;end_date:string};available_days_before:number;available_days_after:number;deadline_limited:boolean}[];daily_totals:{date:string;before:number;after:number}[]};
 restoration?:{version_id:string;number:number;created_at:string;retained_task_ids:string[];protected_completed_ids:string[];unavailable_tasks:{id:string;title:string;reason:string}[]};
 kind?:'feedback_adjustment';origin?:'manual'|'simulation'|'model';preview_hash?:string;can_apply?:boolean;stale?:boolean;blocking_reason?:string;
 learning_basis?:{progress:{completed_tasks:number;partial_tasks:number;pending_tasks:number;actual_minutes:number;unfinished_minutes:number;overdue_minutes:number;feedback_count:number;focus_rounds:number;focus_seconds:number};evidence:FeedbackEvidence[];changes:{task_id:string;title:string;reason:string;evidence:FeedbackEvidence[]}[]};
 date_changes?:{task_id:string;title:string;before:{date:string;minutes:number}[];after:{date:string;minutes:number}[]}[];
 task_differences?:{id:string;title:string;added:boolean;fields:{label:string;before:unknown;after:unknown}[]}[];before?:{daily_minutes:number;end_date:string;unfinished_minutes:number};
 workload?:import('./planningTypes').WorkloadReview;
}
