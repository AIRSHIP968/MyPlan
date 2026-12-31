"""工作簿内部页协议。各页仅含标准单元格，不执行公式或脚本。"""
import json
from uuid import uuid4
from openpyxl.cell import Cell

import task_resources as res

VERSION = 6
MEMOS = '便利贴'
MEMO_COLUMNS = ('记录时间','内容')
CONFIG = '_拾时配置'
REL = '_拾时关系'
DEPS = '_拾时依赖'
EVENTS = '_拾时提醒记录'
STATUS = '_拾时状态'
STATUS_FIELDS = ('reason','first_start','finished_at','since','resume_at','result','end_reason')
FLOW = '_拾时流程'
SID = '拾时表ID:'
LINKS = ('parent','pos','run','flat_pos')
HEAD = {res.SHEET:res.HEAD, STATUS:('任务ID','一级状态','具体原因','首次开始秒','实际结束秒','等待起始秒','恢复或处理秒','执行结果','结束原因'),
        REL:('任务ID','父任务ID','同级顺序','执行顺序','平铺顺序'),
        DEPS:('任务ID','前置任务ID'),
        EVENTS:('任务ID','触发时间戳','原因','待确认')}
RESERVED = {CONFIG,FLOW,*HEAD}
DEVICE = {'directory','geo','filename','recent_books','restore_points'}


def uid():
    return uuid4().hex


def check_rules(cfg):
    if not isinstance(cfg,dict):
        raise ValueError('提醒规则必须为对象')
    lead = cfg.get('before','')
    if (not isinstance(lead,str) or any(not x.isdecimal() or len(x)>8 or int(x)<1
            for x in lead.split(',') if x) or type(cfg.get('interval',1))!=int
            or not 1<=cfg.get('interval',1)<=525600):
        raise ValueError('提前提醒或逾期间隔无效')
    for name in ('start','end'):
        if name in cfg and not isinstance(cfg[name],bool):
            raise ValueError('提醒开关无效')


def check_config(cfg):
    check_rules(cfg)
    if 'memo_height' in cfg and (type(cfg['memo_height'])!=int or not 1<=cfg['memo_height']<=100000):
        raise ValueError('便利贴区域高度无效')
    if 'widget_tree' in cfg:
        from widget_options import options,TIMES,FIELDS
        from lifecycle import STATES
        from branch_colors import check_fill
        if not isinstance(cfg['widget_tree'],dict):
            raise ValueError('挂件配置必须为对象')
        opt = options(cfg)
        check_fill(opt)
        for key,minimum,maximum in [('level',0,4),('depth',1,100000),('seconds',1,86400),
                                      ('maximum',120,4000),('width',1,100000),('height',1,100000)]:
            if type(opt[key])!=int or not minimum<=opt[key]<=maximum:
                raise ValueError('挂件尺寸、层级或锁定时间无效')
        if not isinstance(opt['branches'],dict) or any(type(v)!=bool for v in opt['branches'].values()):
            raise ValueError('挂件分支配置无效')
        for key,allowed in [('states',STATES),('times',TIMES),('fields',FIELDS),('closed',None)]:
            if not isinstance(opt[key],list) or any(not isinstance(x,str) or allowed and x not in allowed for x in opt[key]):
                raise ValueError('挂件筛选配置无效')
    if type(cfg.get('opacity',90))!=int or not 0<=cfg.get('opacity',90)<=100 or cfg.get('sound',1) not in range(4):
        raise ValueError('挂件透明度或提醒声音设置无效')
    for field in ('main_rect','widget_rect'):
        if field in cfg:
            rect = cfg[field]
            if (not isinstance(rect,list) or len(rect)!=4 or any(type(x)!=int or abs(x)>100000 for x in rect)
                    or min(rect[2:])<1):
                raise ValueError('窗口尺寸或位置无效')
    if DEVICE.intersection(cfg):
        raise ValueError('工作簿不能指定设备路径或窗口坐标')
    if type(cfg.get('notes_width',350))!=int or not 0<=cfg.get('notes_width',350)<=100000:
        raise ValueError('便利贴侧栏宽度无效')
    for flag in ('main_maximized','notes_open','root_active','flat','freeze','floating','widget_roots','tree_col_1','tree_col_2','tree_col_4'):
        if flag in cfg and type(cfg[flag])!=bool:
            raise ValueError('视图开关无效：'+flag)
    for key in ('collapsed','flow_collapsed','viewer_widths','widget_fields'):
        if not isinstance(cfg.get(key,[]),list):
            raise ValueError('视图配置无效：'+key)
    for key in ('collapsed','flow_collapsed','widget_fields'):
        if not all(isinstance(x,str) for x in cfg.get(key,[])):
            raise ValueError('无效视图标识：'+key)
    for key in ('tables','root_views'):
        if not isinstance(cfg.get(key,{}),dict):
            raise ValueError('无效视图配置：'+key)
        for item in cfg.get(key,{}).values():
            if not isinstance(item,dict) or not isinstance(item.get('focus'),(type(None),str)):
                raise ValueError('聚焦任务标识无效')
            if item.get('selected') is not None and not isinstance(item['selected'],str):
                raise ValueError('选中任务标识无效')
            for field in ('closed','columns'):
                if not isinstance(item.get(field,[]),list) or not all(isinstance(v,str) for v in item.get(field,[])):
                    raise ValueError('节点或列顺序无效')
            if not isinstance(item.get('order',{}),dict) or any(type(v)!=int for v in item.get('order',{}).values()):
                raise ValueError('流程排序无效')
    for key,size in [('viewer_widths',3),('flow_widths',3),('tree_widths',5)]:
        if key in cfg and (len(cfg[key])<size or any(type(x)!=int or not 0<x<100000 for x in cfg[key])):
            raise ValueError('列宽配置无效')
    for item in cfg.get('root_views',{}).values():
        from map_layout import check
        check(item.get('layout',{}))
        if ('center' in item and 'scale' not in item) or (not .04<=item.get('scale',1)<=3 or len(item.get('center',[0,0]))!=2
                or not all(isinstance(x,(int,float)) and abs(x)<1e10 for x in item.get('center',[]))):
            raise ValueError('画布位置或比例无效')
    for item in cfg.get('tables',{}).values():
        if not isinstance(item.get('states',[]),list) or any(not isinstance(k,str) for k in item.get('states',[])):
            raise ValueError('状态筛选条件无效')
        if not isinstance(item.get('sort'),(str,type(None))) or type(item.get('desc',False))!=bool:
            raise ValueError('表格排序条件无效')
        if item.get('flat') not in (True,False,None):
            raise ValueError('视图类型无效')
        if type(item.get('zoom',100))!=int or not 70<=item.get('zoom',100)<=180 or not isinstance(item.get('query',''),str):
            raise ValueError('表格缩放或筛选配置无效')


def append(ws,values):
    row = []
    for v in values:
        if isinstance(v,str):
            cell = Cell(ws,value=v)
            cell.data_type = 's'
            row.append(cell)
        else:
            row.append(v)
    ws.append(row)


def internal(wb,name,header):
    ws = wb.create_sheet(name)
    ws.sheet_state = 'hidden'
    append(ws,header)
    return ws


def chunks(ws,obj):
    text = json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    for i in range(0,len(text),14000):
        append(ws,['#'+text[i:i+14000]])


def unpack(ws):
    parts = [v for v in ws['A'][1:]]
    if not parts or any(not isinstance(c.value,str) or not c.value.startswith('#') for c in parts):
        raise ValueError(ws.title+' 数据分片缺失或损坏')
    return decode(''.join(c.value[1:] for c in parts))


def decode(text):
    def unique(pairs):
        result = dict(pairs)
        if len(result)!=len(pairs):
            raise ValueError('内部记录存在重复字段')
        return result
    def invalid(value):
        raise ValueError('无效数值：'+value)
    return json.loads(text,object_pairs_hook=unique,parse_constant=invalid)


def write(wb,book,directory):
    data = book[0].get('workspace',{})
    cfg = data.get('settings',{})
    check_config(cfg)
    ws = internal(wb,CONFIG,['Shishi.Workbook',VERSION])
    chunks(ws,{k:v for k,v in data.items() if k not in ('events','memos')})
    pages = {k:internal(wb,k,header) for k,header in HEAD.items()}
    from lifecycle import PRIMARY,state
    for s in book:
        for t in s['rows']:
            for order,r in enumerate(t.get('resources',[])):
                append(pages[res.SHEET],[r['id'],t['id'],r['kind'],r['name'],res.stored(r,directory),
                                         order,int(r['default']),int(r['share'])])
            append(pages[STATUS],[t['id'],PRIMARY[state(t)],*(t.get(k) or None for k in STATUS_FIELDS)])
            append(pages[REL],[t['id'],*(t.get(k) for k in LINKS)])
            for dep in t.get('deps',[]):
                append(pages[DEPS],[t['id'],dep])
    for event in data.get('events',[]):
        append(pages[EVENTS],event)


def header(wb):
    if CONFIG not in wb.sheetnames:
        if any(k in wb.sheetnames for k in HEAD):
            raise ValueError('缺少工作簿版本页，禁止改写。')
        return None
    ws = wb[CONFIG]
    if ws['A1'].value!='Shishi.Workbook' or ws['B1'].value not in (2,3,4,5,VERSION):
        raise ValueError('工作簿结构版本无法识别，请使用对应版本的软件。')
    required = RESERVED-{STATUS} if ws['B1'].value==2 else RESERVED
    if ws['B1'].value<5:
        required = required-{res.SHEET}
    if not required.issubset(wb.sheetnames):
        raise ValueError('工作簿内部页缺失，已阻止覆盖。')
    data = unpack(ws)
    if not isinstance(data,dict) or 'events' in data or 'memos' in data:
        raise ValueError('配置结构无效或重复记录了提醒事件')
    if ws['B1'].value>=6:
        token = data.get('book_id')
        if not isinstance(token,str) or len(token)!=32 or any(c not in '0123456789abcdef' for c in token):
            raise ValueError('缺少有效的拾时工作簿标识。')
    check_config(data.get('settings',{}))
    return data


def lines(wb,name):
    ws = wb[name]
    if tuple(c.value for c in ws[1])!=HEAD[name]:
        raise ValueError(name+' 表头错误')
    for row in ws.iter_rows(min_row=2):
        values = [c.value for c in row]
        if any(c.data_type=='f' for c in row):
            raise ValueError(name+' 不能包含公式')
        if any(v is not None for v in values):
            yield values


def restore(wb,book,data,directory):
    tasks = {t['id']:t for s in book for t in s['rows']}
    seen = set()
    removed = {}
    for key,*values in lines(wb,REL):
        if not isinstance(key,str) or not key or key in seen:
            raise ValueError('关系表任务 ID 重复或为空')
        seen.add(key)
        if key not in tasks:
            removed[key] = dict(zip(LINKS,values))
            continue
        for field,v in zip(LINKS,values):
            if v is None:
                continue
            if field=='parent' and not isinstance(v,str):
                raise ValueError('父任务 ID 应为文本')
            if field!='parent' and (type(v)!=int or v<0):
                raise ValueError('排序值必须为非负整数')
            tasks[key][field] = v
    for t in tasks.values():
        if t.pop('linked',False) and t['id'] not in seen:
            raise ValueError('缺少任务关系记录：'+t['title'])
    for key,dep in lines(wb,DEPS):
        if key not in seen or not dep:
            raise ValueError('依赖表存在无效任务 ID')
        (tasks[key] if key in tasks else removed[key]).setdefault('deps',[]).append(dep)
    if wb[CONFIG]['B1'].value>=3:
        status_ids = set()
        for key,primary,*values in lines(wb,STATUS):
            if key not in seen or key in status_ids:
                raise ValueError('状态页任务 ID 缺失或重复')
            status_ids.add(key)
            target = tasks[key] if key in tasks else removed[key]
            for field,val in zip(STATUS_FIELDS,values):
                if val is None:
                    continue
                if field in ('first_start','finished_at','since','resume_at'):
                    if type(val)!=int or not 0<=val<253402214400:
                        raise ValueError('状态页时间应为有效的 Unix 秒')
                elif not isinstance(val,str):
                    val = str(val)
                target[field] = val
        if seen-status_ids:
            raise ValueError('缺少状态页记录，已阻止覆盖')
    if wb[CONFIG]['B1'].value>=5:
        res.restore(lines(wb,res.SHEET),tasks,removed,directory)
    events = data['events'] = []
    pairs = set()
    for event in lines(wb,EVENTS):
        key,stamp,reason,pending = event
        if (key not in seen or type(stamp)!=int or not isinstance(reason,str)
                or pending not in (0,1) or (key,stamp) in pairs):
            raise ValueError('提醒记录无效或重复')
        pairs.add((key,stamp))
        if key in removed:
            removed[key].setdefault('events',[]).append(event)
        else:
            events.append(event)
    if removed:
        data.setdefault('removed',[]).append(removed)
        book[0]['needs_ids'] = True
    book[0]['workspace'] = data
    return removed

