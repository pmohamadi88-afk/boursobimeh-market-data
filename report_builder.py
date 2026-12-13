# -*- coding: utf-8 -*-

"""
Build daily market report from TSETMC raw data.

Principles:
- Prefer valid non-zero short/long aliases.
- Do not classify all market-watch instruments as equities.
- Do not publish unverified retail trading value.
- Do not present client-volume proxies as exact money flow.
- Preserve the existing report JSON schema.
"""

import json
import os

from datetime import datetime, timezone


DATA_DIR = os.environ.get("DATA_DIR", "site/data")

RAW = os.path.join(DATA_DIR, "market-raw.json")
QUALITY = os.path.join(DATA_DIR, "data-quality.json")

REPORT = os.path.join(DATA_DIR, "report.json")
HISTORY = os.path.join(DATA_DIR, "liquidity-history.json")


# =========================================================
# 1. ابزارهای عمومی
# =========================================================

def num(value):
    try:
        if value is None:
            return 0.0

        return float(
            str(value).replace(",", "").strip()
        )

    except (ValueError, TypeError):
        return 0.0


def get_value(data, *keys, default=None):
    """
    ابتدا مقدار غیرصفر را انتخاب می‌کند.
    اگر همه مقادیر صفر یا خالی باشند، اولین مقدار موجود را برمی‌گرداند.
    """

    if not isinstance(data, dict):
        return default

    zero_value = None

    for key in keys:

        if key not in data:
            continue

        value = data[key]

        if value is None or value == "":
            continue

        if num(value) != 0:
            return value

        if zero_value is None:
            zero_value = value

    if zero_value is not None:
        return zero_value

    return default


def get_rows(data, key):
    if not isinstance(data, dict):
        return []

    value = data.get(key, [])

    return value if isinstance(value, list) else []


def format_date(value):

    value = str(value or "")

    if len(value) == 8 and value.isdigit():

        return (
            value[0:4]
            + "/"
            + value[4:6]
            + "/"
            + value[6:8]
        )

    return value


def safe_float(value):

    if value is None:
        return None

    return num(value)


def find_overview(raw):

    obj = raw.get("market_overview", {})

    if isinstance(obj, dict):

        overview = obj.get("marketOverview")

        if isinstance(overview, dict):
            return overview

        if isinstance(overview, list) and overview:
            return overview[0]

        return obj

    return {}


# =========================================================
# 2. دریافت داده‌ها
# =========================================================

def main():

    if not os.path.exists(RAW):
        raise RuntimeError(
            f"Missing raw data file: {RAW}"
        )

    with open(RAW, encoding="utf-8") as file:
        raw = json.load(file)

    quality = {}

    if os.path.exists(QUALITY):

        with open(QUALITY, encoding="utf-8") as file:
            quality = json.load(file)

    watch = get_rows(
        raw.get("market_watch", {}),
        "marketwatch"
    )

    clients = get_rows(
        raw.get("client_type", {}),
        "clientTypeAllDto"
    )

    index_rows = get_rows(
        raw.get("indices", {}),
        "indexB1"
    )

    overview = find_overview(raw)

    if not watch:
        raise RuntimeError(
            "Market watch is empty. Report generation stopped."
        )


    # =====================================================
    # 3. استخراج اطلاعات نمادها
    # =====================================================

    traded = []

    positive = 0
    negative = 0
    unchanged = 0

    total_value_rial = 0.0
    total_volume = 0.0
    total_trades = 0

    for row in watch:

        trade_count = num(
            get_value(
                row,
                "ztt",
                "zTotTran",
                "tradeCount"
            )
        )

        if trade_count <= 0:
            continue

        traded.append(row)

        closing_price = num(
            get_value(
                row,
                "pcl",
                "pClosing",
                "closingPrice"
            )
        )

        yesterday_price = num(
            get_value(
                row,
                "py",
                "priceYesterday",
                "pYesterday"
            )
        )

        if closing_price > yesterday_price:
            positive += 1

        elif closing_price < yesterday_price:
            negative += 1

        else:
            unchanged += 1

        value = num(
            get_value(
                row,
                "qtc",
                "qTotCap",
                "totalValue"
            )
        )

        volume
