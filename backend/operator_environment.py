"""Offline operator commands follow the service's explicit production config."""
from pathlib import Path
from dotenv import load_dotenv
from . import deployment,data_paths


def configure(env_file=None):
    if env_file:
        path=Path(env_file)
        if not path.is_file():raise ValueError('指定的环境配置文件不存在')
        load_dotenv(path)
    elif not deployment.production():load_dotenv()
    if deployment.production() and not data_paths.account_mode():raise ValueError('生产管理命令必须显式启用账号隔离，不能回退到本地个人数据库')
