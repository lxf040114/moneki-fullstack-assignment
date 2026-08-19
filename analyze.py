import csv
from datetime import datetime
from collections import defaultdict

def load(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))

sales = load('data/sales.csv')
stores = load('data/stores.csv')
products = load('data/products.csv')
store_ids = {r['store_id'] for r in stores}
product_ids = {r['product_id'] for r in products}
price_map = {r['product_id']: float(r['unit_price']) for r in products}
prod_name = {r['product_id']: r['product_name'] for r in products}
store_name = {r['store_id']: r['store_name'] for r in stores}

n0 = len(sales)
rows = []
recomputed = 0
for r in sales:
    sid = r['store_id'].strip().upper()
    pid = r['product_id'].strip().upper()
    d = r['date'].strip().replace('/', '-')
    try:
        dt = datetime.strptime(d, '%Y-%m-%d')
        date = dt.strftime('%Y-%m-%d')
    except Exception:
        continue
    try:
        qty = float(r['qty'])
    except Exception:
        continue
    amt_raw = (r['amount'] or '').strip()
    if amt_raw == '':
        if pid in price_map:
            amt = round(qty * price_map[pid], 2)
            recomputed += 1
        else:
            continue
    else:
        try:
            amt = float(amt_raw)
        except Exception:
            continue
    if sid not in store_ids:
        continue
    if pid not in product_ids:
        continue
    rows.append({'order_id': r['order_id'].strip(), 'date': date, 'store_id': sid,
                 'product_id': pid, 'qty': qty, 'amount': amt, 'payment': r['payment'].strip()})

seen = set()
cleaned = []
dups = 0
for r in rows:
    key = tuple(r.items())
    if key in seen:
        dups += 1
    else:
        seen.add(key)
        cleaned.append(r)

print("原始行:", n0)
print("缺失date/qty/无效FK 丢弃后:", len(rows))
print("再删整行重复:", dups, " -> 留存:", len(cleaned))
print("amount 回填行数:", recomputed)

dates = sorted(r['date'] for r in cleaned)
print("日期范围:", dates[0], "~", dates[-1])
total_rev = sum(r['amount'] for r in cleaned)
orders = len(set(r['order_id'] for r in cleaned))
print("总营业额: {:,.2f}  总订单数: {}  客单价: {:,.2f}".format(total_rev, orders, total_rev / orders))

rev = defaultdict(float)
q = defaultdict(float)
o = defaultdict(set)
for r in cleaned:
    rev[r['product_id']] += r['amount']
    q[r['product_id']] += r['qty']
    o[r['product_id']].add(r['order_id'])
top = sorted(rev.items(), key=lambda x: -x[1])[:10]
print("\nTop10 商品(按营业额):")
for pid, v in top:
    print("  {:8s} {:10,.2f}  qty={:.0f}  orders={}".format(prod_name[pid], v, q[pid], len(o[pid])))

srev = defaultdict(float)
for r in cleaned:
    srev[r['store_id']] += r['amount']
print("\n各门店营业额:")
for sid, v in sorted(srev.items()):
    print("  {:14s} {:12,.2f}".format(store_name[sid], v))
