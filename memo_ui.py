"""共用的便利贴记录区。列表只持有 Plan 当前记录的引用。"""
from PySide6.QtCore import Qt,QSize,QRect,QAbstractListModel,QModelIndex,QTimer,Signal
from PySide6.QtGui import QFont,QFontMetrics,QIcon,QPainter,QPen,QPixmap,QColor,QTextOption,QTextCursor
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QListView,QTextEdit,
    QStyledItemDelegate,QLineEdit,QComboBox,QToolButton,QMenu,QApplication)


def memo_icon(send=False):
    image = QPixmap(44,44)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.scale(2,2)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor('white' if send else '#486d81'),1.7,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    if send:
        p.drawLine(11,18,11,4)
        p.drawLine(5,10,11,4)
        p.drawLine(17,10,11,4)
    else:
        for line in [(4,3,18,3),(18,3,18,13),(18,13,12,19),(12,19,4,19),(4,19,4,3),
                     (12,19,12,13),(12,13,18,13),(7,7,15,7),(7,10,12,10)]:
            p.drawLine(*line)
    p.end()
    return QIcon(image)


class Composer(QTextEdit):
    submitted = Signal()
    cancelled = Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptRichText(False)
        self.setPlaceholderText('随手记点什么…')
        self.setToolTip('Enter 发送，Shift+Enter 换行')
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(5)
        self.document().documentLayout().documentSizeChanged.connect(self.fit)
        self.setFixedHeight(36)

    def fit(self,size):
        self.setFixedHeight(max(36,min(106,int(size.height())+6)))

    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Return,Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            if not e.isAutoRepeat():
                self.submitted.emit()
            e.accept()
        elif e.key()==Qt.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(e)


class Messages(QAbstractListModel):
    def __init__(self,parent):
        super().__init__(parent)
        self.rows = []

    def reset(self,records):
        self.beginResetModel()
        self.rows = records
        self.endResetModel()

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self,index,role=Qt.DisplayRole):
        if index.isValid() and role in (Qt.DisplayRole,Qt.AccessibleTextRole):
            return self.rows[index.row()][1]


class Bubbles(QStyledItemDelegate):
    flags = int(Qt.AlignLeft)|int(Qt.AlignTop)|int(Qt.TextWrapAnywhere)|int(Qt.TextExpandTabs)

    def measure(self,opt,idx):
        rows = idx.model().rows
        stamp,text = rows[idx.row()]
        day = idx.row()==0 or stamp[:10]!=rows[idx.row()-1][0][:10]
        width = max(60,int(self.parent().viewport().width()*.9)-24)
        size = QFontMetrics(opt.font).boundingRect(QRect(0,0,width,1000000),self.flags,text)
        return stamp,text,day,max(60,min(width,size.width()+2)),size.height()

    def sizeHint(self,opt,idx):
        stamp,text,day,width,h = self.measure(opt,idx)
        return QSize(1,h+46+int(day)*32)

    def paint(self,p,opt,idx):
        stamp,text,day,width,h = self.measure(opt,idx)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipRect(opt.rect)
        rect = opt.rect.adjusted(4,0,-6,0)
        small = QFont(opt.font)
        small.setPixelSize(11)
        p.setFont(small)
        if day:
            x,y = rect.center().x(),rect.top()+15
            p.setPen(QColor('#dbe4ea'))
            p.drawLine(rect.left(),y,x-48,y)
            p.drawLine(x+48,y,rect.right(),y)
            p.setPen(QColor('#718392'))
            p.drawText(QRect(x-46,y-11,92,22),Qt.AlignCenter,stamp[:10])
            rect.adjust(0,32,0,0)
        bubble = QRect(rect.right()-width-20,rect.top()+2,width+20,h+16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#e0ecef'))
        p.drawRoundedRect(bubble,10,10)
        p.setPen(QColor('#7b8b99'))
        p.drawText(rect.adjusted(0,h+20,-3,-6),Qt.AlignRight|Qt.AlignVCenter,stamp[11:])
        p.setFont(opt.font)
        p.setPen(QColor('#203948'))
        p.drawText(bubble.adjusted(10,8,-10,-8),self.flags,text)
        p.restore()


class MemoPanel(QWidget):
    def __init__(self,store,compact=False):
        super().__init__()
        self.store = store
        self.compact = compact
        self.target = None
        self.draft = ''
        self.sending = False
        self.setObjectName('memos')
        self.setStyleSheet("""
            QWidget#memos {background:#f8fafb;border:0}
            QListView {background:transparent;border:0;font-size:14px}
            QLineEdit,QComboBox,QTextEdit {background:white;border:1px solid #d9e4e8;
                border-radius:8px;font-size:13px;padding:3px}
            QTextEdit {padding:1px}
            QTextEdit:focus,QLineEdit:focus {border-color:#52968e}
            QToolButton#send {background:#167969;border:0;border-radius:14px;padding:0}
            QToolButton#send:hover {background:#0c6458}
            QToolButton#send:disabled {background:#b2c7c9}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6,4,6,6) if compact else layout.setContentsMargins(12,10,12,12)
        layout.setSpacing(5)
        if not compact:
            title = QLabel('便利贴')
            title.setStyleSheet('font-weight:600;font-size:16px;color:#234759;padding-bottom:4px')
            layout.addWidget(title)
            tools = QHBoxLayout()
            self.search = QLineEdit()
            self.search.setPlaceholderText('搜索便利贴')
            self.search.setClearButtonEnabled(True)
            tools.addWidget(self.search,1)
            self.dates = QComboBox()
            self.dates.setMinimumWidth(120)
            tools.addWidget(self.dates)
            layout.addLayout(tools)
            self.search.textChanged.connect(self.filter)
            self.dates.currentIndexChanged.connect(self.filter)
        self.list = QListView()
        self.list.setResizeMode(QListView.Adjust)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QListView.NoSelection)
        self.list.setMinimumHeight(32)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.feedback_at = self.message_feedback
        self.list.customContextMenuRequested.connect(self.context)
        self.model = Messages(self.list)
        self.list.setModel(self.model)
        self.list.setItemDelegate(Bubbles(self.list))
        layout.addWidget(self.list,1)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet('color:#8697a4;font-size:13px')
        layout.addWidget(self.empty,1)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setTextFormat(Qt.PlainText)
        self.warning.setStyleSheet('color:#a94a29;font-size:12px')
        self.warning.hide()
        layout.addWidget(self.warning)
        editbar = QHBoxLayout()
        self.editing = QLabel('正在编辑')
        self.cancel = QToolButton()
        self.cancel.setText('取消')
        self.cancel.clicked.connect(self.cancel_edit)
        editbar.addWidget(self.editing)
        editbar.addStretch()
        editbar.addWidget(self.cancel)
        layout.addLayout(editbar)
        self.editing.hide()
        self.cancel.hide()
        line = QHBoxLayout()
        self.input = Composer()
        self.input.submitted.connect(self.send)
        self.input.cancelled.connect(self.cancel_edit)
        self.input.textChanged.connect(self.can_send)
        line.addWidget(self.input,1)
        self.arrow = QToolButton()
        self.arrow.setObjectName('send')
        self.arrow.setIcon(memo_icon(True))
        self.arrow.setIconSize(QSize(19,19))
        self.arrow.setFixedSize(29,29)
        self.arrow.setToolTip('发送 · Enter')
        self.arrow.clicked.connect(self.send)
        self.arrow.setProperty('unavailable','请先输入便利贴内容')
        self.arrow.setEnabled(False)
        line.addWidget(self.arrow,0,Qt.AlignVCenter)
        layout.addLayout(line)
        self.empty.setText('还没有记录')
        self.list.hide()

    def can_send(self):
        self.arrow.setEnabled(bool(self.input.toPlainText().strip()))

    def warn(self,text):
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    def save_status(self):
        msg = self.store.error
        self.warn(('尚未写入 Excel，已暂存，请勿重复发送。' if self.store.dirty else '无法写入 Excel。')+msg if msg else '')

    def sync(self,latest=False):
        if self.isHidden():
            return
        if not self.compact:
            self.dates.blockSignals(True)
            self.search.blockSignals(True)
            date = self.dates.currentData()
            self.dates.clear()
            self.dates.addItem('全部日期',None)
            for day in sorted({x[0][:10] for x in self.store.memos},reverse=True):
                self.dates.addItem(day,day)
            if latest:
                self.search.clear()
            elif date:
                self.dates.setCurrentIndex(max(0,self.dates.findData(date)))
            self.search.blockSignals(False)
            self.dates.blockSignals(False)
        self.filter()
        self.save_status()

    def filter(self,*args):
        date = None if self.compact else self.dates.currentData()
        keyword = '' if self.compact else self.search.text().casefold()
        records = [x for x in self.store.memos if (not date or x[0][:10]==date) and keyword in x[1].casefold()]
        records.sort(key=lambda x:x[0])
        self.model.reset(records)
        self.empty.setText('没有匹配的记录' if date or keyword else '还没有记录')
        self.empty.setVisible(not records)
        self.list.setVisible(bool(records))
        if records:
            QTimer.singleShot(0,self.list.scrollToBottom)

    def open_panel(self):
        try:
            self.store.materialize()
        except Exception as exc:
            self.warn(str(exc))
            return
        self.sync(True)
        self.input.setFocus()

    def send(self):
        if self.sending or not self.isEnabled():
            return
        text = self.input.toPlainText()
        if not text.strip():
            return
        self.sending = True
        try:
            self.store.change_memo(self.target,text)
        except Exception as exc:
            self.warn('未提交，输入内容已保留。'+str(exc))
        else:
            if self.target is None:
                self.input.clear()
                self.sync(True)
            else:
                self.cancel_edit()
                self.sync()
        finally:
            self.sending = False
            self.input.setFocus()

    def edit(self,record):
        if not self.isEnabled():
            return
        if self.target is not None:
            self.warn('请先保存或取消当前编辑。')
            return
        self.draft = self.input.toPlainText()
        self.target = record
        self.editing.setText('编辑  '+record[0])
        self.editing.show()
        self.cancel.show()
        self.arrow.setToolTip('保存修改 · Enter')
        self.input.setPlainText(record[1])
        self.input.setFocus()
        self.input.moveCursor(QTextCursor.End)

    def cancel_edit(self):
        if self.target is not None:
            self.target = None
            self.editing.hide()
            self.cancel.hide()
            self.arrow.setToolTip('发送 · Enter')
            self.input.setPlainText(self.draft)
            self.draft = ''
            self.input.setFocus()

    def remove(self,record):
        if not self.isEnabled():
            return
        try:
            self.store.change_memo(record)
        except Exception as exc:
            self.warn(str(exc))
        else:
            if self.target is record:
                self.cancel_edit()
            self.sync()

    def message_feedback(self,pos,help_event):
        idx = self.list.indexAt(pos)
        if idx.isValid():
            rect = self.list.visualRect(idx)
            stamp,text = self.model.rows[idx.row()]
            if idx.row()==0 or stamp[:10]!=self.model.rows[idx.row()-1][0][:10]:
                rect.adjust(0,32,0,0)
            if rect.contains(pos):
                return Qt.PointingHandCursor,'右键复制、编辑或删除便利贴',rect.adjusted(4,0,-6,-3)

    def context(self,pos):
        index = self.list.indexAt(pos)
        if not self.isEnabled() or not index.isValid():
            return
        record = self.model.rows[index.row()]
        menu = QMenu(self)
        menu.addAction('复制',lambda:QApplication.clipboard().setText(record[1]))
        menu.addAction('编辑',lambda:self.edit(record))
        menu.addAction('删除',lambda:self.remove(record))
        menu.exec(self.list.viewport().mapToGlobal(pos))
        menu.deleteLater()

