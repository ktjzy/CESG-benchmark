"""Read-only discovery and on-demand decoding of a local image collection."""
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QImageReader, QPixmap


# Include common formats that may depend on optional Qt codecs. Report unsupported
# images instead of silently treating them as unrelated files in a mixed folder.
_SUFFIXES = {
    '.jpg', '.jpeg', '.jpe', '.jfif', '.png', '.bmp', '.dib', '.gif', '.webp',
    '.tif', '.tiff', '.pbm', '.pgm', '.ppm', '.tga', '.heic', '.heif', '.avif',
    '.jp2', '.jxl',
}
_REPARSE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
_DIGITS = re.compile(r'([0-9]+)')


@dataclass(frozen=True)
class ImageSample:
    path: Path
    relative: str

    @property
    def number(self):
        return self.relative

    @property
    def title(self):
        return Path(self.relative).name


def _natural_key(relative):
    # Tokens always alternate text/number, including leading and trailing blanks.
    # The original path breaks ties such as "02.jpg" vs "2.jpg" reproducibly.
    parts = _DIGITS.split(relative.casefold())
    return tuple(int(s) if i % 2 else s for i, s in enumerate(parts)), relative


def _paths(root, skipped):
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    try:
                        # Junctions on Windows may not be reported as symlinks.
                        if entry.is_symlink() or (_REPARSE and
                                entry.stat(follow_symlinks=False).st_file_attributes & _REPARSE):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(path)
                        elif path.suffix.lower() in _SUFFIXES and entry.is_file(follow_symlinks=False):
                            yield ImageSample(path, path.relative_to(root).as_posix())
                    except OSError as exc:
                        skipped.append((path.relative_to(root).as_posix(), str(exc)))
        except OSError as exc:
            if directory == root:
                raise
            skipped.append((directory.relative_to(root).as_posix() + '/', str(exc)))


def _decode(path, bounds=None):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    if bounds is not None:
        size = reader.size()
        if size.isValid() and (size.width() > bounds.width() or size.height() > bounds.height()):
            target = size.scaled(bounds, Qt.KeepAspectRatio)
            target.setWidth(max(1, target.width()))
            target.setHeight(max(1, target.height()))
            reader.setScaledSize(target)
    image = reader.read()
    if image.isNull():
        return image, reader.errorString() or '无法解码图像'
    return image, ''


def scan_folder(folder, progress=None):
    """Return path-only samples and (relative path, reason) diagnostics.

    The progress callback may cancel the import by returning False. No partial
    result is returned on cancellation, leaving the caller's session untouched.
    """
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    samples, skipped = [], []
    candidates = sorted(_paths(root, skipped), key=lambda s: _natural_key(s.relative))
    total = len(candidates)
    if progress is not None and progress(0, total) is False:
        raise InterruptedError('已取消图像导入')
    bounds = QSize(64, 64)
    from snus_workflow import verify_image, MAX_IMAGE
    for done, sample in enumerate(candidates, 1):
        try:
            if sample.path.stat().st_size>MAX_IMAGE or len(sample.relative)>2048:
                raise ValueError('文件超过 24 MB 或路径过长')
            verify_image(sample.path.read_bytes())
            image, error = _decode(sample.path, bounds)
            if image.isNull():
                raise ValueError(error)
            samples.append(sample)
        except Exception as exc:
            skipped.append((sample.relative, str(exc)[:150] if isinstance(exc,ValueError) else '不支持的图像格式、损坏或不可读'))
        if progress is not None and (done % 8 == 0 or done == total):
            if progress(done, total) is False:
                raise InterruptedError('已取消图像导入')
    skipped.sort(key=lambda item: _natural_key(item[0]))
    return samples, skipped


def load_image(sample, thumb=False):
    """Call on the GUI thread. A missing or unreadable file gives a null pixmap."""
    image, _ = _decode(sample.path, QSize(144, 144) if thumb else None)
    return QPixmap.fromImage(image)
