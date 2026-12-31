"""主程序文件入口，所有数据交换都通过活动 Plan。"""
from pathlib import Path
import os
from datetime import datetime
from PySide6.QtCore import Qt,QRect
from PySide6.QtWidgets import QFileDialog,QMessageBox,QApplication


def fit_window(window,rect):
    # Qt 的窗口坐标已经是设备无关像素。
    box = QRect(*(rect or window.geometry().getRect()))
    screen = QApplication.screenAt(box.center()) or QApplication.primaryScreen()
    area = screen.availableGeometry().adjusted(6,30,-6,-6)
    w,h = min(box.width(),area.width()),min(box.height(),area.height())
    window.setGeometry(max(area.left(),min(box.x(),area.right()-w+1)),
                       max(area.top(),min(box.y(),area.bottom()-h+1)),w,h)


def capture(window,switching=False):
    app = window.app
    store = window.store
    widget = getattr(app,'widget',None)
    if switching:
        for surface in (window,widget):
            panel = surface and surface.memo_panel
            if panel and (panel.input.toPlainText().strip() or panel.draft or panel.target is not None):
                raise ValueError('请先发送便利贴草稿或结束便利贴编辑，再切换工作簿。')
    for w in (window,window.viewer):
        if w and w.isVisible():
            if w.mapping:
                w.canvas.finish()
                w.canvas.remember()
            elif w.editing() and QApplication.focusWidget():
                QApplication.focusWidget().clearFocus()
            if w.editing():
                raise ValueError('请先完成当前单元格编辑。')
            w.remember_view()
    if widget:
        widget.remember()
    rect = window.normalGeometry() if window.isMaximized() else window.geometry()
    prefs = dict(main_rect=list(rect.getRect()),main_maximized=window.isMaximized(),
                 notes_open=window.memo_action.isChecked())
    if window.memo_panel and prefs['notes_open']:
        prefs['notes_width'] = window.workspace.sizes()[1]
    store.settings(**prefs)


class Files:
    def __init__(self,w):
        self.w,self.store = w,w.store
        menu = self.menu = w.menuBar().addMenu('文件')
        def add(title,fn,key=None):
            action = menu.addAction(title,lambda checked=False:w.perform(fn))
            if key:
                action.setShortcut(key)
        add('新建工作簿…',lambda:self.create(False))
        add('打开工作簿…',self.open,'Ctrl+O')
        menu.addSeparator()
        add('导入完整Excel…',self.import_file)
        add('导出完整Excel…',w.export_excel)
        add('另存为…',lambda:self.create(True),'Ctrl+Shift+S')
        menu.addSeparator()
        self.recent = menu.addMenu('最近打开的工作簿')
        self.recent.aboutToShow.connect(self.populate_recent)
        self.history = menu.addMenu('历史备份与恢复')
        self.history.aboutToShow.connect(self.populate_history)
        add('打开当前文件位置',lambda:os.startfile(str(self.store.path.parent)))
        w.setAcceptDrops(True)

    def switch(self,operation):
        capture(self.w,True)
        self.w.app.switch_workbook(operation)

    def create(self,copy):
        path,_ = QFileDialog.getSaveFileName(self.w,'另存为' if copy else '新建工作簿',
            str(self.store.path.with_name(self.store.path.stem+'-副本.xlsx' if copy else '新计划.xlsx')),
            '拾时工作簿 (*.xlsx)',options=QFileDialog.DontConfirmOverwrite)
        if path:
            if not path.lower().endswith('.xlsx'):
                path += '.xlsx'
            self.switch(lambda:(self.store.save_as if copy else self.store.new_book)(path))

    def pick(self,title):
        return QFileDialog.getOpenFileName(self.w,title,str(self.store.path.parent),'拾时工作簿 (*.xlsx)')[0]

    def open(self,path=None):
        path = path or self.pick('打开拾时工作簿')
        if path and Path(path).resolve()!=self.store.path.resolve():
            self.switch(lambda:self.store.open_book(path))

    def import_file(self,path=None,base=None):
        path = path or self.pick('导入完整Excel')
        if not path:
            return
        capture(self.w,True)
        self.store.settle()
        info = self.store.preview(path,base)
        box = QMessageBox(self.w)
        box.setWindowTitle('历史备份与恢复' if base else '导入完整Excel')
        box.setTextFormat(Qt.PlainText)
        box.setText(info['path'].name+'\n\n'+info['summary'])
        prompt = '完整恢复会先备份当前工作簿，在本机创建可编辑副本，保留来源文件。'
        if not base:
            prompt += '\n独立打开将直接编辑选定文件，修改会自动写回该文件。'
        box.setInformativeText(prompt)
        restore = box.addButton('完整恢复',QMessageBox.AcceptRole)
        direct = box.addButton('作为独立工作簿打开',QMessageBox.ActionRole) if not base else None
        box.addButton('取消',QMessageBox.RejectRole)
        box.setDefaultButton(restore)
        box.exec()
        chosen = box.clickedButton()
        if chosen is restore or direct and chosen is direct:
            self.w.app.switch_workbook(lambda:self.store.import_book(info,chosen is restore))

    def populate_recent(self):
        self.recent.clear()
        for path in self.store.cfg.get('recent_books',[]):
            if Path(path)!=self.store.path:
                self.recent.addAction(path.replace('&','&&'),lambda checked=False,p=path:self.w.perform(lambda:self.open(p)))
        if self.recent.isEmpty():
            self.recent.addAction('暂无其他工作簿').setEnabled(False)

    def populate_history(self):
        menu = self.history
        menu.clear()
        def entry(label,path,base):
            menu.addAction(label.replace('&','&&'),lambda checked=False:self.w.perform(lambda:self.import_file(path,base)))
        files = [p for p in self.store.backups.glob('*.xlsx') if not p.name.startswith(('.','~$','恢复前-'))]
        for p in sorted(files,key=lambda p:p.stat().st_mtime,reverse=True):
            time = datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')
            entry(time+'  '+p.stem.split('-')[0],p,self.store.path.parent)
        points = self.store.cfg.get('restore_points',[])
        if points:
            menu.addSection('完整恢复前的工作簿')
            for path,source in points:
                if Path(path).exists():
                    entry(Path(source).name+' · '+Path(path).stem,Path(path),Path(source).parent)
        if menu.isEmpty():
            menu.addAction('暂无备份').setEnabled(False)


def dropped_book(event):
    urls = event.mimeData().urls()
    if len(urls)==1 and urls[0].isLocalFile() and not event.modifiers() & Qt.ShiftModifier:
        path = urls[0].toLocalFile()
        if path.lower().endswith('.xlsx'):
            return path
