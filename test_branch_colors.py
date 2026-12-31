"""仅使用临时工作簿和离屏窗口验证挂件分支配色。"""
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock,patch
from test_portable import session
from PySide6.QtCore import QPoint,QEvent,Qt
from PySide6.QtWidgets import QApplication,QMenu
from PySide6.QtGui import QColor,QIcon
from PySide6.QtTest import QTest
from tasks import new
from widget_options import options,hierarchy,defaults
from widget_panel import WidgetPanel
from branch_colors import MODES,FAMILIES,assign,distance,display_colors
from views import FloatingPage,STYLE
from dialogs import widget_opacity
import feedback,portable


def sample():
    tasks = []
    def add(key,parent=None):
        t = dict(new(),title=key,state='正常执行',pos=len(tasks))
        if parent:
            t['parent'] = parent
        tasks.append(t)
        return t['id']
    a = add('分类')
    for i,n in enumerate([2,3,1,2,1]):
        parent = add('分支'+str(i),a)
        for j in range(n):
            add('任务'+str(j),parent)
    b = add('分类二')
    p = add('深层分支',b)
    for i in range(2):
        add('末级',add('子分支'+str(i),p))
    return tasks


class BranchColors(TestCase):
    def test_options(self):
        old = {'widget_tree':{'seconds':41,'fill_mode':'按一级任务分支填充'}}
        portable.check_config(old)
        self.assertEqual(options(old)['fill_mode'],MODES[3])
        self.assertEqual(widget_opacity({'opacity':78,'widget_configured':True}),78)
        for field,value in [('fill_mode','未知'),('fill_strength',True),('fill_strength',161),
                            ('families',{'a':'亮色'}),('color_slots',{'a':4}),('color_slots',{'a':True}),
                            ('fill_color','#001'),('branch_colors',{'a':'red'}),('branch_colors',[])]:
            with self.assertRaises(ValueError):
                portable.check_config({'widget_tree':{field:value}})

    def test_neighbors(self):
        rows = sample()
        tree = hierarchy(rows)
        groups,order = tree
        a,b = [t['id'] for t in groups[None]]
        keys = [t['id'] for t in groups[a]]
        for f in FAMILIES:
            opt = dict(defaults(),families={a:f})
            slots,family,colors = assign(tree,opt)
            self.assertNotEqual(family[a],family[b])
            self.assertEqual(len({colors[k] for k in keys}),4)
            for x,y in zip(keys,keys[1:]):
                self.assertGreaterEqual(distance(colors[x],colors[y]),60**2)
            for k in keys:
                self.assertTrue(all(colors[t['id']]==colors[k] for t in groups[k]))
            self.assertNotEqual(colors[rows[-1]['id']],colors[rows[-3]['id']])
            opt['color_slots'] = dict(slots)
            self.assertEqual(assign(tree,opt)[0],slots)
            visible = {a,keys[0],keys[-1]}
            filtered = display_colors(tree,opt,visible)
            self.assertEqual(colors[keys[0]],colors[keys[-1]])
            self.assertNotEqual(filtered[keys[0]],filtered[keys[-1]])
            self.assertEqual(opt['color_slots'],slots)
        # 相同色号的末尾分支移到首个分支旁边，只改冲突点。
        groups[a].insert(1,groups[a].pop())
        changed = assign(tree,opt)[0]
        self.assertEqual([k for k in slots if slots[k]!=changed[k]],[keys[-1]])
        for i,t in enumerate(groups[a]):
            t['pos'] = i*2
        inserted = dict(new(),title='插入分支',parent=a,pos=3)
        more = rows+[inserted,dict(new(),title='新增叶子',parent=inserted['id'])]
        opt['color_slots'] = changed
        after = assign(hierarchy(more),opt)[0]
        self.assertTrue(all(after[k]==v for k,v in changed.items()))
        opt['branch_colors'] = {keys[0]:'#366587',keys[-1]:'#366587'}
        pinned = assign(tree,opt)[2]
        self.assertEqual(pinned[keys[0]],pinned[keys[-1]])

    def test_render_and_restore(self):
        qt = QApplication.instance() or QApplication([])
        if not hasattr(qt,'feedback'):
            feedback.install(qt)
        qt.setStyleSheet(STYLE+feedback.STYLE)
        with TemporaryDirectory(dir=Path.cwd()) as root:
            target = Path(root)/'完整.xlsx'
            with session(root) as p:
                tasks = sample()
                keys = [t['id'] for t in tasks]
                p.change(lambda s:s['rows'].extend(tasks))
                p.settings(floating=True,widget_tree=dict(defaults(),maximum=800))
                app = Mock(qt=qt,store=p,main=None)
                w = app.widget = FloatingPage(app)
                app.apply = lambda:(w.apply_settings(),w.redraw())
                app.apply()
                QTest.qWait(80)
                tree = w.tree
                v = tree.viewport()
                def y(i):
                    return tree.visualItemRect(w.items[keys[i]]).center().y()
                def pixel(i,x=210):
                    return v.grab().toImage().pixelColor(x,y(i))
                try:
                    self.assertEqual(w.windowOpacity(),1)
                    self.assertAlmostEqual(w.grab().toImage().pixelColor(1,1).alphaF(),.9,places=2)
                    icon = w.items[keys[1]].icon(0)
                    self.assertEqual(icon.pixmap(13,13,QIcon.Disabled).toImage().pixelColor(6,6).name(),'#14826f')
                    initial = options(p.cfg)['color_slots']
                    w.lock(False)
                    QTest.qWait(80)
                    self.assertEqual(options(p.cfg)['color_slots'],initial)
                    self.assertEqual([pixel(i).alpha() for i in range(5)],[82,61,31,31,61])
                    self.assertEqual(pixel(2),pixel(3))
                    self.assertNotEqual(pixel(1),pixel(4))
                    self.assertNotEqual(pixel(3),pixel(5))
                    self.assertTrue(all(pixel(i,16).alpha()>180 for i in (1,2,3)))
                    end = tree.visualItemRect(w.items[keys[3]]).bottom()
                    img = v.grab().toImage()
                    self.assertTrue(all(img.pixelColor(210,end+i).alpha()==0 for i in (-1,0,1,2)))
                    rev = p.rev
                    QTest.mouseMove(v,QPoint(210,y(2)))
                    QTest.qWait(160)
                    self.assertGreater(pixel(2).alpha(),31)
                    self.assertGreater(pixel(1).alpha(),61)
                    self.assertEqual(set(tree.hot_path),set(keys[:2]))
                    self.assertEqual(rev,p.rev)
                    QTest.mouseMove(w.date,w.date.rect().center())
                    QTest.qWait(160)
                    self.assertEqual(pixel(2).alpha(),31)
                    second = pixel(4)
                    w.items[keys[1]].setExpanded(False)
                    self.assertEqual(pixel(4),second)
                    self.assertTrue(tree.bands[keys[1]][3])
                    w.items[keys[1]].setExpanded(True)
                    panel = WidgetPanel(app)
                    panel.fill_mode.setCurrentIndex(0)
                    self.assertFalse(tree.bands)
                    panel.fill_mode.setCurrentIndex(1)
                    panel.fill_color.setCurrentIndex(3)
                    self.assertEqual(pixel(1),pixel(4))
                    panel.fill_strength.setValue(50)
                    self.assertEqual(pixel(0).alpha(),41)
                    panel.fill_mode.setCurrentIndex(2)
                    self.assertEqual(pixel(1),pixel(4))
                    panel.opacity.setValue(73)
                    self.assertAlmostEqual(w.grab().toImage().pixelColor(1,1).alphaF(),.73,places=2)
                    menu = QMenu()
                    w.branch_menu(menu,keys[0])
                    menu.findChild(QMenu).actions()[2].trigger()
                    menu = QMenu()
                    w.branch_menu(menu,keys[1])
                    with patch('views.QColorDialog.getColor',return_value=QColor('#366587')):
                        menu.findChild(QMenu).actions()[-1].trigger()
                    opt = options(p.cfg)
                    self.assertEqual(opt['families'],{keys[0]:FAMILIES[2]})
                    self.assertEqual(opt['fill_mode'],MODES[3])
                    self.assertEqual(w.tones[keys[2]],'#366587')
                    p.settings(widget_tree=dict(opt,branches={keys[4]:False},closed=[keys[1]]))
                    w.redraw()
                    self.assertNotIn(keys[4],tree.bands)
                    self.assertEqual(options(p.cfg)['color_slots'],opt['color_slots'])
                    w.resize(400,140)
                    QTest.qWait(50)
                    bar = tree.verticalScrollBar()
                    bar.setValue(bar.maximum())
                    qt.processEvents()
                    self.assertEqual(pixel(-1).alpha(),15)
                    saved = options(p.cfg)
                    self.assertTrue(p.flush(),p.error)
                    p.export(target)
                    panel.restore_colors.click()
                    reset = options(p.cfg)
                    self.assertEqual((reset['families'],reset['branch_colors'],reset['fill_strength']),({},{},100))
                    self.assertEqual(reset['closed'],saved['closed'])
                    self.assertEqual(p.cfg['opacity'],73)
                finally:
                    w.debounce.stop()
                    w.hide()
                    w.hand.hide()
                    w.deleteLater()
                    qt.sendPostedEvents(w,QEvent.DeferredDelete)
            with session(Path(root)/'clean') as copy:
                copy.import_book(copy.preview(target))
                self.assertEqual(options(copy.cfg),saved)
                self.assertEqual(copy.cfg['opacity'],73)
                self.assertEqual(assign(hierarchy(copy.tasks()),saved)[2][keys[2]],'#366587')
                self.assertTrue(copy.flush())
            with session(Path(root)/'clean') as reopened:
                self.assertEqual(options(reopened.cfg),saved)
