"""Author actions against application-owned study dates and task numbers."""
import re
from collections import Counter
from datetime import date,timedelta

from . import availability, llm, model_usage, storage, study_subjects, task_format


INSTRUCTION = ('根据本批学习日、所属阶段、指定资料和可用时间编写任务。每项用“### 任务编号 简短章节名”开头，'
               '下面用短横线逐行写可执行的步骤。需要几步就写几步，一步能完成就写一步。')
CARD_INSTRUCTION = ('按给定阶段、教材和每天的科目编号编写学习卡。每项三行：'
                    '“### T编号 简短章名”、“当日任务：一句话写具体学习内容”、“完成标准：一句可核对的结果”。'
                    '章名只写教材中的章或节，如“链表”。保留用户指定的题量和资料，省去未要求的笔记、复习操作流程。')
CARD_LINE = re.compile(r'^(?:[-*]\s+)?(?:\*\*)?(当日任务|任务|完成标准|达标|标准)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(.+)$')
HEADER = re.compile(r'^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:任务(?:编号)?\s*[:：]?\s*)?[【\[]?\s*[TＴtｔ]\s*[-－]?\s*(\d+)(?=$|[\s:：、.．)）\]】*\-—])'
                    r'[\s:：、.．)）\]】*\-—]*(.*?)\s*$')
BULLET = re.compile(r'^(?:[-*+•－](?:\s+|(?=[\u3400-\u9fff]))|[①-⑳]\s*|\d+[、.)）](?!\d)\s*)')
DAY_HEADING = re.compile(
    r' {0,3}(?:(?:#{1,6}|[-*+])[ \t]+)?(?:\*\*[ \t]*)?\d{4}-\d{1,2}-\d{1,2}'
    r'(?:[ \t]*[（(][ \t]*\d+[ \t]*(?:m|min|分钟)[ \t]*[)）])?(?:[ \t]*\*\*)?[ \t]*', re.I)


def initialize(cp,*,cards=False,packet=None):
    from .learning_content import ready_day,slot,stage_at
    cp['task_format']='markdown'
    if cards:
        cp['short_cards']=True
        if packet and 'budget_known' not in cp:
            conditions=packet['conditions']
            cp['budget_known']=bool(conditions.get('daily_budget') or conditions.get('weekday_minutes') or
                                    packet.get('answers',{}).get('daily_budget'))
    counter=0
    subjects=[m['name'] for m in cp['base']['modules']]
    courses=study_subjects.owners(cp['base']['modules'])
    if cards and packet and not any(m.get('exam_subject') for m in cp['base']['modules']):
        groups=study_subjects.exam_courses({**packet,'goal':cp['base']['goal'].get('title','')+' '+str(packet.get('goal',''))})
        if groups:
            expanded=study_subjects.owners(study_subjects.modules(groups,[]))
            if len(courses)==1 or all(name in expanded or name in groups for name in courses):
                cp['course_owners']=courses=expanded
    course_start=date.fromisoformat(cp['base']['goal']['start_date'])
    excluded=set(cp.get('excluded',[]))
    schedule=cp.get('stage_schedule',cp['base']['stages'])
    last_stage=None;last_day=None;turns=Counter()
    for i,stamps in enumerate(cp['calendar']):
        row=cp['rows'][str(i)]
        finished={key for key in row['tasks'] if ready_day(row,key)}
        slots=row['slots']={}
        for j,stamp in enumerate(stamps):
            key=slot(j);stage=stage_at(cp,stamp)
            day=date.fromisoformat(stamp)
            if stage!=last_stage:
                offset=0;turns.clear()
                last_day=course_start+timedelta(days=schedule[stage]['start_day']-1)
                last_stage=stage
                active_modules={subjects[k] for k in cp['base']['stages'][stage]['modules']}
                phase_courses={s:p for s,p in courses.items() if s in active_modules or p in active_modules} or courses
                weights=cp['base']['stages'][stage].get('subject_weights',{})
                phase_courses={s:p for s,p in phase_courses.items() if weights.get(p,1)>0} or phase_courses
            # Preserved, already planned study dates still advance the phase's subject rotation.
            pattern=cp['route']['stages'][stage].get('study_pattern') or []
            between=last_day+timedelta(days=1)
            while between<day:
                if str(between) not in excluded and availability.is_study(cp['base']['goal'],str(between)):
                    if cards:study_subjects.daily_courses(phase_courses,pattern,offset,availability.daily(cp['base']['goal'],between),turns)
                    offset+=1
                between+=timedelta(days=1)
            last_day=day
            names=(study_subjects.daily_courses(phase_courses,pattern,offset,availability.daily(cp['base']['goal'],day),turns)
                   if cards else pattern[offset%len(pattern)] if pattern else subjects)
            if not names:names=subjects
            existing=row['tasks'].get(key)
            if isinstance(existing,list):
                retained=[a.get('subject') or names[k%len(names)] for k,a in enumerate(existing)]
                names=retained if key in finished else retained+list(names[len(existing):])
            slots[key]={}
            for k,name in enumerate(names):
                counter+=1;ref=f'T{counter}'
                slots[key][ref]=name
                if isinstance(existing,list) and k<len(existing):
                    action=existing[k]
                    action['wire_ref']=ref
                    action.pop('misses',None)
                    if cards and not action.get('content') and 'completion_standard' not in action:
                        task_format.normalize(action)
                        content,errors=task_format.validate(action)
                        if content:
                            action.update(content=content,format_errors={})
                            continue
                        parts=[p for p in action.get('steps') or [] if isinstance(p,str) and task_format.step(p) and not task_format.PREREQUISITE.match(p) and not DAY_HEADING.fullmatch(p)]
                        action.update(daily_task=' '.join(parts) if set(errors)<= {'topic'} else '',completion_standard='')
                        action['format_errors']=task_format.validate(action)[1]
            offset+=1
        if not row['theme']:
            stage=stage_at(cp,stamps[0] if stamps else str(date.fromisoformat(cp['window']['start'])+timedelta(weeks=i)))
            row['theme']=cp['route']['stages'][stage]['name']
        row.pop('unclosed',None)
    density=counter/max(1,sum(map(len,cp['calendar'])))
    cp['day_batch']=max(1,min(12,int(24/max(1,density))))


def available(row,key):
    entries=row['tasks'].get(key) or []
    return isinstance(entries,list) and (len(entries)<len(row['slots'][key]) or
        any(not a['content'] and a.get('misses',0)<2 for a in entries))


def retry(cp,item_id=None):
    if cp.get('ai_schedule'):
        from . import planning_schedule
        return planning_schedule.retry(cp,item_id)
    for row in cp.get('rows',{}).values():
        for entries in row['tasks'].values():
            for a in entries if isinstance(entries,list) else ():
                if item_id is None or a['plan_item_id']==item_id:a.pop('misses',None)


def progress(a):
    if 'completion_standard' in a:
        return tuple(bool(a.get(k)) for k in ('topic','daily_task','completion_standard'))
    return (bool(task_format.title(a.get('topic'))),sum(bool(task_format.step(s)) for s in a.get('steps') or []),
            bool(a.get('content')))


def material_excerpts(materials,subjects,all_subjects,limit):
    sources={}
    for m in materials:
        title=m.get('source_title') or m['title']
        owners={s for s in all_subjects if s and s in title}
        if owners and subjects.isdisjoint(owners):continue
        key=m.get('source_id') or title
        source=sources.setdefault(key,dict(title=title,edition=m.get('edition',''),matched=[],first=''))
        lines=[line.strip() for line in m.get('content','').splitlines() if line.strip()]
        if not source['first']:source['first']='\n'.join(lines)[:limit]
        if sum(map(len,source['matched']))<limit:
            source['matched'].extend(line[:limit] for line in lines if any(s in line for s in subjects))
    return [dict(title=s['title'],edition=s['edition'],excerpt=('\n'.join(s['matched']) or s['first'])[:limit]) for s in sources.values()]


class Batch:
    def __init__(self,cp,items,save):
        self.cp,self.items,self.save=cp,items,save
        self.pos=0
        self.active=None
        self.seen=set()
        self.dirty=set()
        self.fragment=''
        self.code=None
        self.wrapper=False
        self.last_step=None

    def validate(self):
        if self.active:
            i,a,_=self.items[self.active]
            a['content'],a['format_errors']=task_format.validate(a)
            self.dirty.add(i)

    def close(self):
        if self.active:
            _,a,_=self.items[self.active]
            if self.tail and not a.get('fragment'):a.pop('steps_open',None)
            self.validate()
            if a['content']:a.pop('fragment',None)
            self.active=None

    def line(self,raw):
        line=raw.strip()
        if self.code is not None:
            _,a,_=self.items[self.active]
            self.code.append(raw)
            a['fragment']='\n'.join(self.code)
            if line=='```':
                a['steps'].append(a.pop('fragment'))
                self.last_step=len(a['steps'])-1
                self.code=None
            self.validate()
            return
        if line.startswith('```'):
            if not self.active:self.wrapper=True
            elif self.wrapper and line=='```' and raw==line:
                self.close();self.wrapper=False
            elif self.tail and self.last_step is not None:
                _,a,_=self.items[self.active]
                self.code=[a['steps'].pop(),raw]
                a['fragment']='\n'.join(self.code)
                self.last_step=None
                self.validate()
            return
        if not line:return
        header=HEADER.fullmatch(re.sub(r'^(#{1,6}\s+)(?=\d+[\s:：])',r'\1T',line))
        if header:
            self.close()
            ref='T'+str(int(header[1]))
            if ref not in self.items or ref in self.seen:return
            self.seen.add(ref);self.active=ref
            self.last_step=None
            _,a,errors=self.items[ref]
            self.fields=[k for k in errors if re.fullmatch(r'step_\d+',k)]
            self.tail=bool({'steps','steps_tail'} & errors.keys())
            self.prefix=list(a['steps']) if 'steps_tail' in errors and isinstance(a.get('steps'),list) else []
            heading=header[2]
            if heading.endswith('**') and '**' in line[:-2]:heading=heading.removesuffix('**').removeprefix('**').strip()
            if 'topic' in errors and (topic:=task_format.title(heading)):a['topic']=topic
            if self.tail:a['steps_open']=True
            self.validate()
        elif line.startswith('#') or DAY_HEADING.fullmatch(raw):
            self.close()
        elif self.active:
            _,a,errors=self.items[self.active]
            if task_format.PREREQUISITE.match(line):return
            if raw!=raw.lstrip() and not BULLET.match(line) and self.last_step is not None:
                a['steps'][self.last_step]+='\n'+raw.rstrip()
                self.validate()
                return
            # A missing marker or a redundant list number is locally unambiguous inside a numbered task.
            body=BULLET.sub('',line,count=1).strip()
            body=BULLET.sub('',body,count=1).strip()
            if not body:return
            if self.fields:
                if any(body==s and f'step_{n}' not in errors for n,s in enumerate(a['steps'],1)):return
                field=self.fields.pop(0)
                task_format.merge(a,{field:body},{field:errors[field]})
            elif self.tail:
                if not isinstance(a.get('steps'),list):a['steps']=[]
                if self.prefix and body==self.prefix[0]:
                    self.prefix.pop(0)
                    return
                self.prefix.clear()
                fragment=a.get('fragment','')
                if fragment and not task_format.anchors(fragment)<=task_format.anchors(body):
                    self.cp['feedback']=self.active+' 的续写缺少原步骤的题量、资料或验收要求。'
                    self.active=None
                    return
                a.pop('fragment',None)
                a['steps'].append(body)
                self.last_step=len(a['steps'])-1
            self.validate()

    def flush(self):
        if self.save and self.dirty:self.save(self.cp,self.dirty)
        self.dirty.clear()

    async def delta(self,text):
        while (end:=text.find('\n',self.pos))>=0:
            self.line(text[self.pos:end].rstrip('\r'))
            self.pos=end+1
        self.fragment=text[self.pos:]
        self.flush()

    def interrupted(self):
        if self.active and self.tail and self.fragment.strip():
            i,a,_=self.items[self.active]
            # Only newline-terminated actions are accepted on an abnormal finish.
            if self.code is not None:
                a['fragment']='\n'.join([*self.code,self.fragment]);self.dirty.add(i)
            elif self.fragment.rstrip().endswith('**') and DAY_HEADING.fullmatch(self.fragment.rstrip('\r')):
                self.close()
            elif not self.fragment.strip().startswith('#') and not HEADER.fullmatch(self.fragment.strip()):
                a['fragment']=BULLET.sub('',self.fragment.strip(),count=1)
                self.dirty.add(i)
        self.flush()

    async def finish(self,text):
        await self.delta(text)
        if self.fragment:self.line(self.fragment)
        self.close();self.flush()


class CardBatch(Batch):
    """Commit each complete field independently; an interrupted line stays missing."""
    def line(self,raw):
        line=raw.strip()
        header=HEADER.fullmatch(line)
        if header:
            ref='T'+str(int(header[1]))
            self.active=ref if ref in self.items else None
            if not self.active:return
            _,a,errors=self.items[ref]
            heading=re.sub(r'^第\s*[0-9一二三四五六七八九十百零〇两]+\s*[章节]\s*[：:、]?\s*','',header[2].strip('* '))
            topic=task_format.title(heading) if not DAY_HEADING.fullmatch(heading) else ''
            if 'topic' in errors and not task_format.title(a.get('topic')) and topic:
                a['topic']=topic
                self.validate()
            return
        if line.startswith('#') or DAY_HEADING.fullmatch(line) or line.startswith('```'):
            self.close()
        if not self.active or not (match:=CARD_LINE.fullmatch(line)):return
        _,a,errors=self.items[self.active]
        field='daily_task' if match[1] in ('当日任务','任务') else 'completion_standard'
        value=task_format.step(match[2])
        if field in errors and not task_format.step(a.get(field)) and value and not task_format.PREREQUISITE.match(value):
            a[field]=value
            self.validate()

    def close(self):
        self.active=None

    def interrupted(self):
        self.flush()


def context(cp,packet,subjects,stages,first):
    from .learning_content import slot
    latest={};feedback={}
    for prior in cp['prior']:
        if prior['date']<first:
            subject=prior.get('subject','')
            if subject in subjects or not subject:
                summary={k:prior[k] for k in ('date','ref','status','accumulated_minutes','feedback') if k in prior}
                summary['topic']=prior.get('topic') or prior['task'][:60]
                latest[subject]=summary
                if prior.get('feedback'):feedback[subject]=summary
    for i,stamps in enumerate(cp['calendar']):
        row=cp['rows'][str(i)]
        for j,stamp in enumerate(stamps):
            if stamp>=first:break
            entries=row['tasks'].get(slot(j))
            if isinstance(entries,str):entries=cp.get('draft_days',{}).get(stamp,[])
            for a in entries or []:
                if a.get('content') and a.get('subject') in subjects:
                    latest[a['subject']]=dict(ref=a.get('wire_ref') or a.get('ref') or a['plan_item_id'],
                                              date=stamp,topic=a.get('topic') or a['content'][:60])
    data=dict(stages={i:{k:cp['route']['stages'][i][k] for k in ('name','focus')} for i in sorted(stages)})
    if packet.get('goal'):data['goal']=packet['goal']
    if latest:data['progress']=latest
    notes=[note for subject,note in feedback.items() if latest.get(subject)!=note]
    if notes:data['recent_feedback']=notes
    conditions=packet['conditions']
    guides=conditions.get('subject_materials') or {}
    courses=cp.get('course_owners') or study_subjects.owners(cp['base']['modules'])
    parents={courses.get(s,s) for s in subjects}
    material={k:v for k,v in guides.items() if k in parents or study_subjects.ALIASES.get(k,k) in parents or any(k in s or s in k for s in subjects)}
    if material:data['teachers']=material
    excerpt=material_excerpts(packet.get('materials',[]),subjects|parents,set(courses)|set(courses.values()),1200)
    if excerpt:data['materials']=excerpt
    if packet.get('details'):data['preferences']=packet['details']
    constraints=[s.strip() for s in re.split('[。；;\n]',packet['request']) if re.search(r'\d+\s*(?:道|题|篇)|必须|每次|固定训练|重复训练|不使用|只用|用.+(?:书|教材)|验收',s)]
    if constraints:data['requirements']=constraints
    if cp.get('replay'):data['correction']='本周按阶段目标推进，避免照抄前一周的实际行动。'
    return data


async def fill(cp,packet,item_id=None,*,save=None):
    from .learning_content import check_repeated_weeks,new_action,pending_actions,requested,slot,stage_at
    targets=requested(cp,available=True)
    if item_id:
        i,key,*_=next(pending_actions(cp,item_id));targets={i:[key]}
    if not targets:return
    cp['open_batch']=list(targets)
    items={};days=[];gaps={};subjects=set();stages=set()
    cards=cp.get('short_cards')
    for i,keys in targets.items():
        row=cp['rows'][str(i)]
        for j,stamp in enumerate(cp['calendar'][i]):
            key=slot(j)
            if key not in keys:continue
            entries=row['tasks'].setdefault(key,[])
            indexed={a.get('wire_ref') or a['ref']:a for a in entries}
            task_ids={};minute_hints={}
            slots=row['slots'][key]
            si=stage_at(cp,stamp)
            minutes=availability.daily(cp['base']['goal'],stamp) if not cards or cp.get('budget_known',True) else 0
            budgets=study_subjects.allocate(list(slots.values()),cp.get('course_owners') or study_subjects.owners(cp['base']['modules']),minutes,
                                            cp['base']['stages'][si].get('subject_weights',{})) if cards else []
            for k,(ref,subject) in enumerate(slots.items()):
                a=indexed.get(ref)
                if a is None:
                    if item_id:continue
                    a=new_action(dict(subject=subject,**({'completion_standard':''} if cards else {'steps':[]})),ref)
                    entries.append(a)
                if a['content'] or a.get('misses',0)>=2 and not item_id or item_id and a['plan_item_id']!=item_id:continue
                errors=task_format.validate(a)[1]
                items[ref]=(i,a,errors);task_ids[ref]=subject;subjects.add(subject)
                if cards:
                    minute_hints[ref]=budgets[k]
                    if len(errors)<3:
                        gaps[ref]=dict(fields=list(errors),**{f:a[f] for f in ('topic','daily_task','completion_standard') if a.get(f) and f not in errors})
                elif a.get('topic') or a.get('steps') or a.get('fragment'):
                    gap=dict(fields=list(errors))
                    if topic:=task_format.title(a.get('topic')):gap['topic']=topic
                    if 'steps_tail' in errors:gap['from_step']=len(a.get('steps') or [])+1
                    if a.get('steps') and isinstance(a['steps'],list):
                        gap['last_step']=next((s[:100] for s in reversed(a['steps']) if task_format.step(s)),'')
                    if a.get('fragment'):gap['fragment']=a['fragment']
                    gaps[ref]=gap
            if task_ids:
                stages.add(si)
                days.append(dict(date=stamp,minutes=minutes,stage=si,tasks=task_ids,**({'task_minutes':minute_hints} if cards else {})))
    if not items:return
    if save:save(cp,targets)
    data=context(cp,packet,subjects,stages,days[0]['date'])
    data['days']=days
    instruction=CARD_INSTRUCTION if cards else INSTRUCTION
    if gaps:
        data['gaps']=gaps
        instruction+=(' 对 gaps 中的编号，只写任务编号头和缺的字段。topic 是章名，daily_task 是当日任务，completion_standard 是完成标准。'
                      if cards else ' 补写只填缺项：topic 只给标题，step_N 只补指定步骤，steps_tail 从 from_step 继续；已有步骤完整时只回任务头。')
    before={ref:progress(a) for ref,(_,a,_) in items.items()}
    batch=(CardBatch if cards else Batch)(cp,items,save)
    cp.pop('feedback',None)
    try:
        with model_usage.context(reasoning_task='daily_arrangement'):
            reply,metrics=await llm.stream_chat([dict(role='system',content=instruction),dict(role='user',content=storage.dumps(data))],
                                                [],batch.delta,max_tokens=4800)
        await batch.finish(reply.get('content') or '')
        cp.pop('transport_stalls',None)
        if (used:=metrics.get('usage',{}).get('completion_tokens')) and not gaps:
            cp['day_batch']=max(1,min(28,int(len(days)*3800/used)))
    except BaseException:
        batch.interrupted()
        cp['transport_stalls']=cp.get('transport_stalls',0)+1 if all(progress(a)==before[ref] for ref,(_,a,_) in items.items()) else 0
        raise
    finally:
        for ref,(_,a,_) in items.items():
            if a['content'] or progress(a)!=before[ref]:a.pop('misses',None)
            else:a['misses']=a.get('misses',0)+1
        if save:save(cp,targets)
    missing=[ref+' '+ '、'.join(a['format_errors']) for ref,(_,a,_) in items.items() if not a['content']]
    if missing:cp.setdefault('feedback','待补 '+ '，'.join(missing))
    else:cp['open_batch']=[]
    check_repeated_weeks(cp,targets,packet)
