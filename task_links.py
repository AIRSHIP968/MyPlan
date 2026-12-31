"""所有视图共用的关联资源操作。仅显式点击时调用系统打开程序。"""
import os
import sqlite3
import subprocess
from pathlib import Path
from html import escape
from PySide6.QtCore import Qt,QRect,QUrl,QObject,QEvent
from PySide6.QtGui import QDesktopServices,QColor,QPen,QPainter,QFont,QIcon,QPixmap
from PySide6.QtWidgets import (QFileDialog,QMessageBox,QStyle,QStyledItemDelegate,QStyleOptionViewItem,
    QApplication,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QMenu,QInputDialog,QTreeWidget,
    QTreeWidgetItem,QLabel)
import task_resources as res


def tip(rows):
    return '\n'.join(f"{r['name']} · {r['kind']}\n{r['address']}" for r in rows)


def summary(index,t):
    rows = res.visible(index,t)
    if rows:
        return ((res.default(t,rows) or rows[0])['kind'],len(rows))


def icon_width(info):
    return (18 if info[1]==1 else 32+8*len(str(info[1]))) if info else 0


def title_layout(fm,title,left,right,center,info):
    w = icon_width(info)
    text = fm.elidedText(title,Qt.ElideRight,max(0,right-left-w-4))
    icon = QRect()
    if w:
        x = max(left,min(right-w,left+fm.horizontalAdvance(text)+4))
        icon = QRect(x,center-8,w,18)
    return text,icon


def hover(index,t,icon,pos):
    """与 activate 的默认资源和菜单分界一致。"""
    rows = res.visible(index,t)
    first = res.default(t,rows)
    area = QRect(icon)
    if len(rows)>1 and first:
        if pos.x()-icon.left()<18:
            area.setWidth(18)
        else:
            area.setLeft(icon.left()+18)
    if len(rows)==1 or first and area.left()==icon.left():
        r = first or rows[0]
        return area,'单击打开关联'+r['kind']+' · '+escape(r['name'])
    return area,'单击选择关联资源'


def paint(p,icon,info,dark=False):
    if not info or icon.isEmpty():
        return
    kind,count = info
    p.save()
    p.translate(icon.topLeft())
    p.setRenderHint(QPainter.Antialiasing)
    color = '#ffffff' if dark else {res.WEB:'#3678b1',res.FILE:'#457084',
                                   res.FOLDER:'#ab731b',res.NETWORK:'#17816d'}[kind]
    p.setPen(QPen(QColor(color),1.4,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    if kind==res.WEB:
        p.drawEllipse(2,2,14,14)
        p.drawEllipse(6,2,6,14)
        p.drawLine(2,9,16,9)
    elif kind==res.FILE:
        for line in [(4,2,10,2),(10,2,15,7),(15,7,15,16),(15,16,4,16),(4,16,4,2),
                     (10,2,10,7),(10,7,15,7),(7,10,12,10),(7,13,11,13)]:
            p.drawLine(*line)
    else:
        p.drawRoundedRect(2,6,14,9,1,1)
        p.drawLine(2,6,2,3)
        p.drawLine(2,3,7,3)
        p.drawLine(7,3,10,6)
        if kind==res.NETWORK:
            p.drawLine(6,10,12,10)
    if count>1:
        font = QFont(p.font())
        font.setPixelSize(11)
        p.setFont(font)
        x = icon.width()-6
        p.drawText(QRect(18,0,x-23,18),Qt.AlignCenter,str(count))
        p.drawLine(x-3,8,x,11)
        p.drawLine(x,11,x+3,8)
    p.restore()


def icon_for(r):
    image = QPixmap(36,36)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.scale(2,2)
    paint(p,QRect(0,0,18,18),(r['kind'],1))
    p.end()
    return QIcon(image)


# 只将普通数据文件交给默认程序。其余文件定位到资源管理器，避免执行脚本、快捷方式或命令。
DOCUMENTS = set(('txt md csv tsv log json pdf rtf doc docx ppt pptx xls xlsx ods odt odp epub '
                 'jpg jpeg png gif webp bmp tif tiff svg mp3 wav flac m4a mp4 mov mkv avi '
                 'zip rar 7z dwg dxf dta sav sas7bdat parquet psd ai indd avif heic webp m4v webm flac '
                 'ogg mpeg mpg wmv wma aac flv m4b tex bib odg odp pages numbers key vsdx xmind xps '
                 'wps et dps rtf mobi azw3 step stp stl obj blend skp fbx epub log yaml yml toml').split())


def open_resource(parent,r,locate=False):
    a,kind = r['address'],r['kind']
    try:
        res.check(a,kind)
        if kind==res.WEB:
            url = QUrl(a,QUrl.StrictMode)
            if not url.isValid() or url.scheme() not in ('http','https') or not QDesktopServices.openUrl(url):
                raise OSError('系统浏览器未能打开此网址。')
            return
        path = Path(a)
        if path.is_dir():
            args = [str(path.parent if locate else path)]
        elif path.is_file():
            if (not locate and not a.startswith('\\\\') and kind==res.FILE and
                    path.suffix.lower()[1:] in DOCUMENTS and not path.is_symlink()):
                os.startfile(str(path))
                return
            args = ['/select,',str(path)]
        else:
            raise FileNotFoundError('资源不存在或暂时无法访问。')
        subprocess.Popen([os.path.join(os.environ['WINDIR'],'explorer.exe'),*args])
    except (OSError,ValueError) as exc:
        QMessageBox.warning(parent,'无法打开资源',f'{exc}\n请检查地址或在「管理关联资源」中更换。\n{a}')


def run(parent,fn):
    try:
        return fn()
    except (OSError,ValueError,RuntimeError,sqlite3.Error) as exc:
        QMessageBox.warning(parent,'关联资源',str(exc))


def mime_items(mime):
    if mime is None:
        raise ValueError('剪贴板为空。')
    if mime.hasUrls():
        values = [u.toLocalFile() if u.isLocalFile() else u.toString(QUrl.FullyEncoded) for u in mime.urls()]
        # 浏览器同时提供原始文本时保留原查询串及百分号编码。
        raw = mime.text().strip()
        if len(values)==1 and raw.lower().startswith(('https://','http://')) and QUrl(raw)==mime.urls()[0]:
            values = [raw]
    else:
        values = [x.strip() for x in mime.text().splitlines() if x.strip()]
    if not values:
        raise ValueError('请先复制网页链接或文件路径。')
    return [res.make(v) for v in values]


def choose(parent,mode):
    if mode=='添加文件':
        return [res.make(p,res.FILE) for p in QFileDialog.getOpenFileNames(parent,mode)[0]]
    if mode=='添加文件夹':
        path = QFileDialog.getExistingDirectory(parent,mode)
        return [res.make(path,res.FOLDER)] if path else []
    if mode=='粘贴链接':
        return mime_items(QApplication.clipboard().mimeData())
    text,ok = QInputDialog.getText(parent,'添加网页','完整网址（HTTP 或 HTTPS）')
    if not ok:
        return []
    r = res.make(text,res.WEB)
    name,ok = QInputDialog.getText(parent,'添加网页','显示名称',text=r['name'])
    if not ok:
        return []
    r['name'] = name.strip() or r['name']
    return [r]


MODES = ('添加文件','添加文件夹','添加网页','粘贴链接')


def attach(store,k,items):
    if items:
        def insert(sheet,t):
            seen = {res.key(r['address']) for r in res.visible(store.index,store.index.get(k))}
            res.add(t,[r for r in items if res.key(r['address']) not in seen])
        store.update_task(k,insert)


def modify(t,rid,op,value=None):
    rows = t.get('resources',[])
    r = next((v for v in rows if v['id']==rid),None)
    if op=='默认':
        old = t.pop('preferred_resource',None)
        active = r['default'] if r else old==rid
        for x in rows:
            x['default'] = x is r and not active
        if not r and not active:
            t['preferred_resource'] = rid
    elif op=='隐藏':
        hidden = t.setdefault('hidden_resources',[])
        if rid in hidden:
            hidden.remove(rid)
        else:
            hidden.append(rid)
            if t.get('preferred_resource')==rid:
                t.pop('preferred_resource')
    elif not r:
        raise ValueError('请在所属任务中修改此资源。')
    elif op=='解除关联':
        rows.remove(r)
        if not rows:
            t.pop('resources')
    elif op=='共享':
        r['share'] = not r['share']
    elif op=='重命名':
        r['name'] = value.strip()
    elif op=='更换':
        r.update(kind=value['kind'],address=value['address'])
    elif op in ('上移','下移'):
        i = rows.index(r)
        j = i+(-1 if op=='上移' else 1)
        if 0<=j<len(rows):
            rows[i],rows[j] = rows[j],rows[i]


def update(store,k,rid,op,value=None):
    def apply(sheet,t):
        modify(t,rid,op,value)
        if op=='解除关联':
            for row in sheet['rows']:
                if rid in row.get('hidden_resources',[]):
                    row['hidden_resources'].remove(rid)
                if row.get('preferred_resource')==rid:
                    row.pop('preferred_resource')
    store.update_task(k,apply)


def add_menu(menu,parent,store,t,manage):
    sub = menu.addMenu('关联资源')
    k = t['id']
    for mode in MODES:
        sub.addAction(mode,lambda checked=False,m=mode:run(parent,lambda:attach(store,k,choose(parent,m))))
    sub.addSeparator()
    sub.addAction('管理关联资源',manage)
    unlink = sub.addMenu('解除关联')
    unlink.menuAction().setProperty('unavailable','此任务没有直接关联的资源')
    unlink.setEnabled(bool(t.get('resources')))
    for r in t.get('resources',[]):
        def remove(checked=False,rid=r['id']):
            run(parent,lambda:update(store,k,rid,'解除关联'))
        unlink.addAction(icon_for(r),r['name'].replace('&','&&'),remove).setToolTip(r['address'])
    unlink.setToolTipsVisible(True)


def activate(parent,store,k,offset,pos,manage):
    t = store.index.get(k)
    rows = res.visible(store.index,t)
    if not rows:
        return
    first = res.default(t,rows)
    if len(rows)==1 or first and offset<18:
        open_resource(parent,first or rows[0])
        return
    menu = QMenu(parent)
    menu.setToolTipsVisible(True)
    group = None
    for owner,r,_ in res.entries(store.index,t):
        if owner['id']!=group:
            group = owner['id']
            menu.addSection('自身资源' if owner is t else '继承自 '+owner['title'])
        label = ('★ ' if r is first else '')+r['name'].replace('&','&&')
        action = menu.addAction(icon_for(r),label,lambda checked=False,x=r:open_resource(parent,x))
        action.setToolTip('<qt>'+escape(tip([r])).replace('\n','<br>')+'</qt>')
    menu.addSeparator()
    menu.addAction('管理关联资源',manage)
    menu.exec(pos)
    menu.deleteLater()


class Drop(QObject):
    def __init__(self,view,store,target):
        super().__init__(view)
        self.view,self.store,self.target = view,store,target
        view.setAcceptDrops(True)
        view.viewport().setAcceptDrops(True)
        view.viewport().installEventFilter(self)

    def eventFilter(self,obj,event):
        if event.type() not in (QEvent.DragEnter,QEvent.DragMove,QEvent.Drop):
            return False
        mime = event.mimeData()
        if (not self.view.isEnabled() or not event.possibleActions() & (Qt.CopyAction|Qt.LinkAction)
                or not (mime.hasUrls() or (mime.hasText() and mime.text().strip().lower().startswith(('http://','https://'))))):
            event.ignore()
            return True
        window = self.view.window()
        if hasattr(window,'files'):
            from file_ui import dropped_book
            path = dropped_book(event)
            if path:
                event.setDropAction(Qt.CopyAction)
                event.accept()
                if event.type()==QEvent.Drop:
                    window.perform(lambda:window.files.open(path))
                return True
        k = self.target(event.position().toPoint())
        if event.type()!=QEvent.DragEnter and k not in self.store.index:
            event.ignore()
            return True
        if event.type()==QEvent.Drop:
            run(self.view,lambda:attach(self.store,k,mime_items(mime)))
        event.setDropAction(Qt.CopyAction if event.possibleActions() & Qt.CopyAction else Qt.LinkAction)
        event.accept()
        return True



class Resources(QWidget):
    """嵌入已有任务详情，所有更改经 Plan 提交。"""
    def __init__(self,store,t):
        super().__init__()
        self.store,self.k = store,t['id']
        layout = QVBoxLayout(self)
        def toolbar(labels,callback):
            row = QHBoxLayout()
            layout.addLayout(row)
            for label in labels:
                b = QPushButton(label)
                b.setAutoDefault(False)
                b.clicked.connect(lambda checked=False,x=label:run(self,lambda:callback(x)))
                row.addWidget(b)
                self.buttons[label] = b
        self.buttons = {}
        toolbar(MODES,self.add)
        self.list = QTreeWidget()
        self.list.setProperty('itemAction','双击打开资源')
        self.list.setHeaderLabels(['资源名称','类型','地址'])
        self.list.setRootIsDecorated(False)
        self.list.setColumnWidth(0,200)
        self.list.setColumnWidth(1,80)
        self.list.setAlternatingRowColors(True)
        self.list.setStyleSheet('QTreeWidget::item{height:29px}')
        layout.addWidget(self.list)
        self.list.itemDoubleClicked.connect(lambda item,col:self.action('打开'))
        self.list.currentItemChanged.connect(self.selection)
        toolbar(['打开','打开所在文件夹','复制地址','重命名','更换'],self.action)
        toolbar(['上移','下移','默认','共享','隐藏','解除关联'],self.action)
        layout.addWidget(QLabel('关联更改立即保存。共享资源可在下级任务中隐藏，解除关联不会删除文件。'))
        self.refresh()

    def add(self,mode):
        items = choose(self,mode)
        if items:
            attach(self.store,self.k,items)
            self.refresh(items[0]['id'])

    def refresh(self,selected=None):
        self.list.clear()
        self.t = self.store.index[self.k]
        self.rows = {}
        self.first = res.default(self.t,res.visible(self.store.index,self.t))
        group = None
        current = None
        for owner,r,hidden in res.entries(self.store.index,self.t,True):
            own = owner is self.t
            if group!=owner['id']:
                group = owner['id']
                section = QTreeWidgetItem(self.list,['自身资源' if own else '继承自 '+owner['title']])
                section.setFirstColumnSpanned(True)
                section.setFlags(Qt.ItemIsEnabled)
            label = ('★ ' if r is self.first else '')+r['name']
            if hidden:
                label += '  · 已隐藏'
            if own and r['share']:
                label += '  · 已共享'
            item = QTreeWidgetItem(self.list,[label,r['kind'],r['address']])
            item.setIcon(0,icon_for(r))
            item.setData(0,Qt.UserRole,r['id'])
            for i in range(3):
                item.setToolTip(i,'<qt>'+escape(tip([r])).replace('\n','<br>')+'</qt>')
            self.rows[r['id']] = (r,own,hidden)
            if current is None or selected==r['id']:
                current = item
        self.list.setCurrentItem(current)
        self.selection()

    def current(self):
        item = self.list.currentItem()
        return self.rows.get(item.data(0,Qt.UserRole)) if item else None

    def selection(self,*args):
        row = self.current()
        r,own,hidden = row or ({},False,False)
        for label,b in self.buttons.items():
            if label not in MODES:
                b.setEnabled(bool(row) and (own or label in ('打开','打开所在文件夹','复制地址','默认','隐藏')))
        self.buttons['打开所在文件夹'].setEnabled(bool(row) and r['kind']!=res.WEB)
        self.buttons['隐藏'].setEnabled(bool(row) and not own)
        self.buttons['隐藏'].setText('恢复显示' if hidden else '隐藏')
        self.buttons['默认'].setEnabled(bool(row) and not hidden)
        self.buttons['默认'].setText('取消默认' if r is self.first else '设为默认')
        self.buttons['共享'].setText('取消共享' if r.get('share') else '共享给下级')
        if own:
            self.buttons['上移'].setEnabled(r is not self.t['resources'][0])
            self.buttons['下移'].setEnabled(r is not self.t['resources'][-1])

        for label,b in self.buttons.items():
            if not b.isEnabled():
                reason = {'打开所在文件夹':'网页没有所在文件夹','隐藏':'仅可隐藏继承的资源',
                          '默认':'请先恢复显示','上移':'已经在首位','下移':'已经在末位'}
                b.setProperty('unavailable','请先选择资源' if not row else
                              '继承资源请在上级任务中编辑' if not own and label not in ('打开所在文件夹','默认') else reason.get(label,'请先选择资源'))

    def action(self,op):
        if not self.current():
            return
        r,own,hidden = self.current()
        if op=='复制地址':
            QApplication.clipboard().setText(r['address'])
            return
        if op in ('打开','打开所在文件夹'):
            open_resource(self,r,op!='打开')
            return
        value = None
        if op=='重命名':
            value,ok = QInputDialog.getText(self,op,'资源名称',text=r['name'])
            if not ok or not value.strip():
                return
        elif op=='更换':
            menu = QMenu(self)
            for mode in MODES:
                menu.addAction(mode)
            action = menu.exec(self.buttons[op].mapToGlobal(self.buttons[op].rect().bottomLeft()))
            if not action:
                return
            items = choose(self,action.text())
            if not items:
                return
            if len(items)!=1:
                raise ValueError('更换时请选择一个资源。')
            value = items[0]
        update(self.store,self.k,r['id'],op,value)
        self.refresh(r['id'])


class WidgetName(QStyledItemDelegate):
    def layout(self,rect,index):
        tree = self.parent()
        opt = QStyleOptionViewItem()
        opt.initFrom(tree)
        opt.rect = rect
        opt.displayAlignment = Qt.AlignVCenter|Qt.AlignLeft
        opt.decorationAlignment = Qt.AlignCenter
        opt.decorationSize = tree.iconSize()
        self.initStyleOption(opt,index)
        area = tree.style().subElementRect(QStyle.SE_ItemViewItemText,opt,tree)
        text,icon = title_layout(opt.fontMetrics,opt.text,area.left()+3,rect.right()-2,rect.center().y(),index.data(Qt.UserRole+1))
        opt.text = text
        return opt,icon

    def paint(self,p,opt,index):
        if not index.data(Qt.UserRole+1):
            return super().paint(p,opt,index)
        tree = self.parent()
        item,icon = self.layout(opt.rect,index)
        item.state = opt.state
        tree.style().drawControl(QStyle.CE_ItemViewItem,item,p,tree)
        paint(p,icon,index.data(Qt.UserRole+1))
