"""Visual components for the desktop workstations."""
from controls import *
from sentence_drag import CaptionEditor, SentenceList
from local_files import *
from workstore import A,B,C,DONE,ROLES,LETTERS,MAX_TEXT


def masthead(name,*actions):
    bar=box('header')
    mark=QLabel()
    mark.setPixmap(logo(39))
    col(bar,19,10,0).addLayout(row(mark,label('SNUS',28),line(True),
        label(name,22),None,*actions,gap=12))
    return bar


def dialog(parent,title,width):
    d=QDialog(parent)
    d.setWindowTitle(title)
    d.setWindowIcon(QIcon(logo(48)))
    d.resize(width,180)
    return d,col(d,18,16,13)


STEPS=('A   独立初标','B   独立标注','C   人工稿与辅助','C   匿名综合','C   终审保存','标注回溯')
RULE_COPY=(
    ('场景风险','识别可见活动或环境中的危险及受影响对象。'),
    ('防护作用','缺失项应能降低该风险或减轻后果。'),
    ('可验证性','只写明在指定对象或范围内能确认的缺失。'))
CHECKS=('已确认场景中的具体风险及受影响对象','已确认所述缺失项具有相应的防护作用','已按原图核实缺失事实、对象及范围')
def rules_card():
    v=box('inner')
    l=col(v,12,8,5)
    l.addLayout(row(iconview('book-open',19),label('标注规范',18),None,small('三项均满足才纳入')))
    for t,desc in RULE_COPY:
        line1=label(desc,16,wrap=True)
        line1.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        l.addLayout(row(label(t,16),line1,gap=12))
    return v

def bring(window):
    if window.isMinimized():
        window.showNormal()
    window.show()
    window.raise_()
    window.activateWindow()


def input_box(value,limit=32):
    v=QLineEdit(value)
    v.setMaxLength(limit)
    v.setClearButtonEnabled(True)
    return v



def confirm(parent,title,message,action):
    d,l=dialog(parent,title,540)
    l.addLayout(row(iconview('info',20),label(title,20),None))
    l.addWidget(label(message,17,wrap=True))
    l.addLayout(row(None,button('取消',d.reject),button(action,d.accept,kind='primary')))
    return d.exec_()==QDialog.Accepted

def help_flow(parent):
    d,l=dialog(parent,'使用流程',770)
    l.addLayout(row(iconview('book-open',24),label('三人协同标注流程',22),None,small('SNUS   /   V6')))
    for title,desc in (
        ('启动顺序','先由标注员 C 生成组码，选好输出文件并启动接收，再连接 B、A。三台电脑使用同一组码和端口。'),
        ('组网','标注员 A 填 B 的地址，标注员 B 填 C 的地址。B 和 C 需允许专用网络上的 TCP 入站。手动填写本机所在网卡的 IPv4 地址。'),
        ('独立标注','标注员 A 加载目录，标注员 B 仅看原图。可按 Win + H 听写。修改文字后重新核对三项，提交成功后自动切图。'),
        ('人工初稿','标注员 C 对照图像，合并两份人工描述并锁定初稿。无法确认的事实直接略去。'),
        ('模型辅助','仅在终审端主动确认后才调用 GPT-4o。也可直接使用人工稿。模型只接收处理过的图像和模型生成的清单。'),
        ('编辑保存','拖动句首抓手或双击插入整句，核对后保存。没有合格信息可跳过该图。保存后可查看来源、锁定稿和编辑记录。'),
        ('恢复进度','每批使用独立的组码。保留原图、组码及本机缓存，在同一电脑以原角色连接即可续标。三端请保持在线直至终审结束。'),
        ('单机联调','打开三个程序窗口，分别选 C、B、A，均勾选单机联调。使用相同组码和端口，程序将通过本机 TCP 交接。')):
        a=label(title,17)
        a.setFixedWidth(80)
        b=label(desc,16,wrap=True)
        b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        l.addLayout(row(a,b))
    l.addWidget(line())
    l.addLayout(row(None,button('知道了',d.accept,kind='primary')))
    d.resize(775,535)
    d.exec_()

def change_key(parent,s):
    d,l=dialog(parent,'GPT-4o 辅助标注',600)
    l.addLayout(row(iconview('lock-keyhole'),label('OpenAI API Key',19),None,small('仅在本次会话使用')))
    key=QLineEdit()
    key.setEchoMode(QLineEdit.Password)
    key.setPlaceholderText('粘贴新的密钥，留空则关闭模型辅助')
    l.addWidget(key)
    l.addWidget(label('只有你点击请求并确认后，才会发送当前图像。不会发送人工标注。',16,wrap=True))
    l.addLayout(row(None,button('取消',d.reject),button('更新配置',d.accept,kind='primary')))
    if d.exec_():
        s.key=key.text().strip()
        s.changed.emit()
        return True
    return False

def another_output(parent,s):
    name,_=QFileDialog.getSaveFileName(parent,'另存全部已保存记录并继续标注',
        str(s.output.path.parent/'SNUS_annotations_new.json'),'JSON (*.json)',options=QFileDialog.DontConfirmOverwrite)
    if name:
        if not name.lower().endswith('.json'):name+='.json'
        if Path(name).exists():
            explain(parent,'请选择新文件','另存为不会覆盖已有文件。')
            return
        try:
            s.set_output(name)
        except Exception as e:
            explain(parent,'写入失败',str(e))
