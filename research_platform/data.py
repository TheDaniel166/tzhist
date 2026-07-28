from __future__ import annotations

import json
import re
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from pipeline.parser import ParsedTime, ZoneInterval, ZoneRecord, parse_file


MICHIGAN_CASE_STUDY = {
    "title": "Kalamazoo / AZN 4030",
    "region": "Michigan",
    "focus": "Validate whether Kalamazoo requires an augmented pre-1970 zone instead of plain America/Detroit.",
    "critical_period": "1918-1968",
    "finding": "Database history diverges from TZ before April 28, 1968 and aligns with America/Detroit afterward.",
    "birth_example": "For August 10, 1970, plain TZ is sufficient.",
    "members": [
        "Austin Lake, MI",
        "Comstock, MI",
        "Court, MI",
        "Daugherty Corners, MI",
        "Eastwood, MI",
        "Indianfield, MI",
        "Kalamazoo, MI",
        "Lakewood, MI",
        "Lawndale, MI",
        "Milham, MI",
        "Milwood, MI",
        "Nazareth, MI",
        "Northwood, MI",
        "Oakwood, MI",
        "Parchment, MI",
        "Ravenswood Heights, MI",
        "Recreation Park, MI",
        "Sherwood Park, MI",
        "Taylor Park, MI",
        "Texas Corners, MI",
        "Upjohn, MI",
        "Westwood, MI",
    ],
    "evidence_targets": [
        "Newspaper archives",
        "Local train, bus, and air timetables",
        "County boundary reuse where the historical zone aligns",
        "Town population or building-count estimates for ranking",
    ],
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _format_offset(seconds: int) -> str:
    sign = "-" if seconds < 0 else "+"
    seconds = abs(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if secs:
        return f"{sign}{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{sign}{hours:02d}:{minutes:02d}"


def _format_time(parsed: ParsedTime) -> str:
    suffix = {"w": "wall", "s": "standard", "u": "utc"}[parsed.qualifier]
    return f"{_format_offset(parsed.seconds)} {suffix}"


def _interval_to_dict(interval: ZoneInterval, seq: int) -> dict:
    return {
        "seq": seq,
        "stdoff_seconds": interval.stdoff,
        "stdoff_text": _format_offset(interval.stdoff),
        "rules": interval.rules,
        "format": interval.format,
        "until_year": interval.until_year,
        "until_month": interval.until_month,
        "until_day": interval.until_day,
        "until_time": _format_time(interval.until_time),
    }


def _zone_to_detail(zone: ZoneRecord) -> dict:
    intervals = [_interval_to_dict(interval, idx) for idx, interval in enumerate(zone.intervals)]
    return {
        "name": zone.name,
        "azn": zone.azn,
        "source_file": zone.source_file,
        "interval_count": len(intervals),
        "first_offset": intervals[0]["stdoff_text"] if intervals else None,
        "last_until_year": intervals[-1]["until_year"] if intervals else None,
        "intervals": intervals,
    }


def _build_excerpt(text: str, zone_name: str, radius: int = 18) -> str:
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("Zone ") and zone_name in line:
            start = max(0, idx - radius)
            end = min(len(lines), idx + radius + 1)
            return "\n".join(lines[start:end]).strip()
    return ""


def _parse_risk_regions(readme_text: str) -> dict[str, list[dict[str, int | str]]]:
    lines = readme_text.splitlines()
    capture = False
    collected: list[str] = []
    for line in lines:
        if "Where tzhist is incomplete" in line:
            capture = True
            continue
        if capture:
            if not line.strip():
                if collected:
                    break
                continue
            collected.append(line.strip())

    text = " ".join(collected)
    groups: dict[str, list[dict[str, int | str]]] = {"canada": [], "usa": []}
    for key, heading in (("canada", "Canadian states:"), ("usa", "US states:")):
        match = re.search(rf"{re.escape(heading)}\s*(.*?)(?=(Canadian states:|US states:|$))", text)
        if not match:
            continue
        body = match.group(1)
        for name, count in re.findall(r"([A-Z]{2})\s*(?:[A-Za-z .]+)?\((\d+)\)", body):
            groups[key].append({"code": name, "approx_zones": int(count)})
    return groups


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    repo = _repo_root()
    source_paths = {
        "world": repo / "tzhist_world.txt",
        "usa": repo / "tzhist_usa.txt",
        "canada": repo / "tzhist_canada.txt",
    }

    raw_text = {label: path.read_text(encoding="utf-8") for label, path in source_paths.items()}
    zones: list[ZoneRecord] = []
    for label, path in source_paths.items():
        parsed_zones, _ = parse_file(path, source_file=label)
        zones.extend(parsed_zones)

    by_name = {zone.name: zone for zone in zones}
    azn_count = sum(1 for zone in zones if zone.azn is not None)
    risk_regions = _parse_risk_regions((repo / "readme.md").read_text(encoding="utf-8"))

    summary = {
        "zone_count": len(zones),
        "zones_with_azn": azn_count,
        "source_counts": {
            label: len(parse_file(path, source_file=label)[0]) for label, path in source_paths.items()
        },
        "risk_regions": risk_regions,
        "case_study": MICHIGAN_CASE_STUDY,
    }

    search_rows = []
    for zone in zones:
        intervals = len(zone.intervals)
        search_rows.append(
            {
                "name": zone.name,
                "azn": zone.azn,
                "source_file": zone.source_file,
                "interval_count": intervals,
                "search_text": f"{zone.name} {zone.source_file} {zone.azn or ''}".lower(),
            }
        )

    return {
        "summary": summary,
        "zones": by_name,
        "search_rows": search_rows,
        "source_text": raw_text,
    }


def get_summary() -> dict:
    return load_catalog()["summary"]


def search_zones(query: str = "", source: str = "", limit: int = 50) -> list[dict]:
    catalog = load_catalog()
    needle = query.strip().lower()
    source = source.strip().lower()
    results = []
    for row in catalog["search_rows"]:
        if source and row["source_file"] != source:
            continue
        if needle and needle not in row["search_text"]:
            continue
        results.append({k: v for k, v in row.items() if k != "search_text"})
        if len(results) >= limit:
            break
    return results


def get_zone_detail(zone_name: str) -> dict | None:
    catalog = load_catalog()
    zone = catalog["zones"].get(zone_name)
    if not zone:
        return None
    detail = _zone_to_detail(zone)
    detail["source_excerpt"] = _build_excerpt(catalog["source_text"][zone.source_file], zone_name)
    return detail


def get_source_overview() -> list[dict]:
    catalog = load_catalog()
    rows = []
    for source_name, text in catalog["source_text"].items():
        zone_count = sum(1 for row in catalog["search_rows"] if row["source_file"] == source_name)
        rows.append(
            {
                "source_file": source_name,
                "zone_count": zone_count,
                "line_count": len(text.splitlines()),
                "preview": "\n".join(text.splitlines()[:12]).strip(),
            }
        )
    return rows


def export_bootstrap() -> str:
    payload = {
        "summary": get_summary(),
        "zones": search_zones(limit=12),
        "sources": get_source_overview(),
    }
    return json.dumps(payload)
