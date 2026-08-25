# Parquet dashboard demo

A small, self-contained demo of the idea in
[Hamilton Ulmer's "Customer dashboards on R2 with hyparquet"](https://www.hamiltonulmer.com/customer-dashboards-r2-hyparquet):

> Store data as partitioned Parquet files on cheap object storage, and read
> them **directly from the browser** with a pure-JS Parquet reader that uses
> HTTP range requests — no database, no backend query API.

This demo swaps R2 for a plain local static file server, and the original
dataset for Malaysia's [data.gov.my transportation dataset](https://storage.data.gov.my/transportation/cars_2026.parquet)
(new vehicle registrations), which itself ships as one Parquet file per year:
`cars_2000.parquet` … `cars_2026.parquet`.

## The two ideas being demoed

1. **File partitioning.** Instead of one giant `cars.parquet`, the data is
   split into 27 files, one per year. Picking a year in the UI only ever
   fetches that single file — the other 26 are never touched. This is the
   same trick as Hive-style partitioned tables, just expressed as plain files
   in a folder.
2. **Reading Parquet straight from the browser.** [hyparquet](https://github.com/hyparam/hyparquet)
   parses the Parquet binary format in JS and fetches only the byte ranges it
   actually needs (via `Range: bytes=...` HTTP requests): first a few bytes
   to read the file's footer/schema, then only the column chunks for the
   columns you asked for. The dashboard's "HTTP requests" panel logs every
   single request it makes so you can see this happening.

## Layout

```
parquet-dashboard/
  pipeline/
    generate_dataset.py   # builds data/cars_<year>.parquet (synthetic, see note below)
    fetch_real_data.py    # downloads the real dataset from data.gov.my
  data/
    cars_2000.parquet ... cars_2026.parquet
  frontend/
    index.html, app.js, style.css
    vendor/hyparquet/     # hyparquet, vendored so everything runs fully offline/local
  serve.py                # static file server with real HTTP Range support
```

## Running it

```sh
uv run python serve.py
# then open http://localhost:8000/frontend/
```

Pick a year, click **Inspect file** to fetch just the footer/schema, tick a
few columns, then **Load selected columns**. Compare the "bytes fetched" line
against the full file size, and watch the request log at the bottom of the
page.

Why a custom server? hyparquet needs `Range` requests to be honored (HTTP 206
Partial Content) to avoid downloading whole files. Python's built-in
`http.server` ignores `Range` and always sends the whole file, so
`serve.py` adds just enough logic to behave like a real object store
(S3 / Cloudflare R2 / etc.) would. In production you'd point `asyncBufferFromUrl`
at a real bucket URL instead — the frontend code wouldn't otherwise change.

## About the data

This sandbox has no outbound network access to `storage.data.gov.my`, so the
committed `data/*.parquet` files were generated locally by
`pipeline/generate_dataset.py` — synthetic but structurally realistic
vehicle-registration data (state, maker, model, fuel type, transmission,
engine size, price), with the same "one file per year, 2000–2026" layout as
the real dataset, and trends (more EVs/hybrids and automatics in later years)
baked in so the dashboard has something interesting to group by.

`pipeline/fetch_real_data.py` is the real downloader — run it on a machine
with normal internet access to replace `data/*.parquet` with the actual
data.gov.my files:

```sh
uv run python pipeline/fetch_real_data.py
```

The frontend doesn't care which one produced the files; it just reads
whatever Parquet files are sitting in `data/`.

## Notes / things to try next

- Try unchecking all but one column before loading — the bytes-fetched
  percentage drops sharply, since Parquet stores data column-by-column.
- The vendored `frontend/vendor/hyparquet/` is copied unmodified from the
  [hyparquet](https://www.npmjs.com/package/hyparquet) npm package (MIT
  licensed, zero dependencies) so the whole demo works without any CDN or
  internet access at runtime.
- hyparquet can also push filters down using each row group's min/max
  statistics (`parquetQuery`), which would let a single big file skip
  irrelevant row groups the same way separate per-year files do — a natural
  next experiment if you want to compare "many small files" vs "one big file
  with filter pushdown".
