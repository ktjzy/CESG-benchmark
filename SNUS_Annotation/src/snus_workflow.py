"""Each process runs exactly one workstation. Qt owns the durable queue."""
import io
import re
import sqlite3
import threading
import uuid
from pathlib import Path
from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PIL import Image
import lan
import gpt_assist
from workstore import (A,B,C,DONE,LETTERS,ROLES,WorkStore,Job,ImageSample,MAX_IMAGE,
                       MAX_TEXT,hash_bytes,task_id,seal_for_review,read_sealed,encode,decode)
from annotation_file import AnnotationFile, make_record, timestamp

LOCAL_ERRORS=(ValueError,TypeError,OSError,sqlite3.Error,KeyError,RecursionError)


def verify_image(raw):
    if not 0<len(raw)<=MAX_IMAGE:
        raise ValueError('请使用不超过 24 MB 的单张图像。')
    with Image.open(io.BytesIO(raw),formats=('JPEG','PNG','BMP','WEBP','TIFF','GIF')) as im:
        if im.width*im.height>40_000_000 or getattr(im,'is_animated',False):
            raise ValueError('只支持不超过 4000 万像素的静态图。')
        im.verify()


def statement(j,role):
    return dict(uid=j.uid,digest=j.digest,by=LETTERS[role],name=j.names[role],
                text=j.texts[role],at=j.times[LETTERS[role]],checks=j.checks[role])


def take_statement(j,role,item):
    if (item['uid']!=j.uid or item['digest']!=j.digest or item['by']!=LETTERS[role]
            or not all(isinstance(x,str) for x in (item['name'],item['text'],item['at']))
            or not 0<len(item['name'])<=40 or len(item['text'])>MAX_TEXT
            or len(item['at'])>60 or item['checks']!=[True]*3):
        raise ValueError('独立标注信息或图像编号不完整。')
    j.names[role]=item['name']
    j.times[LETTERS[role]]=item['at']
    j.texts[role]=item['text']
    j.checks[role]=[True]*3


class Workflow(QObject):
    changed=pyqtSignal()
    write_failed=pyqtSignal(str)
    api_done=pyqtSignal(str,object,str)

    def __init__(self,role,name,ip,peer,port,code,root,key='',output=None):
        super().__init__()
        self.role=role
        self.ip=ip
        self.name=name
        self.names=list(ROLES)
        self.names[role]=name
        self.online={}
        self.notice='等待其他标注端连接'
        self.key=key if role==C else ''
        self.group_id=hash_bytes(code.encode())[:24]
        self.output=None
        self.folder=None
        self.generation=0
        self.saved=[]
        self.records=[]
        self.last_message=['','','']
        self.pending={}
        self.closed=False
        self.recovery_required=False
        self.total=0
        self.dirty=set()
        self.flush_timer=QTimer(self)
        self.flush_timer.setSingleShot(True)
        self.flush_timer.timeout.connect(self.flush)
        self.db=WorkStore(root,self.group_id,role)
        try:
            self.jobs=self.db.load(role)
            self.index={j.uid:i for i,j in enumerate(self.jobs)}
            if role==A:
                manifest=self.db.get('manifest')
                if manifest:
                    self.folder=Path(manifest['root'])
                    self.total=len(self.jobs)
            else:
                self.total=self.db.get('total',0)
                self.folder=self.db.path
            if role==C:
                self.records=self.db.get('records',[])
                self.saved=[self.index[r['task_id']] for r in self.records]
                self.set_output(output or self.db.get('output'))
            self.net=lan.Lan(role,ip,peer,port,code)
            self.net.status.connect(self.status)
            self.net.received.connect(self.receive)
            self.net.finished.connect(self.finished)
            self.api_done.connect(self.apply_model)
        except Exception:
            self.db.close()
            raise

    def set_output(self,path):
        if self.recovery_required:
            raise ValueError('请先重新连接终审端以恢复上次的保存记录。')
        if not path:
            raise ValueError('请先在终审端选择一个 JSON 文件。')
        sink=AnnotationFile(path)
        if sink.path.exists():
            rows=sink.read_existing(self)
            if rows[:len(self.records)]!=self.records:
                raise ValueError('文件记录和本组已保存内容不一致。请另选新文件。')
            # A power loss can leave the atomic JSON replacement one step ahead of SQLite.
            if len(rows)!=len(self.records):
                if len(rows)!=len(self.records)+1:
                    raise ValueError('请使用本组原有的终审工作站及对应的 JSON 文件。')
                rec=rows[-1]
                j=self.jobs[self.index[rec['task_id']]]
                expected=make_record(j,j.names)
                expected['saved_at']=rec['saved_at']
                if rec!=expected:
                    raise ValueError('上次终审记录与本机缓存不一致。请另存为新文件。')
                j.owner=DONE
                self.db.save([j])
                self.db.set('records',rows)
                self.records=rows
                self.saved.append(self.index[j.uid])
        elif self.records:
            sink.write(self,self.records)
        self.output=sink
        self.db.set('output',str(sink.path))
        self.changed.emit()

    def load_folder(self,folder,samples,skipped):
        if self.role!=A or self.jobs or not samples:
            raise ValueError('每个工作组只能标注一个图像集。请使用新组码开启另一批次。')
        self.db.set('manifest',dict(root=str(folder),paths=[s.relative for s in samples],skipped=skipped))
        self.folder=Path(folder)
        self.jobs=[Job(s,task_id(s.relative),A) for s in samples]
        self.index={j.uid:i for i,j in enumerate(self.jobs)}
        self.total=len(self.jobs)
        self.generation+=1
        self.publish()
        self.changed.emit()

    def start(self):
        self.net.start()
        self.publish()

    def publish(self):
        if not self.closed:
            self.net.publish(dict(name=self.name,ip=self.ip,total=self.total,
                                  done=sum(j.owner==DONE for j in self.jobs),count=len(self.jobs),
                                  public=self.db.public))

    def status(self,online,note):
        if self.closed:return
        self.online=online
        self.notice=note
        for k,v in online.items():
            if isinstance(v,dict) and k in (A,B,C):
                self.names[k]=str(v.get('name',ROLES[k]))[:40]
        self.changed.emit()

    def is_online(self,r):
        return bool(self.online.get(r,{}).get('name'))

    @property
    def ready(self):
        return not self.closed and not self.recovery_required and all(self.is_online(r) for r in (A,B,C)) and bool(self.online[C].get('public'))

    @property
    def busy(self):
        return bool(self.pending) or any(j.in_api for j in self.jobs)

    @property
    def all_done(self):
        return bool(self.total and self.total==len(self.jobs) and all(j.owner==DONE for j in self.jobs))

    def queue(self,role):
        return [i for i,j in enumerate(self.jobs) if j.owner==role]

    def touch(self,j):
        if not self.closed:
            self.dirty.add(j.uid)
            self.flush_timer.start(450)

    def flush(self):
        if not self.dirty:return True
        try:
            self.db.save([self.jobs[self.index[k]] for k in self.dirty])
            self.dirty.clear()
            return True
        except LOCAL_ERRORS:
            self.write_failed.emit('缓存写入失败，请检查本机存储空间并暂存草稿。')
            return False

    def persist(self,j):
        self.touch(j)
        return self.flush()

    def packet(self,j):
        if j.sample.path.stat().st_size>MAX_IMAGE:
            raise ValueError('文件超过 24 MB。')
        raw=j.sample.path.read_bytes()
        verify_image(raw)
        digest=hash_bytes(raw)
        if j.digest and j.digest!=digest:
            raise ValueError('原图已变化。请恢复原图后重试。')
        j.digest=digest
        role=self.role
        if not j.submitted:
            j.names[role]=self.name
            j.times[LETTERS[role]]=timestamp()
        if role==A:
            pub=self.online[C]['public']
            if self.db.get('pinned',pub)!=pub:
                raise ValueError('终审站已变更，请使用原终审电脑重新组网。')
            self.db.set('pinned',pub)
            j.sealed=seal_for_review(statement(j,A),pub)
        packet=dict(path=j.sample.relative,total=self.total,sha=digest,
                    raw=encode(raw),sealed=j.sealed)
        if role==B:
            packet['annotation']=statement(j,B)
        return packet

    def send(self,role,index):
        if self.role!=role or not self.ready or self.pending or self.recovery_required:
            return False
        j=self.jobs[index]
        if not j.can_submit(role):
            return False
        j.error=''
        if role==C:
            self.finalize(index)
            return True
        try:
            payload=self.packet(j)
            j.submitted=True
            if not self.persist(j):
                j.submitted=False
                return False
            token=uuid.uuid4().hex
            j.sending=True
            self.pending[token]=index
            self.net.send(token,payload)
        except Exception as error:
            j.sending=False
            if 'token' in locals():self.pending.pop(token,None)
            j.error=str(error) if isinstance(error,ValueError) else '图像读取或交接失败，请检查文件和连接。'
        self.changed.emit()
        return True

    def receive(self,token,p):
        if self.closed:return
        error=''
        try:
            if not self.ready or self.role==A:
                raise ValueError('请等三端均已就绪后重试。')
            path=p['path']
            if (not isinstance(path,str) or not path or len(path)>2048 or
                    re.search(r'[:\\\x00-\x1f]',path) or any(k in ('','.','..') for k in path.split('/'))):
                raise ValueError('图像相对路径无效。')
            total=p['total']
            if type(total)!=int or not 0<total<=10_000_000 or self.total not in (0,total):
                raise ValueError('工作组的图像集不一致。')
            raw=decode(p['raw'])
            if len(raw)>MAX_IMAGE or hash_bytes(raw)!=p['sha']:
                raise ValueError('图像校验失败，请重新提交。')
            uid=task_id(path)
            if uid in self.index:
                previous=self.jobs[self.index[uid]]
                if previous.digest!=p['sha']:
                    raise ValueError('相同路径的图像发生变化，请核对图像集。')
            else:
                if len(self.jobs)>=total:
                    raise ValueError('超出当前组的图像数量。')
                verify_image(raw)
                sealed=p['sealed']
                if not isinstance(sealed,dict) or not all(isinstance(sealed[k],str) and
                        len(sealed[k])<=150000 for k in ('wrapped','content')):
                    raise ValueError('缺少独立标注。')
                j=Job(ImageSample(self.db.image_path(uid),path),uid,self.role,digest=p['sha'])
                if self.role==B:
                    j.sealed={k:sealed[k] for k in ('wrapped','content')}
                else:
                    take_statement(j,A,read_sealed(sealed,self.db.private))
                    take_statement(j,B,p['annotation'])
                    j.start_review()
                self.db.set('total',total)
                self.db.receive(j,raw)
                self.total=total
                self.index[uid]=len(self.jobs)
                self.jobs.append(j)
        except (OSError,sqlite3.Error):
            error='接收端无法保存图像，请检查磁盘空间和写入权限。'
        except Exception as exc:
            error=str(exc)[:96] if type(exc)==ValueError and re.match(r'[\u4e00-\u9fa5]',str(exc)) else '任务校验失败，请检查组码及终审站，稍后重试。'
        self.net.acknowledge(token,error)
        self.publish()
        self.changed.emit()

    def finished(self,token,error):
        if self.closed or token not in self.pending:return
        j=self.jobs[self.pending.pop(token)]
        j.sending=False
        if error:
            j.error=error
        else:
            j.owner=DONE
            j.error=''
            if self.persist(j):
                self.last_message[self.role]='已送达标注员 '+LETTERS[self.role+1]
                if self.role==B:
                    try:j.sample.path.unlink(missing_ok=True)
                    except OSError:pass
            else:
                j.owner=self.role
                j.error='请重试以确认送达。'
        self.publish()
        self.changed.emit()

    def lock(self,j):
        if self.role!=C or not self.ready or j.stage!='human' or j.locked_at:return
        j.locked=j.final
        j.locked_at=timestamp()
        j.edits.append(dict(action='锁定人工稿',text=j.locked))
        j.stage='prepare'
        j.final=''
        self.persist(j)
        self.changed.emit()

    def manual(self,j):
        if self.role!=C or not self.ready or not j.locked_at or j.stage!='prepare' or j.in_api:return
        j.assistance='human_only'
        j.error=''
        j.mix_sources()
        j.final=j.locked
        self.persist(j)
        self.changed.emit()

    def ask_model(self,j):
        if (self.role!=C or not self.ready or not self.key or not j.locked_at or
                j.stage!='prepare' or self.busy or not self.persist(j)):
            return False
        j.in_api=True
        j.error=''
        self.changed.emit()
        key=self.key
        def work():
            content=None
            error=''
            try:
                if hash_bytes(j.sample.path.read_bytes())!=j.digest:
                    raise gpt_assist.AssistError('图像已变更，请检查原始任务。')
                content=gpt_assist.suggest(j.sample.path,key)
            except gpt_assist.AssistError as exc:
                error=str(exc)
            except Exception:
                error='模型请求失败，请检查配置或改用人工终审。'
            if not self.closed:self.api_done.emit(j.uid,content,error)
        threading.Thread(target=work,daemon=True,name='SNUS-assist').start()
        return True

    def apply_model(self,uid,data,error):
        if self.closed or uid not in self.index:return
        j=self.jobs[self.index[uid]]
        if not j.in_api:return
        j.in_api=False
        j.error=error
        if not error:
            j.model_result=data
            j.assistance='openai'
            j.mix_sources()
            self.persist(j)
        self.changed.emit()

    def finalize(self,index):
        j=self.jobs[index]
        try:
            if hash_bytes(j.sample.path.read_bytes())!=j.digest:
                raise ValueError('缓存图像已变化，请恢复原图。')
            j.names[C]=self.name
            if not self.persist(j):return
            record=make_record(j,j.names)
            rows=self.records+[record]
            self.output.write(self,rows)
            j.owner=DONE
            self.records=rows
            self.saved.append(index)
            try:
                self.db.save([j])
                self.db.set('records',rows)
            except LOCAL_ERRORS:
                self.recovery_required=True
                self.write_failed.emit('已写入 JSON，但本机缓存未同步。为避免覆盖，请检查磁盘后断开并用原组码和文件重新连接终审端。')
                self.changed.emit()
                return
            self.last_message[C]='已保存到 '+self.output.path.name
        except LOCAL_ERRORS as exc:
            j.owner=C
            j.error='保存失败，终稿已保留。'
            self.write_failed.emit(str(exc))
        self.publish()
        self.changed.emit()

    def close(self):
        if self.closed:return
        self.flush_timer.stop()
        self.flush()
        self.closed=True
        self.key=''
        self.net.stop()
        self.db.close()
