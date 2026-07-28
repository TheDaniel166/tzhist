"""Build orchestration: create main.zi, run preprocessor, invoke zic, export SQLite."""

import subprocess
from pathlib import Path

from .preprocessor import process_file
from .parser import parse_file, parse_rules_from_main_zi
from .exporter import export_to_sqlite

# Standard tzdata source files to concatenate into main.zi for follow-lookup.
# Order matters only for readability of error messages; all zones must be present.
_TZDATA_SOURCES = [
    "africa",
    "antarctica",
    "asia",
    "australasia",
    "europe",
    "northamerica",
    "southamerica",
    "backward",
    "backzone",
    "etcetera",
    "factory",
]

# tzhist source files (relative to the repo root), in dependency order.
# world must come before usa/canada because they don't cross-reference, but
# keeping world first matches the original script.
_TZHIST_SOURCES = [
    "tzhist_world.src",
    "tzhist_usa.src",
    "tzhist_canada.src",
]


def create_main_zi(tzdata_dir: Path, main_zi_path: Path) -> None:
    """Concatenate tzdata source files into a single main.zi for follow-lookup.

    Only files that exist in tzdata_dir are included; missing optional files
    (e.g. backzone vs backward naming differences across releases) are skipped.
    """
    written = 0
    with main_zi_path.open("w", encoding="utf-8") as out:
        for name in _TZDATA_SOURCES:
            src = tzdata_dir / name
            if src.exists():
                out.write(src.read_text(encoding="utf-8"))
                out.write("\n")
                written += 1
    print(f"main.zi created from {written} tzdata source files -> {main_zi_path}")


def preprocess_all(
    repo_dir: Path,
    work_dir: Path,
    main_zi_path: Path,
    verbose: bool = False,
) -> list[Path]:
    """Run the follow-expander on every tzhist .src file.

    Reads from repo_dir, writes .txt output to work_dir.
    Returns list of generated .txt paths.
    """
    out_paths: list[Path] = []
    for src_name in _TZHIST_SOURCES:
        src_path = repo_dir / src_name
        if not src_path.exists():
            print(f"  WARNING: {src_path} not found, skipping.")
            continue
        txt_name = src_path.stem + ".txt"
        out_path = work_dir / txt_name
        print(f"  Preprocessing {src_path.name} -> {out_path.name}")
        n = process_file(src_path, out_path, main_zi_path, verbose=verbose)
        print(f"    {n} follow expansion(s)")
        out_paths.append(out_path)
    return out_paths


def compile_zones(
    tzdata_dir: Path,
    extra_src_files: list[Path],
    zoneinfo_dir: Path,
    leapseconds: bool = True,
) -> None:
    """Invoke zic to compile all timezone source files into zoneinfo_dir.

    Raises RuntimeError if zic is not found or exits non-zero.
    """
    zoneinfo_dir.mkdir(parents=True, exist_ok=True)

    src_files: list[str] = []
    for name in _TZDATA_SOURCES:
        f = tzdata_dir / name
        if f.exists():
            src_files.append(str(f))

    for f in extra_src_files:
        src_files.append(str(f))

    cmd: list[str] = ["zic", "-d", str(zoneinfo_dir)]
    if leapseconds:
        leap = tzdata_dir / "leapseconds"
        if leap.exists():
            cmd += ["-L", str(leap)]
    cmd += src_files

    print(f"Running: zic -d {zoneinfo_dir} [+{len(src_files)} source files]")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="")
    if result.returncode != 0:
        raise RuntimeError(f"zic exited with code {result.returncode}")
    print("Compilation complete.")


def export_metadata(
    work_dir: Path,
    db_path: Path,
) -> None:
    """Parse preprocessed .txt files + main.zi rules and write tzhist.db.

    This step is pure Python — no zic required.
    """
    main_zi = work_dir / "main.zi"
    if not main_zi.exists():
        raise FileNotFoundError(
            f"main.zi not found at {main_zi}. Run the 'preprocess' step first."
        )

    print("  Parsing DST rules from main.zi ...")
    tzdata_rules = parse_rules_from_main_zi(main_zi)
    print(f"    {len(tzdata_rules)} rules from tzdata")

    all_zones = []
    tzhist_rules = []
    source_labels = {
        "tzhist_world.txt": "world",
        "tzhist_usa.txt": "usa",
        "tzhist_canada.txt": "canada",
    }
    for filename, label in source_labels.items():
        txt_path = work_dir / filename
        if not txt_path.exists():
            print(f"  WARNING: {txt_path.name} not found, skipping.")
            continue
        print(f"  Parsing {filename} ...")
        zones, rules = parse_file(txt_path, source_file=label)
        print(f"    {len(zones)} zones, {len(rules)} rules")
        all_zones.extend(zones)
        tzhist_rules.extend(rules)

    # tzhist rules take precedence; tzdata rules fill in the rest.
    all_rules = tzdata_rules + tzhist_rules

    # Detect tzdata version from the version file if present.
    tzdata_dir = work_dir / "tzdata"
    version = ""
    for vfile in ("version", "tzdata.zi"):
        vpath = tzdata_dir / vfile
        if vpath.exists():
            first_line = vpath.read_text(encoding="utf-8").splitlines()[0]
            version = first_line.strip().lstrip("#").strip()
            break

    export_to_sqlite(all_zones, all_rules, db_path, tzdata_version=version)


def build_all(
    repo_dir: Path,
    work_dir: Path,
    zoneinfo_dir: Path,
    db_path: Path | None = None,
    force_download: bool = False,
    verbose: bool = False,
    leapseconds: bool = True,
) -> None:
    """Run the full pipeline end-to-end (assumes tzdata already downloaded)."""
    tzdata_dir = work_dir / "tzdata"
    if not tzdata_dir.exists():
        raise FileNotFoundError(
            f"tzdata not found at {tzdata_dir}. Run the 'download' step first."
        )

    main_zi = work_dir / "main.zi"
    print("\n--- Step 1/4  Create main.zi ---")
    create_main_zi(tzdata_dir, main_zi)

    print("\n--- Step 2/4  Preprocess .src -> .txt ---")
    txt_files = preprocess_all(repo_dir, work_dir, main_zi, verbose=verbose)

    print("\n--- Step 3/4  Export metadata -> tzhist.db ---")
    resolved_db = db_path or (work_dir / "tzhist.db")
    export_metadata(work_dir, resolved_db)

    print("\n--- Step 4/4  Compile with zic ---")
    compile_zones(tzdata_dir, txt_files, zoneinfo_dir, leapseconds=leapseconds)

    print(f"\nDone.")
    print(f"  Zone files : {zoneinfo_dir}")
    print(f"  Metadata DB: {resolved_db}")
