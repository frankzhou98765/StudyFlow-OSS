"""Offline OpenAI-compatible responder for the chat/plan acceptance journeys (no product templates)."""
from copy import deepcopy
from datetime import date,timedelta
import json,re
from uuid import uuid4
import httpx

REQUEST='我有 24 周学 C++，只在周末学，最后想做一个文件搜索工具。请写出每个学习日做什么。'
CURRICULUM=[
 ('跑通程序','编译并运行输出一行文字的小程序。','改动输出、制造一个语法错误，再看懂编译器指出的位置。'),
 ('输入与类型','读入一个文件名字符串，再把它输出。','比较两个文件名，输出它们是否相同。'),
 ('循环','遍历一组字符串并逐项打印。','跳过空名字，统计实际输出了几项。'),
 ('函数','把名字比较提取成一个函数。','给比较函数准备相同和不同名字两组用例。'),
 ('容器','用向量保存从输入读入的名字。','排序名字，核对空容器和重复项。'),
 ('路径','用路径对象分别取得目录和文件名。','拼接含空格的路径并显示结果。'),
 ('目录遍历','列出目录内的文件。','给上一次的程序加扩展名筛选。'),
 ('递归','枚举测试目录中的子目录。','递归输出文件，核对嵌套样例中的总数。'),
 ('错误处理','给不存在的路径返回可读错误。','模拟无权限的目录，跳过后继续显示其他结果。'),
 ('命令行','从命令行读取搜索目录。','检查缺少参数时的用法提示。'),
 ('名称过滤','按完整名称匹配文件。','添加忽略大小写的选项，用两组名字比较。'),
 ('组合搜索','把目录遍历和关键字匹配接起来，打印命中的路径。','加入扩展名条件，用同名不同后缀的文件验证两个条件同时生效。'),
 ('输出排序','按文件名排列命中结果。','处理相同文件名，改按完整路径稳定排序。'),
 ('大小条件','读取常规文件的大小。','增加最小字节数条件，验证等于边界时是否保留。'),
 ('时间条件','读取修改时间并显示。','筛选测试目录中修改时间晚于阈值的文件。'),
 ('符号链接','为链接设定是否跟随的开关。','对循环链接建立受限测试，确保遍历能停止。'),
 ('封装','把遍历与过滤拆成独立函数。','用固定输入测试过滤函数，不访问真实磁盘。'),
 ('回归用例','创建带子目录、空目录和重名文件的测试树。','将预期命中路径写成自动断言。'),
 ('输出文件','将匹配路径输出到文本文件。','测试包含空格和中文的文件名是否保真。'),
 ('性能观察','记下大目录遍历的时间与文件数量。','比较开启筛选前后的输出，用同一测试树复测。'),
 ('命令说明','写出安装、用法和两个命令示例。','请按说明在干净目录试运行并补缺失步骤。'),
 ('异常回归','逐一运行坏路径、权限不足和空结果用例。','统一错误消息和退出码，再运行自动测试。'),
 ('发布准备','从干净检出构建可执行程序。','用测试树核对打包程序与开发版本输出一致。'),
 ('交付文件搜索工具','在全新目录用发布的工具组合名称和扩展名搜索，核对命中清单。','从说明独立复现安装、搜索和异常处理，整理示例输出随工具交付。')]

class Model:
    def __init__(self,*,card=False,level='day',scope=None,copy_week=False,omit_day=False,fail_week=None,fixed=False):
        self.calls=[];self.card=card;self.level=level;self.scope=scope;self.copy=copy_week;self.omit=omit_day;self.fail=fail_week;self.fixed=fixed;self.failures_left=2
    async def __call__(self,messages,tools,on_delta,**options):
        self.calls.append(deepcopy((messages,tools)))
        names=[t['function']['name'] for t in tools or []]
        def call(name,args):
            return dict(role='assistant',content=None,tool_calls=[dict(id=uuid4().hex,type='function',function=dict(name=name,arguments=json.dumps(args,ensure_ascii=False)))])
        if names==['submit_learning_content'] and 'start_date' in tools[0]['function']['parameters'].get('properties',{}):
            from backend.planner import today
            packet=json.loads(messages[-1]['content']);confirmed=packet.get('confirmed_dates',{})
            self.start=date.fromisoformat(confirmed.get('start_date',str(today())))
            duration=re.search(r'(\d+)\s*周',packet.get('request',''))
            end=date.fromisoformat(confirmed['deadline']) if confirmed.get('deadline') else self.start+timedelta(weeks=int(duration[1]) if duration else 24,days=-1)
            if month:=re.search(r'(20\d\d)\s*年\s*(\d+)\s*月',str(confirmed.get('exam_month',''))+str(packet.get('answers',{}))):end=date(int(month[1]),int(month[2]),20)
            courses=[name for group in packet.get('courses',{}).values() for name in group] or ['C++']
            return call(names[0],dict(title='学习计划',subjects=courses,start_date=str(self.start),end_date=str(end),
                stages=[dict(name='基础到交付',focus='逐步学习各科章节，再完成综合练习。',courses=courses,start_date=str(self.start),end_date=str(end))])),{}
        if not tools and 'requested_dates' in (packet:=json.loads(messages[-1]['content']) if messages[-1]['content'].startswith('{') else {}):
            lines=[];ref=int(packet['next_ref'][1:])
            for stamp in packet['requested_dates']:
                lines.append('## '+stamp)
                if stamp in packet['unavailable_dates']:lines.extend(['休息：休息','日结束']);continue
                self.start=getattr(self,'start',date.fromisoformat(stamp));w=(date.fromisoformat(stamp)-self.start).days//7
                if self.fail==w+1:
                    self.failures_left-=1
                    if not self.failures_left:self.fail=None
                    if lines and on_delta:await on_delta('\n'.join(lines)+'\n')
                    raise httpx.ReadTimeout('离线测试：本批传输中断')
                if self.omit and w==2:self.omit=False;continue
                theme,*tasks=CURRICULUM[w%len(CURRICULUM)]
                text='朗读同一段录音并录下自己的声音。' if self.fixed else tasks[(ref-1)%len(tasks)]
                course=packet['courses'][0];amount=packet['reference_minutes'][stamp] or 60
                lines.extend([f'### T{ref} | {course} | {theme} | {amount}','当日任务：'+text,'完成标准：能独立核对本次练习的结果。','日结束']);ref+=1
            return dict(content='\n'.join(lines)),dict(usage=dict(completion_tokens=len(lines)*10))
        if not tools and messages[-1]['content'].lstrip().startswith('{') and 'days' in (packet:=json.loads(messages[-1]['content'])):
            lines=[]
            for day in packet['days']:
                stamp=date.fromisoformat(day['date'])
                self.start=getattr(self,'start',stamp)
                w=(stamp-self.start).days//7
                if self.fail==w+1:
                    self.failures_left-=1
                    if not self.failures_left:self.fail=None
                    raise httpx.ReadTimeout('离线测试：本批传输中断')
                for ref in day['tasks']:
                    if self.omit and w==2:self.omit=False;continue
                    theme,*tasks=CURRICULUM[w%len(CURRICULUM)]
                    if self.copy and w==1 and not packet.get('correction'):tasks=list(CURRICULUM[0][1:])
                    text='朗读同一段录音并录下自己的声音。' if self.fixed else tasks[(int(ref[1:])-1)%len(tasks)]
                    lines.append(f'### {ref} {theme}')
                    if '完成标准' in messages[0]['content']:
                        lines.extend(['当日任务：'+text,'完成标准：能独立核对本次练习的结果。'])
                    else:lines.append('- '+text)
            reply=dict(role='assistant',content='\n'.join(lines))
        elif 'submit_learning_content' in names:
            packet=json.loads(messages[-1]['content']);schema=tools[0]['function']['parameters']['properties']
            if 'title' in schema:
                self.start=date.fromisoformat(packet['start_date'])
                reply=call(names[0],dict(title='C++ 文件搜索工具',stages=[dict(name='语言与路径基础',focus='学会编译、处理字符串和路径',weeks=6),dict(name='实现搜索',focus='实现目录遍历和组合筛选',weeks=11),dict(name='测试与交付',focus='用测试树验证搜索行为并交付工具',weeks=7)]))
            else:
                output={}
                for label,fields in schema.items():
                    i=int(re.search(r'\d+',label)[0])-1
                    if self.fail==i+1:
                        self.failures_left-=1
                        if not self.failures_left:self.fail=None
                        raise httpx.ReadTimeout('离线测试：本批传输中断')
                    theme,*tasks=CURRICULUM[i%24]
                    if self.fixed:tasks=['朗读同一段录音并录下自己的声音。']*2
                    if self.copy and i==1 and not packet.get('repair',{}).get(label):tasks=list(CURRICULUM[0][1:])
                    result={}
                    if 'theme' in fields['properties']:result['theme']=theme
                    if 'days' in fields['properties']:
                        result['days']={}
                        for key in fields['properties']['days']['properties']:
                            j=int(re.search(r'\d+',key)[0])-1
                            if self.omit and i==2 and j==0:self.omit=False;continue
                            result['days'][key]=[dict(topic=theme,steps=[tasks[j%len(tasks)]])]
                    output[label]=result
                reply=call(names[0],output)
        elif messages[-1]['role']=='user' and messages[-1]['content']=='周末少排一点' and '本轮所选学习日：' in messages[0]['content']:
            packet=json.loads(messages[0]['content'].split('本轮所选学习日：')[1].splitlines()[0])
            changes=[dict(date=t['date'],module=t['module'],target_quote='周末少排一点',fields=dict(content='只做一个小练习：'+t['content'].split('，')[0].rstrip('。')+'。')) for t in packet['tasks']]
            reply=call('revise_learning_proposal',dict(proposal_id=packet['proposal_id'],expected_revision=packet['revision'],changes=changes))
        elif self.card and not any(m['role']=='tool' for m in messages[-2:]) and messages[-1]['role']=='user' and '先问' in messages[-1]['content']:
            reply=call('ask_questions',dict(questions=[dict(field='available_weekdays',text='哪几天可以学习？',multiple=False,options=['周末学习','工作日学习'])]))
        elif messages[-1]['role']=='tool':reply=dict(role='assistant',content='好，我记下了。')
        elif '引用是什么意思' in messages[-1]['content']:reply=dict(role='assistant',content='C++ 的引用是已有对象的别名。例如 int& r = n; 之后给 r 赋值会改变 n。')
        elif '只能周日' in messages[-1]['content'] and '计划' not in messages[-1]['content'] or '哪几天可以学习？：' in messages[-1]['content']:
            reply=dict(role='assistant',content='学习日已记下。')
        else:
            text=messages[-1]['content'];fields={};evidence={}
            if 'C++' in text:fields['subject']='C++';evidence['subject']='C++'
            if '文件搜索工具' in text:fields['outcome']='制作文件搜索工具';evidence['outcome']='文件搜索工具'
            args=dict(instruction='按本轮请求编排',granularity=self.level,condition_updates=dict(fields=fields,evidence=evidence))
            if self.scope:args['planning_scope']=self.scope
            reply=call('request_plan',args)
        return reply,dict(model='offline-content-fixture',finish_reason='stop',usage=dict(total_tokens=10))
