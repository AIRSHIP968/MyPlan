"""可见单元格保存任务业务值，隐藏列保存稳定 ID 和规则。"""
import flow
import portable as schema
import task_resources as res
import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, date
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter as letter
from openpyxl.formatting.rule import CellIsRule
from tasks import new, PRIORITIES, UNITS, boundary, now, status, GROUPS, alarm_text, parse_alarms

NAME = '我的计划.xlsx'
FIELDS = {'title':'任务名称','owner':'所属任务','a':'开始时间','b':'截止时间',
          'phase':'状态','priority':'重要程度','notes':'备注',
          'remaining':'时间信息','elapsed':'时间消耗','alarms':'提醒时间'}
LEGACY_COLUMNS = {'所属任务','时间消耗'}
DEFAULT_COLUMNS = [c for c in FIELDS.values() if c not in LEGACY_COLUMNS]
WIDTHS = [145,96,146,146,122,95,153,128,90,195]
COMPUTED = ('时间信息','时间消耗')
ID, META = '拾时任务ID','拾时属性'
CODE = '拾时层级编号'


def hierarchy(rows):
    """按同级显示序生成派生编号，不依赖当前筛选、工作表行号或执行顺序。"""
    groups = {}
    for t in rows:
        if t['title'].strip():
            groups.setdefault(t.get('parent'),[]).append(t)
    codes = {}
    stack = [(None,'')]
    while stack:
        parent,prefix = stack.pop()
        group = sorted(groups.get(parent,()),key=lambda t:(t.get('pos',10**12),t['id']))
        for n,t in enumerate(group,1):
            code = prefix+str(n)
            k = t['id']
            if k in codes:
                raise ValueError('层级中存在重复任务。')
            codes[k] = code
            if k in groups:
                stack.append((k,code+'.'))
    if len(codes)!=sum(map(len,groups.values())):
        raise ValueError('任务层级存在无效父级或循环。')
    return codes
UNSUPPORTED = '工作簿含不支持的结构，已阻止自动改写。'


class Unsupported(ValueError):
    pass


def sheet(name='我的计划',rows=None):
    return dict(sid=schema.uid(),name=name,rows=rows or [],columns=DEFAULT_COLUMNS.copy(),
                widths=dict(zip(FIELDS.values(),WIDTHS)),rules={})


def encode(x):
    return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def digest(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return ''


def parse_date(value,end):
    if isinstance(value,datetime):
        return int(value.timestamp()),'分钟'
    if isinstance(value,date):
        value = value.isoformat()
    text = str(value).strip().replace('/','-').replace('T',' ').rstrip('时')
    for unit,fmt in [('月','%Y-%m'),('日','%Y-%m-%d'),('小时','%Y-%m-%d %H'),
                     ('分钟','%Y-%m-%d %H:%M'),('分钟','%Y-%m-%d %H:%M:%S')]:
        try:
            dt = datetime.strptime(text,fmt)
        except ValueError:
            continue
        if 1971 <= dt.year <= 9900:
            return boundary(int(dt.timestamp()),unit,end),unit
    raise ValueError('时间格式示例：2027-03、2027-03-01、2027-03-01 09:30')


def attributes(t):
    attrs = {k:v for k,v in t.items() if k not in
                   ('title','notes','a','b','alarms','priority','id','extra','done','phase','height','resources','steps','archive','history','deps','formats','styles',*schema.LINKS,*schema.STATUS_FIELDS)}
    attrs['linked'] = True
    # 显式状态与按时间计算的状态不同。可见单元格始终为用户编辑入口。
    attrs['explicit'] = bool(attrs.pop('state',None))
    # 仅作外部编辑检测，不能覆盖可见状态。
    attrs['status_hint'] = flow.STATES.index(flow.state(t))
    if any(k in t for k in ('steps','history','archive')):
        attrs['has_flow_data'] = True
    return encode(attrs)


def validate(book):
    ids, names, sheets = set(),set(),set()
    resource_ids = set()
    names.update(schema.RESERVED)
    names.add(schema.MEMOS)
    if not book:
        raise ValueError('至少需要一个工作表')
    for s in book:
        name = s['name']
        sid = s.setdefault('sid',schema.uid())
        if not isinstance(sid,str) or not re.fullmatch('[a-f0-9]{32}',sid) or sid in sheets:
            raise ValueError('工作表 ID 无效或重复')
        sheets.add(sid)
        if (not name.strip() or len(name)>31 or re.search(r"[\\/*?:\[\]]",name)
                or name.casefold() in names or name.startswith("'") or name.endswith("'")):
            raise ValueError('工作表名称重复或无效，最长 31 个字符。')
        names.add(name.casefold())
        cols = s['columns']
        if (len(cols)!=len(set(cols)) or not set(DEFAULT_COLUMNS).issubset(cols)
                or ID in cols or META in cols or CODE in cols or any(not isinstance(c,str) or c.startswith(schema.SID) or not c.strip() for c in cols)):
            raise Unsupported(UNSUPPORTED+' 请检查字段和重复列名。')
        flow.check_graph(s)
        for pattern in s.get('templates',{}).values():
            flow.check_graph({'rows':pattern})
        for t in s['rows']:
            if not t['id'] or t['id'] in ids:
                raise Unsupported('任务 ID 缺失或重复，已阻止覆盖。')
            ids.add(t['id'])
            res.validate(t,resource_ids)
            if not isinstance(t['id'],str) or not t['id'].strip() or t['id']=='@draft':
                raise ValueError('任务 ID 无效')
            if not isinstance(t.get('deps',[]),list) or not isinstance(t.get('routes',{}),dict):
                raise ValueError('依赖或执行规则格式无效')
            if type(t['repeat'])!=int or t['repeat'] not in (0,1,2,3) or t.get('state',flow.STATES[0]) not in flow.STATES:
                raise ValueError('重复周期或执行状态无效')
            if (not isinstance(t['paused'],bool) or any(type(t[k])!=int for k in ('created','later'))
                    or any(t.get(k+'_unit') not in UNITS for k in ('a','b'))):
                raise ValueError('提醒开关、时间或时间精度无效')
            if t.get('custom') is not None:
                schema.check_rules(t['custom'])
                if not {'before','interval','start','end'}.issubset(t['custom']):
                    raise ValueError('自定义提醒字段不完整')
            if not 0<=t.get('progress',0)<=100 or any(type(m)!=int or m not in range(4) or type(a)!=int or not 0<=a<253402214400 for a,m in t.get('follow',[])):
                raise ValueError('进度或跟进时间无效')
            if t['a'] is not None and t['b'] is not None and t['b']<t['a']:
                raise ValueError('截止时间不得早于开始时间，可按 F2 同时修改。')
            if t.get('priority','一般') not in PRIORITIES:
                raise ValueError('重要程度请选择重要、一般或相对不重要。')
            if t['b'] is not None and t.get('b_unit')=='月' and t['repeat'] in (1,2):
                raise ValueError('每天或每周重复的任务，截止时间至少需精确到日。')
            for v in [t['title'],t['notes'],attributes(t),*t.get('extra',{}).values()]:
                if isinstance(v,str) and (len(v)>32767 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',v)):
                    raise ValueError('单元格过长或含非法字符。')


def value(t,col,owners):
    if col in COMPUTED:
        _,_,remaining,fraction = status(t,now())
        return remaining if col=='时间信息' else ('' if fraction is None else f'{int(fraction*100)}%')
    if col=='所属任务':
        return owners.get(t.get('parent'),'')
    if col=='状态':
        return flow.label(t)
    if col=='提醒时间':
        return alarm_text(t)
    if col in ('开始时间','截止时间'):
        stamp = t['a' if col=='开始时间' else 'b']
        return datetime.fromtimestamp(stamp) if stamp is not None else None
    if col=='重要程度':
        return t.get('priority','一般')
    if col=='任务名称':
        return t['title']
    if col=='备注':
        return t['notes']
    return t.get('extra',{}).get(col,'')


FLOW_MARK = 'Shishi.Flow.v1'


def payload(book):
    return {s['sid']:{'templates':s.get('templates',{}),
            'tasks':{t['id']:{k:t[k] for k in ('steps','archive','history') if k in t}
                     for t in s['rows'] if any(k in t for k in ('steps','archive','history'))}}
            for s in book}


MEMO_TIME = '%Y-%m-%d %H:%M:%S'


def check_memo(text):
    if not isinstance(text,str) or not text.strip():
        raise ValueError('便利贴内容不能为空。')
    if len(text.encode('utf-16-le'))>65534 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',text):
        raise ValueError('内容超过 Excel 单元格长度限制或含有非法字符，请分段或修改。')


def write_memos(wb,records):
    ws = wb.create_sheet(schema.MEMOS)
    ws.append(schema.MEMO_COLUMNS)
    ws.freeze_panes = 'A2'
    ws.column_dimensions['A'].width = 24
    ws.column_dimensions['B'].width = 74
    for c in ws[1]:
        c.fill = PatternFill('solid',fgColor='235C53')
        c.font = Font(b=True,color='FFFFFF')
    for i,(stamp,text) in enumerate(records,2):
        check_memo(text)
        a = ws.cell(i,1,datetime.strptime(stamp,MEMO_TIME))
        a.number_format = 'yyyy-mm-dd hh:mm:ss'
        a.alignment = Alignment(vertical='top')
        b = ws.cell(i,2,text)
        b.data_type = 's'
        b.number_format = '@'
        b.alignment = Alignment(wrap_text=True,vertical='top')


def read_memos(ws):
    if (tuple(c.value for c in ws[1])!=schema.MEMO_COLUMNS or ws.merged_cells or
            ws.protection.sheet or ws.data_validations.count):
        raise Unsupported('便利贴工作表结构异常，请保留记录时间和内容两列。')
    records = []
    for i,(a,b) in enumerate(ws.iter_rows(min_row=2),2):
        if a.value is None and b.value is None:
            continue
        if b.data_type=='f' or a.data_type=='f' or b.comment or a.comment or b.hyperlink or a.hyperlink:
            raise Unsupported(f'便利贴第 {i} 行含公式、链接或批注，请改用纯文本。')
        try:
            stamp = a.value if isinstance(a.value,datetime) else datetime.strptime(a.value,MEMO_TIME)
            check_memo(b.value)
        except (ValueError,TypeError) as exc:
            raise Unsupported(f'便利贴第 {i} 行的时间或内容无效。') from exc
        records.append([stamp.strftime(MEMO_TIME),b.value])
    return records


def reserve_memo_name(book):
    # 早期版本允许用户将普通任务表命名为“便利贴”。
    names = {s['name'] for s in book}
    for tab in book:
        if tab['name']==schema.MEMOS:
            n = 1
            while f'便利贴（任务{n}）' in names:
                n += 1
            tab['name'] = f'便利贴（任务{n}）'
            tab['renamed_memo'] = True


def render(book,path):
    validate(book)
    book[0].setdefault('workspace',{}).setdefault('book_id',schema.uid())
    wb = Workbook()
    wb.remove(wb.active)
    for s in book:
        ws = wb.create_sheet(s['name'])
        cols = s['columns']
        owners = {t['id']:t['title'] for t in s['rows']}
        ws.freeze_panes = s.get('freeze_panes','A2')
        codes = hierarchy(s['rows'])
        ws.append(cols+[ID,META,schema.SID+s['sid'],CODE])
        ws.row_dimensions[1].height = 22
        for cell in ws[1]:
            cell.data_type = 's'
            cell.fill = PatternFill('solid',fgColor='235C53')
            cell.font = Font(b=True,color='FFFFFF')
        for j,col in enumerate(cols,1):
            ws.column_dimensions[letter(j)].width = s['widths'].get(col,120)/7
            # 旧表保留原列位置，避免自定义公式引用错位。
            if col in LEGACY_COLUMNS or col in s.get('hidden',[]):
                ws.column_dimensions[letter(j)].hidden = True
            if col in s['rules']:
                ws.conditional_formatting.add(f'{letter(j)}2:{letter(j)}1048576',
                    CellIsRule(operator='greaterThan',formula=[str(s['rules'][col])],
                               fill=PatternFill('solid',fgColor='FFE4AA')))
        for j in (len(cols)+1,len(cols)+2,len(cols)+3,len(cols)+4):
            ws.column_dimensions[letter(j)].hidden = True
        ws.auto_filter.ref = f'A1:{letter(len(cols)+4)}{len(s["rows"])+1}'
        for i,t in enumerate(s['rows'],2):
            if 'height' in t:
                ws.row_dimensions[i].height = t['height']*.75
            for j,col in enumerate(cols,1):
                if not t['title'].strip() and col in (*COMPUTED,'开始时间','截止时间','状态','重要程度'):
                    continue
                v = value(t,col,owners)
                if (v is None and not t.get('styles',{}).get(col) and col not in t.get('formats',{})) or (col=='时间消耗' and v==''):
                    continue
                cell = ws.cell(i,j,v)
                if isinstance(v,str) and (col in FIELDS.values() or col in t.get('literal',[]) or not v.startswith('=')):
                    cell.data_type = 's'
                if col=='时间消耗':
                    a,b = [letter(cols.index(c)+1)+str(i) for c in ('开始时间','截止时间')]
                    cell.value = f'=IF(COUNT({a},{b})<2,"",IF({a}={b},--(NOW()>={b}),MAX(0,MIN(1,(NOW()-{a})/({b}-{a})))))'
                    cell.number_format = '0%'
                if isinstance(v,datetime):
                    unit = t.get('a_unit' if col=='开始时间' else 'b_unit','分钟')
                    cell.number_format = {'月':'yyyy-mm','日':'yyyy-mm-dd',
                                          '小时':'yyyy-mm-dd hh"时"','分钟':'yyyy-mm-dd hh:mm'}[unit]
                style = t.get('styles',{}).get(col,{})
                if col in t.get('formats',{}):
                    cell.number_format = t['formats'][col]
                color = PRIORITIES[v] if col=='重要程度' else '#26354A'
                cell.font = Font(b=style.get('bold',False),color=style.get('fg',color)[1:])
                if style.get('bg'):
                    cell.fill = PatternFill('solid',fgColor=style['bg'][1:])
            ws.cell(i,len(cols)+1,t['id']).data_type = 's'
            ws.cell(i,len(cols)+2,attributes(t))
            if t['id'] in codes:
                c = ws.cell(i,len(cols)+4,codes[t['id']])
                c.data_type = 's'
                c.number_format = '@'
    write_memos(wb,book[0].get('workspace',{}).get('memos',[]))
    schema.chunks(schema.internal(wb,schema.FLOW,[FLOW_MARK]),payload(book))
    schema.write(wb,book,Path(path).parent)
    wb.save(path)


def read(path,directory=None,strict=False):
    with zipfile.ZipFile(path) as z:
        if z.testzip():
            raise ValueError('工作簿校验失败')
        if any(f.startswith(('xl/drawings/','xl/charts/','xl/pivot','xl/externalLinks/',
                             'xl/media/','xl/vba','xl/tables/','xl/embeddings/','xl/comments'))
               for f in z.namelist()):
            raise Unsupported(UNSUPPORTED)
    wb = load_workbook(path)
    if wb.defined_names or wb._external_links:
        raise Unsupported(UNSUPPORTED)
    book = []
    data = schema.header(wb)
    version = wb[schema.CONFIG]['B1'].value if data is not None else 1
    supplied_codes = {}
    old = version<=2
    states = tuple(flow.LEGACY) if old else flow.STATES
    records = None
    upgrade_resources = data is None or wb[schema.CONFIG]['B1'].value<5
    upgrade_memos = data is None or wb[schema.CONFIG]['B1'].value<4
    memos = None
    for ws in wb.worksheets:
        if ws.title==schema.MEMOS and (not upgrade_memos or ws['A1'].value==schema.MEMO_COLUMNS[0]):
            memos = read_memos(ws)
            continue
        if data is not None and ws.title in {schema.CONFIG,*schema.HEAD} and not (old and ws.title==schema.STATUS) and not (upgrade_resources and ws.title==res.SHEET):
            continue
        if ws.title==schema.FLOW and ws['A1'].value!=FLOW_MARK:
            raise Unsupported('无法识别流程版本。')
        if ws.title==schema.FLOW:
            if records is not None:
                raise Unsupported('重复流程数据页')
            records = schema.unpack(ws)
            continue
        if ws.merged_cells or ws.protection.sheet or ws.sheet_state!='visible' or ws.data_validations.count:
            raise Unsupported(UNSUPPORTED)
        headers = ['时间信息' if c.value=='剩余时间' else c.value for c in ws[1]]
        if len(headers)!=len(set(headers)):
            raise Unsupported('工作表存在重复列名，未覆盖原文件。')
        if ID not in headers or META not in headers or not (set(DEFAULT_COLUMNS)-{'提醒时间'}).issubset(headers):
            raise Unsupported('无法识别拾时任务列或 ID 列，未覆盖原文件。')
        s = sheet(ws.title)
        s['freeze_panes'] = ws.freeze_panes
        book.append(s)
        sid = [c for c in headers if isinstance(c,str) and c.startswith(schema.SID)]
        if data is not None:
            if len(sid)!=1:
                raise Unsupported('缺少工作表 ID 或存在重复标识列')
            s['sid'] = sid[0][len(schema.SID):]
        elif sid:
            raise Unsupported('缺少工作簿结构版本，未覆盖原文件')
        else:
            s['needs_ids'] = True
        if version<6 and CODE in headers and ws.cell(1,headers.index(CODE)+1).column==len(headers) and ws.column_dimensions[letter(len(headers))].hidden:
            raise Unsupported('旧版文件包含同名自定义字段「拾时层级编号」，请先重命名该列。')
        if version>=6 and CODE not in headers:
            raise Unsupported(ws.title+' 缺少系统层级编号列。')
        system = (ID,META,*sid,CODE) if version>=6 else (ID,META,*sid)
        cols = s['columns'] = [c for c in headers if c not in system]
        dimensions = {}
        for dim in ws.column_dimensions.values():
            if dim.min and dim.max:
                for n in range(dim.min,min(dim.max,len(headers))+1):
                    dimensions[n] = dim
        for j,col in enumerate(headers,1):
            if col in cols:
                dim = dimensions.get(j) or ws.column_dimensions[letter(j)]
                s['widths'][col] = round(dim.width*7)
                if dim.hidden and col not in LEGACY_COLUMNS:
                    s.setdefault('hidden',[]).append(col)
        if '剩余时间' in s['widths']:
            s['widths']['时间信息'] = s['widths'].pop('剩余时间')
        if '提醒时间' not in cols:
            cols.append('提醒时间')
            s['needs_ids'] = True
        for cf in ws.conditional_formatting:
            for rule in ws.conditional_formatting[cf]:
                if (rule.type!='cellIs' or rule.operator!='greaterThan' or len(cf.sqref.ranges)!=1
                        or next(iter(cf.sqref.ranges)).min_col!=next(iter(cf.sqref.ranges)).max_col):
                    raise Unsupported(UNSUPPORTED)
                s['rules'][headers[next(iter(cf.sqref.ranges)).min_col-1]] = float(rule.formula[0])
        for i,cells in enumerate(ws.iter_rows(min_row=2),2):
            row = dict(zip(headers,[c.value for c in cells]))
            if not any(v is not None for v in row.values()):
                continue
            t = new()
            attrs = schema.decode(row[META] or '{}')
            if data is not None and set(attrs).intersection((*schema.LINKS,'deps','external_state','history','archive','templates','state','extra','title','id')):
                raise Unsupported('关系字段只能在关系或依赖页编辑')
            if data is not None and row['任务名称'] in ('',None) and any(row.get(k) is not None for k in ('开始时间','截止时间','提醒时间','备注','状态')):
                raise Unsupported(f'{ws.title} 第 {i} 行有属性但没有名称，请补齐名称或删除整行')
            if strict and not row[ID]:
                raise Unsupported(f'{ws.title} 第 {i} 行缺失任务 ID，无法安全恢复关联。')
            if not row[ID] and attrs.get('linked'):
                raise Unsupported(f'{ws.title} 第 {i} 行缺失原任务 ID，请恢复 ID 或清空复制的属性列')
            if any(c.data_type=='f' for c in cells if c.column in (headers.index(ID)+1,headers.index(META)+1)):
                raise Unsupported('任务标识与属性不能使用公式')
            if 'resources' in attrs or ('location' in attrs and not upgrade_resources):
                raise Unsupported('请在资源关系页中管理关联资源。')
            t.update(attrs)
            if t.get('a_unit') not in UNITS or t.get('b_unit') not in UNITS:
                raise Unsupported(UNSUPPORTED)
            for col,cell in zip(headers,cells):
                if cell.hyperlink or cell.comment or (cell.data_type=='f' and col in FIELDS.values() and col not in COMPUTED):
                    raise Unsupported(UNSUPPORTED)
                if col not in cols:
                    continue
                if cell.font.italic or cell.font.strike or cell.font.underline or cell.fill.patternType not in (None,'solid'):
                    raise Unsupported(UNSUPPORTED)
                if col not in ('开始时间','截止时间','时间消耗') and cell.number_format!='General':
                    t.setdefault('formats',{})[col] = cell.number_format
                fmt = {}
                if cell.font.bold:
                    fmt['bold'] = True
                color = cell.font.color
                normal = PRIORITIES.get(row['重要程度']) if col=='重要程度' else '#26354A'
                if color and color.type=='rgb':
                    fg = '#'+color.rgb[-6:]
                    if fg.upper()!=(normal or '').upper():
                        fmt['fg'] = fg
                if cell.fill.patternType=='solid' and cell.fill.fgColor.type=='rgb':
                    fmt['bg'] = '#'+cell.fill.fgColor.rgb[-6:]
                if fmt:
                    t.setdefault('styles',{})[col] = fmt
                else:
                    t.get('styles',{}).pop(col,None)
            t.update(id=str(row[ID] or t['id']),title=str(row['任务名称'] if row['任务名称'] is not None else ''),
                     notes=str(row['备注'] if row['备注'] is not None else ''),priority=row['重要程度'] or '一般',
                     done=row['状态'] in ('已完成','成功'))
            if data is not None:
                explicit = t.pop('explicit',False)
                hint = t.pop('status_hint',None)
                if hint is not None and (type(hint)!=int or hint not in range(len(states))):
                    raise Unsupported('无效状态标记')
                if row['状态'] in states:
                    if hint is not None and states[hint]!=row['状态']:
                        t['external_state'] = row['状态']
                        t['state'] = states[hint]
                        t['done'] = t['state'] in ('已完成','成功')
                    elif explicit or hint is None or row['状态']!='未开始':
                        t['state'] = row['状态']
            elif row['状态'] in states and (t.get('state') or row['状态'] not in GROUPS):
                t['state'] = row['状态']
            elif t.get('state'):
                t.pop('state')
            alarm = row.get('提醒时间')
            if isinstance(alarm,datetime):
                alarm = alarm.strftime('%Y-%m-%d %H:%M')
            t['alarms'] = parse_alarms(str(alarm or ''))
            if row['状态'] not in ((*GROUPS,*states,'自动','',None,'即将截止') if old else (*states,'',None)):
                raise Unsupported('状态字段无法识别，已阻止覆盖。')
            for k in ('a','b'):
                v = row[FIELDS[k]]
                if v is not None:
                    stamp,unit = parse_date(v,k=='b')
                    if isinstance(v,datetime) and cells[headers.index(FIELDS[k])].number_format.lower() in ('yyyy-mm-dd','mm-dd-yy','m/d/yy','yyyy/m/d','yyyy/mm/dd') and v.hour==v.minute==v.second==0:
                        unit = '日'
                        stamp = boundary(stamp,unit,k=='b')
                    elif isinstance(v,datetime):
                        unit = t.get(k+'_unit','分钟')
                        if boundary(stamp,unit,k=='b')!=stamp:
                            unit = '分钟'
                    t[k],t[k+'_unit'] = stamp,unit
                else:
                    t[k] = None
            if not row[ID]:
                s['needs_ids'] = True
            for col in cols:
                if col not in FIELDS.values() and row[col] is not None:
                    v = row[col]
                    if not isinstance(v,(int,float,str,bool)):
                        raise Unsupported(UNSUPPORTED)
                    if isinstance(v,str) and v.startswith('=') and cells[headers.index(col)].data_type=='s' and col not in t.get('literal',[]):
                        t.setdefault('literal',[]).append(col)
                    t.setdefault('extra',{})[col] = v
            if ws.row_dimensions[i].height:
                t['height'] = round(ws.row_dimensions[i].height/.75)
            if version>=6:
                supplied_codes[t['id']] = row[CODE]
            s['rows'].append(t)
    if not book:
        raise Unsupported('没有可识别的任务工作表')
    ids = [t['id'] for s in book for t in s['rows']]
    if len(ids)!=len(set(ids)):
        raise Unsupported('任务 ID 重复，请检查复制的行。新增任务请将 ID 和属性列一起留空。')
    removed = schema.restore(wb,book,data,directory or Path(path).parent) if data is not None else {}
    if strict and removed:
        raise Unsupported('关系页存在找不到所属任务的记录，请先在原工作簿核对删除操作。')
    if records is not None:
        tasks = {t['id']:t for s in book for t in s['rows']}
        for name,record in records.items():
            if record['templates']:
                tab = next((s for s in book if s['sid' if data is not None else 'name']==name),None)
                if not tab:
                    raise Unsupported('模板的所属工作表缺失，已阻止覆盖')
                tab.setdefault('templates',{}).update(record['templates'])
            for key,fields in record['tasks'].items():
                if key in removed:
                    removed[key].update(fields)
                    continue
                if key not in tasks or not set(fields).issubset({'steps','history','archive'}):
                    raise Unsupported('流程数据与任务不匹配，未覆盖原件。')
                tasks[key].update(fields)
    for tab in book:
        for t in tab['rows']:
            if 'external_state' in t:
                t.pop('derived',None)
                target = t.pop('external_state')
                if old:
                    flow.mark(t,target,'外部编辑')
                else:
                    flow.transition(tab,t,target,source='外部编辑')
                tab['needs_ids'] = True
            if t.pop('has_flow_data',False) and not any(k in t for k in ('steps','history','archive')):
                raise Unsupported('缺少流程记录，已保护原工作簿。')
        if flow.migrate(tab):
            tab["needs_ids"] = True
        if old:
            tab['upgrade_status'] = tab['needs_ids'] = True
            if tab['widths'].get('状态')==98:
                tab['widths']['状态'] = 122
            for t in tab['rows']:
                flow.upgrade(t)
        else:
            for t in tab['rows']:
                if t.get('state') in flow.LEGACY:
                    flow.upgrade(t)
    if upgrade_resources:
        res.migrate(book)
        book[0]['upgrade_status'] = book[0]['needs_ids'] = True
    if upgrade_memos:
        reserve_memo_name(book)
        book[0]['upgrade_status'] = book[0]['needs_ids'] = True
    elif memos is None:
        raise Unsupported('便利贴工作表缺失，请检查原件或历史备份。')
    if memos:
        if data is None:
            book[0]['legacy_memos'] = memos
        else:
            data['memos'] = memos
    validate(book)
    if version<6:
        book[0]['upgrade_status'] = book[0]['needs_ids'] = True
        if data is not None:
            data.setdefault('book_id',schema.uid())
    for s in book:
        codes = hierarchy(s['rows'])
        if version>=6 and any(supplied_codes.get(k)!=v for k,v in codes.items()):
            s['needs_ids'] = s['renumber'] = True
    return book


def temporary(directory):
    fd,name = tempfile.mkstemp(prefix='.shishi-',suffix='.xlsx',dir=directory)
    os.close(fd)
    return Path(name)


def prepare(book,directory):
    tmp = temporary(directory)
    try:
        render(book,tmp)
        with tmp.open('rb+') as stream:
            os.fsync(stream.fileno())
        result = read(tmp)
        if any(s.get('renumber') for s in result):
            raise ValueError('层级编号回读校验失败')
        expected = dict(book[0].get('workspace',{}))
        expected.setdefault('events',[])
        if not expected.get('memos'):
            expected.pop('memos',None)
        if result[0]['workspace']!=expected:
            raise ValueError('工作环境或提醒记录回读校验失败')
        if payload(result)!=payload(book):
            raise ValueError('流程、模板或历史回读校验失败')
        if len(result)!=len(book):
            raise ValueError('工作表数量校验失败')
        for s,other in zip(book,result):
            if s['sid']!=other['sid'] or s['name']!=other['name'] or s['columns']!=other['columns'] or len(s['rows'])!=len(other['rows']):
                raise ValueError('工作表校验失败')
            if any(abs(other['widths'][c]-s['widths'].get(c,120))>1 for c in s['columns']):
                raise ValueError('列宽回读校验失败')
            if s.get('freeze_panes','A2')!=other.get('freeze_panes'):
                raise ValueError('冻结窗格回读校验失败')
            if s['rules']!=other['rules'] or set(s.get('hidden',[]))!=set(other.get('hidden',[])):
                raise ValueError('条件格式或隐藏列回读校验失败')
            for t,u in zip(s['rows'],other['rows']):
                if (t['title'].strip() and t.get('priority','一般')!=u.get('priority','一般')) or t.get('extra',{})!=u.get('extra',{}):
                    raise ValueError('重要程度或自定义列回读校验失败')
                if t.get('formats',{})!=u.get('formats',{}):
                    raise ValueError('单元格数字格式回读校验失败')
                if any((t.get(k) or None)!=(u.get(k) or None) for k in schema.STATUS_FIELDS):
                    raise ValueError('状态与原因回读校验失败')
                if t['title'].strip() and flow.state(t)!=flow.state(u):
                    raise ValueError('任务状态回读校验失败')
                if t.get('deps',[])!=u.get('deps',[]) or t.get('alarms',[])!=u.get('alarms',[]):
                    raise ValueError('提醒时间校验失败')
                if t.get('resources',[])!=u.get('resources',[]):
                    raise ValueError('关联资源回读校验失败')
                for key in ('id','title','a','b','notes','done','parent','custom','repeat','paused','later','run','pos','flat_pos','routes','mode','progress','follow','substate','child','skip','chosen','ended','category','hidden_resources','preferred_resource','height'):
                    if not t['title'].strip() and key in ('a','b'):
                        continue
                    if t.get(key)!=u.get(key):
                        raise ValueError('任务回读校验失败：'+key)
        return tmp
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
