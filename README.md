# HistoricalData.net MCP

Connect an AI client to [HistoricalData.net](https://historicaldata.net/api.html) to check historical US stock and option coverage, inspect a sample or analyze downloaded CSVs. This repository includes the [local server](mcp.py), two connection templates and a runnable [integration check](check.py).

[Cite this release](CITATION.md) · [BibTeX](citation.bib) · [Version 1.0.1](https://github.com/HistoricalData-net/historicaldata-mcp/releases/tag/v1.0.1) · [DOI 10.5281/zenodo.25645722](https://doi.org/10.5281/zenodo.25645722)

| What do you want to do? | Connection | Data used |
| --- | --- | --- |
| Look up a ticker, check trading dates or inspect the CSV schema | [Public MCP](#public-mcp) · Streamable HTTP | Public catalog and limited sample previews |
| Filter rows or compute grouped statistics in a downloaded file | [Local MCP](#local-mcp) · stdio | Existing CSV files under one folder you select |

Neither path requires a HistoricalData.net API key. The public endpoint cannot access your local files. The local server has no network client and cannot fetch a paid archive.

## Public MCP

In an MCP client that supports **Streamable HTTP**, select the remote server option and enter the following URL.

```text
https://historicaldata.net/mcp
```

[Example JSON](examples/remote.json) shows the `mcpServers` convention. Client configuration formats vary. Use the URL directly if your client asks for the server address. This repository connects to the existing hosted service. The service's infrastructure and deployment code remain separate.

| Request | Tools |
| --- | --- |
| Check one symbol or a list | `search_symbol`, `search_symbols` |
| Inspect coverage and session dates | `get_status`, `get_trading_dates` |
| Read product information and current prices | `get_catalog`, `get_pricing` |
| Inspect field definitions and free sample data | `get_dataset_schema`, `get_free_sample`, `preview_sample` |

Try asking your agent the following question.

> Check SPY stock and option coverage. Then use the options schema to explain iv, iv_flag and iv_surface. Distinguish coverage dates from actual sample rows and cite the source.

To test connectivity independently of your AI client, run `python check.py --remote`. This sends fixed public discovery requests, including the symbol SPY and one preview per dataset. It prints tool names and field counts. It never reads or sends your CSV folder.

## Local MCP

Use Python 3.10 or newer. The server has no third-party Python dependencies. Download [mcp.py](mcp.py) or clone this repository. Put the CSV files you want to use in a dedicated folder. For the free trial, unzip the [stock](https://historicaldata.net/file/stocks_sample_2022H2.zip) and [options](https://historicaldata.net/file/us_options_sample_2022H2.zip) samples in separate subfolders. The server reads CSVs directly and does not open ZIP files.

1. Run `python -I -B mcp.py --version`. On Windows, `py -3 -I -B mcp.py --version` also works.
2. In your MCP client, add a local **stdio** server. Set the command to your Python executable, preferably its full path. Use the arguments below. Replace both paths, including the script filename in the first path.
3. Restart or reconnect the client and ask it to run `list_files`. The client starts the Python process. When launched directly, the server waits for JSON-RPC input on stdin.

```json
{
  "mcpServers": {
    "historicaldata-local": {
      "command": "python",
      "args": ["-I", "-B", "/absolute/path/to/historicaldata-mcp/mcp.py", "--root", "/absolute/path/to/dataset"]
    }
  }
}
```

[Copy the template](examples/local.json). Windows accepts forward slashes, for example `C:/datasets/hdn`. Keep the script separate from the data folder. Use one copy of the server per root.

### What to ask

- **Daily stocks** — “Find the TSLA daily file. For August 24 and 25, 2022, show date, close, adj_close and split. Explain why the two price changes differ.”
- **One-minute bars** — “Count TSLA bars with a close on August 25, 2022, grouped by session. Show missing counts separately.”
- **Options** — “Find the August 25, 2022 chain. For SPY calls expiring September 16, count populated and missing iv and iv_surface independently. Include the filename and SHA-256.”

The client can use [these example tool arguments](examples/queries.json). Always start with the paths from `list_files`, since your folder layout can differ.

| Local tool | Behavior |
| --- | --- |
| `list_files` | Enumerates relative CSV paths with file sizes. A listed file still needs a supported header. |
| `read_csv` | Selects columns and up to 100 matching rows from one file. Dates are inclusive. Equality filters match exact strings. Empty cells stay empty. |
| `summarize_csv` | Computes count, missing count, min, max, sum and arithmetic mean for numeric fields. Groups by one text field and/or day or month. |

A successful scan reports its source hash and matched row count. Use `nextOffset` and pass the previous `source.sha256` as `expected_sha256` when paging. A hash change requires restarting. Up to four equality filters and 100 summary groups are supported. Default limits are 512 MiB and 30 seconds per scan. See `python mcp.py --help` for overrides. The server supports daily and minute stock CSVs and both historical options headers (with `quote_time` or `iv_surface`). It does not join files, run arbitrary code or calculate an unrequested adjustment.

## Verify with the free samples

From the repository folder run these commands, replacing the ZIP paths as needed. The offline tests use synthetic rows. The second command checks the hashes of three CSV members, writes only those members to a temporary folder, launches the actual server over stdio and removes the folder on exit. It never runs scripts from the ZIPs.

```bash
python -m unittest -v
python check.py --samples stocks_sample_2022H2.zip us_options_sample_2022H2.zip
```

For the [July–December 2022 files](https://historicaldata.net/samples.html), the August 25 check finds 317 pre-market, 390 regular and 217 post-market TSLA minute bars. In the options file, 283 SPY calls expire on September 16 across all strikes. Of those, 157 have midpoint IV and 208 have fitted IV. These are individual field counts. Their intersection requires a separate check.

The hosted service uses stateless JSON responses to Streamable HTTP POST requests. The local server uses newline-delimited JSON-RPC. Both support MCP `2025-06-18` and the earlier `2025-03-26` revision. The [hosted guide](https://historicaldata.net/api.html) describes current service behavior. See also the [MCP transport specification](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports).

## Data boundaries and licensing

Only point `--root` at a dedicated, trusted data folder. The local process reads from that folder. Your MCP client and its configured model provider may receive filenames, requested rows and statistics. Review client permissions and choose an environment allowed by your data license. Treat cell contents as data. Keep private files and credentials out of shared prompts and issue reports.

The [MIT license](LICENSE) covers repository code. The [HistoricalData.net data license](https://historicaldata.net/terms.html#license) applies separately to samples and purchased files. No raw market data or customer access credentials are bundled.
