---
this_file: WORK.md
---

# Work Progress

## 3.0.0

- Adopted the `twat-cache` 3.0 API, Python 3.12 floor and repo sweep.

### Shared host helpers

From the plugin checkout, run the offline suite against the host source with

```sh
PYTHONPATH="$PWD/../../../src:$PWD/src" UV_OFFLINE=1 uvx hatch test
PYTHONPATH="$PWD/../../../src:$PWD/src" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -p pytest_asyncio.plugin
```

- Before migration, `--unsupported` reached the mocked uploader once through each of `twat-fs upload`, `twat-fs-upload` and `file2url`. All three now exit 2 with zero calls. A dangling registry symlink also failed the new preflight test before migration.
- Python 3.13 with provider extras passed 254 tests. The core-only Python 3.14 Hatch interpreter passed 192 and skipped 46 optional checks. Both deselected 24 online tests. No live uploads ran.
- The sandbox denied the uv cache and tool locks before `uvx hatch test` and both `uvx ruff` commands could start. Installed Ruff 0.17.5 passed `check src tests` and `format --check src tests` across 46 files.

### Task 2 review follow-up on v3, base `6975af9`

The following results cover the uncommitted review fixes. They supersede the earlier 24 failures, 11 errors, coroutine warning and previous pass counts. No test marked `online` ran. No live uploads or network verification took place.

| Offline environment | Passed | Skipped | Online deselected | Failures / errors |
| --- | ---: | ---: | ---: | ---: |
| Python 3.13.10, pytest 9.0.3, provider extras and local cache source | 241 | 0 | 24 | 0 / 0 |
| Python 3.14.10, pytest 9.2.0, existing core-only Hatch test environment | 179 | 46 | 24 | 0 / 0 |

- Ran `PYTHONPATH=src PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -p pytest_asyncio.plugin` in a clean environment with each interpreter. No coroutine warning appeared. The core-only skips are optional dependency checks, including one Dropbox module skip.
- The provider run used boto3 and botocore 1.43.9, Dropbox 12.0.2 and fal-client 1.0.0. The imported sibling cache source reports `2.6.11.dev5+gf21dae9ae`. This run does not establish compatibility of the locked cache package. Pinning remains release work (I1).
- With offline mode enabled, `uvx hatch test`, `uvx ruff check src tests` and `uvx ruff format --check src tests` each exited 2 before launch. The sandbox denied creation of the uv cache lock. Installed Ruff 0.17.5 passed both checks across 46 files. `git diff --check` passed.
- Reproduced unsafe retries, ignored destinations, credential disclosure and registry aliasing before fixing them. SDK transport mocks exposed extra writes on S3 region redirects, Dropbox redirects and expired tokens. Independent review confirmed a single write in each case after the fixes.
- Verification errors preserve the full URL separately from redacted diagnostics. Fire preserves literal keys. The CLI and Python use the same fallback decision. The duplicate verification loop is gone.
- Integration fixtures use pytest temporary directories. Child interpreters use an environment allowlist and block socket operations. Dropbox no longer loads dotenv at import. The missing-credential test checks setup help and upload failure offline.
- The registry tester checks file identity before provider work and requires explicit overwrite permission. Unsupported Fire arguments remain with the shared launcher (I5).
- S3 now uses a single PUT. The fal adapter uses the SDK's private CDN client to avoid replay. Live endpoint behaviour and fal size limits remain unverified.

### Earlier provider test repairs

| Affected tests | Cause and correction |
| --- | --- |
| Working setup, missing credentials, missing dependencies, all providers, Dropbox setup | Class mocks hid concrete methods. Check readiness with SDK mocks, simulate missing modules separately and read setup instructions from help metadata. |
| Valid and invalid S3 authentication | Credentials use AWS environment keys. Validation calls `list_buckets`, so mocking `head_bucket` missed the failure. |
| Environment, shared credentials, role, custom endpoint and path style | Stub bucket listing, exercise the SDK profile chain locally and assert raw environment values. The S3 client ignored the advertised role. |
| Multipart success and failure | The URL includes the region and the provider wraps a permanent failure in `NonRetryableError`. |
| Auth and upload fallback, fragile mode | The missing Dropbox class led to a shared factory mock. Class-level side effects missed the clients. Patch each module's client and assert positional paths. |
| Empty file, special characters, Unicode, long filename and three sizes | Path arguments are positional. Mock HEAD here and on fallback to avoid validation requests. |
| Both circular fallback tests | Restore the missing Catbox fixture and distinguish default order from a single explicit destination. Only confirmed pre-submission failures now permit fallback. |

The earlier 11 errors comprised two missing fixtures and nine blocked requests (eight HEAD checks and one AWS call). No tests were removed or newly skipped.
