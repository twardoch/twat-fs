#!/usr/bin/env -S uv run
# /// script
# dependencies = [
#   "fire",
# ]
# ///
# this_file: src/twat_fs/__main__.py

"""
Command-line interface for twat-fs package.

Usage:
    twat-fs upload FILE [--provider PROVIDER]
    twat-fs upload_provider status [PROVIDER] [--online]
    twat-fs upload_provider list
    twat-fs version

Examples:
    # Upload a file with the default provider order
    twat-fs upload path/to/file.txt

    # Upload with a specific provider
    twat-fs upload path/to/file.txt --provider s3

    # Check provider setup
    twat-fs upload_provider status s3
    twat-fs upload_provider status
"""

from twat_fs.cli import main

if __name__ == "__main__":
    main()
