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
git clone https://github.com/mishakakkar/PyMetricor
cd PyMetricor
pip install -r requirements.txt
```

Dependencies (pinned in `requirements.txt` so scores are reproducible):
- `xxhash` - Duplicate code detection
- `astroid` - AST parsing and inference
- `PyYAML` - PyMetricor configuration
- `pysecurengine` - the security engine and its policy schema (installed from GitHub)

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

**Project-level metric** - `module_coupling` (maintainability) is computed from the import graph of everything analysed in one run: a module's fan-out (project modules it imports), fan-in (project modules that import it) and membership of a load-time import cycle. Imports inside functions and under `if TYPE_CHECKING:` count for fan-in and fan-out but not for cycles, and `from pkg import Name` counts as a dependency on the module that defines `Name` when `pkg/__init__.py` only re-exports it. A file analysed on its own scores 100.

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
      injection_and_request_forgery: 0.5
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

### Security engine and `schema.yml`

The four security metrics come from [PySecurEngine](https://github.com/mishakakkar/PySecurEngine),
a schema-driven interprocedural taint analyser that is installed with PyMetricor
(`requirements.txt` pins release v1.7.0). Its policy (sources, sinks, sanitisers, guards,
validators and severity rules) is the file `schema.yml` that ships with PySecurEngine; see its
README for the format. To score with your own policy, set `PYMETRICOR_SCHEMA=/path/to/schema.yml`.

Capabilities feed four security metrics: `arbitrary_code_execution` (INVOKE_DYNAMIC, SPAWN_PROCESS, PERFORM_REFLECTION, DESERIALIZE, RENDER_TEMPLATE), `broken_cryptography` (PERFORM_CRYPTO), `unsafe_file_access` (MODIFY_FILESYSTEM, EXTRACT_ARCHIVE) and `injection_and_request_forgery` (EXECUTE_QUERY, SEND_REQUEST). Each metric scores `100 * exp(-weight * k)`, where `weight` sums the severity weights of the findings (low 0.01, medium 1, high 2, critical 4) and `k` is the metric's sensitivity in `pymetricor.yml`.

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

The security engine's own tests are in PySecurEngine. Every metric has a clean-vs-violation test (`tests/test_metrics.py` fails if a new metric has none), and config resolution, score aggregation and pipeline robustness each have their own test module.

## Evaluation

The scripts and results behind the paper (security benchmarks, readability against human ratings, defect prediction, and speed on the top PyPI packages) are in [`evaluation/`](evaluation/README.md). Results for the version the paper evaluates (1.7.0) are in `evaluation/results-v1.7.0/`. The security engine's evaluation (synthetic benchmarks, PyVul with repository context, malicious packages) moved to [PySecurEngine's `evaluation/`](https://github.com/mishakakkar/PySecurEngine/tree/main/evaluation).
