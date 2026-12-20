"""Single-role annotation and review workbench."""
from ui_common import *

class Station(QMainWindow):
    def __init__(self,lobby,role):
        super().__init__()
        self.lobby=lobby
        self.session=lobby.session
        self.role=role
        self.current=None
        self.screen_key=None
        self.setWindowTitle('SNUS   /   '+ROLES[role]+'　·　局域网工作组')
        self.setWindowIcon(QIcon(logo(48)))
        self.setMinimumSize(1000,600)
        frame=QWidget()
        frame.setObjectName('central')
        self.setCentralWidget(frame)
        root=col(frame,0,0,0)
        member=small(self.session.names[role][:10])
        member.setToolTip(self.session.names[role])
        file_tools=[]
        if role==C:
            file_tools=[button('另存为',lambda:another_output(self,self.session),'save','quiet')]
            self.session.write_failed.connect(self.failed)
        self.file_tools=file_tools
        root.addWidget(masthead(ROLES[role]+' 工作台',iconview('user-round',18),member,line(True),*file_tools,
              button('使用流程',lambda:help_flow(self),'circle-help','ghost'),
              button('工作组',lambda:bring(lobby),'panels-top-left','quiet')))
        band=box('tabbar')
        tasks=row(gap=0)
        self.steps=[]
        for i,title in enumerate(STEPS):
            section=label(title,18)
            section.setAlignment(Qt.AlignCenter)
            section.setFixedHeight(43)
            section.setStyleSheet('font-size:18px; background:#e2e2e2; border-bottom:3px solid black;' if i==role else 'font-size:18px;')
            self.steps.append(section)
            tasks.addWidget(section,1)
        col(band,0,0,0).addLayout(tasks)
        root.addWidget(band)
        self.body=QVBoxLayout()
        self.body.setContentsMargins(16,14,16,14)
        root.addLayout(self.body,1)
        bar=box('base')
        self.status=small('')
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.net=label('',16)
        self.source_tag=small('')
        foot=row(iconview('panels-top-left',17),self.net,line(True),self.status,
                 line(True),self.source_tag)
        foot.setStretch(3,1)
        col(bar,18,9,0).addLayout(foot)
        root.addWidget(bar)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.default_note)
        self.session.changed.connect(self.refresh)
        area=self.screen().availableGeometry()
        self.resize(min(1360,area.width()-32),min(900,area.height()-54))
        self.refresh()
        QShortcut(QKeySequence('F11'),self,activated=lambda:self.big() if self.current is not None and self.session.ready else None)
        QShortcut(QKeySequence('Ctrl+S'),self,activated=self.temp_save)

    def closeEvent(self,event):
        if not self.lobby.closing:
            bring(self.lobby)
        event.accept()

    @property
    def job(self):
        return self.session.jobs[self.current]

    @property
    def sample(self):
        return self.job.sample

    def failed(self,reason):
        explain(self,'本地保存失败',reason+'\n请检查磁盘空间或写入权限。')

    def notify(self,text):
        self.status.setText(text)
        self.timer.start(5500)

    def default_note(self):
        if not self.session.ready:
            self.status.setText('等待自动重连，草稿已保留。')
        elif self.current is not None and self.job.error:
            self.status.setText(self.job.error)
        elif self.current is not None and (self.job.sending or self.job.in_api):
            self.status.setText('交接中，等待送达确认…' if self.role<C else '正在请求 GPT-4o…')
        else:
            self.status.setText((self.session.last_message[self.role] if self.current is None else '') or
                ('独立标注阶段仅显示本人的记录。' if self.role<C else '只记录能够在图像中核实的缺失信息。'))

    def temp_save(self):
        if self.current is not None and not self.job.in_api and not self.job.sending:
            if self.role==C and self.job.stage in ('review','compose','human'):
                self.record_edit(self.job,'暂存草稿')
            if self.session.persist(self.job):self.notify('草稿已写入本机。')

    def refresh(self):
        s=self.session
        role=self.role
        for tool_btn in self.file_tools:
            tool_btn.setEnabled(not s.busy)
        self.source_tag.setText('SNUS   /   中文标注')
        self.source_tag.setToolTip(str(s.folder or ''))
        if role==C:
            self.source_tag.setText('JSON  ·  '+(cropped(s.output.path.name,18) if s.output else '尚未指定'))
            self.source_tag.setToolTip(str(s.output.path if s.output else ''))
        q=s.queue(role)
        if getattr(self,'seen_generation',None)!=s.generation:
            self.current=None
            self.seen_generation=s.generation
        if self.current not in q:
            self.current=q[0] if q else None
        stage=self.job.stage if role==C and self.current is not None else ''
        active=role if role<C else {'human':2,'prepare':2,'compose':3,'review':4}.get(stage,5 if s.saved else 2)
        for i,step in enumerate(self.steps):
            step.setStyleSheet('font-size:18px; background:#e2e2e2; border-bottom:3px solid black;' if i==active else 'font-size:17px;')
        self.net.setText('待办   '+str(len(q))+' 张' if s.ready else '工作组暂停')
        key=(s.generation,s.ready,self.current,stage,self.job.submitted if self.current is not None else False,s.all_done,bool(s.saved) if role==C and not q else False)
        if self.screen_key!=key:
            self.timer.stop()
            self.screen_key=key
            if self.body.count():
                old=self.body.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            wrap=QWidget()
            self.body.addWidget(wrap)
            if s.recovery_required:
                self.waiting(wrap,'本地缓存需要恢复','JSON 已保存，请检查磁盘后断开并用原配置重新连接。','panels-top-left')
            elif not s.ready:
                self.waiting(wrap,'组网已暂停','成员离线，草稿与队列已保留。网络恢复后自动继续。','panels-top-left')
            elif not q:
                done=s.all_done
                msg=('初标已送达，请保持在线直至终审结束。','独立标注已送达，请保持在线直至终审结束。',f'已保存 {len(s.saved)} 条记录，可查看本次记录。')[role]
                self.waiting(wrap,'本环节已完成' if done else '等待 '+LETTERS[role-1]+' 端提交',
                             msg if done else '新任务送达后会自动显示，无需刷新。','check-check' if done else 'clock-3')
            else:
                self.draw_workspace(wrap,q)
        if s.ready and q:
            if tuple(q)!=self.queue_order:
                self.show_strip(q)
            missing=self.viewer.pic.isNull()
            self.sheet.setEnabled(not self.job.sending and not self.job.in_api and not missing)
            title=self.submit_title
            if role==C and self.job.stage=='review':
                title=('确认跳过并继续' if self.job.skipped else '保存并继续') if s.output else '选择文件并保存'
            if stage=='prepare':
                if self.job.in_api:
                    title='正在请求模型…'
                    note='正在生成清单和候选描述，请稍候。'
                elif self.job.error:
                    title='重试 GPT-4o'
                    note=self.job.error
                else:
                    note='密钥已配置。也可以直接使用人工稿。' if s.key else '未配置密钥，可直接使用人工稿。'
                self.assist_note.setText(note)
            elif self.job.error:
                title='重试交接' if role<C else '重试保存'
            if self.job.sending:
                title='等待送达…' if role<C else '正在保存…'
            if missing:
                title='无法读取图像'
            self.submit.setText(title)
        if not self.timer.isActive() or not s.ready or (self.current is not None and (self.job.error or self.job.sending)):
            self.default_note()

    def waiting(self,wrap,title,detail,icon):
        l=col(wrap,0,0,0)
        paper=box('paper')
        l.addWidget(paper,1)
        body=col(paper,24,22,16)
        body.addStretch(1)
        body.addLayout(row(None,iconview(icon,42),None))
        body.addLayout(row(None,label(title,24),None))
        body.addLayout(row(None,label(detail,18),None))
        if not self.session.ready:
            b=button('返回控制台',lambda:bring(self.lobby),'panels-top-left','primary')
        elif self.role==C and self.session.saved:
            b=button('查看保存记录',self.history,'file-check-2','primary')
        else:
            b=button('查看工作组',lambda:bring(self.lobby),'panels-top-left')
        body.addLayout(row(None,b,None))
        body.addStretch(1)

    def draw_workspace(self,wrap,q):
        panels=row(gap=14)
        wrap.setLayout(panels)
        paper=box('paper')
        left=col(paper,14,12,11)
        self.viewer=Photo(pix(self.sample),self.big)
        image_title=label(('' if self.session.folder else 'ID   ')+cropped(self.sample.number,22),17)
        image_title.setToolTip(self.sample.number)
        image_title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        header=row(iconview('image',21),label('场景图像',19),line(True),
              image_title,tool('zoom-out','缩小',lambda:self.viewer.adjust(.8)),
              tool('zoom-in','放大',lambda:self.viewer.adjust(1.25)),tool('focus','适应窗口',self.viewer.fit),
              button('查看大图',self.big,'maximize-2','ghost'))
        header.setStretch(3,1)
        left.addLayout(header)
        left.addWidget(self.viewer,1)
        left.addWidget(rules_card())
        self.queue_count=small('')
        left.addLayout(row(iconview('rows-3'),label('本机待办',18),self.queue_count,None,
                         button('已存记录',self.history,'file-check-2','ghost') if self.role==C else small('送达后自动切图')))
        self.strip=row()
        left.addLayout(self.strip)
        self.show_strip(q)
        panels.addWidget(paper,51)
        pane=QScrollArea()
        pane.setFrameShape(QFrame.NoFrame)
        pane.setWidgetResizable(True)
        pane.setMinimumWidth(434)
        pane.setStyleSheet('QScrollArea {background:transparent;}')
        pane.viewport().setAutoFillBackground(False)
        self.sheet=box('paper')
        self.form=col(self.sheet,16,13,9)
        if self.role<C:
            self.independent()
        elif self.job.stage=='human':
            self.human()
        elif self.job.stage=='prepare':
            self.prepare()
        elif self.job.stage=='compose':
            self.compose()
        else:
            self.review()
        self.submit_title=self.submit.text()
        pane.setWidget(self.sheet)
        self.sheet.setAutoFillBackground(False)
        self.pane=pane
        panels.addWidget(pane,49)

    def page(self,step):
        self.page_start=max(0,self.page_start+3*step)
        self.show_strip(self.queue_order,self.page_start)

    def show_strip(self,q,start=None):
        # Append arrivals without rebuilding a colleague's active text editor.
        self.queue_order=tuple(q)
        self.queue_count.setText(f'共 {len(q)} 张')
        strip=self.strip
        while strip.count():
            child=strip.takeAt(0).widget()
            if child:
                child.hide()
                child.deleteLater()
        self.page_start=(q.index(self.current)//3)*3 if start is None else min(start,((len(q)-1)//3)*3)
        first=self.page_start
        if len(q)>3:
            self.queue_count.setText(f'{first+1}–{min(first+3,len(q))} / {len(q)}')
            prev=tool('chevron-left','上一页',lambda:self.page(-1))
            prev.setEnabled(first>0)
            strip.addWidget(prev)
        visible=q[first:first+3]
        for i in visible:
            sample=self.session.jobs[i].sample
            title=cropped(sample.title,9) if self.session.folder else sample.number
            b=button('  '+title,lambda n=i:self.choose_job(n),kind='sample',compact=True)
            b.setToolTip(sample.number)
            b.setIcon(QIcon(pix(sample,True)))
            b.setIconSize(QSize(65,50))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setChecked(self.current==i)
            b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            b.setFixedHeight(64)
            strip.addWidget(b,1)
        if len(visible)<3:
            strip.addStretch(3-len(visible))
        if len(q)>3:
            nxt=tool('chevron-right','下一页',lambda:self.page(1))
            nxt.setEnabled(first+3<len(q))
            strip.addWidget(nxt)

    def choose_job(self,i):
        if self.current is not None and self.job.sending:
            self.show_strip(self.session.queue(self.role))
            self.notify('当前任务正在交接，请稍候。')
            return
        elif i in self.session.queue(self.role):
            self.current=i
        self.screen_key=None
        self.refresh()

    def section(self,icon,name,*tools):
        self.form.addLayout(row(iconview(icon,20),label(name,19),None,*tools))

    def edit_controls(self,cap):
        def voice():
            cap.setFocus()
            self.notify('已定位到输入框。请按 Win + H 使用系统听写，完成后请核对转写内容。')
        mic=button('语音输入   Win + H',voice,'mic','ghost')
        mic.setToolTip('定位输入框，再按 Win + H 打开系统听写')
        return row(button('撤销',cap.undo,kind='ghost'),
                   button('重做',cap.redo,kind='ghost'),line(True),mic,gap=4)

    def verify(self,stored):
        self.ticks=[]
        cnt=small('')
        self.section('list-checks','提交前核对',cnt)
        def update():
            stored[:]=[b.isChecked() for b in self.ticks]
            cnt.setText(f'{sum(stored)} / 3')
            self.session.touch(self.job)
        for index,title in enumerate(CHECKS):
            check=QCheckBox(title)
            check.setChecked(stored[index])
            self.ticks.append(check)
            check.toggled.connect(update)
            self.form.addWidget(check)
        update()

    def independent(self):
        j=self.job
        idx=self.role
        self.section('user-round','独立标注',small('仅本人可见'))
        self.form.addWidget(line())
        self.form.addWidget(label('请独立描述图中缺失的对象、属性或关系。无法确认的内容直接略过。',17,wrap=True))
        text=self.caption=editor(j.texts[idx],True)
        if j.submitted:
            text.setReadOnly(True)
            self.form.addWidget(label('提交内容已锁定，可安全重试确认送达。',16,wrap=True))
        text.setPlaceholderText('输入中文否定描述，每个句子写清对象和范围。')
        self.section('square-pen','中文否定描述',self.edit_controls(text))
        self.form.addWidget(text,1)
        counter=small('')
        self.form.addLayout(row(small('可使用键盘或系统听写录入'),None,counter))
        self.form.addWidget(line())
        self.verify(j.checks[idx])
        for c in self.ticks:c.setEnabled(not j.submitted)
        def update():
            if j.texts[idx]!=text.toPlainText():
                for c in self.ticks:c.setChecked(False)
                j.texts[idx]=text.toPlainText()
                self.session.touch(j)
            counter.setText(str(len(j.texts[idx].strip()))+' 字')
        text.textChanged.connect(update)
        update()
        self.form.addWidget(line())
        def submit():
            if len(j.texts[idx])>MAX_TEXT:
                self.notify('每条独立标注请控制在 12000 字以内。')
                return
            if not all(j.checks[idx]):
                self.notify('请完成三项核对后再提交。')
                return
            if not j.texts[idx].strip():
                d,l=dialog(self,'提交空记录',480)
                l.addWidget(label('确认没有符合规范的缺失信息？图像仍会进入下一环节。',17,wrap=True))
                l.addLayout(row(None,button('返回',d.reject),button('提交空记录',d.accept,kind='primary')))
                if d.exec_()!=QDialog.Accepted:return
            if not self.session.send(idx,self.current):
                self.notify('当前无法提交，请检查工作组状态。')
        self.submit=button('发送给 '+LETTERS[idx+1]+' 并继续',submit,'arrow-right','primary')
        self.form.addLayout(row(button('暂存草稿',self.temp_save,'save'),None,self.submit))

    def switch(self,step):
        if self.current is not None and self.session.ready and not self.job.sending:
            self.job.stage=step
            self.job.error=''
            self.session.persist(self.job)
            self.session.changed.emit()

    def human(self):
        j=self.job
        self.section('users-round','核对人工标注',small('模型尚未调用'))
        self.form.addWidget(label('两份独立标注按随机顺序展示。核对所指对象，合并重复信息。',16,wrap=True))
        self.caption=cap=CaptionEditor(j.final,lambda item:self.pick_initial(j,item))
        cap.setPlaceholderText('双击或拖动上方语句，或自行输入。无法核实的内容直接略过。')
        self.candidates(j,cap)
        self.section('square-pen','人工初稿',self.edit_controls(cap))
        self.form.addWidget(cap,2)
        cap.setMinimumHeight(104)
        cap.textChanged.connect(lambda:self.draft_changed(j,cap))
        self.form.addWidget(small('锁定后保留原稿，可在下一步编辑终稿。'))
        def lock():
            if not j.final.strip() and not confirm(self,'锁定空稿','两份人工标注中均没有可保留的内容吗？','确认锁定'):return
            self.session.lock(j)
        self.submit=button('锁定人工稿并继续',lock,'lock-keyhole','primary')
        self.form.addLayout(row(button('暂存草稿',self.temp_save,'save'),None,self.submit))

    def pick_initial(self,j,item):
        j.initial_picks.append(dict(item))
        self.record_edit(j,'人工合并 · 插入文本 '+str(item['slot']))
        self.session.touch(j)

    def prepare(self):
        j=self.job
        s=self.session
        self.section('bot','GPT-4o 辅助标注',button('密钥设置',lambda:change_key(self,s),'lock-keyhole','ghost'))
        self.form.addWidget(line())
        self.section('file-check-2','已锁定的人工稿',small('只读'))
        c=editor(j.locked or '无符合条件的描述')
        c.setMinimumHeight(85)
        self.form.addWidget(c,1)
        for icon,title,message in (
            ('list-tree','缺失信息清单','基于图像复查缺失对象、属性和关系，辅助发现遗漏。'),
            ('file-text','中文候选描述','根据模型清单撰写段落，与两份人工标注随机排列，隐藏来源。')):
            card=box()
            body=col(card,12,11,6)
            body.addLayout(row(iconview(icon,18),label(title,18),None))
            body.addWidget(label(message,16,wrap=True))
            self.form.addWidget(card)
        self.form.addWidget(label('使用模型将向 OpenAI 发送处理过的当前图片及模型清单，可能产生费用。人工标注留在工作组内。',16,wrap=True))
        self.assist_note=label('',16,wrap=True)
        self.form.addWidget(self.assist_note)
        self.form.addStretch()
        def ask():
            if not s.key and not change_key(self,s):return
            if not s.key:return
            if not confirm(self,'请求 GPT-4o 建议','仅处理当前图片，调用两次 OpenAI API，按账户计费。第一次发送去除元数据的图像，第二次发送模型清单。是否继续？','发送当前图片'):return
            if not s.ask_model(j):self.notify('请确认连接状态、密钥与当前任务。')
        self.submit=button('请求 GPT-4o 建议',ask,'bot','primary')
        self.form.addLayout(row(button('仅人工终审',lambda:s.manual(j)),None,self.submit))

    def candidates(self,j,cap):
        self.source_lists=[]
        for k,content in enumerate(j.anonymous_texts(),1):
            card=box('inner')
            body=col(card,11,7,2)
            body.addLayout(row(iconview('file-text',17),label('标注文本  '+str(k),17),None))
            if content.strip():
                sentences=SentenceList(content,k,cap)
                sentences.setMinimumHeight(58)
                sentences.setMaximumHeight(114 if j.stage=='human' else 84)
                body.addWidget(sentences)
                self.source_lists.append(sentences)
            else:
                empty=label('没有符合条件的描述',16)
                empty.setMinimumHeight(50)
                body.addWidget(empty)
            self.form.addWidget(card)

    def show_checklist(self):
        j=self.job
        if not j.model_result:return
        d,l=dialog(self,'缺失信息清单',645)
        d.resize(645,475)
        l.addLayout(row(iconview('list-tree'),label('GPT-4o 核查清单',20),None,small('仅供参考')))
        for k,title in [('objects','缺失对象'),('attributes','缺失属性'),('relationships','缺失关系')]:
            l.addWidget(label(title,17))
            l.addWidget(editor(j.model_result['missing_information'][k]),1)
        l.addLayout(row(small('需由终审员对照原图逐项确认。'),None,button('关闭',d.accept,kind='primary')))
        d.exec_()

    def record_edit(self,j,action):
        if j.edits and j.edits[-1]['text']==j.final:return
        j.edits.append({'action':action,'text':j.final})

    def draft_changed(self,j,cap):
        val=cap.toPlainText()
        if j.final!=val:
            j.final=val
            self.session.touch(j)
            j.final_checks[:]=[False]*3
            j.skipped=False
            j.error=''
            if j.stage=='review':
                for chk in self.ticks:chk.setChecked(False)
                self.submit.setText('保存并继续' if self.session.output else '选择文件并保存')

    def compose(self):
        j=self.job
        self.section('clipboard-list','匿名候选文本',small('来源已隐藏'))
        self.form.addWidget(label('拖动句首抓手或双击插入整句。也可以选择局部文字复制。',16,wrap=True))
        def picked(item):
            j.picks.append(dict(item))
            self.session.touch(j)
            self.record_edit(j,'插入候选 '+str(item['slot']))
        cap=self.caption=CaptionEditor(j.final,picked)
        cap.setPlaceholderText('拖入可核实的句子，也可直接输入。删除重复，核对对象及否定范围。')
        cap.setMinimumHeight(100)
        cap.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
        self.candidates(j,cap)
        self.section('square-pen','终稿编辑',self.edit_controls(cap))
        self.form.addWidget(cap,2)
        cap.textChanged.connect(lambda:self.draft_changed(j,cap))
        def advance():
            self.record_edit(j,'提交终审核对')
            self.switch('review')
        def use_draft():
            if not j.locked:
                self.notify('人工初稿为空。')
                return
            if cap.toPlainText().strip() and not confirm(self,'载入锁定稿','使用人工初稿替换编辑区现有内容？','载入'):return
            cap.selectAll()
            cap.insertPlainText(j.locked)
            self.record_edit(j,'使用人工初稿')
        self.submit=button('进入终审',advance,'arrow-right','primary')
        self.form.addLayout(row(button('载入人工稿',use_draft,'file-text','ghost'),
                                button('暂存',self.temp_save,'save','ghost'),None,self.submit))

    def review(self):
        j=self.job
        self.section('clipboard-check','人工终审',button('查看模型清单',self.show_checklist,'list-tree','ghost') if j.model_result else small('仅人工核验'))
        self.form.addWidget(line())
        self.form.addWidget(label('逐句对照原图。检查指代、数量和否定范围，删除重复或无法确认的内容。',17,wrap=True))
        cap=self.caption=editor(j.final,True)
        cap.setPlaceholderText('整图没有符合条件的信息时，留空并点击“跳过此图”。')
        self.section('square-pen','最终中文描述',self.edit_controls(cap))
        self.form.addWidget(cap,1)
        self.verify(j.final_checks)
        self.form.addWidget(line())
        cap.textChanged.connect(lambda:self.draft_changed(j,cap))
        def previous():
            self.record_edit(j,'终审修订')
            j.skipped=False
            self.switch('compose')
        def save(skip=False):
            if j is not self.job or j.sending or not self.session.ready:return
            if skip:
                if j.final.strip():
                    self.notify('已有终稿。若整图没有合格信息，请先清空文本。')
                    return
                d,l=dialog(self,'跳过此图',500)
                l.addWidget(label('确认此图没有符合三项规范的缺失信息？将保留跳过记录，不计入有效标注。',17,wrap=True))
                l.addLayout(row(None,button('返回',d.reject),button('确认跳过',d.accept,kind='primary')))
                if d.exec_()!=QDialog.Accepted:return
            elif not j.final.strip() or not all(j.final_checks):
                self.notify('请填写最终描述并完成三项核对。无合格信息时可跳过此图。')
                return
            j.skipped=skip
            self.record_edit(j,'跳过' if skip else '终审定稿')
            if not self.session.send(C,self.current):self.notify('请检查工作组状态及终稿。')
        self.submit=button('保存并继续',lambda:save(j.skipped),'save','primary')
        self.form.addLayout(row(button('返回编辑',previous,'rotate-ccw','ghost'),button('跳过此图',lambda:save(True),kind='ghost'),None,self.submit))

    def history(self):
        if self.role==C:show_history(self,self.session)

    def record(self,j):
        if self.role!=C or j.owner!=DONE:return
        d,l=dialog(self,'标注回溯',1180)
        available=self.screen().availableGeometry()
        d.resize(max(920,min(1240,available.width()-48)),max(540,min(805,available.height()-68)))
        l.addLayout(row(iconview('file-check-2',25),label('SNUS   /   标注记录回溯',23),line(True),
                        label('图像   '+cropped(j.sample.number,22),18),None,small('已跳过' if j.skipped else '已保存   ·   只读')))
        l.addWidget(line())
        panels=row(gap=15)
        l.addLayout(panels,1)
        left=QVBoxLayout()
        left.setContentsMargins(0,0,0,0)
        left.setSpacing(10)
        pic=Photo(pix(j.sample))
        left.addWidget(pic,1)
        capcard=box('paper')
        capbody=col(capcard,13,12,9)
        capbody.addLayout(row(iconview('clipboard-check'),label('最终中文描述',19),None,small('终审员 C')))
        f=editor(j.final if not j.skipped else '无符合条件的缺失信息，已跳过。')
        f.setFixedHeight(94)
        f.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        capbody.addWidget(f)
        left.addWidget(capcard)
        panels.addLayout(left,47)
        scroll=QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        right=QWidget()
        right.setStyleSheet('QWidget#history{background:#f8f8f8;}')
        right.setObjectName('history')
        layout=col(right,2,1,10)
        scroll.setWidget(right)
        panels.addWidget(scroll,53)
        layout.addLayout(row(iconview('users-round'),label('原始标注及来源',19),None,small('按匿名展示顺序')))
        names={'A':'初标员 A','B':'独立标注员 B','GPT-4o':'GPT-4o 辅助标注'}
        for k,(name,v) in enumerate(zip(j.order,j.anonymous_texts()),1):
            card=box('paper')
            body=col(card,12,9,7)
            body.addLayout(row(label('标注文本  '+str(k),17),line(True),label(names[name],17),None))
            para=editor(v or '本条无合格描述')
            para.setFixedHeight(58 if len(v)<54 else 82)
            para.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            body.addWidget(para)
            if name=='GPT-4o':
                body.addWidget(line())
                for cat,value in zip(('缺失对象','缺失属性','缺失关系'),j.model_preview()[0]):
                    txt=label(value,16,wrap=True)
                    txt.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
                    body.addLayout(row(label(cat,16),txt,gap=14))
            layout.addWidget(card)
        initial=box('paper')
        il=col(initial,12,9,7)
        il.addLayout(row(iconview('lock-keyhole'),label('锁定的人工稿',17),None,small(j.locked_at[:19].replace('T',' '))))
        draft=editor(j.locked or '空稿')
        draft.setFixedHeight(72)
        il.addWidget(draft)
        il.addWidget(label('　'.join(LETTERS[k]+' · '+v for k,v in enumerate(j.names)),16,wrap=True))
        layout.addWidget(initial)
        summary=box('inner')
        summary_l=col(summary,12,10,7)
        summary_l.addLayout(row(iconview('list-checks',18),label('整句插入记录',17),None,small('按操作顺序')))
        if j.picks:
            m=editor('\n'.join(f"{i}    文本 {it['slot']}    {it['sentence']}" for i,it in enumerate(j.picks,1)))
            m.setFixedHeight(84)
            m.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            summary_l.addWidget(m)
        else:summary_l.addWidget(small('没有使用整句插入。'))
        layout.addWidget(summary)
        def edits():
            dia,lay=dialog(d,'编辑记录',720)
            dia.resize(720,490)
            lay.addWidget(label('插入与修订记录',20))
            text=['人工初稿插入来源']
            for it in j.initial_picks:
                text.append(names[j.human_order[it['slot']-1]]+'　'+it['sentence'])
            text.append('终稿插入来源')
            for k,it in enumerate(j.picks,1):
                slot=it['slot']
                text.append(f"{k}. 文本 {slot}   /   {names[j.order[slot-1]]}    {it['sentence']}")
            for it in j.edits:text.append(it['action']+'\n'+it['text'])
            lay.addWidget(editor('\n\n'.join(text) or '未记录编辑操作。'),1)
            lay.addLayout(row(None,button('关闭',dia.accept)))
            dia.exec_()
        layout.addStretch()
        l.addWidget(line())
        l.addLayout(row(iconview('lock-keyhole',18),small('保存后显示来源，插入记录不代表最终采纳。'),None,
                button('编辑记录',edits,'list-checks'),button('关闭',d.accept,kind='primary')))
        d.exec_()



    def dialog(self,title,width):
        return dialog(self,title,width)

    def big(self):
        screen=self.screen().availableGeometry()
        d,l=self.dialog('场景图像　/　'+self.sample.number,min(screen.width()-45,1360))
        d.resize(d.width(), min(screen.height()-85,950))
        v=Photo(self.viewer.pic)
        v.region=self.viewer.region
        l.addWidget(v,1)
        l.addLayout(row(small('滚轮缩放，按住左键拖动，双击恢复。'),None,
                        button('适应窗口',v.fit),button('关闭',d.accept)))
        d.exec_()
