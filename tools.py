"""
tools.py — 第二关 AI 数据问答的「工具层」

设计原则（硬要求）：
  回答里的每一个数字都必须来自这里的真实 SQLite 查询结果，
  大模型只负责「选工具 + 组织语言」，绝不直接算数或凭 CSV 编。

每个工具返回结构化 dict，便于 AI 引用，也便于前端「透明展示」调用了什么、查到了什么。
"""
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, 'app.db')


def _conn():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def _date_clause(start, end):
    """返回 (where片段, params)，start/end 为 None 时不过滤。"""
    clause, params = [], []
    if start:
        clause.append('date >= ?')
        params.append(start)
    if end:
        clause.append('date <= ?')
        params.append(end)
    return (' WHERE ' + ' AND '.join(clause)) if clause else '', params


def _where(extra_conditions, start, end):
    """在额外条件（如 "p.product_name LIKE ?"）基础上叠加日期条件，返回 (where, params)。"""
    conds = list(extra_conditions)
    params = []
    if start:
        conds.append('date >= ?')
        params.append(start)
    if end:
        conds.append('date <= ?')
        params.append(end)
    return (' WHERE ' + ' AND '.join(conds)) if conds else '', params


# ---------------------------------------------------------------------------
# 工具实现
# ---------------------------------------------------------------------------

def get_kpi_summary(start=None, end=None):
    """区间整体经营概览：总营业额、订单数、客单价、日均营业额、覆盖天数。"""
    w, p = _date_clause(start, end)
    con = _conn()
    r = con.execute(
        f'SELECT COUNT(DISTINCT date) days, SUM(amount) rev, '
        f'COUNT(DISTINCT order_id) o FROM sales{w}', p).fetchone()
    con.close()
    rev = round(r['rev'] or 0, 2)
    orders = r['o'] or 0
    days = r['days'] or 0
    return {
        'metric': '整体经营概览',
        'start': start, 'end': end,
        'total_revenue': rev,
        'total_orders': orders,
        'aov': round(rev / orders, 2) if orders else 0,
        'avg_daily_revenue': round(rev / days, 2) if days else 0,
        'days_covered': days,
        'unit': '元',
    }


def get_daily_trend(start=None, end=None):
    """每日序列（营业额/订单数/客单价），用于判断「最近涨还是跌」。"""
    w, p = _date_clause(start, end)
    con = _conn()
    rows = con.execute(
        f'SELECT date, SUM(amount) rev, COUNT(DISTINCT order_id) o '
        f'FROM sales{w} GROUP BY date ORDER BY date', p).fetchall()
    con.close()
    days = []
    for r in rows:
        rev = round(r['rev'] or 0, 2)
        o = r['o'] or 0
        days.append({'date': r['date'], 'revenue': rev, 'orders': o,
                     'aov': round(rev / o, 2) if o else 0})
    return {'metric': '每日趋势', 'start': start, 'end': end,
            'days': days, 'unit': '元'}


def get_top_products(start=None, end=None, limit=10):
    """按营业额 Top N 商品（含品类、销量、订单数）。"""
    w, p = _date_clause(start, end)
    con = _conn()
    rows = con.execute(
        f'SELECT p.product_name, p.product_category, SUM(s.amount) rev, '
        f'SUM(s.qty) qty, COUNT(DISTINCT s.order_id) o '
        f'FROM sales s JOIN products p ON s.product_id=p.product_id{w} '
        f'GROUP BY p.product_id ORDER BY rev DESC LIMIT ?', p + [limit]).fetchall()
    con.close()
    items = [{'product_name': r['product_name'], 'category': r['product_category'],
              'revenue': round(r['rev'] or 0, 2), 'qty': round(r['qty'] or 0, 1),
              'orders': r['o'] or 0} for r in rows]
    return {'metric': 'Top 商品', 'start': start, 'end': end,
            'limit': limit, 'products': items, 'unit': '元'}


def get_revenue_by_category(start=None, end=None):
    """各品类营业额（用于「哪个品类最高」）。"""
    w, p = _date_clause(start, end)
    con = _conn()
    rows = con.execute(
        f'SELECT p.product_category, SUM(s.amount) rev, COUNT(DISTINCT s.order_id) o '
        f'FROM sales s JOIN products p ON s.product_id=p.product_id{w} '
        f'GROUP BY p.product_category ORDER BY rev DESC', p).fetchall()
    con.close()
    items = [{'category': r['product_category'],
              'revenue': round(r['rev'] or 0, 2), 'orders': r['o'] or 0} for r in rows]
    return {'metric': '品类营业额', 'start': start, 'end': end,
            'categories': items, 'unit': '元'}


def get_revenue_by_store(start=None, end=None):
    """各门店营业额（用于「哪家店最好」）。"""
    w, p = _date_clause(start, end)
    con = _conn()
    rows = con.execute(
        f'SELECT st.store_name, st.district, SUM(s.amount) rev, COUNT(DISTINCT s.order_id) o '
        f'FROM sales s JOIN stores st ON s.store_id=st.store_id{w} '
        f'GROUP BY st.store_id ORDER BY rev DESC', p).fetchall()
    con.close()
    items = [{'store_name': r['store_name'], 'district': r['district'],
              'revenue': round(r['rev'] or 0, 2), 'orders': r['o'] or 0} for r in rows]
    return {'metric': '门店营业额', 'start': start, 'end': end,
            'stores': items, 'unit': '元'}


def get_product_detail(product_name, start=None, end=None):
    """某商品（模糊匹配）在区间内的营业额/销量/订单数。用于「牛肉poke 六月卖了多少」。"""
    like = '%' + product_name.strip() + '%'
    w, p = _where(['p.product_name LIKE ?'], start, end)
    con = _conn()
    r = con.execute(
        'SELECT p.product_name, SUM(s.amount) rev, SUM(s.qty) qty, '
        'COUNT(DISTINCT s.order_id) o '
        'FROM sales s JOIN products p ON s.product_id=p.product_id' + w,
        [like] + p).fetchone()
    matches = con.execute(
        'SELECT DISTINCT p.product_name FROM products p '
        'WHERE p.product_name LIKE ?', [like]).fetchall()
    con.close()
    if not r or (r['rev'] or 0) == 0:
        return {'metric': '商品明细', 'found': False, 'product_name': product_name,
                'matched_products': [m['product_name'] for m in matches],
                'message': '未找到匹配该名称的销售记录'}
    return {
        'metric': '商品明细', 'found': True,
        'matched_products': [m['product_name'] for m in matches],
        'product_name': r['product_name'], 'start': start, 'end': end,
        'revenue': round(r['rev'] or 0, 2), 'qty': round(r['qty'] or 0, 1),
        'orders': r['o'] or 0, 'unit': '元',
    }


def get_store_detail(store_name, start=None, end=None):
    """某门店（模糊匹配）在区间内的营业额/订单数。"""
    like = '%' + store_name.strip() + '%'
    w, p = _where(['st.store_name LIKE ?'], start, end)
    con = _conn()
    r = con.execute(
        'SELECT st.store_name, st.district, SUM(s.amount) rev, COUNT(DISTINCT s.order_id) o '
        'FROM sales s JOIN stores st ON s.store_id=st.store_id' + w,
        [like] + p).fetchone()
    matches = con.execute(
        'SELECT DISTINCT store_name FROM stores WHERE store_name LIKE ?', [like]).fetchall()
    con.close()
    if not r or (r['rev'] or 0) == 0:
        return {'metric': '门店明细', 'found': False, 'store_name': store_name,
                'matched_stores': [m['store_name'] for m in matches],
                'message': '未找到匹配该名称的销售记录'}
    return {'metric': '门店明细', 'found': True,
            'matched_stores': [m['store_name'] for m in matches],
            'store_name': r['store_name'], 'district': r['district'],
            'start': start, 'end': end,
            'revenue': round(r['rev'] or 0, 2), 'orders': r['o'] or 0, 'unit': '元'}


# ---------------------------------------------------------------------------
# 工具注册表 + OpenAI function-calling schema
# ---------------------------------------------------------------------------

TOOL_FUNCS = {
    'get_kpi_summary': get_kpi_summary,
    'get_daily_trend': get_daily_trend,
    'get_top_products': get_top_products,
    'get_revenue_by_category': get_revenue_by_category,
    'get_revenue_by_store': get_revenue_by_store,
    'get_product_detail': get_product_detail,
    'get_store_detail': get_store_detail,
}

TOOL_SCHEMAS = [
    {
        'type': 'function',
        'function': {
            'name': 'get_kpi_summary',
            'description': '查询指定日期区间的整体经营概览：总营业额、总订单数、客单价、日均营业额、覆盖天数。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD，不填则取全部'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD，不填则取全部'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_daily_trend',
            'description': '查询每日营业额、订单数、客单价序列，用于判断「最近涨还是跌」「趋势如何」。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_top_products',
            'description': '查询按营业额排序的 Top N 商品（含品类、销量、订单数），用于「卖得最好的是哪个」。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD'},
                    'limit': {'type': 'integer', 'description': '返回前几名，默认 10'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_revenue_by_category',
            'description': '查询各品类的营业额与订单数，用于「哪个品类营业额最高」。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_revenue_by_store',
            'description': '查询各门店的营业额与订单数，用于「哪家门店卖得最好」。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_product_detail',
            'description': '查询某个具体商品（按名称模糊匹配）在指定区间的营业额、销量、订单数。用于「牛肉poke 六月卖了多少钱」。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'product_name': {'type': 'string', 'description': '商品名称关键词，如「牛肉poke」'},
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD'},
                },
                'required': ['product_name'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_store_detail',
            'description': '查询某个具体门店（按名称模糊匹配）在指定区间的营业额、订单数。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'store_name': {'type': 'string', 'description': '门店名称关键词'},
                    'start': {'type': 'string', 'description': '开始日期 YYYY-MM-DD'},
                    'end': {'type': 'string', 'description': '结束日期 YYYY-MM-DD'},
                },
                'required': ['store_name'],
            },
        },
    },
]


def dispatch(name, args):
    """执行一个工具，返回结构化结果。未知工具抛 KeyError。"""
    func = TOOL_FUNCS[name]
    return func(**(args or {}))
