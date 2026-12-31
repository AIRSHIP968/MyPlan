"""生命周期与计时。旧状态只用于导入和兼容调用。"""
from datetime import datetime
from time import time

GROUPS = {'未开始':('待安排','待开始','等待前置任务','等待开始时间'),
          '进行中':('正常执行','等待反馈','暂时搁置','遇到阻碍'),
          '已结束':('成功','失败','放弃','取消','跳过')}
STATES = tuple(x for group in GROUPS.values() for x in group)
COLORS = dict(zip(STATES,('#8391a1','#4377b9','#8972ae','#538ea5','#14826f','#aa751c',
                         '#778194','#c15939','#17834e','#bf454a','#925a4f','#85899a','#8089a3')))
PRIMARY = {x:g for g,items in GROUPS.items() for x in items}
END = GROUPS['已结束']
ACTIVE = GROUPS['进行中']
LEGACY = dict(zip(('未开始','等待激活','进行中','等待中','已暂停','已完成','未通过','已取消'),
                  ('待安排','等待前置任务','正常执行','等待反馈','暂时搁置','成功','失败','取消')))
TIMES = ('已逾期','今日到期','即将到期','正常进行','长期任务','无期限','尚未开始')
DEFAULT_VISIBLE = ['待开始','正常执行','等待反馈','遇到阻碍']


def ready(t,n=None,activated=False):
    if t.get('a') is not None and t['a']>(int(time()) if n is None else n):
        return '等待开始时间'
    return '待开始' if activated or t.get('a') is not None or t.get('b') is not None or t.get('deps') or t.get('alarms') else '待安排'


def state(t):
    if t.get('done'):
        return '成功'
    name = t.get('state')
    if not name or name=='未开始':
        return ready(t)
    return LEGACY.get(name,name)


def ended(t):
    return state(t) in END


def time_state(t,n):
    from tasks import deadline
    b = deadline(t)
    if t.get('a') is not None and n<t['a']:
        return '尚未开始'
    if b is None:
        return '长期任务' if t.get('a') is not None else '无期限'
    if n>b:
        return '已逾期'
    if datetime.fromtimestamp(n).date()==datetime.fromtimestamp(b).date():
        return '今日到期'
    return '即将到期' if b-n<=7*86400 else '正常进行'


def metrics(t,n=None):
    n = int(time()) if n is None else n
    elapsed = dict.fromkeys(ACTIVE,0)
    attempts = success = 0
    start = current = None
    pending = False
    for h in t.get('history',[]):
        at = h['time']
        name = LEGACY.get(h['state'],h['state'])
        if current in elapsed:
            elapsed[current] += max(0,at-start)
        if name in ACTIVE:
            pending = True
        elif name in END:
            if name not in ('取消','跳过'):
                attempts += 1
                success += name=='成功'
            pending = False
        current,start = name,at
    if not ended(t) and state(t) in elapsed:
        start = t.get('since') if state(t)=='等待反馈' else start
        if start is not None:
            elapsed[state(t)] += max(0,n-start)
    return elapsed,attempts+int(pending),success,attempts


def rates(rows):
    tasks = [t for t in rows if t.get('title')]
    completed = sum(ended(t) for t in tasks)
    effective = [t for t in tasks if state(t) not in ('取消','跳过') and not t.get('skip')]
    counts = [metrics(t) for t in effective]
    def pct(a,b):
        return f'{a/b:.0%}' if b else '—'
    return (pct(completed,len(tasks)),pct(sum(t['done'] for t in effective),len(effective)),
            pct(sum(x[2] for x in counts),sum(x[3] for x in counts)))


def upgrade(t):
    previous = t.get('state')
    if previous in LEGACY or not previous:
        t['state'] = state(t)
        if t.get('skip') and t['state']=='等待前置任务':
            t['state'] = '跳过'
        if previous=='未开始' and t.get('history') and t['state']=='待安排':
            t['state'] = '待开始'
    if t.get('resume_state') in LEGACY:
        t['resume_state'] = LEGACY[t['resume_state']]
    for h in t.get('history',[]):
        h.setdefault('task_id',t['id'])
        h.setdefault('source',h.get('reason','旧版'))
        if LEGACY.get(h['state'],h['state'])=='正常执行':
            t.setdefault('first_start',h['time'])
    if ended(t):
        if t.get('history') and LEGACY.get(t['history'][-1]['state'],t['history'][-1]['state'])==state(t):
            t.setdefault('finished_at',t['history'][-1]['time'])
        t.setdefault('result',state(t))
    if t.get('end_reason'):
        t.setdefault('reason',t['end_reason'])

