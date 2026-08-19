"""
conftest.py — 让 pytest 能 import 项目根模块（tools / ask / build_db）。
同时保证测试前 app.db 已存在（不存在则自动清洗落库，保证测试可独立运行）。
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DB = os.path.join(ROOT, 'app.db')
if not os.path.exists(DB):
    import build_db
    build_db.main()
