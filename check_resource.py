import sys
import argparse

from typing import List
from pathlib import Path

from maa.resource import Resource
from maa.tasker import Tasker, LoggingLevelEnum


def check(dirs: List[Path]) -> bool:
    resource = Resource()

    print(f"Checking {len(dirs)} directories...")

    for dir in dirs:
        print(f"Checking {dir}...")
        status = resource.post_bundle(dir).wait().status
        if not status.succeeded:
            print(f"Failed to check {dir}.")
            return False

    print("All directories checked.")
    return True


def main():
    parser = argparse.ArgumentParser(description='Validate MaaFramework resource bundles')
    parser.add_argument('directories', nargs='+', type=Path)
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args()
    Tasker.set_stdout_level(LoggingLevelEnum.All if args.verbose else LoggingLevelEnum.Error)
    dirs = args.directories
    if not check(dirs):
        sys.exit(1)


if __name__ == "__main__":
    main()
