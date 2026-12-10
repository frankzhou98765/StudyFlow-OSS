export interface RouteMilestone {id:string;name:string;outcome:string;topics:string[];estimated_minutes:number|null;current_stage_ids:string[];start_date?:string;end_date?:string}
export interface PlanningScope {period_focus:string;period_acceptance:string;milestones:RouteMilestone[];remaining_work:string[];full_plan?:boolean}
export interface TargetContext {subject:string;outcome:string;baseline:string;exam_year?:number|null;enrollment_year?:number|null;exam_subjects?:string[];fixed_deadline?:string|null;fixed_deadline_label?:string}
import type { CourseCoverage } from './courseTypes';
export interface ContentQualityIssue {id:string;code:string;level:'error'|'review'|'info';title:string;detail:string;suggestion:string;location?:string;source_id?:string;source_title?:string;source_line?:number;quote?:string;node_ids?:string[];requirement_ids?:string[];stage_ids?:string[]}
export interface SemanticEvidence {kind:string;ref_id:string;field:string;start:number;end:number;quote:string;label:string;line:number}
export interface SemanticFinding {item_id?:string;id?:string;title?:string;status?:'covered'|'partial'|'missing'|'uncertain';kind?:'applicable'|'year_mismatch'|'scope_mismatch'|'conflict'|'uncertain';explanation:string;evidence:SemanticEvidence[];related:string[];comparison_field?:'exam_year'|'enrollment_year'|null}
export interface SemanticAssessment {status:'not_run'|'simulation'|'stale'|'invalid';origin:'simulation'|null;history_count:number;id?:string;created_at?:string;result:{complete:boolean;conclusion:string;coverage:SemanticFinding[];duplicates:SemanticFinding[];materials:SemanticFinding[];limitations:string[];counts:{covered:number;partial:number;missing:number;uncertain:number;unassessed:number;items:number}}|null}
export interface ContentQualityReport {semantic_assessment?:SemanticAssessment;version:number;method:'local_checks';semantic_review:'not_run';outline_id:string;content_hash?:string;session_revision:number;stats:{subjects:number;chapters:number;requirements:number;linked_requirements:number;sourced_requirements:number;source_items:number;matched_source_items:number};counts:{error:number;review:number;info:number};sources:{id:string;title:string;items:number;matched:number}[];issues:ContentQualityIssue[]}
export interface ScopePreview {
 changed_tasks?:{task_id:string;before:{title:string;description:string;minutes:number};after:{title:string;description:string;minutes:number}}[];
 workload_review?:WorkloadReview|null;
 content_quality?:ContentQualityReport|null;
 course_coverage?:CourseCoverage|null;
 session_id:string;session_revision:number;outline_id:string|null;calendar_revision:number;target:TargetContext;planning_scope:PlanningScope|null;
 period:{start_date:string;end_date:string;window_days:number;total_minutes:number;task_count:number;daily_budget:number;buffer_percent:number;global_daily_budget:number;available_minutes:number;shortage_minutes:number;unallocated_minutes:number;scheduled_days:number;first_task_date:string|null;last_task_date:string|null;can_schedule:boolean;blocking_reason?:string;requires_overload?:boolean;overloaded_days?:number;peak_daily_minutes?:number};
 route_estimate:{known_minutes:number;complete:boolean;unestimated_milestones:number};coverage:{name:string;in_route:boolean;in_period:boolean}[];warnings:string[];already_scheduled:boolean;
}
export interface WorkloadIssue {id:string;code:string;level:'error'|'review'|'info';title:string;detail:string;suggestion:string;task_ids:string[]}
export interface WorkloadSubject {id:string;name:string;minutes:number;task_count:number;scheduled_minutes:number;scheduled_days:number;first_date:string|null;last_date:string|null;longest_idle_days:number;dates:{date:string;minutes:number}[]}
export interface WorkloadGap {task_id:string;task_name:string;dependency_id:string;dependency_name:string;required_days:number;actual_days:number|null;status:'met'|'violated'|'unassessed';prerequisite_end:string|null;task_start:string|null}
export interface WorkloadReview {
 version:number;method:'local_calculation';source:'draft'|'published';as_of:string;status:'scheduled'|'unavailable';period:{start_date:string;end_date:string};
 workload:{total_minutes:number;remaining_minutes:number;completed_tasks:number;remaining_tasks:number;available_minutes:number;shortage_minutes:number;spare_minutes:number;scheduled_minutes:number;overdue_minutes:number;missing_minutes:number|null;excess_minutes:number|null;daily_budget:number;buffer_percent:number;peak_daily_minutes:number|null;over_capacity_days:number|null;over_budget_days:number|null};
 rhythm:{subjects:WorkloadSubject[];parallel_days:number;cross_subject_dependencies:number;review_tasks:number;review_minutes:number;declared_gaps:WorkloadGap[];gap_violations:number;unassessed_gaps:number};
 counts:{error:number;review:number;info:number};issues:WorkloadIssue[];
}
