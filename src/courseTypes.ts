export interface CourseMaterial {kind?:'book'|'syllabus'|'notes';title:string;edition:string;url:string;content:string}
export interface CourseNode {id:string;parent_id?:string|null;kind:'subject'|'branch'|'book'|'chapter';name:string;outcome?:string;source_id?:string|null;edition?:string}
export interface CourseCatalog {planning_method?:'model';design?:{approach?:string;assumptions?:string[];material_notes?:string[]};nodes:CourseNode[];sources:(CourseMaterial&{id:string})[];requirements:{id:string;node_id:string;title:string;source_id?:string|null;quote:string}[]}
export interface CourseCoverage {chapters:number;scheduled_chapters:number;requirements:number;linked_requirements:number;sourced_requirements:number;sources:number;officially_verified:false}
