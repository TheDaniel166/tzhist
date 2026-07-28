#!/usr/bin/env python3
"""Entry point: python build.py <command> [options]

Commands
--------
  download    Download and extract latest tzdata from IANA
  preprocess  Expand 'follow' directives in .src files → .txt files
  compile     Compile .txt files with zic
  all         Run the full pipeline (download + preprocess + compile)

Run  python build.py --help  for full usage.
"""
from pipeline.cli import main

if __name__ == "__main__":
    main()
