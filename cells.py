import flow
"""工作表单元格显示、校验和编辑。视图行号通过映射回到工作表记录。"""
import ast
import math
import operator
import re
from PySide6.QtCore import Qt, QDateTime, QDate, QAbstractTableModel, QEvent, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence
from PySide6.QtWidgets import QStyledItemDelegate, QDateTimeEdit, QComboBox, QLineEdit, QApplication
from openpyxl.utils import column_index_from_string
from tasks import now, status, GROUPS, UNITS, PRIORITIES, new
from tasks import parse_alarms
from workbook import value, parse_date, FIELDS, COMPUTED


# 只缩短界面表头，Excel 字段和自定义列保持原名。
HEADINGS = {'任务名称':'任务','开始时间':'开始','截止时间':'截止','重要程度':'重要',
            '时间信息':'时间','提醒时间':'提醒','任务流程':'流程','整体进度':'进度','所属路径':'路径'}


def calculate(text,s,stack=()):
    # 白名单只允许数字、四则运算、当前表 A1 引用和聚合；不执行工作簿代码。
    if len(stack)>20 or len(text)>512:
        raise ValueError()
    def ref(key):
        match = re.fullmatch(r'([A-Z]+)(\d+)',key)
        c,r = match.groups()
        j,i = column_index_from_string(c)-1,int(r)-2
        if key in stack or i<0:
            raise ValueError()
        if i>=len(s['rows']):
            return 0
        v = value(s['rows'][i],s['columns'][j],{})
        if str(v).startswith('='):
            return calculate(v,s,stack+(key,))
        return float(v or 0)
    def aggregate(match):
        name,c,a,b = match.groups()
        a,b = int(a),int(b)
        if b-a>10000 or b<a:
            raise ValueError()
        vs = [ref(c+str(i)) for i in range(a,b+1)]
        return str({'SUM':sum,'MIN':min,'MAX':max,'AVERAGE':lambda x:sum(x)/len(x)}[name](vs))
    expr = re.sub(r'(SUM|MIN|MAX|AVERAGE)\(([A-Z]+)(\d+):\2(\d+)\)',aggregate,text[1:].upper())
    ops = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
    def walk(x):
        if isinstance(x,ast.Constant) and type(x.value) in (float,int):
            return float(x.value)
        if isinstance(x,ast.Name):
            return ref(x.id)
        if isinstance(x,ast.UnaryOp) and isinstance(x.op,ast.USub):
            return -walk(x.operand)
        if isinstance(x,ast.BinOp):
            return ops[type(x.op)](walk(x.left),walk(x.right))
        raise ValueError()
    result = walk(ast.parse(expr,mode='eval').body)
    if not math.isfinite(result):
        raise ValueError()
    return result


def display(t,col,owners,s,edit=False):
    if not t:
        return ''
    if col=='状态' and not edit:
        return flow.label(t)+(' · 暂停' if t['paused'] else '')
    v = value(t,col,owners)
    if col in ('开始时间','截止时间'):
        unit = t.get('a_unit' if col=='开始时间' else 'b_unit','分钟')
        return '' if v is None else v.strftime(UNITS[unit][1])
    if col not in FIELDS.values() and str(v).startswith('=') and not edit:
        try:
            return f'{calculate(v,s):g}'
        except Exception:
            return str(v)
    return str(v)


def enter(s,i,col,text,parent=None):
    rows = s['rows']
    if i < 0:
        return
    if i>=len(rows) or not rows[i]['title'].strip():
        if not str(text).strip():
            return
        if col!='任务名称':
            raise ValueError('请先填写任务名称，再编辑这一行。')
    while len(rows)<=i:
        rows.append(dict(new(),parent=parent) if parent else new())
    t = rows[i]
    text = str(text)
    if col in COMPUTED:
        return
    if col=='所属任务':
        if text and not any(x['id']==t.get('parent') and x['title']==text for x in rows):
            raise ValueError('所属任务由新增子任务设置，请勿直接覆盖。')
    elif col=='任务名称':
        if not text.strip() and t['title']:
            raise ValueError('删除任务请使用删除行，支持 Ctrl+Z 撤销。')
        if not t['title'].strip():
            if parent:
                t['parent'] = parent
            t['created'] = now()//60*60
        t['title'] = text.strip()
    elif col=='备注':
        t['notes'] = text
    elif col=='重要程度':
        t['priority'] = text or '一般'
    elif col=='状态':
        if text and text!=value(t,col,{}):
            flow.transition(s,t,text,source='表格粘贴')
    elif col=='提醒时间':
        t['alarms'] = parse_alarms(text)
    elif col in ('开始时间','截止时间'):
        k = 'a' if col=='开始时间' else 'b'
        stamp,unit = parse_date(text,k=='b') if text.strip() else (None,'分钟')
        if t[k]!=stamp:
            t.pop('anchor',None)
        t[k],t[k+'_unit'] = stamp,unit
    else:
        if col in t.get('literal',[]):
            t['literal'].remove(col)
        extra = t.setdefault('extra',{})
        if not text:
            extra.pop(col,None)
        else:
            if re.fullmatch(r'-?(0|[1-9]\d*)(\.\d+)?',text) and len(text)<=15:
                text = float(text) if '.' in text else int(text)
            extra[col] = text


class GridModel(QAbstractTableModel):
    def __init__(self,window):
        super().__init__(window)
        self.window = window
        self.order = []
        self.paint_cache = {}
        self.draft = None
        self.owners = {}
        self.done = 0
        self.expanded = False
        self.query = ''
        self.states = list(flow.STATES)

    @property
    def filtering(self):
        return bool(self.query) or len(self.states)!=len(flow.STATES)

    @property
    def sheet(self):
        return self.window.sheet

    def refresh(self):
        self.beginResetModel()
        self.paint_cache.clear()
        self.draft = None
        self.window.tree.project(self)
        self.endResetModel()

    def begin_category(self):
        row = len(self.order)+1
        self.beginInsertRows(self.index(-1,-1),row,row)
        self.kind,self.anchor = 'category',None
        self.draft = dict(new(),category=True,parent=self.window.scope)
        self.order.append(-1)
        self.endInsertRows()
        return self.index(row,self.window.tree.col)

    def begin_child(self,t,kind):
        pos = self.sheet['rows'].index(t)
        row = self.order.index(pos)+1
        if kind!='above':
            row += 1
        self.beginInsertRows(self.index(-1,-1),row,row)
        self.anchor,self.kind = t['id'],kind
        self.draft = dict(new(),parent=t['id'] if kind=='child' else t.get('parent'))
        if kind=='peer' and t['id'] in self.window.tree.categories:
            self.draft['category'] = True
        self.order.insert(row-1,-1)
        self.endInsertRows()
        return self.index(row,self.sheet['columns'].index('任务名称'))

    def rowCount(self,parent=None):
        return len(self.order)+81

    def columnCount(self,parent=None):
        return len(self.sheet['columns'])+len(flow.COLS)

    def physical(self,row):
        if row<=0:
            return -1
        if row<=len(self.order):
            return self.order[row-1]
        return len(self.sheet['rows'])+row-len(self.order)-1

    def task(self,row):
        i = self.physical(row)
        rows = self.sheet['rows']
        return rows[i] if 0<=i<len(rows) else None

    def headerData(self,section,orient,role):
        if orient==Qt.Horizontal and role in (Qt.DisplayRole,Qt.ToolTipRole):
            names = self.sheet['columns']+list(flow.COLS)
            if 0<=section<len(names):
                name = names[section]
                if role==Qt.ToolTipRole or (section<len(self.sheet['columns']) and name not in FIELDS.values()):
                    return name
                return HEADINGS.get(name,name)
        if orient==Qt.Vertical and role==Qt.DisplayRole:
            return str(self.physical(section)+2) if section and self.physical(section)>=0 else ''

    def flags(self,index):
        flags = Qt.ItemIsEnabled|Qt.ItemIsSelectable
        if not index.isValid() or index.row()==0 or index.column()>=len(self.sheet['columns']):
            return flags
        col = self.sheet['columns'][index.column()]
        t = self.task(index.row())
        if col!='任务名称' and (not t or not t['title'].strip() or self.window.tree.category(t)):
            return flags
        if col in COMPUTED or col=='所属任务' or col=='状态':
            return flags
        return flags|Qt.ItemIsEditable

    def rendered(self,t,col):
        # 同一轮模型投影内局部重绘复用公式和进度，避免指针移动触发汇总。
        key = t['id'],col
        if key not in self.paint_cache:
            self.paint_cache[key] = (str(flow.progress(t,self.sheet['rows']))+'%' if col=='整体进度'
                                     else display(t,col,self.owners,self.sheet))
        return self.paint_cache[key]

    def data(self,index,role):
        if not index.isValid():
            return
        r,c = index.row(),index.column()
        if c!=self.window.tree.col and self.window.tree.category(self.task(r)):
            return
        extra = c-len(self.sheet['columns'])
        if extra>=0:
            t = self.task(r)
            if t and t['title'] and extra==0:
                if role==Qt.DisplayRole:
                    return '查看' if self.window.tree.groups.get(t['id']) else '新建'
                if role in (Qt.ToolTipRole,Qt.AccessibleTextRole):
                    return '打开流程 · '+t['title']
                if role==Qt.ForegroundRole:
                    return QColor('#1669b0')
                if role==Qt.TextAlignmentRole:
                    return Qt.AlignCenter
            if t and t['title'] and role in (Qt.DisplayRole,Qt.ToolTipRole):
                if flow.COLS[extra]=='所属路径':
                    return ' / '.join(v['title'] for v in flow.path(self.window.store.index,t)[:-1])
                if flow.COLS[extra]=='整体进度':
                    return self.rendered(t,'整体进度')
            return
        if r==0:
            if role==Qt.DisplayRole and c==0:
                return f'成功 {self.done}  ·  '+('平铺' if self.window.tree.flat else '树形')
            if role==Qt.BackgroundRole:
                return QColor('#edf6f2')
            if role==Qt.ForegroundRole:
                return QColor('#196653')
            return
        if self.draft and self.physical(r)==-1 and self.sheet['columns'][c]=='所属任务':
            if role==Qt.DisplayRole:
                return self.owners.get(self.draft['parent'],'')
        t = self.task(r)
        if not t or not t['title'].strip():
            if role==Qt.ToolTipRole:
                return '在任务名称列输入名称，或按 Ctrl+N 新增任务'
            return
        col = self.sheet['columns'][c]
        style = t.get('styles',{}).get(col,{})
        if col=='状态':
            if role==Qt.DisplayRole:
                return None
            if role in (Qt.ToolTipRole,Qt.AccessibleTextRole):
                from state_ui import description
                return description(t)
        if role==Qt.DisplayRole and col not in FIELDS.values():
            return self.rendered(t,col)
        if role in (Qt.DisplayRole,Qt.EditRole):
            return display(t,col,self.owners,self.sheet,role==Qt.EditRole)
        if role==Qt.ToolTipRole:
            if col=='任务名称':
                import task_links
                rows = task_links.res.visible(self.window.store.index,t)
                if rows:
                    from html import escape
                    return '<qt>'+escape(t['title']+'\n'+task_links.tip(rows)).replace('\n','<br>')+'</qt>'
            return display(t,col,self.owners,self.sheet,True)+'   '+status(t,now())[2]
        if role==Qt.ForegroundRole:
            if 'fg' in style:
                return QColor(style['fg'])
            if col=='重要程度':
                return QColor(PRIORITIES[t.get('priority','一般')])
            if col=='状态' and t.get('state'):
                return QColor(flow.COLORS[flow.state(t)])
            if col in ('状态','时间信息'):
                return QColor(status(t,now())[1])
            if t['done']:
                return QColor('#71837e')
        if role==Qt.BackgroundRole:
            if col in self.sheet['rules']:
                try:
                    if float(self.rendered(t,col))>self.sheet['rules'][col]:
                        return QColor('#ffe4aa')
                except ValueError:
                    pass
            if 'bg' in style:
                return QColor(style['bg'])
        if role==Qt.FontRole and style.get('bold'):
            f = QFont(self.window.grid.font())
            f.setBold(True)
            return f

    def setData(self,index,v,role=Qt.EditRole):
        if index.column()>=len(self.sheet['columns']):
            return False
        i = self.physical(index.row())
        col = self.sheet['columns'][index.column()]
        if self.draft and index.row()>0 and i==-1 and col=='任务名称' and role==Qt.EditRole:
            if not str(v).strip():
                return False
            child = dict(self.draft,title=str(v).strip(),created=now()//60*60)
            def insert(s):
                if not child.get('parent'):
                    child.pop('parent',None)
                if self.kind=='category':
                    s['rows'].append(child)
                else:
                    flow.insert(s,flow.find(s['rows'],self.anchor),child,self.kind)
            return self.window.perform(lambda:self.window.store.change(insert))
        if not index.flags() & Qt.ItemIsEditable or i<0 or role!=Qt.EditRole or v==self.data(index,Qt.EditRole):
            return False
        return self.window.perform(lambda:self.window.store.change(lambda s:enter(s,i,col,v,self.window.scope)))


class CellEditor(QStyledItemDelegate):
    def destroyEditor(self,field,index):
        model = self.parent().model()
        draft = model.draft
        super().destroyEditor(field,index)
        if draft:
            def finish():
                if model.draft is draft:
                    if model.window.store.find(draft['id']):
                        model.window.reveal(draft['id'],True)
                    elif model.anchor:
                        model.window.reveal(model.anchor,True)
                    else:
                        model.window.render()
            QTimer.singleShot(0,finish)

    def eventFilter(self,field,event):
        if event.type()==QEvent.KeyPress and event.matches(QKeySequence.Paste):
            text = QApplication.clipboard().text().rstrip('\r\n')
            if '\t' in text or '\n' in text:
                if self.parent().model().draft:
                    return super().eventFilter(field,event)
                window = self.parent().model().window
                self.closeEditor.emit(field,QStyledItemDelegate.RevertModelCache)
                QTimer.singleShot(0,lambda:window.perform(window.paste))
                return True
        return super().eventFilter(field,event)

    def createEditor(self,parent,option,index):
        col = index.model().sheet['columns'][index.column()]
        if col=='重要程度':
            field = QComboBox(parent)
            field.addItems(list(PRIORITIES))
        else:
            field = QLineEdit(parent)
            field.setMaxLength(32767)
            if index.model().draft and index.model().draft.get('category'):
                field.setPlaceholderText('输入分类名称，回车确认')
            if col in ('开始时间','截止时间','提醒时间'):
                field.setClearButtonEnabled(True)
                field.setPlaceholderText('年-月-日 时:分' if col!='提醒时间' else '单次或每日，分号分隔')
        field.setStyleSheet('background:white;color:#213c38;border:1px solid #168267;padding:0 3px;border-radius:0')
        return field

    def setEditorData(self,field,index):
        if isinstance(field,QComboBox):
            field.setCurrentText(index.data(Qt.EditRole) or '一般')
            field.showPopup()
        else:
            field.setText(index.data(Qt.EditRole) or '')
            field.selectAll()

    def setModelData(self,field,model,index):
        model.setData(index,field.currentText() if isinstance(field,QComboBox) else field.text())
