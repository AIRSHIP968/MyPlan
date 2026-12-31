"""挂件即时设置。仅向 Plan 提交配置。"""
from PySide6.QtCore import Qt,QSignalBlocker
from PySide6.QtGui import QColor,QIcon,QPixmap
from branch_colors import MODES,NAMES,TONES
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,
    QTabWidget,QWidget,QTreeWidget,QTreeWidgetItem,QComboBox,QLabel,QCheckBox,QPushButton)
from dialogs import box,spin,button,widget_opacity
from widget_options import options,defaults,hierarchy,FIELDS,LEVELS,TIMES
from state_ui import StateChecks
import flow


class WidgetPanel(QDialog):
    def __init__(self,app,parent=None):
        super().__init__(parent)
        self.app = app
        self.setWindowTitle('桌面挂件 · 即时设置')
        self.resize(410,490)
        self.layout_box = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.layout_box.addWidget(self.tabs)
        self.build()
        row = QHBoxLayout()
        row.addWidget(button('恢复默认',self.reset))
        row.addStretch()
        row.addWidget(button('完成',self.accept,True))
        self.layout_box.addLayout(row)

    def save(self,**values):
        store = self.app.store
        store.settings(widget_tree=dict(options(store.cfg),**values))
        self.app.apply()

    def reset(self):
        self.app.store.settings(widget_tree=defaults(),opacity=90,widget_layer='底层',widget_configured=True)
        self.app.apply()
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            w.deleteLater()
        self.build()

    def page(self,name):
        page = QWidget()
        self.tabs.addTab(page,name)
        return QVBoxLayout(page)

    def build(self):
        cfg = self.app.store.cfg
        opt = options(cfg)
        tab = self.page('状态')
        self.states = StateChecks(opt['states'])
        tab.addWidget(self.states)
        self.states.itemChanged.connect(lambda *_:self.save(states=self.states.selected()))
        tab.addWidget(button('隐藏全部已结束任务',lambda:self.states.topLevelItem(2).setCheckState(0,Qt.Unchecked)))
        def checks(tab,key,items):
            widgets = []
            def changed():
                self.save(**{key:[k for k,b in zip(items,widgets) if b.isChecked()]})
            for name in items:
                b = box({'正常进行':'其他未到期任务','尚未开始':'尚未到达开始时间'}.get(name,name),name in opt[key])
                widgets.append(b)
                tab.addWidget(b)
                b.toggled.connect(changed)
        tab = self.page('时间层级')
        checks(tab,'times',TIMES)
        level = QComboBox()
        level.addItems(LEVELS)
        level.setCurrentIndex(opt['level'])
        tab.addWidget(level)
        depth = spin(opt['depth'],1,100000,' 级')
        depth.setProperty('unavailable','请先选择自定义深度')
        depth.setEnabled(level.currentIndex()==4)
        tab.addWidget(depth)
        level.currentIndexChanged.connect(lambda i:(depth.setEnabled(i==4),self.save(level=i)))
        depth.valueChanged.connect(lambda n:self.save(depth=n))
        tab.addStretch()
        tab = self.page('分支')
        row = QHBoxLayout()
        row.addWidget(button('全选',lambda:self.all_branches(True)))
        row.addWidget(button('取消全选',lambda:self.all_branches(False)))
        tab.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        tab.addWidget(self.tree)
        self.nodes = {}
        self.groups,self.order = hierarchy(self.app.store.tasks())
        for t,d in self.order:
            item = QTreeWidgetItem(self.nodes.get(t.get('parent'),self.tree),[t['title']])
            item.setData(0,Qt.UserRole,t['id'])
            self.nodes[t['id']] = item
        self.update_checks()
        self.tree.expandToDepth(1)
        self.tree.itemChanged.connect(self.branch)
        tab = self.page('内容')
        checks(tab,'fields',FIELDS)
        tab.addStretch()
        tab = self.page('背景')
        form = QFormLayout()
        tab.addLayout(form)
        mode = self.fill_mode = QComboBox()
        mode.addItems(MODES)
        mode.setCurrentText(opt['fill_mode'])
        form.addRow('配色模式',mode)
        tones = self.fill_color = QComboBox()
        for color,name in zip(TONES,NAMES):
            swatch = QPixmap(16,16)
            swatch.fill(QColor(color))
            tones.addItem(QIcon(swatch),name,color)
        if tones.findData(opt['fill_color'])<0:
            tones.addItem(opt['fill_color'],opt['fill_color'])
        tones.setCurrentIndex(tones.findData(opt['fill_color']))
        tones.setProperty('unavailable','请先选择统一颜色')
        form.addRow('统一色系',tones)
        strength = self.fill_strength = spin(opt['fill_strength'],0,160,'%')
        strength.setKeyboardTracking(False)
        strength.setProperty('unavailable','请先启用背景填充')
        form.addRow('填充强度',strength)
        note = QLabel('默认强度下，一级分类填充 32%，二级分支 24%，更深的分支 21%，普通任务 12%。')
        note.setWordWrap(True)
        tab.addWidget(note)
        note = QLabel('激活挂件，右键一级分类选择蓝绿、紫粉、暖色或自然色系。右键下级父任务可指定分支颜色，普通任务跟随所属分支。')
        note.setWordWrap(True)
        tab.addWidget(note)
        tab.addStretch()
        def restore():
            for control,value in ((mode,3),(tones,1),(strength,100)):
                with QSignalBlocker(control):
                    if control is strength:
                        control.setValue(value)
                    else:
                        control.setCurrentIndex(value)
            controls(mode.currentText())
            self.save_fill(fill_mode=MODES[3],fill_color=TONES[1],fill_strength=100,
                           color_slots={},families={},branch_colors={})
        self.restore_colors = button('恢复默认配色',restore)
        self.restore_colors.setToolTip('清除手动配色，保留筛选、收展和背景不透明度')
        tab.addWidget(self.restore_colors)
        def controls(name):
            tones.setEnabled(name==MODES[1])
            strength.setEnabled(name!=MODES[0])
        controls(mode.currentText())
        mode.currentTextChanged.connect(controls)
        mode.currentTextChanged.connect(lambda name:self.save_fill(fill_mode=name))
        tones.currentIndexChanged.connect(lambda _:self.save_fill(fill_color=tones.currentData()))
        strength.valueChanged.connect(lambda value:self.save_fill(fill_strength=value))
        tab = self.page('窗口')
        form = QFormLayout()
        tab.addLayout(form)
        def setting(**kw):
            self.app.store.settings(widget_configured=True,**kw)
            self.app.apply()
        layer = QComboBox()
        layer.addItems(['底层','普通','置顶'])
        layer.setCurrentText(cfg['widget_layer'])
        layer.currentTextChanged.connect(lambda v:setting(widget_layer=v,opacity=opacity.value()))
        form.addRow('窗口层级',layer)
        opacity = self.opacity = spin(widget_opacity(cfg),30,100,'%')
        opacity.valueChanged.connect(lambda v:setting(opacity=v))
        opacity.setToolTip('仅调整挂件底色，文字和图标保持清晰')
        form.addRow('背景不透明度',opacity)
        for key,title,num,low,high,unit in [('lock','无操作自动锁定','seconds',1,86400,' 秒'),('auto','按任务数调整高度','maximum',120,4000,' px')]:
            on = box(title,opt[key])
            value = spin(opt[num],low,high,unit)
            value.setProperty('unavailable','请先启用'+title)
            value.setEnabled(opt[key])
            on.toggled.connect(lambda b,k=key,w=value:(w.setEnabled(b),self.save(**{k:b})))
            value.valueChanged.connect(lambda n,k=num:self.save(**{k:n}))
            form.addRow(on,value)
        tab.addWidget(QLabel('调整窗口大小可切换到手动高度。'))
        tab.addStretch()

    def save_fill(self,**values):
        store = self.app.store
        store.settings(widget_tree=dict(options(store.cfg),**values))
        self.app.widget.redraw()

    def update_checks(self):
        opt = options(self.app.store.cfg)
        enabled = {None:opt['base']}
        with QSignalBlocker(self.tree):
            for t,d in self.order:
                k = t['id']
                enabled[k] = opt['branches'].get(k,enabled[t.get('parent')])
            for t,d in reversed(self.order):
                k = t['id']
                states = {self.nodes[c['id']].checkState(0) for c in self.groups[k]}
                states.add(Qt.Checked if enabled[k] else Qt.Unchecked)
                self.nodes[k].setCheckState(0,states.pop() if len(states)==1 else Qt.PartiallyChecked)

    def all_branches(self,value):
        self.save(base=value,branches={})
        self.update_checks()

    def branch(self,item,column):
        key = item.data(0,Qt.UserRole)
        rules = dict(options(self.app.store.cfg)['branches'])
        todo = [key]
        for k in todo:
            rules.pop(k,None)
            todo.extend(x['id'] for x in self.groups[k])
        rules[key] = item.checkState(0)==Qt.Checked
        self.save(branches=rules)
        self.update_checks()

