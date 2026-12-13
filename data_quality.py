# -*- coding: utf-8 -*-

import requests
import json
import os

from datetime import datetime, timezone
from collections import Counter


# ==================================================
# 1. تنظیمات
# ==================================================

BASE = "https://cdn.tsetmc.com"

DATA_DIR = "site/data"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.tsetmc.com",
    "Referer": "https://www.tsetmc.com/"
}

ENDPOINTS = {
    "market_overview":
        "/api/MarketData/GetMarketOverview/1",

    "market_watch":
        "/api/ClosingPrice/GetMarketWatch?market=0&paperTypes[0]=1&paperTypes[1]=2&paperTypes[2]=3&paperTypes[3]=4&paperTypes[4]=5&paperTypes[5]=6&paperTypes[6]=7&paperTypes[7]=8&paperTypes[8]=9&withBestLimits=false&hEven=0&RefID=0",

    "client_type":
        "/api/ClientType/GetClientTypeAll",

    "indices":
        "/api/Index/GetIndexB1LastAll/All/1"
}


# ==================================================
# 2. نگاشت فیلدهای داده‌های بازار
# ==================================================

ALIASES = {

    "symbol": ["lva", "symbol"],

    "closing": ["pcl", "pClosing"],

    "last": ["pdv", "pDrCotVal"],

    "yesterday": ["py", "priceYesterday"],

    "trade_count": ["ztt", "zTotTran"],

    "volume": ["qtj", "qTotTran5J"],

    "value": ["qtc", "qTotCap"],

    "date": ["dEven"]

}


# ==================================================
# 3. توابع عمومی
# ==================================================

def number(value):

    try:

        if value is None:
            return 0.0

        return float(
            str(value).replace(",", "").strip()
        )

    except (ValueError, TypeError):

        return 0.0


def get_value(row, field):

    if not isinstance(row, dict):
        return None

    keys = ALIASES.get(field, [field])

    values = []

    for key in keys:

        value = row.get(key)

        if value is not None:
            values.append(value)

    if not values:
        return None

    # اولویت با مقدار غیرصفر است.
    # این موضوع برای پاسخ‌های TSETMC ضروری است.

    for value in values:

        if isinstance(value, bool):
            continue

        try:

            if number(value) != 0:
                return value

        except Exception:
            pass

    # اگر تمام مقادیر صفر باشند،
    # اولین مقدار موجود برگردانده می‌شود.

    return values[0]


def extract_list(data, key):

    if not isinstance(data, dict):
        return []

    value = data.get(key, [])

    return value if isinstance(value, list) else []


def normalize_code(value):

    if value is None:
        return None

    return str(value).strip()


def valid_date(value):

    value = str(value or "").strip()

    return (
        len(value) == 8
        and value.isdigit()
        and value != "00000000"
    )


def duplicate_count(rows):

    codes = [

        normalize_code(row.get("insCode"))

        for row in rows

        if row.get("insCode") is not None

    ]

    return len(codes) - len(set(codes))


# ==================================================
# 4. دریافت اطلاعات
# ==================================================

def download_data():

    session = requests.Session()

    session.headers.update(HEADERS)

    raw_data = {}

    errors = []

    for name, endpoint in ENDPOINTS.items():

        print("Downloading:", name)

        try:

            response = session.get(
                BASE + endpoint,
                timeout=40
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):

                raise ValueError(
                    "Invalid JSON structure"
                )

            raw_data[name] = data

        except Exception as error:

            errors.append({

                "source": name,

                "error": str(error)

            })

    os.makedirs(DATA_DIR, exist_ok=True)

    with open(
        os.path.join(DATA_DIR, "market-raw.json"),
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            raw_data,
            file,
            ensure_ascii=False
        )

    return raw_data, errors


# ==================================================
# 5. تحلیل و کنترل کیفیت
# ==================================================

def main():

    raw_data, errors = download_data()

    market_watch = extract_list(
        raw_data.get("market_watch", {}),
        "marketwatch"
    )

    client_type = extract_list(
        raw_data.get("client_type", {}),
        "clientTypeAllDto"
    )

    indices = extract_list(
        raw_data.get("indices", {}),
        "indexB1"
    )

    overview = (
        raw_data.get(
            "market_overview", {}
        ).get("marketOverview")
    )

    checks = []


    # ----------------------------------------------
    # بررسی منابع
    # ----------------------------------------------

    for name in ENDPOINTS:

        checks.append({

            "check": "source_" + name,

            "passed": name in raw_data

        })


    checks.extend([

        {
            "check": "market_watch_not_empty",
            "passed": len(market_watch) > 0,
            "value": len(market_watch)
        },

        {
            "check": "client_type_not_empty",
            "passed": len(client_type) > 0,
            "value": len(client_type)
        },

        {
            "check": "indices_not_empty",
            "passed": len(indices) > 0,
            "value": len(indices)
        },

        {
            "check": "market_overview_exists",
            "passed": isinstance(overview, dict)
        }

    ])


    # ----------------------------------------------
    # بررسی شناسه‌ها
    # ----------------------------------------------

    market_duplicates = duplicate_count(
        market_watch
    )

    client_duplicates = duplicate_count(
        client_type
    )

    checks.extend([

        {
            "check": "market_watch_duplicates",
            "passed": market_duplicates == 0,
            "value": market_duplicates
        },

        {
            "check": "client_type_duplicates",
            "passed": client_duplicates == 0,
            "value": client_duplicates
        }

    ])


    # ----------------------------------------------
    # تطبیق شناسه نمادها
    # ----------------------------------------------

    market_codes = {

        normalize_code(row.get("insCode"))

        for row in market_watch

        if row.get("insCode") is not None

    }

    client_codes = {

        normalize_code(row.get("insCode"))

        for row in client_type

        if row.get("insCode") is not None

    }

    overlap = market_codes.intersection(
        client_codes
    )

    checks.append({

        "check": "client_market_overlap",

        "passed": len(overlap) > 0,

        "value": len(overlap)

    })


    # ----------------------------------------------
    # بررسی اطلاعات ضروری
    # ----------------------------------------------

    missing = Counter()

    for row in market_watch:

        for field in [
            "insCode",
            "closing",
            "last",
            "value"
        ]:

            if field == "insCode":

                value = row.get("insCode")

            else:

                value = get_value(row, field)

            if value is None:

                missing[field] += 1

    checks.append({

        "check": "market_watch_required_fields",

        "passed": sum(missing.values()) == 0,

        "missing": dict(missing)

    })


    # ----------------------------------------------
    # تاریخ بازار
    # ----------------------------------------------

    overview_date = None

    if isinstance(overview, dict):

        overview_date = overview.get(
            "marketActivityDEven"
        )

    if valid_date(overview_date):

        market_date = str(overview_date)

        date_source = "market_overview"

    else:

        dates = [

            str(get_value(row, "date"))

            for row in market_watch

            if valid_date(
                get_value(row, "date")
            )

        ]

        if dates:

            market_date = max(dates)

            date_source = "market_watch"

        else:

            market_date = None

            date_source = None

    checks.append({

        "check": "market_date_available",

        "passed": market_date is not None,

        "value": market_date,

        "source": date_source

    })


    # ==================================================
    # 6. تطبیق معاملات حقیقی و حقوقی
    # ==================================================

    client_by_code = {

        normalize_code(row.get("insCode")): row

        for row in client_type

        if row.get("insCode") is not None

    }

    common_rows = [

        row

        for row in market_watch

        if normalize_code(
            row.get("insCode")
        ) in client_by_code

    ]

    active_rows = [

        row

        for row in common_rows

        if number(
            get_value(row, "trade_count")
        ) > 0

    ]

    matched_samples = []

    for row in active_rows[:10]:

        code = normalize_code(
            row.get("insCode")
        )

        client = client_by_code[code]

        matched_samples.append({

            "symbol": get_value(row, "symbol"),

            "insCode": code,

            "closing_price": get_value(
                row, "closing"
            ),

            "last_price": get_value(
                row, "last"
            ),

            "yesterday_price": get_value(
                row, "yesterday"
            ),

            "trade_count": get_value(
                row, "trade_count"
            ),

            "trade_volume": get_value(
                row, "volume"
            ),

            "trade_value": get_value(
                row, "value"
            ),

            "buy_individual_volume":
                client.get("buy_I_Volume"),

            "buy_legal_volume":
                client.get("buy_N_Volume"),

            "sell_individual_volume":
                client.get("sell_I_Volume"),

            "sell_legal_volume":
                client.get("sell_N_Volume"),

            "individual_buyers":
                client.get("buy_CountI"),

            "individual_sellers":
                client.get("sell_CountI"),

            "flow": row.get("flow"),

            "cGrValCot": row.get("cGrValCot")

        })


    # ==================================================
    # 7. اطلاعات تشخیصی
    # ==================================================

    diagnostics = {

        "market_overview": overview,

        "market_watch_samples":
            market_watch[:5],

        "client_type_samples":
            client_type[:5],

        "matched_samples":
            matched_samples,

        "common_symbols":
            len(common_rows),

        "active_common_symbols":
            len(active_rows),

        "market_watch_dates":
            dict(
                Counter(
                    str(row.get("dEven"))
                    for row in market_watch
                )
            ),

        "indices_date_samples": [

            {
                "insCode": row.get("insCode"),

                "dEven": row.get("dEven"),

                "hEven": row.get("hEven")

            }

            for row in indices[:5]

        ]

    }


    # ==================================================
    # 8. نتیجه کنترل کیفیت
    # ==================================================

    failed_checks = [

        item

        for item in checks

        if not item["passed"]

    ]

    quality = {

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "market_date": market_date,

        "status": (

            "PASSED"

            if not failed_checks and not errors

            else "FAILED"

        ),

        "counts": {

            "market_watch": len(market_watch),

            "client_type": len(client_type),

            "indices": len(indices),

            "market_symbols": len(market_codes),

            "client_symbols": len(client_codes),

            "common_symbols": len(overlap),

            "active_common_symbols": len(active_rows)

        },

        "checks": checks,

        "diagnostics": diagnostics,

        "errors": errors,

        "failed_checks": failed_checks

    }


    # ==================================================
    # 9. ذخیره خروجی
    # ==================================================

    with open(
        os.path.join(DATA_DIR, "data-quality.json"),
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            quality,
            file,
            ensure_ascii=False,
            indent=2
        )

    print(
        json.dumps(
            quality,
            ensure_ascii=False,
            indent=2
        )
    )

    if quality["status"] != "PASSED":

        raise RuntimeError(
            "Data quality validation failed"
        )


if __name__ == "__main__":

    main()
