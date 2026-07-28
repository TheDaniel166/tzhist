"""Download and extract the latest tzdata release from IANA."""

import tarfile
import urllib.request
from pathlib import Path

TZDATA_URL = "https://data.iana.org/time-zones/tzdata-latest.tar.gz"


def _report_progress(block_count: int, block_size: int, total_size: int) -> None:
    downloaded = block_count * block_size
    if total_size > 0:
        pct = min(100, downloaded * 100 // total_size)
        print(f"\r  {pct:3d}%  {downloaded // 1024} / {total_size // 1024} KB", end="", flush=True)
    else:
        print(f"\r  {downloaded // 1024} KB", end="", flush=True)


def download_tzdata(work_dir: Path, force: bool = False) -> Path:
    """Download tzdata tarball and extract into work_dir/tzdata/. Returns extraction path."""
    work_dir.mkdir(parents=True, exist_ok=True)
    tarball = work_dir / "tzdata-latest.tar.gz"

    if tarball.exists() and not force:
        print(f"Using cached {tarball}")
    else:
        print(f"Downloading {TZDATA_URL} ...")
        urllib.request.urlretrieve(TZDATA_URL, tarball, reporthook=_report_progress)
        print()  # newline after progress
        print(f"Saved {tarball.stat().st_size // 1024} KB to {tarball}")

    extract_dir = work_dir / "tzdata"
    if extract_dir.exists() and any(extract_dir.iterdir()) and not force:
        print(f"Using cached extraction at {extract_dir}")
    else:
        extract_dir.mkdir(parents=True, exist_ok=True)
        print(f"Extracting to {extract_dir} ...")
        with tarfile.open(tarball, "r:gz") as tf:
            tf.extractall(extract_dir)
        print("Extraction complete.")

    return extract_dir
