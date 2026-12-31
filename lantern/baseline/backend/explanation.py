"""Explain saved evaluation provenance, never infer participation from context."""
from decimal import Decimal
import json

def seconds(value):
    return format(value.normalize(),'f').replace('.',',')

def explain_support(support, subtype):
    witness=json.loads(support['witness']) if support and support['witness'] else None
    if not witness or not witness.get('exact') or len(witness.get('timestamps',[]))<3:
        return {'text':'Индикатор сохранён, но точный состав оценённой серии в этой старой записи не зафиксирован. '
                       'Контекст не выдаётся за участников оценки. Атака не подтверждена.',
                'first_frames':[], 'count':None, 'start':None,'end':None,'duration':None,'intervals':[], 'exact':False}
    times=[Decimal(t) for t in witness['timestamps']]
    intervals=[b-a for a,b in zip(times,times[1:])]
    name='деаутентификации' if subtype==12 else 'разрыва ассоциации'
    if all(t==intervals[0] for t in intervals):
        timing=f'интервалы по {seconds(intervals[0])} секунды'
    else:
        timing=f'интервалы от {seconds(min(intervals))} до {seconds(max(intervals))} секунды'
    n=len(times)
    noun='кадр' if n%10==1 and n%100!=11 else 'кадра' if n%10 in (2,3,4) and n%100 not in (12,13,14) else 'кадров'
    return {'text':f'При первом срабатывании оценены {n} {noun} {name} за '
                   f'{seconds(times[-1]-times[0])} секунды; {timing}. '
                   'Серия соответствует правилу регулярности. Атака не подтверждена.',
            'first_frames':witness['frame_numbers'],'count':len(times),'start':str(times[0]),
            'end':str(times[-1]),'duration':seconds(times[-1]-times[0]),
            'intervals':[seconds(t) for t in intervals],'exact':True}
