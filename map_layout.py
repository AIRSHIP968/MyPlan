"""树根视图的逻辑坐标、可选配置及紧凑排布。无业务数据写入。"""
import re
from copy import deepcopy

MODES = ('向右展开','向左展开','双向展开','自上而下','自由布局')
RIGHT,LEFT,BOTH,DOWN,FREE = MODES
FIELDS = (('size','节点大小',80,150),('font','字体大小',10,26),
          ('horizontal','水平间距',16,180),('vertical','垂直间距',4,100),
          ('branch','分支间距',8,160),('length','连接线长度',12,180))
DENSITIES = {'紧凑':(100,13,24,6,14,32),'标准':(110,14,32,10,20,46),'宽松':(125,15,46,18,30,66)}


def preset(name):
    return {key:value for (key,*_),value in zip(FIELDS,DENSITIES[name])}


def settings(saved):
    result = dict(mode=BOTH,density='紧凑',simple=False,positions={},automatic={},colors={})
    result.update(deepcopy(saved))
    return dict(preset(result['density']),**result)


def check(saved):
    if not isinstance(saved,dict) or saved.get('density','紧凑') not in tuple(DENSITIES):
        raise ValueError('树根布局密度无效')
    if saved.get('mode',BOTH) not in MODES or type(saved.get('simple',False))!=bool:
        raise ValueError('树根布局模式无效')
    for key,label,lo,hi in FIELDS:
        if key in saved and (type(saved[key])!=int or not lo<=saved[key]<=hi):
            raise ValueError('树根视图'+label+'无效')
    for field in ('positions','automatic','colors'):
        values = saved.get(field,{})
        if not isinstance(values,dict):
            raise ValueError('树根节点配置无效')
        for key,value in values.items():
            if not isinstance(key,str) or key=='@draft':
                raise ValueError('树根节点标识无效')
            if field=='colors':
                if not isinstance(value,str) or not re.fullmatch('#[0-9a-fA-F]{6}',value):
                    raise ValueError('树根分支颜色无效')
            elif (not isinstance(value,list) or len(value)!=4
                  or not all(type(n) in (int,float) and abs(n)<1e9 for n in value[:2])
                  or type(value[2])!=int or value[2] not in (-1,0,1) or type(value[3])!=bool):
                raise ValueError('树根节点坐标、方向或手动标记无效')


def gap(cfg,down):
    # 水平/垂直留白与连接段共用一部分空间。
    return max(18,cfg['length']+cfg['vertical' if down else 'horizontal']-(6 if down else 24))


def arrange(nodes,parents,root,cfg,side=None):
    """仅使用可见节点。先求每棵子树横截面，再在父节点两侧分配连续区间。"""
    from PySide6.QtCore import QPointF
    mode = cfg['mode']
    down = mode==DOWN if side is None else side==0
    children = {k:[] for k in parents}
    for k,parent in parents.items():
        if parent in children:
            children[parent].append(k)
    order = [root]
    for k in order:
        order.extend(children[k])
    cross = cfg['horizontal' if down else 'vertical']
    span,half,reach = {},{},{}
    distance = gap(cfg,down)
    for k in reversed(order):
        rect = nodes[k].rect
        half[k] = (rect.height() if down else rect.width())/2
        group = children[k]
        inner = sum(span[x] for x in group)+max(0,len(group)-1)*cross
        span[k] = max(inner,rect.width() if down else rect.height())
        reach[k] = 2*half[k]+max((distance+reach[x] for x in group),default=0)
    sides = {root:side if side is not None else (0 if down else -1 if mode==LEFT else 1)}
    loads = {-1:0,1:0}
    if side is None and mode in (BOTH,FREE):
        # 优先放大分支，保持两侧各自原有的同级显示序。
        for child in sorted(children[root],key=lambda x:-span[x]*reach[x]):
            s = 1 if loads[1]<=loads[-1] else -1
            sides[child] = s
            loads[s] += (span[child]+cfg['branch'])*reach[child]**.5
    pos = {root:QPointF()}
    for k in order:
        groups = {}
        for child in children[k]:
            s = sides.setdefault(child,sides[k])
            groups.setdefault(s,[]).append(child)
        space = max(cfg['branch'],cross) if k==root and side is None else cross
        for s,group in groups.items():
            offset = -(sum(span[x] for x in group)+space*(len(group)-1))/2
            for child in group:
                along = half[k]+distance+half[child]
                across = offset+span[child]/2
                pos[child] = pos[k]+(QPointF(across,along) if down else QPointF(s*along,across))
                offset += span[child]+space
    return pos,sides
