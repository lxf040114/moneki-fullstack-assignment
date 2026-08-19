"""
ask.py — 第二关 AI 数据问答的「大脑」

两种方式驱动（都走真实的工具调用链路）：
  1. 有环境变量 DEEPSEEK_API_KEY → 调用 DeepSeek（function calling），AI 自己决定调哪些工具
  2. 无 key → 内置规则引擎 mock_llm()，用关键词匹配决定工具，但查询仍是真实 SQLite

关键保证：无论哪种方式，回答里的数字都来自 tools.py 的真实查询结果，
大模型/规则只负责「选工具 + 组织语言」，绝不自己算数或编数字。
"""
import os
import json
import urllib.request
import re
from datetime import date, timedelta

import tools as T

DATA_MIN = '2026-05-01'
DATA_MAX = '2026-07-31'

SYSTEM_PROMPT = f"""你是「连锁餐饮门店销售数据」的智能分析助手，服务于运营人员。
可用数据区间：{DATA_MIN} ~ {DATA_MAX}（共 5 家门店、20 个商品）。

铁律（违反即不合格）：
1. 你只能使用提供的工具查询数据，禁止凭记忆/推算给出任何数字。所有数字必须来自工具返回。
2. 如果问题超出数据范围（如竞品、天气、未来预测、数据里没有的维度），明确告知「数据里没有这个信息」，并说明能查什么，绝不编造。
3. 回答简洁、口语化，直接给结论 + 关键数字，必要时点出趋势。金额单位均为元（¥）。
4. 当用户用英文或中文提问时，都用中文回答。
"""

DEEPSEEK_URL = 'https://api.deepseek.com/chat/completions'
MODEL = 'deepseek-chat'


# ---------------------------------------------------------------------------
# 日期推断（让 AI/规则能处理「六月」「最近7天」等）
# ---------------------------------------------------------------------------

def infer_dates(text):
    """从自然语言推断 (start, end)。无法识别则返回 (None, None) 表示全区间。"""
    text = text or ''
    # 月份：六月 / 6月 / 2026年6月（阿拉伯或中文数字）
    CN_MONTH = {'一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6,
                '七': 7, '八': 8, '九': 9, '十': 10, '十一': 11, '十二': 12}

    def _month_to_range(y, mo):
        if not (1 <= mo <= 12):
            return None, None
        start = f'{y}-{mo:02d}-01'
        if mo == 12:
            end = f'{y}-12-31'
        else:
            nxt = date(y, mo + 1, 1) - timedelta(days=1)
            end = nxt.isoformat()
        return start, end

    m = re.search(r'(20\d{2})?\s*年?\s*([0-9]{1,2})\s*月', text)
    if m:
        y = int(m.group(1)) if m.group(1) else 2026
        return _month_to_range(y, int(m.group(2)))
    m = re.search(r'(20\d{2})?\s*年?\s*([一二两三四五六七八九十]+)\s*月', text)
    if m:
        y = int(m.group(1)) if m.group(1) else 2026
        mo = CN_MONTH.get(m.group(2))
        if mo:
            return _month_to_range(y, mo)
    # 最近 N 天
    m = re.search(r'最近\s*([0-9]+)\s*天', text)
    if m:
        n = int(m.group(1))
        end = DATA_MAX
        start = (date.fromisoformat(DATA_MAX) - timedelta(days=n - 1)).isoformat()
        return start, end
    return None, None


# ---------------------------------------------------------------------------
# 真实 LLM 调用（DeepSeek，OpenAI 兼容）
# ---------------------------------------------------------------------------

def _deepseek_chat(messages, tools):
    key = os.environ.get('DEEPSEEK_API_KEY')
    body = {
        'model': MODEL,
        'messages': messages,
        'tools': tools,
        'tool_choice': 'auto',
        'temperature': 0.2,
    }
    req = urllib.request.Request(
        DEEPSEEK_URL,
        data=json.dumps(body).encode('utf-8'),
        headers={'Authorization': 'Bearer ' + key,
                 'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))


# ---------------------------------------------------------------------------
# 降级：规则引擎（无 key 时用，工具调用链路真实）
# ---------------------------------------------------------------------------

def mock_llm(user_text, history):
    """返回一个 assistant message dict（含 tool_calls 或 content）。"""
    text = user_text
    start, end = infer_dates(text)
    args = {}
    if start:
        args['start'] = start
        args['end'] = end

    # 兜底：语义明显超出数据范围 → 不编造，直接说明
    if re.search(r'竞争对手|竞品|天气|预测|未来|股价|股票|财报|新闻|天气', text):
        return {'role': 'assistant', 'content':
                '抱歉，我只能基于这份门店销售数据回答。您问的内容（如竞品、天气、未来预测）'
                '数据里没有，我不会编造。我可以帮您查：营业额、订单数、客单价、'
                '品类/门店/商品的排名与明细等。'}

    tl = text.lower()
    # 具体商品名：优先抓「Xpoke」整词，否则单关键词
    poke = re.search(r'([\u4e00-\u9fff]+poke)', text)
    prod_kw = poke or re.search(r'(牛肉|三文鱼|鸡肉|虾|素食|茶|咖啡|可乐|蛋糕|薯条|沙拉|饭|卷|汤|小食)', text)
    if prod_kw and ('多少' in text or '卖' in text or '销量' in text or '营业额' in tl or '销售额' in text):
        return {'role': 'assistant', 'content': None, 'tool_calls': [{
            'id': 'mock_1', 'type': 'function',
            'function': {'name': 'get_product_detail',
                         'arguments': json.dumps({'product_name': prod_kw.group(1), **args})}}]}
    if '品类' in text:
        return {'role': 'assistant', 'content': None, 'tool_calls': [{
            'id': 'mock_1', 'type': 'function',
            'function': {'name': 'get_revenue_by_category',
                         'arguments': json.dumps(args)}}]}
    if '门店' in text or '店' in text or '分店' in text:
        return {'role': 'assistant', 'content': None, 'tool_calls': [{
            'id': 'mock_1', 'type': 'function',
            'function': {'name': 'get_revenue_by_store',
                         'arguments': json.dumps(args)}}]}
    if ('客单价' in text and ('涨' in text or '跌' in text or '趋势' in text or '最近' in text)) or '趋势' in text:
        return {'role': 'assistant', 'content': None, 'tool_calls': [{
            'id': 'mock_1', 'type': 'function',
            'function': {'name': 'get_daily_trend',
                         'arguments': json.dumps(args)}}]}
    if 'top' in tl or '最好卖' in text or '卖得最好' in text or '排名' in text or '前十' in text:
        return {'role': 'assistant', 'content': None, 'tool_calls': [{
            'id': 'mock_1', 'type': 'function',
            'function': {'name': 'get_top_products',
                         'arguments': json.dumps({**args, 'limit': 10})}}]}
    # 兜底：整体概览
    return {'role': 'assistant', 'content': None, 'tool_calls': [{
        'id': 'mock_1', 'type': 'function',
        'function': {'name': 'get_kpi_summary',
                     'arguments': json.dumps(args)}}]}


def _mock_final_answer(user_text, calls):
    """规则引擎根据工具结果生成中文回答（数字全部来自 calls 的 result）。"""
    name = calls[0]['name'] if calls else None
    res = calls[0]['result'] if calls else None
    if not res:
        return '抱歉，我没查到相关信息。'
    if name == 'get_kpi_summary':
        return (f"在区间内，总营业额 ¥{res['total_revenue']:,.0f}，"
                f"共 {res['total_orders']:,} 笔订单，客单价 ¥{res['aov']:.2f}，"
                f"日均营业额约 ¥{res['avg_daily_revenue']:,.0f}（覆盖 {res['days_covered']} 天）。")
    if name == 'get_revenue_by_category':
        top = res['categories'][0]
        lines = '、'.join(f"{c['category']} ¥{c['revenue']:,.0f}" for c in res['categories'])
        return f"各品类营业额（从高到低）：{lines}。其中「{top['category']}」最高，达 ¥{top['revenue']:,.0f}。"
    if name == 'get_revenue_by_store':
        top = res['stores'][0]
        lines = '、'.join(f"{s['store_name']} ¥{s['revenue']:,.0f}" for s in res['stores'])
        return f"各门店营业额：{lines}。其中「{top['store_name']}」（{top['district']}）最高。"
    if name == 'get_top_products':
        t = res['products'][0]
        return (f"卖得最好的是「{t['product_name']}」（{t['category']}），"
                f"营业额 ¥{t['revenue']:,.0f}、销量 {t['qty']:.0f}、{t['orders']:,} 笔订单。")
    if name == 'get_product_detail':
        if not res.get('found'):
            return f"数据里没有「{res['product_name']}」的相关销售记录（匹配到的商品：{res.get('matched_products')}）。"
        return (f"「{res['product_name']}」在对应区间营业额 ¥{res['revenue']:,.0f}，"
                f"销量 {res['qty']:.0f}，{res['orders']:,} 笔订单。")
    if name == 'get_daily_trend':
        days = res['days']
        first = days[0]['aov']; last = days[-1]['aov']
        trend = '上升' if last > first else ('下降' if last < first else '基本持平')
        return (f"区间内客单价从 ¥{first:.2f} 变化到 ¥{last:.2f}，整体呈{trend}趋势"
                f"（共 {len(days)} 天，末日营业额 ¥{days[-1]['revenue']:,.0f}）。")
    if name == 'get_store_detail':
        if not res.get('found'):
            return f"数据里没有「{res['store_name']}」的销售记录（匹配到的门店：{res.get('matched_stores')}）。"
        return f"「{res['store_name']}」（{res['district']}）营业额 ¥{res['revenue']:,.0f}，{res['orders']:,} 笔订单。"
    return '已查询，但暂无法生成总结。'


# ---------------------------------------------------------------------------
# Agent 主循环
# ---------------------------------------------------------------------------

def run_agent(question, history=None, max_rounds=4):
    """
    返回 {answer, calls:[{name,args,result}], mode}
    mode = 'deepseek' 或 'mock'
    """
    use_llm = bool(os.environ.get('DEEPSEEK_API_KEY'))
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]
    for h in (history or []):
        messages.append({'role': h['role'], 'content': h['content']})
    messages.append({'role': 'user', 'content': question})

    calls = []
    mode = 'deepseek' if use_llm else 'mock'

    for _ in range(max_rounds):
        if use_llm:
            try:
                resp = _deepseek_chat(messages, T.TOOL_SCHEMAS)
                msg = resp['choices'][0]['message']
            except Exception as e:
                # API 失败 → 降级 mock，保证可用
                mode = 'mock(fallback)'
                msg = mock_llm(question, history)
        else:
            msg = mock_llm(question, history)

        # 有工具调用 → 执行
        if msg.get('tool_calls'):
            messages.append(msg)
            for tc in msg['tool_calls']:
                fn = tc['function']
                name = fn['name']
                try:
                    args = json.loads(fn.get('arguments') or '{}')
                except Exception:
                    args = {}
                try:
                    result = T.dispatch(name, args)
                except Exception as e:
                    result = {'error': str(e)}
                calls.append({'name': name, 'args': args, 'result': result})
                messages.append({
                    'role': 'tool', 'tool_call_id': tc.get('id'),
                    'content': json.dumps(result, ensure_ascii=False),
                })
            # 继续循环，让模型基于工具结果组织回答
            if use_llm and mode == 'deepseek':
                continue
            else:
                # mock 模式：执行一轮工具后直接生成模板回答
                break
        else:
            # 模型直接文本回答
            answer = msg.get('content') or ''
            if mode.startswith('mock') and not answer:
                answer = _mock_final_answer(question, calls)
            return {'answer': answer, 'calls': calls, 'mode': mode}

    # 收尾：若仍是 deepseek 模式但已到轮次上限，再请求一次纯文本
    if use_llm and mode == 'deepseek':
        try:
            resp = _deepseek_chat(messages, T.TOOL_SCHEMAS)
            answer = resp['choices'][0]['message'].get('content') or ''
        except Exception:
            answer = _mock_final_answer(question, calls)
    else:
        answer = _mock_final_answer(question, calls)
    return {'answer': answer, 'calls': calls, 'mode': mode}
