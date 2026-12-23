---
this_file: PLAN.md
---

# Plan

## Provider tests

With `boto3`, `dropbox` and `fal-client` installed, tests that are otherwise skipped fail: they expect the old
provider behaviour or try to reach `s3.amazonaws.com` and `example.com`. Mock at the client boundary, mark real
service tests `online`, then add `features = ['dropbox', 'fal', 's3']` to `[tool.hatch.envs.hatch-test]`.
CI (`ci.yml`) installs all extras, so it depends on this.

## Documentation

Check `src_docs` provider details against the code and rebuild `docs`.
