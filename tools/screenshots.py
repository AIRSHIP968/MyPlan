"""Render real widgets with fictional data, without opening a user profile."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
os.environ['QT_QPA_PLATFORM']='offscreen'
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from PySide6.QtCore import Qt, QLocale, QPoint, QRect
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolBar
from main import Controller, Table
from test_portable import session
from tasks import new
import feedback, views

out = root/'docs'/'images'
out.mkdir(parents=True,exist_ok=True)
qt = QApplication([])
for name in ['msyh','msyhbd']:
    QFontDatabase.addApplicationFont(str(Path(os.environ['WINDIR'])/'Fonts'/(name+'.ttc')))
QLocale.setDefault(QLocale(QLocale.Chinese,QLocale.China))
feedback.install(qt)
qt.setStyleSheet(views.STYLE+feedback.STYLE)
with TemporaryDirectory() as tmp, session(tmp) as p:
    rows = []
    for title, groups in [('城市摄影展', [('场地勘察','测量展墙','确认照明'),
                         ('作品征集','拟定主题','整理投稿','校对说明'),
                         ('展陈设计','绘制动线图'),('开幕活动','制作邀请函','安排导览')]),
                         ('社区读书会',[('共读准备','确定书目'),('活动记录','制作书签')])]:
        parent = dict(new(),title=title,category=True,pos=len(rows))
        rows.append(parent)
        for i,(name,*items) in enumerate(groups):
            branch = dict(new(),title=name,parent=parent['id'],state='正常执行',pos=i)
            rows.append(branch)
            for j,item in enumerate(items):
                state = '等待反馈' if j==1 else ('遇到阻碍' if i==2 else '正常执行')
                rows.append(dict(new(),title=item,parent=branch['id'],state=state,pos=j))
    p.change(lambda s:s['rows'].extend(rows))
    p.settings(floating=True)
    c = Controller.__new__(Controller)
    c.qt,c.store = qt,p
    w = c.main = Table(c)
    w.show()
    w.resize(1340,660)
    QTest.qWait(250)
    w.grid.setColumnWidth(0, 280)
    QTest.qWait(120)
    assert w.grab().save(str(out/'table.png'))
    QTest.mouseClick(w.findChild(QToolBar).widgetForAction(w.tree.map_button),Qt.LeftButton)
    QTest.qWait(200)
    w.canvas.fit()
    QTest.qWait(180)
    assert w.grab().save(str(out/'map.png'))
    app = Mock(qt=qt,store=p,main=None)
    page = app.widget = views.FloatingPage(app)
    page.apply_settings()
    page.redraw()
    QTest.qWait(150)
    v = page.tree.viewport()
    assert page.grab(QRect(v.mapTo(page,QPoint()),v.size())).save(str(out/'widget.png'))
    page.hide()
    page.hand.hide()
    w.hide()
    p.flush()
