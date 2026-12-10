"""Environment or mounted-file secrets; values are never returned by configuration APIs."""
import os
from pathlib import Path

def value(name):
    direct=os.getenv(name,'').strip();filename=os.getenv(name+'_FILE','').strip()
    if direct and filename:raise ValueError(name+' 与对应密钥文件不能同时设置')
    if not filename:return checked(name,direct)
    try:
        path=Path(filename)
        if not path.is_file() or path.stat().st_size>16384:raise ValueError()
        secret=path.read_text(encoding='utf-8-sig').strip()
        if not secret:raise ValueError()
        return checked(name,secret)
    except (OSError,UnicodeError,ValueError):raise ValueError(name+' 密钥文件无法读取或为空') from None

def checked(name,secret):
    if len(secret)>16384 or any(ord(char)<33 or ord(char)>126 for char in secret):raise ValueError(name+' 密钥格式无效')
    return secret
