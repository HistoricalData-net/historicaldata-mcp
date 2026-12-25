"""Exercise the real stdio process with synthetic daily CSV rows."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check import call, data, handshake, stdio

HEADER = ("date,open,high,low,close,volume,vwap,transactions,adj_open,adj_high,"
          "adj_low,adj_close,adj_volume,adj_vwap,dividend,dividend_type,split\n")
BODY = ("2022-01-03,9,12,8,10,50,10,4,9,12,8,10,50,10,,,\n"
        "2022-01-04,10,15,9,14,40,12,4,10,15,9,14,40,12,1.25,cash,\n")


class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "SYN.csv"
        self.path.write_bytes((HEADER + BODY).encode())
        (self.root / "notes.txt").write_text("not a CSV")

    def query(self, name, **params):
        frames = handshake() + [call(name, params, 3)]
        return stdio(self.root, frames)[-1]

    def test_discovery_and_notifications(self):
        hello, listing = stdio(self.root, handshake())
        self.assertEqual(hello["protocolVersion"], "2025-06-18")
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in listing["tools"]))
        self.assertEqual({t["name"] for t in listing["tools"]},
                         {"read_csv", "summarize_csv", "list_files"})
        self.assertEqual(data(self.query("list_files"))["totalFiles"], 1)

    def test_legacy_text_response(self):
        frames = handshake("2025-03-26") + [call("list_files", {}, 3)]
        hello, _, response = stdio(self.root, frames)
        self.assertEqual(hello["protocolVersion"], "2025-03-26")
        self.assertNotIn("structuredContent", response)
        self.assertEqual(data(response)["files"][0]["file"], "SYN.csv")

    def test_pagination_and_hash(self):
        page = data(self.query("read_csv", file="SYN.csv", columns=["date", "dividend"], limit=1))
        self.assertEqual(page["rows"], [["2022-01-03", ""]])
        self.assertEqual(page["source"]["sha256"], hashlib.sha256(self.path.read_bytes()).hexdigest())
        later = data(self.query("read_csv", file="SYN.csv", columns=["date"], offset=page["nextOffset"],
                                expected_sha256=page["source"]["sha256"]))
        self.assertEqual(later["rows"], [["2022-01-04"]])
        self.assertIsNone(later["nextOffset"])

    def test_changed_input_is_rejected(self):
        self.assertTrue(self.query("read_csv", file="SYN.csv", expected_sha256="0"*64)["isError"])

    def test_blanks_and_decimal_mean(self):
        result = data(self.query("summarize_csv", file="SYN.csv", columns=["close", "dividend"]))
        fields = result["groups"][0]["statistics"]
        self.assertEqual(fields["close"]["mean"], "12")
        self.assertEqual(fields["dividend"]["missing"], 1)
        self.assertEqual(fields["dividend"]["mean"], "1.25")

    def test_inclusive_filters(self):
        result = data(self.query("read_csv", file="SYN.csv", start="2022-01-04", end="2022-01-04",
                                 equals={"dividend_type": "cash"}, columns=["close"]))
        self.assertEqual(result["rows"], [["14"]])

    def test_only_recognized_csv(self):
        (self.root / "misc.csv").write_text("arbitrary,column\n1,2\n")
        for name in ("misc.csv", "notes.txt"):
            self.assertTrue(self.query("read_csv", file=name)["isError"])

    def test_bounded_request(self):
        for limit in (0, 101, True):
            self.assertTrue(self.query("read_csv", file="SYN.csv", limit=limit)["isError"])

    def test_config_files(self):
        for name in ["local", "remote"]:
            config = Path(__file__).parent / "examples" / f"{name}.json"
            self.assertEqual(len(json.loads(config.read_bytes())["mcpServers"]), 1)
