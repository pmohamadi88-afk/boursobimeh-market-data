# -*- coding: utf-8 -*-
"""Reduce market-raw.json to the fields consumed by report_builder.py.

Run only AFTER data_quality.py, because the quality checker needs the full
TSETMC payload and its diagnostics. The rolling 90-day history is stored
separately in site/data/history.json and is not modified here.
"""
import json
import os
import tempfile
from datetime import datetime, timezone

DATA_DIR = "site/data"
RAW_FILE = os.path.join(DATA_DIR, "market-raw.json")

WATCH_FIELDS = (
    "lva", "lvc", "qtj", "ztt", "qtc", "py", "pcl",
    "yVal", "insCode", "dEven",
)
CLIENT_FIELDS = (
    "insCode", "buy_I_Volume", "sell_I_Volume",
    "buy_N_Volume", "sell_N_Volume", "buy_CountI", "sell_CountI",
)
OVERVIEW_FIELDS = (
    "marketActivityDEven", "indexLastValue", "indexChange",
    "indexEqualWeightedLastValue", "indexEqualWeightedChange",
    "marketActivityQTotCap", "marketActivityQTotTran",
    "marketActivityZTotTran", "marketState", "marketStateTitle",
)


def pick(row, fields):
    return {key: row[key] for key in fields if key in row}


def main():
    if not os.path.exists(RAW_FILE):
        raise RuntimeError(f"File not found: {RAW_FILE}")

    old_size = os.path.getsize(RAW_FILE)
    with open(RAW_FILE, encoding="utf-8") as f:
        raw = json.load(f)

    watch_obj = raw.get("market_watch", {})
    clients_obj = raw.get("client_type", {})
    overview_obj = raw.get("market_overview", {})

    watch = watch_obj.get("marketwatch", []) if isinstance(watch_obj, dict) else []
    clients = clients_obj.get("clientTypeAllDto", []) if isinstance(clients_obj, dict) else []
    overview = overview_obj.get("marketOverview", {}) if isinstance(overview_obj, dict) else {}

    if not isinstance(watch, list) or not watch:
        raise RuntimeError("market_watch.marketwatch is empty; refusing to overwrite raw data")
    if not isinstance(clients, list) or not clients:
        raise RuntimeError("client_type.clientTypeAllDto is empty; refusing to overwrite raw data")
    if not isinstance(overview, dict) or not overview:
        raise RuntimeError("market_overview.marketOverview is empty; refusing to overwrite raw data")

    compact = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "market_overview": {"marketOverview": pick(overview, OVERVIEW_FIELDS)},
        "market_watch": {"marketwatch": [pick(row, WATCH_FIELDS) for row in watch if isinstance(row, dict)]},
        "client_type": {"clientTypeAllDto": [pick(row, CLIENT_FIELDS) for row in clients if isinstance(row, dict)]},
    }

    if not compact["market_watch"]["marketwatch"] or not compact["client_type"]["clientTypeAllDto"]:
        raise RuntimeError("Compacted data is unexpectedly empty; refusing to overwrite raw data")

    directory = os.path.dirname(RAW_FILE)
    fd, temp_path = tempfile.mkstemp(prefix="market-raw-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(compact, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp_path, RAW_FILE)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise

    new_size = os.path.getsize(RAW_FILE)
    reduction = (1 - new_size / old_size) * 100 if old_size else 0
    print(f"Slim market-raw.json: {old_size:,} -> {new_size:,} bytes ({reduction:.1f}% smaller)")
    print(f"Rows retained: {len(compact['market_watch']['marketwatch'])} market, "
          f"{len(compact['client_type']['clientTypeAllDto'])} investor-type")


if __name__ == "__main__":
    main()
