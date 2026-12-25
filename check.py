"""Check HistoricalData.net MCP over local stdio or the public HTTP endpoint."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ENDPOINT = "https://historicaldata.net/mcp"
PROTOCOL = "2025-06-18"
STOCK = "day_by_symbol/TSLA_day.csv"
MINUTE = "minute_by_symbol/TSLA_minute.csv"
OPTIONS = "day_by_date/2022-08-25_options.csv"
MEMBERS = {
    STOCK: "c9bdf121749575f6c556f33633b891b01253452bc93e334f7e181d1ccba0f9e7",
    MINUTE: "2487641ec9db7eb6b3d0245d87b59dad2e2c955394f76b2af6fe7b37e4bae7c2",
    OPTIONS: "9f39e69a4d5e9f88c24aae08cd44af13423ef4d1e5f9681b98f9dd7b1ca53ee4",
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def request(method, params, request_id=None):
    value = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        value["id"] = request_id
    return value


def handshake(protocol=PROTOCOL):
    return [
        request("initialize", {"protocolVersion": protocol, "capabilities": {},
                               "clientInfo": {"name": "historicaldata-check", "version": "1.0.0"}}, 1),
        request("notifications/initialized", {}),
        request("tools/list", {}, 2),
    ]


def call(name, arguments, number):
    return request("tools/call", {"name": name, "arguments": arguments}, number)


def unpack(reply, expected_id):
    require(reply.get("jsonrpc") == "2.0" and reply.get("id") == expected_id, "Unexpected response ID")
    require("result" in reply and "error" not in reply, "RPC failed")
    return reply["result"]


def data(result):
    require(not result.get("isError"), "Tool call failed")
    if "structuredContent" in result:
        return result["structuredContent"]
    return json.loads(result["content"][0]["text"])


def stdio(root, messages):
    """Send a finite transcript to our local server and close stdin."""
    wire = "".join(json.dumps(item) + "\n" for item in messages)
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(HERE / "mcp.py"), "--root", str(root)],
        input=wire, capture_output=True, text=True, encoding="utf-8", check=True, timeout=90,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    ids = [m["id"] for m in messages if "id" in m]
    require(len(replies) == len(ids), "Notification or message count mismatch")
    return [unpack(r, i) for r, i in zip(replies, ids)]


def check_local(root):
    frames = handshake() + [
        call("list_files", {}, 3),
        call("read_csv", {"file": STOCK, "start": "2022-08-24", "end": "2022-08-25",
                          "columns": ["date", "split"], "expected_sha256": MEMBERS[STOCK]}, 4),
        call("summarize_csv", {"file": MINUTE, "start": "2022-08-25", "end": "2022-08-25",
                               "group_by": "session", "columns": ["close"],
                               "expected_sha256": MEMBERS[MINUTE]}, 5),
        call("summarize_csv", {"file": OPTIONS, "columns": ["iv", "iv_surface"],
                               "equals": {"underlying": "SPY", "type": "call", "expiration": "2022-09-16"},
                               "expected_sha256": MEMBERS[OPTIONS]}, 6),
    ]
    init, tools, *calls = stdio(root, frames)
    require(init["protocolVersion"] == PROTOCOL, "Protocol negotiation failed")
    require({t["name"] for t in tools["tools"]} == {"list_files", "read_csv", "summarize_csv"},
            "Local tool list changed")
    listing, bars, minute, options = map(data, calls)
    require(listing["totalFiles"] == 3, "Unexpected sample file count")
    require(bars["matchedRows"] == 2 and bars["rows"][1] == ["2022-08-25", "1:3"], "Split check failed")
    counts = {g["group"]: g["statistics"]["close"]["count"] for g in minute["groups"]}
    require(counts == {"reg": 390, "pre": 317, "post": 217}, "Session counts differ")
    require(options["scannedRows"] == 32418 and options["matchedRows"] > 0, "Option counts differ")
    for result in (bars, minute, options):
        require(result["completeScan"], "Incomplete file scan")
    stats = options["groups"][0]["statistics"]
    for field in ("iv", "iv_surface"):
        require(stats[field]["count"] + stats[field]["missing"] == options["matchedRows"],
                "Missing-value accounting failed")
    return {"server": init["serverInfo"], "files": 3, "tsla_minute_counts": counts,
            "spy_calls": options["matchedRows"],
            "populated": {k: v["count"] for k, v in stats.items()}}


def samples(stocks, options):
    # Only read three fixed CSV members. Never extract or run bundled scripts.
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name, expected in MEMBERS.items():
            with ZipFile(options if name == OPTIONS else stocks) as archive:
                info = archive.getinfo(name)
                require(info.file_size < 32 * 1024 * 1024, "Unexpected sample file size")
                raw = archive.read(name)
            require(hashlib.sha256(raw).hexdigest() == expected, f"Unexpected sample version: {name}")
            path = root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(raw)
        return check_local(root)


def post(frame):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if frame["method"] != "initialize":
        headers["MCP-Protocol-Version"] = PROTOCOL
    with urlopen(Request(ENDPOINT, data=json.dumps(frame).encode(), headers=headers), timeout=20) as response:
        if "id" not in frame:
            require(response.status == 202, "Expected an accepted notification")
            return None
        return unpack(json.load(response), frame["id"])


def remote():
    """Exercise the stateless JSON endpoint with fixed public queries only."""
    init, ready, listing = handshake()
    server = post(init)
    require(server["protocolVersion"] == PROTOCOL, "Protocol negotiation failed")
    post(ready)
    names = {t["name"] for t in post(listing)["tools"]}
    require({"search_symbol", "get_dataset_schema", "preview_sample"} <= names, "Discovery tools missing")
    spy = data(post(call("search_symbol", {"symbol": "SPY"}, 3)))
    require(spy["symbol"] == "SPY" and spy["stocks"]["found"] and spy["options"]["found"],
            "SPY coverage missing")
    widths = {}
    for i, dataset in enumerate(("stocks-daily", "stocks-minute", "options-eod"), 4):
        preview = data(post(call("preview_sample", {"dataset": dataset, "limit": 1}, i)))
        require(preview["dataset"] == dataset and len(preview["rows"]) == 1, "Sample check failed")
        widths[dataset] = len(preview["columns"])
    return {"server": server["serverInfo"], "tools": sorted(names), "symbol": "SPY", "columns": widths}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--samples", nargs=2, metavar=("STOCK_ZIP", "OPTIONS_ZIP"))
    group.add_argument("--remote", action="store_true", help="Send only built-in demo requests over HTTPS")
    args = parser.parse_args()
    print(json.dumps(remote() if args.remote else samples(*args.samples), indent=2))


if __name__ == "__main__":
    main()
