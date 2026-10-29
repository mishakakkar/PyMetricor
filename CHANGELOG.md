# Changelog

## 1.2.0

Path-traversal modelling, and size and complexity thresholds calibrated on code. Thresholds were chosen on a 100-package sample of one half of the top-950 PyPI corpus (seed 2026) and checked on the other half: metrics that give more than 90% of held-out files a perfect score fell from 12 to 8. On PySASTBench, file-level F1 rose from .69 to .79.

### Changed (affects scores)
- `max_function_length` 200 -> 50, `max_parameter_bloat` 8 -> 4, `max_inheritance_depth` 5 -> 2, `max_exception_violations` 2 -> 0, `max_class_methods` 18 -> 6, `max_class_attributes` 15 -> 5, `avg_complexity_base` 10 -> 3.
- Nesting depth counts each source line once, at its deepest node; its sensitivity is 1.2 -> 0.4.

### Added
- Schema `guards`: `startswith` on a NORMALIZED path (`normalized_prefix`) and calls named like containment helpers such as `is_safe_path` or `is_relative_to` (`path_containment`) sanitise the tested value.
- Schema `control`: terminator calls (`abort`, `sys.exit`, ...). A branch that always exits no longer flows into the code after it.
- Schema `sources.route_decorators`: parameters of `@app.route`, `@router.get` and similar handlers are external input. New request attributes: `files`, `values`, `cookies`, `headers`, `COOKIES`, `META`, `query_params`, `path_params`.
- File sinks: `flask.send_file`, `os.remove`, `os.unlink`, `os.rmdir`, `shutil.rmtree`, `shutil.copy`, `shutil.copyfile`, `shutil.move`. `os.path.abspath`, `realpath` and `normpath` add NORMALIZED; `werkzeug.utils.secure_filename` is a sanitiser.
- `CITATION.cff` and `.zenodo.json` for citation and archiving.

## 1.1.0

Readability scoring recalibrated against human ratings (CodeQual, 637 human-rated Python samples). Rules were chosen on a dev half and checked once on a held-out half split by problem: within-source Spearman with mean human readability rose from -0.00 to 0.13 for the readability section and from 0.14 to 0.21 for the composite.

### Changed (affects scores)
- `comment_density`: docstring lines now count as documentation, and files no longer than `min_function_size` non-blank lines are not penalised for having no comments. Before, any file without `#` comments scored 0 on this metric.
- Module docstrings are not required for modules shorter than `min_function_size` lines.
- `preferred_line_length` 140 -> 100, `line_length` sensitivity 0.4 -> 0.05.
- `max_feasible_nesting` 7 -> 4, so nesting depth separates ordinary code.

### Fixed
- `if {}:` / `while {...}:` raised `AttributeError` in the dead-code rule and aborted the whole run (2 of 950 top PyPI packages, found by the RQ5 robustness run).
- An unexpected exception inside any stage is now recorded as an error on that file and the run continues, instead of aborting the project.
- Files whose analysis stopped part-way (for example, tokenizable but unparseable code) are left out of the project composite. Before, their missing metrics scored 0 and pulled the project score down.

### Added
- `identifier_length` readability metric (weight 0.12): share of distinct names shorter than `min_identifier_length` (2). Weights of `annotation_consistency` (0.15 -> 0.09) and `string_formatting_consistency` (0.16 -> 0.10) reduced to make room.

## 1.0.1

### Fixed
- Capabilities inside a chained call's receiver were missed: `hashlib.md5(x).hexdigest()`, `os.popen(c).read()`. Found by the security micro-benchmark.
- An empty or whitespace-only docstring on a function long enough to need one raised `IndexError` in the readability visitor and aborted the whole run. Found while scoring the readability-survey snippets.

## 1.0.0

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
