"""Opt-in evaluation accounting. No network calls or daily database access here."""
from dataclasses import dataclass,field
import json
import time
import math
import statistics

# Conservative peak CNY / million tokens, verified 2026-10-24. Evaluation
# reports explicitly distinguish this quote from the provider's actual bill.
RATES=dict(input=2.0,cached_input=0.04,output=8.0)
PRICE_SOURCE='https://api-docs.deepseek.com/zh-cn/quick_start/pricing/'


class EvaluationStopped(RuntimeError):pass


def reserved_connection_failure(row):
    """Keep the full admission reservation; never invent zero token usage."""
    reviews={'ConnectError':'connection_failed_full_reservation_retained',
             'RemoteProtocolError':'transport_interrupted_full_reservation_retained'}
    return (row.get('status')=='failed' and row.get('error') in reviews and row.get('usage_unknown') is True
            and row.get('failure_review')==reviews[row['error']]
            and type(row.get('budget_charge_cny')) in (int,float) and row['budget_charge_cny']>0
            and row.get('quoted_peak_cny') is None and not row.get('usage')
            and type(row.get('input_upper_bound')) is int and row['input_upper_bound']>4096
            and type(row.get('output_limit')) is int and 0<row['output_limit']<=12000
            and row['budget_charge_cny']+1e-12>=(row['input_upper_bound']*RATES['input']+row['output_limit']*RATES['output'])/1_000_000)


def quoted_cost(usage,*,cache_miss=False):
    if type(usage.get('prompt_tokens')) is not int or type(usage.get('completion_tokens')) is not int:
        return None
    prompt,completion=usage['prompt_tokens'],usage['completion_tokens']
    hit=0 if cache_miss else usage.get('prompt_cache_hit_tokens',0)
    if prompt<0 or completion<0 or type(hit) is not int or not 0<=hit<=prompt:return None
    return ((prompt-hit)*RATES['input']+hit*RATES['cached_input']+completion*RATES['output'])/1_000_000


def summary(requests):
    known=[r for r in requests if r.get('quoted_peak_cny') is not None]
    elapsed=sorted(r['elapsed_ms'] for r in requests if 'elapsed_ms' in r)
    unknown=len(requests)-len(known)
    return dict(requests=len(requests),completed=sum(r['status']=='completed' for r in requests),
                failed=sum(r['status']=='failed' for r in requests),unknown_usage=unknown,
                prompt_tokens_known=sum(r['usage']['prompt_tokens'] for r in known),
                completion_tokens_known=sum(r['usage']['completion_tokens'] for r in known),
                quoted_peak_known_subtotal_cny=sum(r['quoted_peak_cny'] for r in known),
                quoted_peak_total_cny=None if unknown else sum(r['quoted_peak_cny'] for r in known),
                quoted_cache_miss_total_cny=None if unknown else sum(r['quoted_cache_miss_cny'] for r in known),
                latency_median_ms=statistics.median(elapsed) if elapsed else None,
                latency_sample_p95_ms=elapsed[max(0,math.ceil(len(elapsed)*.95)-1)] if elapsed else None,
                budget_charge_upper_cny=sum(r['budget_charge_cny'] for r in requests),
                actual_provider_bill_cny=None)


@dataclass
class Budget:
    max_cny:float=3.0
    max_requests:int=20
    requests:list=field(default_factory=list)
    max_input_bytes:int=24000
    allow_reserved_failures:bool=False

    def reserve(self,messages,tools,max_tokens):
        if any(r['status']=='pending' or r.get('usage_unknown') and not (self.allow_reserved_failures and reserved_connection_failure(r)) for r in self.requests):
            raise EvaluationStopped('有请求未返回完整用量或未完成，停止付费调用；先核对账单')
        if len(self.requests)>=self.max_requests:raise EvaluationStopped('已达到本次实测请求数上限')
        # UTF-8 bytes plus framing headroom, deliberately more conservative
        # than text-token estimates. This is admission control, not billing.
        upper=len(json.dumps(dict(messages=messages,tools=tools),ensure_ascii=False).encode('utf-8'))+4096
        if upper>self.max_input_bytes or not max_tokens or max_tokens>12000:
            raise EvaluationStopped('请求超过实测输入或输出预算，请缩减测试上下文后重试')
        reserve=(upper*RATES['input']+max_tokens*RATES['output'])/1_000_000
        if sum(r['budget_charge_cny'] for r in self.requests)+reserve>self.max_cny:
            raise EvaluationStopped('本次实测费用预留不足，未发送后续请求')
        item=dict(status='pending',started=time.time(),input_upper_bound=upper,output_limit=max_tokens,budget_charge_cny=reserve)
        self.requests.append(item);return item

    def finish(self,item,metrics=None,error=None):
        usage=(metrics or {}).get('usage') or {};cost=quoted_cost(usage)
        item.update(status='failed' if error else 'completed',elapsed_ms=round((time.time()-item['started'])*1000),
                    usage=usage,usage_unknown=cost is None,quoted_peak_cny=cost,
                    quoted_cache_miss_cny=quoted_cost(usage,cache_miss=True),error=type(error).__name__ if error else None)
        if cost is not None:item['budget_charge_cny']=max(cost,0)
        if cost is None:raise EvaluationStopped('模型未返回完整用量，保留费用预留并停止，不能按零消耗计算')


def cases(start):
    from datetime import timedelta
    targets=[('11408','11408备考：数学一、英语一、政治、408',600,398,['数学一','英语一','政治','408']),
             ('python','Python 自动化入门，完成一个文件处理工具',120,90,['语言基础','工具实践']),
             ('language','英语六级，阅读薄弱，兼顾适用的听力写作翻译模块',90,90,['听力','阅读','写作与翻译']),
             ('job','前端求职，完成可展示作品并准备面试',120,120,['前端基础','项目作品','面试准备']),
             ('civil','广东省公务员考试行政岗位，具体公告和适用科目尚待核验',120,120,['行测适用模块','申论适用模块'])]
    return [dict(id=key,modules=modules,profile=dict(subject=title,outcome=title,baseline='基础与资料待诊断，不假定零基础或已掌握',start_date=str(start),deadline=str(start+timedelta(days=duration-1)),fixed_deadline=None,daily_budget=budget,available_weekdays=list(range(1,8)),buffer_percent=0,preferred_method='清晰行动，包含复盘和休息')) for key,title,budget,duration,modules in targets]
