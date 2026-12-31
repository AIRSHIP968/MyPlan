"""表格、流程与挂件共用的状态控件。"""
from datetime import datetime
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QTreeWidget,QTreeWidgetItem,
    QDialogButtonBox,QInputDialog,QMessageBox,QComboBox)
import flow
from tasks import now,parse_alarms,alarm_text
from workbook import parse_date


def dot(name):
    image = QPixmap(14,14)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(flow.COLORS[name]))
    p.setPen(Qt.NoPen)
    p.drawEllipse(3,3,8,8)
    p.end()
    return QIcon(image)


def description(t):
    name = flow.state(t)
    return ' · '.join(filter(None,[flow.PRIMARY[name],name,t.get('reason'),flow.time_state(t,now()),flow.waiting(t)]))


def reasons(store,t):
    choices = [t.get('reason','')]
    for x in store.index.values():
        choices.extend([x.get('reason'),*x.get('reasons',[])])
        choices.extend(h.get('reason') for h in x.get('history',[]) if h.get('source')!=h.get('reason'))
    return list(dict.fromkeys(['',*filter(None,choices)]))


def reason_combo(store,t):
    field = QComboBox()
    field.setEditable(True)
    field.addItems(reasons(store,t))
    field.setCurrentText(t.get('reason',''))
    field.lineEdit().setPlaceholderText('可选，输入原因或选择历史原因')
    return field


def fill_menu(menu,store,t,source):
    name = flow.state(t)
    def apply(fn):
        try:
            fn()
        except Exception as exc:
            QMessageBox.warning(menu,'状态未修改',str(exc))
    def update(fn):
        store.update_task(t['id'],lambda s,x:fn(x))
    def reason():
        store.materialize()
        items = reasons(store,t)
        text,ok = QInputDialog.getItem(menu,'具体原因',t['title'],items,items.index(t.get('reason','') or ''),True)
        if ok:
            update(lambda x:flow.annotate(x,text.strip()))
    def follow():
        text,ok = QInputDialog.getText(menu,'跟进提醒','例如 每周 2027-05-01 09:00，多次用分号隔开',
                                      text=alarm_text({'alarms':t.get('follow',[])}))
        if ok:
            update(lambda x:x.update(follow=parse_alarms(text)))
    def resume():
        text = datetime.fromtimestamp(t['resume_at']).strftime('%Y-%m-%d %H:%M') if t.get('resume_at') else ''
        text,ok = QInputDialog.getText(menu,'恢复或处理提醒','年-月-日 时:分，留空取消',text=text)
        if ok:
            update(lambda x:x.update(resume_at=parse_date(text,False)[0] if text.strip() else None))
    if flow.ended(t):
        menu.addAction('重新打开',lambda:apply(lambda:store.set_state(t,'正常执行',source=source)))
    for group,names in flow.GROUPS.items():
        menu.addSection(group)
        for n in names:
            action = menu.addAction(dot(n),n+('   ✓' if name==n else ''))
            action.setProperty('unavailable','当前状态' if n==name else '任务已结束，请先重新打开')
            action.setEnabled(n!=name and not (flow.ended(t) and n in flow.END))
            action.triggered.connect(lambda checked=False,k=n:apply(lambda:store.set_state(t,k,source=source)))
    menu.addSeparator()
    menu.addAction('具体原因…',lambda:apply(reason))
    if name=='等待反馈':
        menu.addAction('跟进提醒…',lambda:apply(follow))
    elif name in ('遇到阻碍','暂时搁置'):
        menu.addAction('恢复或处理提醒…',lambda:apply(resume))


class StateChecks(QTreeWidget):
    def __init__(self,selected):
        super().__init__()
        self.setHeaderHidden(True)
        self.setIndentation(16)
        self.items = {}
        for group,names in flow.GROUPS.items():
            parent = QTreeWidgetItem(self,[group])
            parent.setFlags(parent.flags()|Qt.ItemIsAutoTristate|Qt.ItemIsUserCheckable)
            for name in names:
                item = self.items[name] = QTreeWidgetItem(parent,[name])
                item.setIcon(0,dot(name))
                item.setCheckState(0,Qt.Checked if name in selected else Qt.Unchecked)
        self.expandAll()

    def selected(self):
        return [k for k,v in self.items.items() if v.checkState(0)==Qt.Checked]


def filter_dialog(w):
    dlg = QDialog(w)
    dlg.setWindowTitle('按状态筛选')
    dlg.resize(290,460)
    layout = QVBoxLayout(dlg)
    checks = StateChecks(w.model.states)
    layout.addWidget(checks)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    layout.addWidget(buttons)
    if dlg.exec():
        w.model.states = checks.selected()
        w.render()

