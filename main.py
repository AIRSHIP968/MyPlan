import sys
import os
from pathlib import Path
import winsound
from PySide6.QtCore import Qt, QTimer, QLocale, QTranslator, QLibraryInfo
from PySide6.QtWidgets import (QApplication, QSystemTrayIcon, QMenu, QWidget, QVBoxLayout,
    QHBoxLayout, QMessageBox, QScrollArea)
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from plan import Plan
from table import Table
from tasks import now, status
from dialogs import Settings, Editor, button
from scheduler import Scheduler
from views import FloatingPage, STYLE, label
from windows import Hotkey


def icon():
    pix = QPixmap(64,64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#2465de'))
    p.drawRoundedRect(2,2,60,60,16,16)
    p.setPen(QPen(Qt.white,6,Qt.SolidLine,Qt.RoundCap))
    p.drawLine(16,33,27,44)
    p.drawLine(27,44,48,20)
    p.end()
    return QIcon(pix)


class Alerts(QScrollArea):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle('拾时 · 任务提醒')
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setWidgetResizable(True)
        self.items = []

    def closeEvent(self,event):
        with self.app.store.db:
            for t,_ in self.items:
                self.app.store.ack(t)
        self.items = []

    def update_items(self, items):
        if not items:
            self.items = []
            self.hide()
            return
        stamps = {(t["id"], self.app.store.event(t)[0]) for t,_ in items}
        fresh = not self.items or bool(stamps - self.stamps)
        self.stamps = stamps
        changed = fresh or items != self.items
        if not changed and (self.minute == now()//60 or QApplication.activePopupWidget()):
            return
        self.minute = now()//60
        self.items = [(dict(t), reason) for t, reason in items]
        page = QWidget()
        layout = QVBoxLayout(page)
        for t,reason in items:
            _,color,left,_ = status(t,now())
            title = button((t.get('owner_title','')+t['title']).replace('&','&&'),lambda x=t:self.app.locate(x))
            title.setStyleSheet('text-align:left; font-size:16px;font-weight:bold;border:none;color:#136754')
            title.setToolTip('定位到任务所在工作表')
            title.setContextMenuPolicy(Qt.ActionsContextMenu)
            title.addAction('完成',lambda checked=False,x=t:self.app.finish(x))
            layout.addWidget(title)
            layout.addWidget(label(reason+'    '+left,14,color))
            row = QHBoxLayout()
            layout.addLayout(row)
            row.addWidget(label('右键标题可完成',12,'#64748b'))
            later = button('稍后提醒',lambda:None)
            menu = QMenu(later)
            for minutes in (10,30,60):
                menu.addAction('1 小时' if minutes==60 else f'{minutes} 分钟',
                               lambda checked=False,x=t,m=minutes:self.app.delay(x,m))
            later.setMenu(menu)
            row.addWidget(later)
            row.addWidget(button('修改时间',lambda x=t:self.app.edit(x)))
            layout.addSpacing(12)
        layout.addStretch()
        old = self.takeWidget()
        if old:
            old.deleteLater()
        self.setWidget(page)
        if fresh:
            self.resize(410,min(480,145*len(items)))
            self.showNormal()
            self.raise_()
            tone = self.app.store.cfg['sound']
            if tone:
                try:
                    winsound.MessageBeep([0, winsound.MB_OK, winsound.MB_ICONASTERISK, winsound.MB_ICONEXCLAMATION][tone])
                except RuntimeError:
                    QApplication.beep()


class Controller:
    def __init__(self, qt, store):
        self.qt, self.store = qt, store
        self.main = None
        self.queued = False
        self.last_error = ''
        store.changed = self.request_refresh
        self.widget = FloatingPage(self)
        store.memos_changed = self.sync_memos
        self.alerts = Alerts(self)
        self.tray = QSystemTrayIcon(qt.windowIcon())
        self.tray.setToolTip('拾时 · 任务提醒')
        self.menu = QMenu()
        self.menu.addAction('打开拾时',self.open)
        self.menu.addAction('快速添加任务',lambda:self.edit())
        self.float_action = self.menu.addAction('桌面挂件',lambda:self.floating(not store.cfg['floating']))
        self.menu.addSeparator()
        self.menu.addAction('退出程序',self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda r:self.open() if r==QSystemTrayIcon.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.hot = Hotkey(qt,self.edit)
        self.scheduler = Scheduler(store,self.alerts.update_items)
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(200)
        self.apply()
        if '--tray' not in sys.argv or not self.tray.isVisible():
            self.open()

    def sync_memos(self,status_only=False):
        for window in (self.main,self.widget):
            panel = window and window.memo_panel
            if panel and not panel.isHidden():
                if status_only:
                    panel.save_status()
                else:
                    panel.sync()

    def request_refresh(self):
        if not self.queued:
            self.queued = True
            QTimer.singleShot(0,self.refresh)

    def tick(self):
        busy = self.qt.activeModalWidget() or self.qt.activePopupWidget() or (self.main and self.main.editing())
        generation = self.store.generation
        self.store.tick(busy)
        if self.main:
            self.main.save_feedback(bool(self.store.job))
        if generation!=self.store.generation:
            self.widget.apply_settings()
            self.float_action.setText('隐藏桌面挂件' if self.store.cfg['floating'] else '显示桌面挂件')
        msg = self.store.error or self.store.notice
        if msg!=self.last_error:
            self.last_error = msg
            self.sync_memos(True)
            if self.main:
                self.main.show_error()
            if msg and (not self.main or not self.main.isVisible()):
                self.tray.showMessage('拾时 · 请检查数据文件',msg,QSystemTrayIcon.Warning)
        stamp = now()
        if stamp//60 != self.minute:
            if not busy:
                self.refresh()
            elif self.widget.isVisible() and self.widget.clock_minute!=stamp//60:
                self.widget.update_clock(stamp)

    def switch_workbook(self,operation):
        old_main,old_widget = self.main,self.widget
        old_id = self.store.extensions.get('book_id')
        old_path = self.store.path
        self.timer.stop()
        self.scheduler.stop()
        try:
            operation()
            if self.store.path==old_path:
                return
            try:
                main = Table(self)
                widget = FloatingPage(self)
            except Exception:
                self.store.open_book(old_path)
                raise
            if self.store.extensions.get('book_id')!=old_id:
                self.alerts.update_items([])
            for window in (old_main.viewer,old_main,old_widget):
                if window:
                    for timer in window.findChildren(QTimer):
                        timer.stop()
                    window.hide()
            self.qt.removeEventFilter(old_widget)
            old_widget.hand.hide()
            old_widget.deleteLater()
            old_main.deleteLater()
            self.main,self.widget = main,widget
            self.last_error = ''
            self.apply()
            self.open()
        finally:
            self.scheduler.start()
            self.timer.start()

    def open(self):
        self.store.materialize()
        if self.main is None:
            self.main = Table(self)
        elif not self.main.isVisible():
            self.main.render()
        if self.store.cfg.get('main_maximized') and not self.main.isVisible():
            self.main.showMaximized()
        else:
            self.main.showNormal()
        self.main.raise_()
        self.main.activateWindow()

    def locate(self,t):
        self.open()
        self.main.reveal(t['id'])

    def quit(self):
        if self.main:
            from file_ui import capture
            capture(self.main)
        else:
            self.widget.remember()
        if not self.store.flush():
            self.open()
            self.main.show_error()
            return
        self.timer.stop()
        self.scheduler.stop()
        self.tray.hide()
        # 显式退出已保存全部窗口。不要再触发主窗收起、挂件隐藏或提醒确认。
        self.qt.exit(0)

    def apply(self):
        c = self.store.cfg
        if c['floating'] and self.store.lazy and self.store.old_widget_snapshot:
            self.store.materialize()
        self.widget.apply_settings()
        self.float_action.setText('隐藏桌面挂件' if c['floating'] else '显示桌面挂件')
        self.refresh()

    def floating(self, value):
        self.store.settings(floating=value)
        self.apply()

    def refresh(self):
        self.queued = False
        self.minute = now()//60
        self.scheduler.scan()
        if self.main and self.main.isVisible() and not self.main.editing():
            self.main.render()
        if self.widget.isVisible():
            self.widget.render_tasks(self.store.tasks(),now())

    def settings(self,widget=False):
        if widget:
            from widget_panel import WidgetPanel
            self.store.materialize()
            panel = WidgetPanel(self,self.qt.activeModalWidget())
            panel.exec()
            self.widget.restart()
            return
        if Settings(self.store,self.hot.ok,app=self).exec():
            self.apply()

    def edit(self,t=None,parent=None):
        if self.qt.activeModalWidget():
            self.qt.activeModalWidget().raise_()
            return
        self.store.materialize()
        if t:
            t = self.store.index.get(t['id'])
            if not t:
                return
        if t is None and parent is None:
            if not self.main or not self.main.isVisible() or self.main.isMinimized():
                self.open()
            else:
                self.main.raise_()
                self.main.activateWindow()
            self.main.add_task()
            return
        origin = self.qt.activeWindow()
        dlg = Editor(self.store,t,parent)
        dlg.setWindowFlag(Qt.WindowStaysOnTopHint,self.alerts.isVisible() or self.widget.isVisible())
        if dlg.exec():
            self.refresh()
            if self.main and origin in (self.main,self.main.viewer) and origin and origin.mapping:
                origin.canvas.locate(dlg.t['id'])
            elif self.main and self.main.viewer and origin is self.main.viewer and origin.isVisible():
                origin.reveal(dlg.t['id'],True)
            elif self.main and self.main.isVisible():
                self.main.reveal(dlg.t['id'])

    def finish(self,t):
        if t and t['id'] in self.store.index:
            self.store.finish(t)

    def delay(self,t,minutes):
        self.store.save(dict(t,later=now()+minutes*60))

    def pause(self,t):
        self.store.save(dict(t,paused=not t['paused'],later=0))

    def remove(self,t):
        self.store.delete(t)


def run():
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    def report(kind,error,tb):
        sys.__excepthook__(kind,error,tb)
        QMessageBox.warning(None,'拾时 · 操作异常，请检查修改',str(error))
    sys.excepthook = report
    import feedback
    feedback.install(qt)
    qt.setStyleSheet(STYLE+feedback.STYLE)
    qt.setWindowIcon(icon())
    QLocale.setDefault(QLocale(QLocale.Chinese,QLocale.China))
    translator = QTranslator()
    translator.load('qtbase_zh_CN',QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    qt.installTranslator(translator)
    folder = Path(os.environ['LOCALAPPDATA'])/'ShishiReminder'
    folder.mkdir(exist_ok=True)
    name = 'ShishiReminder-'+os.environ['USERNAME']
    client = QLocalSocket()
    client.connectToServer(name)
    if client.waitForConnected(400):
        client.waitForReadyRead(1800)
        if bytes(client.readAll()) != b'plan1':
            QMessageBox.information(None,'拾时 · 任务表',
                '检测到旧版拾时仍在运行或暂时无响应。请在系统托盘右键拾时，选择“退出程序”，再打开表格版。')
        client.disconnectFromServer()
        return
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not server.listen(name):
        QMessageBox.warning(None,'拾时','无法启动本地实例，请检查是否已经运行。')
        return
    try:
        store = Plan(folder,'--tray' in sys.argv)
        app = Controller(qt,store)
    except Exception as exc:
        QMessageBox.critical(None,'拾时 · 无法载入计划',str(exc))
        return
    qt.aboutToQuit.connect(store.flush)
    def activate():
        sock = server.nextPendingConnection()
        if sock:
            sock.write(b'plan1')
            sock.flush()
            sock.disconnectFromServer()
            sock.deleteLater()
        app.open()
    server.newConnection.connect(activate)
    qt.exec()


if __name__=='__main__':
    run()




