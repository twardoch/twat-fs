---
this_file: README.md
---

# twat-fs

Upload a file from Python or the command line and get its URL. Choose a provider explicitly to control where the file goes. The default order starts with public anonymous services.

**Each provider gets one submission.** A timeout, dropped connection or missing response can mean the provider already has the file. The uploader stops and reports an unknown outcome. Check the destination before trying again.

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

`twat-fs`, `python -m twat_fs` and `twat fs` run the same commands. The package installs the `twat` 3 host as a dependency.

```bash
twat-fs upload file.jpg                                 # try the default providers in order
file2url file.jpg                                       # short form of the same command
twat-fs-upload 2024_01 --provider s3 --force=false      # keep the filename and refuse replacement
twat-fs upload file.jpg --provider s3 --fragile         # one provider, no fallback
twat-fs upload file.jpg --provider "[s3,dropbox,x0at]"  # your own fallback order
twat-fs upload file.jpg --provider s3 --unique          # add a random suffix
twat-fs upload file.jpg --provider s3 --remote_path my_uploads/file.jpg
twat-fs upload file.jpg --verbose                       # progress on stderr
twat-fs upload file.jpg --no_check                      # skip download verification

twat-fs version
```

Use full option names such as `--provider`. One-letter shortcuts such as `-p`, unknown options and repeated options stop the command before upload. `-h` and `--help` show help even after a filename. Boolean values accept `true` and `false` in any letter case.

`upload` prints only the full URL on stdout, including any access signature. Treat it as sensitive. Diagnostics go to stderr with credential values, URL userinfo, Authorization headers and signature parameters redacted.

The uploader checks the returned URL with HTTP HEAD. By default the CLI also downloads the file and compares SHA-256 hashes. `--no_check` skips the download only. Use it for single-download services where verification would consume the link.

If verification fails, the CLI prints the known URL on stdout, reports **uploaded but unverified** on stderr and exits with status 1. Check the exit status even when stdout contains a URL. No other provider receives the file.

Extra console scripts: `file2url` and `twat-fs-upload` (same as `twat-fs upload`), `twat-fs-upload-provider`, `twat-fs-version`.

Uploading publishes your file to a third party. Anonymous services are public to anyone with the URL.

### Check provider setup

`twat-fs upload-provider list` prints one ready provider ID per line on stdout, in preference order. With no credentials set, the output is

```console
$ twat-fs upload-provider list
litterbox
x0at
tmpfilelink
tmpfilesorg
senditsh
www0x0
uguu
pixeldrain
filebin
catbox
```

`twat-fs upload-provider status` shows a table on stderr. Add a provider ID for details or setup instructions.

```console
$ twat-fs upload-provider status x0at

Provider x0at is ready to use
  Max Size: 512 MiB
  Retention: 3-100 days (smaller files last longer)
```

Both commands check installed packages and local configuration without contacting any service. Ready means the required settings are present. To verify access, add `--online`. This uploads and downloads a real test file for each configured provider in scope. Use `twat-fs upload-provider status s3 --online` to test only S3.

## Destination and overwrite rules

Only S3 and Dropbox accept `--remote_path`, `--unique` or `--force`. Select one or both explicitly. A list containing an unsupported provider is rejected before upload. Omit `--remote_path` to use the local filename. Use a relative filename. Both providers treat backslashes as forward slashes. Empty segments, leading or trailing slashes, and standalone `.` or `..` segments are invalid.

| Command options for `file.jpg` | Destination |
|---|---|
| `--provider s3` | Key `file.jpg` in `AWS_S3_BUCKET` |
| `--provider s3 --remote_path my_uploads/file.jpg` | Key `my_uploads/file.jpg` |
| `--provider s3 --remote_path archive/image.jpg` | Exact key `archive/image.jpg` |
| `--provider dropbox --remote_path archive/file.jpg` | `/upload/archive/file.jpg` |

`--unique` adds a random UUID before the final extension.

- S3 sends a single PUT with `IfNoneMatch="*"` by default. If the key exists or the endpoint rejects the condition, the operation fails. It never retries with an unconditional write. Use `--force` only if you intend to allow replacement. The single PUT limit is 5 GB.
- Dropbox uses add mode for both small uploads and multipart commits. `--force` selects overwrite mode. A folder at the destination blocks the upload even with `--force`. An inconclusive metadata check stops the upload even with `--force`. Relative names use `/upload` by default. Python callers can change that base with `UploadOptions(upload_path=...)`.
- fal uses one authenticated CDN request to avoid the SDK's automatic retries and repository fallback. It does not use multipart transfer.

## Python

```python
from twat_fs.upload import UploadOptions, upload_file

url = upload_file("file.jpg")
url = upload_file("file.jpg", provider=["s3", "x0at"])
url = upload_file("file.jpg", provider="s3", options=UploadOptions(remote_path="archive/file.jpg", unique=True))
```

The function in `twat_fs.upload` checks HEAD and returns the URL without downloading the file. On a failed check it raises `UnverifiedUploadError` from `twat_fs.upload_providers.core`. Its `.url` attribute holds the full URL. Unknown outcomes and exhausted providers raise `NonRetryableError`. The top-level `twat_fs.upload_file` uses the CLI method and its verification and exit behaviour.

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

Fallback is limited to failures known to precede submission, such as missing configuration, DNS lookup failure or connection refusal. Ambiguous SDK errors, timeouts and failed verification stop the operation. Local file errors stop before upload. `--fragile` disables fallback entirely.

## Credentials

Set credentials in the environment. The package does not load `.env`. With the optional v3 cache, Dropbox credentials stay in memory for five minutes.

S3 uses explicit AWS access and secret keys before web identity when both are configured. To use web identity, unset the static keys and set `AWS_ROLE_ARN` and `AWS_WEB_IDENTITY_TOKEN_FILE`. With a role ARN alone, the provider uses STS AssumeRole with the available source credentials. Otherwise boto3 can use its usual credential chain, including shared credentials. Set the correct bucket region because a redirected PUT will not be replayed. Offline checks require the S3 package and `AWS_S3_BUCKET`. Online checks and uploads call `ListBuckets` to verify access. Private objects may fail the unauthenticated URL check after upload.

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
