#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

BASE_URL = "https://api.binance.com"


def http_get_json(path: str, params: dict[str, Any] | None = None, timeout: int = 20) -> Any:
    query = urllib.parse.urlencode(params or {})
    url = f"{BASE_URL}{path}"
    if query:
        url = f"{url}?{query}"

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "binance-public-fetcher/2.0",
            "Accept": "application/json",
        },
        method="GET",
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        body = resp.read().decode(charset)
        return json.loads(body)


def sleep_for_rate_limit(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def fetch_agg_trades_paginated(
    symbol: str,
    start_ms: int,
    end_ms: int,
    per_call_limit: int = 1000,
    pause_s: float = 0.15,
    max_pages: int = 200,
) -> list[dict[str, Any]]:
    """
    Robust pagination for /api/v3/aggTrades using fromId chaining.

    Strategy:
    1. First request uses startTime/endTime/limit to get the first page.
    2. Then continue with fromId = last_a + 1 until:
       - no rows,
       - last trade timestamp > end_ms,
       - page shorter than limit,
       - max_pages reached.
    3. Final filtering keeps only rows in [start_ms, end_ms].

    Notes:
    - This avoids missing data during active windows.
    - Duplicates are deduplicated by aggregate trade id "a".
    """
    all_rows: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    # First page anchored by time window
    first_page = http_get_json(
        "/api/v3/aggTrades",
        {
            "symbol": symbol,
            "startTime": start_ms,
            "endTime": end_ms,
            "limit": per_call_limit,
        },
    )

    if not first_page:
        return []

    for row in first_page:
        trade_id = int(row["a"])
        if trade_id not in seen_ids:
            seen_ids.add(trade_id)
            all_rows.append(row)

    last_id = int(first_page[-1]["a"])
    pages = 1

    while pages < max_pages:
        sleep_for_rate_limit(pause_s)
        page = http_get_json(
            "/api/v3/aggTrades",
            {
                "symbol": symbol,
                "fromId": last_id + 1,
                "limit": per_call_limit,
            },
        )

        if not page:
            break

        added = 0
        max_ts_in_page = -1

        for row in page:
            trade_id = int(row["a"])
            trade_ts = int(row["T"])
            max_ts_in_page = max(max_ts_in_page, trade_ts)

            if trade_id not in seen_ids:
                seen_ids.add(trade_id)
                all_rows.append(row)
                added += 1

        pages += 1
        last_id = int(page[-1]["a"])

        if added == 0:
            break

        # If the API returns a short page, there is usually no more immediate data to chain.
        if len(page) < per_call_limit:
            break

        # Once we have clearly passed the target end, we can stop.
        if max_ts_in_page > end_ms:
            break

    # Final strict time filter
    filtered = [row for row in all_rows if start_ms <= int(row["T"]) <= end_ms]
    filtered.sort(key=lambda x: (int(x["T"]), int(x["a"])))
    return filtered


def fetch_snapshot(symbol: str, hours: int, kline_limit: int) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - hours * 60 * 60 * 1000

    data: dict[str, Any] = {
        "meta": {
            "symbol": symbol,
            "fetched_at_ms": now_ms,
            "window_hours": hours,
            "base_url": BASE_URL,
        }
    }

    data["ticker_price"] = http_get_json("/api/v3/ticker/price", {"symbol": symbol})
    data["book_ticker"] = http_get_json("/api/v3/ticker/bookTicker", {"symbol": symbol})
    data["ticker_24hr"] = http_get_json("/api/v3/ticker/24hr", {"symbol": symbol})
    data["exchange_info"] = http_get_json("/api/v3/exchangeInfo", {"symbol": symbol})
    data["klines_1h"] = http_get_json(
        "/api/v3/klines",
        {"symbol": symbol, "interval": "1h", "limit": kline_limit},
    )
    data["agg_trades"] = fetch_agg_trades_paginated(
        symbol=symbol,
        start_ms=start_ms,
        end_ms=now_ms,
        per_call_limit=1000,
        pause_s=0.15,
        max_pages=200,
    )
    data["meta"]["agg_trade_count"] = len(data["agg_trades"])
    return data


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch robust paginated Binance public endpoints for a symbol.")
    p.add_argument("--symbol", default="BTCUSDC", help="Spot symbol, e.g. BTCUSDC")
    p.add_argument("--hours", type=int, default=2, help="Recent aggTrades window in hours")
    p.add_argument("--kline-limit", type=int, default=100, help="Number of 1h klines to fetch")
    p.add_argument("--out", default="binance_public_snapshot.json", help="Output JSON file")
    return p.parse_args()


def main() -> int:
    args = parse_args()

    try:
        snapshot = fetch_snapshot(
            symbol=args.symbol.upper(),
            hours=args.hours,
            kline_limit=args.kline_limit,
        )
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved snapshot to {out_path.resolve()}")
    print(f"aggTrades fetched: {snapshot['meta']['agg_trade_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
