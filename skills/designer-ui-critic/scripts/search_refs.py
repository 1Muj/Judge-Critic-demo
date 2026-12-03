#!/usr/bin/env python3
"""Read-only keyword retrieval. Scores are relevance hints, never probabilities."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re

DATA=Path(__file__).resolve().parents[1]/'references'/'records.jsonl'
def tokens(text):
    result=[]
    for part in re.findall(r'[a-z0-9_]+|[\u3400-\u9fff]+',text.lower()):
        if re.fullmatch(r'[\u3400-\u9fff]+',part):
            result.extend([part] if len(part)==1 else [part[i:i+2] for i in range(len(part)-1)])
        else:result.append(part)
    return result

def search(rows,query,category=None,polarity=None,app=None,limit=6):
    def document(r):return ' '.join(str(r.get(k) or '') for k in ['context','obs','critic','app'])
    counters=[Counter(tokens(document(r))) for r in rows]
    lengths=[sum(c.values()) for c in counters];avg=sum(lengths)/max(1,len(lengths))
    query_tokens=set(tokens(query));df=Counter(t for c in counters for t in c)
    ranked=[]
    for r,c,length in zip(rows,counters,lengths):
        if category and r['category']!=category:continue
        if polarity and r['critic_polarity']!=polarity:continue
        if app and (r.get('app') or '').casefold()!=app.casefold():continue
        matched=sorted(query_tokens & c.keys())
        if not matched:continue
        score=sum(math.log(1+(len(rows)-df[t]+0.5)/(df[t]+0.5))*c[t]*2.2/(c[t]+1.2*(.25+.75*length/max(1,avg))) for t in matched)
        ranked.append((score,r,matched))
    ranked.sort(key=lambda x:(-x[0],x[1]['id']))
    return [dict({k:r.get(k) for k in ['id','designer','app','category','critic_polarity','context','obs','critic','needs_source_clarification']}, relevance_score=round(score,3),matched_terms=terms) for score,r,terms in ranked[:limit]]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('search');p.add_argument('query');p.add_argument('--category',choices=['交互','非交互']);p.add_argument('--polarity',choices=['正向','负向','正负都有','未明确']);p.add_argument('--app');p.add_argument('--limit',type=int,default=6)
    p=sub.add_parser('get');p.add_argument('ids',nargs='+')
    sub.add_parser('stats')
    args=parser.parse_args();rows=[json.loads(l) for l in DATA.read_text().splitlines() if l.strip()]
    if args.command=='get':
        byid={r['id']:r for r in rows};missing=[i for i in args.ids if i not in byid]
        if missing:parser.error('Unknown or excluded IDs: '+', '.join(missing))
        result=[byid[i] for i in args.ids]
    elif args.command=='stats':
        result={'total':len(rows),'category':dict(Counter(r['category'] for r in rows)),'polarity':dict(Counter(r['critic_polarity'] for r in rows))}
    else:
        if not 1<=args.limit<=30:parser.error('--limit must be between 1 and 30')
        if not args.query.strip():parser.error('query must not be empty')
        result={'query':args.query,'note':'关键词相关度不是适用性或问题成立的置信度；引用前用get查看原话与限制。','matches':search(rows,args.query,args.category,args.polarity,args.app,args.limit)}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
