"""Read validated JSON tokens without treating an unterminated day as complete."""
import json
import time
from copy import deepcopy

from . import task_format


def checkpoint(op, cp, changed_weeks):
    """Update only the received weeks, under the same lease as the queue worker."""
    from . import db, storage
    from .learning_content import range_progress
    fields={'$.progress':range_progress(cp)};remove=[]
    if cp.get('ai_schedule'):
        for key in ('feedback','transport_stalls','day_batch','route_errors'):
            if cp.get(key) is not None:fields['$.checkpoint.'+key]=cp[key]
            else:remove.append('$.checkpoint.'+key)
    if cp.get('ai_schedule') and 'content_version' not in cp:fields['$.checkpoint']=cp
    else:fields['$.checkpoint.open_batch']=cp.get('open_batch',[])
    for i in changed_weeks:
        fields[f'$.checkpoint.rows."{i}"']=cp['rows'][str(i)]
    values=[v for key,obj in fields.items() for v in (key,storage.dumps(obj))]
    updates=','.join('?,json(?)' for _ in fields)
    payload=f"json_set(payload,{updates},'$.processing_seq',COALESCE(json_extract(payload,'$.processing_seq'),0)+1)"
    if remove:payload=f"json_remove({payload},{','.join('?' for _ in remove)})"
    with db.atomic() as con:
        cur=con.execute(f"""UPDATE operations SET payload={payload}
            WHERE id=? AND json_extract(payload,'$.status')='running'
            AND json_extract(payload,'$.owner')=? AND json_extract(payload,'$.lease_until')>=?""",
            (*values,*remove,op['id'],op['owner'],time.time()))
        if not cur.rowcount:raise RuntimeError('本轮生成已停止或已由其他工作进程接续')


class JsonStream:
    """Consume a cumulative native JSON response. Notify on opens and completed values."""
    def __init__(self, receive):
        self.receive = receive
        self.pos = 0
        self.stack = []
        self.done = False
        self.decoder = json.JSONDecoder()

    def feed(self, text):
        while self.pos < len(text) and not self.done:
            char = text[self.pos]
            if char.isspace():
                self.pos += 1
                continue
            frame = self.stack[-1] if self.stack else None
            state = frame['state'] if frame else 'value'
            if frame and char == frame['end'] and state in ('first', 'after'):
                self.pos += 1
                self.stack.pop()
                self.receive(frame['path'], frame['value'], True)
                if not self.stack:
                    self.done = True
                continue
            if state == 'after':
                if char != ',':
                    raise ValueError('任务 JSON 缺少逗号或结束符')
                self.pos += 1
                frame['state'] = 'next'
                continue
            if state == 'colon':
                if char != ':':
                    raise ValueError('任务 JSON 缺少冒号')
                self.pos += 1
                frame['state'] = 'value'
                continue
            if frame and frame['end'] == '}' and state in ('first','next'):
                if char != '"':
                    raise ValueError('任务 JSON 字段名无效')
                try:
                    key, stop = self.decoder.raw_decode(text,self.pos)
                except json.JSONDecodeError:
                    return
                if key in frame['value']:
                    raise ValueError('同一学习内容字段重复提交：'+key)
                frame.update(key=key, state='colon')
                self.pos = stop
                continue
            container = char in '{['
            if container:
                value = {} if char=='{' else []
                stop = self.pos+1
            else:
                try:
                    value, stop = self.decoder.raw_decode(text,self.pos)
                except json.JSONDecodeError:
                    return
                if type(value) in (int,float) and (stop==len(text) or text[stop] not in ',}] \r\n\t'):
                    return
            path = ()
            if frame:
                parent = frame['value']
                key = frame['key'] if isinstance(parent,dict) else len(parent)
                path = (*frame['path'],key)
                if isinstance(parent,list):
                    parent.append(value)
                else:
                    parent[key] = value
                frame['state'] = 'after'
            elif not isinstance(value,dict):
                raise ValueError('学习内容应为 JSON 对象')
            self.pos = stop
            if container:
                self.stack.append(dict(path=path,value=value,end='}' if char=='{' else ']',state='first'))
            self.receive(path,value,not container)


class BatchStream:
    def __init__(self, cp, targets, repairs, single, create, save=None, only_item=None):
        from .learning_content import week, slot
        self.cp, self.create, self.save = cp, create, save
        self.single = single
        self.weeks = {week(i):i for i in targets}
        self.days = {}
        self.patches = {}
        self.dirty = set()
        self.parser = JsonStream(self.receive)
        for i,missing in targets.items():
            row = cp['rows'][str(i)]
            for j in range(len(cp['calendar'][i])):
                key = slot(j)
                if key not in missing:
                    continue
                path = (week(i),'days',key)
                for _,a,errors in repairs.get((i,key),[]):
                    self.patches[(*path,a['ref'])] = (a,dict(errors),deepcopy(a.get('steps') or []))
                tail = key in row.get('unclosed',[])
                if only_item or repairs.get((i,key)) and not tail:
                    continue
                prefix = (*path,'remaining_tasks') if tail else path
                self.days[prefix] = dict(row=row,key=key,ref=f'W{i+1}D{j+1}.',offset=len(row['tasks'].get(key,[])) if tail else 0,
                                         tail=tail,items={},invalid=False)
        self.only_item = only_item

    def update_action(self, day, index, raw, steps_open):
        entries = day['row']['tasks'].setdefault(day['key'],[])
        n = day['offset']+index
        ref = day['ref']+str(n+1)
        if day['tail'] and raw.get('ref')!=ref or n>len(entries):
            return False
        prior = entries[n] if n<len(entries) else None
        item = self.create(raw,ref,item_id=prior['plan_item_id'] if prior else None,steps_open=steps_open)
        if item != prior:
            if prior is None:
                entries.append(item)
            else:
                entries[n] = item
            return True
        return False


    def patch_steps(self, action, field, prefix, tail, value):
        replacing = field == 'steps'
        offset = 0 if replacing else len(prefix)
        if len(tail)==1 and isinstance(tail[0],int):
            if replacing and tail[0]==0:
                action.update(steps=[],steps_open=True,replacement_open=True)
            parts=action.get('steps')
            if isinstance(parts,list) and len(parts)==offset+tail[0]:
                parts.append(deepcopy(value))
            return
        if tail or not isinstance(value,list):
            return
        # An earlier step can be repaired in the same response as an unfinished suffix.
        parts=action.get('steps')
        candidate=(parts[:offset] if isinstance(parts,list) else [])+value
        if replacing or action.get('replacement_open'):
            original=action.get('original',{})
            checked={**action,'steps':deepcopy(original.get('steps'))}
            changed=task_format.merge(checked,{'steps':candidate},{'steps':True})
            action['steps']=checked['steps']
            if changed:self.cp['feedback']=action['ref']+' 的补写改变了原文的日期或数量、资料或验收要求，请保留原值。'
            action.pop('replacement_open',None)
        else:
            action['steps']=candidate
        action.pop('steps_open',None)

    def receive(self,path,value,closed):
        if not path or path[0] not in self.weeks:
            return
        i = self.weeks[path[0]]
        row = self.cp['rows'][str(i)]
        if len(path)==2 and path[1]=='theme' and closed and not self.only_item and not row['theme']:
            from .learning_content import clean
            if theme:=clean(value,120):
                row['theme']=theme
                self.dirty.add(i)
        if len(path)<3 or path[1]!='days':
            return
        patch = self.patches.get(path[:4])
        if patch and len(path)>=5 and closed:
            a,errors,prefix = patch
            field = path[4]
            if field not in errors:
                return
            if field in ('steps','steps_tail'):
                self.patch_steps(a,field,prefix,path[5:],value)
            elif len(path)==5 and task_format.merge(a,{field:value},errors):
                self.cp['feedback']=a['ref']+' 的补写改变了原文的日期或数量、资料或验收要求，请保留原值。'
            a['content'],a['format_errors']=task_format.validate(a,errors)
            if a['content']:
                a.pop('original',None)
            self.dirty.add(i)
            return
        prefix = path[:4] if len(path)>=4 and path[3]=='remaining_tasks' else path[:3]
        day = self.days.get(prefix)
        if not day:
            return
        key = day['key']
        rest = path[len(prefix):]
        if not rest:
            if not isinstance(value,list):
                return
            opened = row.setdefault('unclosed',[])
            if not closed and key not in opened:
                opened.append(key)
                self.dirty.add(i)
            if closed and (value or day['tail']) and not day['invalid'] and key in opened:
                opened.remove(key)
                self.dirty.add(i)
            return
        idx = rest[0]
        if not isinstance(idx,int):
            return
        if self.single and day['offset']+idx>0:
            if not day['invalid'] and not day['tail']:
                row['tasks'].pop(key,None)
                if key in row.get('unclosed',[]):row['unclosed'].remove(key)
            day['invalid']=True
            self.cp['feedback']='原计划每个学习日一项，请把连续动作写入同一项的步骤。'
            self.dirty.add(i)
            return
        if day['invalid']:
            return
        if len(rest)==1 and not closed and isinstance(value,dict):
            day['items'][idx] = value
            return
        raw = day['items'].get(idx)
        if len(rest)==1 and closed:
            raw = value if isinstance(value,dict) else {'content':value}
            if day['tail'] and raw.get('ref')!=day['ref']+str(day['offset']+idx+1):
                day['invalid']=True
                self.cp['feedback']='续写任务编号不匹配，请从下一缺项编号继续。'
                self.dirty.add(i)
                return
        if raw is None or len(rest)>1 and rest[1] not in ('ref','subject','topic','steps','prerequisites'):
            return
        if rest[1:]==('steps',) and isinstance(value,list):
            day['steps_open']=not closed
        if self.update_action(day,idx,raw,bool(day.get('steps_open')) and len(rest)>1):
            self.dirty.add(i)

    async def delta(self,text):
        try:
            self.parser.feed(text)
        finally:
            if self.save and self.dirty:
                self.save(self.cp,self.dirty)
            self.dirty.clear()

    def finish(self,raw):
        if not self.parser.done:
            # Non-streaming compatible providers can return the complete tool result.
            JsonStream(self.receive).feed(json.dumps(raw,ensure_ascii=False))
