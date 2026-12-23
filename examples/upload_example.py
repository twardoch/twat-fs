#!/usr/bin/env python3
# this_file: examples/upload_example.py

from twat.common.cli import run_cli
from twat_fs import PROVIDERS_PREFERENCE, upload_file


def main(file_path: str, service: str = PROVIDERS_PREFERENCE[0]) -> str:
    """Upload a file to one provider and print its URL."""
    return upload_file(file_path, provider=service)


if __name__ == "__main__":
    run_cli(main, name="upload_example.py")
