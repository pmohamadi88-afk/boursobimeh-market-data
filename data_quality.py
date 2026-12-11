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


def extract_list(data, key):
    value = data.get(key, [])
    return value if isinstance(value, list) else []


def normalize_code(value):
    if value is None:
        return None
    return str(value).strip()


def duplicate_count(rows, field):
    values = [
        normalize_code(row.get(field))
        for row in rows
        if row.get(field) is not None
    ]
    return len(values) - len(set(values))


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
                raise ValueError("Invalid response structure")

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

    overview = raw_data.get(
        "market_overview", {}
    ).get("marketOverview")

    checks = []

    # بررسی دریافت چهار منبع
    for name in ENDPOINTS:

        checks.append({
            "check": "source_" + name,
            "passed": name in raw_data
        })

    # بررسی تعداد داده‌ها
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

    # بررسی تکراری بودن شناسه نمادها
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
    # بررسی سازگاری شناسه نمادها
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

    overlap = market_codes.intersection(client_codes)

    checks.append({
        "check": "client_market_overlap",
        "passed": len(overlap) > 0,
        "value": len(overlap)
    })
    # بررسی اطلاعات ناقص
    required_fields = [
        "insCode",
        "pClosing",
        "pDrCotVal",
        "qTotCap"
    ]

    missing_fields = Counter()

    for row in market_watch:

        for field in required_fields:

            if row.get(field) is None:
                missing_fields[field] += 1

    checks.append({
        "check": "market_watch_required_fields",
        "passed": sum(missing_fields.values()) == 0,
        "missing": dict(missing_fields)
    })

    # استخراج تاریخ داده‌های بازار
    dates = sorted({
        str(row.get("dEven")).strip()
        for row in market_watch
        if row.get("dEven") is not None
    })

    valid_dates = [
        d for d in dates
        if len(d) == 8
        and d.isdigit()
        and d != "00000000"
    ]

    overview_date = str(
        overview.get("marketActivityDEven", "")
    ).strip() if isinstance(overview, dict) else ""

    valid_overview_date = (
        len(overview_date) == 8
        and overview_date.isdigit()
        and overview_date != "00000000"
    )

    if valid_dates:
        market_date = valid_dates[-1]
        market_date_source = "market_watch"
    elif valid_overview_date:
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
            d for d in dates if d not in valid_dates
        ][:10]
    })
        
 
        # تطبیق اطلاعات دیده‌بان بازار و معاملات حقیقی/حقوقی
    client_by_code = {
        str(row.get("insCode")): row
        for row in client_type
        if row.get("insCode") is not None
    }

    common_rows = [
        row for row in market_watch
        if str(row.get("insCode")) in client_by_code
    ]

    def to_number(value):
        try:
            return float(value or 0)
        except (ValueError, TypeError):
            return 0

    active_rows = [
        row for row in common_rows
        if to_number(row.get("zTotTran")) > 0
    ]

    selected_rows = (active_rows or common_rows)[:5]

    matched_samples = []

    for row in selected_rows:
        code = str(row.get("insCode"))
        client = client_by_code[code]

        matched_samples.append({
            "symbol": row.get("lva"),
            "insCode": code,
            "closing_price": row.get("pClosing"),
            "last_price": row.get("pDrCotVal"),
            "trade_count": row.get("zTotTran"),
            "trade_volume": row.get("qTotTran5J"),
            "trade_value": row.get("qTotCap"),

            "buy_individual_volume": client.get("buy_I_Volume"),
            "buy_legal_volume": client.get("buy_N_Volume"),
            "sell_individual_volume": client.get("sell_I_Volume"),
            "sell_legal_volume": client.get("sell_N_Volume"),

            "individual_buyers": client.get("buy_CountI"),
            "individual_sellers": client.get("sell_CountI"),

            "has_daily_trade": to_number(row.get("zTotTran")) > 0
        })
    # اطلاعات تشخیصی برای بررسی تاریخ بازار
        diagnostics = {
        "market_watch_dates": dict(
            Counter(
                str(row.get("dEven"))
                for row in market_watch
            )
        ),

        "market_overview": overview,

        "market_watch_samples": market_watch[:3],

        "client_type_samples": client_type[:3],

        "indices_date_samples": [
            {
                key: row.get(key)
                for key in ["insCode", "dEven", "hEven"]
                if key in row
            }
            for row in indices[:5]
        ],

        "matched_samples": matched_samples
    }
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
            "common_symbols": len(overlap)
        },

        "checks": checks,
        "diagnostics": diagnostics,
        "errors": errors,
        "failed_checks": failed_checks
    }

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

    print(json.dumps(
        quality,
        ensure_ascii=False,
        indent=2
    ))

    if quality["status"] != "PASSED":
        raise RuntimeError(
            "Data quality validation failed"
        )


if __name__ == "__main__":
    main()
