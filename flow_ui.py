"""表内流程控件及轻量设置。推进、校验和进度由 flow 负责。"""
from datetime import datetime
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QFormLayout,
    QLineEdit,QComboBox,QSpinBox,QLabel,QPushButton,QTabWidget,
    QDialog,QDialogButtonBox,QListWidget,QListWidgetItem,QPlainTextEdit,QInputDialog,
    QTableWidget,QTableWidgetItem,QHeaderView,QMessageBox)
import flow
import state_ui
import task_links
from tasks import alarm_text,parse_alarms,UNITS,new
from workbook import parse_date, LEGACY_COLUMNS
from cells import HEADINGS


def line(text=''):
    return QLineEdit(str(text))


def choice(values,current=None):
    w = QComboBox()
    w.addItems(list(values))
    if current is not None:
        w.setCurrentText(current)
    return w


def date_text(x,k):
    if x[k] is None:
        return ''
    return datetime.fromtimestamp(x[k]).strftime(UNITS[x.get(k+'_unit','分钟')][1])


def check_list(items,checked):
    box = QListWidget()
    box.setMaximumHeight(138)
    for k,title in items:
        item = QListWidgetItem(title,box)
        item.setData(Qt.UserRole,k)
        item.setCheckState(Qt.Checked if k in checked else Qt.Unchecked)
    return box


def checked(box):
    return [box.item(i).data(Qt.UserRole) for i in range(box.count()) if box.item(i).checkState()==Qt.Checked]


def history_text(x):
    times,attempts,success,total = flow.metrics(x)
    def elapsed(seconds):
        return f'{seconds//3600}小时{seconds//60%60}分{seconds%60}秒'
    lines = [f"实际执行 {elapsed(times['正常执行'])}    等待 {elapsed(times['等待反馈'])}    暂停 {elapsed(times['暂时搁置'])}",
             f"尝试 {attempts} 次    成功 {success} 次    尝试成功率 "+(f'{success/total:.0%}' if total else '—')]
    for h in reversed(x.get('history',[])):
        at = datetime.fromtimestamp(h['time']).strftime('%Y-%m-%d %H:%M:%S')
        lines.append(f"{at}   {h['title']}   {h['previous']} → {h['state']}   {h['result']}   {h.get('source','旧版')}   {h['reason']}\n{h['notes']}")
    return '\n\n'.join(lines) or '暂无执行记录'


class Details(QDialog):
    def __init__(self,ui,t,x,tab=0):
        super().__init__(ui.w)
        self.ui,self.t,self.x = ui,t,x
        self.setWindowTitle('任务详情 · '+x['title'])
        self.resize(580,580)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        def page(title):
            widget = QWidget()
            tabs.addTab(widget,title)
            return QFormLayout(widget)
        f = page('任务详情')
        self.title = line(x['title'])
        f.addRow('名称',self.title)
        self.mode = choice(flow.MODES,flow.mode(x))
        f.addRow('下级执行方式',self.mode)
        self.state = choice(flow.STATES,flow.state(x))
        for i,name in enumerate(flow.STATES):
            self.state.setItemIcon(i,state_ui.dot(name))
        f.addRow('执行状态',self.state)
        self.state.setToolTip(state_ui.description(x))
        self.reason = state_ui.reason_combo(ui.w.store,x)
        f.addRow('具体原因',self.reason)
        self.resume = line(datetime.fromtimestamp(x['resume_at']).strftime('%Y-%m-%d %H:%M') if x.get('resume_at') else '')
        self.resume.setPlaceholderText('搁置恢复或阻碍处理，年-月-日 时:分')
        f.addRow('恢复或处理',self.resume)
        self.progress = QSpinBox()
        self.progress.setToolTip('输入完成百分比，-1 按子任务自动计算')
        self.progress.setRange(-1,100)
        self.progress.setSuffix('%')
        self.progress.setSpecialValueText('按子任务自动计算')
        self.progress.setValue(x.get('progress',-1))
        f.addRow('完成进度',self.progress)
        self.dates = {}
        for k,title in [('a','开始时间'),('b','截止时间')]:
            self.dates[k] = line(date_text(x,k))
            self.dates[k].setPlaceholderText('可留空，年-月-日 或 年-月-日 时:分')
            f.addRow(title,self.dates[k])
        self.alarms = line(alarm_text(x))
        self.alarms.setPlaceholderText('多次用分号分隔，如 每周 2027-01-04 10:00')
        f.addRow('提醒时间',self.alarms)
        self.follow = line(alarm_text({'alarms':x.get('follow',[])}))
        self.follow.setPlaceholderText('等待反馈生效，如 每日 2027-01-01 09:00')
        f.addRow('等待跟进',self.follow)
        self.since = line(datetime.fromtimestamp(x['since']).strftime('%Y-%m-%d %H:%M') if flow.waiting(x) and x.get('since') else '')
        self.since.setPlaceholderText('进入等待反馈时自动记录，可手动填写')
        f.addRow('等待起始 '+flow.waiting(x),self.since)
        self.notes = QPlainTextEdit(x['notes'])
        self.notes.setFixedHeight(64)
        f.addRow('备注',self.notes)
        f = page('依赖与后续')
        self.join = choice(['全部完成','任一完成'],'任一完成' if x.get('any') else '全部完成')
        f.addRow('激活条件',self.join)
        tasks = [(z['id'],z['title']+'  '+z['id'][:6]) for z in ui.w.sheet['rows'] if z['title'] and z['id']!=x['id']]
        others = [(k,n) for k,n in tasks if ui.w.store.index[k].get('parent')==x.get('parent')]
        self.before = check_list(tasks,x.get('deps',[]))
        f.addRow('前置',self.before)
        self.after = check_list(tasks,[z['id'] for z in ui.w.sheet['rows'] if x['id'] in z.get('deps',[])])
        f.addRow('后续',self.after)
        f.addRow(QLabel('前置任务支持跨分支选择。顺序执行还会检查前面的任务。'))
        f = page('结果与触发')
        f.addRow(QLabel('右键任务提交结果。返回、重复均需再次手动提交。'))
        self.rules = QTableWidget(0,3)
        self.rules.setHorizontalHeaderLabels(['执行结果','触发动作','目标任务'])
        self.rules.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        f.addRow(self.rules)
        def append(result='',action=flow.ACTIONS[0],key=None):
            r = self.rules.rowCount()
            self.rules.insertRow(r)
            self.rules.setRowHeight(r,37)
            self.rules.setItem(r,0,QTableWidgetItem(result))
            self.rules.setCellWidget(r,1,choice(flow.ACTIONS,action))
            targets = QComboBox()
            targets.addItem('无',None)
            for k,title in others:
                targets.addItem(title,k)
            targets.setCurrentIndex(max(0,targets.findData(key)))
            self.rules.setCellWidget(r,2,targets)
        for result,(action,key) in x.get('routes',{}).items():
            append(result,action,key)
        add,remove = QPushButton('＋ 添加结果'),QPushButton('删除选中结果')
        add.clicked.connect(lambda:append())
        remove.clicked.connect(lambda:self.rules.removeRow(self.rules.currentRow()))
        f.addRow(add,remove)
        history = QPlainTextEdit(history_text(x))
        history.setReadOnly(True)
        tabs.addTab(history,'执行记录')
        tabs.addTab(task_links.Resources(ui.w.store,x),'关联资源')
        tabs.setCurrentIndex(tab)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        # 从资源入口直接关闭时，不能重新提交其余页未编辑的状态、日期和依赖。
        self.resources_only = tab==4
        def select_tab(i):
            if i!=4:
                self.resources_only = False
            if self.resources_only:
                buttons.setStandardButtons(QDialogButtonBox.Close)
            elif not buttons.button(QDialogButtonBox.Ok):
                buttons.setStandardButtons(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        tabs.currentChanged.connect(select_tab)
        select_tab(tab)
        buttons.accepted.connect(lambda:ui.w.perform(self.submit))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def submit(self):
        def update(s,t,x):
            if not self.title.text().strip():
                raise ValueError('请填写任务名称。')
            if flow.mode(x)!=self.mode.currentText():
                x.update(mode=self.mode.currentText(),chain=False)
            x.update(title=self.title.text().strip(),notes=self.notes.toPlainText(),
                     alarms=parse_alarms(self.alarms.text()),follow=parse_alarms(self.follow.text()),
                     deps=checked(self.before),any=bool(self.join.currentIndex()))
            after = checked(self.after)
            for z in s['rows']:
                if z is x:
                    continue
                deps = z.get('deps',[])
                if z['id'] in after and x['id'] not in deps:
                    z.setdefault('deps',[]).append(x['id'])
                elif z['id'] not in after and x['id'] in deps:
                    deps.remove(x['id'])
            for k,w in self.dates.items():
                v = w.text().strip()
                if v!=date_text(x,k):
                    x[k],x[k+'_unit'] = parse_date(v,k=='b') if v else (None,'分钟')
            if self.progress.value()<0:
                x.pop('progress',None)
            else:
                x['progress'] = self.progress.value()
            rules = {}
            for r in range(self.rules.rowCount()):
                name = self.rules.item(r,0).text().strip()
                if not name or name in rules:
                    raise ValueError('结果名称不能为空或重复。')
                action = self.rules.cellWidget(r,1).currentText()
                target = self.rules.cellWidget(r,2).currentData() if action in flow.ACTIONS[1:3] else None
                rules[name] = [action,target]
            x['routes'] = rules
            if self.state.currentText()!=flow.state(self.x):
                flow.transition(s,x,self.state.currentText(),reason=self.reason.currentText().strip(),source='任务详情')
            elif self.reason.currentText().strip()!=x.get('reason',''):
                flow.annotate(x,self.reason.currentText().strip())
            if flow.state(x) in ('暂时搁置','遇到阻碍'):
                text = self.resume.text().strip()
                x['resume_at'] = parse_date(text,False)[0] if text else None
            if flow.state(x)=='等待反馈' and self.since.text().strip():
                x['since'] = parse_date(self.since.text(),False)[0]
        self.ui.change(self.t,self.x,update)
        self.accept()


class FlowUI:
    def __init__(self,w):
        self.w = w
        self.actions = []
        # 兼容旧版五列的宽度与显示设置。
        old = w.store.cfg.get('tree_widths',[106,310,88,98,180])
        widths = w.store.cfg.get('flow_widths',[old[1],old[2],old[4]])
        self.widths = list(w.store.cfg.get('viewer_widths',[68,widths[1],widths[2]]))
        self.keys = ('tree_col_1','tree_col_2','tree_col_4')

    def start(self):
        return len(self.w.sheet['columns'])

    def setup(self,view,insert):
        for i,col in enumerate(flow.COLS):
            a = view.addAction(HEADINGS[col])
            a.setCheckable(True)
            a.setChecked(self.w.store.cfg.get(self.keys[i],col!='所属路径'))
            a.toggled.connect(lambda visible,k=i:self.visibility(k,visible))
            self.actions.append(a)
        insert.addSeparator()
        insert.addAction('从流程模板新建任务…',lambda:self.use(None))

    def visibility(self,i,visible):
        self.w.store.settings(**{self.keys[i]:visible})
        self.w.render()

    def draw(self):
        w = self.w
        g = w.grid
        header = g.horizontalHeader()
        base = self.start()
        w.busy = True
        try:
            keys = w.column_keys()
            default = keys[:1]+keys[base:]+keys[1:base]
            order = list(dict.fromkeys([c for c in w.column_order if c in keys]+default))
            for i,col in enumerate(order):
                header.moveSection(header.visualIndex(keys.index(col)),i)
            for j in range(base):
                col = w.sheet['columns'][j]
                g.setColumnHidden(j,col in LEGACY_COLUMNS or col in w.sheet.get('hidden',[]))
            for k in range(len(flow.COLS)):
                j = base+k
                g.setColumnHidden(j,not self.actions[k].isChecked())
                g.setColumnWidth(j,self.widths[k])
        finally:
            w.busy = False

    def change(self,t,x,fn):
        def run(s):
            task = flow.find(s['rows'],t['id'])
            stage = flow.find(s['rows'],x['id']) if x else None
            fn(s,task,stage)
        self.w.store.change(run)

    def reorder(self,t,delta):
        def run(s,v,y):
            group = flow.children(s['rows'],v.get('parent'))
            i = group.index(v)
            if 0<=i+delta<len(group):
                group.insert(i+delta,group.pop(i))
                flow.rank(group,'run')
        self.w.tree.view_order = {}
        self.change(t,None,run)
        self.w.render()
        self.w.tree.select(t['id'])

    def details(self,t,x,tab=0):
        self.w.perform(lambda:Details(self,t,x,tab).exec())

    def batch(self,t):
        dlg = QDialog(self.w)
        dlg.setWindowTitle('批量编辑任务 · 每行一个任务')
        dlg.resize(765,340)
        layout = QVBoxLayout(dlg)
        group = flow.children(self.w.sheet['rows'],t['id'])
        grid = QTableWidget(len(group),6)
        grid.setHorizontalHeaderLabels(['名称','开始','截止','提醒','进度 %','备注'])
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i,x in enumerate(group):
            for j,v in enumerate([x['title'],date_text(x,'a'),date_text(x,'b'),alarm_text(x),x.get('progress',''),x['notes']]):
                grid.setItem(i,j,QTableWidgetItem(str(v)))
        layout.addWidget(grid)
        layout.addWidget(QLabel('留空进度时按子任务计算。所有修改一起应用，可一次撤销。'))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        layout.addWidget(buttons)
        def run(s,v,y):
            for i,x in enumerate(flow.children(s['rows'],v['id'])):
                title,a,b,alarm,pc,notes = [grid.item(i,j).text() for j in range(6)]
                if not title.strip():
                    raise ValueError('任务名称不能为空。')
                x.update(title=title.strip(),notes=notes,alarms=parse_alarms(alarm))
                for k,text in [('a',a),('b',b)]:
                    if text!=date_text(x,k):
                        x[k],x[k+'_unit'] = parse_date(text,k=='b') if text.strip() else (None,'分钟')
                if pc.strip():
                    if not 0<=int(pc)<=100:
                        raise ValueError('进度应在 0 到 100 之间。')
                    x['progress'] = int(pc)
                else:
                    x.pop('progress',None)
        buttons.accepted.connect(lambda:dlg.accept() if self.w.perform(lambda:self.change(t,None,run)) else None)
        buttons.rejected.connect(dlg.reject)
        dlg.exec()

    def save_template(self,t):
        name,ok = QInputDialog.getText(self.w,'保存流程模板','模板名称')
        if ok and name.strip():
            def save(s,v,y):
                templates = s.setdefault('templates',{})
                if name.strip() in templates:
                    raise ValueError('模板名称已存在。')
                templates[name.strip()] = flow.template(s['rows'],v)
            self.change(t,None,save)

    def use(self,t):
        choices = {s['name']+' / '+n:p for s in self.w.store.book for n,p in s.get('templates',{}).items()}
        if not choices:
            QMessageBox.information(self.w,'流程模板','请先右键任务，保存为流程模板。')
            return
        name,ok = QInputDialog.getItem(self.w,'应用流程模板','模板',list(choices),0,False)
        if not ok:
            return
        pattern = choices[name]
        if t:
            self.w.perform(lambda:self.change(t,None,lambda s,v,y:flow.apply_template(s,v,pattern)))
        else:
            title,ok = QInputDialog.getText(self.w,'从模板创建','任务名称')
            if ok and title.strip():
                task = dict(new(),title=title.strip())
                def run(s):
                    if self.w.scope:
                        task['parent'] = self.w.scope
                    s['rows'].append(task)
                    flow.apply_template(s,task,pattern)
                if self.w.perform(lambda:self.w.store.change(run)):
                    self.w.reveal(task['id'])

    def task_menu(self,menu,t,only=None):
        w = self.w
        def act(m,title,fn):
            m.addAction(title,lambda checked=False:w.perform(fn))
        def mutate(fn):
            return lambda:self.change(t,None,lambda s,v,y:fn(s,v))
        if only in (None,'任务名称'):
            w.tree.menu(menu,t,act,mutate)
            if only:
                return
        if only in (None,'状态'):
            states = menu if only else menu.addMenu('执行状态')
            state_ui.fill_menu(states,w.store,t,'表格' if only else '树根视图')
            if only:
                return
        modes = menu.addMenu('设置执行方式')
        for n in flow.MODES:
            act(modes,('✓ ' if flow.mode(t)==n else '')+n,mutate(lambda s,v,k=n:v.update(mode=k,chain=False)))
        results = menu.addMenu('设置执行结果')
        for name in dict.fromkeys([*t.get('routes',{}),*flow.END,'返工','重新尝试']):
            def submit(s,v,r=name):
                flow.transition(s,v,r if r in flow.END else '失败' if r in ('未通过','返工','重新尝试') else '成功',r,source='执行结果')
            act(results,name,mutate(submit))
        for r in t.get('routes',{}):
            if r not in (*flow.END,'未通过','返工','重新尝试'):
                act(results,'失败并选择 · '+r,mutate(lambda s,v,k=r:flow.transition(s,v,'未通过',k)))
        act(results,'自定义结果与触发…',lambda:self.details(t,t,2))
        act(menu,'任务详情与跟进…',lambda:self.details(t,t))
        act(menu,'前置与后续任务…',lambda:self.details(t,t,1))
        act(menu,'执行记录…',lambda:self.details(t,t,3))
        sub = menu.addMenu('流程')
        act(sub,'查看',lambda:w.open_flow(t))
        if w.scope:
            act(sub,'提前执行顺序',lambda:self.reorder(t,-1))
            act(sub,'推后执行顺序',lambda:self.reorder(t,1))
        if t.get('archive'):
            def archived():
                dlg = QDialog(self.w)
                dlg.setWindowTitle('已删除任务的执行记录')
                layout = QVBoxLayout(dlg)
                log = QPlainTextEdit('\n\n'.join(history_text(x) for x in t['archive']))
                log.setReadOnly(True)
                layout.addWidget(log)
                dlg.resize(530,340)
                dlg.exec()
            sub.addAction('已删除任务的记录…',archived)
        if flow.children(w.sheet['rows'],t['id']):
            sub.addAction('批量编辑任务…',lambda:self.batch(t))
            sub.addAction('展开或折叠下级',lambda:w.tree.toggle(t))
        sub.addAction('保存为流程模板…',lambda:self.w.perform(lambda:self.save_template(t)))
        sub.addAction('应用模板…',lambda:self.use(t))
