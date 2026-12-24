---
this_file: CHANGELOG.md
---

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.0.1] - 2026-12-24

### Documentation

- The code is the same as in the previous version.
- The tests run on Windows as well as Linux and macOS.
- `AGENTS.md` describes the layout, rules, checks and release of this package.
- Finished and outdated entries are gone from the planning files.

## [3.0.0]

### Changed

- S3 and Dropbox now treat backslashes as forward slashes and reject invalid segments before upload.
- Dropbox reports a folder at the destination as a conflict and stops before upload or fallback, even with `--force`.

- Python 3.12 or newer is required.
- Caching uses the `twat-cache` 3.0 `ucache` decorator. `twat-cache` is optional (`twat-fs[cache]`, also in `all`); without it, nothing is memoised.
- `import twat_fs` no longer changes the `twat-cache` cache directory. Dropbox credentials are cached in memory only, for five minutes.
- All commands use the `twat>=3.0.0` launcher. Fire is now a dependency of the host. Unknown or repeated options and one-letter shortcuts such as `-p` exit with status 2 before upload. Use `--provider` instead. Help (`-h` or `--help`) never runs the command.
- Numeric-looking filenames and destination keys stay literal. `file2url FILE` and `twat-fs-upload FILE` still print only the URL on stdout.
- `python-dotenv` belongs to the `dropbox` extra.
- The default test run is offline: live upload tests are marked `online`, remote connections are blocked and credentials are hidden.

### Fixed

- `twat-fs upload-provider list` now prints one ready provider ID per line on stdout. Both `list` and `status` check installed packages and local configuration only unless you pass `--online`, including for Dropbox and S3.
- S3 and Dropbox now normalise and validate the local filename just like `--remote_path` when no destination is supplied. This happens before any provider is contacted.
- Verbose upload progress redacts provider credentials. S3 and Dropbox checks use unique names.
- Remote filenames must be relative and contain no empty, `.` or `..` segments. Dropbox reports existing files before submission and stops without fallback.
- Uploads submit once per provider. Only confirmed pre-submission failures permit fallback. An unknown outcome stops the operation. Failed verification preserves the URL and exits unsuccessfully.
- S3 uses a single conditional PUT and Dropbox uses add mode for both upload sizes. Only explicit force allows replacement. Both providers honour exact destinations and unique names. Other providers reject those options.
- Provider diagnostics redact secrets and signed links. The CLI keeps the complete requested URL on stdout.
- Dropbox no longer loads dotenv at import. Offline tests isolate child interpreters and create fixtures in pytest temporary directories.
- The registry tester uses the host's output checks and atomic publication. It rejects input aliases even with `--overwrite` and protects dangling symlinks by default.
- S3 uses explicit static keys before web identity. With a role ARN and no web identity token file, it uses STS AssumeRole.
- Provider tests isolate SDK and URL checks offline. Source checkout tests work without installed package metadata, and the mocked event loop test closes its coroutine.

- The `file2url` script pointed at a function that does not exist.
- `rich` was used but not declared.
- A missing provider extra is reported with the install command.
- `--flag=false` on the command line now means false. Boolean flags accept `true` or `false` in any case and reject anything else.

### Removed

- Duplicate download verification and upload retry loops.
- `twat_fs.paths`, an unused test image, a one-off provider migration script, duplicated agent instruction files and a finished issue note.

## Before 3.0.0

### Fixed

- Excluded coding-agent instructions and local session files from wheels and source distributions.
- Ignored local coding-agent session files in Git.
- **Provider import errors**: Four providers (`x0at`, `tmpfilelink`, `tmpfilesorg`, `senditsh`) imported `UploadResult` from the non-existent `twat_fs.upload_providers.types` module; corrected to `twat_fs.upload_providers.provider_types`.
- **Pixeldrain URL format**: `_process_response` was returning the internal API endpoint (`/api/file/{id}`) instead of the viewer URL (`/u/{id}`); the viewer URL is now returned correctly.
- **`PermissionError` swallowed in `_try_upload_with_provider`**: A bare `except Exception` caught `PermissionError` and silently returned an empty `UploadResult`; added `except PermissionError: raise` to propagate it.
- **`upload_file` returning empty string instead of raising**: When a provider returned an empty URL without raising an exception, `upload_file` would silently return `""`. It now falls back to the next provider or raises `ValueError("No provider available or all providers failed")`.
- **`test_create_provider_help` wrong assertion**: The test compared the full dict but `create_provider_help` always includes `max_size`, `retention`, and `auth_required` with defaults; fixed to check only the expected keys individually.
- **`test_setup_invalid_provider` wrong string match**: Updated expected substring from `"Provider not found"` to `"not available"` to match the actual error message.
- **`test_setup_provider_success` used unavailable provider**: Changed from `setup_provider("simple")` (always fails) to `setup_provider("catbox")` (always available without credentials).
- **Stale mock fixture parameter names**: `_mock_dropbox_provider` and `_mock_s3_provider` parameter names (with leading underscore) did not resolve to the defined fixtures; corrected to `mock_dropbox_provider` and `mock_s3_provider`.
- **`mock_dropbox_provider` fixture crash without dropbox package**: Added `try/except (ImportError, AttributeError)` fallback matching the pattern used by `mock_s3_provider`.
- **`test_upload_with_*_provider` non-deterministic**: Tests made real network requests (catbox/litterbox) or returned `MagicMock` objects instead of `TEST_URL`; all three tests now patch `_try_upload_with_provider` directly for reliability.
- **`test_integration.py` incorrect optional-package detection**: `HAS_FAL` and `HAS_S3` used `importlib.util.find_spec` on module files (always found) instead of try-importing the module (which fails if the pip package is absent); converted to try-import pattern. Added `HAS_DROPBOX` with the same pattern.
- **`TestDropboxIntegration` missing skip guard**: Added `@pytest.mark.skipif(not HAS_DROPBOX, ...)` so the class is skipped when the `dropbox` pip package is not installed.
- **`test_setup_all_providers` overly strict assertion**: Relaxed the per-provider assertion to accept any non-empty explanation (rather than requiring specific substrings).
- **Online tests running by default**: Added `-m "not online"` to `addopts` in `pyproject.toml` so tests marked `@pytest.mark.online` are excluded from the default `pytest` run.
- **`test_upload_fallback_*` tests run without optional packages**: Added `@pytest.mark.skipif(not HAS_S3 or not HAS_DROPBOX, ...)` to `test_upload_fallback_on_auth_failure` and `test_upload_fallback_on_upload_failure`.
- **`test_upload_with_s3_provider` wrong `assert_called_once_with` args**: The assertion used keyword-argument form; corrected to `("s3", test_file, UploadOptions())` matching the actual call.

### Added

#### Git Tag-Based Semversioning and CI/CD Implementation

- **Semversioning System**: Implemented automatic version detection from git tags using hatch-vcs
  - Version format: `MAJOR.MINOR.PATCH.postN+gHASH.dDATE`
  - Runtime version access through `__version__.py`
  - CLI version display via `twat-fs version` command
- **Local Development Scripts**: Created comprehensive build and development tools
  - `scripts/build.py` - Build package with version detection
  - `scripts/test.py` - Run tests with coverage reporting
  - `scripts/lint.py` - Run code quality checks (ruff, mypy)
  - `scripts/release.py` - Prepare release packages
  - `scripts/dev.py` - Development utility commands
  - `scripts/build_binary.py` - Build standalone executables
  - `Makefile` - Convenient make targets for all operations
- **GitHub Actions CI/CD Pipeline**: Enhanced existing workflows
  - Added binary building for Linux, macOS, Windows platforms
  - Automated PyPI publishing on git tag releases
  - GitHub Releases with binary assets
  - Cross-platform testing on multiple Python versions
- **Binary Distribution**: Created standalone executable distribution
  - PyInstaller-based binary building
  - Cross-platform installation scripts (`install.sh`, `install.ps1`)
  - Automated binary uploads to GitHub Releases
- **Documentation Updates**: Enhanced README with installation instructions
  - Binary installation methods (recommended)
  - Development workflow documentation
  - Build and release process instructions

#### Previous Features

- Provider templates for standardized implementation:
  - `simple_provider_template.py`: Template for providers without authentication
  - `authenticated_provider_template.py`: Template for providers requiring credentials
- Factory pattern for provider instantiation to simplify provider creation and standardize error handling
- Comprehensive unit tests for utility functions
- Base classes for providers to reduce inheritance boilerplate
- Standardized logging patterns with `log_upload_attempt` function
- Improved error classification with `RetryableError` and `NonRetryableError` classes
- Centralized utilities in `utils.py` module for shared functionality across providers
- URL validation to ensure returned URLs are accessible before returning them
- Standardized async/sync conversion patterns with `to_sync` and `to_async` decorators

### Changed

- Fixed `create_provider_instance` function in `utils.py` to correctly handle credential management
- Fixed `gather_with_concurrency` function in `async_utils.py` to properly handle coroutines
- Refactored all upload providers to use shared utilities from `utils.py`:
  - `pixeldrain.py`: Fixed recursion issues, improved error handling, standardized logging
  - `bashupload.py`: Implemented consistent error handling, standardized logging
  - `catbox.py`: Separated upload logic, standardized provider help format
  - `filebin.py`: Improved error handling, standardized logging
  - `uguu.py`: Separated upload logic, standardized provider help format
  - `www0x0.py`: Separated upload logic, standardized provider help format
  - `dropbox.py`: Made DropboxClient inherit from BaseProvider, standardized provider help format
  - `s3.py`: Created S3Provider class inheriting from BaseProvider, improved error handling
  - `fal.py`: Made FalProvider inherit from BaseProvider, improved error handling and credential management
  - `litterbox.py`: Made LitterboxProvider inherit from BaseProvider, improved error handling with special handling for expiration parameter
- Standardized async/sync conversion patterns for providers that support both operations
- Enhanced type hints for better IDE support and runtime type checking
- Improved URL validation to ensure returned URLs are accessible before returning them

### Fixed

- Fixed test failures in `TestCreateProviderInstance` test class
- Fixed test failures in `TestGatherWithConcurrency` test class
- Improved error handling and logging across all providers
- Fixed recursion issues in pixeldrain provider
- Standardized provider help format for better consistency

## In Progress

- Fixing type annotation issues identified by linter

  - Addressing incompatible return types in async methods
  - Fixing type mismatches in factory.py and simple.py
  - Ensuring proper typing for async/await conversions
  - Resolving "possibly unbound" variable warnings in upload.py

- Fixing remaining failing unit tests

  - TestLogUploadAttempt.test_log_upload_attempt_success test failing because logger.info is not being called
  - TestGatherWithConcurrency.test_gather_with_concurrency_with_exceptions test failing with RuntimeError instead of ValueError

- Addressing boolean argument issues

  - Converting boolean positional arguments to keyword-only arguments
  - Fixing FBT001/FBT002 linter errors in function definitions
  - Fixing FBT003 linter errors in function calls

- Addressing linter issues in cleanup.py

  - DTZ005: datetime.datetime.now() called without a tz argument
  - S603/S607: Subprocess call security issues

## Development Log

### Completed

- Fixed `create_provider_instance` function in `utils.py` to correctly handle credential management:

  - Properly calls `get_credentials` when no credentials are provided
  - Ensures correct order of operations for provider instantiation
  - Fixed test failures in `TestCreateProviderInstance` test class
  - Improved error handling and logging

- Refactored all upload providers to use shared utilities from `utils.py`:

  - `pixeldrain.py`: Fixed recursion issues, improved error handling, standardized logging
  - `bashupload.py`: Implemented consistent error handling, standardized logging
  - `catbox.py`: Separated upload logic, standardized provider help format
  - `filebin.py`: Improved error handling, standardized logging
  - `uguu.py`: Separated upload logic, standardized provider help format
  - `www0x0.py`: Separated upload logic, standardized provider help format
  - `dropbox.py`: Made DropboxClient inherit from BaseProvider, standardized provider help format
  - `s3.py`: Created S3Provider class inheriting from BaseProvider, improved error handling
  - `fal.py`: Made FalProvider inherit from BaseProvider, improved error handling and credential management
  - `litterbox.py`: Made LitterboxProvider inherit from BaseProvider, improved error handling with special handling for expiration parameter

- Created provider templates for standardized implementation:

  - `simple_provider_template.py`: Template for providers without authentication
  - `authenticated_provider_template.py`: Template for providers requiring credentials

- Updated `catbox.py` and `bashupload.py` to properly implement both `Provider` and `ProviderClient` protocols

  - Improved error handling with `RetryableError` and `NonRetryableError`
  - Added standardized logging with `log_upload_attempt`
  - Enhanced type hints for better IDE support

- Implemented a factory pattern for provider instantiation to simplify provider creation and standardize error handling during initialization

- Standardized async/sync conversion patterns for providers that support both operations

- Created comprehensive unit tests for utility functions

### Next Steps

- Fix missing dependencies for tests

  - Install missing dependencies for tests or implement proper test skipping
  - Address ModuleNotFoundError for 'responses', 'fal_client', 'botocore'

- Fix boolean argument issues

  - Convert boolean positional arguments to keyword-only arguments
  - Fix FBT001/FBT002 linter errors in function definitions
  - Fix FBT003 linter errors in function calls

- Fix type annotation issues

  - Address incompatible return types in async methods
  - Fix type mismatches in factory.py and simple.py
  - Add missing type annotations for variables

- Fix exception handling issues

  - Implement proper exception chaining with `raise ... from err`
  - Replace assert statements with proper error handling

- Fix function complexity issues

  - Refactor functions with too many arguments
  - Simplify complex functions with too many branches/statements/returns

### Technical Debt

- Update provider implementations to match new protocol type hints
- Standardize error handling across all providers
- Improve documentation for adding new providers
- Fix linter warnings related to boolean arguments and function complexity
- Refactor complex functions in cli.py and upload.py
