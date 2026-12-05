"""Depth-based, forward-only PAPER model for BTC/USD spot research."""

from collections import Counter, deque
from dataclasses import asdict, dataclass
from decimal import Decimal
from itertools import permutations


D = Decimal
BPS = D(10_000)
QUANTITY = D("0.005")
MIN_EDGE_BPS = D(5)
LATENCY_BUFFER_BPS = D(2)  # per leg, in addition to observed price changes
MIN_DELAY = 1.0
MAX_DELAY = 15.0
MAX_REQUEST_TIME = 2.0
MAX_BOOK_AGE = 3.0
MAX_SKEW = 1.0
DEPTH = 20


@dataclass(frozen=True)
class Book:
    venue: str
    bids: tuple
    asks: tuple
    requested: float
    received: float


def parse_book(venue, payload, requested, received):
    if venue == "kraken":
        if payload["error"] or len(payload["result"]) != 1:
            raise ValueError("invalid Kraken result")
        payload = next(iter(payload["result"].values()))

    def levels(side, reverse):
        entries = []
        prices = set()
        for row in payload[side]:
            price, size = (D(str(value)) for value in row[:2])
            if not all(value.is_finite() and value > 0 for value in (price, size)):
                raise ValueError("invalid order book level")
            if price in prices:
                raise ValueError("duplicate order book level")
            prices.add(price)
            entries.append((price, size))
        if not entries:
            raise ValueError("empty book side")
        return tuple(sorted(entries, reverse=reverse)[:DEPTH])

    bids, asks = levels("bids", True), levels("asks", False)
    if bids[0][0] >= asks[0][0]:
        raise ValueError("crossed book")
    return Book(venue, bids, asks, requested, received)


def depth_value(levels, quantity):
    remaining = quantity
    value = D(0)
    for price, available in levels:
        size = min(remaining, available)
        value += price * size
        remaining -= size
        if remaining == 0:
            return value
    return None


@dataclass(frozen=True)
class Quote:
    buy: str
    sell: str
    quantity_btc: Decimal
    ask_value_usd: Decimal
    bid_value_usd: Decimal
    cost_usd: Decimal
    proceeds_usd: Decimal

    @property
    def net(self):
        return self.proceeds_usd - self.cost_usd

    @property
    def edge_bps(self):
        return self.net / self.cost_usd * BPS

    @property
    def gross_bps(self):
        return (self.bid_value_usd / self.ask_value_usd - 1) * BPS


def quote_route(buy, sell, fees_bps, now):
    for book in (buy, sell):
        if not (0 <= book.received - book.requested <= MAX_REQUEST_TIME
                and 0 <= now - book.requested <= MAX_BOOK_AGE):
            return None
    if abs(buy.received - sell.received) > MAX_SKEW:
        return None
    ask = depth_value(buy.asks, QUANTITY)
    bid = depth_value(sell.bids, QUANTITY)
    if ask is None or bid is None:
        return None
    cost = ask * (1 + LATENCY_BUFFER_BPS / BPS) * (1 + fees_bps[buy.venue] / BPS)
    proceeds = bid * (1 - LATENCY_BUFFER_BPS / BPS) * (1 - fees_bps[sell.venue] / BPS)
    return Quote(buy.venue, sell.venue, QUANTITY, ask, bid, cost, proceeds)


class PaperLab:
    def __init__(self, fees_bps):
        self.fees_bps = fees_bps.copy()
        self.routes = tuple(permutations(fees_bps, 2))
        self.usd = dict.fromkeys(fees_bps, D(2500))
        self.btc = dict.fromkeys(fees_bps, D("0.025"))
        self.active = set()
        self.pending = {}
        self.recent = deque(maxlen=32)
        self.counts = Counter()
        self.paper_net_usd = D(0)
        self.best_quote = None

    def observe(self, books, now):
        self.counts["samples"] += 1
        self.best_quote = None
        used_venues = set()
        for route in self.routes:
            buy, sell = route
            quote = None
            if buy in books and sell in books:
                quote = quote_route(books[buy], books[sell], self.fees_bps, now)
            started = self.pending.get(route)
            if quote is None:
                self.counts["unusable_routes"] += 1
                if started is not None and now - started > MAX_DELAY:
                    self.finish(route, "expired", None)
                continue
            self.counts["usable_routes"] += 1
            if self.best_quote is None or quote.edge_bps > self.best_quote.edge_bps:
                self.best_quote = quote
            if quote.edge_bps < MIN_EDGE_BPS:
                if started is not None:
                    self.finish(route, "edge_lost", quote)
                self.active.discard(route)
                continue
            if route not in self.active:
                self.active.add(route)
                self.pending[route] = now
                self.counts["opportunities"] += 1
                continue
            if started is None:
                continue
            if now - started > MAX_DELAY:
                self.finish(route, "expired", None)
            elif min(books[buy].requested, books[sell].requested) >= started + MIN_DELAY:
                if buy in used_venues or sell in used_venues:
                    self.finish(route, "book_already_used", quote)
                elif self.usd[buy] < quote.cost_usd or self.btc[sell] < QUANTITY:
                    self.finish(route, "inventory_blocked", quote)
                else:
                    self.usd[buy] -= quote.cost_usd
                    self.usd[sell] += quote.proceeds_usd
                    self.btc[buy] += QUANTITY
                    self.btc[sell] -= QUANTITY
                    self.paper_net_usd += quote.net
                    used_venues.update(route)
                    self.finish(route, "paper_pair", quote)

    def finish(self, route, outcome, quote):
        self.pending.pop(route)
        self.counts[outcome] += 1
        event = {"buy": route[0], "sell": route[1], "outcome": outcome}
        if quote is not None:
            event.update(asdict(quote), net_usd=quote.net, net_bps=quote.edge_bps)
        self.recent.append(event)
