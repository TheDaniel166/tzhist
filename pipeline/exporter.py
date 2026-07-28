"""Export parsed tzhist data to a SQLite database that Moira can query.

Schema
------
zones          — zone_name, azn, source_file
zone_intervals — all UNTIL-delimited intervals for each zone (raw parsed fields)
rules          — DST rule records (from tzhist sources + standard tzdata main.zi)
metadata       — build information (tzdata version, build date, etc.)

The heavy lifting (DST transition computation, interval → UTC offset lookup)
lives in moira_location_services/timezone_history.py, which reads this database.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path

from .parser import ZoneRecord, ZoneInterval, RuleRecord, parse_offset, _MONTHS

# Sentinel for "beginning of time" (used when a zone's first interval has no
# explicit start — i.e., it starts at Local Mean Time from time immemorial).
UNIX_BEGINNING = -(2 ** 53)

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS zones (
    zone_name   TEXT PRIMARY KEY,
    azn         INTEGER,          -- Astrodienst Zone Number, NULL if not defined
    source_file TEXT NOT NULL     -- 'world', 'usa', 'canada'
);

CREATE TABLE IF NOT EXISTS zone_intervals (
    zone_name    TEXT    NOT NULL REFERENCES zones(zone_name),
    seq          INTEGER NOT NULL,   -- 0-based order within the zone
    stdoff       INTEGER NOT NULL,   -- Standard UTC offset in seconds (no DST)
    rules        TEXT    NOT NULL,   -- '-', rule name, or fixed offset ('1:00')
    format       TEXT    NOT NULL,   -- Abbreviation template, e.g. 'CE%%sT'
    until_unix   INTEGER,            -- NULL = this interval has no end
    PRIMARY KEY (zone_name, seq)
);
CREATE INDEX IF NOT EXISTS idx_intervals_lookup
    ON zone_intervals (zone_name, until_unix);

CREATE TABLE IF NOT EXISTS rules (
    rule_name    TEXT    NOT NULL,
    from_year    INTEGER NOT NULL,
    to_year      INTEGER,            -- NULL = 'max' (ongoing)
    month        INTEGER NOT NULL,   -- 1-12
    day_spec     TEXT    NOT NULL,   -- e.g. 'lastSun', 'Sun>=8', '15'
    at_seconds   INTEGER NOT NULL,   -- Time of day in seconds
    at_qualifier TEXT    NOT NULL,   -- 'w', 's', 'u'
    save_seconds INTEGER NOT NULL,   -- DST offset (0 = standard, 3600 = +1h DST)
    letter       TEXT    NOT NULL,   -- Substituted into %%s format (may be empty)
    source       TEXT    NOT NULL,   -- 'tzhist' or 'tzdata'
    PRIMARY KEY (rule_name, from_year, to_year, month, day_spec, at_seconds, save_seconds)
);
CREATE INDEX IF NOT EXISTS idx_rules_name ON rules (rule_name);

CREATE TABLE IF NOT EXISTS metadata (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _until_to_unix(interval: ZoneInterval, approx_save: int = 0) -> int | None:
    """Convert a zone interval's UNTIL fields to a Unix timestamp.

    Uses `approx_save` (DST offset in seconds) when the qualifier is 'w'
    (wall clock). For most historical UNTIL dates this is 0 because transitions
    are defined in standard time or UTC.
    """
    if interval.until_year is None:
        return None

    year = interval.until_year
    month = interval.until_month
    day = interval.until_day
    t = interval.until_time

    try:
        dt = datetime(year, month, day) + timedelta(seconds=t.seconds)
    except ValueError:
        # Clamp invalid dates (e.g. day=32 from a parse edge case).
        dt = datetime(year, month, 1) + timedelta(seconds=t.seconds)

    if t.qualifier == "u":
        utc = dt.replace(tzinfo=timezone.utc)
    elif t.qualifier == "s":
        utc = (dt - timedelta(seconds=interval.stdoff)).replace(tzinfo=timezone.utc)
    else:  # 'w'
        utc = (dt - timedelta(seconds=interval.stdoff + approx_save)).replace(
            tzinfo=timezone.utc
        )

    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return int((utc - epoch).total_seconds())


def export_to_sqlite(
    zones: list[ZoneRecord],
    rules: list[RuleRecord],
    db_path: Path,
    tzdata_version: str = "",
) -> None:
    """Write zones, intervals, and rules to a SQLite database at db_path."""
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)

        # ── zones ─────────────────────────────────────────────────────────────
        conn.executemany(
            "INSERT OR REPLACE INTO zones (zone_name, azn, source_file) VALUES (?, ?, ?)",
            [(z.name, z.azn, z.source_file) for z in zones],
        )

        # ── zone_intervals ────────────────────────────────────────────────────
        rows: list[tuple] = []
        for zone in zones:
            for seq, interval in enumerate(zone.intervals):
                until_unix = _until_to_unix(interval)
                rows.append((
                    zone.name,
                    seq,
                    interval.stdoff,
                    interval.rules,
                    interval.format,
                    until_unix,
                ))
        conn.executemany(
            """INSERT OR REPLACE INTO zone_intervals
               (zone_name, seq, stdoff, rules, format, until_unix)
               VALUES (?, ?, ?, ?, ?, ?)""",
            rows,
        )

        # ── rules ─────────────────────────────────────────────────────────────
        rule_rows: list[tuple] = []
        for r in rules:
            rule_rows.append((
                r.name,
                r.from_year,
                r.to_year,
                r.month,
                r.day_spec,
                r.at_time.seconds,
                r.at_time.qualifier,
                r.save_seconds,
                r.letter,
                r.source,
            ))
        conn.executemany(
            """INSERT OR IGNORE INTO rules
               (rule_name, from_year, to_year, month, day_spec,
                at_seconds, at_qualifier, save_seconds, letter, source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rule_rows,
        )

        # ── metadata ──────────────────────────────────────────────────────────
        meta = [
            ("built_at_utc", datetime.now(timezone.utc).isoformat()),
            ("zone_count", str(len(zones))),
            ("rule_count", str(len(rules))),
            ("tzdata_version", tzdata_version),
            ("schema_version", "1"),
        ]
        conn.executemany(
            "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)", meta
        )

        conn.commit()

    print(f"Exported {len(zones)} zones, {len(rules)} rules -> {db_path}")
