# Changelog

## 1.0.1 (unreleased)

### Fixed
- Capabilities inside a chained call's receiver were missed: `hashlib.md5(x).hexdigest()`, `os.popen(c).read()`. Found by the security micro-benchmark.
- An empty or whitespace-only docstring on a function long enough to need one raised `IndexError` in the readability visitor and aborted the whole run. Found while scoring the readability-survey snippets.

## 1.0.0 (unreleased)

First tagged release, intended as the version cited in the paper.

### Changed (affects scores)
- Security section now has three metrics: `broken_cryptography` 0.25, `arbitrary_code_execution` 0.50, new `unsafe_file_access` 0.25. Filesystem findings were computed before but never scored.
- New `weak_hash_used` query: any MD5/SHA-1 call is a medium finding. Before, only externally tainted input to a weak hash was reported, so `broken_cryptography` almost never fired.
- `filesystem_dynamic_path` severity medium -> low.
- Loops are iterated to a fixed point, so loop-carried taint is found.
- Module receivers (`os.path.join`) no longer make a call's result CONSTANT.
- Import aliases are resolved; sanitiser specs added (`shlex.quote`, `shlex.join`, `os.path.basename`, `int`, `float`).

### Changed (no score impact with shipped config)
- Config is loaded from `--config`, `$PYMETRICOR_CONFIG`, or the tool's own `pymetricor.yml`, never the working directory, and is never written implicitly.
- Built-in defaults now equal the shipped `pymetricor.yml` (the old ones referenced removed metrics and had efficiency weights summing to 0.9).
- External sources (`argv`, `environ`, `request`, ...) moved from code to the `sources` section of `schema.yml`.

### Fixed
- A file with mixed tabs/spaces (TabError) crashed the whole run; it is now a per-file error.

### Added
- `tests/` with 88 tests covering every metric, the reasoning engine, config, scoring and pipeline robustness; CI on Python 3.12 and 3.13.
- Pinned `requirements.txt`, `requirements-dev.txt`, `--version`.
