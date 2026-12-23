---
this_file: README.md
---

# twat-fs: Robust File Uploads for the `twat` Ecosystem

**`twat-fs` is a Python library providing flexible and resilient file upload capabilities, designed as part of the [twat](https://pypi.org/project/twat/) collection of utilities. It offers a unified interface for uploading files to various storage providers, complete with smart error handling, fallback mechanisms, and extensive configuration options.**

## Overview

**What is `twat-fs`?**

`twat-fs` simplifies the process of uploading files from your Python applications or command line to a multitude of cloud storage services and simple hosting providers. It acts as an abstraction layer, allowing you to write code once and seamlessly switch between different backends.

**Who is it for?**

- **Python Developers:** Anyone needing to integrate file uploads into their applications without worrying about the specifics of each provider's API.
- **CLI Users:** Individuals looking for a quick and reliable way to upload files from the terminal.
- **Users of the `twat` ecosystem:** `twat-fs` integrates smoothly with other `twat` tools, providing a consistent experience.

**Why is it useful?**

Dealing with file uploads can be complex. Different providers have different APIs, authentication methods, and error responses. `twat-fs` handles these complexities for you, offering:

- **Simplicity:** Easy-to-use API and CLI.
- **Reliability:** Automatic retries for temporary issues and fallback to alternative providers for permanent failures.
- **Flexibility:** Support for a range of providers, from simple anonymous hosts to robust services like AWS S3 and Dropbox.
- **Extensibility:** A clear protocol for adding new storage providers.
- **Transparency:** Clear error messages and logging for easier debugging.

## Features

- **Multiple Provider Support:** Upload to various services like Catbox, Litterbox, 0x0.st, x0.at, Uguu.se, Filebin, Pixeldrain, Dropbox, AWS S3, and Fal.ai.
- **Unified Interface:** Consistent API and CLI commands regardless of the chosen provider.
- **Smart Fallback System:**
  - Automatically retries uploads on temporary errors with exponential backoff.
  - Falls back to the next configured provider in case of non-retryable errors.
  - Circular fallback ensures all preferred providers are attempted.
  - "Fragile" mode to disable fallback and fail immediately if a specific provider fails.
- **URL Validation:** Attempts to verify that the URL returned by a provider is accessible before confirming success.
- **Progressive Enhancement:** Start with zero-configuration simple providers and scale up to authenticated, feature-rich providers as needed.
- **Developer-Friendly:**
  - Clear interfaces and comprehensive type hints.
  - Well-defined error types (`RetryableError`, `NonRetryableError`) for granular error handling.
  - Factory pattern for easy and consistent provider instantiation.
- **Extensible Design:** Providers follow a defined protocol, making it straightforward to add support for new services. Templates are available for simple and authenticated providers.
- **Configuration Checks:** CLI tools to check if providers are correctly configured and operational, including online tests.
- **Async/Sync Harmony:** Utilities to convert between asynchronous and synchronous functions, allowing providers to be implemented in either style while maintaining a consistent user-facing API.

## Installation

Python 3.12 or newer.

```bash
uv pip install twat-fs            # anonymous providers
uv pip install 'twat-fs[dropbox]' # Dropbox
uv pip install 'twat-fs[s3]'      # AWS S3 and compatible services
uv pip install 'twat-fs[fal]'     # fal.ai
uv pip install 'twat-fs[cache]'   # in-memory caching through twat-cache
uv pip install 'twat-fs[all]'     # all of the above
```

Without `twat-cache`, everything works; nothing is memoised.

## Command line

`twat-fs`, `python -m twat_fs` and, with the `twat` host installed, `twat fs` run the same commands.

```bash
twat-fs upload file.jpg                                 # try the default providers in order
twat-fs upload file.jpg --provider s3 --fragile         # one provider, no fallback
twat-fs upload file.jpg --provider "[s3,dropbox,x0at]"  # your own fallback order
twat-fs upload file.jpg --unique                        # add a timestamp to the name
twat-fs upload file.jpg --provider s3 --remote_path my_uploads/
twat-fs upload file.jpg --verbose                       # progress on stderr
twat-fs upload file.jpg --no_check                      # skip download verification

twat-fs upload_provider status           # setup status of every provider
twat-fs upload_provider status s3 --online  # also run a real upload test
twat-fs upload_provider list             # IDs of the ready providers
twat-fs version
```

`upload` prints the URL. By default it downloads the file again and compares SHA-256 hashes; `--no_check` turns that off. `--force` overwrites existing remote files where the provider supports it.

Extra console scripts: `file2url` and `twat-fs-upload` (same as `twat-fs upload`), `twat-fs-upload-provider`, `twat-fs-version`.

Uploading publishes your file to a third party. Anonymous services are public to anyone with the URL.

## Python

```python
from twat_fs.upload import UploadOptions, upload_file

url = upload_file("file.jpg")
url = upload_file("file.jpg", provider=["s3", "x0at"])
url = upload_file("file.jpg", options=UploadOptions(unique=True, fragile=True))
```

`upload_file` from `twat_fs.upload` does not verify the download. `from twat_fs import upload_file` is the CLI method instead: it takes `unique`, `fragile`, `no_check` and friends as keyword arguments and does verify.

## Providers

Default order, from `PROVIDERS_PREFERENCE`. Terms and limits are set by each service and change without notice.

| Provider | Retention and limits |
|---|---|
| `litterbox` | 1-72 h, 1 GB |
| `x0at` | 3-100 days, 512 MiB |
| `tmpfilelink` | 7 days, 100 MB |
| `tmpfilesorg` | 60 minutes |
| `senditsh` | 1 day, 3 GB, single download |
| `www0x0` | 0x0.st |
| `uguu` | 24 h, rejects `.zip` |
| `pixeldrain` | 90 days, 20 GB |
| `filebin` | temporary, unreliable |
| `catbox` | permanent, 200 MB; low priority because it sometimes stores empty files |
| `fal`, `s3`, `dropbox` | need credentials |

A temporary error is retried; a permanent one, or exhausted retries, moves on to the next provider. `--fragile` disables that fallback.

## Credentials

Credentials come from environment variables and are never cached on disk.

```bash
# Dropbox
export DROPBOX_ACCESS_TOKEN=...
export DROPBOX_REFRESH_TOKEN=... DROPBOX_APP_KEY=... DROPBOX_APP_SECRET=...  # optional

# S3 (keys may instead come from ~/.aws/credentials or an IAM role)
export AWS_S3_BUCKET=... AWS_DEFAULT_REGION=...
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
export AWS_ENDPOINT_URL=...  # optional, S3-compatible services

# fal.ai
export FAL_KEY=...
```

## Development

```bash
uv venv && uv pip install -e '.[all,dev,test]'
uvx hatch test                  # offline
python -m pytest -m online      # really uploads files
uvx ruff check src tests
uvx ruff format --check src tests
```

The default tests block remote connections and hide credentials; anything that talks to a real service is marked `online`.

A new provider is a module in `src/twat_fs/upload_providers/` with `PROVIDER_HELP`, `get_credentials()`, `get_provider()` and `upload_file()`, added to `PROVIDERS_PREFERENCE`. Start from `templates/`.

## License

MIT, see [LICENSE](LICENSE).
