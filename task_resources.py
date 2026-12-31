"""每条资源只归属于一个任务。内存用绝对路径，按写入位置换算相对路径。"""
import os
import re
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from uuid import uuid4

SHEET = '_拾时资源'
HEAD = ('资源ID','所属任务ID','资源类型','资源名称','地址','排列顺序','是否默认','向下共享')
WEB,FILE,FOLDER,NETWORK = '网页','文件','文件夹','共享路径'
KINDS = (WEB,FILE,FOLDER,NETWORK)


def key(address):
    if address.lower().startswith(('http://','https://')):
        u = urlsplit(address)
        return (u.scheme,u.netloc.lower(),u.path or '/',u.query,u.fragment)
    return os.path.normcase(os.path.normpath(address))


def check(a,kind):
    if not isinstance(a,str) or not a or len(a)>32767 or re.search(r'[\x00-\x1f\x7f]',a):
        raise ValueError('资源地址为空、过长或含控制字符。')
    if kind==WEB:
        u = urlsplit(a)
        private = {'password','passwd','pwd','access_token','refresh_token','sessionid','jsessionid'}
        if any(k.casefold() in private and v for k,v in parse_qsl(u.query)):
            raise ValueError('请先移除网址中的密码或登录凭据。')
        if (not a.lower().startswith(('http://','https://')) or not u.hostname or '@' in u.netloc
                or '\\' in a or re.search(r'\s',a) or '%' in u.netloc or u.port==0):
            raise ValueError('请输入不含用户名、密码的完整 HTTP 或 HTTPS 网址。')
    elif (kind not in KINDS or not Path(a).is_absolute() or re.search(r'["<>|?*]',a)
          or a.startswith('\\\\.\\') or ':' in a[2:] or Path(a).is_reserved()):
        raise ValueError('请选择文件、文件夹、网络共享路径或 HTTP(S) 网址。')


def make(address,kind=None,name=None):
    a = address.strip().strip('"')
    if a.lower().startswith(('http://','https://')):
        kind = kind or WEB
    if kind!=WEB:
        a = a.replace('/','\\')
        check(a,kind or FILE)
        a = os.path.normpath(a)
        if a[1:2]==':':
            a = a[0].upper()+a[1:]
        if not kind:
            kind = NETWORK if a.startswith('\\\\') else FOLDER if Path(a).is_dir() else FILE
    check(a,kind)
    label = urlsplit(a).hostname if kind==WEB else Path(a).name
    return dict(id=uuid4().hex,kind=kind,address=a,name=name or label or a,default=False,share=False)


def validate(t,ids):
    rows = t.get('resources',[])
    if 'location' in t:
        raise ValueError('旧关联未正确迁移。')
    if not isinstance(rows,list):
        raise ValueError('资源列表无效')
    seen = set()
    defaults = 0
    for r in rows:
        if not isinstance(r,dict) or set(r)!={'id','kind','name','address','default','share'}:
            raise ValueError('资源字段不完整')
        check(r['address'],r['kind'])
        k = key(r['address'])
        if (not isinstance(r['id'],str) or not r['id'].strip() or r['id'] in ids or
            not isinstance(r['name'],str) or not r['name'].strip() or k in seen or
            len(r['name'].encode('utf-16-le'))>65534 or re.search(r'[\x00-\x1f]',r['name']) or
            type(r['share'])!=bool or type(r['default'])!=bool):
            raise ValueError('资源 ID、名称、地址重复或标记无效：'+t['title'])
        ids.add(r['id'])
        seen.add(k)
        defaults += r['default']
    hidden = t.get('hidden_resources',[])
    if (not isinstance(hidden,list) or any(not isinstance(x,str) for x in hidden)
        or not isinstance(t.get('preferred_resource',''),str)
        or defaults+bool(t.get('preferred_resource'))>1):
        raise ValueError('资源隐藏或默认设置无效')


def entries(index,t,include_hidden=False):
    if not t:
        return []
    hidden = set(t.get('hidden_resources',[]))
    seen,visited = set(),set()
    result = []
    source = t
    while source and source['id'] not in visited:
        visited.add(source['id'])
        own = source is t
        for r in source.get('resources',[]):
            if not own and not r['share']:
                continue
            masked = not own and r['id'] in hidden
            address = key(r['address'])
            if (masked and not include_hidden) or address in seen:
                continue
            if not masked:
                seen.add(address)
            result.append((source,r,masked))
        source = index.get(source.get('parent'))
    return result


def visible(index,t):
    return [r for _,r,_ in entries(index,t)]


def default(t,rows):
    return next((r for r in rows if r['id']==t.get('preferred_resource') or
                 (r['default'] and r in t.get('resources',[]))),None)


def add(t,items):
    seen = {key(r['address']) for r in t.get('resources',[])}
    added = 0
    for r in items:
        address = key(r['address'])
        if address not in seen:
            t.setdefault('resources',[]).append(r)
            seen.add(address)
            added += 1
    if not added:
        raise ValueError('该任务已关联所选资源。')
    return added


def migrate(book):
    names = {tab['name'] for tab in book}
    for tab in book:
        if tab['name']==SHEET:
            n = 1
            while f'{SHEET}（任务{n}）' in names:
                n += 1
            tab['name'] = f'{SHEET}（任务{n}）'
            tab['renamed_resource'] = True
        for t in [*tab['rows'],*(row for pattern in tab.get('templates',{}).values() for row in pattern)]:
            if 'location' in t:
                add(t,[make(t.pop('location'))])
                tab['upgrade_status'] = tab['needs_ids'] = True


def rekey(rows):
    ids = {r['id']:uuid4().hex for t in rows for r in t.get('resources',[])}
    for t in rows:
        if t.get('resources'):
            t['resources'] = [dict(r,id=ids[r['id']]) for r in t['resources']]
        if 'hidden_resources' in t:
            t['hidden_resources'] = [ids.get(k,k) for k in t['hidden_resources']]
        if 'preferred_resource' in t:
            k = t['preferred_resource']
            t['preferred_resource'] = ids.get(k,k)


def stored(r,directory):
    a = r['address']
    if r['kind']==WEB or a.startswith('\\\\'):
        return a
    try:
        return os.path.relpath(a,directory)
    except ValueError:
        return a


def restore(lines,tasks,removed,directory):
    grouped = {}
    for rid,owner,kind,name,address,order,flag,share in lines:
        if (owner not in tasks and owner not in removed or type(order)!=int or order<0 or
                flag not in (0,1) or share not in (0,1) or not isinstance(address,str)
                or not address or kind not in KINDS):
            raise ValueError('资源关系页有无效的任务、地址、类型、顺序或开关。')
        group = grouped.setdefault(owner,{})
        if order in group:
            raise ValueError('同一任务的资源顺序重复。')
        if kind!=WEB and not Path(address).is_absolute():
            if Path(address).drive or Path(address).root or ':' in address:
                raise ValueError('资源相对路径无效。')
            address = os.path.abspath(os.path.join(directory,address))
        group[order] = dict(id=rid,kind=kind,name=name,address=address,default=bool(flag),share=bool(share))
    for owner,rows in grouped.items():
        target = tasks[owner] if owner in tasks else removed[owner]
        target['resources'] = [rows[i] for i in sorted(rows)]
