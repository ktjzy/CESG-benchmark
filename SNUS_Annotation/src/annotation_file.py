"""Local UTF-8 JSON storage for C. A path is not created until the first save."""
import json
import os
import tempfile
from copy import deepcopy
from datetime import datetime
from pathlib import Path

GROUPS=('objects','attributes','relationships')


def timestamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def with_sources(picks,order):
    """Resolve one-based visual slots only for the saved copy of the history."""
    result=deepcopy(picks)
    for item in result:
        slot=item.get('slot') if isinstance(item,dict) else None
        if type(slot) is not int or not 1<=slot<=len(order):
            raise ValueError('选择记录的匿名文本编号有误。')
        item['source']=order[slot-1]
    return result


def make_record(job, names):
    sample=job.sample
    return {
        'status':'skipped' if job.skipped else 'accepted',
        'image_path':sample.relative,
        'image_name':Path(sample.relative).name,
        'roles':dict(zip('ABC',names)),
        'annotation_a':job.texts[0], 'annotation_b':job.texts[1],
        'checks':{'A':job.checks[0][:],'B':job.checks[1][:],'C':job.final_checks[:]},
        'display_order':job.order[:],
        'selected_sentences':with_sources(job.picks,job.order),
        'edit_history':deepcopy(job.edits),
        'gpt4o':deepcopy(job.model_result),
        'task_id':job.uid, 'image_sha256':job.digest,
        'human_draft':job.locked, 'human_draft_locked_at':job.locked_at,
        'human_display_order':job.human_order, 'human_insertions':with_sources(job.initial_picks,job.human_order),
        'assistance':job.assistance, 'submitted_at':job.times.copy(),
        'final_caption':'' if job.skipped else job.final,
        'saved_at':timestamp()
    }


class AnnotationFile:
    def __init__(self,path):
        self.path=Path(path).absolute()
        if self.path.suffix.lower()!='.json':
            raise ValueError('标注文件的后缀应为 .json。')
        if not self.path.parent.is_dir():
            raise ValueError('目标文件夹不存在。')
        if self.path.is_symlink():
            raise ValueError('请选择普通 JSON 文件。')
        self.previous=None

    def metadata(self,session):
        return {'format':'SNUS-annotation-v6', 'group_id':session.group_id,
                'check_order':['scene_grounded_hazard','functional_relevance','verifiable_absence'],
                'total_images':session.total}

    def read_existing(self, session):
        raw=self.path.read_bytes()
        data=json.loads(raw.decode('utf-8-sig'))
        if not isinstance(data,dict) or not isinstance(data.get('metadata'),dict):
            raise ValueError('不支持该标注文件。')
        meta=data['metadata']
        if meta.get('format')!='SNUS-annotation-v6' or meta.get('group_id')!=session.group_id:
            raise ValueError('请选择当前工作组的 V6 标注文件。')
        rows=data.get('samples')
        if not isinstance(rows,list) or len(rows)!=meta.get('saved_count'):
            raise ValueError('记录数不一致。')
        seen=set()
        for rec in rows:
            if not isinstance(rec,dict) or not isinstance(rec.get('task_id'),str) or rec['task_id'] in seen:
                raise ValueError('重复或无效记录。')
            seen.add(rec['task_id'])
        self.previous=raw
        return rows

    def write(self,session,records):
        if not records:
            return
        meta=self.metadata(session)
        meta.update(saved_count=len(records),updated_at=timestamp(),
                    accepted_count=sum(r['status']=='accepted' for r in records),
                    skipped_count=sum(r['status']=='skipped' for r in records))
        content=(json.dumps({'metadata':meta,'samples':records},ensure_ascii=False,indent=2)+'\n').encode('utf-8')
        target=self.path
        with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.snus-',suffix='.tmp',delete=False) as f:
            tmp=Path(f.name)
        try:
            with tmp.open('wb') as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            if self.previous is None:
                if os.name=='nt':
                    # Windows rename fails if the destination exists.
                    os.rename(tmp,target)
                else:
                    os.link(tmp,target)
            else:
                if target.is_symlink() or not target.is_file() or target.read_bytes()!=self.previous:
                    raise ValueError('标注文件已被删除或由其他程序修改。请另存为新文件。')
                os.replace(tmp,target)
            self.previous=content
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
