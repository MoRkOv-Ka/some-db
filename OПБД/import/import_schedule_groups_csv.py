"""Загрузка групповых PDF-кандидатов через универсальный staging CSV loader."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Импорт групповых PDF CSV в stg_schedule")
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    loader = Path(__file__).with_name("import_schedule.py")
    return subprocess.call([sys.executable, str(loader), str(args.csv_file)])


if __name__ == "__main__":
    raise SystemExit(main())
