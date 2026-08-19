"""
build_db.py — 把三张原始 CSV 清洗后落库到 SQLite。

数据质量问题与处理决策（详见 README）：
  1. 日期格式混用 `2026/05/21` 与 `2026-07-13`  -> 统一归一化为 YYYY-MM-DD
  2. store_id 大小写/空格脏值(`s01`, `S01 `)        -> 归一化后可救回，仅 `S99` 真无效
  3. product_id 脏值 `P99`                          -> 真无效，丢弃
  4. amount 缺失(120 行)                            -> 用 qty * unit_price 回填(目录价)
  5. amount != qty*unit_price(74 行)                -> 保留 POS 实收金额(真实交易值)
  6. 整行完全重复(78 行)                            -> 删除
  7. order_id 可重复(同一订单多商品)               -> 保留，订单数按 distinct 计

运行: python build_db.py  -> 生成 app.db
"""
import csv
import os
import re
import sqlite3
from datetime import datetime
from collections import defaultdict


def parse_date(s):
    """健壮日期解析：兼容 YYYY-MM-DD / YYYY/MM/DD / DD-MM-YYYY 三种写法。
    关键陷阱——原始数据混用 ISO(年在前) 与 16-05-2026(年在后) 两种横线格式，
    必须靠『4 位年份所在位置』判断，否则会把 16-05-2026 误解析为『年=16』而失败。"""
    s = (s or '').strip()
    parts = re.split(r'[-/]', s)
    if len(parts) != 3:
        return None
    a, b, c = (p.strip() for p in parts)
    if len(a) == 4:          # 年在前: 2026-07-13 / 2026/05/21
        y, m, d = a, b, c
    elif len(c) == 4:        # 年在后: 16-05-2026
        d, m, y = a, b, c
    else:
        return None
    try:
        return datetime(int(y), int(m), int(d)).strftime('%Y-%m-%d')
    except Exception:
        return None

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
DB = os.path.join(ROOT, 'app.db')


def load(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def main():
    sales = load(os.path.join(DATA, 'sales.csv'))
    stores = load(os.path.join(DATA, 'stores.csv'))
    products = load(os.path.join(DATA, 'products.csv'))

    store_ids = {r['store_id'] for r in stores}
    product_ids = {r['product_id'] for r in products}
    price_map = {r['product_id']: float(r['unit_price']) for r in products}

    report = defaultdict(int)
    report['raw_rows'] = len(sales)
    for k in ('drop_bad_date', 'drop_bad_qty', 'drop_unrecoverable_amount',
              'drop_bad_amount', 'drop_bad_store', 'drop_bad_product',
              'drop_exact_duplicate', 'amount_recomputed'):
        report[k] = 0
    cleaned = []

    for r in sales:
        # --- 门店/商品外键归一化(去空格+大写)，救回大小写/空格脏值 ---
        sid = (r['store_id'] or '').strip().upper()
        pid = (r['product_id'] or '').strip().upper()

        # --- 日期归一化(三种格式兼容) ---
        date = parse_date(r['date'])
        if not date:
            report['drop_bad_date'] += 1
            continue

        # --- 数量 ---
        try:
            qty = float(r['qty'])
        except Exception:
            report['drop_bad_qty'] += 1
            continue

        # --- 金额: 缺失则按目录价回填; 否则保留 POS 实收 ---
        amt_raw = (r['amount'] or '').strip()
        if amt_raw == '':
            if pid in price_map:
                amt = round(qty * price_map[pid], 2)
                report['amount_recomputed'] += 1
            else:
                report['drop_unrecoverable_amount'] += 1
                continue
        else:
            try:
                amt = float(amt_raw)
            except Exception:
                report['drop_bad_amount'] += 1
                continue

        # --- 外键有效性(归一化后判定) ---
        if sid not in store_ids:
            report['drop_bad_store'] += 1
            continue
        if pid not in product_ids:
            report['drop_bad_product'] += 1
            continue

        cleaned.append({
            'order_id': (r['order_id'] or '').strip(),
            'date': date,
            'store_id': sid,
            'product_id': pid,
            'qty': qty,
            'amount': amt,
            'payment': (r['payment'] or '').strip(),
        })

    # --- 删除整行完全重复 ---
    seen = set()
    deduped = []
    for r in cleaned:
        key = tuple(r.items())
        if key in seen:
            report['drop_exact_duplicate'] += 1
        else:
            seen.add(key)
            deduped.append(r)
    report['clean_rows'] = len(deduped)

    # --- 写库(幂等: 先删旧表再建, 避免直接删文件触发安全删除) ---
    con = sqlite3.connect(DB)
    con.executescript('''
        DROP TABLE IF EXISTS stores;
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS sales;
        DROP TABLE IF EXISTS data_quality;
    ''')
    cur = con.cursor()
    cur.executescript('''
        CREATE TABLE stores (
            store_id TEXT PRIMARY KEY,
            store_name TEXT,
            category TEXT,
            district TEXT
        );
        CREATE TABLE products (
            product_id TEXT PRIMARY KEY,
            product_name TEXT,
            product_category TEXT,
            unit_price REAL
        );
        CREATE TABLE sales (
            order_id TEXT,
            date TEXT,
            store_id TEXT,
            product_id TEXT,
            qty REAL,
            amount REAL,
            payment TEXT
        );
        CREATE TABLE data_quality (
            key TEXT PRIMARY KEY,
            value INTEGER
        );
    ''')
    cur.executemany(
        'INSERT INTO stores VALUES (:store_id,:store_name,:category,:district)', stores)
    cur.executemany(
        'INSERT INTO products VALUES (:product_id,:product_name,:product_category,:unit_price)', products)
    cur.executemany(
        'INSERT INTO sales VALUES (:order_id,:date,:store_id,:product_id,:qty,:amount,:payment)', deduped)
    cur.executemany('INSERT OR REPLACE INTO data_quality VALUES (?,?)',
                    [(k, int(v)) for k, v in report.items()])
    con.commit()
    con.close()

    print('清洗完成，已写入', DB)
    for k, v in report.items():
        print('  {:28s} {:>7d}'.format(k, v))


if __name__ == '__main__':
    main()
