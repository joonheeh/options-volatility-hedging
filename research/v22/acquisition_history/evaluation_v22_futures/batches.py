"""Deterministic instrument-ID partitions, priced separately. No market-data calls."""
from collections import Counter
from definitions_reader import Halt


def partition(parent,estimate,max_bytes):
    """Split only by IDs; preserve each instrument's entire 40-minute interval."""
    full=parent['query'];ids=full['symbols']
    if ids!=[str(x) for x in sorted({int(x) for x in ids})]:raise Halt('Option IDs must be unique numeric sorted IDs')
    def visit(symbols,path):
        query={**full,'symbols':symbols};key=parent['label']+'__'+path
        record=estimate(key,query)
        if record['billable_bytes']<=max_bytes:return [dict(node_key=key,parent_label=parent['label'],query=query,**{k:record[k] for k in ['estimated_usd','billable_bytes','time_utc']})]
        if len(symbols)==1:raise Halt('Single option ID exceeds batch limit; preserve plan for review; no option purchase')
        middle=len(symbols)//2
        return visit(symbols[:middle],path+'0')+visit(symbols[middle:],path+'1')
    result=visit(ids,'r');verify_partition(parent,result,max_bytes);return result


def verify_partition(parent,leaves,max_bytes):
    if not leaves:raise Halt('Empty option partition')
    original=parent['query'];seen=[];keys=[]
    for leaf in leaves:
        q=leaf['query'];keys.append(leaf['node_key'])
        if leaf['parent_label']!=parent['label'] or {k:v for k,v in q.items() if k!='symbols'}!={k:v for k,v in original.items() if k!='symbols'}:raise Halt('Option batch changed query interval or identity')
        if not q['symbols'] or not 0<=leaf['billable_bytes']<=max_bytes:raise Halt('Empty or oversize option batch')
        if leaf['estimated_usd']<0:raise Halt('Negative batch cost')
        seen.extend(q['symbols'])
    if len(keys)!=len(set(keys)) or Counter(seen)!=Counter(original['symbols']):raise Halt('Option partition has missing or duplicated IDs')
