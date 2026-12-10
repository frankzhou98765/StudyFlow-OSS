export interface TaskStep {content:string;minutes?:number}
export interface TaskText {completion_standard?:string;daily_task?:string;exam_subject?:string;subject?:string;minutes?:number;title:string;description?:string;description_preview?:string;learning_topic?:string;proposal_block?:boolean;manual_task?:boolean;steps?:{content:string;minutes?:number|null}[]}
const numbers='①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳';
const pairs:Record<string,string>={'(':')','[':']','{':'}','（':'）','【':'】'};
const quotes:Record<string,string>={'"':'"',"'":"'",'“':'”','‘':'’','「':'」','『':'』'};
const duration=/^[ \t]*(\d+(?:\.\d+)?)[ \t]*分钟[ \t]*[:：][ \t]?/;
const dayHeading=/^ {0,3}(?:(?:#{1,6}|[-*+])[ \t]+)?(?:\*\*[ \t]*)?\d{4}-\d{1,2}-\d{1,2}(?:[ \t]*[（(][ \t]*\d+[ \t]*(?:m|min|分钟)[ \t]*[)）])?(?:[ \t]*\*\*)?$/i;

const prerequisite=/^(?:(?:[-*+]\s+)|[①-⑳]|\d+[、.)）]\s*)?(?:\*\*)?(?:前置(?:任务)?|先修任务)\s*[:：]?\s*(?:\*\*)?[【\[]?\s*(?:[TＴ]\s*[-－]?\s*\d+|W\d+D\d+(?:\.\d+)?)(?=[^a-z0-9]|$)/i;

export function subjectLabel(parent?:string,subject?:string){
  return [...new Set([parent,subject].filter(Boolean))].join(' · ');
}

function markers(text:string){
  const found:{at:number;number:number}[]=[],brackets:string[]=[],separators:number[]=[];
  let i=0,quote='',ticks=0,fence='',lineStart=true,uncertain=false;
  while(i<text.length){
    if(lineStart&&!quote&&!ticks){
      const end=text.indexOf('\n',i),line=text.slice(i,end<0?text.length:end);
      const match=/^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
      if(fence||match){
        if(fence){if(match&&match[1][0]===fence[0]&&match[1].length>=fence.length&&!match[2].trim())fence='';}
        else fence=match![1];
        i=end<0?text.length:end+1;lineStart=true;continue;
      }
      // Indented code is not another top-level instruction.
      if(/^(?: {4}|\t)/.test(line)){i=end<0?text.length:end+1;lineStart=true;continue;}
    }
    const c=text[i];lineStart=c==='\n';
    if(c==='\\'){i+=2;continue;}
    if(quote){if(text.startsWith(quote,i)){i+=quote.length;quote='';}else i++;continue;}
    if(c==='`'){
      const count=/^`+/.exec(text.slice(i))![0].length;
      if(!ticks)ticks=count;else if(count===ticks)ticks=0;
      i+=count;continue;
    }
    if(ticks){i++;continue;}
    if(quotes[c]){
      if(c!=="'"||!/[\p{L}\p{N}]/u.test(text[i-1]||'')||!/[\p{L}\p{N}]/u.test(text[i+1]||''))
        quote=(c==='"'||c==="'")&&text.startsWith(c.repeat(3),i)?c.repeat(3):quotes[c];
      i+=quote.length===3?3:1;continue;
    }
    if(pairs[c]){brackets.push(pairs[c]);i++;continue;}
    if(')]}）】'.includes(c)){if(brackets.pop()!==c)uncertain=true;i++;continue;}
    if(c==='；'&&!brackets.length)separators.push(i);
    const number=numbers.indexOf(c)+1;
    if(number&&!brackets.length){
      const reference=text.slice(0,i).trimEnd().endsWith('第');
      if(!reference){
        if(i===0||/[\s。！？；:：.!?;]/.test(text[i-1])||duration.test(text.slice(i+1)))found.push({at:i,number});
        else uncertain=true;
      }
    }
    i++;
  }
  return {found,separators,reliable:!uncertain&&!quote&&!ticks&&!fence&&!brackets.length};
}

function shortTitle(value:string){
  return value.trim().replace(/[（(]\s*\d+(?:\.\d+)?\s*分钟\s*[）)]\s*$/,'').replace(/[:：]\s*$/,'');
}

function legacyChapter(task:TaskText,original:string){
  if(!task.proposal_block||task.manual_task)return null;
  return /^第[ \t]*[0-9一二三四五六七八九十百零〇两]+[ \t]*章[ \t]*([^：:；\r\n]{1,60})[:：]/.exec(original);
}

function visibleSteps(task:TaskText,steps:TaskStep[]){
  if(!task.proposal_block||task.manual_task)return steps;
  return steps.filter(step=>!dayHeading.test(step.content.trimEnd())&&!prerequisite.test(step.content.trim()));
}

export function taskTitle(task:TaskText){
  if(task.completion_standard&&task.title.trim())return task.title.trim();
  const original=task.description||task.description_preview||task.title;
  const title=shortTitle(task.title).split('\n')[0],chapter=legacyChapter(task,original)?.[1].trim();
  if(chapter&&original.startsWith(task.title))return chapter;
  const {found}=markers(original);
  const prefix=found.length?shortTitle(original.slice(0,found[0].at)):'';
  const generated=task.proposal_block&&task.learning_topic===task.title;
  return prefix&&prefix.length<=100&&!prefix.includes('\n')&&(!title||title.length>100||[...numbers].some(n=>title.includes(n))||task.title===original||generated)?prefix:title||original.split('\n')[0];
}

/** Display only: never alter a task, its estimates or its schedule. */
export function taskPresentation(task:TaskText){
  const body=task.daily_task||task.description||task.title;
  const original=task.proposal_block&&!task.manual_task?body.split('\n').filter(line=>!prerequisite.test(line.trim())).join('\n'):body;
  const title=taskTitle(task);
  if(Array.isArray(task.steps)&&task.steps.length&&task.steps.every(s=>s&&typeof s.content==='string'&&s.content.trim())){
    const steps=task.steps.map(s=>({content:s.content,
      ...(typeof s.minutes==='number'&&Number.isFinite(s.minutes)&&s.minutes>0?{minutes:s.minutes}:{})}));
    return {title,original,steps:visibleSteps(task,steps)};
  }
  const {found,separators,reliable}=markers(original),prefix=found.length?original.slice(0,found[0].at).trim():'';
  const chapter=legacyChapter(task,original);
  if(reliable&&chapter&&!found.length&&separators.length){
    const ends=[...separators,original.length];
    const steps=ends.map((end,index)=>({content:original.slice(index?ends[index-1]+1:chapter[0].length,end).trim()}));
    if(steps.every(step=>step.content))return {title,original,steps:visibleSteps(task,steps)};
  }
  const heading=shortTitle(prefix);
  if(!reliable||!found.length||!found.every((m,index)=>m.number===index+1)||heading.length>100||heading.includes('\n'))
    return {title:title||original.split('\n')[0],original,steps:null};
  const steps=found.map((marker,index)=>{
    const start=marker.at+1,end=found[index+1]?.at??original.length,header=duration.exec(original.slice(start,end));
    return {content:original.slice(start+(header?.[0].length||0),end),...(header&&Number(header[1])>0?{minutes:Number(header[1])}:{})};
  });
  return {title,original,steps:steps.every(s=>s.content.trim())?visibleSteps(task,steps):null};
}

export function taskHasDetails(task:TaskText,p=taskPresentation(task)){
  if(p.steps)return p.steps.length>0;
  const body=(task.description||task.description_preview)?.trim();
  return !!body&&(body!==task.title.trim()||!task.manual_task&&(body.includes('\n')||body.includes('①')||!!legacyChapter(task,body)));
}
