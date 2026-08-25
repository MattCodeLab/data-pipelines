"""
Generates a synthetic, per-year "car registrations" dataset partitioned into
one Parquet file per year: data/cars_2000.parquet ... data/cars_2026.parquet

Why synthetic? This demo is meant to mirror the real dataset at
https://storage.data.gov.my/transportation/cars_2026.parquet (which is itself
one of a series of cars_<year>.parquet files, 2000-2026). This sandbox has no
outbound network access to storage.data.gov.my, so we generate representative
data locally with the same "one file per year" layout instead. See
pipeline/fetch_real_data.py for the real downloader - run that on a machine
with internet access to replace these files with the real dataset.

Run with:  uv run python pipeline/generate_dataset.py
"""

import datetime
import pathlib
import random

import duckdb

FIRST_YEAR = 2000
LAST_YEAR = 2026

OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "data"

STATES = [
    "Selangor", "Kuala Lumpur", "Johor", "Penang", "Perak", "Kedah",
    "Sabah", "Sarawak", "Negeri Sembilan", "Melaka", "Pahang",
    "Terengganu", "Kelantan", "Perlis", "Putrajaya", "Labuan",
]

# maker -> a few representative model names (flavor only, not period-accurate)
MAKER_MODELS = {
    "PERODUA": ["Myvi", "Axia", "Bezza", "Alza", "Aruz"],
    "PROTON": ["Saga", "Persona", "X50", "X70", "Iriz"],
    "TOYOTA": ["Vios", "Yaris", "Corolla", "Camry", "Hilux"],
    "HONDA": ["City", "Civic", "CR-V", "HR-V", "Accord"],
    "NISSAN": ["Almera", "Serena", "X-Trail"],
    "MAZDA": ["Mazda2", "Mazda3", "CX-5", "CX-8"],
    "MITSUBISHI": ["Triton", "Xpander", "ASX"],
    "HYUNDAI": ["Elantra", "Tucson", "Ioniq 5"],
    "KIA": ["Sportage", "Picanto", "EV6"],
    "BMW": ["3 Series", "X1", "X3"],
    "MERCEDES-BENZ": ["C-Class", "E-Class", "EQA"],
    "VOLKSWAGEN": ["Vento", "Passat", "Tiguan"],
    "TESLA": ["Model 3", "Model Y"],
    "BYD": ["Atto 3", "Dolphin", "Seal"],
}
EV_ONLY_MAKERS = {"TESLA", "BYD"}  # only registered in Malaysia from ~2023
ENGINE_SIZES_CC = [1000, 1300, 1500, 1600, 1800, 2000, 2500, 3000, 3500]


def rows_for_year(year: int) -> int:
    """Registrations grow over time - gives files of visibly different sizes."""
    return int(400 + (year - FIRST_YEAR) * 140)


def fuel_probs(year: int) -> tuple[float, float]:
    """(electric_probability, hybrid_probability) - both ramp up in later years."""
    ev = min(0.35, max(0.0, (year - 2018) * 0.045))
    hybrid = min(0.25, max(0.0, (year - 2009) * 0.02))
    return ev, hybrid


def manual_prob(year: int) -> float:
    """Share of manual transmissions - shrinks as automatics take over."""
    return max(0.05, 0.5 - (year - FIRST_YEAR) * 0.018)


def generate_year(year: int, rng: random.Random) -> list[tuple]:
    makers = list(MAKER_MODELS.keys())
    if year < 2023:
        makers = [m for m in makers if m not in EV_ONLY_MAKERS]

    ev_p, hybrid_p = fuel_probs(year)
    manual_p = manual_prob(year)
    days_in_year = (datetime.date(year, 12, 31) - datetime.date(year, 1, 1)).days + 1

    rows = []
    for _ in range(rows_for_year(year)):
        maker = rng.choice(makers)
        model = rng.choice(MAKER_MODELS[maker])
        state = rng.choice(STATES)

        roll = rng.random()
        if roll < ev_p:
            fuel_type = "Electric"
        elif roll < ev_p + hybrid_p:
            fuel_type = "Hybrid"
        elif roll < ev_p + hybrid_p + 0.75:
            fuel_type = "Petrol"
        else:
            fuel_type = "Diesel"

        transmission = "Manual" if rng.random() < manual_p else "Automatic"

        if fuel_type == "Electric":
            engine_cc = 0  # electric motor, no displacement
        else:
            engine_cc = rng.choice(ENGINE_SIZES_CC)

        price = 35_000 + engine_cc * 15 + rng.randint(0, 15_000)
        if maker in ("BMW", "MERCEDES-BENZ", "TESLA", "VOLKSWAGEN"):
            price += rng.randint(60_000, 120_000)
        if fuel_type == "Electric":
            price += rng.randint(10_000, 40_000)

        reg_date = datetime.date(year, 1, 1) + datetime.timedelta(
            days=rng.randint(0, days_in_year - 1)
        )

        rows.append((reg_date, state, maker, model, fuel_type, transmission, engine_cc, price))
    return rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE cars (
            reg_date DATE,
            state VARCHAR,
            maker VARCHAR,
            model VARCHAR,
            fuel_type VARCHAR,
            transmission VARCHAR,
            engine_cc INTEGER,
            price_myr INTEGER
        )
    """)

    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        rng = random.Random(year)  # seeded per year -> reproducible output
        con.execute("DELETE FROM cars")
        con.executemany(
            "INSERT INTO cars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            generate_year(year, rng),
        )

        out_path = OUT_DIR / f"cars_{year}.parquet"
        # SNAPPY (not ZSTD) so the vendored, dependency-free hyparquet build
        # can decompress it in the browser without an extra wasm codec.
        con.execute(f"""
            COPY (SELECT * FROM cars ORDER BY reg_date)
            TO '{out_path.as_posix()}'
            (FORMAT PARQUET, COMPRESSION SNAPPY)
        """)
        n_rows = con.execute("SELECT COUNT(*) FROM cars").fetchone()[0]
        size_kb = out_path.stat().st_size / 1024
        print(f"wrote {out_path.name}: {n_rows} rows, {size_kb:.1f} KB")

    con.close()


if __name__ == "__main__":
    main()
