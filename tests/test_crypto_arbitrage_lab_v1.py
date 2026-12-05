import unittest

from crypto_arbitrage_lab_v1 import D, QUANTITY, PaperLab, parse_book, quote_route
from crypto_arbitrage_lab_worker_v1 import source_timestamp


FEES = {"coinbase": D(60), "kraken": D(80)}


def book(venue, bid, ask, now, size="1"):
    payload = {"bids": [[bid, size]], "asks": [[ask, size]]}
    if venue == "kraken":
        payload = {"error": [], "result": {"XXBTZUSD": payload}}
    return parse_book(venue, payload, now - 0.3, now - 0.1)


def sample(now, sell_bid="103000"):
    return {
        "coinbase": book("coinbase", "99900", "100000", now),
        "kraken": book("kraken", sell_bid, str(D(sell_bid) + 100), now),
    }


class CryptoArbitrageLabTest(unittest.TestCase):
    def test_level_sweep_fees_and_inadequate_depth(self):
        buy = parse_book("coinbase", {
            "bids": [["99900", "1"]],
            "asks": [["101000", "0.004", 3], ["100000", "0.001", 1]],
        }, 9.7, 9.9)
        sell = sample(10)["kraken"]
        quote = quote_route(buy, sell, FEES, 10)
        self.assertEqual(quote.ask_value_usd, D(504))
        self.assertEqual(quote.bid_value_usd, D(515))
        self.assertEqual(quote.cost_usd, D(504) * D("1.0002") * D("1.006"))
        self.assertEqual(quote.proceeds_usd, D(515) * D("0.9998") * D("0.992"))
        thin = book("coinbase", "99900", "100000", 10, size="0.0049")
        self.assertIsNone(quote_route(thin, sell, FEES, 10))
        self.assertIsNone(quote_route(buy, sell, FEES, 14))
        self.assertIsNone(quote_route(buy, sample(8)["kraken"], FEES, 10))

    def test_delayed_fill_dedup_outage_and_rearm(self):
        lab = PaperLab(FEES)
        lab.observe(sample(10), 10)
        lab.observe(sample(11), 11)  # requests began before latency floor
        self.assertEqual(lab.counts["paper_pair"], 0)
        lab.observe(sample(15), 15)
        lab.observe({}, 20)
        lab.observe(sample(25), 25)
        self.assertEqual(lab.counts["opportunities"], 1)
        self.assertEqual(lab.counts["paper_pair"], 1)
        self.assertEqual(lab.btc["coinbase"], D("0.025") + QUANTITY)
        self.assertEqual(lab.btc["kraken"], D("0.025") - QUANTITY)
        self.assertEqual(sum(lab.usd.values()) - 5000, lab.paper_net_usd)
        lab.observe(sample(30, "101000"), 30)  # gross positive, net negative
        lab.observe(sample(35), 35)
        self.assertEqual(lab.counts["opportunities"], 2)

    def test_edge_loss_expiry_and_cash_veto(self):
        lab = PaperLab(FEES)
        lab.usd["coinbase"] = D(0)
        lab.observe(sample(10), 10)
        lab.observe(sample(15, "101000"), 15)
        lab.observe(sample(20), 20)
        lab.observe({}, 36)
        lab.observe(sample(40), 40)
        lab.observe(sample(45, "101000"), 45)
        lab.observe(sample(50), 50)
        lab.observe(sample(55), 55)
        self.assertEqual(lab.counts["opportunities"], 3)
        self.assertEqual([event["outcome"] for event in lab.recent],
                         ["edge_lost", "expired", "inventory_blocked"])
        self.assertEqual(lab.paper_net_usd, 0)

    def test_malformed_books_and_source_timestamp(self):
        with self.assertRaises(ValueError):
            book("coinbase", "100000", "100000", 10)
        with self.assertRaises(ValueError):
            book("coinbase", "NaN", "100000", 10)
        with self.assertRaises(ValueError):
            parse_book("kraken", {"error": ["EGeneral"], "result": {}}, 0, 1)
        self.assertEqual(source_timestamp("coinbase", {"time": "1970-01-01T00:00:02Z"}), 2)
        self.assertEqual(source_timestamp("bitstamp", {"microtimestamp": "2000000"}), 2)
        self.assertIsNone(source_timestamp("kraken", {}))
