"""挂件视图的筛选、树形投影及时间信息，不保存任务副本。"""
from datetime import datetime
from collections import defaultdict
from tasks import status,deadline,UNITS
import flow
from branch_colors import MODES,TONES,LEGACY
from lifecycle import TIMES,DEFAULT_VISIBLE

FIELDS = ['状态','开始','截止','剩余时间','持续时间','等待时间','无期限文字','完成进度','下级数量','层级连线']
LEVELS = ['全部层级','仅一级任务','一级和二级任务','仅末级任务','自定义深度']


def defaults():
    return dict(states=list(DEFAULT_VISIBLE),times=list(TIMES),level=0,depth=3,
                base=True,branches={},closed=[],fields=['状态','剩余时间','持续时间','等待时间','下级数量','层级连线'],
                fill_mode=MODES[3],fill_strength=100,fill_color=TONES[1],branch_colors={},
                families={},color_slots={},
                lock=True,seconds=30,auto=True,maximum=550,width=400,height=340)


def options(cfg):
    opt = dict(defaults(),**cfg.get('widget_tree',{}))
    if isinstance(opt['fill_mode'],str):
        opt['fill_mode'] = LEGACY.get(opt['fill_mode'],opt['fill_mode'])
    return opt


def hierarchy(tasks):
    groups = defaultdict(list)
    for t in tasks:
        groups[t.get('parent')].append(t)
    for group in groups.values():
        group.sort(key=lambda t:t.get('pos',0))
    stack = [(t,1) for t in reversed(groups[None])]
    order = []
    while stack:
        t,depth = stack.pop()
        order.append((t,depth))
        stack.extend((x,depth+1) for x in reversed(groups[t['id']]))
    return groups,order


def project(tasks,n,opt,tree=None):
    groups,order = tree or hierarchy(tasks)
    chosen,matches,include,stats = {},set(),set(),{}
    limit = (0,1,2,0,opt['depth'])[opt['level']]
    for t,d in order:
        k = t['id']
        chosen[k] = opt['branches'].get(k,chosen.get(t.get('parent'),opt['base']))
        if (chosen[k] and (not limit or d<=limit) and (opt['level']!=3 or not groups[k])
                and flow.state(t) in opt['states'] and flow.time_state(t,n) in opt['times']):
            matches.add(k)
            include.add(k)
    for t,d in reversed(order):
        k = t['id']
        success = total = 0
        due = False
        for x in groups[k]:
            a,b,c = stats[x['id']]
            success += a
            total += b
            due |= c
            if flow.state(x) not in ('取消','跳过') and not x.get('skip'):
                success += int(x['done'])
                total += 1
                due |= not flow.ended(x) and flow.time_state(x,n)=='已逾期'
        stats[k] = success,total,due
        if k in include:
            include.add(t.get('parent'))
    return [(t,d,t['id'] in matches,stats[t['id']]) for t,d in order if t['id'] in include]


def timing(t,n,fields,tasks):
    name = flow.state(t)
    time = flow.time_state(t,n)
    tone = '#485e75'
    values = []
    if flow.ended(t):
        return name,flow.COLORS[name]
    if name in ('暂时搁置','遇到阻碍') and t.get('resume_at'):
        values.append(('恢复 ' if name=='暂时搁置' else '处理 ')+datetime.fromtimestamp(t['resume_at']).strftime('%m-%d %H:%M'))
    if time=='尚未开始' and '剩余时间' in fields:
        values.append(status(t,n)[2])
    elif t['b'] is not None and '剩余时间' in fields:
        values.append('今日到期' if time=='今日到期' else status(t,n)[2].replace('已逾期','逾期'))
    elif time=='长期任务' and '持续时间' in fields:
        values.append(status(t,n)[2].replace('已持续','持续'))
    elif time=='无期限' and '无期限文字' in fields:
        values.append('无期限')
    if time=='已逾期':
        tone = '#c64144'
    elif time in ('今日到期','即将到期'):
        tone = '#9d5310'
    elif time!='无期限':
        tone = '#51739a'
    if '等待时间' in fields and flow.waiting(t):
        values.append(flow.waiting(t).lstrip('已'))
    for k,text in [('a','开始'),('b','截止')]:
        if text in fields and t[k] is not None:
            values.append(text+' '+datetime.fromtimestamp(t[k]).strftime(UNITS[t[k+'_unit']][1]))
    if '完成进度' in fields:
        values.append(str(flow.progress(t,tasks))+'%')
    return '  ·  '.join(values),tone

