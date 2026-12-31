"""树根与挂件共用的分支色板。挂件透明度相对于未填充的背景。"""
from colorsys import hls_to_rgb
from functools import lru_cache
import re

PALETTE = (('#d8eee8','#217263'),('#dee9fc','#3968ae'),('#fbe9d5','#aa642d'),
           ('#ebe5fa','#7653aa'),('#f7e1e8','#a54965'),('#e4eed6','#567739'))

TONES = tuple(ink for _,ink in PALETTE)+('#288b9c',)
NAMES = ('浅绿','浅蓝','浅橙','浅紫','浅粉','草绿','青色')
MODES = ('无背景填充','统一颜色','按一级分类分色','按任务分支分色')
LEGACY = dict(zip(('无填充','统一色系填充','按一级任务分支填充','自定义填充'),
                  (MODES[0],MODES[1],MODES[3],MODES[3])))
# 色板为混合前的基色。相邻位置交替冷暖或明度，背景再按比例混入近白底。
FAMILIES = ('蓝绿色系','紫粉色系','暖色系','自然色系')
THEMES = ('#429fa9','#a37aca','#e4994d','#829b4e')
SHADES = (
    (('薄荷绿','#31bb83'),('天空蓝','#4598ed'),('湖水绿','#10a5b5'),('雾霾蓝','#637ba9')),
    (('薰衣草紫','#9671d5'),('樱花粉','#f297ba'),('丁香紫','#bd76c5'),('豆沙粉','#c26b81')),
    (('杏黄色','#dc9837'),('蜜桃橙','#f58c74'),('奶油黄','#f2da65'),('珊瑚色','#cf6051')),
    (('鼠尾草绿','#629e89'),('浅卡其色','#c3aa57'),('青草绿','#80b755'),('亚麻色','#c28c6c')),
)


def check_fill(opt):
    def valid(color):
        return isinstance(color,str) and re.fullmatch('#[0-9a-fA-F]{6}',color)
    strength = opt['fill_strength']
    colors = opt['branch_colors']
    if (opt['fill_mode'] not in MODES or type(strength)!=int or not 0<=strength<=160
            or not valid(opt['fill_color']) or not isinstance(colors,dict)
            or any(not isinstance(k,str) or not k.strip() or not valid(v) for k,v in colors.items())):
        raise ValueError('挂件背景填充模式、强度或分支颜色无效')
    for field,allowed in [('families',FAMILIES),('color_slots',range(4))]:
        entries = opt[field]
        if not isinstance(entries,dict) or any(
                not isinstance(k,str) or not k.strip() or v not in allowed
                or field=='color_slots' and type(v)!=int for k,v in entries.items()):
            raise ValueError('挂件主题色系或分支色号无效')


def automatic(i):
    if i<len(TONES):
        return TONES[i]
    rgb = hls_to_rgb((i*.61803398875)%1,.45,.38)
    return '#%02x%02x%02x'%tuple(round(x*255) for x in rgb)


@lru_cache(maxsize=512)
def distance(a,b):
    return sum((int(a[i:i+2],16)-int(b[i:i+2],16))**2 for i in (1,3,5))


def distribute(keys,palette,slots,pinned,parent_color=None):
    """保留已有色号。只给新分支和冲突分支找空位，兼顾右邻的已选颜色。"""
    chosen = {}
    previous = None
    for i,key in enumerate(keys):
        if key in pinned:
            color = pinned[key]
        else:
            neighbors = [previous] if previous else []
            right = keys[i+1] if i+1<len(keys) else None
            if right in pinned:
                neighbors.append(pinned[right])
            elif right in slots and (key not in slots or previous and
                                     distance(previous,palette[slots[key]])<60**2):
                neighbors.append(palette[slots[right]])
            preferred = slots.get(key,i%4)
            def score(j):
                color = palette[j]
                contrast = min((distance(color,n) for n in neighbors),default=100000)
                return (min(contrast,60**2),j==preferred and key in slots,
                        color!=parent_color,j==preferred,contrast,-((j-i)%4))
            slot = max(range(4),key=score)
            slots[key] = slot
            color = palette[slot]
        chosen[key] = previous = color
    return chosen


def assign(tree,opt,visible=None):
    """全树分配或筛选投影。始终返回独立副本，不在绘制时写回临时色。"""
    groups,order = tree
    slots = dict(opt['color_slots'])
    manual = opt['branch_colors']
    families = opt['families']
    def branches(parent):
        return [t['id'] for t in groups[parent] if (parent is None or groups[t['id']])
                and (visible is None or t['id'] in visible)]
    roots = branches(None)
    pinned = {k:THEMES[FAMILIES.index(families[k])] for k in roots if k in families}
    pinned.update({k:manual[k] for k in roots if k in manual})
    colors = distribute(roots,THEMES,slots,pinned)
    family = {k:min(range(4),key=lambda j:distance(colors[k],THEMES[j])) for k in roots}
    for t,depth in order:
        key = t['id']
        if visible is not None and key not in visible:
            continue
        if depth>1:
            parent = t['parent']
            family[key] = family[parent]
            colors.setdefault(key,colors[parent])
        if groups[key]:
            palette = [color for _,color in SHADES[family[key]]]
            colors.update(distribute(branches(key),palette,slots,manual,colors[key]))
    return slots,family,colors


def display_colors(tree,opt,visible):
    if opt['fill_mode']==MODES[0] or not opt['fill_strength']:
        return {}
    if opt['fill_mode']==MODES[1]:
        return dict.fromkeys(visible,opt['fill_color'])
    _,_,colors = assign(tree,opt,visible)
    if opt['fill_mode']==MODES[2]:
        for t,depth in tree[1]:
            if depth>1 and t['id'] in visible:
                colors[t['id']] = colors[t['parent']]
    return colors
