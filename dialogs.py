from PySide6.QtWidgets import (QTabWidget, QGridLayout, QDialog, QFormLayout, QLineEdit, QCheckBox, QComboBox,
    QPlainTextEdit, QSpinBox, QDateTimeEdit, QLabel, QHBoxLayout, QPushButton, QMessageBox, QWidget)
from PySide6.QtCore import QDateTime, QDate, Qt
from tasks import new, now, boundary, UNITS, PRIORITIES, parse_alarms, alarm_text, CYCLES
from PySide6.QtGui import QColor
from windows import startup
import sqlite3


def button(title, fn, primary=False):
    w = QPushButton(title)
    w.setAutoDefault(False)
    w.setCursor(Qt.PointingHandCursor)
    if primary:
        w.setObjectName('primary')
    w.clicked.connect(lambda: fn())
    return w


def box(title, value):
    w = QCheckBox(title)
    w.setChecked(value)
    return w


def spin(value, lo, hi, unit):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setValue(value)
    w.setSuffix(unit)
    return w


class Rules(QWidget):
    def __init__(self, cfg):
        super().__init__()
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        self.start = box('开始时', cfg['start'])
        self.end = box('截止时', cfg['end'])
        f.addRow(self.start, self.end)
        self.before = QLineEdit(cfg['before'])
        self.before.setPlaceholderText('多个分钟数用逗号分隔，可留空')
        f.addRow('提前（分钟）', self.before)
        self.interval = spin(cfg['interval'], 1, 525600, ' 分钟')
        f.addRow('逾期每隔', self.interval)

    def read(self):
        values = [x.strip() for x in self.before.text().replace('，', ',').split(',') if x.strip()]
        if any(not x.isdecimal() or len(x)>8 or int(x)<1 for x in values):
            raise ValueError('提前时间请填写正整数分钟，多个时间用逗号分隔。')
        return dict(before=','.join(values), start=self.start.isChecked(),
                    end=self.end.isChecked(), interval=self.interval.value())


class Dialog(QDialog):
    def __init__(self, title):
        super().__init__()
        self.setWindowTitle(title)
        self.setMinimumWidth(410)
        self.f = QFormLayout(self)
        self.f.setContentsMargins(24, 20, 24, 20)
        self.f.setSpacing(12)
        self.f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

    def footer(self):
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button('取消', self.reject))
        ok = button('确定', self.accept, True)
        ok.setDefault(True)
        row.addWidget(ok)
        self.f.addRow(row)

    def accept(self):
        try:
            self.write()
        except (ValueError, OSError, sqlite3.Error) as exc:
            QMessageBox.warning(self, '无法应用更改', str(exc))
            return
        super().accept()


class Editor(Dialog):
    def __init__(self, store, task=None, parent=None):
        super().__init__('修改任务' if task else '新增子任务' if parent else '新增任务')
        self.store, self.t = store, dict(task) if task else new()
        t = self.t
        if parent:
            t.update(parent=parent['id'])
        if t.get('parent'):
            owner = next((x for x in store.tasks() if x['id']==t['parent']),None)
            if owner:
                title = QLabel(owner['title'])
                title.setTextFormat(Qt.PlainText)
                title.setWordWrap(True)
                self.f.addRow('所属任务',title)
        self.title = QLineEdit(t['title'])
        self.title.setPlaceholderText('子任务名称' if t.get('parent') else '任务名称')
        self.title.setMaxLength(200)
        self.f.addRow(self.title)
        self.priority = QComboBox()
        for i,(name,color) in enumerate(PRIORITIES.items()):
            self.priority.addItem(name)
            self.priority.setItemData(i,QColor(color),Qt.ForegroundRole)
        self.priority.setCurrentText(t.get('priority','一般'))
        self.f.addRow('重要程度',self.priority)
        self.times, self.units, self.enabled_dates = [], [], []
        for key, name in [('a','开始'), ('b','截止')]:
            enabled = box(name,t[key] is not None)
            self.enabled_dates.append(enabled)
            dt = QDateTimeEdit()
            if t[key] is not None:
                dt.setDateTime(QDateTime.fromSecsSinceEpoch(t[key]))
            else:
                dt.setDate(QDate.currentDate())
            unit = QComboBox()
            unit.addItems(list(UNITS))
            unit.setCurrentText(t.get(key+'_unit','分钟') if t[key] is not None else '日')
            self.units.append(unit)
            unit.currentTextChanged.connect(lambda text,d=dt:d.setDisplayFormat(UNITS[text][0]))
            dt.setDisplayFormat(UNITS[unit.currentText()][0])
            unit.setToolTip('开始取时段起点，截止取时段最后一分钟')
            dt.setCalendarPopup(True)
            dt.setMinimumDate(QDate(1971,1,1))
            dt.setMaximumDate(QDate(9900,12,31))
            self.times.append(dt)
            row = QHBoxLayout()
            row.addWidget(dt, 1)
            row.addWidget(unit)
            if not enabled.isChecked():
                dt.hide()
                unit.hide()
            enabled.toggled.connect(dt.setVisible)
            enabled.toggled.connect(unit.setVisible)
            for i, s in enumerate(('今天','明天','后天')):
                row.addWidget(button(s, lambda d=dt,j=i,e=enabled:(e.setChecked(True),d.setDate(QDate.currentDate().addDays(j)))))
            self.f.addRow(enabled, row)
        self.alarms = QLineEdit(alarm_text(t))
        self.alarms.setPlaceholderText('2027-01-01 09:00；每周 2027-01-04 10:00')
        self.f.addRow('提醒时间',self.alarms)
        tools = QHBoxLayout()
        self.cycle = QComboBox()
        self.cycle.addItems(CYCLES)
        self.when = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.when.setDisplayFormat('yyyy-MM-dd HH:mm')
        self.when.setCalendarPopup(True)
        tools.addWidget(self.cycle)
        tools.addWidget(self.when)
        tools.addWidget(button('追加提醒',self.append_alarm))
        pick = box('添加提醒',False)
        picker = QWidget()
        tools.setContentsMargins(0,0,0,0)
        picker.setLayout(tools)
        picker.hide()
        pick.toggled.connect(picker.setVisible)
        self.f.addRow(pick,picker)
        self.repeat = QComboBox()
        self.repeat.addItems(['不重复','每天','每周','每月'])
        self.repeat.setCurrentIndex(t['repeat'])
        self.f.addRow('完成后重复', self.repeat)
        self.mode = QComboBox()
        self.mode.addItems(['使用全局设置','自定义提醒','暂停提醒'])
        self.mode.setCurrentIndex(2 if t['paused'] else int(bool(t['custom'])))
        self.f.addRow('提醒', self.mode)
        self.rules = Rules(t['custom'] or store.cfg)
        self.f.addRow(self.rules)
        for enabled in self.enabled_dates:
            enabled.toggled.connect(self.dependencies)
        self.dependencies()
        self.rules.setVisible(self.mode.currentIndex()==1)
        self.mode.currentIndexChanged.connect(self.change)
        self.notes = QPlainTextEdit(t['notes'])
        self.notes.setFixedHeight(68)
        self.f.addRow('备注', self.notes)
        self.footer()
        self.title.setFocus()

    def dependencies(self):
        a,b = [e.isChecked() for e in self.enabled_dates]
        self.rules.start.setProperty('unavailable','请先启用开始时间')
        self.rules.start.setEnabled(a)
        for field in (self.rules.end,self.rules.before,self.rules.interval,self.repeat):
            field.setProperty('unavailable','请先启用截止时间')
            field.setEnabled(b)

    def append_alarm(self):
        date = self.when.dateTime().toString('yyyy-MM-dd HH:mm')
        item = (self.cycle.currentText()+' ' if self.cycle.currentIndex() else '')+date
        self.alarms.setText('；'.join(filter(None,[self.alarms.text().strip(),item])))

    def bounds(self):
        return [boundary(d.dateTime().toSecsSinceEpoch(),unit.currentText(),i==1)
                if self.enabled_dates[i].isChecked() else None
                for i,(d,unit) in enumerate(zip(self.times,self.units))]

    def change(self, i):
        self.rules.setVisible(i==1)
        self.adjustSize()

    def write(self):
        a, b = self.bounds()
        au,bu = [u.currentText() for u in self.units]
        if b is not None and bu=='月' and self.repeat.currentIndex() in (1,2):
            raise ValueError('按月截止时请选择每月重复或不重复，按天或周重复请细化截止时间。')
        name = self.title.text().strip()
        if not name or (a is not None and b is not None and b<a):
            raise ValueError('请填写任务名称，并确保截止时间不早于开始时间。')
        t = self.t
        moved = (a,b)!=(t['a'],t['b'])
        i = self.mode.currentIndex()
        custom = self.rules.read() if i==1 else t['custom'] if i==2 else None
        if moved:
            t.pop('anchor', None)
        if t["later"] and t["later"] <= now():
            t["later"] = 0
        if i==2:
            t['later'] = 0
        t.update(title=name, a=a, b=b, alarms=parse_alarms(self.alarms.text()), custom=custom, paused=i==2,
                 priority=self.priority.currentText(), a_unit=au, b_unit=bu,
                 notes=self.notes.toPlainText(), repeat=self.repeat.currentIndex())
        self.store.save(t, moved)


def widget_opacity(cfg):
    if not cfg.get('widget_configured') and (cfg['opacity']==78 or cfg['opacity']==94 and 'top' in cfg):
        return 90
    return cfg['opacity']


class Settings(Dialog):
    def __init__(self, store, hot, widget=False,app=None):
        super().__init__('设置')
        self.store = store
        c = store.cfg
        self.tabs = QTabWidget()
        self.f.addRow(self.tabs)
        general = QWidget()
        self.tabs.addTab(general,'常规')
        form = QFormLayout(general)
        form.setSpacing(12)
        self.rules = Rules(c)
        form.addRow(self.rules)
        self.sound = QComboBox()
        self.sound.addItems(['静音','系统默认','系统通知','系统警告'])
        self.sound.setCurrentIndex(int(c['sound']))
        self.auto = box('登录 Windows 后在后台启动', startup())
        form.addRow('提示音',self.sound)
        form.addRow(self.auto)
        form.addRow('快速添加',QLabel('Ctrl + Alt + N' if hot else '快捷键被占用，请使用托盘添加'))

        page = QWidget()
        self.tabs.addTab(page,'桌面挂件')
        form = QFormLayout(page)
        form.setSpacing(12)
        self.showing = box('显示桌面挂件',c['floating'])
        form.addRow(self.showing)
        if app:
            form.addRow(button('显示、筛选与自动锁定…',lambda:app.settings(widget=True)))
        self.tabs.setCurrentIndex(int(widget))
        self.footer()

    def write(self):
        values = self.rules.read()
        if self.auto.isChecked()!=startup():
            startup(self.auto.isChecked())
        self.store.settings(**values,sound=self.sound.currentIndex(),floating=self.showing.isChecked())
