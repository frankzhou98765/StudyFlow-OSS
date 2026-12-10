"""Look up DOI-backed paper records through the public Crossref index."""
import html
import json
import re
from urllib.parse import quote

import httpx

ENDPOINT = 'https://api.crossref.org/works'
DOI = re.compile(r'10\.\d{4,9}/[^\s]+', re.I)
PAPER_TYPES = ('journal-article', 'proceedings-article', 'posted-content')


async def search(query):
    by_doi=bool(DOI.fullmatch(query))
    url=ENDPOINT+'/'+quote(query,safe='/') if by_doi else ENDPOINT
    params=None if by_doi else {'query.bibliographic':query, 'rows':5,
                                'filter':','.join('type:'+kind for kind in PAPER_TYPES),
                                'select':'DOI,title,published,abstract,type'}
    try:
        payload = bytearray()
        async with httpx.AsyncClient(timeout=httpx.Timeout(12,connect=5)) as client:
            async with client.stream('GET',url,params=params,headers={'User-Agent':'StudyFlow (academic lookup)'}) as response:
                if by_doi and response.status_code==404:return []
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    payload.extend(chunk)
                    if len(payload)>1024*1024:raise ValueError('论文索引返回过大')
        message=json.loads(payload)['message']
        rows=[message] if by_doi else message['items']
        if not isinstance(rows,list):raise ValueError('论文索引格式异常')
    except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:
        raise ValueError('学术搜索暂时失败。可重试，或手动切换为联网搜索。') from exc

    papers=[]
    for row in rows:
        if not isinstance(row,dict) or row.get('type') not in PAPER_TYPES:continue
        doi=row.get('DOI');titles=row.get('title');published=row.get('published')
        dates=published.get('date-parts',[]) if isinstance(published,dict) else []
        year=dates[0][0] if isinstance(dates,list) and dates and isinstance(dates[0],list) and dates[0] else None
        if not isinstance(doi,str) or not DOI.fullmatch(doi) or not isinstance(titles,list) or not titles or not isinstance(titles[0],str) or type(year) is not int:
            continue
        title=html.unescape(re.sub(r'<[^>]+>','',titles[0])).strip()
        if not title:continue
        abstract=row.get('abstract')
        abstract=html.unescape(re.sub(r'<[^>]+>',' ',abstract)) if isinstance(abstract,str) else ''
        abstract=' '.join(abstract.split())[:4000]
        papers.append(dict(title=title[:200],year=year,url='https://doi.org/'+quote(doi.lower(),safe='/'),summary=abstract,origin='paper',status='snippet'))
    return papers
