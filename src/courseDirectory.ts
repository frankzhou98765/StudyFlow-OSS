import type { CourseNode, CourseCatalog } from './courseTypes';
import type { State, Task } from './types';

/** Legacy grouping is a read model: never infer book editions or new task facts. */
export function courseDirectory(state:Pick<State,'goal'|'tasks'|'stages'|'modules'|'course_catalog'>&Partial<Pick<State,'allocations'|'learning_proposal'>>){
 const catalog:CourseCatalog=state.course_catalog||{nodes:[],sources:[],requirements:[]};
 const nodes:CourseNode[]=catalog.nodes.length?catalog.nodes:[];
 const chapterTasks=new Map<string,Task[]>();
 if(state.course_catalog){
  const ids=new Set(nodes.map(n=>n.id));
  for(const task of state.tasks){const id=task.course_node_id;if(id&&ids.has(id)){const items=chapterTasks.get(id)||[];items.push(task);chapterTasks.set(id,items);}}
 }
 else if(state.learning_proposal){
  for(const [index,module] of (state.modules||[]).entries()){
   nodes.push({id:module.id,kind:'subject',name:module.name});
   for(const [si,stage] of (state.stages||[]).entries()){
    if(!state.learning_proposal.stages[si]?.modules.includes(index))continue;
    const id='proposal:'+module.id+':'+stage.id;
    nodes.push({id,parent_id:module.id,kind:'chapter',name:stage.name,outcome:stage.outcome});
    chapterTasks.set(id,state.tasks.filter(t=>t.module_id===module.id&&t.phase_id===stage.id));
   }
  }
 }
 else{
  const roots=state.modules?.length?state.modules.map(m=>({id:m.id,name:m.name})): [{id:'legacy-subject',name:state.goal.subject}];
  for(const root of roots){
   nodes.push({id:root.id,kind:'subject',name:root.name});
   for(const stage of (state.stages||[]).filter(s=>roots.length===1||s.module_id===root.id)){
    const id='legacy:'+stage.id;nodes.push({id,parent_id:root.id,kind:'chapter',name:stage.name,outcome:stage.outcome});
    chapterTasks.set(id,state.tasks.filter(t=>t.phase_id===stage.id||!t.phase_id&&t.phase===(state.stages||[]).indexOf(stage)+1));
   }
  }
 }
 const children=new Map<string,CourseNode[]>();
 for(const n of nodes){const key=n.parent_id||'',items=children.get(key)||[];items.push(n);children.set(key,items);}
 const requirements=new Map<string,CourseCatalog['requirements']>();
 for(const item of catalog.requirements){const items=requirements.get(item.node_id)||[];items.push(item);requirements.set(item.node_id,items);}
 const sources=new Map(catalog.sources.map(s=>[s.id,s]));
 const datesByTask=new Map<string,string[]>(),dateSets=new Map<string,Set<string>>();
 for(const a of state.allocations||[]){const dates=dateSets.get(a.task_id)||new Set<string>();dates.add(a.date);dateSets.set(a.task_id,dates);}
 for(const [id,dates] of dateSets)datesByTask.set(id,[...dates].sort());
 const allTasks=new Map<string,Task[]>();
 const collect=(n:CourseNode):Task[]=>{
  const items=[...(chapterTasks.get(n.id)||[]),...(children.get(n.id)||[]).flatMap(collect)];allTasks.set(n.id,items);return items;
 };
 const rank=(name:string)=>name.includes('数学')?0:name.includes('英语')?1:name.includes('政治')?2:name.includes('408')?3:4;
 const roots=(children.get('')||[]).sort((a,b)=>rank(a.name)-rank(b.name));roots.forEach(collect);
 const known=new Set([...chapterTasks.values()].flat().map(t=>t.id));
 const searchText=new Map(nodes.map(n=>[n.id,[n.name,n.outcome,...(chapterTasks.get(n.id)||[]).map(t=>t.title+' '+t.description),...(requirements.get(n.id)||[]).map(r=>r.title)].join(' ').toLowerCase()]));
 return {catalog,nodes,roots,children,allTasks,requirements,sources,datesByTask,searchText,unassigned:state.tasks.filter(t=>!known.has(t.id)),legacy:!state.course_catalog};
}

export function courseSubjectName(name:string){return name.includes('408')?'408':name;}

export function matchesCourseNode(node:CourseNode,tree:ReturnType<typeof courseDirectory>,query:string):boolean{
 return matchingCourseNodes(tree,query).has(node.id);
}

/** Search once per change, propagating matching descendants to their ancestors. */
export function matchingCourseNodes(tree:ReturnType<typeof courseDirectory>,query:string):Set<string>{
 const text=query.trim().toLowerCase(),matches=new Set<string>(),parents=new Map(tree.nodes.map(n=>[n.id,n.parent_id]));
 for(const node of tree.nodes)if(!text||tree.searchText.get(node.id)?.includes(text)){
  let id:string|null|undefined=node.id;
  while(id&&!matches.has(id)){matches.add(id);id=parents.get(id);}
 }
 return matches;
}
