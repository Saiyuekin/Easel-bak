"""Easel Web 应用包（web.app 为 FastAPI 入口）。

显式声明为常规包，避免环境里已安装的同名第三方 `web` 包（web.py）
遮蔽仓库内的 `web` 目录，导致 `from web import app` 无法导入。
"""
