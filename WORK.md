---
this_file: WORK.md
---

# Work Progress

## 3.0.0

- Adopted the `twat-cache` 3.0 API, Python 3.12 floor and repo sweep.
- Verified offline with Python 3.12. All extras plus cache passed 164 tests. Extras alone passed 162 with 2 dependency skips. Cache alone passed 130 with 34 skips. Core passed 129 with 35 skips. Every run deselected 24 online tests.
- The existing Python 3.14 Hatch environment passed 129 tests with 35 skips via pytest with only pytest-asyncio loaded. The sandbox blocked the rerun plugin's localhost bind and the uvx cache lock. Direct Ruff checks passed.

## Provider failures

| Affected tests | Cause and correction |
| --- | --- |
| Working setup, missing credentials, missing dependencies, all providers, Dropbox setup | Class mocks hid concrete methods. Check readiness with SDK mocks, simulate missing modules separately and read setup instructions from help metadata. |
| Valid and invalid S3 authentication | Credentials use AWS environment keys. Validation calls `list_buckets`, so mocking `head_bucket` missed the failure. |
| Environment, shared credentials, role, custom endpoint and path style | Stub bucket listing, exercise the SDK profile chain locally and assert raw environment values. The S3 client ignored the advertised role. |
| Multipart success and failure | The URL includes the region and the provider wraps a permanent failure in `NonRetryableError`. |
| Auth and upload fallback, fragile mode | The missing Dropbox class led to a shared factory mock. Class-level side effects missed the clients. Patch each module's client and assert positional paths. |
| Empty file, special characters, Unicode, long filename and three sizes | Path arguments are positional. Mock HEAD here and on fallback to avoid validation requests. |
| Both circular fallback tests | Restore the missing Catbox fixture, distinguish default order from a single explicit destination and retry temporary failures on the same provider. |

The 11 errors comprised two missing fixtures and nine blocked requests (eight HEAD checks and one AWS call). No tests were removed or newly skipped.
