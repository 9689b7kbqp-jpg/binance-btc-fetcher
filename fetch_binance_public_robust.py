#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError

BASE_URLS = [
    "https://api.binance.com",
    "https://api-gcp.binance.com",
    "https://api1.binance.com",
    "https://api2.binance.com",
    "https://api3.binance.com",
    "https://api4.binance.com",
]

class BinanceFetchError(RuntimeError):
    pass


def http_get_json(base_url: str, path: str, params: dict[str, Any] | None = None, timeout: int = 20) -> Any:
    query = urllib.parse.urlencode(params or {})
    url = f"{base_url}{path}"
    if query:
        url = f"{url}?{query}"

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "binance-public-fetcher/3.0",
            "Accept": "application/json",
        },
        method="GET",
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        body = resp.read().decode(charset)
        return json.loads(body)


def try_all_base_urls(path: str, params: dict[str, Any] | None = None, timeout: int = 20) -> tuple[Any, str]:
    errors: list[str] = []

    for base_url in BASE_URLS:
        try:
            data = http_get_json(base_url, path, params=params, timeout=timeout)
            return data, base_url
        except HTTPError as e:
            errors.append(f"{base_url} -> HTTP {e.code}")
        except URLError as e:
            errors.append(f"{base_url} -> URL error: {e.reason}")
        except Exception as e:
            errors.append(f"{base_url} -> {type(e).__name__}: {e}")

    raise BinanceFetchError("All Binance base URLs failed:\n" + "\n".join(errors))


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
) -> tuple[list[dict[str, Any]], str]:
    all_rows: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    first_page, used_base = try_all_base_urls(
        "/api/v3/aggTrades",
        {
            "symbol": symbol,
            "startTime": start_ms,
            "endTime": end_ms,
            "limit": per_call_limit,
        },
    )

    if not first_page:
        return [], used_base

    for row in first_page:
        trade_id = int(row["a"])
        if trade_id not in seen_ids:
            seen_ids.add(trade_id)
            all_rows.append(row)

    last_id = int(first_page[-1]["a"])
    pages = 1

    while pages < max_pages:
        sleep_for_rate_limit(pause_s)

        page, _ = try_all_base_urls(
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
        if len(page) < per_call_limit:
            break
        if max_ts_in_page > end_ms:
            break

    filtered = [row for row in all_rows if start_ms <= int(row["T"]) <= end_ms]
    filtered.sort(key=lambda x: (int(x["T"]), int(x["a"])))
    return filtered, used_base


def fetch_snapshot(symbol: str, hours: int, kline_limit: int) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - hours * 60 * 60 * 1000

    ticker_price, base_price = try_all_base_urls("/api/v3/ticker/price", {"symbol": symbol})
    book_ticker, base_book = try_all_base_urls("/api/v3/ticker/bookTicker", {"symbol": symbol})
    ticker_24hr, base_24h = try_all_base_urls("/api/v3/ticker/24hr", {"symbol": symbol})
    exchange_info, base_info = try_all_base_urls("/api/v3/exchangeInfo", {"symbol": symbol})
    klines_1h, base_klines = try_all_base_urls(
        "/api/v3/klines",
        {"symbol": symbol, "interval": "1h", "limit": kline_limit},
    )
    agg_trades, base_agg = fetch_agg_trades_paginated(
        symbol=symbol,
        start_ms=start_ms,
        end_ms=now_ms,
        per_call_limit=1000,
        pause_s=0.15,
        max_pages=200,
    )

    return {
        "meta": {
            "symbol": symbol,
            "fetched_at_ms": now_ms,
            "window_hours": hours,
            "agg_trade_count": len(agg_trades),
            "base_urls_used": {
                "ticker_price": base_price,
                "book_ticker": base_book,
                "ticker_24hr": base_24h,
                "exchange_info": base_info,
                "klines_1h": base_klines,
                "agg_trades": base_agg,
            },
        },
        "ticker_price": ticker_price,
        "book_ticker": book_ticker,
        "ticker_24hr": ticker_24hr,
        "exchange_info": exchange_info,
        "klines_1h": klines_1h,
        "agg_trades": agg_trades,
    }


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch robust paginated Binance public endpoints with official endpoint failover.")
    p.add_argument("--symbol", default="BTCUSDC", help="Spot symbol, e.g. BTCUSDC")
    p.add_argument("--hours", type=int, default=2, help="Recent aggTrades window in hours")
    p.add_argument("--kline-limit", type=int, default=100, help="Number of 1h klines to fetch")
    p.add_argument("--out", default="binance_public_snapshot.json", help="Output JSON file")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    snapshot = fetch_snapshot(
        symbol=args.symbol.upper(),
        hours=args.hours,
        kline_limit=args.kline_limit,
    )
    out_path = Path(args.out)
    out_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved snapshot to {out_path.resolve()}")
    print(f"aggTrades fetched: {snapshot['meta']['agg_trade_count']}")
    print(json.dumps(snapshot["meta"]["base_urls_used"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
