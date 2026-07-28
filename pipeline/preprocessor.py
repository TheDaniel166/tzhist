"""Python port of the zifollow Perl preprocessor.

Expands  `0  follow  ZONE_NAME`  lines in .src files into the actual zone
continuation data from either the same source file or main.zi, producing a
.txt file that standard zic can compile.

The expansion rules mirror the original Perl implementation by Leszek Buczkowski:
  - The follow line itself is commented out as  ## 0 follow ZONE_NAME
  - Zone entries from the referenced zone that already expired (UNTIL <= cutoff)
    are included but prefixed with  #!  to document the history while keeping
    the file compilable.
  - Active entries (UNTIL > cutoff, or no UNTIL) are copied verbatim.
"""

import re
from pathlib import Path

_MONTHS: dict[str, int] = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "May": 5, "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

# Matches the suffix appended to time-of-day values in zone UNTIL fields.
_TIME_SUFFIX = re.compile(r"[sSwWuUgGzZ]$")


def _parse_date(line: str) -> str:
    """Return 'YYYY-MM-DD HH:MM' for the UNTIL field of a zone continuation line.

    Lines with no UNTIL return '3000-01-01 00:00' so they sort last and are
    never treated as expired.
    """
    line = re.sub(r"\s*#.*$", "", line)      # drop comments
    line = re.sub(r"^Zone\s+\S+", "", line)  # drop "Zone name" prefix if present

    parts = line.split()
    # After stripping Zone name and comments:
    # parts = [STDOFF, RULES, FORMAT, YEAR?, MONTH?, DAY?, TIME?]

    year = 3000
    month = 1
    day = 1
    hour = 0
    minute = 0

    if len(parts) >= 4:
        year = int(parts[3])
    if len(parts) >= 5:
        month = _MONTHS.get(parts[4], 1)
    if len(parts) >= 6:
        day_str = parts[5]
        if re.match(r"^\d+$", day_str):
            day = int(day_str)
    if len(parts) >= 7:
        t = _TIME_SUFFIX.sub("", parts[6])
        m = re.match(r"^(\d+):(\d+)$", t)
        if m:
            hour, minute = int(m.group(1)), int(m.group(2))
        elif re.match(r"^\d+$", t):
            hour = int(t)

    return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"


def _find_follow_zone(
    lines: list[str],
    zone_name: str,
    cutoff: str,
    indent: str,
    src_label: str,
) -> list[str]:
    """Return the inlined replacement lines for a `follow ZONE_NAME` directive.

    Searches `lines` for `Zone ZONE_NAME`, then yields its continuation lines:
      - lines with UNTIL <= cutoff  →  prefixed with "#! " (historical, skipped by zic)
      - lines with UNTIL >  cutoff  →  copied verbatim (active)
    Returns an empty list if the zone is not found (caller tries main.zi next).
    """
    result: list[str] = []
    zone_found = False

    for line_num, raw in enumerate(lines, 1):
        line = raw

        if not zone_found:
            m = re.match(r"^Zone\s+(\S+)", line)
            if m and m.group(1) == zone_name:
                # Strip "Zone ZONENAME" so the first data field is exposed.
                line = re.sub(r"^Zone\s+\S+", "", line)
                zone_found = True
                # fall through — process this (now continuation-style) line
            else:
                continue

        # Comment-only lines inside a zone block are preserved.
        m = re.match(r"^\s*(#.*)", line)
        if m:
            result.append(f"{indent}{m.group(1)}")
            continue

        # Zone continuation lines start with whitespace.
        m = re.match(r"^\s+(.*)", line)
        if m:
            content = m.group(1)
            if re.match(r"^0\s+follow", content):
                raise ValueError(
                    f"Nested '0 follow' in {src_label} at line {line_num}"
                )
            dstr = _parse_date(line)
            if cutoff and dstr <= cutoff:
                result.append(f"{indent}#! {content}")
            else:
                result.append(f"{indent}{content}")
        else:
            # Non-whitespace line signals the end of this zone block.
            break

    # Drop a trailing blank-or-comment line that the Perl script also drops.
    if len(result) > 1 and re.match(r"^\s*#", result[-1]):
        result[-1] = ""

    return result


def process_file(
    src_path: Path,
    out_path: Path,
    main_zi_path: Path,
    verbose: bool = False,
) -> int:
    """Expand all `0 follow` directives in src_path and write result to out_path.

    Returns the number of `follow` expansions performed.
    """
    src_lines = src_path.read_text(encoding="utf-8").splitlines()
    main_lines = main_zi_path.read_text(encoding="utf-8").splitlines()

    out_lines: list[str] = []
    prev_line = ""
    current_zone = ""
    expansions = 0

    for line_num, line in enumerate(src_lines, 1):
        m = re.match(r"^Zone\s+(\S+)", line)
        if m:
            current_zone = m.group(1)

        follow_m = re.match(r"^(\s*)0\s+follow\s+(\S+)", line)
        if follow_m:
            indent = follow_m.group(1)
            follow_zone = follow_m.group(2)

            if verbose:
                print(f"  [{current_zone}] follow -> {follow_zone}")

            # Comment out the follow directive.
            commented = re.sub(r"^(\s*)(0\s+follow.*)", r"\1## \2", line)
            out_lines.append(commented)

            cutoff = _parse_date(prev_line)

            # Try current source file first, then main.zi.
            replacement = _find_follow_zone(
                src_lines, follow_zone, cutoff, indent, str(src_path)
            )
            if not replacement:
                replacement = _find_follow_zone(
                    main_lines, follow_zone, cutoff, indent, str(main_zi_path)
                )
            if not replacement:
                raise ValueError(
                    f"{src_path}:{line_num}: follow zone '{follow_zone}' "
                    f"not found in {src_path.name} or main.zi"
                )

            out_lines.extend(replacement)
            expansions += 1
        else:
            out_lines.append(line)

        prev_line = line

    out_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return expansions
