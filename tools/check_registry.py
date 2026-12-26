import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.registry import DEFAULT, ISSUES, SOURCES, allowed


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    active = allowed()
    for item in SOURCES:
        print(item.key, '启用' if item.key in active else '停用')
    for issue in ISSUES:
        print(issue)
    if args.check and (ISSUES or not DEFAULT.issubset(s.key for s in SOURCES)):
        raise SystemExit(1)
