"""退出路径使用真实离屏 Qt 事件循环，禁用系统托盘注册及热键。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from test_portable import session
from PySide6.QtWidgets import QApplication,QMenu
from PySide6.QtCore import QEvent,QTimer
from main import Controller
from tasks import new


class Exit(TestCase):
    def check_exit(self,route):
        qt = QApplication.instance() or QApplication([])
        qt.setQuitOnLastWindowClosed(False)
        with TemporaryDirectory(dir=Path.cwd()) as root:
            with session(root) as p:
                p.settings(floating=True,sound=0)
                with patch('main.Hotkey'),patch('main.QSystemTrayIcon.isSystemTrayAvailable',return_value=False):
                    app = Controller(qt,p)
                def trigger(menu):
                    next(a for a in menu.actions() if a.text()=='退出程序').trigger()
                def run():
                    p.save(dict(new(),title='退出前编辑'))
                    qt.processEvents()
                    if route=='main':
                        trigger(next(m for m in app.main.menuBar().findChildren(QMenu) if m.title()=='开始'))
                    elif route=='tray':
                        with patch.object(app.tray,'isVisible',return_value=True):
                            app.main.close()
                            if not app.main.isVisible():
                                trigger(app.menu)
                    else:
                        app.main.close()
                timeout = QTimer()
                timeout.setSingleShot(True)
                timeout.timeout.connect(lambda:qt.exit(42))
                timeout.start(4000)
                QTimer.singleShot(10,run)
                result = qt.exec()
                timeout.stop()
                self.assertEqual(result,0)
                self.assertFalse(p.dirty)
                self.assertFalse(app.scheduler.isActive())
                for w in (app.main,app.widget,app.alerts,app.tray,app.menu):
                    w.hide()
                    w.deleteLater()
                qt.sendPostedEvents(None,QEvent.DeferredDelete)
            with session(root) as p:
                self.assertTrue(p.cfg['floating'])
                self.assertEqual(p.tasks()[0]['title'],'退出前编辑')

    def test_main(self):
        self.check_exit('main')

    def test_tray(self):
        self.check_exit('tray')

    def test_without_tray(self):
        self.check_exit('close')
