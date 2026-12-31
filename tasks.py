import calendar
import math
import time
from datetime import datetime, timedelta
from uuid import uuid4

GROUPS = ['已逾期', '待完成', '进行中', '未开始', '已完成', '待办']
COLORS = ['#d53343', '#cc6406', '#2265d9', '#70798c', '#518274','#596777']


PRIORITIES = {'重要':'#cf2335', '一般':'#667085', '相对不重要':'#098044'}
UNITS = {'月':('yyyy-MM','%Y-%m'), '日':('yyyy-MM-dd','%Y-%m-%d'),
         '小时':("yyyy-MM-dd HH'时'",'%Y-%m-%d %H时'),
         '分钟':('yyyy-MM-dd HH:mm','%Y-%m-%d %H:%M')}


def boundary(stamp, unit, end=False):
    if stamp is None or unit == '分钟':
        return stamp
    dt = datetime.fromtimestamp(stamp)
    if unit == '月':
        dt = dt.replace(day=calendar.monthrange(dt.year,dt.month)[1] if end else 1)
    if unit != '小时':
        dt = dt.replace(hour=23 if end else 0)
    return int(dt.replace(minute=59 if end else 0,second=0).timestamp())


def now():
    return int(time.time())


def new():
    a = now() // 60 * 60
    return dict(id=uuid4().hex, title='', a=None, b=None, alarms=[], notes='', repeat=0,
                priority='一般', a_unit='分钟', b_unit='分钟',
                done=False, paused=False, later=0, custom=None, created=a)


def deadline(t):
    b = t['b']
    if b is not None and t.get('b_unit') in ('日','月','小时'):
        return b + 59
    return b


def status(t, n):
    a,b = t['a'],deadline(t)
    fraction = None
    if a is not None and b is not None:
        fraction = max(0,min(1,(n-a)/(b-a))) if b>a else int(n>=b)
    from lifecycle import ended,state
    if ended(t):
        return 4,COLORS[4],state(t),None
    if b is not None and n>b:
        g,label,delta,key = 0,'已逾期',n-b,'b'
    elif a is not None and n<a:
        g,label,delta,key = 3,'距开始',a-n,'a'
    elif b is not None:
        g = 2 if a is not None else 1
        if t.get('b_unit') in ('日','月') and datetime.fromtimestamp(b).date()==datetime.fromtimestamp(n).date():
            return g,COLORS[1],'今天截止',fraction
        label,delta,key = '剩余',b-n,'b'
    elif a is not None:
        g,label,delta,key = 2,'已持续',n-a,'a'
    else:
        return 5,COLORS[5],'无期限',None
    unit = t.get(key+'_unit')
    if unit in ('日','月'):
        days = abs((datetime.fromtimestamp(t[key]).date()-datetime.fromtimestamp(n).date()).days)
        info = f'{days}天'
    elif unit=='小时':
        info = f'{math.ceil(delta/3600)}小时'
    else:
        m = math.ceil(delta/60)
        info = (f'{m//1440}天 {m%1440//60}小时' if m>=1440 else
                f'{m//60}小时 {m%60}分钟' if m>=60 else f'{m}分钟')
    return g,COLORS[g],label+info,fraction


CYCLES = ['单次','每日','每周','每月']


def parse_alarms(text):
    alarms = []
    for raw in text.replace('；',';').replace('\n',';').split(';'):
        raw = raw.strip()
        if not raw:
            continue
        cycle = next((c for c in CYCLES if raw.startswith(c)),None)
        try:
            dt = datetime.strptime(raw[len(cycle or ''):].strip(),'%Y-%m-%d %H:%M')
            if not 1971<=dt.year<=9900:
                raise ValueError()
        except ValueError:
            raise ValueError('提醒示例：2027-01-01 09:00；每周 2027-01-04 10:00')
        item = [int(dt.timestamp()),CYCLES.index(cycle or '单次')]
        if item not in alarms:
            alarms.append(item)
    return alarms


def alarm_text(t):
    return '；'.join((CYCLES[mode]+' ' if mode else '')+datetime.fromtimestamp(stamp).strftime('%Y-%m-%d %H:%M')
                     for stamp,mode in t.get('alarms',[]))


def toggle(store, t, n):
    t['done'] = not t['done']
    t['later'] = 0
    with store.db:
        if t['done'] and t['b'] is not None and t['repeat'] and not t.get('child'):
            u = dict(t, id=uuid4().hex, done=False, created=n//60*60)
            import task_resources
            task_resources.rekey([u])
            u.pop('phase',None)
            b = datetime.fromtimestamp(t['b'])
            a = datetime.fromtimestamp(t['a']) if t['a'] is not None else b
            target = datetime.fromtimestamp(n)
            if t['repeat'] == 3:
                anchor = u['anchor'] = t.get('anchor', b.day)
                i = max(1, (target.year-b.year)*12+target.month-b.month)
                while True:
                    y, m = divmod(b.month-1+i, 12)
                    end = b.replace(year=b.year+y, month=m+1,
                                    day=min(anchor, calendar.monthrange(b.year+y, m+1)[1]))
                    if t.get('b_unit')=='月':
                        end = end.replace(day=calendar.monthrange(end.year,end.month)[1])
                    if end > target:
                        break
                    i += 1
            else:
                step = timedelta(days=1 if t['repeat']==1 else 7)
                end = b + max(1, (target-b)//step+1)*step
            start = end-(b-a)
            if t['repeat']==3 and t.get('a_unit')=='月':
                y, m = divmod(a.month-1+i, 12)
                start = a.replace(year=a.year+y,month=m+1,day=1)
                if start >= end:
                    start = end-(b-a)
            u.update(a=boundary(int(start.timestamp()),t.get('a_unit','分钟')) if t['a'] is not None else None,
                     b=int(end.timestamp()))
            t['child'] = u['id']
            store.save(u, nested=True)
        store.save(t, nested=True)


