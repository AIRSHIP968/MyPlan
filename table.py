import task_links
import file_ui
from root_view import RootView
from memo_ui import MemoPanel,memo_icon
from tree_ui import Tree,Grid,NameDelegate
from flow_ui import FlowUI
import flow
import state_ui
import csv
import io
import os
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QMainWindow,QSplitter, QTableView, QToolBar, QWidget, QMenu, QTabBar,
    QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QSlider, QInputDialog, QMessageBox,
    QFileDialog, QColorDialog, QApplication, QAbstractItemView)
from cells import GridModel, CellEditor, enter, display
from workbook import sheet, FIELDS, value, digest, COMPUTED, LEGACY_COLUMNS
from tasks import PRIORITIES, new, now, UNITS, boundary

# Line icons on a 24-pixel grid
PATHS = [
    [[(12,4),(12,20)],[(4,12),(20,12)]],
    [[(4,4),(4,14),(10,14)],[(16,9),(16,19)],[(11,14),(21,14)]],
    [[(4,20),(5,15),(17,3),(21,7),(9,19),(4,20)],[(14,6),(18,10)]],
    [[(3,6),(21,6)],[(9,6),(9,3),(15,3),(15,6)],[(6,7),(7,21),(17,21),(18,7)],[(10,10),(10,17)],[(14,10),(14,17)]],
    [[(3,12),(9,18),(21,5)]]]


def icon(index):
    pix = QPixmap(48,48)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.scale(2,2)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor('#ffffff' if index==0 else '#285db6'),2,Qt.SolidLine,Qt.RoundCap))
    for path in PATHS[index]:
        for a,b in zip(path,path[1:]):
            p.drawLine(*a,*b)
    p.end()
    return QIcon(pix)



class Table(QMainWindow):
    def __init__(self,app,scope=None,owner=None):
        super().__init__(owner,Qt.Window)
        self.scope = scope
        self.viewer = None
        self.mapping = False
        self.canvas = None
        self.app,self.store = app,app.store
        self.setWindowTitle('拾时 · '+self.store.path.name)
        self.resize(1180,680)
        self.setMinimumSize(740,400)
        self.setStyleSheet("""
          QMainWindow,QMenuBar,QToolBar,QWidget#foot {background:white}
          QMenuBar {padding:2px 8px;border-bottom:1px solid #e2e8e6}
          QMenuBar::item {padding:5px 15px}
          QMenuBar::item:selected,QToolButton:enabled:hover {background:#e5f3ef;color:#10644f}
          QToolBar {border:0;padding:3px 9px;spacing:4px}
          QToolButton {padding:4px 7px;border:0;border-radius:3px;font-size:14px}
          QToolButton:checked {background:#dcf1eb;color:#10644f;font-weight:bold}
          QToolButton#add {background:#2365cd;color:white}
          QTableView {background:white;gridline-color:#dfe4e3;border:none;font-size:13px;
             selection-background-color:#daeee9;selection-color:#134d41;outline:0}
          QHeaderView::section {background:#f3f6f5;padding:4px;color:#374942;
             border:0;border-bottom:1px solid #d5dedb;border-right:1px solid #d5dedb}
          QTabBar::tab {padding:7px 16px;background:#f0f4f3;border-right:1px solid #dde6e3}
          QTabBar::tab:selected {color:#10664f;background:white;border-bottom:3px solid #137b61}
          QPushButton#plus {padding:2px 8px;border:0;font-size:19px;color:#136754}
          QPushButton#warning {background:#fff0db;color:#922c13;padding:7px;border-radius:0}
          QSlider::groove:horizontal {height:3px;background:#cedbd6}
          QSlider::handle:horizontal {width:12px;margin:-5px 0;border-radius:6px;background:#16745b}
        """)
        self.busy = True
        body = QWidget()
        self.memo_panel = None
        if scope:
            self.setCentralWidget(body)
        else:
            self.workspace = QSplitter(Qt.Horizontal)
            self.workspace.setChildrenCollapsible(False)
            self.workspace.setHandleWidth(4)
            self.workspace.addWidget(body)
            self.setCentralWidget(self.workspace)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        self.warning = QPushButton()
        self.warning.setObjectName('warning')
        self.warning.clicked.connect(self.resolve)
        self.warning.hide()
        layout.addWidget(self.warning)
        self.crumb = QLabel()
        self.crumb.setMargin(4)
        layout.addWidget(self.crumb)
        self.grid = g = Grid()
        self.flow = FlowUI(self)
        self.model = GridModel(self)
        g.setModel(self.model)
        g.setItemDelegate(NameDelegate(g))
        g.setSelectionMode(QAbstractItemView.ContiguousSelection)
        g.setEditTriggers(QAbstractItemView.AnyKeyPressed|QAbstractItemView.EditKeyPressed|QAbstractItemView.DoubleClicked)
        g.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        g.setWordWrap(False)
        g.horizontalHeader().setMinimumSectionSize(52)
        g.verticalHeader().setMinimumSectionSize(18)
        g.verticalHeader().setDefaultSectionSize(24)
        g.verticalHeader().setFixedWidth(43)
        g.clicked.connect(self.click)
        g.setContextMenuPolicy(Qt.CustomContextMenu)
        g.customContextMenuRequested.connect(self.context)
        g.horizontalHeader().sectionResized.connect(self.width_changed)
        g.verticalHeader().sectionResized.connect(self.height_changed)
        g.selectionModel().currentChanged.connect(self.enable)
        g.selectionModel().selectionChanged.connect(self.enable)
        layout.addWidget(g,1)
        self.body_layout = layout
        foot = QWidget()
        foot.setObjectName('foot')
        line = QHBoxLayout(foot)
        line.setContentsMargins(4,1,12,1)
        self.tabs = QTabBar()
        self.tabs.setProperty('sheets',True)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.currentChanged.connect(self.switch)
        self.tabs.tabBarDoubleClicked.connect(lambda i:self.rename() if i>=0 else None)
        line.addWidget(self.tabs,1)
        plus = QPushButton('＋')
        plus.setObjectName('plus')
        plus.setToolTip('添加工作表')
        plus.clicked.connect(self.add_sheet)
        line.addWidget(plus)
        self.tabs.setVisible(not scope)
        plus.setVisible(not scope)
        self.stats = QLabel()
        line.addWidget(self.stats)
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setToolTip('拖动调整表格缩放比例')
        self.zoom.setRange(70,180)
        self.zoom.setValue(100)
        self.zoom.setFixedWidth(100)
        self.zoom.valueChanged.connect(self.scale)
        line.addWidget(self.zoom)
        self.percent = QLabel('100%')
        line.addWidget(self.percent)
        layout.addWidget(foot)
        self.build_actions()
        self.view_version = None
        g.horizontalHeader().setSectionsMovable(True)
        g.horizontalHeader().setFirstSectionMovable(False)
        g.horizontalHeader().sectionMoved.connect(self.moved_column)
        self.zoom.valueChanged.connect(self.remember_view)
        self.render()
        self.restore_map = self.saved_map()
        if not self.scope:
            cfg = self.store.cfg
            file_ui.fit_window(self,cfg.get('main_rect'))
            if cfg.get('notes_open'):
                self.memo_action.setChecked(True)
                width = cfg.get('notes_width',350)
                self.workspace.setSizes([max(360,self.width()-width),width])

    def view_key(self):
        return self.scope or 'sheet:'+self.sheet['sid']

    def saved_map(self):
        if self.scope:
            return self.store.cfg.get('tables',{}).get(self.view_key(),{}).get('map',False)
        return self.store.cfg.get('root_active',False)

    def column_keys(self):
        return ['field:'+c for c in self.sheet['columns']]+['flow:'+c for c in flow.COLS]

    def restore_view(self):
        cfg = self.store.cfg
        self.view_version = self.store.generation,self.view_key()
        prefs = cfg.get('tables',{}).get(self.view_key(),{})
        self.tree.focus = prefs.get('focus')
        self.tree.view_order = dict(prefs.get('order',{}))
        self.tree.flat = prefs.get('flat',False) if self.scope else cfg.get('flat',False)
        self.tree.hidden = set(cfg.get('flow_collapsed' if self.scope else 'collapsed',[]))
        self.tree.freeze.setChecked(cfg.get('freeze',False))
        if not self.mapping:
            self.tree.buttons[int(self.tree.flat)].setChecked(True)
        self.model.query = prefs.get('query','')
        self.model.states = prefs.get('states',list(flow.STATES))
        self.zoom.blockSignals(True)
        self.zoom.setValue(prefs.get('zoom',100))
        self.zoom.blockSignals(False)
        self.sort_name = prefs.get('sort')
        self.desc = prefs.get('desc',False)
        self.column_order = prefs.get('columns',[])
        self.flow.widths = list(cfg.get('viewer_widths',self.flow.widths))
        for i,action in enumerate(self.flow.actions):
            action.blockSignals(True)
            action.setChecked(cfg.get(self.flow.keys[i],flow.COLS[i]!='所属路径'))
            action.blockSignals(False)
        self.restore_selection = prefs.get('selected')
        self.last_view = self.view_state()

    def view_state(self):
        selected = self.current() if not self.mapping else None
        return dict(selected=selected['id'] if selected else None,query=self.model.query,states=list(self.model.states),zoom=self.zoom.value(),focus=self.tree.focus,
                    desc=self.desc,sort=self.sort_name,columns=self.column_order,
                    map=self.mapping if self.scope else None,
                    flat=self.tree.flat if self.scope else None,order=dict(self.tree.view_order))

    def remember_view(self,*args):
        if self.busy or not hasattr(self,'last_view') or self.view_version!=(self.store.generation,self.view_key()):
            return
        state = self.view_state()
        if state!=self.last_view:
            prefs = dict(self.store.cfg.get('tables',{}))
            prefs[self.view_key()] = state
            self.store.settings(tables=prefs)
            self.last_view = state

    def moved_column(self,*args):
        if self.busy or self.mapping:
            return
        keys = self.column_keys()
        header = self.grid.horizontalHeader()
        self.column_order = sorted(keys,key=lambda c:header.visualIndex(keys.index(c)))
        self.remember_view()

    def export_excel(self):
        path,_ = QFileDialog.getSaveFileName(self,'导出完整Excel','我的计划-完整.xlsx','Excel 工作簿 (*.xlsx)',
                                              options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        file_ui.capture(self)
        self.store.export(path if path.lower().endswith('.xlsx') else path+'.xlsx')

    def dragEnterEvent(self,event):
        if not self.scope and file_ui.dropped_book(event):
            event.acceptProposedAction()

    def dropEvent(self,event):
        path = file_ui.dropped_book(event)
        if path and not self.scope:
            event.setDropAction(Qt.CopyAction)
            event.accept()
            self.perform(lambda:self.files.open(path))

    def showEvent(self,event):
        super().showEvent(event)
        if self.restore_map:
            self.restore_map = False
            self.show_map(restoring=True)

    @property
    def sheet(self):
        return self.store.book[self.store.active]

    def show_map(self,restoring=False):
        if self.mapping:
            return
        selected = self.current()
        if not self.canvas:
            self.canvas = RootView(self)
            self.body_layout.insertWidget(3,self.canvas.controls)
            self.body_layout.insertWidget(4,self.canvas,1)
        self.mapping = True
        if not self.scope:
            self.store.settings(root_active=True)
        self.undo.setShortcut('')
        self.redo.setShortcut('')
        self.grid.hide()
        self.crumb.hide()
        self.zoom.hide()
        self.canvas.controls.show()
        self.canvas.show()
        self.body_layout.activate()
        self.tree.map_button.setChecked(True)
        self.render()
        if not restoring and selected and selected['id'] in self.canvas.nodes:
            self.canvas.select(selected['id'])
        self.canvas.setFocus()

    def hide_map(self):
        if not self.mapping:
            return
        self.canvas.leave()
        if not self.scope:
            self.store.settings(root_active=False)
        self.undo.setShortcut('Ctrl+Z')
        self.redo.setShortcut('Ctrl+Y')
        self.mapping = False
        self.zoom.show()
        self.grid.show()
        self.grid.setFocus()

    def open_flow(self,t):
        if self.scope:
            self.hide_map()
            if self.editing() and QApplication.focusWidget():
                QApplication.focusWidget().clearFocus()
            self.scope = t['id']
            self.model.query = ''
            self.tree.view_order.clear()
            self.tree.focus = None
            self.tree.flat = False
            self.tree.buttons[0].setChecked(True)
            self.render()
            if self.saved_map():
                self.show_map()
            self.grid.scrollToTop()
            self.grid.horizontalScrollBar().setValue(0)
            self.grid.clearSelection()
            return
        if self.viewer is None:
            self.viewer = Table(self.app,t['id'],self)
        else:
            self.viewer.open_flow(t)
        self.viewer.showNormal()
        self.viewer.raise_()
        self.viewer.activateWindow()
        (self.viewer.canvas if self.viewer.mapping else self.viewer.grid).setFocus()

    def build_actions(self):
        if not self.scope:
            self.files = file_ui.Files(self)
        home,insert,fmt,data,rem,view,setup = [self.menuBar().addMenu(x) for x in
                                                ('开始','插入','格式','数据','提醒','视图','设置')]
        bar = QToolBar()
        bar.setMovable(False)
        bar.setIconSize(QSize(16,16))
        self.addToolBar(bar)
        self.grid_only = []
        def add(menu,title,fn,key='',pic=None):
            a = QAction(title,self)
            if key:
                a.setShortcut(key)
            a.setToolTip(title+('  '+key if key else ''))
            a.triggered.connect(lambda checked=False:self.perform(fn))
            menu.addAction(a)
            if menu==fmt or title in ('按状态筛选…','复制','粘贴','清除选中内容','向下填充','插入行','新增自定义列','删除自定义列','按当前列升序','按当前列降序','清除筛选','删除任务'):
                self.grid_only.append(a)
            if pic in (0,1):
                a.setIcon(icon(pic))
                bar.addAction(a)
            return a
        self.add = add(home,'新增',self.add_task,'Ctrl+N',0)
        self.add.setToolTip('未选任务时新增分类，选中后新增同级  Ctrl+N' if not self.scope else '新增同级任务  Ctrl+N')
        bar.widgetForAction(self.add).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        bar.widgetForAction(self.add).setObjectName('add')
        self.sub = add(insert,'新增子级',self.child,'Ctrl+Shift+N',1)
        bar.widgetForAction(self.sub).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.edit = add(home,'编辑任务',lambda:self.app.edit(self.current()),'',2)
        self.finish = add(home,'完成',lambda:self.app.finish(self.current()),'',4)
        self.delete = add(home,'删除任务',self.remove,'Ctrl+-',3)
        self.undo = add(home,'撤销',lambda:self.canvas.undo_canvas() if self.mapping else self.store.undo(),'Ctrl+Z','↶')
        self.redo = add(home,'重做',lambda:self.canvas.undo_canvas(True) if self.mapping else self.store.undo(True),'Ctrl+Y','↷')
        home.addSeparator()
        add(home,'复制',self.copy,'Ctrl+C')
        add(home,'粘贴',self.paste,'Ctrl+V')
        add(home,'向下填充',lambda:self.paste(True),'Ctrl+D')
        add(home,'清除选中内容',self.clear,'Delete')
        if self.scope:
            add(home,'关闭流程',self.close)
        else:
            add(home,'退出程序',self.app.quit)
        add(insert,'插入行',self.insert_row,'Ctrl++')
        add(insert,'新增自定义列',self.add_column)
        add(insert,'删除自定义列',self.remove_column)
        if not self.scope:
            add(insert,'新建工作表',self.add_sheet,'Shift+F11')
        add(fmt,'加粗',lambda:self.style('bold'),'Ctrl+B','𝐁')
        add(fmt,'文字颜色…',lambda:self.style('fg'))
        add(fmt,'填充颜色…',lambda:self.style('bg'))
        add(fmt,'清除格式',lambda:self.style(''))
        add(fmt,'条件格式 · 大于数值',self.rule)
        add(fmt,'清除本列条件格式',lambda:self.store.change(lambda s:s['rules'].pop(self.column(),None)))
        add(data,'按当前列升序',lambda:self.sort(False),'','↑')
        add(data,'按当前列降序',lambda:self.sort(True),'','↓')
        self.filter_action = add(data,'筛选…',self.filter,'Ctrl+F','筛选')
        self.filter_action.setCheckable(True)
        self.filter_action.triggered.connect(self.sync_filter)
        add(data,'按状态筛选…',lambda:state_ui.filter_dialog(self))
        add(data,'清除筛选',lambda:self.filter(True),'','清除')
        data.addSeparator()
        if not self.scope:
            add(data,'重命名工作表',self.rename)
            add(data,'删除工作表',self.delete_sheet)
        self.alarm_action = add(rem,'设置任务提醒…',lambda:self.app.edit(self.current()))
        self.pause = add(rem,'暂停提醒',lambda:self.app.pause(self.current()))
        add(rem,'提醒规则…',self.app.settings)
        self.float_action = add(view,'桌面挂件',lambda:self.app.floating(self.float_action.isChecked()))
        self.float_action.setCheckable(True)
        add(view,'展开或收起已完成',self.fold)
        self.tree = Tree(self,bar,view)
        self.flow.setup(view,insert)
        if not self.scope:
            bar.addSeparator()
            self.memo_action = bar.addAction(memo_icon(),'便利贴')
            bar.widgetForAction(self.memo_action).setMinimumSize(31,26)
            self.memo_action.setCheckable(True)
            self.memo_action.toggled.connect(self.toggle_memos)
        g = self.grid
        g.horizontalHeader().sorting = True
        g.horizontalHeader().sectionClicked.connect(self.sort_header)
        add(view,'恢复 100% 缩放',lambda:self.canvas.zoom_to(1) if self.mapping else self.zoom.setValue(100))
        add(setup,'软件设置…',self.app.settings)
        add(setup,'打开数据所在文件夹',lambda:os.startfile(str(self.store.path.parent)))
        add(setup,'更改数据存储位置…',self.move_data)

    def toggle_memos(self,show):
        if self.memo_panel is None:
            self.memo_panel = MemoPanel(self.store)
            self.memo_panel.setMinimumWidth(272)
            self.workspace.addWidget(self.memo_panel)
            self.workspace.setStretchFactor(0,1)
            self.workspace.setStretchFactor(1,0)
            self.workspace.setSizes([max(360,self.width()-355),350])
        self.memo_panel.setVisible(show)
        if show:
            self.memo_panel.open_panel()
        else:
            (self.canvas if self.mapping else self.grid).setFocus()

    def perform(self,fn):
        try:
            fn()
            return True
        except Exception as exc:
            QMessageBox.warning(self,'操作未完成',str(exc))
            return False

    def editing(self):
        if self.viewer and self.viewer.isVisible() and self.viewer.editing():
            return True
        field = QApplication.focusWidget()
        return self.tree.frozen.state()==QAbstractItemView.EditingState or self.grid.state()==QAbstractItemView.EditingState or bool(field and field.property('flowInput'))

    def current(self):
        if self.mapping:
            return self.canvas.task()
        if not self.grid.selectionModel().hasSelection():
            return None
        t = self.model.task(self.grid.currentIndex().row())
        return dict(t) if t and t['title'] else None

    def enable(self,*args):
        if self.busy:
            return
        t = self.current()
        for action in self.grid_only:
            action.setProperty('unavailable','请切换到树形或平铺视图')
            action.setEnabled(not self.mapping)
        for a in (self.edit,self.sub,self.finish,self.pause,self.alarm_action):
            a.setProperty('unavailable','请先选中任务')
            a.setEnabled(bool(t))
        self.pause.setText('恢复提醒' if t and t['paused'] else '暂停提醒')
        label = '重新打开' if t and flow.ended(t) else '标为成功'
        self.finish.setText(label)
        self.finish.setToolTip(label)
        self.undo.setProperty('unavailable','没有可撤销的修改')
        self.redo.setProperty('unavailable','没有可重做的修改')
        self.undo.setEnabled(bool(self.store.history) or self.mapping and self.canvas.can_layout_undo())
        self.redo.setEnabled(bool(self.store.future) or self.mapping and self.canvas.can_layout_undo(True))
        self.float_action.setChecked(self.store.cfg['floating'])

    def scale(self):
        self.busy = True
        scale = self.zoom.value()/100
        self.percent.setText(f'{self.zoom.value()}%')
        self.grid.setStyleSheet('QTableView {font-size:%dpx}'%round(13*scale))
        self.grid.verticalHeader().setDefaultSectionSize(round(24*scale))
        for j,c in enumerate(self.sheet['columns']):
            self.grid.setColumnWidth(j,round(self.sheet['widths'].get(c,120)*scale))
        for r in range(1,self.model.rowCount()):
            t = self.model.task(r)
            h = (t or {}).get('height',24)
            if self.tree.category(t):
                h = max(32,h)
            self.grid.setRowHeight(r,round(h*scale))
        self.busy = False

    def width_changed(self,j,old,v):
        if not self.busy and v>0 and self.flow.start()<=j<self.flow.start()+len(flow.COLS):
            self.flow.widths[j-self.flow.start()] = v
            self.store.settings(viewer_widths=self.flow.widths)

        if not self.busy and v>0 and j<len(self.sheet['columns']):
            col = self.sheet['columns'][j]
            self.perform(lambda:self.store.change(lambda s:s['widths'].update({col:round(v*100/self.zoom.value())})))

    def height_changed(self,r,old,v):
        if not self.busy and v>0 and self.model.task(r):
            i = self.model.physical(r)
            self.perform(lambda:self.store.change(lambda s:s['rows'][i].update(height=round(v*100/self.zoom.value()))))

    def render(self):
        if self.scope:
            loc = self.store.find(self.scope)
            if not loc or loc[0]!=self.store.active:
                self.close()
                return
            self.setWindowTitle('流程 · '+self.store.index[self.scope]['title'])
        if self.view_version and self.view_version[0]!=self.store.generation:
            if self.mapping and not self.saved_map():
                self.hide_map()
            elif not self.mapping and self.saved_map():
                self.restore_view()
                self.show_map()
                return
        self.busy = True
        if self.view_version!=(self.store.generation,self.view_key()):
            self.restore_view()
        idx = self.grid.currentIndex()
        r,c = max(0,idx.row()),max(0,idx.column())
        pos = self.grid.verticalScrollBar().value()
        tabs = self.tabs
        names = [s['name'] for s in self.store.book]
        if [tabs.tabText(i) for i in range(tabs.count())]!=names:
            while tabs.count():
                tabs.removeTab(0)
            for name in names:
                tabs.addTab(name)
        tabs.setCurrentIndex(self.store.active)
        had_selection = self.grid.selectionModel().hasSelection()
        self.grid.clearSpans()
        self.model.refresh()
        if self.mapping:
            self.crumb.hide()
            self.canvas.sync()
            self.busy = False
        else:
            self.scale()
            self.flow.draw()
            for row in range(1,len(self.model.order)+1):
                if self.tree.category(self.model.task(row)):
                    self.grid.setSpan(row,0,1,self.model.columnCount())
            self.tree.pin()
            r = min(r,self.model.rowCount()-1)
            c = self.tree.col if self.tree.category(self.model.task(r)) else min(c,self.model.columnCount()-1)
            self.grid.setCurrentIndex(self.model.index(r,c))
            if not had_selection:
                self.grid.clearSelection()
            self.grid.verticalScrollBar().setValue(pos)
            if hasattr(self,'restore_selection'):
                key = self.restore_selection
                del self.restore_selection
                self.grid.clearSelection()
                if key:
                    self.tree.select(key)
        categories = len(self.tree.categories)
        total = len(self.store.index)-len(flow.category_ids(self.store.index.values()))
        count = self.model.done
        self.sync_filter()
        prefix = '筛选中  ·  ' if self.model.filtering and not self.mapping else ''
        items = [self.store.index[k] for k in self.tree.members-self.tree.categories if k in self.store.index]
        finished = sum(flow.ended(x) for x in items)
        summary = f'分类 {categories}    进行与待办 {len(items)-finished}    结束 {finished}    成功 {count}'
        rate,goal,trial = flow.rates(items)
        self.stats.setToolTip(f'结束率 {rate}   目标达成率 {goal}   尝试成功率 {trial}')
        if self.scope:
            owner = self.store.index[self.scope]
            summary += f'    {flow.mode(owner)}    进度 {flow.progress(owner,self.sheet["rows"])}%'
        else:
            summary += f'    全部工作表 {total} 项'
        self.stats.setText(prefix+summary+'    ')
        if self.viewer and self.viewer.isVisible() and not self.viewer.editing():
            self.viewer.render()
        self.remember_view()
        self.enable()
        self.show_error()

    def save_feedback(self,saving):
        if getattr(self.stats,'saving',False)!=saving:
            self.stats.saving = saving
            if saving:
                self.stats.setCursor(Qt.BusyCursor)
            else:
                self.stats.unsetCursor()

    def show_error(self):
        err = self.store.error or self.store.notice
        self.warning.setVisible(bool(err))
        if err:
            self.warning.setText(('自动保存异常，点击处理  ·  ' if self.store.error else '')+err[:86])
            self.warning.setToolTip(err)

    def resolve(self):
        if not self.store.error:
            self.store.notice = ''
        else:
            if self.store.dirty and digest(self.store.path)!=self.store.base:
                if self.confirm('工作簿已在外部修改。保留外部原件为独立备份，并使用本软件中的修改继续工作？'):
                    self.perform(self.store.keep_local)
            else:
                self.perform(self.store.resolve)
        self.show_error()

    def move_data(self):
        path = QFileDialog.getExistingDirectory(self,'选择数据文件夹',str(self.store.path.parent))
        if path:
            self.store.relocate(path)
            self.setWindowTitle('拾时 · '+self.store.path.name)

    def switch(self,i):
        if self.busy or i<0:
            return
        if self.mapping:
            self.canvas.finish()
        self.remember_view()
        self.store.activate(i)
        self.model.query = ''
        self.tree.focus = None
        self.render()
        if not self.current():
            self.grid.scrollToTop()

    def add_task(self):
        t = self.current()
        if t:
            return self.create(t,'peer')
        if self.mapping:
            return self.canvas.edit_node(None,'child')
        self.begin_task(not self.scope)

    def begin_task(self,category=False):
        if self.mapping:
            return self.canvas.edit_node(None,'child')
        self.tree.focus = None
        self.grid.setFocus()
        self.model.query = ''
        self.model.states = list(flow.STATES)
        self.render()
        if category:
            idx = self.model.begin_category()
            if not self.tree.flat:
                self.grid.setSpan(idx.row(),0,1,self.model.columnCount())
        else:
            idx = self.model.index(len(self.model.order)+1,self.tree.col)
        self.grid.setCurrentIndex(idx)
        self.grid.scrollTo(idx,QAbstractItemView.EnsureVisible)
        self.grid.edit(idx)

    def reveal(self,key,keep_view=False):
        if self.mapping:
            self.hide_map()
        pos = self.store.find(key)
        if pos:
            i,j = pos
            self.store.activate(i)
            if self.view_version!=(self.store.generation,self.view_key()):
                self.restore_view()
            self.model.query = ''
            self.model.states = list(flow.STATES)
            if not keep_view:
                self.tree.focus = None
                self.tree.flat = False
                self.tree.buttons[0].setChecked(True)
            chain = flow.path(self.store.index,self.sheet['rows'][j])
            if self.scope and self.scope not in [x['id'] for x in chain[:-1]]:
                return
            for x in chain[:-1]:
                self.tree.hidden.discard(x['id'])
            self.tree.remember()
            self.render()
            idx = self.model.index(self.model.order.index(j)+1,self.sheet['columns'].index('任务名称'))
            self.grid.setCurrentIndex(idx)
            self.grid.scrollTo(idx,QAbstractItemView.PositionAtCenter)

    def fold(self):
        if self.mapping:
            for t in self.sheet['rows']:
                if t['done'] and self.canvas.group.get(t['id']):
                    self.canvas.closed.symmetric_difference_update([t['id']])
            self.canvas.layout_tree(reflow=True)
            self.canvas.saver.start(200)
            return
        if self.tree.flat:
            self.tree.switch(False)
        for t in self.sheet['rows']:
            if t['done'] and t['id'] in self.tree.groups and t['id'] in self.tree.members:
                self.tree.hidden.symmetric_difference_update([t['id']])
        self.tree.save()

    def click(self,index,view=None):
        if index.row()==0:
            self.fold()
        elif self.model.task(index.row()) and index.column()==self.sheet['columns'].index('状态'):
            g = view or self.grid
            rect = g.visualRect(index)
            t = self.model.task(index.row())
            if not t['title'] or self.tree.category(t):
                return
            if getattr(g,'press_x',-1)>=rect.right()-19:
                self.perform(lambda:self.store.finish(t))
                return
            menu = self.cell_menu(index)
            menu.exec(g.viewport().mapToGlobal(rect.bottomLeft()))
            menu.deleteLater()
        elif index.column()==self.flow.start() and self.model.task(index.row()):
            t = self.model.task(index.row())
            if t['title']:
                self.open_flow(t)
        elif index.flags() & Qt.ItemIsEditable and len(self.grid.selectedIndexes())==1:
            if index.column()!=self.tree.col or not self.current():
                (view or self.grid).edit(index)

    def child(self):
        if self.current():
            self.create(self.current(),'child')

    def create(self,t,kind):
        if self.mapping:
            return self.canvas.edit_node(t,kind)
        self.grid.setFocus()
        self.model.query = ''
        self.model.states = list(flow.STATES)
        if kind=='child':
            self.tree.hidden.discard(t['id'])
        elif kind in ('peer','next'):
            self.tree.hidden.discard(t.get('parent'))
        if self.tree.focus==t['id'] and kind!='child':
            self.tree.focus = None
        self.render()
        idx = self.model.begin_child(t,kind)
        if self.model.draft.get('category') and not self.tree.flat:
            self.grid.setSpan(idx.row(),0,1,self.model.columnCount())
        self.grid.setCurrentIndex(idx)
        self.grid.scrollTo(idx,QAbstractItemView.EnsureVisible)
        self.grid.edit(idx)

    def context(self,pos,view=None):
        view = view or self.grid
        idx = view.indexAt(pos)
        if not idx.isValid() or idx.row()==0:
            return
        menu = self.cell_menu(idx)
        if not menu.isEmpty():
            menu.exec(view.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def cell_menu(self,idx):
        self.grid.setCurrentIndex(idx)
        menu = QMenu(self)
        t,col = self.current(),self.column()
        if not t:
            if col=='任务名称':
                menu.addAction(self.add)
            return menu
        def edit():
            self.grid.setFocus()
            self.grid.edit(idx)
        if col=='任务名称':
            menu.addAction('重命名',edit)
            task_links.add_menu(menu,self,self.store,t,lambda:self.flow.details(t,t,4))
            self.flow.task_menu(menu,t,col)
            menu.addAction(self.delete)
        elif col in ('任务流程','状态'):
            self.flow.task_menu(menu,t,col)
        elif col=='所属路径':
            menu.addAction('定位至树形结构',lambda:self.reveal(t['id']))
        elif col=='整体进度':
            def progress():
                pc,ok = QInputDialog.getInt(self,'进度','百分比（-1 为自动汇总）',t.get('progress',-1),-1,100)
                if ok:
                    def change(s):
                        row = flow.find(s['rows'],t['id'])
                        if pc<0:
                            row.pop('progress',None)
                        else:
                            row['progress'] = pc
                    self.perform(lambda:self.store.change(change))
            menu.addAction('设置进度…',progress)
        elif col=='重要程度':
            for name in PRIORITIES:
                menu.addAction(name,lambda checked=False,n=name:self.model.setData(idx,n))
        elif col in COMPUTED:
            menu.addAction('复制'+col,lambda:QApplication.clipboard().setText(str(idx.data() or '')))
        else:
            menu.addAction('编辑'+col,edit)
            menu.addAction('清空'+col,lambda:self.model.setData(idx,''))
            if col=='提醒时间':
                menu.addAction(self.pause)
            if col in ('开始时间','截止时间'):
                key = 'a' if col=='开始时间' else 'b'
                if t[key] is not None:
                    sub = menu.addMenu('时间精度')
                    for unit in UNITS:
                        act = sub.addAction(unit)
                        act.setCheckable(True)
                        act.setChecked(t.get(key+'_unit','分钟')==unit)
                        act.triggered.connect(lambda checked=False,u=unit:self.unit(t,key,u))
        return menu

    def unit(self,t,key,u):
        stamp = boundary(t[key],u,key=='b')
        if stamp!=t[key]:
            t.pop('anchor',None)
        t[key],t[key+'_unit'] = stamp,u
        self.perform(lambda:self.store.save(t,True))

    def column(self):
        return (self.sheet['columns']+list(flow.COLS))[max(0,self.grid.currentIndex().column())]

    def selection(self):
        return [(self.model.physical(x.row()),self.sheet['columns'][x.column()])
                for x in self.grid.selectedIndexes() if self.model.physical(x.row())>=0 and x.column()<self.flow.start()]

    def insert_row(self):
        if self.scope:
            self.begin_task()
            return
        i = max(0,min(self.model.physical(self.grid.currentIndex().row()),len(self.sheet['rows'])))
        self.store.change(lambda s:s['rows'].insert(i,new()))

    def remove(self):
        indices = {i for i,c in self.selection() if i<len(self.sheet['rows'])}
        if not indices:
            return
        if len(indices)>1 and len(indices)==len(self.sheet['rows']) and not self.confirm('清空当前工作表的全部行？'):
            return
        self.delete_keys({self.sheet['rows'][i]['id'] for i in indices})

    def delete_keys(self,keys):
        whole = False
        if any(v.get('parent') in keys and v['id'] not in keys for v in self.sheet['rows']):
            dlg = QMessageBox(self)
            dlg.setWindowTitle('删除任务')
            dlg.setText('如何处理下级任务？')
            keep = dlg.addButton('仅删除选中任务，提升下级',QMessageBox.AcceptRole)
            branch = dlg.addButton('删除整个分支',QMessageBox.DestructiveRole)
            dlg.addButton(QMessageBox.Cancel)
            dlg.exec()
            if dlg.clickedButton() not in (keep,branch):
                return
            whole = dlg.clickedButton()==branch
        self.store.change(lambda s:flow.remove(s,keys,whole))

    def confirm(self,msg):
        return QMessageBox.question(self,'确认操作',msg,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

    def clear(self):
        selected = self.selection()
        if any(c=='任务名称' for i,c in selected):
            if len({c for i,c in selected}) in (1,len(set(self.sheet['columns'])-LEGACY_COLUMNS)):
                self.remove()
                return
            raise ValueError('涉及任务名称时，请使用删除行。')
        def action(s):
            for i,c in selected:
                if i<len(s['rows']) and s['rows'][i]['title'].strip() and c not in ('状态','所属任务'):
                    enter(s,i,c,'')
        self.store.change(action)

    def add_sheet(self):
        name,ok = QInputDialog.getText(self,'新建工作表','名称',text='计划'+str(len(self.store.book)+1))
        if ok:
            self.store.commit(self.store.book+[sheet(name.strip())])
            self.switch(len(self.store.book)-1)

    def rename(self):
        name,ok = QInputDialog.getText(self,'重命名工作表','名称',text=self.sheet['name'])
        if ok:
            self.store.change(lambda s:s.update(name=name.strip()))

    def delete_sheet(self):
        if len(self.store.book)==1:
            raise ValueError('至少保留一个工作表。')
        if self.confirm('删除「'+self.sheet['name']+'」及其中的全部任务？'):
            b = list(self.store.book)
            deleted = b.pop(self.store.active)
            if deleted.get('templates'):
                from copy import deepcopy
                b[0] = deepcopy(b[0])
                templates = b[0].setdefault('templates',{})
                for name,pattern in deleted['templates'].items():
                    while name in templates:
                        name = deleted['name']+' / '+name
                    templates[name] = pattern
            self.store.commit(b)
            self.switch(self.store.active)

    def add_column(self):
        name,ok = QInputDialog.getText(self,'新增列','列名')
        if ok:
            if name.strip() in LEGACY_COLUMNS:
                raise ValueError('此名称由旧版工作簿保留，请换一个列名。')
            self.store.change(lambda s:s['columns'].append(name.strip()))

    def remove_column(self):
        col = self.column()
        if col in FIELDS.values() or self.grid.currentIndex().column()>=self.flow.start():
            raise ValueError('任务系统列需要保留，可删除自定义列。')
        def action(s):
            s['columns'].remove(col)
            s['rules'].pop(col,None)
            s['widths'].pop(col,None)
            if col in s.get('hidden',[]):
                s['hidden'].remove(col)
            for t in s['rows']:
                if col in t.get('literal',[]):
                    t['literal'].remove(col)
                for field in ('extra','styles','formats'):
                    t.get(field,{}).pop(col,None)
        self.store.change(action)

    def sort_header(self,j):
        self.grid.setCurrentIndex(self.model.index(max(1,self.grid.currentIndex().row()),j))
        desc = self.sort_name==self.column_keys()[j] and not self.desc
        self.perform(lambda:self.sort(desc))

    def sort(self,descending):
        col = self.column()
        def key(t):
            if col=='整体进度':
                return flow.progress(t,self.sheet['rows'])
            if col=='所属路径':
                return '/'.join(x['title'] for x in flow.path(self.store.index,t)[:-1])
            if col in flow.COLS:
                return ' '.join(z['title'] for z in flow.current(flow.children(self.sheet['rows'],t['id'])))
            if col in ('开始时间','截止时间'):
                stamp = t['a' if col=='开始时间' else 'b']
                return (int(stamp is None) * (-1 if descending else 1),stamp or 0)
            if col=='提醒时间':
                return (int(not t.get('alarms')) * (-1 if descending else 1),min((a[0] for a in t.get('alarms',[])),default=0))
            v = value(t,col,self.model.owners)
            return (0,v) if isinstance(v,(int,float)) else (1,str(v).casefold())
        current = self.current()
        self.sort_name,self.desc = self.column_keys()[self.grid.currentIndex().column()],descending
        def order(s):
            if self.tree.flat:
                flow.rank(sorted(s['rows'],key=key,reverse=descending),'flat_pos')
            else:
                for p in self.tree.groups:
                    flow.rank(sorted(flow.children(s['rows'],p,'pos'),key=key,reverse=descending),'pos')
        if self.scope:
            tasks = [t for t in self.sheet['rows'] if t['id'] in self.tree.members and t['title']]
            self.tree.view_order = {x['id']:i for i,x in enumerate(sorted(tasks,key=key,reverse=descending))}
        else:
            self.store.change(order)
        self.render()
        if current:
            self.tree.select(current['id'])

    def sync_filter(self):
        self.filter_action.setChecked(self.model.filtering and not self.mapping)
        self.filter_action.setToolTip('搜索树根任务  Ctrl+F' if self.mapping else '筛选  Ctrl+F')

    def filter(self,clear=False):
        if self.mapping:
            self.canvas.search.setFocus()
            self.canvas.search.selectAll()
            return
        query,ok = ('',True) if clear else QInputDialog.getText(self,'筛选','包含文字',text=self.model.query)
        if ok:
            if clear:
                self.model.states = list(flow.STATES)
            self.model.query = query.casefold()
            self.render()

    def style(self,field):
        selected = self.selection()
        if field in ('fg','bg'):
            color = QColorDialog.getColor(parent=self)
            if not color.isValid():
                return
        def action(s):
            for i,col in selected:
                if i>=len(s['rows']) or not s['rows'][i]['title'].strip():
                    continue
                styles = s['rows'][i].setdefault('styles',{})
                fmt = styles.setdefault(col,{})
                if field=='bold':
                    fmt[field] = not fmt.get(field)
                elif field:
                    fmt[field] = color.name()
                else:
                    styles.pop(col,None)
        self.store.change(action)

    def rule(self):
        if self.grid.currentIndex().column()>=self.flow.start():
            return
        v,ok = QInputDialog.getDouble(self,'条件格式','本列大于以下数值时填充浅黄色')
        if ok:
            self.store.change(lambda s:s['rules'].update({self.column():v}))

    def copy(self):
        cells = self.grid.selectedIndexes()
        rows = {}
        for x in sorted(cells,key=lambda i:(i.row(),i.column())):
            if x.row() and x.column()<self.flow.start():
                rows.setdefault(x.row(),[]).append('' if self.sheet['columns'][x.column()] in COMPUTED else x.data(Qt.EditRole) or '')
        out = io.StringIO()
        csv.writer(out,delimiter='\t',lineterminator='\n').writerows(rows.values())
        QApplication.clipboard().setText(out.getvalue())

    def paste(self,fill=False):
        if self.grid.currentIndex().column()>=self.flow.start():
            return
        if fill:
            selected = [x for x in self.grid.selectedIndexes() if x.column()<self.flow.start()]
            if not selected:
                return
            start = min(x.row() for x in selected)
            if not start:
                return
            data = [[x.data(Qt.EditRole) or '' for x in sorted(selected,key=lambda i:i.column()) if x.row()==start]]
            data *= len({x.row() for x in selected})
            col = min(x.column() for x in selected)
        else:
            data = list(csv.reader(io.StringIO(QApplication.clipboard().text()),delimiter='\t'))
            idx = self.grid.currentIndex()
            start,col = max(1,idx.row()),max(0,idx.column())
        def action(s):
            targets = [c for c in s['columns'][col:] if c not in LEGACY_COLUMNS]
            for r,line in enumerate(data,start):
                i = self.model.physical(r)
                if not any(v.strip() for v in line) and s['columns'][col] not in ('开始时间','截止时间','提醒时间'):
                    continue
                if self.tree.category(self.model.task(r)) and (col!=self.tree.col or len(line)>1):
                    raise ValueError('分类行只可编辑名称。请从任务行开始粘贴，或切换到平铺视图。')
                for j,text in enumerate(line):
                    if j>=len(targets):
                        raise ValueError('粘贴范围超出工作表，请先添加列。')
                    name = targets[j]
                    if name in COMPUTED and text and not fill:
                        raise ValueError('时间信息为计算列，请将数据粘贴到可编辑列。')
                    enter(s,i,name,text,self.scope)
        self.store.change(action)

    def closeEvent(self,event):
        if self.scope:
            if self.mapping:
                self.canvas.finish()
                self.canvas.remember()
            if self.editing() and QApplication.focusWidget():
                QApplication.focusWidget().clearFocus()
            event.accept()
            return
        event.ignore()
        if not self.app.tray.isVisible():
            self.perform(self.app.quit)
            return
        if self.perform(lambda:file_ui.capture(self)):
            if self.viewer:
                self.viewer.close()
            self.hide()
