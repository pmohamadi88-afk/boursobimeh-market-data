# -*- coding: utf-8 -*-

import json
import os

from datetime import datetime, timezone
from collections import Counter


DATA_DIR = "site/data"

RAW_FILE = os.path.join(DATA_DIR, "market-raw.json")
QUALITY_FILE = os.path.join(DATA_DIR, "data-quality.json")
REPORT_FILE = os.path.join(DATA_DIR, "report.json")


# ==========================================
# ابزارهای عمومی
# ==========================================

def number(value):
    try:
        if value is None:
            return 0.0

        return float(
            str(value).replace(",", "").strip()
        )

    except (ValueError, TypeError):
        return 0.0


def get_value(data, *keys, default=None):

    if not isinstance(data, dict):
        return default

    zero_value = None

    for key in keys:

        value = data.get(key)

        if value is None or value == "":
            continue

        if number(value) != 0:
            return value

        if zero_value is None:
            zero_value = value

    if zero_value is not None:
        return zero_value

    return default


def get_list(data, key):

    if not isinstance(data, dict):
        return []

    value = data.get(key, [])

    return value if isinstance(value, list) else []


def format_date(value):

    value = str(value or "")

    if len(value) == 8 and value.isdigit():
        return (
            value[:4] + "/" +
            value[4:6] + "/" +
            value[6:8]
        )

    return value


def load_json(path):

    if not os.path.exists(path):
        raise RuntimeError(
            "File not found: " + path
        )

    with open(path, encoding="utf-8") as file:
        return json.load(file)


def find_overview(raw):

    obj = raw.get("market_overview", {})

    if not isinstance(obj, dict):
        return {}

    overview = obj.get("marketOverview")

    if isinstance(overview, dict):
        return overview

    if isinstance(overview, list) and overview:
        return overview[0]

    return {}


# ==========================================
# شروع ساخت گزارش
# ==========================================

def main():

    os.makedirs(DATA_DIR, exist_ok=True)

    print("Loading market data...")

    raw = load_json(RAW_FILE)

    quality = {}

    if os.path.exists(QUALITY_FILE):
        quality = load_json(QUALITY_FILE)

    watch = get_list(
        raw.get("market_watch", {}),
        "marketwatch"
    )

    clients = get_list(
        raw.get("client_type", {}),
        "clientTypeAllDto"
    )

    index_rows = get_list(
        raw.get("indices", {}),
        "indexB1"
    )

    overview = find_overview(raw)

    if not watch:
        raise RuntimeError("Market watch is empty")

    if not overview:
        raise RuntimeError("Market overview is empty")

    # ======================================
    # تاریخ بازار
    # ======================================

    market_date = (
        quality.get("market_date")
        or get_value(
            overview,
            "marketActivityDEven"
        )
    )

    if not market_date:
        dates = [
            str(row.get("dEven"))
            for row in watch
            if row.get("dEven")
            and len(str(row.get("dEven"))) == 8
            and str(row.get("dEven")) != "00000000"
        ]

        if dates:
            market_date = sorted(dates)[-1]

    if not market_date:
        raise RuntimeError("Market date is unavailable")

    # ======================================
    # اطلاعات معاملات بازار
    # ======================================

    traded = []

    positive = 0
    negative = 0
    unchanged = 0

    total_value = 0
    total_volume = 0
    total_trades = 0

    for row in watch:

        trade_count = number(
            get_value(
                row,
                "ztt",
                "zTotTran"
            )
        )

        if trade_count <= 0:
            continue

        traded.append(row)

        closing = number(
            get_value(
                row,
                "pcl",
                "pClosing"
            )
        )

        yesterday = number(
            get_value(
                row,
                "py",
                "priceYesterday"
            )
        )

        if closing > yesterday:
            positive += 1

        elif closing < yesterday:
            negative += 1

        else:
            unchanged += 1

        total_value += number(
            get_value(
                row,
                "qtc",
                "qTotCap"
            )
        )

        total_volume += number(
            get_value(
                row,
                "qtj",
                "qTotTran5J"
            )
        )

        total_trades += trade_count

    # ======================================
    # اطلاعات رسمی نمای کلی بازار
    # ======================================

    overview_value = number(
        get_value(
            overview,
            "marketActivityQTotCap"
        )
    )

    overview_volume = number(
        get_value(
            overview,
            "marketActivityQTotTran"
        )
    )

    overview_trades = number(
        get_value(
            overview,
            "marketActivityZTotTran"
        )
    )

    if overview_value > 0:
        total_value = overview_value

    if overview_volume > 0:
        total_volume = overview_volume

    if overview_trades > 0:
        total_trades = overview_trades

    # تبدیل ریال به میلیارد تومان
    market_value = total_value / 10000000000

    # ======================================
    # شاخص‌ها
    # ======================================

    total_index = number(
        get_value(
            overview,
            "indexLastValue"
        )
    )

    total_change = number(
        get_value(
            overview,
            "indexChange"
        )
    )

    equal_index = number(
        get_value(
            overview,
            "indexEqualWeightedLastValue"
        )
    )

    equal_change = number(
        get_value(
            overview,
            "indexEqualWeightedChange"
        )
    )

    # ======================================
    # تطبیق حقیقی و حقوقی
    # ======================================

    client_map = {
        str(row.get("insCode")): row
        for row in clients
        if row.get("insCode") is not None
    }

    real_buy = 0
    real_sell = 0

    legal_buy = 0
    legal_sell = 0

    matched_count = 0

    for row in traded:

        code = str(row.get("insCode"))

        client = client_map.get(code)

        if not client:
            continue

        matched_count += 1

        real_buy += number(
            client.get("buy_I_Volume")
        )

        real_sell += number(
            client.get("sell_I_Volume")
        )

        legal_buy += number(
            client.get("buy_N_Volume")
        )

        legal_sell += number(
            client.get("sell_N_Volume")
        )

    # نسبت حجم خرید حقیقی به فروش حقیقی
    if real_sell > 0:
        buy_power = real_buy / real_sell
    else:
        buy_power = None

    real_net_volume = real_buy - real_sell

    # ======================================
    # وضعیت داده‌ها
    # ======================================

    quality_status = quality.get(
        "status",
        "UNKNOWN"
    )

    if quality_status != "PASSED":
        raise RuntimeError(
            "Data quality is not PASSED"
        )

    # ======================================
    # توضیحات گزارش
    # ======================================

    if positive > negative:
        market_analysis = (
            "تعداد نمادهای مثبت بیشتر از نمادهای منفی است."
        )

    elif negative > positive:
        market_analysis = (
            "تعداد نمادهای منفی بیشتر از نمادهای مثبت است."
        )

    else:
        market_analysis = (
            "تعداد نمادهای مثبت و منفی تقریباً برابر است."
        )

    comparison = (
        "مقایسه شاخص کل و شاخص هم‌وزن "
        "برای بررسی وضعیت عمومی بازار."
    )

    outlook = (
        "ارزیابی روند بازار نیازمند بررسی "
        "ارزش معاملات، شاخص‌ها و رفتار معامله‌گران است."
    )

    # ======================================
    # ساختار گزارش نهایی
    # ======================================

    report = {

        "date": format_date(market_date),

        "updateTime": datetime.now(
            timezone.utc
        ).strftime("%H:%M UTC"),

        "status": "گزارش خودکار بازار",

        "analysis": market_analysis,

        "comparison": comparison,

        "outlook": outlook,

        "indices": {

            "total": total_index,
            "totalChange": total_change,

            "equal": equal_index,
            "equalChange": equal_change,

            "farabourse": None,
            "farabourseChange": None
        },

        "market": {

            "value": round(market_value, 2),

            "volume": total_volume,

            "trades": total_trades,

            "retailValue": None,

            "retailChange": None,

            "buyPower": (
                round(buy_power, 4)
                if buy_power is not None
                else None
            ),

            "positive": positive,

            "negative": negative,

            "unchanged": unchanged
        },

        "liquidity": {

            "realBuy": None,

            "realSell": None,

            "net": None,

            "fundFlow": None,

            "realBuyVolume": real_buy,

            "realSellVolume": real_sell,

            "realNetVolume": real_net_volume,

            "legalBuyVolume": legal_buy,

            "legalSellVolume": legal_sell
        },

        "quality": {

            "average5": None,

            "average20": None,

            "ratio": None,

            "description": (
                "اطلاعات میانگین‌های تاریخی "
                "پس از ایجاد آرشیو محاسبه خواهد شد."
            )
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

        "dataNotes": [

            "داده‌ها از سرویس TSETMC دریافت شده‌اند.",

            "ارزش معاملات از نمای کلی رسمی بازار گرفته شده است.",

            "خرید و فروش حقیقی و حقوقی بر اساس حجم گزارش شده‌اند.",

            "پول حقیقی دقیق بدون داده ارزش معاملات تفکیک‌شده منتشر نمی‌شود.",

            "تعداد مثبت و منفی بر اساس کل ابزارهای دارای معامله محاسبه شده است.",

            "اطلاعات ابزارهای مالی مختلف هنوز به تفکیک سهام عادی طبقه‌بندی نشده‌اند.",

            "تعداد نمادهای دارای اطلاعات مشترک حقیقی و حقوقی: "
            + str(matched_count)

        ],

        "history": []

    }

    # ======================================
    # ذخیره گزارش
    # ======================================

    with open(
        REPORT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            ensure_ascii=False,
            indent=2
        )

    # ======================================
    # بررسی خروجی
    # ======================================

    if not os.path.exists(REPORT_FILE):
        raise RuntimeError("Report file was not created")

    if os.path.getsize(REPORT_FILE) == 0:
        raise RuntimeError("Report file is empty")

    print("--------------------------------")
    print("REPORT CREATED SUCCESSFULLY")
    print("--------------------------------")

    print("File:", REPORT_FILE)

    print("Date:", report["date"])

    print("Index:", total_index)

    print("Market value:", market_value)

    print("Traded instruments:", len(traded))

    print("Matched client records:", matched_count)

    print("File size:", os.path.getsize(REPORT_FILE))


if __name__ == "__main__":
    main()
