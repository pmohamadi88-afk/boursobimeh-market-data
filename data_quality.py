# -*- coding: utf-8 -*-

import requests
import json
import os

from datetime import datetime, timezone
from collections import Counter


BASE = "https://cdn.tsetmc.com"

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


# ==========================================
# 1. نگاشت نام فیلدهای کوتاه و بلند
# ==========================================

ALIASES = {
    "symbol": ["lva", "symbol"],
    "insCode": ["insCode"],
    "closing": ["pClosing", "pcl"],
    "last": ["pDrCotVal", "pdv"],
    "yesterday": ["priceYesterday", "py"],
    "trade_count": ["zTotTran", "ztt"],
    "volume": ["qTotTran5J", "qtj"],
    "value": ["qTotCap", "qtc"],
    "date": ["dEven"]
}


def get_value(row, field):

    if not isinstance(row, dict):
        return None

    for key in ALIASES.get(field, [field]):

        value = row.get(key)

        if value is not None:
            return value

    return None


def to_number(value):

    try:

        if value is None:
            return 0.0

        return float(
            str(value).replace(",", "").strip()
        )

    except (ValueError, TypeError):
        return 0.0


def normalize_code(value):

    if value is None:
        return None

    return str(value).strip()


def extract_list(data, key):

    if not isinstance(data, dict):
        return []

    value = data.get(key, [])

    return value if isinstance(value, list) else []


def duplicate_count(rows, field):

    values = [
        normalize_code(row.get(field))
        for row in rows
        if row.get(field) is not None
    ]

    return len(values) - len(set(values))


def valid_date(value):

    s = str(value or "").strip()

    return (
        len(s) == 8
        and s.isdigit()
        and s != "00000000"
    )


# ==========================================
# 2. دریافت اطلاعات از TSETMC
# ==========================================

def main():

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
                    "Invalid response structure"
                )

            raw_data[name] = data

        except Exception as error:

            errors.append({
                "source": name,
                "error": str(error)
            })

    os.makedirs("site/data", exist_ok=True)

    # ذخیره داده‌های خام

    with open(
        "site/data/market-raw.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            raw_data,
            file,
            ensure_ascii=False
        )


    # ==========================================
    # 3. استخراج اطلاعات
    # ==========================================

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


    # ==========================================
    # 4. بررسی اولیه منابع
    # ==========================================

    checks = []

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
            "passed": overview is not None
        }

    ])


    # ==========================================
    # 5. بررسی شناسه‌های تکراری
    # ==========================================

    market_duplicates = duplicate_count(
        market_watch,
        "insCode"
    )

    client_duplicates = duplicate_count(
        client_type,
        "insCode"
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


    # ==========================================
    # 6. تطبیق نمادها
    # ==========================================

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


    # ==========================================
    # 7. بررسی فیلدهای ضروری
    # ==========================================

    required_fields = [
        "insCode",
        "closing",
        "last",
        "value"
    ]

    missing_fields = Counter()

    for row in market_watch:

        for field in required_fields:

            if get_value(row, field) is None:
                missing_fields[field] += 1

    checks.append({

        "check": "market_watch_required_fields",

        "passed": sum(missing_fields.values()) == 0,

        "missing": dict(missing_fields)

    })


    # ==========================================
    # 8. استخراج تاریخ معتبر بازار
    # ==========================================

    dates = sorted({

        str(get_value(row, "date")).strip()

        for row in market_watch

        if valid_date(
            get_value(row, "date")
        )

    })

    overview_date = ""

    if isinstance(overview, dict):

        overview_date = str(
            overview.get(
                "marketActivityDEven", ""
            )
        ).strip()

    if dates:

        market_date = dates[-1]
        market_date_source = "market_watch"

    elif valid_date(overview_date):

        market_date = overview_date
        market_date_source = "market_overview"

    else:

        market_date = None
        market_date_source = None

    checks.append({

        "check": "market_date_available",

        "passed": market_date is not None,

        "value": market_date,

        "source": market_date_source,

        "invalid_date_values": [
            str(row.get("dEven"))
            for row in market_watch
            if not valid_date(row.get("dEven"))
        ][:10]

    })


    # ==========================================
    # 9. تطبیق اطلاعات حقیقی و حقوقی
    # ==========================================

    client_by_code = {

        normalize_code(row.get("insCode")): row

        for row in client_type

        if row.get("insCode") is not None

    }

    common_rows = [

        row for row in market_watch

        if normalize_code(
            row.get("insCode")
        ) in client_by_code

    ]

    # فقط نمادهای دارای معامله واقعی

    active_rows = [

        row for row in common_rows

        if to_number(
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

            "instrument_flow":
                row.get("flow"),

            "instrument_group":
                row.get("cGrValCot"),

            "has_daily_trade": True

        })


    # ==========================================
    # 10. نمونه داده‌های تشخیصی
    # ==========================================

    diagnostics = {

        "market_watch_dates": dict(
            Counter(
                str(row.get("dEven"))
                for row in market_watch
            )
        ),

        "market_overview": overview,

        "market_watch_samples":
            market_watch[:5],

        "client_type_samples":
            client_type[:5],

        "indices_date_samples": [

            {
                key: row.get(key)

                for key in [
                    "insCode",
                    "dEven",
                    "hEven"
                ]

                if key in row

            }

            for row in indices[:5]

        ],

        "matched_samples": matched_samples,

        "active_common_symbols": len(active_rows),

        "common_symbols": len(common_rows)

    }


    # ==========================================
    # 11. تعیین وضعیت کیفیت داده
    # ==========================================

    failed_checks = [

        item for item in checks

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


    # ==========================================
    # 12. ذخیره خروجی
    # ==========================================

    with open(
        "site/data/data-quality.json",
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
