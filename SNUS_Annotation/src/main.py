"""SNUS Windows workstations. Each instance is one real network peer."""
import ipaddress
import os
import sys
import traceback
from pathlib import Path
from PyQt5.QtCore import QStandardPaths
from PyQt5.QtNetwork import QNetworkInterface
from PyQt5.QtWidgets import QMessageBox
from ui_common import *
from station import Station
from snus_workflow import Workflow
from lan import generate_code,valid_code
from settings import last_role,remember

def address(value):
    try:
        ip=ipaddress.IPv4Address(value.strip())
        if any(ip in ipaddress.IPv4Network(net) for net in (
                '10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8','169.254.0.0/16')):
            return str(ip)
    except ValueError:
        pass
    return ''

def local_addresses():
    ips=[a.toString() for a in QNetworkInterface.allAddresses()]
    return sorted(set(ip for ip in ips if address(ip) and not ip.startswith('127.')),
                  key=lambda x:(x.startswith('169.'),not x.startswith('192.168.'),x))

def data_root():
    return Path(os.getenv('LOCALAPPDATA') or QStandardPaths.writableLocation(
        QStandardPaths.AppLocalDataLocation))/'SNUS'/'AnnotationV6'

def entry(hint,size=64):
    w=QLineEdit()
    w.setMaxLength(size)
    w.setPlaceholderText(hint)
    return w

class Lobby(QMainWindow):
    def __init__(self,root=None):
        super().__init__()
        self.root=Path(root or data_root())
        self.setWindowTitle('SNUS   /   安全场景人机协同标注系统')
        self.setWindowIcon(QIcon(logo(64)))
        self.setMinimumSize(952,620)
        self.role=None
        self.session=None
        self.station=None
        self.closing=False
        self.pending_images=None
        self.output=''
        self.ips=local_addresses()
        self.folder=None
        self.normal_ip=self.ips[0] if self.ips else ''
        self.peers=['','','']
        self.names=list(ROLES)
        self.working_code=''
        frame=QWidget()
        frame.setObjectName('central')
        self.setCentralWidget(frame)
        rootbox=col(frame,0,0,0)
        self.loop=QCheckBox('单机联调')
        self.loop.setToolTip('使用本机的三个独立进程，地址自动填写，仍通过 TCP 交接。')
        self.loop.toggled.connect(self.address_mode)
        rootbox.addWidget(masthead('安全场景人机协同标注系统',small('V6'),line(True),
                                   self.loop,line(True),button('使用流程',lambda:help_flow(self),'book-open','ghost')))
        main=QWidget()
        rootbox.addWidget(main,1)
        layout=col(main,20,12,10)
        self.heading=label('配置工作站',23)
        self.summary=label('等待组网',17)
        self.reopen=button('恢复上次配置',self.recall,'clock-3','ghost')
        layout.addLayout(row(self.heading,self.reopen,None,iconview('panels-top-left',20),self.summary))
        panes=row(gap=16)
        layout.addLayout(panes,1)
        settings=box('paper')
        panes.addWidget(settings,54)
        form=col(settings,18,14,9)
        self.duty=small('')
        form.addLayout(row(iconview('user-round',20),label('选择本机角色',19),None,self.duty))
        self.roles=QButtonGroup(self)
        choices=row(gap=9)
        for i,name in enumerate(ROLES):
            b=button(name,lambda k=i:self.choose(k),kind='role')
            b.setCheckable(True)
            self.roles.addButton(b,i)
            choices.addWidget(b,1)
        form.addLayout(choices)
        form.addWidget(line())
        form.addLayout(row(iconview('panels-top-left'),label('连接设置',19),None,small('TCP   /   IPv4')))
        fields=QGridLayout()
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(8)
        fields.setContentsMargins(0,0,0,0)
        fields.setColumnStretch(1,1)
        form.addLayout(fields)
        self.name=entry('姓名或标注编号',32)
        self.ip=entry('本地网卡 IPv4 地址',15)
        self.ip.setToolTip('本机可用地址\n'+'\n'.join(self.ips))
        self.port=QSpinBox()
        self.port.setRange(1024,65535)
        self.port.setValue(51820)
        self.port.setFixedWidth(85)
        self.port.setButtonSymbols(QSpinBox.NoButtons)
        self.peer=entry('下一台电脑的局域网地址',15)
        self.peer_label=label('')
        self.api_label=label('OpenAI API Key')
        self.api=entry('可选，仅终审端使用',1024)
        self.api.setEchoMode(QLineEdit.Password)
        self.code=entry('粘贴终审端提供的组码',120)
        self.code.setEchoMode(QLineEdit.Password)
        self.code.setStyleSheet('font-size:15px')
        self.newcode=button('生成',self.new_code)
        self.copycode=button('复制',self.copy_code)
        for i,(title,w) in enumerate(((label('标注姓名'),self.name),
                  (label('本机 IP'),row(self.ip,label('端口'),self.port)),
                  (self.peer_label,self.peer),(self.api_label,self.api),
                  (label('工作组码'),row(self.code,self.newcode,self.copycode)))):
            fields.addWidget(title,i,0)
            if isinstance(w,QWidget):fields.addWidget(w,i,1)
            else:fields.addLayout(w,i,1)
        self.hint=label('',16,wrap=True)
        self.hint.setMinimumHeight(38)
        form.addWidget(self.hint)
        form.addStretch(1)
        self.connect_btn=button('连接',self.toggle,'arrow-right','primary')
        form.addWidget(self.connect_btn)
        status=box('paper')
        panes.addWidget(status,46)
        right=col(status,18,14,9)
        self.count=label('0 / 3',19)
        right.addLayout(row(iconview('users-round'),label('工作组状态',19),None,self.count))
        self.cards=[]
        for i,title in enumerate(('独立初标','独立标注','人工终审')):
            card=box()
            cl=col(card,12,8,5)
            name=label('',17)
            state=small('等待连接')
            detail=small('')
            detail.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            cl.addLayout(row(iconview(('images','pencil-line','file-check-2')[i],18),name,None,state))
            cl.addWidget(detail)
            right.addWidget(card,1)
            self.cards.append((name,state,detail))
        right.addWidget(line())
        self.fio=button('加载图像集',self.select_file,'images','quiet')
        self.resume=button('接续',self.existing,'file-text','quiet')
        self.history_btn=button('已存记录',self.history,'clock-3')
        files=row(self.fio,self.resume,self.history_btn)
        files.setStretch(0,1)
        right.addLayout(files)
        self.dest=small('')
        self.dest.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        right.addWidget(self.dest)
        self.enter=button('进入标注工作台',self.open_station,'arrow-right','primary')
        right.addWidget(self.enter)
        foot=box('base')
        self.note=label('',16)
        self.note.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        f=row(iconview('info',18),self.note)
        f.setStretch(1,1)
        col(foot,20,10,0).addLayout(f)
        rootbox.addWidget(foot)
        self.choose(A)
        area=self.screen().availableGeometry()
        self.resize(max(960,min(1080,area.width()-56)),max(660,min(740,area.height()-62)))

    def choose(self,idx):
        if self.session:return
        if self.role is not None:
            self.names[self.role]=self.name.text().strip() or ROLES[self.role]
            if not self.loop.isChecked():
                self.peers[self.role]=self.peer.text()
                self.normal_ip=self.ip.text()
        self.role=idx
        self.roles.button(idx).setChecked(True)
        self.name.setText(self.names[idx])
        self.duty.setText(('独立初标','独立标注','人工终审')[idx])
        self.peer_label.setText('标注员 B 的 IP' if idx==A else '标注员 C 的 IP')
        for w in (self.peer_label,self.peer):w.setVisible(idx!=C)
        for w in (self.api_label,self.api,self.newcode):w.setVisible(idx==C)
        if idx!=C:self.api.clear()
        self.address_mode(self.loop.isChecked(),True)
        self.hint.setText(('填写标注员 B 的地址。从终审端获取组码，连接后即可提交图像。',
                           '只需填写标注员 C 的地址。收到的初标文本已加密，本机仅显示原图。',
                           '新批次请生成并保管组码，发送给另两位标注员。API 密钥仅在本次会话使用。')[idx])
        self.reopen.setVisible(bool(last_role(self.root,idx)))
        self.refresh()

    def address_mode(self,local,reset=False):
        if self.role is None:return
        if local and not reset:
            self.normal_ip=self.ip.text()
            self.peers[self.role]=self.peer.text()
        self.ip.setReadOnly(local)
        self.peer.setReadOnly(local)
        self.ip.setText(f'127.0.0.{self.role+1}' if local else self.normal_ip)
        self.peer.setText(f'127.0.0.{self.role+2}' if local and self.role<C else self.peers[self.role])

    def new_code(self):
        if self.session:return
        if self.code.text() and not confirm(self,'创建新工作组','新组码将开始独立批次。旧任务保留在本机，请先妥善保存原组码。','新建'):return
        self.code.setText(generate_code())
        if self.output and Path(self.output).exists():self.output=''
        self.refresh()
        self.info('组码已生成。请点击“复制”并通过可信渠道发给标注员 A 和标注员 B。')

    def copy_code(self):
        code=self.code.text().strip()
        if not valid_code(code):
            self.info('请先填写完整组码。')
            return
        QApplication.clipboard().setText(code)
        self.info('工作组码已复制。请仅分享给同组标注员，勿发送 OpenAI 密钥。')

    def recall(self):
        last=last_role(self.root,self.role)
        if self.session or not last:return
        self.loop.setChecked(last['loop'])
        self.ip.setText(last['local'])
        self.peer.setText(last['peer'])
        self.port.setValue(last['port'])
        self.name.setText(last['name'])
        self.code.setText(last['code'])
        if self.role==C:self.output=last['output']
        if self.role==A:self.pending_images=None
        self.refresh()
        self.info('已恢复上次组码与地址。连接后自动读取本机任务，API 密钥需重新填写。')

    def existing(self):
        path,_=QFileDialog.getOpenFileName(self,'接续本工作组 JSON',self.output,'JSON (*.json)')
        if path:
            self.output=path
            self.refresh()

    def load_folder(self,folder,samples,skipped):
        if self.session:
            self.session.load_folder(folder,samples,skipped)
        else:
            self.pending_images=(folder,samples,skipped)
        self.refresh()

    def select_file(self):
        if self.role==A:
            import_images(self,self)
        elif self.role==C:
            if self.session:
                another_output(self,self.session)
                self.output=str(self.session.output.path)
                self.store_preferences()
                self.refresh()
                return
            base=Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))
            path,_=QFileDialog.getSaveFileName(self,'选择新标注文件',str(base/'SNUS_annotations.json'),
                            'JSON (*.json)',options=QFileDialog.DontConfirmOverwrite)
            if path:
                if not path.lower().endswith('.json'):path+='.json'
                if Path(path).exists():
                    explain(self,'文件已存在','如需继续同组任务，请选择“接续”。新文件请使用不同名称。')
                    return
                self.output=path
                self.refresh()

    def info(self,text):
        self.note.setText(text)
        self.note.setToolTip(text)

    def refresh(self):
        s=self.session
        role=self.role
        live=bool(s)
        ready=bool(s and s.ready)
        self.heading.setText('工作组已连接' if ready else ('正在组网' if live else '配置工作站'))
        for w in (*self.roles.buttons(),self.name,self.ip,self.port,self.peer,self.code,self.newcode,self.loop):
            w.setEnabled(not live)
        self.reopen.setEnabled(not live)
        self.api.setEnabled(not live)
        self.api.setPlaceholderText('已配置，仅本次使用' if s and s.key else '可选，仅终审端使用')
        self.connect_btn.setText('断开并重新配置' if live else ('连接标注员 B','连接标注员 C','启动接收服务')[role])
        self.summary.setText('三端就绪' if ready else ('等待工作组成员' if live else '等待组网'))
        online=0
        for i,(name,state,description) in enumerate(self.cards):
            on=bool(s and s.is_online(i))
            online+=int(on)
            name.setText(ROLES[i]+('　·　本机' if i==role else ''))
            state.setText('已连接' if on else '等待连接')
            if on:
                meta=s.online[i]
                txt=f"{str(meta.get('name',''))[:10]}   /   {str(meta.get('ip',''))[:15]}    已完成 {meta.get('done',0)} / {meta.get('total',0)}"
            else:
                txt=('载入图像集，独立记录缺失信息','接收原图，独立记录缺失信息','核对人工稿、模型辅助与终审保存')[i]
            description.setText(txt)
            description.setToolTip(txt)
        self.count.setText(f'{online} / 3')
        self.fio.setVisible(role!=B)
        self.fio.setEnabled(not (s and (s.busy or (role==A and s.jobs))))
        self.resume.setVisible(role==C and not s)
        self.history_btn.setVisible(role==C and bool(s and s.saved))
        self.enter.setEnabled(ready and (role!=A or bool(s.jobs)))
        self.enter.setText('返回标注工作台' if self.station else '进入标注工作台')
        if role==A:
            count=len(s.jobs) if s else (len(self.pending_images[1]) if self.pending_images else 0)
            self.fio.setText('图像集   ·   '+str(count)+' 张' if count else '加载图像集')
            self.fio.setIcon(art('images'))
            desc=str(s.folder) if s and s.folder else self.pending_images[0] if self.pending_images else '选择目录，将自动检查子目录中的图像'
        elif role==C:
            self.fio.setIcon(art('save'))
            self.fio.setText('另存为' if s else '选择新标注文件')
            desc=str(s.output.path) if s else self.output or '选择 JSON 输出位置，已有记录请点接续'
        else:
            desc='提交后，原图和两份标注一并发送至终审端'
        self.dest.setText(cropped(desc,35))
        self.dest.setToolTip(desc)
        if ready:
            msg='三端已连接。工作台可并行处理不同图像，请保持连接直到终审结束。'
            if role==A and not s.jobs:msg='请加载图像集，再进入标注工作台。'
        elif s:msg=s.notice or '等待三台工作站完成连接。'
        else:msg='启动顺序建议为标注员 C、标注员 B、标注员 A。三台电脑使用相同的工作组码和 TCP 端口。'
        self.info(msg)

    def store_preferences(self):
        if not self.session:return
        try:
            remember(self.root,self.role,self.working_code,self.name.text().strip(),self.ip.text().strip(),
                     self.peer.text().strip(),self.port.value(),str(self.session.output.path) if self.role==C else '',
                     self.loop.isChecked())
        except OSError:
            self.info('无法记住本组配置，请手动保管组码以便续标。')

    def toggle(self):
        if self.session:
            if self.session.busy:
                self.info('请等待当前任务交接或模型请求完成。')
                return
            if confirm(self,'断开当前工作组','队列和草稿将保存在本机。连接中断时其他工作站会暂停。','断开'):
                self.disconnect_group()
            return
        role=self.role
        local=address(self.ip.text())
        peer=address(self.peer.text()) if role<C else ''
        code=self.code.text().strip()
        if not local or (role<C and (not peer or peer==local)):
            self.info('请填写有效的局域网 IPv4 地址，下一台地址必须与本机不同。')
            return
        if not self.name.text().strip():
            self.info('请填写本机标注员的姓名或编号。')
            return
        if not valid_code(code):
            self.info('请在终审端生成工作组码，复制给标注员 A 和 B。')
            return
        if role==C and not self.output:
            self.select_file()
            if not self.output:return
        s=None
        try:
            s=Workflow(role,self.name.text().strip(),local,peer,self.port.value(),code,self.root,
                       self.api.text().strip(),self.output if role==C else None)
            if role==A and self.pending_images:
                folder,samples,skip=self.pending_images
                if s.jobs:
                    if (Path(folder)!=s.folder or [x.relative for x in samples]!=[x.sample.relative for x in s.jobs]):
                        raise ValueError('此组已有图像集，请恢复原配置或换用新组码。')
                else:s.load_folder(folder,samples,skip)
                self.pending_images=None
            self.session=s
            self.working_code=code
            s.changed.connect(self.refresh)
            s.start()
            self.api.clear()
            self.refresh()
            self.store_preferences()
        except Exception as exc:
            if s:s.close()
            self.session=None
            self.refresh()
            explain(self,'无法加入工作组',str(exc))

    def history(self):
        if self.session and self.role==C:
            if not self.station:self.station=Station(self,C)
            self.station.history()

    def open_station(self):
        if not self.session or not self.session.ready:return
        if self.role==A and not self.session.jobs:return
        if not self.station:self.station=Station(self,self.role)
        bring(self.station)
        self.hide()

    def disconnect_group(self):
        if not self.session:return
        self.store_preferences()
        self.session.changed.disconnect(self.refresh)
        self.session.close()
        self.session=None
        self.working_code=''
        if self.station:
            self.station.hide()
            self.station.deleteLater()
            self.station=None
        self.reopen.setVisible(bool(last_role(self.root,self.role)))
        self.refresh()

    def closeEvent(self,event):
        if self.session:
            if self.session.busy:
                self.info('请等待交接或模型请求完成再退出。')
                event.ignore()
                return
            if not self.session.flush() or not confirm(self,'退出工作组','退出会暂停本组协作。队列和草稿保存在本机，可用原组码和角色恢复。','退出'):
                event.ignore()
                return
        self.closing=True
        self.disconnect_group()
        event.accept()


def main():
    if '--self-check' in sys.argv:
        os.environ['QT_QPA_PLATFORM']='offscreen'
        sys.modules['main']=sys.modules[__name__]
    app=application()
    app.setApplicationName('SNUS Annotation')
    app.setWindowIcon(QIcon(logo(64)))
    def report(kind,value,tb):
        if sys.stderr:traceback.print_exception(kind,value,tb)
        QMessageBox.critical(None,'SNUS','操作未完成，请检查配置、可用磁盘空间及文件权限。\n错误类型　'+kind.__name__)
    if '--self-check' in sys.argv:
        from selfcheck import run
        return run(app)
    sys.excepthook=report
    w=Lobby()
    for idx,letter in enumerate('ABC'):
        if '--role='+letter in sys.argv:w.choose(idx)
    if '--local' in sys.argv:w.loop.setChecked(True)
    w.show()
    return app.exec_()

if __name__=='__main__':
    sys.exit(main())
