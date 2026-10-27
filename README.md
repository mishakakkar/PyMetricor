# PyMetricor
 
A static analysis tool that scores Python codebases across four dimensions: **Readability**, **Efficiency**, **Maintainability**, and **Security**.
 
Each dimension is made up of multiple metrics. Each metric collects signals across two analysis stages:
  - Token scan
  - AST scan
and produces a weighted score.

All per-file scores are aggregated into a single project-level score using composite mass weighting,
so larger and more complex files contribute proportionally more than trivial ones.

## Installation

Requires Python 3.12+ (the code uses `typing.override`)

```bash
git clone https://github.com/Altered-commits/PyMetricor
cd PyMetricor
pip install -r requirements.txt
```

Dependencies (pinned in `requirements.txt` so scores are reproducible):
- `xxhash` - Duplicate code detection
- `astroid` - AST parsing and inference
- `PyYAML` - PyMetricor configuration and Schema for Reasoning Engine

## Configuration

### `pymetricor.yml` - Project Configuration

The config file is looked up in this order, and is never created implicitly:

1. `--config FILE` on the command line
2. the `PYMETRICOR_CONFIG` environment variable
3. `pymetricor.yml` next to `main.py` (the shipped defaults)

Results therefore do not depend on the directory PyMetricor is run from. A user file only needs the keys it changes; everything else falls back to the shipped values. Every weight group must sum to 1.0, and unknown keys are reported as warnings.

Controls all scoring weights and per-metric tuning parameters.

**Section weights** - how much each dimension contributes to the final score:
```yaml
weights:
  sections:
    readability: 0.30
    efficiency: 0.25
    maintainability: 0.25
    security: 0.20
```

**Composite mass** - how file size is computed for aggregation weighting. Larger/more complex files contribute more to the project score:
```yaml
weights:
  file_composite:
    loc: 0.2        # Lines of code
    tokens: 0.4     # Token count
    ast_nodes: 0.4  # AST node count
```

**Per-metric weights** - how much each individual metric contributes to its section. Must sum to 1.0 per section.

**Tuning** - each metric exposes sensitivity constants and thresholds that control how harshly violations are penalised. For example:

```yaml
tuning:
  readability:
    thresholds:
      preferred_line_length: 100
      ideal_comment_ratio: 0.10
      min_identifier_length: 2
    sensitivity:
      line_length: 0.05
      comment_density: 4.5
      identifier_length: 2.0

  security:
    sensitivity:
      broken_cryptography: 0.5
      arbitrary_code_execution: 0.5
      unsafe_file_access: 0.5
```

Docstring lines count toward `ideal_comment_ratio`, and files shorter than `min_function_size` need no comments. `identifier_length` penalises the share of distinct names shorter than `min_identifier_length`; loop targets, comprehension variables, `_`, `self` and `cls` are exempt.

Higher sensitivity values produce steeper score decay for the same number of violations.
Security sensitivity constants are the `k` values fed into the exponential decay formula `100 * exp(-weight * k)`.

**Identifier style** - the naming convention enforced per symbol category:
```yaml
tuning:
  readability:
    identifier_style:
      function_def: PASCAL_CASE
      class_def: PASCAL_CASE
      instance_attr: SNAKE_CASE
      variable: SNAKE_CASE
```

Supported styles: `SNAKE_CASE`, `PASCAL_CASE`, `CAMEL_CASE`, `SCREAMING_SNAKE_CASE`, `KEBAB_CASE`, `UPPER_FLAT_CASE`, `FLATCASE`, `TRAIN_CASE`, `COBOL_CASE`.

### `schema.yml` - Reasoning Engine Knowledge Base

This file is the entire domain knowledge of the security's reasoning engine.
No security logic is hardcoded in Python - adding or changing an entry here immediately changes engine behaviour with no code changes required.

**Properties** - the abstract traits a value can carry through the program:

| Property | Meaning |
|---|---|
| `CONSTANT` | Value is a known literal, not influenced by runtime input |
| `DYNAMIC` | Value is constructed at runtime and cannot be statically verified |
| `EXTERNAL_ORIGIN` | Value originates from user input, environment, or network |
| `TEXTUAL` | Value is string-like |
| `BYTES_LIKE` | Value is bytes or bytearray |
| `CODE_LIKE` | Value could be interpreted as executable code |
| `REFLECTIVE` | Value is used for attribute/module lookup |
| `FINITE_DOMAIN` | Refinement of DYNAMIC - value comes from a known finite set |

**Capabilities** - what a function *can do*, not whether it is dangerous. The engine records capability use; queries decide whether it is a problem:

| Capability | Triggered by |
|---|---|
| `INVOKE_DYNAMIC` | `exec`, `eval`, `compile` |
| `MODIFY_FILESYSTEM` | `open` |
| `SPAWN_PROCESS` | `os.system`, `subprocess.run`, `subprocess.Popen`, etc. |
| `PERFORM_CRYPTO` | `hashlib.md5`, `hashlib.sha1` |
| `PERFORM_REFLECTION` | `getattr`, `__import__` (no schema entries yet) |

Capabilities feed three security metrics: `arbitrary_code_execution` (INVOKE_DYNAMIC, SPAWN_PROCESS, PERFORM_REFLECTION), `broken_cryptography` (PERFORM_CRYPTO) and `unsafe_file_access` (MODIFY_FILESYSTEM).

**Sources** - where untrusted data enters without a call: attribute names such as `argv`, `environ` and `form`, and globals such as `request`, are listed under `sources` in `schema.yml`.

**Sanitisers** - `shlex.quote`, `shlex.join`, `os.path.basename`, `int` and `float` are function specs that remove `EXTERNAL_ORIGIN` (and `DYNAMIC` where the result is safe to splice) and add `SANITIZED`.

**Import aliases** - `import subprocess as sp` and `from os import system` are resolved to their qualified names before schema lookup.

**Functions** - how each function transforms abstract values.
Each entry defines what properties the return value carries and whether calling it produces a capability:
```yaml
functions:
  input:
    returns:
      type: str
      adds: [EXTERNAL_ORIGIN, DYNAMIC, TEXTUAL]   # return value is tainted

  os.system:
    produces_capability: SPAWN_PROCESS             # calling this is recorded
```

**Queries** - what counts as a finding. Each query specifies a capability and the property conditions that must hold on the arguments for a finding to fire:
```yaml
queries:
  spawn_external_command:
    when:
      capability: SPAWN_PROCESS
      argument_has: [EXTERNAL_ORIGIN]   # tainted input reached the command
    severity: critical

  dynamic_execution_constant:
    when:
      capability: INVOKE_DYNAMIC
      argument_has: [CONSTANT]
      argument_lacks: [DYNAMIC, EXTERNAL_ORIGIN]  # literal string, probably safe
    severity: low
```

Severity levels: `info` → `low` → `medium` → `high` → `critical`.

## Usage

```bash
python main.py [PATH...] [OPTIONS]
```

### Examples

```bash
# Analyse all .py files under src/
python main.py src/

# Analyse specific files
python main.py main.py utils.py

# Show 5 worst files and 10 worst metrics
python main.py src/ --depth 5 --metrics 10

# Print score only
python main.py src/ --quiet

# Machine-readable JSON output
python main.py src/ --json

# Disable ANSI colours (for pipes or CI)
python main.py src/ --no-color
```

### Options
 
| Flag | Default | Description |
|---|---|---|
| `-d / --depth N` | 3 | Show N worst-scoring files in the report |
| `-m / --metrics N` | 5 | Show N worst-scoring metrics globally |
| `-q / --quiet` | off | Print final score only |
| `--json` | off | Output full results as JSON |
| `--no-color` | off | Disable ANSI color codes |
| `--max-errors N` | 10 | Abort after N file errors |
| `--ignore PATH...` | none | Skip files or directories |
| `-e / --explain` | off | Show offenders and fix advice per metric |
| `-c / --config FILE` | tool's `pymetricor.yml` | Use a different config file |
| `--version` | | Print the version |

`__init__.py` files are always excluded.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests/
```

Every metric has a clean-vs-violation test (`tests/test_metrics.py` fails if a new metric has none), and the reasoning engine, config resolution, score aggregation and pipeline robustness each have their own test module.

## Evaluation

The scripts and results behind the paper (security benchmarks, readability against human ratings, defect prediction, and speed on the top PyPI packages) are in [`evaluation/`](evaluation/README.md).
