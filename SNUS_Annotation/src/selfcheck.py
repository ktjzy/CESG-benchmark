"""Noninteractive, isolated 3-process installation check. Only loopback and synthetic test data."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import traceback

from PyQt5.QtWidgets import QPushButton, QApplication, QDialog, QLabel
from PyQt5.QtCore import QTimer
from PIL import Image
import lan
from workstore import A,B,C,DONE
from image_folder import scan_folder

def wait(app,condition,timeout=23):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        app.processEvents()
        if condition():return
        time.sleep(.012)
    raise RuntimeError('UI condition timed out')

def action(w,text):
    wait(QApplication.instance(),lambda:any(b.isVisible() and b.text()==text for b in w.findChildren(QPushButton)),4)
    for b in w.findChildren(QPushButton):
        if b.isVisible() and b.text()==text:
            b.click()
            return
    raise RuntimeError('Missing action '+text)

def check(value):
    if not value:raise RuntimeError('Self check failed')

def run_peer(app,role,base,port,code):
    from main import Lobby
    import gpt_assist
    import station
    from sentence_drag import _Text
    app.setQuitOnLastWindowClosed(False)
    w=Lobby(base/'cache')
    w.resize(1100,720)
    w.show()
    w.roles.button(role).click()
    w.loop.setChecked(True)
    w.name.setText('测试员'+'甲乙丙'[role])
    w.code.setText(code)
    w.port.setValue(port)
    if role==A:
        w.load_folder(str(base/'images'),*scan_folder(base/'images'))
    if role==C:
        w.output=str(base/'result.json')
        w.api.setText('offline-self-test')
    app.processEvents()
    check(w.api.isVisible()==(role==C))
    check(w.peer.isVisible()==(role!=C))
    w.connect_btn.click()
    check(w.session is not None)
    s=w.session
    wait(app,lambda:w.enter.isEnabled())
    w.enter.click()
    app.processEvents()
    v=w.station
    v.resize(1360,900)
    def snap(k):
        for _ in range(4):app.processEvents()
        if not getattr(sys,'frozen',False) and os.getenv('SNUS_TEST_THUMBS'):
            v.grab().scaledToWidth(998).save(str(Path(os.environ['SNUS_TEST_THUMBS'])/(k+'.png')))
    def mark():
        for tick in v.ticks:tick.setChecked(True)
    if role<C:
        for i in range(2):
            wait(app,lambda:v.current==i)
            j=v.job
            check(j.texts==['',''])
            text=('平台上没有防护栏。','工人未戴安全帽。')[role]
            check(v.caption.toPlainText()=='')
            v.caption.setPlainText(text)
            mark()
            v.caption.insertPlainText(' ')
            check(not any(j.checks[role]))
            v.caption.setPlainText(text)
            mark()
            if i==0:snap('AB'[role])
            v.submit.click()
            wait(app,lambda:j.owner==DONE)
    else:
        def offline(*args,**kwargs):
            return {'model':'offline-test','missing_information':{'objects':'护栏','attributes':'无','relationships':'无'},
                    'caption':'作业平台没有防护栏。','request_ids':[],'prompt_version':'self-test'}
        gpt_assist.suggest=offline
        station.confirm=lambda *args,**kwargs:True
        for i in range(2):
            wait(app,lambda:v.current==i)
            j=v.job
            check(j.texts==['平台上没有防护栏。','工人未戴安全帽。'])
            check(j.stage=='human' and len(v.source_lists)==2)
            for slot in (1,2):
                v.caption.insert_sentence(slot,j.anonymous_texts()[slot-1])
            check(len(j.initial_picks)==2)
            if not i:snap('C1')
            v.submit.click()
            check(j.locked and j.stage=='prepare')
            if not i:
                snap('C2')
                v.submit.click()
                wait(app,lambda:j.stage=='compose')
                check(len(v.source_lists)==3 and len(j.order)==3)
                check(all('GPT-4o' not in lbl.text() for lbl in v.sheet.findChildren(QLabel)))
                action(v,'载入人工稿')
                snap('C3')
            else:
                action(v,'仅人工终审')
                check(j.final==j.locked)
            v.submit.click()
            check(j.stage=='review')
            mark()
            if not i:snap('C4')
            v.submit.click()
            wait(app,lambda:j.owner==DONE)
        def finish_dialog():
            dlg=QApplication.activeModalWidget()
            if isinstance(dlg,QDialog):dlg.accept()
        QTimer.singleShot(150,finish_dialog)
        v.record(s.jobs[0])
    wait(app,lambda:len(s.online)==3 and all(x.get('done')==2 for x in s.online.values()))
    (base/('end'+str(role))).touch()
    wait(app,lambda:all((base/('end'+str(i))).exists() for i in range(3)))
    w.disconnect_group()
    if os.name=='nt':
        w.code.clear()
        w.recall()
        check(w.code.text()==code and not w.api.text())
    w.close()
    app.processEvents()
    return 0

def run(app):
    # The parent creates a unique scratch directory and never loads a real account.
    if 'SNUS_CHILD_SELFTEST' in os.environ:
        context=json.loads(os.environ.pop('SNUS_CHILD_SELFTEST'))
        role,base,port,code=context
        base=Path(base).resolve()
        if base.parent!=Path(tempfile.gettempdir()).resolve() or not base.name.startswith('snus-check-'):
            return 3
        try:
            return run_peer(app,role,base,port,code)
        except BaseException:
            (base/('error'+str(role))).write_text(traceback.format_exc(),encoding='utf-8')
            return 2
    log=Path(tempfile.gettempdir())/'SNUS_V6_check.txt'
    with tempfile.TemporaryDirectory(prefix='snus-check-',ignore_cleanup_errors=True) as tmp:
        base=Path(tmp)
        folder=base/'images'
        folder.mkdir()
        for i in (1,2):
            if not getattr(sys,'frozen',False) and os.getenv('SNUS_TEST_THUMBS'):
                from shutil import copyfile
                copyfile(Path(__file__).resolve().parents[2]/'SNUS_Annotation_UI_v5/source/assets/8498.jpg', folder/f'图片{i}.jpg')
            else:
                Image.new('RGB',(140,132),(i,48,90)).save(folder/f'图片{i}.jpg')
        with socket.socket() as s:
            s.bind(('127.0.0.2',0))
            port=s.getsockname()[1]
        code=lan.generate_code()
        args=[sys.executable]
        if not getattr(sys,'frozen',False):args+=['-B',str(Path(__file__).with_name('main.py'))]
        procs=[]
        try:
            for role in (C,B,A):
                env=dict(os.environ,QT_QPA_PLATFORM='offscreen',
                         SNUS_CHILD_SELFTEST=json.dumps([role,tmp,port,code]))
                procs.append(subprocess.Popen(args+['--self-check'],env=env))
            until=time.monotonic()+60
            while time.monotonic()<until and any(p.poll() is None for p in procs):
                if any(p.poll() not in (None,0) for p in procs):break
                time.sleep(.1)
            check(all(p.poll()==0 for p in procs))
            raw=(base/'result.json').read_text(encoding='utf-8')
            rows=json.loads(raw)['samples']
            check(len(rows)==2 and rows[0]['gpt4o']['model']=='offline-test' and rows[1]['gpt4o'] is None)
            check(all(r['human_draft']==r['final_caption'] and r['status']=='accepted' for r in rows))
            check(code not in raw and 'offline-self-test' not in raw)
            log.write_text('PASS | 3 processes | TCP A -> B -> C | 2 captions | locked draft | mock API + manual | saved JSON | no external requests',encoding='utf-8')
            return 0
        except BaseException:
            log.write_text('FAIL\n'+traceback.format_exc()+'\n'.join(
                f.read_text(encoding='utf-8') for f in base.glob('error*')),encoding='utf-8')
            return 1
        finally:
            for p in procs:
                if p.poll() is None:
                    p.terminate()
                    p.wait(timeout=7)
            time.sleep(.15)
