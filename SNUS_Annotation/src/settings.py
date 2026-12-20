"""Local workstation preferences. A model credential never enters these settings."""
import ctypes
import json
import os
from ctypes import wintypes
from pathlib import Path
from PyQt5.QtCore import QSaveFile, QIODevice
from workstore import encode,decode

class Blob(ctypes.Structure):
    _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]

def protect(data,encrypt):
    if os.name!='nt':
        raise OSError('仅支持 Windows。')
    buf=ctypes.create_string_buffer(data)
    src=Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)))
    dst=Blob()
    dll=ctypes.windll.crypt32
    fn=dll.CryptProtectData if encrypt else dll.CryptUnprotectData
    if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
        raise OSError('无法存取上次组码。')
    try:
        return ctypes.string_at(dst.pbData,dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(dst.pbData,ctypes.c_void_p))

def last_role(root,role):
    try:
        data=json.loads((Path(root)/f'role-{role}.json').read_text(encoding='utf-8'))
        data['code']=protect(decode(data.pop('account_token')),False).decode('ascii')
        return data
    except Exception:
        return {}

def remember(root,role,code,name,local,peer,port,output,loop):
    data=json.dumps(dict(account_token=encode(protect(code.encode('ascii'),True)),name=name,
                    local=local,peer=peer,port=port,output=output,loop=loop),ensure_ascii=False).encode('utf-8')
    f=QSaveFile(str(Path(root)/f'role-{role}.json'))
    if not f.open(QIODevice.WriteOnly) or f.write(data)!=len(data) or not f.commit():
        raise OSError('无法保存工作组配置。')
