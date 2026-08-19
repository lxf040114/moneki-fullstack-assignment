import sqlite3
con = sqlite3.connect('app.db')
con.row_factory = sqlite3.Row
r = con.execute('SELECT COUNT(*) c, SUM(amount) rev, COUNT(DISTINCT order_id) o, MIN(date) mn, MAX(date) mx FROM sales').fetchone()
print('有效行:', r['c'], '| 总营业额: %.2f' % r['rev'], '| 订单:', r['o'], '| 区间:', r['mn'], '~', r['mx'])
dq = {x['key']: x['value'] for x in con.execute('SELECT * FROM data_quality')}
print('drop_bad_date:', dq.get('drop_bad_date', 0))
print('clean_rows:', dq['clean_rows'], '| amount_recomputed:', dq['amount_recomputed'])
con.close()
