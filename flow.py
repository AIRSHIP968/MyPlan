"""流程状态机。只修改 Plan 事务中的副本，不依赖 Qt 或物理行号。"""
from copy import deepcopy
from datetime import datetime
from uuid import uuid4
from tasks import now

from lifecycle import (STATES,GROUPS,PRIMARY,COLORS,LEGACY,END,ACTIVE,state,ended,
                       ready,upgrade,metrics,rates,time_state)

MODES = ('自由执行','顺序执行','依次尝试','自定义执行')
ACTIONS = ('激活下一任务','激活指定任务','返回指定任务','重复当前任务','结束整个流程','取消后续任务')
BLOCK = {'等待前置任务','暂时搁置',*END}
COLS = ('任务流程','整体进度','所属路径')


def label(t):
    return state(t)


def waiting(t):
    if state(t)!='等待反馈' or not t.get('since'):
        return ''
    days = datetime.now().date()-datetime.fromtimestamp(t.get('since',now())).date()
    return f'已等待{max(0,days.days)}天'


def find(items,key):
    for x in items:
        if x['id']==key:
            return x
    raise ValueError('任务不存在，请重新选择。')


def mark(x,name,source='手动',result='',reason='',at=None):
    name = LEGACY.get(name,name)
    if name not in STATES:
        raise ValueError('无效状态')
    old = state(x)
    if old==name:
        x['state'] = name
        return
    n = now() if at is None else at
    if x.get('reason') and x['reason'] not in x.get('reasons',[]):
        x.setdefault('reasons',[]).append(x['reason'])
    x.setdefault('history',[]).append(dict(task_id=x['id'],time=n,previous=old,state=name,
        result=result,reason=reason,source=source,title=x['title'],notes=x['notes'],
        progress=x.get('progress'),start=x['a'],end=x['b'],since=x.get('since')))
    if name=='等待反馈':
        x['since'] = n
    if name=='正常执行':
        x.setdefault('first_start',n)
    if name in END:
        x.update(finished_at=n,result=result or name,end_reason=reason)
    else:
        for field in ('finished_at','result','end_reason','stopped_progress'):
            x.pop(field,None)
    if name not in ('暂时搁置','遇到阻碍') or old in ('暂时搁置','遇到阻碍'):
        x.pop('resume_at',None)
    x.update(state=name,done=name=='成功',reason=reason)
    if name in BLOCK:
        x['later'] = 0


def annotate(x,reason):
    if x.get('reason') and x['reason'] not in x.get('reasons',[]):
        x.setdefault('reasons',[]).append(x['reason'])
    x['reason'] = reason
    if ended(x):
        x['end_reason'] = reason
    if x.get('history'):
        x['history'][-1]['reason'] = reason


def mode(t):
    return t.get('mode',MODES[0]) if t else MODES[0]


def children(rows,parent,order='run'):
    return sorted((x for x in rows if x.get('parent')==parent and x['title']),
                  key=lambda x:x.get(order,10**12))


def path(nodes,x):
    out = []
    while x:
        out.append(x)
        x = nodes.get(x.get('parent'))
    return out[::-1]


def branch(rows,t):
    out = [t]
    for x in out:
        out.extend(children(rows,x['id'],'pos'))
    return out


def rank(items,field):
    for i,x in enumerate(items):
        x[field] = i


def normalize(rows):
    groups = {}
    for x in rows:
        if x['title']:
            groups.setdefault(x.get('parent'),[]).append(x)
    for group in groups.values():
        for field in ('pos','run'):
            group.sort(key=lambda x:x.get(field,10**12))
            rank(group,field)
    return groups


def migrate(s):
    rows = s['rows']
    old = ('顺序推进','并行推进','条件推进')
    actions = ('激活下一阶段','激活指定阶段','返回指定阶段','重复当前阶段','结束整个流程','取消后续阶段')
    changed = False
    for t in rows:
        if 'stage' in t:
            t['parent'] = t.pop('stage')
            changed = True
        if 'steps' in t or t.get('mode') in old:
            changed = True
            m = t.get('mode',old[0])
            t['mode'] = MODES[(1,0,3)[old.index(m)]]
            if m==old[2]:
                t['chain'] = True
            pending = t.pop('pending_step',None)
            for i,x in enumerate(t.pop('steps',[])):
                x.update(parent=t['id'],run=i,pos=i)
                if x.get('state') not in ('等待激活','未开始','待安排','待开始','等待前置任务') or x['id']==pending:
                    x['chosen'] = True
                for key,(a,k) in list(x.get('routes',{}).items()):
                    x['routes'][key] = [ACTIONS[actions.index(a)],k]
                rows.append(x)
        if t['title'] and ('run' not in t or 'pos' not in t):
            changed = True
    for pattern in s.get('templates',{}).values():
        changed |= migrate(dict(rows=pattern))
    if changed:
        normalize(rows)
    return changed


def execution_groups(rows):
    groups = {}
    for t in rows:
        if t['title']:
            groups.setdefault(t.get('parent'),[]).append(t)
    return [sorted(g,key=lambda x:x.get('run',10**12)) for g in groups.values()]


def check_graph(s):
    rows = s['rows']
    nodes = {x['id']:x for x in rows}
    if len(nodes)!=len(rows):
        raise ValueError('任务 ID 重复。')
    edges = {}
    for x in rows:
        deps = x.get('deps',[])
        if len(deps)!=len(set(deps)) or mode(x) not in MODES:
            raise ValueError('前置关系重复或执行方式无效。')
        edges[x['id']] = list(deps)+([x['parent']] if x.get('parent') else [])
        if any(k not in nodes for k in edges[x['id']]):
            raise ValueError('父任务或前置任务缺失，请先调整依赖。')
    for x in rows:
        ancestors = set()
        p = x.get('parent')
        while p:
            if p in ancestors:
                raise ValueError('不能移入自己或下级。')
            ancestors.add(p)
            p = nodes[p].get('parent')
        if ancestors.intersection(x.get('deps',[])):
            raise ValueError('不能依赖上级任务。')
        for dep in x.get('deps',[]):
            p = nodes[dep].get('parent')
            visited = set()
            while p and p not in ancestors:
                if p in visited:
                    raise ValueError('父子关系循环。')
                visited.add(p)
                edges[x['id']].append(p)
                p = nodes[p].get('parent')
        for name,(a,k) in x.get('routes',{}).items():
            if not name.strip() or a not in ACTIONS:
                raise ValueError('无效执行结果。')
            if a in ACTIONS[1:3]:
                if k not in nodes or k==x['id'] or nodes[k].get('parent')!=x.get('parent'):
                    raise ValueError('结果目标必须是同级的其他任务，请先调整触发关系。')
                if a==ACTIONS[1]:
                    edges[k].append(x['id'])
    for group in execution_groups(rows):
        t = nodes.get(group[0].get('parent'))
        if t and (mode(t) in MODES[1:3] or t.get('chain')):
            for a,b in zip(group,group[1:]):
                edges[b['id']].append(a['id'])
        for i,x in enumerate(group):
            for target in targets(group,i):
                if x['id'] not in edges[target]:
                    edges[target].append(x['id'])
    seen,stack = set(),set()
    def visit(k):
        if k in stack:
            raise ValueError('层级或执行关系会形成循环，请先调整依赖。返工请使用返回或重复。')
        if k not in seen:
            stack.add(k)
            for dep in edges[k]:
                visit(dep)
            stack.remove(k)
            seen.add(k)
    for k in edges:
        visit(k)


def current(group):
    return [x for x in group if not x.get('skip') and state(x) in (*ACTIVE,'待开始','等待开始时间')]


def targets(group,i):
    for action,key in group[i].get('routes',{}).values():
        if action==ACTIONS[1]:
            yield key
        if action==ACTIONS[0] and i+1<len(group):
            yield group[i+1]['id']


def sync(s):
    rows = s['rows']
    groups = normalize(rows)
    check_graph(s)
    nodes = {x['id']:x for x in rows}
    for x in rows:
        if x['title'] and (not x.get('state') or x['state'] in LEGACY):
            upgrade(x)
    for t in sorted(rows,key=lambda v:len(path(nodes,v)),reverse=True):
        children_all = groups.get(t['id'],[])
        trial = mode(t)==MODES[2]
        successful = any(x['done'] for x in children_all)
        if trial and not successful and any(x.get('trial_skip') for x in children_all):
            for x in children_all:
                if x.pop('trial_skip',False):
                    mark(x,'等待前置任务','重新开放备选')
        group = [x for x in children_all if state(x) not in ('取消','跳过') and not x.get('skip')]
        success = successful if trial else bool(group) and all(x['done'] for x in group)
        failed = trial and group and all(state(x)=='失败' for x in group)
        derived = '成功' if success else '失败' if failed else ''
        if t.get('routes') and not t.get('derived') and not trial:
            derived = ''
        if t.get('derived') and not derived:
            t.pop('derived')
            mark(t,ready(t,activated=True),'下级重新开放')
        elif derived and (t.get('derived') or state(t) not in (*END,'等待前置任务','暂时搁置','等待反馈','遇到阻碍')) and not t.get('manual_open'):
            mark(t,derived,'下级汇总')
            t['derived'] = True
        if not success and not failed:
            t.pop('manual_open',None)
        if trial and successful:
            for x in children_all:
                if not ended(x) and state(x) not in ACTIVE:
                    x['trial_skip'] = True
                    mark(x,'跳过','已有成功备选')
    for key,group in groups.items():
        parent = nodes.get(key)
        m = mode(parent)
        sequential = m in MODES[1:3] or (parent or {}).get('chain')
        gated = {k for i in range(len(group)) for k in targets(group,i)}
        free = True
        for x in group:
            name = state(x)
            if name in ('成功','取消','跳过') or x.get('skip') or m==MODES[2] and name=='失败':
                continue
            if ended(x):
                if sequential:
                    free = False
                continue
            deps = [nodes[k]['done'] for k in x.get('deps',[])]
            allowed = not deps or (any(deps) if x.get('any') else all(deps))
            if sequential:
                allowed &= free
                free = False
            if x['id'] in gated and not x.get('chosen'):
                allowed = False
            if parent and parent.get('ended'):
                allowed = False
            if not allowed:
                x.pop('hold',None)
                if name in ACTIVE:
                    x['resume_state'] = name
                    x['resume_info'] = {k:x[k] for k in ('reason','since','resume_at') if k in x}
                mark(x,'等待前置任务','执行限制')
            elif name=='等待前置任务' and x.get('resume_state'):
                mark(x,x.pop('resume_state'),'解除限制')
                x.update(x.pop('resume_info',{}))
            elif name not in ACTIVE and (not x.get('hold') or name=='待开始' and x.get('a') is not None and x['a']>now()):
                target = ready(x,activated=bool(sequential or deps or x.get('chosen') or name in ('等待前置任务','待开始','等待开始时间')))
                mark(x,target,'时间到达' if name=='等待开始时间' else '解除限制')
            elif name=='等待开始时间' and (x.get('a') is None or x['a']<=now()):
                x.pop('hold',None)
                mark(x,'待开始','时间到达')


def transition(s,x,name,result='',reason='',source='手动'):
    name = LEGACY.get(name,name)
    rows = s['rows']
    parent = next((v for v in rows if v['id']==x.get('parent')),None)
    group = children(rows,x.get('parent'))
    i = group.index(x)
    if result in ('返工','重新尝试') and ended(x):
        name,result = '正常执行',''
    if name in END and ended(x):
        raise ValueError('任务已结束，请先重新打开。')
    if name in ('成功','失败',*ACTIVE) and state(x)=='等待前置任务' and not x.get('hold'):
        raise ValueError('前置条件尚未满足。')
    if name in ('成功','失败') and any((state(v) in BLOCK or v.get('ended')) and not v.get('derived')
            for v in path({v['id']:v for v in rows},x)[:-1]):
        raise ValueError('请先解除上级任务的执行限制。')
    for field in ('derived','resume_state','resume_info','trial_skip','skip'):
        x.pop(field,None)
    x['hold'] = name in ('待安排','待开始','等待前置任务')
    if name not in END:
        if name=='等待开始时间' and (x.get('a') is None or x['a']<=now()):
            raise ValueError('请先设置未来的开始时间。')
        if ended(x) or name in ACTIVE:
            x.update(manual_open=True,chosen=True)
            x.pop('ended',None)
            if parent:
                parent.pop('ended',None)
            for k in targets(group,i):
                y = find(group,k)
                if not ended(y) and state(y) not in ACTIVE:
                    y.pop('chosen',None)
        if name==state(x):
            annotate(x,reason)
        else:
            mark(x,name,source,reason=reason)
        return
    rules = x.get('routes',{})
    result = result or name
    action,key = rules.get(result,rules.get({'失败':'未通过','取消':'已取消'}.get(result),('',None)))
    if not action and result in ('返工','重新尝试'):
        action = ACTIONS[3]
    if not action and parent and parent.get('chain') and name=='成功':
        action = ACTIONS[0]
    if name!='成功':
        x['stopped_progress'] = progress(x,rows)
    mark(x,name,source,result,reason)
    if not action:
        return
    if action in ACTIONS[4:]:
        if action==ACTIONS[4] and parent:
            parent['ended'] = True
        for y in group[i+1:]:
            if not parent and x['id'] not in y.get('deps',[]):
                continue
            if not ended(y):
                y['stopped_progress'] = progress(y,rows)
                mark(y,'取消',action)
        return
    target = x if action==ACTIONS[3] else (find(group,key) if key else next((y for y in group[i+1:] if not ended(y) and not y.get('skip')),None))
    for k in targets(group,i):
        if k!=(target or {}).get('id'):
            y = find(group,k)
            if not ended(y) and state(y) not in ACTIVE:
                y['skip'] = True
                mark(y,'跳过','未选分支')
    if target is None:
        return
    j = group.index(target)
    if j>i:
        for y in (group[i+1:j] if parent and parent.get('chain') else []):
            if not ended(y):
                y['skip'] = True
                mark(y,'跳过','未选分支')
        if name!='成功' and mode(parent)!=MODES[2]:
            x['skip'] = True
    if j<i:
        for y in group[j+1:i+1]:
            y.pop('chosen',None)
            y.pop('skip',None)
            mark(y,'等待前置任务','返工')
    if (ended(target) or state(target) in ACTIVE) and not target.get('skip') and action not in ACTIONS[2:4]:
        return
    target.update(chosen=True,hold=False)
    target.pop('skip',None)
    mark(target,ready(target,activated=True),action)


def progress(t,rows):
    if t['done']:
        return 100
    if ended(t) and 'stopped_progress' in t:
        return t['stopped_progress']
    group = [x for x in children(rows,t['id']) if state(x) not in ('取消','跳过') and not x.get('skip')]
    if mode(t)==MODES[2] and group:
        return 100 if any(x['done'] for x in group) else 0
    if t.get('progress') is not None:
        return t['progress']
    gated = {k for i in range(len(group)) for k in targets(group,i)}
    group = [x for x in group if x['id'] not in gated or x.get('chosen') or x['done']]
    return round(sum(progress(x,rows) for x in group)/len(group)) if group else 0


def reminder_nodes(rows):
    nodes = {x['id']:x for x in rows}
    for t in rows:
        if t['title']:
            off = any(state(x) in BLOCK or x.get('ended') or x.get('skip') or x['paused'] for x in path(nodes,t)[:-1])
            failed = state(t)=='失败' and mode(nodes.get(t.get('parent')))==MODES[2]
            yield dict(t,blocked=bool(t.get('blocked') or off or failed or t.get('skip')))


def insert(s,anchor,t,kind):
    rows = s['rows']
    parent = anchor['id'] if kind=='child' else anchor.get('parent')
    if parent:
        t['parent'] = parent
    if kind=='next':
        t['deps'] = [anchor['id']]
    for field in ('pos','run'):
        group = children(rows,parent,field)
        if kind=='above':
            t[field] = anchor[field]
            anchor[field] = 0
        else:
            group.insert((0 if field=='pos' else len(group)) if kind=='child' else group.index(anchor)+1,t)
            rank(group,field)
    if kind=='above':
        anchor['parent'] = t['id']
    rows.append(t)


def category_ids(rows):
    parents = {t.get('parent') for t in rows}
    return {t['id'] for t in rows if t['title'] and not t.get('parent')
            and (t.get('category') or t['id'] in parents)}


def keep_category(parent):
    if parent and not parent.get('parent'):
        parent['category'] = True


def move(s,x,p,before=None):
    rows = s['rows']
    if p in [v['id'] for v in branch(rows,x)]:
        raise ValueError('不能移入自己或下级任务。')
    if x.get('parent')!=p:
        old = children(rows,x.get('parent'))
        i = old.index(x)
        if any(a==ACTIONS[0] for y in old[max(0,i-1):i+1] for a,k in y.get('routes',{}).values()):
            raise ValueError('移动会改变“激活下一任务”目标，请先调整结果触发关系。')
        if x.get('parent'):
            keep_category(find(rows,x['parent']))
        x.pop('run',None)
        x.pop('parent',None)
        if p:
            x['parent'] = p
    group = [y for y in children(rows,p,'pos') if y is not x]
    group.insert(group.index(find(group,before)) if before else len(group),x)
    rank(group,'pos')
    normalize(rows)
    check_graph(s)


def remove(s,keys,whole):
    rows = s['rows']
    nodes = {t['id']:t for t in rows}
    for k in keys:
        keep_category(nodes.get(nodes[k].get('parent')))
    if whole:
        keys = {x['id'] for k in keys for x in branch(rows,nodes[k])}
    for t in rows:
        while t.get('parent') in keys:
            p = nodes[t.pop('parent')]
            if p.get('parent'):
                t['parent'] = p['parent']
    rows[:] = [t for t in rows if t['id'] not in keys]


def template(rows,root,external=False):
    copies = deepcopy(branch(rows,root))
    import task_resources
    task_resources.rekey(copies)
    ids = {x['id']:uuid4().hex for x in copies}
    for x in copies:
        for k in ('history','archive','prior_state','hold','pending','result','since','override','skip','progress','ended','child','anchor','state','derived','chosen','manual_open','resume_state','resume_info','first_start','finished_at','reason','reasons','end_reason','resume_at','trial_skip','stopped_progress'):
            x.pop(k,None)
        x.update(id=ids[x['id']],done=False,paused=False,later=0,created=now()//60*60)
        p = x.pop('parent',None)
        if p in ids:
            x['parent'] = ids[p]
        def remap(k):
            if k and k not in ids and not external:
                raise ValueError('模板存在外部依赖，请先解除。')
            return ids.get(k,k)
        x['deps'] = [remap(k) for k in x.get('deps',[])]
        x['routes'] = {r:[a,remap(k)] for r,(a,k) in x.get('routes',{}).items()}
    return copies


def apply_template(s,t,pattern):
    if children(s['rows'],t['id']):
        raise ValueError('请在没有下级的任务上应用模板。')
    root,*rows = template(pattern,pattern[0])
    t.update(mode=mode(root),chain=root.get('chain',False))
    for child in rows:
        if child.get('parent')==root['id']:
            child['parent'] = t['id']
    s['rows'].extend(rows)
