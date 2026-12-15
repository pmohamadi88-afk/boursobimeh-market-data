# -*- coding: utf-8 -*-
"""Build a classified, auditable daily TSETMC market report.

Inputs:
  site/data/market-raw.json
  site/data/data-quality.json

Persistent history:
  site/data/history.json  (commit this file to the repository between runs)

All monetary output values are in billion toman unless a field says otherwise.
"""
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

DATA_DIR = "site/data"
RAW_FILE = os.path.join(DATA_DIR, "market-raw.json")
QUALITY_FILE = os.path.join(DATA_DIR, "data-quality.json")
REPORT_FILE = os.path.join(DATA_DIR, "report.json")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
HISTORY_DAYS = 90
RIAL_TO_BN_TOMAN = 10_000_000_000

# yVal values observed in the supplied TSETMC market-watch snapshot.
# Unknown values are never silently counted as ordinary shares.
COMMON_STOCK_TYPES = {"300", "303", "309", "313"}
RIGHTS_TYPES = {"400", "403", "404"}
CALL_OPTION_TYPES = {"311", "320"}
PUT_OPTION_TYPES = {"312", "321", "600"}
OPTION_TYPES = CALL_OPTION_TYPES | PUT_OPTION_TYPES
BOND_TYPES = {"208", "206", "301", "306", "706"}

def number(value):
    try:
        if value is None or value == "":
            return 0.0
        return float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return 0.0

def norm(value):
    s = str(value or "").strip().replace("ي", "ی").replace("ك", "ک")
    s = s.replace("\u200c", " ").replace("\u200f", " ")
    return re.sub(r"\s+", " ", s).lower()

def get_list(obj, key):
    value = obj.get(key, []) if isinstance(obj, dict) else []
    return value if isinstance(value, list) else []

def load_json(path, required=True):
    if not os.path.exists(path):
        if required:
            raise RuntimeError("File not found: " + path)
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def overview_from(raw):
    obj = raw.get("market_overview", {})
    val = obj.get("marketOverview", {}) if isinstance(obj, dict) else {}
    if isinstance(val, list):
        return val[0] if val else {}
    return val if isinstance(val, dict) else {}

def market_date_from(quality, overview, rows):
    value = quality.get("market_date") or overview.get("marketActivityDEven")
    value = str(value or "")
    if len(value) == 8 and value.isdigit():
        return value
    dates = [str(r.get("dEven")) for r in rows
             if str(r.get("dEven", "")).isdigit() and len(str(r.get("dEven"))) == 8]
    if dates:
        return sorted(dates)[-1]
    raise RuntimeError("Market date is unavailable")

def classify_fund(name):
    n = norm(name)
    if any(x in n for x in ("اهرمی", "اهرم")):
        return "صندوق سهامی اهرمی", "equity_fund"
    if "بخشی" in n:
        return "صندوق سهامی بخشی", "equity_fund"
    if "مختلط" in n:
        return "صندوق مختلط", "mixed_fund"
    if any(x in n for x in ("املاک", "مستغلات")):
        return "صندوق املاک و مستغلات", "property_fund"
    if any(x in n for x in ("جسورانه", "ص.ج.", "صندوق جسورانه")):
        return "صندوق جسورانه", "venture_fund"
    if "صندوق در صندوق" in n:
        return "صندوق در صندوق", "fund_of_funds"
    if any(x in n for x in ("تضمین", "ضمانت")):
        return "صندوق تضمین/ضمانت", "other_fund"
    if any(x in n for x in ("درآمد ثابت", "با درآمد ثابت", "اوراق دولتی", "ثابت")) or n.endswith("-د"):
        return "صندوق درآمد ثابت", "fixed_income_fund"
    if any(x in n for x in ("شاخصی", "شاخص")):
        return "صندوق سهامی شاخصی", "equity_fund"
    if any(x in n for x in ("سهامی", "سهام")) or n.endswith("-س"):
        return "صندوق سهامی", "equity_fund"
    if "پروژه" in n:
        return "صندوق پروژه", "project_fund"
    return "سایر صندوق‌ها/زیرگروه نامشخص", "other_fund"

def classify_instrument(row):
    y = str(row.get("yVal", "")).strip()
    name = norm(row.get("lvc", ""))
    symbol = norm(row.get("lva", ""))

    if y in COMMON_STOCK_TYPES:
        return "سهام و حق‌تقدم", "سهام عادی", "common_stock"
    if y in RIGHTS_TYPES:
        return "سهام و حق‌تقدم", "حق‌تقدم", "rights"
    if y == "305":
        sub, key = classify_fund(name)
        return "صندوق‌های سرمایه‌گذاری", sub, key
    if y == "380":
        if any(x in name + " " + symbol for x in ("نقره", "سیلور", "سیلوا", "نقران", "نقرین", "نقرا", "نقراتی", "نقرآمد", "نقرابی", "نقرسا", "نقرفام", "پلاتا")):
            sub = "صندوق نقره"
        elif any(x in name + " " + symbol for x in ("زعفران", "سافرون")):
            sub = "صندوق زعفران"
        elif any(x in name + " " + symbol for x in ("طلا", "زر", "گلد", "عیار", "مثقال", "گوهر", "جام طلا")):
            sub = "صندوق طلا"
        else:
            sub = "صندوق کالایی سایر"
        return "صندوق‌های کالایی", sub, "commodity_fund"
    if y in OPTION_TYPES:
        if y in CALL_OPTION_TYPES or "اختیارخ" in name or "اختیار خرید" in name:
            sub = "اختیار خرید"
        else:
            sub = "اختیار فروش"
        return "ابزارهای مشتقه", sub, "option"
    if y == "304":
        return "ابزارهای مشتقه", "قرارداد آتی", "future"
    if y in BOND_TYPES:
        if "خزانه" in name or "اخزا" in symbol:
            sub = "اسناد خزانه اسلامی"
        elif "اجاره" in name:
            sub = "اوراق اجاره"
        elif "مشارکت" in name:
            sub = "اوراق مشارکت"
        else:
            sub = "اوراق مرابحه و سایر اوراق بدهی"
        return "اوراق بدهی", sub, "debt"
    if y == "307":
        return "اوراق تسهیلات", "اوراق تسهیلات مسکن", "housing_facility"
    if y == "308":
        return "ابزارهای کالایی", "گواهی/قرارداد سلف کالایی", "commodity_contract"
    if y == "701":
        return "ابزارهای کالایی", "گواهی سپرده کالایی (از جمله زعفران)", "commodity_certificate"
    if y == "200":
        return "ابزارهای انرژی و کالا", "سلف موازی استاندارد انرژی/کالا", "energy_forward"
    if y in {"801", "802", "803", "804"}:
        return "بازار انرژی", "قراردادهای برق", "electricity_contract"
    if y == "201":
        return "بازار انرژی", "گواهی ظرفیت", "capacity_certificate"
    if y == "315":
        if "پروژه" in name:
            sub = "صندوق پروژه"
        else:
            sub = "صندوق/ابزار مبتنی بر کالا و انرژی"
        return "صندوق‌ها و ابزارهای پروژه‌ای", sub, "project_or_energy_fund"
    if y == "206":
        return "اوراق بدهی", "اوراق مرابحه", "debt"
    return "سایر/نیازمند بررسی", "کد نوع ابزار " + (y or "نامشخص"), "other"

def money_bn_toman(rial):
    return rial / RIAL_TO_BN_TOMAN

def summarize_groups(rows):
    groups = defaultdict(lambda: {"count": 0, "active": 0, "turnoverRial": 0.0, "trades": 0})
    subgroups = defaultdict(lambda: {"count": 0, "active": 0, "turnoverRial": 0.0, "trades": 0})
    for row in rows:
        group, sub, _ = classify_instrument(row)
        active = number(row.get("ztt")) > 0
        value = number(row.get("qtc"))
        trades = number(row.get("ztt"))
        for target, key in ((groups, group), (subgroups, sub)):
            target[key]["count"] += 1
            target[key]["active"] += int(active)
            target[key]["turnoverRial"] += value
            target[key]["trades"] += trades
    def clean(src):
        out = {}
        for key, v in src.items():
            out[key] = {
                "count": v["count"],
                "active": v["active"],
                "turnoverBillionToman": round(money_bn_toman(v["turnoverRial"]), 2),
                "trades": int(v["trades"])
            }
        return out
    return clean(groups), clean(subgroups)

def calc_history(current_point, existing):
    points = existing.get("history", []) if isinstance(existing, dict) else []
    by_date = {}
    for p in points:
        if isinstance(p, dict) and p.get("date"):
            by_date[str(p["date"]).replace("/", "")] = p
    by_date[current_point["date"].replace("/", "")] = current_point
    ordered = [by_date[k] for k in sorted(by_date)][-HISTORY_DAYS:]
    return {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "history": ordered}

def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    raw = load_json(RAW_FILE)
    quality = load_json(QUALITY_FILE, required=False)
    if quality and quality.get("status") != "PASSED":
        raise RuntimeError("Data quality is not PASSED")

    watch = get_list(raw.get("market_watch", {}), "marketwatch")
    clients = get_list(raw.get("client_type", {}), "clientTypeAllDto")
    overview = overview_from(raw)
    if not watch or not overview:
        raise RuntimeError("Market watch or market overview is empty")

    market_date = market_date_from(quality, overview, watch)
    market_date_fmt = market_date[:4] + "/" + market_date[4:6] + "/" + market_date[6:8]

    # Group instruments and isolate the share market universe.
    classified = []
    for row in watch:
        group, subgroup, key = classify_instrument(row)
        item = dict(row)
        item["_group"], item["_subgroup"], item["_class"] = group, subgroup, key
        classified.append(item)

    common_active = [r for r in classified
                     if r["_class"] == "common_stock" and number(r.get("ztt")) > 0]
    rights_active = [r for r in classified
                     if r["_class"] == "rights" and number(r.get("ztt")) > 0]
    equity_funds_active = [r for r in classified
                           if r["_class"] == "equity_fund" and number(r.get("ztt")) > 0]
    equity_universe = common_active + rights_active + equity_funds_active

    positive = negative = unchanged = 0
    for row in common_active:
        close, prev = number(row.get("pcl")), number(row.get("py"))
        if close > prev:
            positive += 1
        elif close < prev:
            negative += 1
        else:
            unchanged += 1

    # Turnover from the selected equity universe. This is not a pure retail-only
    # measure because the snapshot does not flag all block/wholesale transactions.
    equity_turnover_rial = sum(number(r.get("qtc")) for r in equity_universe)
    equity_volume = sum(number(r.get("qtj")) for r in equity_universe)
    equity_trades = sum(number(r.get("ztt")) for r in equity_universe)

    # Official whole-market overview values (do not mix with the equity subset).
    total_index = number(overview.get("indexLastValue"))
    total_change = number(overview.get("indexChange"))
    equal_index = number(overview.get("indexEqualWeightedLastValue"))
    equal_change = number(overview.get("indexEqualWeightedChange"))
    total_value_rial = number(overview.get("marketActivityQTotCap"))
    total_volume = number(overview.get("marketActivityQTotTran"))
    total_trades = number(overview.get("marketActivityZTotTran"))
    total_value_bn = money_bn_toman(total_value_rial)

    total_pct = (total_change / (total_index - total_change) * 100
                 if total_index > total_change else None)
    equal_pct = (equal_change / (equal_index - equal_change) * 100
                 if equal_index > equal_change else None)

    # Client type is volume-based. Convert to estimated money using each
    # instrument's average traded price (qtc / qtj), never label as exact cash flow.
    client_map = {str(c.get("insCode")): c for c in clients if c.get("insCode") is not None}
    rbv = rsv = lbv = lsv = 0.0
    rb_money = rs_money = 0.0
    buyer_occurrences = seller_occurrences = 0
    matched = 0
    for row in equity_universe:
        client = client_map.get(str(row.get("insCode")))
        if not client:
            continue
        matched += 1
        price = (number(row.get("qtc")) / number(row.get("qtj"))
                 if number(row.get("qtj")) > 0 else number(row.get("pcl")))
        buy_i = number(client.get("buy_I_Volume"))
        sell_i = number(client.get("sell_I_Volume"))
        buy_n = number(client.get("buy_N_Volume"))
        sell_n = number(client.get("sell_N_Volume"))
        rbv += buy_i
        rsv += sell_i
        lbv += buy_n
        lsv += sell_n
        rb_money += buy_i * price
        rs_money += sell_i * price
        buyer_occurrences += number(client.get("buy_CountI"))
        seller_occurrences += number(client.get("sell_CountI"))

    buy_per_buyer = rb_money / buyer_occurrences if buyer_occurrences > 0 else None
    sell_per_seller = rs_money / seller_occurrences if seller_occurrences > 0 else None
    buy_power = (buy_per_buyer / sell_per_seller
                 if buy_per_buyer is not None and sell_per_seller else None)
    net_money_bn = money_bn_toman(rb_money - rs_money)

    groups, subgroups = summarize_groups(classified)
    marketwatch_qtc_sum = sum(number(r.get("qtc")) for r in watch)
    qtc_to_overview_ratio = (marketwatch_qtc_sum / total_value_rial
                             if total_value_rial > 0 else None)
    other_count = groups.get("سایر/نیازمند بررسی", {}).get("count", 0)
    uncertain_fund_count = subgroups.get("سایر صندوق‌ها/زیرگروه نامشخص", {}).get("count", 0)

    current_point = {
        "date": market_date_fmt,
        "equityTurnover": round(money_bn_toman(equity_turnover_rial), 2),
        "totalMarketTurnover": round(total_value_bn, 2),
        "positive": positive,
        "negative": negative,
        "unchanged": unchanged,
        "totalIndex": total_index,
        "equalIndex": equal_index,
        "realNetEstimate": round(net_money_bn, 2)
    }
    old_history = load_json(HISTORY_FILE, required=False)
    history_doc = calc_history(current_point, old_history)
    history = history_doc["history"]

    hist_values = [number(p.get("equityTurnover")) for p in history]
    avg5 = sum(hist_values[-5:]) / min(5, len(hist_values)) if hist_values else None
    avg20 = sum(hist_values[-20:]) / min(20, len(hist_values)) if hist_values else None
    ratio20 = (hist_values[-1] / avg20 if avg20 and hist_values else None)

    if positive > negative:
        analysis = "در میان سهام عادی معامله‌شده، تعداد نمادهای مثبت بیشتر از نمادهای منفی است."
    elif negative > positive:
        analysis = "در میان سهام عادی معامله‌شده، تعداد نمادهای منفی بیشتر از نمادهای مثبت است."
    else:
        analysis = "تعداد نمادهای مثبت و منفی سهام عادی برابر است."

    market_state = str(overview.get("marketStateTitle") or overview.get("marketState") or "")
    data_notes = [
        "داده‌های پایه از سرویس TSETMC دریافت شده‌اند.",
        "ارزش و تعداد معاملات کل بازار از market_overview رسمی گرفته شده است.",
        "ارزش معاملات سهام و صندوق‌های سهامی از جمع qtc ابزارهای طبقه‌بندی‌شده محاسبه شده است.",
        "این جمع به دلیل نبود شناسه قطعی معاملات بلوکی/عمده، معادل دقیق ارزش معاملات خرد نیست.",
        "خرید و فروش حقیقی و حقوقی بر اساس حجم API و قیمت میانگین معاملات هر نماد به ارزش تقریبی تبدیل شده‌اند؛ رقم پول حقیقی قطعی نیست.",
        "قدرت خرید حقیقی بر اساس نسبت میانگین حجم خرید هر خریدار به میانگین حجم فروش هر فروشنده محاسبه شده است.",
        "تعداد خریداران و فروشندگان حقیقی، جمع مشارکت‌های ثبت‌شده در نمادهاست و تعداد کدهای یکتای بازار نیست.",
        "تعداد نمادهای مثبت و منفی فقط برای سهام عادی دارای معامله محاسبه شده است؛ حق‌تقدم و صندوق‌ها در این شمارش نیستند.",
        "تعداد رکوردهای تطبیق‌یافته با داده حقیقی/حقوقی در جامعه سهام، حق‌تقدم و صندوق‌های سهامی: " + str(matched),
        "کدهای نوع ابزار ناشناخته در گروه سایر/نیازمند بررسی نگه داشته شده‌اند: " + str(other_count),
        "صندوق‌هایی که از نام آن‌ها زیرگروه دقیق با اطمینان قابل تشخیص نبود: " + str(uncertain_fund_count),
        "تاریخچه تا ۹۰ روز نگهداری می‌شود؛ برای تداوم آن فایل history.json باید در مخزن GitHub ثبت شود."
    ]

    report = {
        "date": market_date_fmt,
        "updateTime": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        "status": "گزارش خودکار بازار؛ " + (market_state or "وضعیت نامشخص"),
        "analysis": analysis,
        "comparison": "درصد تغییر شاخص کل و هم‌وزن با مبنای قیمت روز قبل محاسبه شده است.",
        "outlook": "ارزیابی روند بازار باید در کنار ارزش معاملات سهام، رفتار حقیقی‌ها و روند شاخص‌ها انجام شود.",
        "indices": {
            "total": total_index,
            "totalChange": total_change,
            "totalChangePercent": round(total_pct, 4) if total_pct is not None else None,
            "equal": equal_index,
            "equalChange": equal_change,
            "equalChangePercent": round(equal_pct, 4) if equal_pct is not None else None,
            "relativePerformance": round(total_pct - equal_pct, 4) if total_pct is not None and equal_pct is not None else None,
            "farabourse": None,
            "farabourseChange": None
        },
        "market": {
            "value": round(total_value_bn, 2),
            "volume": total_volume,
            "trades": total_trades,
            "retailValue": round(money_bn_toman(equity_turnover_rial), 2),
            "retailValueLabel": "ارزش معاملات سهام و صندوق‌های سهامی",
            "retailValueIsEstimate": True,
            "retailValueNote": "جمع ارزش معاملات سهام عادی، حق‌تقدم و صندوق‌های سهامی؛ به دلیل نبود پرچم قطعی معاملات بلوکی، معادل دقیق معاملات خرد نیست.",
            "retailChange": None,
            "equityVolume": equity_volume,
            "equityTrades": int(equity_trades),
            "buyPower": round(buy_power, 4) if buy_power is not None else None,
            "positive": positive,
            "negative": negative,
            "unchanged": unchanged,
            "commonActive": len(common_active),
            "rightsActive": len(rights_active),
            "equityFundsActive": len(equity_funds_active),
            "buyerOccurrences": int(buyer_occurrences),
            "sellerOccurrences": int(seller_occurrences),
            "uniqueTraders": None,
            "marketValueRial": total_value_rial
        },
        "liquidity": {
            "realBuy": round(money_bn_toman(rb_money), 2),
            "realSell": round(money_bn_toman(rs_money), 2),
            "net": round(net_money_bn, 2),
            "fundFlow": round(net_money_bn, 2),
            "realBuyVolume": rbv,
            "realSellVolume": rsv,
            "realNetVolume": rbv - rsv,
            "legalBuyVolume": lbv,
            "legalSellVolume": lsv,
            "isEstimate": True,
            "unit": "billion_toman"
        },
        "quality": {
            "average5": round(avg5, 2) if avg5 is not None else None,
            "average20": round(avg20, 2) if avg20 is not None else None,
            "ratio": round(ratio20, 4) if ratio20 is not None else None,
            "historyDays": len(history),
            "description": "میانگین‌ها بر اساس تاریخچه واقعی ثبت‌شده ارزش معاملات سهام و صندوق‌های سهامی محاسبه می‌شوند."
        },
        "instrumentGroups": groups,
        "instrumentSubgroups": subgroups,
        "dataValidation": {
            "marketWatchQtcSumRial": marketwatch_qtc_sum,
            "officialOverviewTurnoverRial": total_value_rial,
            "marketWatchToOverviewRatio": round(qtc_to_overview_ratio, 4) if qtc_to_overview_ratio is not None else None,
            "equityUniverseToOverviewRatio": round(equity_turnover_rial / total_value_rial, 4) if total_value_rial > 0 else None,
            "turnoverTotalsReconciled": bool(qtc_to_overview_ratio is not None and 0.8 <= qtc_to_overview_ratio <= 1.2),
            "groupTurnoverNote": "جمع qtc در سطح همه ابزارها با رقم market_overview هم‌خوانی کامل ندارد؛ ارزش گروه‌ها برای تحلیل اولیه است و نباید بدون بررسی دامنه معاملات با یکدیگر جمع شود."
        },
        "industries": [],
        "influential": [],
        "demand": [],
        "supply": [],
        "strengths": [],
        "weaknesses": [],
        "scenarios": [],
        "opportunities": [],
        "unusual": [],
        "dataNotes": data_notes,
        "history": history
    }

    save_json(HISTORY_FILE, history_doc)
    save_json(REPORT_FILE, report)

    # Basic integrity checks for CI.
    with open(REPORT_FILE, encoding="utf-8") as f:
        check = json.load(f)
    if check.get("date") != market_date_fmt:
        raise RuntimeError("Report date validation failed")
    if check["market"]["commonActive"] != len(common_active):
        raise RuntimeError("Common-stock classification validation failed")
    if len(history) > HISTORY_DAYS:
        raise RuntimeError("History retention validation failed")

    print("REPORT CREATED SUCCESSFULLY")
    print("Date:", market_date_fmt)
    print("All market instruments:", len(watch))
    print("Common stocks traded:", len(common_active))
    print("Rights traded:", len(rights_active))
    print("Equity funds traded:", len(equity_funds_active))
    print("Positive / negative / unchanged:", positive, negative, unchanged)
    print("Equity-universe turnover (billion toman):", report["market"]["retailValue"])
    print("Matched investor rows:", matched)
    print("Unknown instruments:", other_count)
    print("History days:", len(history))
    print("Files:", REPORT_FILE, HISTORY_FILE)

if __name__ == "__main__":
    main()
