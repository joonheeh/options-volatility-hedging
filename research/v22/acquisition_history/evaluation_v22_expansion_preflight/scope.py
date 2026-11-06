"""Deterministic calendar extension and metadata-only request construction."""
from datetime import date,timedelta,datetime,time
from zoneinfo import ZoneInfo
NY=ZoneInfo('America/New_York')
UTC=ZoneInfo('UTC')

def utc(day,clock):
    return datetime.combine(date.fromisoformat(day),time.fromisoformat(clock),NY).astimezone(UTC).isoformat()

def extension_windows(original):
    windows=[]
    for block in original['blocks']:
        d=date.fromisoformat(block['dates'][-1]);days=[]
        while len(days)<6:
            d+=timedelta(days=1)
            if d.weekday()<5:days.append(d.isoformat())
        windows.append(dict(window_id=block['name']+'_w4',block=block['name'],future=block['future'],entry_date=days[0],exit_date=days[-1],path_days=days))
    return windows

def requests(original,entry_release,completed):
    jobs=[]
    for w in extension_windows(original):
        for day in w['path_days']:
            start=day+'T00:00:00Z';end=(date.fromisoformat(day)+timedelta(days=1)).isoformat()+'T00:00:00Z'
            for kind,schema,stype,symbols,qstart,qend in [
                ('option_definitions','definition','parent',original['option_parent_symbols'],start,end),
                ('future_definition','definition','raw_symbol',[w['future']],start,end),
                ('future','mbp-1','raw_symbol',[w['future']],utc(day,'15:20'),utc(day,'16:00'))]:
                jobs.append(dict(label='new_'+day+'_'+kind,kind='additional_'+kind,block=w['block'],day=day,query=dict(dataset='GLBX.MDP3',schema=schema,stype_in=stype,symbols=symbols,start=qstart,end=qend)))
    for j in entry_release['all_existing_sample_future_requests']:
        if j['label'] not in completed['receipts']:
            jobs.append(dict(label='remaining_'+j['label'],kind='existing_remaining_future',block=j['block'],day=j['day'],query=j['query']))
    for label,e in completed['option_estimates'].items():
        day=e['query']['start'][:10]
        jobs.append(dict(label='existing_option_'+label,kind='existing_selected_options',block=label.split('_w')[0],day=day,query=e['query']))
    return jobs
