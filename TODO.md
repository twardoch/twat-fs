---
this_file: TODO.md
---

- [ ] Repair the provider tests that fail when the `dropbox`, `fal` and `s3` extras are installed
- [ ] Then enable those extras in the `hatch-test` environment
- [ ] Make `upload.upload_file` raise what its docstring says (`NonRetryableError`, not `ValueError`), or fix the docstring
- [ ] Fix the never-awaited coroutine warning in `tests/test_async_utils.py`
- [ ] Rebuild the `docs` site from `src_docs`
- [ ] Review `src_docs` provider pages against `PROVIDERS_PREFERENCE`
