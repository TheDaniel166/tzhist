"""Command-line interface for the tzhist build pipeline."""

import argparse
import sys
from pathlib import Path

from .download import download_tzdata
from .builder import build_all, create_main_zi, preprocess_all, compile_zones, export_metadata


def _repo_root() -> Path:
    """Return the repository root (parent of this package's directory)."""
    return Path(__file__).resolve().parent.parent


def cmd_download(args: argparse.Namespace) -> None:
    download_tzdata(args.work_dir, force=args.force)


def cmd_preprocess(args: argparse.Namespace) -> None:
    main_zi = args.work_dir / "main.zi"
    tzdata_dir = args.work_dir / "tzdata"

    if not main_zi.exists():
        if not tzdata_dir.exists():
            print(
                "ERROR: tzdata not found. Run `download` first.",
                file=sys.stderr,
            )
            sys.exit(1)
        print("main.zi missing — creating it now ...")
        create_main_zi(tzdata_dir, main_zi)

    preprocess_all(args.repo_dir, args.work_dir, main_zi, verbose=args.verbose)


def cmd_compile(args: argparse.Namespace) -> None:
    tzdata_dir = args.work_dir / "tzdata"
    if not tzdata_dir.exists():
        print("ERROR: tzdata not found. Run `download` first.", file=sys.stderr)
        sys.exit(1)

    txt_files = sorted(args.work_dir.glob("tzhist_*.txt"))
    if not txt_files:
        print(
            "ERROR: no tzhist_*.txt files found in work dir. Run `preprocess` first.",
            file=sys.stderr,
        )
        sys.exit(1)

    compile_zones(
        tzdata_dir,
        txt_files,
        args.zoneinfo_dir,
        leapseconds=not args.no_leapseconds,
    )


def cmd_export(args: argparse.Namespace) -> None:
    txt_files = list(args.work_dir.glob("tzhist_*.txt"))
    if not txt_files:
        import sys
        print(
            "ERROR: no tzhist_*.txt files in work dir. Run 'preprocess' first.",
            file=sys.stderr,
        )
        sys.exit(1)
    export_metadata(args.work_dir, args.db_path)


def cmd_all(args: argparse.Namespace) -> None:
    download_tzdata(args.work_dir, force=args.force)
    build_all(
        repo_dir=args.repo_dir,
        work_dir=args.work_dir,
        zoneinfo_dir=args.zoneinfo_dir,
        db_path=args.db_path,
        verbose=args.verbose,
        leapseconds=not args.no_leapseconds,
    )


def main(argv: list[str] | None = None) -> None:
    repo_root = _repo_root()

    parser = argparse.ArgumentParser(
        prog="tzhist-build",
        description="Build pipeline for tzhist extended timezone history data.",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=repo_root / "work",
        metavar="DIR",
        help="Working directory for downloads and intermediate files (default: ./work)",
    )
    parser.add_argument(
        "--repo-dir",
        type=Path,
        default=repo_root,
        metavar="DIR",
        help="Repository root containing .src files (default: auto-detected)",
    )
    parser.add_argument(
        "--zoneinfo-dir",
        type=Path,
        default=repo_root / "work" / "zoneinfo",
        metavar="DIR",
        help="Output directory for compiled zoneinfo files (default: ./work/zoneinfo)",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=repo_root / "work" / "tzhist.db",
        metavar="FILE",
        help="Output path for the tzhist SQLite metadata database (default: ./work/tzhist.db)",
    )
    parser.add_argument(
        "--no-leapseconds",
        action="store_true",
        help="Omit leap-second data from compilation",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Show each follow expansion",
    )

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    # download
    p_dl = sub.add_parser("download", help="Download and extract latest tzdata from IANA")
    p_dl.add_argument(
        "--force",
        action="store_true",
        help="Re-download even if cached tarball exists",
    )
    p_dl.set_defaults(func=cmd_download)

    # preprocess
    p_pre = sub.add_parser(
        "preprocess",
        help="Expand 'follow' directives in .src files, producing .txt files",
    )
    p_pre.set_defaults(func=cmd_preprocess)

    # compile
    p_cmp = sub.add_parser("compile", help="Compile .txt files with zic")
    p_cmp.set_defaults(func=cmd_compile)

    # export  (parse .txt + main.zi → SQLite)
    p_exp = sub.add_parser(
        "export",
        help="Parse preprocessed .txt files and write tzhist.db (no zic required)",
    )
    p_exp.set_defaults(func=cmd_export)

    # all  (download + preprocess + export + compile)
    p_all = sub.add_parser("all", help="Run the full pipeline: download -> preprocess -> export -> compile")
    p_all.add_argument(
        "--force",
        action="store_true",
        help="Re-download even if cached tarball exists",
    )
    p_all.set_defaults(func=cmd_all)

    ns = parser.parse_args(argv)
    ns.func(ns)
