# -*- coding: utf-8 -*-
"""Build report.json and liquidity-history.json from data_quality.py output.
Only publishes fields that can be calculated from the captured TSETMC payload.
"""
import json, os, math
from datetime import datetime, timezone

DATA_DIR = os.environ.get('DATA_DIR', 'site/data')
RAW = os.path.join(DATA_DIR, 'market-raw.json')
QUALITY = os.path.join(DATA_DIR, 'data-quality.json')
REPORT = os.path.join(DATA_DIR, 'report.json')
HISTORY = os.path.join(DATA_DIR, 'liquidity-history.json')


def num(x):
    try:
        if x is None: return 0.0
        return float(str(x).replace(',', '').strip())
    except (ValueError, TypeError): return 0.0

def first(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default

def rows(obj, key):
    v = obj.get(key, []) if isinstance(obj, dict) else []
    return v if isinstance(v, list) else []

def fmt_date(raw):
    s = str(raw or '')
    if len(s) == 8 and s.isdigit():
        return f'{s[0:4]}/{s[4:6]}/{s[6:8]}'
    return s

def main():
    if not os.path.exists(RAW): raise RuntimeError(f'Missing {RAW}')
    with open(RAW, encoding='utf-8') as f: raw = json.load(f)
    quality = {}
    if os.path.exists(QUALITY):
        with open(QUALITY, encoding='utf-8') as f: quality = json.load(f)
    watch = rows(raw.get('market_watch', {}), 'marketwatch')
    clients = rows(raw.get('client_type', {}), 'clientTypeAllDto')
    idxrows = rows(raw.get('indices', {}), 'indexB1')
    overview = first(raw.get('market_overview', {}), 'marketOverview', default={}) or {}
    if not watch: raise RuntimeError('marketwatch is empty; refusing to publish an empty report')

    # Exclude funds and non-equity instruments as far as the API paper type allows;
    # all captured market-watch rows are retained for breadth, while retail value is
    # explicitly marked unavailable until a verified instrument universe is supplied.
    traded = [r for r in watch if num(first(r, 'zTotTran', 'tradeCount')) > 0]
    positive = sum(1 for r in traded if num(first(r, 'pClosing')) > num(first(r, 'priceYesterday', 'py')))
    negative = sum(1 for r in traded if num(first(r, 'pClosing')) < num(first(r, 'priceYesterday', 'py')))
    unchanged = max(0, len(traded)-positive-negative)
    total_value_rial = sum(num(first(r, 'qTotCap')) for r in traded)
    total_volume = sum(num(first(r, 'qTotTran5J')) for r in traded)
    trades = sum(num(first(r, 'zTotTran')) for r in traded)

    # Client type API gives volumes, not monetary values. Use closing price as a
    # documented proxy; do not label it exact transaction-weighted value.
    c_by = {str(first(c, 'insCode')): c for c in clients if first(c, 'insCode') is not None}
    buy_rial = sell_rial = 0.0
    matched = 0
    for r in traded:
        c = c_by.get(str(first(r, 'insCode')))
        if not c: continue
        px = num(first(r, 'pClosing'))
        buy_rial += num(first(c, 'buy_I_Volume')) * px
        sell_rial += num(first(c, 'sell_I_Volume')) * px
        matched += 1

    # API monetary values are Rial. Renderer expects billion Toman.
    to_billion_toman = 1e10
    overview_total = first(overview, 'indexLastValue')
    total_idx = first(overview, 'indexLastValue', 'indexLast')
    equal_idx = first(overview, 'indexEqualWeightedLastValue', 'indexEqualWeightedLast')
    farabourse_idx = None
    # Find well-known index rows if available; retain raw index values only when identifiable.
    for ir in idxrows:
        title = str(first(ir, 'lVal30', 'name', 'indexName', default='')).lower()
        code = str(first(ir, 'insCode', default=''))
        if 'فرابورس' in title or code == '30366328717823040':
            farabourse_idx = first(ir, 'xDrNivJIdx004', 'indexLastValue', 'last')
            break

    market_date = quality.get('market_date')
    if not market_date:
        ds = [str(r.get('dEven')) for r in watch if r.get('dEven')]
        market_date = max(ds) if ds else None
    if not market_date: raise RuntimeError('No valid market date; refusing to publish')

    # History is append-only by market date. Missing previous history is not fabricated.
    os.makedirs(DATA_DIR, exist_ok=True)
    history = {'data': []}
    if os.path.exists(HISTORY):
        try:
            with open(HISTORY, encoding='utf-8') as f: history = json.load(f)
        except Exception: pass
    hist = history.get('data', []) if isinstance(history, dict) else []
    # Total value is not the renderer's strict retail-equity definition. Keep the
    # history empty until a verified equity-only filter is available.
    # This avoids silently mixing funds, debt and commodity instruments.
    if not isinstance(hist, list): hist = []

    report = {
      'date': fmt_date(market_date),
      'updateTime': datetime.now(timezone.utc).strftime('%H:%M UTC'),
      'status': 'گزارش خودکار؛ برخی سنجه‌ها تا تأیید دامنه نمادها منتشر نمی‌شوند',
      'analysis': f"در داده دریافتی، از {len(traded):,} نماد دارای معامله، {positive:,} نماد مثبت، {negative:,} نماد منفی و {unchanged:,} نماد بدون تغییر ثبت شده است. ارزش کل داده‌های دریافت‌شده حدود {total_value_rial/to_billion_toman:,.1f} میلیارد تومان است. این رقم تا تفکیک قطعی سهام از صندوق‌ها و سایر ابزارها، ارزش معاملات خرد محسوب نمی‌شود.",
      'comparison': 'مقایسه تاریخی پس از تکمیل آرشیو روزانه و همسان‌سازی دامنه نمادها فعال می‌شود.',
      'outlook': 'سناریوی روز آینده تا تکمیل داده‌های معتبر عرضه، تقاضا و تاریخچه منتشر نمی‌شود.',
      'indices': {
        'total': num(total_idx) if total_idx is not None else None,
        'totalChange': None,
        'equal': num(equal_idx) if equal_idx is not None else None,
        'equalChange': None,
        'farabourse': num(farabourse_idx) if farabourse_idx is not None else None,
        'farabourseChange': None
      },
      'market': {
        'value': total_value_rial/to_billion_toman,
        'volume': total_volume/1e6,
        'trades': int(trades),
        'retailValue': None,
        'retailChange': None,
        'buyPower': (buy_rial/sell_rial) if sell_rial else None,
        'positive': positive, 'negative': negative, 'unchanged': unchanged
      },
      'liquidity': {
        'realBuy': buy_rial/to_billion_toman if matched else None,
        'realSell': sell_rial/to_billion_toman if matched else None,
        'net': (buy_rial-sell_rial)/to_billion_toman if matched else None,
        'fundFlow': None
      },
      'quality': {'average5': None, 'average20': None, 'ratio': None,
        'description': 'میانگین‌ها و نسبت‌ها پس از تشکیل تاریخچه همگن ارزش معاملات خرد محاسبه می‌شوند.'},
      'industries': [], 'influential': [], 'demand': [], 'supply': [],
      'strengths': [], 'weaknesses': [], 'scenarios': [], 'opportunities': [], 'unusual': [],
      'dataNotes': {
        'matchedClientTypeSymbols': matched,
        'retailValueStatus': 'unavailable_pending_verified_equity_universe',
        'historyStatus': 'not_started_until_retail_value_definition_is_verified',
        'clientValueMethod': 'individual volume multiplied by closing price; proxy, not exact traded value'
      }
    }
    with open(REPORT, 'w', encoding='utf-8') as f: json.dump(report, f, ensure_ascii=False, indent=2)
    with open(HISTORY, 'w', encoding='utf-8') as f: json.dump({'data': hist}, f, ensure_ascii=False, indent=2)
    print(f"Built {REPORT} for {fmt_date(market_date)}; matched client rows={matched}; history points={len(hist)}")

if __name__ == '__main__': main()
