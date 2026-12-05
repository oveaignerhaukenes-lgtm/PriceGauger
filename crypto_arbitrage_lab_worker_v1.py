"""Standalone worker: public spot GETs and bounded PAPER summaries."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import DecimalException
from http.client import HTTPException
import json
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from crypto_arbitrage_lab_v1 import D, MAX_BOOK_AGE, MAX_REQUEST_TIME, PaperLab, parse_book


URLS = {
    "coinbase": "https://api.exchange.coinbase.com/products/BTC-USD/book?level=2",
    "kraken": "https://api.kraken.com/0/public/Depth?pair=XBTUSD&count=20",
    "bitstamp": "https://www.bitstamp.net/api/v2/order_book/btcusd/?group=1",
}
# Explicit scenario assumptions in basis points. Override for measured fee tiers.
DEFAULT_FEES = {"coinbase": D(60), "kraken": D(80), "bitstamp": D(60)}
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
REPORT_INTERVAL = 300


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def source_timestamp(venue, payload):
    if venue == "coinbase" and payload.get("time"):
        return datetime.fromisoformat(payload["time"]).timestamp()
    if venue == "bitstamp" and payload.get("microtimestamp"):
        return int(payload["microtimestamp"]) / 1_000_000
    # Kraken's per-level timestamps date the levels, not the snapshot.
    return None


def fetch_book(venue):
    request = Request(URLS[venue], headers={
        "User-Agent": "PriceGauger-CryptoArbitrageLab/1.0",
        "Accept": "application/json",
        "Cache-Control": "no-cache",
    })
    try:
        opener = build_opener(NoRedirects())
        requested = time.monotonic()
        with opener.open(request, timeout=MAX_REQUEST_TIME) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            age = int(response.headers.get("Age", "0"))
        received = time.monotonic()
        if received - requested > MAX_REQUEST_TIME:
            return None, "slow_request"
        if len(raw) > MAX_RESPONSE_BYTES:
            return None, "oversize"
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return None, "invalid_payload"
        source_time = source_timestamp(venue, payload)
        if age < 0 or age > MAX_BOOK_AGE or (age and source_time is None):
            return None, "stale_cache"
        if source_time is not None and not -1 <= time.time() - source_time <= MAX_BOOK_AGE:
            return None, "stale_source"
        return parse_book(venue, payload, requested, received), "ok"
    except HTTPError as error:
        error.close()
        return None, f"http_{error.code}"
    except (OSError, HTTPException, ValueError, KeyError, TypeError, DecimalException) as error:
        return None, type(error).__name__


def run(fees, interval, once):
    lab = PaperLab(fees)
    report_at = 0.0
    best_since_report = None
    with ThreadPoolExecutor(max_workers=len(fees)) as pool:
        while True:
            started = time.monotonic()
            results = dict(zip(fees, pool.map(fetch_book, fees)))
            books = {venue: book for venue, (book, _) in results.items() if book is not None}
            now = time.monotonic()
            lab.observe(books, now)
            for venue, (_, status) in results.items():
                if status != "ok":
                    lab.counts[f"failed_{venue}"] += 1
            quote = lab.best_quote
            if quote is not None and (best_since_report is None
                                      or quote.edge_bps > best_since_report.edge_bps):
                best_since_report = quote
            if now >= report_at:
                best = best_since_report
                print(json.dumps({
                    "message": "Crypto Arbitrage Lab PAPER summary",
                    "mode": "PAPER",
                    "pair": "BTC/USD",
                    "at": datetime.now(timezone.utc).isoformat(),
                    "feeds": {venue: status for venue, (_, status) in results.items()},
                    "rtt_ms": {venue: round((book.received - book.requested) * 1000)
                               for venue, book in books.items()},
                    "fee_bps": fees,
                    "best_route_since_report": None if best is None else {
                        "buy": best.buy, "sell": best.sell,
                        "gross_bps": round(best.gross_bps, 2), "net_bps": round(best.edge_bps, 2),
                    },
                    "counts": dict(lab.counts),
                    "paper_net_usd": lab.paper_net_usd,
                    "recent": list(lab.recent)[-3:],
                }, default=str), flush=True)
                report_at = now + REPORT_INTERVAL
                best_since_report = None
            if once:
                return 0 if lab.best_quote is not None else 1
            time.sleep(max(0, interval - (time.monotonic() - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="verify one live read-only sample")
    parser.add_argument("--interval", type=int, default=5, choices=range(3, 11), metavar="3-10")
    for venue, fee in DEFAULT_FEES.items():
        parser.add_argument(f"--{venue}-fee-bps", type=D, default=fee)
    args = parser.parse_args()
    fees = {venue: getattr(args, f"{venue}_fee_bps") for venue in DEFAULT_FEES}
    if any(not value.is_finite() or not 0 <= value <= 1000 for value in fees.values()):
        parser.error("fees must be between 0 and 1000 basis points")
    return run(fees, args.interval, args.once)


if __name__ == "__main__":
    raise SystemExit(main())
