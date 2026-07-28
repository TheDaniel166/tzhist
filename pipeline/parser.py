"""Parse preprocessed tzhist .txt zone source files into structured Python objects.

Also usable on main.zi (concatenated tzdata) to extract Rule records needed
for DST resolution of standard timezone references like 'US', 'Chicago', 'EU'.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_MONTHS: dict[str, int] = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "May": 5, "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

_WEEKDAYS: dict[str, int] = {
    "Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6,
}

_TIME_SUFFIX = re.compile(r"([sSwWuUgGzZ])$")
_AZN_COMMENT = re.compile(r"#\s*azn\s*=\s*(\d+)")
_FIXED_DST = re.compile(r"^[+-]?\d")  # rules field is a fixed offset, not a rule name


@dataclass
class ParsedTime:
    seconds: int
    qualifier: str  # 'w' (wall), 's' (standard), 'u' (UTC)


@dataclass
class ZoneInterval:
    stdoff: int           # Standard UTC offset, seconds (no DST)
    rules: str            # '-', rule name, or fixed offset string like '1:00'
    format: str           # Abbreviation pattern, e.g. 'CE%sT', 'CST'
    until_year: int | None
    until_month: int      # default 1
    until_day: int        # default 1
    until_time: ParsedTime


@dataclass
class ZoneRecord:
    name: str
    azn: int | None
    source_file: str
    intervals: list[ZoneInterval] = field(default_factory=list)


@dataclass
class RuleRecord:
    name: str
    from_year: int
    to_year: int | None  # None = 'max'
    month: int           # 1-12
    day_spec: str        # e.g. 'lastSun', 'Sun>=8', '15'
    at_time: ParsedTime
    save_seconds: int    # DST offset, 0 = standard time
    letter: str          # Substituted into %s in format, e.g. 'S', 'D', ''
    source: str = "tzdata"  # 'tzdata' or 'tzhist'


# ── Low-level field parsers ───────────────────────────────────────────────────

def parse_offset(s: str) -> int:
    """Parse signed time offset string → seconds.

    Handles: '1:00', '-5:30', '00:57:12', '-05:48:52', '0'.
    """
    sign = 1
    s = s.strip()
    if s.startswith("-"):
        sign = -1
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    parts = s.split(":")
    h = int(parts[0])
    m = int(parts[1]) if len(parts) > 1 else 0
    sec = int(parts[2]) if len(parts) > 2 else 0
    return sign * (h * 3600 + m * 60 + sec)


def parse_time(s: str) -> ParsedTime:
    """Parse a time-of-day string with optional qualifier → ParsedTime.

    Examples: '2:00', '2:00s', '1:00u', '12u', '0'.
    """
    m = _TIME_SUFFIX.search(s)
    qualifier = "w"
    if m:
        q = m.group(1).lower()
        qualifier = "u" if q in ("u", "g", "z") else ("s" if q == "s" else "w")
        s = s[: m.start()]
    seconds = parse_offset(s) if s else 0
    return ParsedTime(seconds=seconds, qualifier=qualifier)


def _parse_until(
    fields: list[str], start: int
) -> tuple[int | None, int, int, ParsedTime]:
    """Extract optional UNTIL fields from a zone line's field list."""
    if start >= len(fields):
        return None, 1, 1, ParsedTime(0, "w")
    year = int(fields[start])
    month = _MONTHS.get(fields[start + 1], 1) if start + 1 < len(fields) else 1
    day_raw = fields[start + 2] if start + 2 < len(fields) else None
    day = int(day_raw) if (day_raw and re.match(r"^\d+$", day_raw)) else 1
    time_raw = fields[start + 3] if start + 3 < len(fields) else None
    time = parse_time(time_raw) if time_raw else ParsedTime(0, "w")
    return year, month, day, time


def _parse_interval(fields: list[str]) -> ZoneInterval:
    """Parse STDOFF RULES FORMAT [UNTIL...] fields → ZoneInterval."""
    stdoff = parse_offset(fields[0])
    rules = fields[1]
    fmt = fields[2]
    until_year, until_month, until_day, until_time = _parse_until(fields, 3)
    return ZoneInterval(
        stdoff=stdoff,
        rules=rules,
        format=fmt,
        until_year=until_year,
        until_month=until_month,
        until_day=until_day,
        until_time=until_time,
    )


def _parse_rule(fields: list[str]) -> RuleRecord:
    """Parse the fields after 'Rule' → RuleRecord."""
    # NAME FROM TO - IN ON AT SAVE LETTER
    name = fields[0]
    from_year = int(fields[1])
    to_str = fields[2]
    to_year = None if to_str == "max" else (from_year if to_str == "only" else int(to_str))
    # fields[3] is '-'
    month = _MONTHS.get(fields[4], 1)
    day_spec = fields[5]
    at = parse_time(fields[6])
    save = parse_offset(fields[7])
    raw_letter = fields[8] if len(fields) > 8 else "-"
    letter = "" if raw_letter == "-" else raw_letter
    return RuleRecord(
        name=name,
        from_year=from_year,
        to_year=to_year,
        month=month,
        day_spec=day_spec,
        at_time=at,
        save_seconds=save,
        letter=letter,
    )


# ── File parser ───────────────────────────────────────────────────────────────

def parse_file(
    path: Path,
    source_file: str = "",
    zones_only: bool = False,
) -> tuple[list[ZoneRecord], list[RuleRecord]]:
    """Parse a zone source file (tzhist .txt or main.zi).

    Parameters
    ----------
    path:        Path to the file to parse.
    source_file: Label stored in zone records (e.g. 'world', 'usa', 'canada').
    zones_only:  If True, skip Rule parsing (faster for main.zi rule-only scans).

    Returns
    -------
    (zones, rules) — zones is empty when parsing main.zi with zones_only=True.
    """
    zones: list[ZoneRecord] = []
    rules: list[RuleRecord] = []
    current_zone: ZoneRecord | None = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        # Pull AZN from original line before stripping comments.
        azn: int | None = None
        azn_m = _AZN_COMMENT.search(raw_line)
        if azn_m:
            azn = int(azn_m.group(1))

        # Skip commented-out follow directives (## 0 follow ...) entirely.
        if re.match(r"\s*##", raw_line):
            continue

        # Skip historical entries (#! ...) — pre-cutoff parent-zone data,
        # not part of this zone's own transition history.
        if re.match(r"\s*#!", raw_line):
            continue

        # Strip all remaining comments and trailing whitespace.
        stripped = re.sub(r"\s*#.*$", "", raw_line).rstrip()
        if not stripped:
            continue

        fields = stripped.split()
        if not fields:
            continue

        keyword = fields[0]

        # ── Rule record ───────────────────────────────────────────────────────
        if keyword == "Rule" and not zones_only:
            try:
                r = _parse_rule(fields[1:])
                r.source = source_file or "tzdata"
                rules.append(r)
            except (IndexError, ValueError, KeyError):
                pass  # malformed line — skip silently
            continue

        # ── Zone definition ───────────────────────────────────────────────────
        if keyword == "Zone" and len(fields) >= 4:
            zone_name = fields[1]
            current_zone = ZoneRecord(
                name=zone_name, azn=azn, source_file=source_file
            )
            zones.append(current_zone)
            try:
                current_zone.intervals.append(_parse_interval(fields[2:]))
            except (IndexError, ValueError):
                pass
            continue

        # ── Zone continuation line (indented) ────────────────────────────────
        if current_zone and re.match(r"^\s", raw_line) and len(fields) >= 3:
            try:
                current_zone.intervals.append(_parse_interval(fields))
            except (IndexError, ValueError):
                pass
            continue

        # Any non-indented, non-Zone/Rule line ends the current zone block.
        if keyword not in ("Link",):
            current_zone = None

    return zones, rules


def parse_rules_from_main_zi(main_zi_path: Path) -> list[RuleRecord]:
    """Extract only Rule records from main.zi (the concatenated standard tzdata).

    These rules (US, Chicago, EU, etc.) are needed to resolve DST for tzhist
    zones that reference standard rule sets but don't define their own.
    """
    _, rules = parse_file(main_zi_path, source_file="tzdata", zones_only=False)
    return rules
