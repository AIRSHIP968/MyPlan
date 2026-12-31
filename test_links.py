"""临时工作簿、离屏 Qt，拦截全部外部打开操作。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
from test_portable import session
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication,QMenu
from PySide6.QtCore import Qt,QMimeData,QUrl,QPoint,QTimer
from PySide6.QtGui import QDragEnterEvent,QDropEvent
from PySide6.QtTest import QTest
from main import Controller,Table
from views import FloatingPage
from tasks import new
from flow_ui import Details
from tree_ui import name_layout
from workbook import NAME,read,META
import portable as schema
import task_links as ui
import task_resources as res

URL = 'https://example.org/a%20b?x=1&x=2&sig=A%2FB#part'


class Links(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/'文件 测试'
        self.folder.mkdir()
        self.file = self.folder/'记录 1.txt'
        self.file.touch()

    def test_locations(self):
        qt = QApplication.instance() or QApplication([])
        with session(self.root) as p:
            a = dict(new(),title='任务名称',state='正常执行')
            p.save(a)
            k = a['id']
            app = Controller.__new__(Controller)
            app.qt,app.store = qt,p
            w = app.main = Table(app)
            p.changed = w.render
            w.show()
            qt.processEvents()
            idx = lambda:w.model.index(1,w.tree.col)
            def action(label):
                menu = w.cell_menu(idx())
                sub = next(x for x in menu.findChildren(QMenu) if x.title()=='关联资源')
                next(x for x in sub.actions() if x.text()==label).trigger()
                qt.processEvents()
            def click():
                icon = name_layout(w.grid,idx(),w.grid.visualRect(idx()),w.model.task(1),w.tree)[2]
                self.assertFalse(icon.isEmpty())
                QTest.mouseClick(w.grid.viewport(),Qt.LeftButton,Qt.NoModifier,icon.topLeft()+QPoint(7,7))
            with patch('task_links.QFileDialog.getExistingDirectory',return_value=str(self.folder)):
                action('添加文件夹')
            with patch('task_links.subprocess.Popen') as launch,patch('os.startfile') as start:
                click()
                self.assertEqual(launch.call_args.args[0][1:],[str(self.folder)])
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(str(x)) for x in (self.file,self.folder,self.file,self.root)]+[QUrl(URL)])
                pt = w.grid.visualRect(idx()).center()
                for cls in (QDragEnterEvent,QDropEvent):
                    event = cls(pt,Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
                    qt.sendEvent(w.grid.viewport(),event)
                    self.assertTrue(event.isAccepted())
                qt.processEvents()
                self.assertEqual(len(p.index[k]['resources']),4)
                t = p.index[k]
                labels = []
                def choose_web():
                    menu = qt.activePopupWidget()
                    if menu:
                        labels.extend(x.text() for x in menu.actions())
                        for x in menu.actions():
                            if x.text()=='example.org':
                                x.trigger()
                        menu.close()
                QTimer.singleShot(30,choose_web)
                with patch('task_links.QDesktopServices.openUrl',return_value=True) as browser:
                    click()
                    self.assertIn('example.org',labels)
                    browser.assert_called_once()
                dlg = Details(w.flow,t,t,4)
                pane = dlg.findChild(ui.Resources)
                pane.refresh(t['resources'][1]['id'])
                pane.action('默认')
                pane.action('上移')
                pane.action('共享')
                with patch('task_links.QInputDialog.getText',return_value=('原始资料',True)):
                    pane.action('重命名')
                pane.action('复制地址')
                self.assertEqual(qt.clipboard().text(),str(self.file))
                pane.action('打开所在文件夹')
                self.assertEqual(launch.call_args.args[0][1:],['/select,',str(self.file)])
                self.assertEqual(p.index[k]['resources'][0]['name'],'原始资料')
                dlg.reject()
                w.tree.buttons[1].trigger()
                qt.processEvents()
                click()
                start.assert_called_once_with(str(self.file))
                p.settings(floating=True,widget_layer='普通')
                widget = app.widget = FloatingPage(app)
                widget.lock(False)
                qt.processEvents()
                tree = widget.tree
                index = tree.model().index(0,0)
                icon = tree.itemDelegateForColumn(0).layout(tree.visualRect(index),index)[1]
                for locked in (False,True):
                    widget.lock(locked)
                    QTest.mouseClick(tree.viewport(),Qt.LeftButton,Qt.NoModifier,icon.topLeft()+QPoint(8,8))
                self.assertEqual(start.call_count,2)
                widget.hide()
                widget.deleteLater()
                w.tree.map_button.trigger()
                qt.processEvents()
                v = w.canvas
                node = v.nodes[k]
                point = v.mapFromScene(node.mapToScene(node.icon.topLeft()+QPoint(7,7)))
                QTest.mouseClick(v.viewport(),Qt.LeftButton,Qt.NoModifier,point)
                self.assertEqual(start.call_count,3)
            w.canvas.leave()
            w.hide()
            w.deleteLater()
            qt.processEvents()
            self.assertTrue(p.flush(),p.error)

    def test_inheritance_export(self):
        a = dict(new(),title='父级')
        b = dict(new(),title='下级',parent=a['id'])
        c = dict(new(),title='三级',parent=b['id'])
        web = res.make(URL)
        file = res.make(str(self.file))
        share = res.make(r'\\server\share\项目')
        res.add(a,[web,file,share])
        with self.assertRaises(ValueError):
            res.add(a,[res.make(URL)])
        with session(self.root) as p:
            p.change(lambda s:s['rows'].extend([a,b,c]))
            def op(t,name,value=None):
                ui.update(p,t['id'],web['id'],name,value)
            def rows(t):
                return res.visible(p.index,p.index[t['id']])
            self.assertEqual(rows(b),[])
            op(a,'共享')
            op(b,'隐藏')
            op(c,'默认')
            op(a,'重命名','资料')
            self.assertEqual(rows(b),[])
            self.assertEqual(rows(c)[0]['name'],'资料')
            self.assertEqual(len(rows(a)),3)
            op(a,'更换',res.make(URL+'2'))
            self.assertEqual(rows(c)[0]['address'],URL+'2')
            p.undo()
            self.assertTrue(p.flush(),p.error)
            wb = load_workbook(p.path)
            sheet = wb[res.SHEET]
            self.assertEqual(sheet.max_row,4)
            self.assertEqual(sheet['E2'].value,URL)
            self.assertFalse(Path(sheet['E3'].value).is_absolute())
            self.assertEqual(sheet['E4'].value,share['address'])
            p.export(self.folder/NAME)
            op(a,'解除关联')
            self.assertEqual(rows(c),[])
            self.assertNotIn('preferred_resource',p.index[c['id']])
            self.assertTrue(self.file.exists())
            self.assertTrue(p.flush(),p.error)
        with session(self.folder) as p:
            self.assertEqual(rows(b),[])
            self.assertEqual(res.default(p.index[c['id']],rows(c))['address'],URL)
            self.assertEqual(rows(a)[1]['address'],str(self.file))
            self.assertEqual(rows(a)[2]['address'],share['address'])
            other = self.root/'迁移'
            other.mkdir()
            p.relocate(other)
            self.assertEqual(read(other/NAME)[0]['rows'][0]['resources'][1]['address'],str(self.file))

    def test_upgrade(self):
        with session(self.root) as p:
            p.save(dict(new(),title='旧任务'))
            self.assertTrue(p.flush(),p.error)
            path = p.path
        wb = load_workbook(path)
        del wb[res.SHEET]
        wb[schema.CONFIG]['B1'] = 4
        wb.worksheets[0].delete_cols(wb.worksheets[0].max_column)
        cell = next(x for x in wb.worksheets[0][1] if x.value==META).offset(row=1)
        cell.value = json.dumps(dict(json.loads(cell.value),location=str(self.folder)))
        wb.save(path)
        original = path.read_bytes()
        with session(self.root) as p:
            self.assertFalse(p.error,p.error)
            self.assertTrue(p.flush(),p.error)
            self.assertTrue(any(x.read_bytes()==original for x in p.backups.glob('结构升级前*.xlsx')))
        t = read(path)[0]['rows'][0]
        self.assertNotIn('location',t)
        self.assertEqual(t['resources'][0]['address'],str(self.folder))
        self.assertFalse(t['resources'][0]['share'])

    def test_web(self):
        qt = QApplication.instance() or QApplication([])
        mime = QMimeData()
        mime.setText(URL)
        web, = ui.mime_items(mime)
        with patch('task_links.QDesktopServices.openUrl',return_value=True) as browser:
            ui.open_resource(None,web)
            self.assertEqual(browser.call_args.args[0].toString(QUrl.FullyEncoded),URL)
        for a in ('javascript:alert(1)','file:///C:/test.txt','https://user:pw@example.org','cmd:run','ftp://example.org','https://example.org/?password=123'):
            with self.assertRaises(ValueError):
                res.make(a)
        script = self.folder/'test.cmd'
        script.touch()
        with patch('task_links.subprocess.Popen') as explorer,patch('os.startfile') as start:
            ui.open_resource(None,res.make(str(script)))
            start.assert_not_called()
            self.assertEqual(explorer.call_args.args[0][1],'/select,')
        with patch('task_links.QMessageBox.warning') as warning:
            ui.open_resource(None,res.make(str(self.folder/'missing.txt')))
            warning.assert_called_once()
