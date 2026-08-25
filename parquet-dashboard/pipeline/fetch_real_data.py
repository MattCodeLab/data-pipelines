"""
Downloads the real, already-year-partitioned dataset from data.gov.my:

    https://storage.data.gov.my/transportation/cars_<year>.parquet

for every year from 2000 to 2026, into data/. This is the "real" version of
pipeline/generate_dataset.py - use this on a machine with normal internet
access (this demo was built in a sandboxed environment with no outbound
access to storage.data.gov.my, so the committed data/*.parquet files were
produced by generate_dataset.py instead).

Run with:  uv run python pipeline/fetch_real_data.py
"""

import pathlib
import urllib.error
import urllib.request

FIRST_YEAR = 2000
LAST_YEAR = 2026

BASE_URL = "https://storage.data.gov.my/transportation"
OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        url = f"{BASE_URL}/cars_{year}.parquet"
        out_path = OUT_DIR / f"cars_{year}.parquet"
        try:
            urllib.request.urlretrieve(url, out_path)
            size_kb = out_path.stat().st_size / 1024
            print(f"downloaded {out_path.name} ({size_kb:.1f} KB)")
        except urllib.error.HTTPError as e:
            print(f"skipped {year}: {e.code} {e.reason} ({url})")
        except urllib.error.URLError as e:
            print(f"skipped {year}: {e.reason} ({url})")


if __name__ == "__main__":
    main()
