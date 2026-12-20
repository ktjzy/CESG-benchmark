"""Durable, per-workgroup queues. Only local paths allocated here are written."""
import base64
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from dataclasses import dataclass, field, fields
from random import SystemRandom

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from PyQt5.QtCore import QLockFile
from image_folder import ImageSample

A,B,C,DONE = range(4)
LETTERS='ABC'
ROLES=('标注员 A','标注员 B','标注员 C')
MAX_IMAGE=24*1024*1024
MAX_TEXT=12000

def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()

def task_id(relative):
    return hash_bytes(relative.encode('utf-8'))

def encode(data):
    return base64.b64encode(data).decode('ascii')

def decode(data):
    return base64.b64decode(data,validate=True)

def envelope_padding():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),
                        algorithm=hashes.SHA256(),label=None)

def seal_for_review(info, public_key):
    # B relays A's text, but is not given a readable copy.
    public=ser.load_der_public_key(decode(public_key))
    if not isinstance(public,rsa.RSAPublicKey) or public.key_size!=2048:
        raise ValueError('请核对终审端身份。')
    key=Fernet.generate_key()
    return dict(wrapped=encode(public.encrypt(key,envelope_padding())),
                content=Fernet(key).encrypt(json.dumps(info,ensure_ascii=False).encode()).decode())

def read_sealed(envelope, private):
    key=private.decrypt(decode(envelope['wrapped']),envelope_padding())
    return json.loads(Fernet(key).decrypt(envelope['content'].encode()))

@dataclass
class Job:
    sample:ImageSample
    uid:str
    owner:int
    digest:str=''
    texts:list=field(default_factory=lambda:['',''])
    checks:list=field(default_factory=lambda:[[False]*3,[False]*3])
    times:dict=field(default_factory=dict)
    names:list=field(default_factory=lambda:['','',''])
    sealed:dict=field(default_factory=dict)
    stage:str='prepare'
    order:list=field(default_factory=list)
    human_order:list=field(default_factory=list)
    initial_picks:list=field(default_factory=list)
    locked_at:str=''
    locked:str=''
    assistance:str=''
    model_result:object=None
    final:str=''
    final_checks:list=field(default_factory=lambda:[False]*3)
    skipped:bool=False
    picks:list=field(default_factory=list)
    edits:list=field(default_factory=list)
    sending:bool=False
    error:str=''
    in_api:bool=False
    submitted:bool=False

    def data(self):
        data={f.name:getattr(self,f.name) for f in fields(self)
              if f.name not in ('sample','sending','error','in_api')}
        data['relative']=self.sample.relative
        return data

    def anonymous_texts(self):
        sources=dict(zip('AB',self.texts))
        if self.model_result is not None:
            sources['GPT-4o']=self.model_result['caption']
        return [sources[k] for k in self.order]

    def model_preview(self):
        if self.owner!=DONE or not self.model_result:
            raise ValueError('仅在保存后可回溯模型候选。')
        return (tuple(self.model_result['missing_information'][k] for k in
                     ('objects','attributes','relationships')),self.model_result['caption'])

    def start_review(self):
        self.stage='human'
        self.human_order=['A','B']
        SystemRandom().shuffle(self.human_order)
        self.order=self.human_order[:]

    def mix_sources(self):
        self.order=['A','B']
        if self.model_result is not None:
            self.order.append('GPT-4o')
        SystemRandom().shuffle(self.order)
        self.stage='compose'
        self.final=''
        self.final_checks=[False]*3
        self.skipped=False

    def can_submit(self,role):
        if self.owner!=role or self.sending or self.in_api:
            return False
        if role in (A,B):
            return all(self.checks[role]) and len(self.texts[role])<=MAX_TEXT
        if not self.locked_at or self.stage!='review' or not self.assistance:
            return False
        return not self.final.strip() if self.skipped else bool(self.final.strip() and all(self.final_checks))

class WorkStore:
    def __init__(self,root,group_id,role):
        self.path=Path(root)/group_id/LETTERS[role]
        self.path.mkdir(parents=True,exist_ok=True)
        self.lock=QLockFile(str(self.path/'working.lock'))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(0):
            raise ValueError('本机已打开此工作组的同一角色，请先关闭另一窗口。')
        self.db=sqlite3.connect(str(self.path/'queue.sqlite3'),timeout=3)
        self.db.executescript("""
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, body TEXT NOT NULL);
        """)
        self.private=None
        self.public=''
        if role==C:
            key=self.get('review_identity')
            if not key:
                private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
                key=encode(private.private_bytes(ser.Encoding.DER,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
                self.set('review_identity',key)
            self.private=ser.load_der_private_key(decode(key),password=None)
            self.public=encode(self.private.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo))

    def get(self,k,default=None):
        row=self.db.execute("SELECT v FROM settings WHERE k=?",(k,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self,k,v):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",(k,json.dumps(v,ensure_ascii=False)))

    def save(self,jobs):
        with self.db:
            self.db.executemany("INSERT INTO tasks VALUES(?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                                [(j.uid,json.dumps(j.data(),ensure_ascii=False)) for j in jobs])

    def image_path(self,uid):
        return self.path/(uid+'.img')

    def receive(self,job,raw):
        tmp=self.path/(job.uid+'.part')
        try:
            with open(tmp,'wb') as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp,job.sample.path)
            self.save([job])
        finally:
            tmp.unlink(missing_ok=True)

    def load(self,role):
        manifest=self.get('manifest')
        mapping={}
        if role==A and manifest:
            folder=Path(manifest['root'])
            for rel in manifest['paths']:
                uid=task_id(rel)
                mapping[uid]=Job(ImageSample(folder/rel,rel),uid,A)
        for uid,body in self.db.execute("SELECT id,body FROM tasks ORDER BY rowid"):
            data=json.loads(body)
            rel=data.pop('relative')
            if task_id(rel)!=uid or uid!=data['uid']:
                raise ValueError('本地任务索引不一致。')
            sample=mapping[uid].sample if role==A else ImageSample(self.image_path(uid),rel)
            mapping[uid]=Job(sample=sample,**data)
        return list(mapping.values())

    def close(self):
        self.db.close()
        self.lock.unlock()
