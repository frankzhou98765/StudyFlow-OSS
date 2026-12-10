"""Read only publicly returned video metadata and timed subtitles; never request a login or a video stream."""
import json
from urllib.parse import urlsplit,urljoin
import httpx
from pydantic import Field
from . import note_materials
from .contracts import StrictModel

class VideoLink(StrictModel):
    url:str=Field(min_length=1,max_length=2000)
    part:int=Field(default=1,ge=1,le=10000)

async def fetch_json(client,url,params=None):
    async with client.stream('GET',url,params=params) as r:
        r.raise_for_status();body=bytearray()
        async for chunk in r.aiter_bytes():
            body.extend(chunk)
            if len(body)>1500000:raise ValueError('公开视频信息过大，请导入字幕文件')
    data=json.loads(body)
    if not isinstance(data,dict):raise ValueError('平台没有返回可读取的公开视频信息')
    return data

async def lookup(value):
    canonical=note_materials.bili_url(value.url,value.part)
    hint='平台没有提供可直接读取的公开字幕，可以导入字幕或录制播放片段。'
    fallback=dict(url=canonical,title='',parts=[],cues=[],notice=hint)
    try:
        async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
            if urlsplit(canonical).hostname=='b23.tv':
                async with client.stream('GET',canonical) as r:dest=r.headers.get('location','')
                if not dest:return fallback
                canonical=note_materials.bili_url(urljoin(canonical,dest),value.part)
                if urlsplit(canonical).hostname=='b23.tv':return fallback
                fallback['url']=canonical
            ident=urlsplit(canonical).path.strip('/').split('/')[-1]
            param={'bvid':ident} if ident.startswith('BV') else {'aid':ident[2:]}
            meta=await fetch_json(client,'https://api.bilibili.com/x/web-interface/view',param)
            data=meta.get('data') or {};pages=data.get('pages') or []
            if meta.get('code')!=0 or not pages:return fallback
            fallback.update(title=str(data.get('title',''))[:200],parts=[dict(index=i+1,title=str(p.get('part',''))[:200]) for i,p in enumerate(pages[:1000])])
            if value.part>len(pages):return {**fallback,'notice':'该视频没有所选分集。'}
            player=await fetch_json(client,'https://api.bilibili.com/x/player/v2',{**param,'cid':int(pages[value.part-1]['cid'])})
            tracks=((player.get('data') or {}).get('subtitle') or {}).get('subtitles') or []
            safe=[]
            for tr in tracks:
                url=tr.get('subtitle_url','')
                if url.startswith('//'):url='https:'+url
                p=urlsplit(url);host=p.hostname or ''
                if p.scheme=='https' and p.port in (None,443) and not p.username and not p.password and host.endswith(('.hdslb.com','.bilibili.com','.bilivideo.com')):
                    safe.append((not str(tr.get('lan','')).lower().startswith(('zh','ai-zh')),url))
            if not safe:return fallback
            rows=(await fetch_json(client,sorted(safe)[0][1])).get('body') or []
            merged={}
            for row in rows[:5000]:
                sec=int(float(row['from']));text=str(row['content']).strip()
                if text and 0<=sec<=604800:merged.setdefault(sec,[]).append(text)
            cues=[dict(second=s,text=' '.join(merged[s])[:5000]) for s in sorted(merged)]
            return dict(**{**fallback,'cues':cues,'notice':f'读取到 {len(cues)} 段公开字幕。' if cues else hint})
    except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return fallback
