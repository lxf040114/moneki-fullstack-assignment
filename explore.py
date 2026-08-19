import csv, re
from collections import Counter

def load(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))

sales = load('data/sales.csv')
stores = load('data/stores.csv')
products = load('data/products.csv')

store_ids = {r['store_id'] for r in stores}
product_ids = {r['product_id'] for r in products}

print("=== 维度表 ===")
print("门店数:", len(stores), store_ids)
print("商品数:", len(products), product_ids)

print("\n=== sales 概览 ===")
print("总行数:", len(sales))
print("字段:", sales[0].keys())

# 日期格式
date_fmts = Counter()
for r in sales:
    d = r['date'].strip()
    date_fmts['/' if '/' in d else '-'] += 1
print("日期分隔符分布:", dict(date_fmts))

# 缺失值
miss = Counter()
for r in sales:
    for k,v in r.items():
        if v is None or v.strip()=='':
            miss[k]+=1
print("缺失值分布:", dict(miss))

# 完全重复行
seen=set(); dups=0
for r in sales:
    key=tuple(r.items())
    if key in seen: dups+=1
    else: seen.add(key)
print("完全重复行数:", dups)

# order_id 是否唯一
oids = Counter(r['order_id'] for r in sales)
multi = {k:v for k,v in oids.items() if v>1}
print("唯一 order_id 数:", len(oids), " 出现多次的 order_id 数:", len(multi))
if multi: print("  示例:", list(multi.items())[:5])

# 脏外键
bad_store = Counter(r['store_id'] for r in sales if r['store_id'] not in store_ids)
bad_prod  = Counter(r['product_id'] for r in sales if r['product_id'] not in product_ids)
print("脏 store_id 行数:", sum(bad_store.values()), dict(bad_store))
print("脏 product_id 行数:", sum(bad_prod.values()), dict(bad_prod))

# payment 取值
print("payment 取值:", dict(Counter(r['payment'] for r in sales)))

# amount 与 qty*unit_price 一致性
price_map = {r['product_id']: float(r['unit_price']) for r in products}
mismatch=0; checked=0
for r in sales:
    if r['product_id'] in price_map:
        try:
            amt=float(r['amount']); qty=float(r['qty']); up=price_map[r['product_id']]
            checked+=1
            if abs(amt - qty*up) > 0.01: mismatch+=1
        except: pass
print(f"金额一致性: 检查 {checked} 行, 不一致 {mismatch}")

# 日期范围（粗略）
dates=[]
for r in sales:
    d=r['date'].strip().replace('/','-')
    dates.append(d)
print("日期范围:", min(dates), "~", max(dates))
