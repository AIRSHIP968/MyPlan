"""独立目录间仅交换一个工作簿，Qt 离屏，不安装登录项或热键。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from test_portable import session
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QTimer,Qt,QMimeData,QUrl,QEvent
from PySide6.QtGui import QDragEnterEvent,QDropEvent
import flow
import portable as schema
from tasks import new
from workbook import read,sheet,CODE,ID
from task_resources import make
from main import Controller,Table,Alerts
from scheduler import Scheduler
from views import FloatingPage


class Transfer(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.a,self.b = self.root/'甲',self.root/'全新电脑'
        self.target = self.root/'任意名称 交接.xlsx'

    def sample(self,p):
        a = dict(new(),title='分类',category=True)
        b = dict(new(),title='项目',parent=a['id'],mode='自定义执行')
        c = dict(new(),title='资料',parent=b['id'],run=1,pos=0)
        d = dict(new(),title='后续',parent=b['id'],run=0,pos=1,deps=[c['id']])
        e = dict(new(),title='子任务',parent=d['id'],alarms=[[1999999980,2]],height=36,
                 extra={'数量':12,'金额':'=I2*2'},styles={'数量':{'bold':True,'bg':'#eef1e2'}})
        c['routes'] = {'通过':['激活指定任务',d['id']]}
        c['resources'] = [dict(make('https://example.com/?a=1&b=2'),share=True)]
        s = sheet('出差',[a,b,c,d,e])
        s['columns'].extend(['数量','金额'])
        s['widths'].update(数量=100,金额=110)
        s.update(hidden=['金额'],rules={'数量':5},freeze_panes='B2')
        flow.normalize(s['rows'])
        s['templates'] = {'示例':flow.template(s['rows'],a)}
        p.commit(p.book+[s])
        p.activate(1)
        p.set_state(p.index[c['id']],'成功',reason='完成资料')
        p.record(e,1900000000,'单次提醒')
        p.ack(e)
        key = 'sheet:'+s['sid']
        p.settings(floating=True,interval=42,sound=0,opacity=63,freeze=True,
                   tables={key:dict(focus=a['id'],selected=b['id'],zoom=120,query='项目')},
                   root_views={key:dict(scale=1.2,center=[7,9],selected=b['id'],closed=[d['id']])},
                   main_rect=[9000,9000,1100,680],widget_rect=[9000,9000,350,200])
        p.change_memo(text='跨设备\n记录')
        p.export(self.target)
        self.assertNotEqual(self.target,p.path)
        self.assertTrue(p.flush(),p.error)
        return [x['id'] for x in (a,b,c,d,e)]

    def test_restore(self):
        with session(self.a) as p:
            a,b,c,d,e = self.sample(p)
        raw = self.target.read_bytes()
        original = read(self.target)
        self.assertFalse(self.b.exists())
        with session(self.b) as p:
            old = dict(new(),title='原任务')
            p.save(old)
            p.record(old,1,'原提醒')
            before = p.path
            for i in range(2):
                info = p.preview(self.target)
                self.assertIn('下级 4',info['summary'])
                p.import_book(info)
                self.assertEqual(p.active,1)
                self.assertEqual(p.memos[0][1],'跨设备\n记录')
                self.assertEqual(len(p.index),5)
                self.assertTrue(p.index[c]['done'])
                self.assertIsNone(p.event(old))
                self.assertEqual(p.event(p.index[e]),(1900000000,'单次提醒',0))
                self.assertEqual(read(p.path),original)
                self.assertEqual(self.target.read_bytes(),raw)
                self.assertFalse(p.history)
            self.assertEqual(read(before)[0]['rows'][0]['title'],'原任务')
            self.assertTrue(Path(p.cfg['restore_points'][-1][0]).exists())
            path = p.path
            def codes():
                ws = load_workbook(path)['出差']
                col = next(cell.column for cell in ws[1] if cell.value==CODE)
                self.assertTrue(ws.column_dimensions[ws.cell(1,col).column_letter].hidden)
                self.assertEqual(ws.cell(6,col).number_format,'@')
                return [ws.cell(i,col).value for i in range(2,7)]
            self.assertEqual(codes(),['1','1.1','1.1.1','1.1.2','1.1.2.1'])
            p.update_task(d,lambda s,t:flow.move(s,t,b,c))
            self.assertTrue(p.flush(),p.error)
            self.assertEqual(codes()[-3:],['1.1.2','1.1.1','1.1.1.1'])
            self.assertEqual(p.index[e]['parent'],d)
            self.assertEqual(p.index[d]['run'],0)
        with session(self.b) as p:
            self.assertEqual(p.path,path)
            self.assertEqual(p.index[d]['deps'],[c])
            self.assertEqual(p.cfg['opacity'],63)
            p.open_book(before)
            self.assertEqual(set(p.index),{old['id']})
            self.assertIsNone(p.event({'id':e}))
            self.assertFalse(p.memos)
            p.save_as(self.root/'副本.xlsx')
            self.assertEqual(p.path.name,'副本.xlsx')
            p.new_book(self.root/'空表.xlsx')
            self.assertFalse(p.index)
            self.assertFalse(p.history)

    def test_legacy_import(self):
        with session(self.a) as p:
            self.sample(p)
        wb = load_workbook(self.target)
        wb[schema.CONFIG]['B1'] = 5
        for ws in wb:
            if ws.cell(1,ws.max_column).value==CODE:
                ws.delete_cols(ws.max_column)
        wb.save(self.target)
        source = self.target.read_bytes()
        with session(self.b) as p:
            info = p.preview(self.target)
            self.assertIn('升级',info['summary'])
            p.import_book(info)
            self.assertEqual(self.target.read_bytes(),source)
            self.assertEqual(load_workbook(p.path)[schema.CONFIG]['B1'].value,6)
            self.assertEqual(len(p.index),5)
            self.assertTrue(any(f.read_bytes()==source for f in p.backup_dir(self.target).glob('结构升级前*')))
            p.open_book(self.target)
            self.assertEqual(load_workbook(self.target)[schema.CONFIG]['B1'].value,6)
            self.assertEqual(len(p.index),5)

    def test_reject_and_rollback(self):
        with session(self.a) as p:
            self.sample(p)
        with session(self.b) as p:
            local = dict(new(),title='本机')
            p.save(local)
            p.record(local,123,'旧记录')
            p.settle()
            original = p.path.read_bytes()
            for fault in ('新版','缺页','循环','无父级','重复','缺ID'):
                wb = load_workbook(self.target)
                ws = wb['出差']
                col = next(c.column for c in ws[1] if c.value==ID)
                if fault=='新版':
                    wb[schema.CONFIG]['B1'] = 999
                elif fault=='缺页':
                    del wb[schema.DEPS]
                elif fault in ('循环','无父级'):
                    wb[schema.REL]['B2'] = ws.cell(3,col).value if fault=='循环' else '不存在'
                else:
                    ws.cell(3,col).value = ws.cell(2,col).value if fault=='重复' else None
                f = self.root/(fault+'.xlsx')
                wb.save(f)
                with self.assertRaises(ValueError):
                    p.preview(f)
            info = p.preview(self.target)
            with patch('plan.mirror',side_effect=OSError('模拟落盘失败')):
                with self.assertRaises(OSError):
                    p.import_book(info)
            self.assertEqual(p.path.read_bytes(),original)
            self.assertEqual(p.event(local),(123,'旧记录',1))
            self.assertEqual(set(p.index),{local['id']})
            self.assertFalse((p.root/'工作簿'/self.target.name).exists())
        with session(self.b) as p:
            self.assertIn(local['id'],p.index)

    def test_window(self):
        qt = QApplication.instance() or QApplication([])
        with session(self.a) as p:
            a,b,c,d,e = self.sample(p)
        with session(self.b) as p:
            app = Controller.__new__(Controller)
            app.qt,app.store,app.queued = qt,p,False
            app.timer,app.float_action = QTimer(),Mock()
            app.alerts = Alerts(app)
            app.scheduler = Scheduler(p,app.alerts.update_items)
            app.widget = FloatingPage(app)
            app.main = Table(app)
            app.main.show()
            qt.processEvents()
            def restore():
                box = qt.activeModalWidget()
                if isinstance(box,QMessageBox):
                    next(btn for btn in box.buttons() if btn.text()=='完整恢复').click()
            QTimer.singleShot(40,restore)
            app.main.files.import_file(self.target)
            qt.processEvents()
            self.assertEqual(app.main.current()['id'],b)
            self.assertEqual(app.main.tree.focus,a)
            self.assertEqual(app.main.zoom.value(),120)
            self.assertTrue(app.widget.isVisible())
            self.assertTrue(qt.primaryScreen().availableGeometry().contains(app.widget.geometry().center()))
            app.main.show_map()
            app.main.canvas.select(b)
            app.main.canvas.zoom_to(1.35)
            out = self.root/'画布.xlsx'
            with patch('table.QFileDialog.getSaveFileName',return_value=(str(out),'')):
                app.main.export_excel()
            grid = app.main.canvas.viewport()
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(out))])
            for cls in (QDragEnterEvent,QDropEvent):
                event = cls(grid.rect().center(),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
                qt.sendEvent(grid,event)
            qt.processEvents()
            self.assertEqual(p.path,out)
            self.assertTrue(app.main.mapping)
            self.assertEqual(app.main.canvas.selected,b)
            self.assertAlmostEqual(app.main.canvas.transform().m11(),1.35)
            app.scheduler.stop()
            app.timer.stop()
            app.main.canvas.leave()
            for w in (app.main,app.widget,app.alerts):
                w.hide()
                w.deleteLater()
            qt.sendPostedEvents(None,QEvent.DeferredDelete)
            qt.processEvents()
            self.assertTrue(p.flush(),p.error)
