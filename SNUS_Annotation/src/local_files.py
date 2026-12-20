"""Dialogs for explicit local file actions. Never write beside imported images by default."""
from pathlib import Path
from PyQt5.QtCore import QStandardPaths
from PyQt5.QtWidgets import QProgressDialog, QListWidget
from controls import *
from image_folder import scan_folder, load_image


def frame(parent,title,width=610,height=235):
    d=QDialog(parent)
    d.setWindowTitle(title)
    d.setWindowIcon(QIcon(logo(48)))
    d.resize(width,height)
    return d,col(d,18,16,12)


def explain(parent,title,message):
    d,l=frame(parent,title,575,205)
    l.addLayout(row(iconview('info'),label(title,19),None))
    e=editor(str(message))
    l.addWidget(e,1)
    l.addLayout(row(None,button('知道了',d.accept,kind='primary')))
    d.exec_()


def cropped(text,width=38):
    text=str(text)
    if len(text)<=width:
        return text
    n=(width-1)//2
    return text[:n]+'…'+text[-n:]


def file_label(text):
    w=QLineEdit(str(text))
    w.setReadOnly(True)
    w.setToolTip(str(text))
    w.setCursorPosition(len(str(text)))
    return w


def pix(sample,thumb=False):
    return load_image(sample,thumb=thumb)


def import_images(parent,s):
    folder=QFileDialog.getExistingDirectory(parent,'A 端 · 选择图像目录（包含子目录）',
                     str(s.folder or QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)))
    if not folder:
        return
    p=QProgressDialog('正在读取图像目录…','取消',0,0,parent)
    p.setWindowTitle('加载图像集')
    p.setMinimumWidth(450)
    p.setWindowModality(Qt.ApplicationModal)
    p.setMinimumDuration(0)
    p.setAutoReset(False)
    p.setAutoClose(False)
    p.show()
    def progress(done,total):
        p.setMaximum(total)
        p.setValue(done)
        p.setLabelText(f'正在检查图像　{done} / {total}')
        QApplication.processEvents()
        return not p.wasCanceled()
    try:
        samples,skipped=scan_folder(folder,progress)
        if p.wasCanceled():
            return
    except InterruptedError:
        return
    except (OSError,ValueError) as exc:
        p.close()
        explain(parent,'目录读取失败',exc)
        return
    finally:
        p.close()
    if not samples:
        reasons='\n'.join(f'{f}　{why}' for f,why in skipped[:12])
        explain(parent,'没有可加载的图像','请选择有可读图片的文件夹。当前任务不变。\n'+reasons)
        return
    d,l=frame(parent,'A 端 · 加载图像集',675,430)
    l.addLayout(row(iconview('images',22),label('确认图像集',21),None,small(f'可用 {len(samples)} 张　跳过 {len(skipped)} 项')))
    l.addWidget(file_label(folder))
    gallery=row()
    for item in samples[:3]:
        card=box()
        area=col(card,7,6,5)
        img=QLabel()
        img.setAlignment(Qt.AlignCenter)
        img.setPixmap(pix(item,True).scaled(144,94,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        img.setMinimumHeight(94)
        area.addWidget(img)
        caption=small(cropped(item.relative,11))
        caption.setAlignment(Qt.AlignCenter)
        caption.setToolTip(item.relative)
        area.addWidget(caption)
        gallery.addWidget(card,1)
    l.addLayout(gallery)
    if skipped:
        e=editor('\n'.join(f'{name}　{reason}' for name,reason in skipped))
        l.addWidget(e)
    l.addWidget(label('包含子目录，按相对路径区分同名图片。只读取原图，每个组码对应一个图像集。',16,wrap=True))
    l.addLayout(row(button('取消',d.reject),None,button('加载到 A 端',d.accept,'image-up','primary')))
    if d.exec_():
        try:
            s.load_folder(folder,samples,skipped)
        except Exception as exc:
            explain(parent,'加载未完成',exc)


def show_history(parent,s):
    d,l=frame(parent,'已保存的标注',660,470)
    l.addLayout(row(iconview('file-check-2'),label('已保存的标注',19),None,small(f'{len(s.saved)} / {s.total}')))
    l.addWidget(file_label(s.output.path if s.output else '未选择标注文件'))
    items=QListWidget()
    items.addItems([s.jobs[i].sample.number for i in reversed(s.saved)])
    l.addWidget(items,1)
    def detail():
        if items.currentRow()>=0:
            parent.record(s.jobs[s.saved[-items.currentRow()-1]])
    items.itemDoubleClicked.connect(lambda *_:detail())
    view=button('查看记录',detail,'file-text','primary')
    view.setEnabled(bool(s.saved))
    if s.saved:
        items.setCurrentRow(0)
    l.addLayout(row(small('双击图像名称可查看对应记录。'),None,button('关闭',d.accept),view))
    d.exec_()
