"""
app.py — 门店销售数据看板后端 (Flask + SQLite)

接口:
  GET /                      看板页面
  GET /api/health            数据质量报告 + 日期区间
  GET /api/summary           按日期区间返回每日营业额/订单数/客单价
  GET /api/top-products      按日期区间返回 Top N 商品
  GET /api/overview          区间 KPI 概览(含门店/支付方式拆分)

所有金额单位为元(¥)。日期参数 start/end 格式 YYYY-MM-DD。
"""
import os
import sqlite3
from flask import Flask, send_from_directory, request, jsonify
import ask as ask_module

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, 'app.db')

app = Flask(__name__, static_folder='static')


def get_db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def parse_range():
    start = request.args.get('start')
    end = request.args.get('end')
    return start, end


def add_where(clause, params, start, end):
    if start:
        clause.append('date >= ?')
        params.append(start)
    if end:
        clause.append('date <= ?')
        params.append(end)
    return clause, params


@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/api/health')
def health():
    con = get_db()
    dq = {row['key']: row['value'] for row in con.execute('SELECT key,value FROM data_quality')}
    row = con.execute('SELECT MIN(date) AS mn, MAX(date) AS mx, COUNT(*) AS n, SUM(amount) AS rev, COUNT(DISTINCT order_id) AS o FROM sales').fetchone()
    con.close()
    return jsonify({
        'data_quality': dq,
        'date_range': {'min': row['mn'], 'max': row['mx']},
        'total_rows': row['n'],
        'total_revenue': round(row['rev'] or 0, 2),
        'total_orders': row['o'],
    })


@app.route('/api/summary')
def summary():
    start, end = parse_range()
    where, params = add_where([], [], start, end)
    sql = ('SELECT date, SUM(amount) AS revenue, COUNT(DISTINCT order_id) AS orders '
           'FROM sales')
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += ' GROUP BY date ORDER BY date'
    con = get_db()
    days = []
    for r in con.execute(sql, params):
        rev = round(r['revenue'] or 0, 2)
        orders = r['orders'] or 0
        days.append({
            'date': r['date'],
            'revenue': rev,
            'orders': orders,
            'aov': round(rev / orders, 2) if orders else 0,
        })
    if where:
        tot_sql = ('SELECT SUM(amount) AS rev, COUNT(DISTINCT order_id) AS o '
                   'FROM sales WHERE ' + ' AND '.join(where))
    else:
        tot_sql = 'SELECT SUM(amount) AS rev, COUNT(DISTINCT order_id) AS o FROM sales'
    tot = con.execute(tot_sql, params).fetchone()
    con.close()
    tot_rev = round(tot['rev'] or 0, 2)
    tot_orders = tot['o'] or 0
    return jsonify({
        'days': days,
        'totals': {
            'revenue': tot_rev,
            'orders': tot_orders,
            'aov': round(tot_rev / tot_orders, 2) if tot_orders else 0,
        },
    })


@app.route('/api/top-products')
def top_products():
    start, end = parse_range()
    limit = int(request.args.get('limit', 10))
    where, params = add_where([], [], start, end)
    sql = (
        'SELECT p.product_id, p.product_name, p.product_category, '
        'SUM(s.amount) AS revenue, SUM(s.qty) AS qty, COUNT(DISTINCT s.order_id) AS orders '
        'FROM sales s JOIN products p ON s.product_id = p.product_id')
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += ' GROUP BY p.product_id ORDER BY revenue DESC LIMIT ?'
    params.append(limit)
    con = get_db()
    rows = [dict(r) for r in con.execute(sql, params)]
    for r in rows:
        r['revenue'] = round(r['revenue'] or 0, 2)
        r['qty'] = round(r['qty'] or 0, 1)
    con.close()
    return jsonify({'products': rows})


@app.route('/api/overview')
def overview():
    start, end = parse_range()
    where, params = add_where([], [], start, end)
    w = (' WHERE ' + ' AND '.join(where)) if where else ''
    con = get_db()
    stores = []
    for r in con.execute(
            'SELECT st.store_name, SUM(s.amount) AS revenue, COUNT(DISTINCT s.order_id) AS orders '
            'FROM sales s JOIN stores st ON s.store_id = st.store_id' + w +
            ' GROUP BY st.store_name ORDER BY revenue DESC', params):
        stores.append({'store_name': r['store_name'],
                       'revenue': round(r['revenue'] or 0, 2),
                       'orders': r['orders'] or 0})
    pay = []
    for r in con.execute(
            'SELECT payment, SUM(amount) AS revenue FROM sales' + w +
            ' GROUP BY payment ORDER BY revenue DESC', params):
        pay.append({'payment': r['payment'], 'revenue': round(r['revenue'] or 0, 2)})
    con.close()
    return jsonify({'stores': stores, 'payments': pay})


@app.route('/api/ask', methods=['POST'])
def ask():
    data = request.get_json(silent=True) or {}
    question = (data.get('question') or '').strip()
    history = data.get('history') or []
    if not question:
        return jsonify({'error': 'question 不能为空'}), 400
    try:
        result = ask_module.run_agent(question, history)
    except Exception as e:
        return jsonify({'error': 'AI 服务异常: ' + str(e)}), 500
    return jsonify(result)


if __name__ == '__main__':
    if not os.path.exists(DB):
        import build_db
        build_db.main()
    app.run(host='0.0.0.0', port=5000, debug=True)
