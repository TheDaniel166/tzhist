"""Unit tests for the preprocessor — no external dependencies required."""

import textwrap
from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.preprocessor import _parse_date, _find_follow_zone, process_file


def test_parse_date_full():
    assert _parse_date("\t\t-6:00\tChicago\tC%sT\t1966") == "1966-01-01 00:00"

def test_parse_date_with_month_day_time():
    assert _parse_date("Zone America/X  -5:00  -  LMT  1889 May 30 12:00u") == "1889-05-30 12:00"

def test_parse_date_no_until():
    assert _parse_date("\t\t1:00\tEU\tCE%sT") == "3000-01-01 00:00"

def test_parse_date_year_only():
    assert _parse_date("\t\t-7:00\t-\tMST\t1942") == "1942-01-01 00:00"

def test_parse_date_time_suffix():
    assert _parse_date("Zone X  1:00  -  LMT  1883 Nov 18 12:09s") == "1883-11-18 12:09"


_MAIN_ZI = textwrap.dedent("""\
    Zone America/Chicago  -5:50:36 -  LMT  1883 Nov 18 12:09u
                    -6:00  US  C%sT  1936 Mar 1 2:00
                    -6:00  Chicago  C%sT  1967 Jun 4 2:00
                    -6:00  US  C%sT  1974 Jan 6 2:00
                    -6:00  US  C%sT
    """)

_SRC = textwrap.dedent("""\
    # Test source
    Zone America/Test/City  -5:48:52 -  LMT  1889 May 30 12u
                    -6:00  US  C%sT  1966
                    -6:00  -  CST  1967
                    0  follow America/Chicago
    """)

_EXPECTED = textwrap.dedent("""\
    # Test source
    Zone America/Test/City  -5:48:52 -  LMT  1889 May 30 12u
                    -6:00  US  C%sT  1966
                    -6:00  -  CST  1967
                    ## 0  follow America/Chicago
                    #! -5:50:36 -  LMT  1883 Nov 18 12:09u
                    #! -6:00  US  C%sT  1936 Mar 1 2:00
                    -6:00  Chicago  C%sT  1967 Jun 4 2:00
                    -6:00  US  C%sT  1974 Jan 6 2:00
                    -6:00  US  C%sT
    """)


def test_full_expansion():
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        src_path = tmpdir / "test.src"
        out_path = tmpdir / "test.txt"
        main_zi = tmpdir / "main.zi"

        src_path.write_text(_SRC, encoding="utf-8")
        main_zi.write_text(_MAIN_ZI, encoding="utf-8")

        n = process_file(src_path, out_path, main_zi)
        assert n == 1, f"Expected 1 expansion, got {n}"

        result = out_path.read_text(encoding="utf-8")
        assert result == _EXPECTED, f"\nGot:\n{result}\nExpected:\n{_EXPECTED}"


def test_find_follow_zone_cutoff():
    lines = _MAIN_ZI.splitlines()
    # cutoff = 1967 → entries up to and including 1967 should be skipped
    result = _find_follow_zone(lines, "America/Chicago", "1967-01-01 00:00", "\t\t\t\t", "test")
    assert result, "Should find the zone"
    active = [l for l in result if not l.strip().startswith("#")]
    skipped = [l for l in result if "#!" in l]
    assert any("1974" in l for l in active), "1974 entry should be active"
    assert any("1936" in l for l in skipped), "1936 entry should be skipped"


def test_nested_follow_raises():
    lines = [
        "Zone America/Nested  -6:00  -  CST  1960",
        "                     0  follow America/Other",
    ]
    try:
        _find_follow_zone(lines, "America/Nested", "1955-01-01 00:00", "  ", "test")
        assert False, "Should have raised"
    except ValueError as e:
        assert "Nested" in str(e)


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    passed = failed = 0
    for fn in tests:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
            passed += 1
        except Exception as exc:
            print(f"  FAIL  {fn.__name__}: {exc}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(failed)
