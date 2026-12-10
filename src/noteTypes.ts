export interface NoteSource {source_id:string;quote:string;page:number|null;offset?:number;second?:number}
export interface NotePassage {text:string;refs:number[]}
export interface NoteFields {title:string;body:string;goal_id:string|null;task_id:string|null;sources:NoteSource[];question?:string;in_review?:boolean;supplement?:string;passages?:NotePassage[]}
export interface LearningNote extends NoteFields {id:string;set_id:string;revision:number;archived:boolean;created_at:string;updated_at:string;excerpt:string;version_count:number;citations:(NoteSource&{title:string;url:string;start:number|null;end:number|null})[]}
export interface NoteList {items:LearningNote[];total:number;next_offset:number|null;counts:{active:number;archived:number;review:number}}
export interface NoteSuggestion {title:string;steps:{text:string;refs:number[]}[];question:string;sources:NoteSource[];demo:boolean}
export interface TextPosition {start:number;end:number}
export interface NoteMaterial {source:import('./workspaceApi').ResearchSource;content:string;cues:(TextPosition&{second:number})[];messages:(TextPosition&{message:number})[]}
