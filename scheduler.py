import flow
from PySide6.QtCore import QTimer
from tasks import now, deadline, CYCLES
import calendar
from datetime import datetime,timedelta


def occurrence(first,mode,n):
    if not mode or first>n:
        return first
    start,today = map(datetime.fromtimestamp,(first,n))
    if mode==3:
        months = 12*(today.year-start.year)+today.month-start.month
        def monthly(k):
            y,m = divmod(start.month-1+k,12)
            year = start.year+y
            return start.replace(year=year,month=m+1,day=min(start.day,calendar.monthrange(year,m+1)[1]))
        due = monthly(months)
        if due>today:
            due = monthly(months-1)
    else:
        step = timedelta(days=1 if mode==1 else 7)
        due = start+((today-start)//step)*step
    return int(due.timestamp())


def check(store, t, n):
    name = flow.state(t)
    if flow.ended(t) or name=='等待前置任务' or t.get('blocked') or t['paused'] or n < t['later']:
        return
    cfg = t['custom'] or store.cfg
    b = deadline(t)
    points = [(occurrence(first,mode,n),CYCLES[mode]+'提醒') for first,mode in t.get('alarms',[])]
    if cfg['start'] and t['a'] is not None:
        points.append((t['a'],'任务开始'))
    if b is not None:
        points.extend((b-int(x)*60,'即将截止') for x in cfg['before'].split(',') if x)
        if cfg['end']:
            points.append((b,'已到截止时间'))
        step = cfg['interval']*60
        if n>=b+step:
            points.append((b+(n-b)//step*step,'任务已逾期'))
    if name=='等待反馈':
        points = [(occurrence(first,mode,n),'等待跟进') for first,mode in t.get('follow',[])]
    if name=='暂时搁置':
        points = [(t['resume_at'],'恢复提醒')] if t.get('resume_at') else []
    if name=='遇到阻碍' and t.get('resume_at'):
        points.append((t['resume_at'],'阻碍处理'))
    if t['later']:
        points.append((t['later'], '稍后提醒'))
    last = store.event(t)
    # Discard lead times already past at creation. Keep the latest missed milestone.
    due = [(s, r) for s, r in points if s <= n and (not last or s > last[0])
           and (s >= t['created'] or (b is not None and s>=b) or s==t['later'])]
    if due:
        s, reason = max(due)
        if reason.startswith('距'):
            reason = '即将截止'
        store.record(t, s, reason)
        return reason
    if last and last[2] and (any(last[0]==s for s,r in points) or last[1]=='稍后提醒'):
        return last[1]


class Scheduler(QTimer):
    def __init__(self, store, notify):
        super().__init__()
        self.store, self.notify = store, notify
        self.timeout.connect(self.scan)
        self.start(10000)

    def scan(self):
        n = now()
        self.store.advance(n)
        items = []
        for t in sorted(getattr(self.store,"reminders",self.store.tasks)(), key=lambda t:t['b'] or float('inf')):
            reason = check(self.store, t, n)
            if reason:
                items.append((t, reason))
        self.notify(items)

