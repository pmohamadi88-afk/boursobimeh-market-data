import requests
import json
import time
from datetime import datetime, timezone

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


def main():

    session = requests.Session()
    session.headers.update(HEADERS)

    results = []

    for name, endpoint in ENDPOINTS.items():

        url = BASE + endpoint

        print("Testing:", name)

        result = {
            "name": name,
            "url": url
        }

        try:

            response = session.get(url, timeout=30)

            result["http_status"] = response.status_code
            result["bytes"] = len(response.content)

            if response.status_code == 200:

                try:

                    data = response.json()

                    result["success"] = True
                    result["json_valid"] = True

                    if isinstance(data, dict):

                        result["keys"] = list(data.keys())

                        for key, value in data.items():

                            if isinstance(value, list):

                                result["row_count"] = len(value)

                                if value and isinstance(value[0], dict):
                                    result["sample_fields"] = list(value[0].keys())

                                break

                except Exception:

                    result["success"] = False
                    result["error"] = "Invalid JSON"

            else:

                result["success"] = False
                result["error"] = response.text[:300]

        except Exception as error:

            result["success"] = False
            result["error"] = str(error)

        results.append(result)

        print(result)

        time.sleep(1)

    successful = sum(
        1 for item in results if item.get("success")
    )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "successful": successful,
        "total": len(results),
        "results": results
    }

    import os
    os.makedirs("site/data", exist_ok=True)

    with open(
        "site/data/tsetmc-connectivity.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("RESULT:", successful, "/", len(results))


if __name__ == "__main__":
    main()
