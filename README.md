# PyMetricor
 
A static analysis tool that scores Python codebases across four dimensions: **Readability**, **Efficiency**, **Maintainability**, and **Security**.
 
Each dimension is made up of multiple metrics. Each metric collects signals across two analysis stages:
  - Token scan
  - AST scan
and produces a weighted score.

All per-file scores are aggregated into a single project-level score using composite mass weighting,
so larger and more complex files contribute proportionally more than trivial ones.

## Installation

Requires Python 3.11+

```bash
git clone https://github.com/Altered-commits/PyMetricor
cd PyMetricor
pip install -r requirements.txt
```

Dependencies:
- `xxhash` - Duplicate code detection
- `astroid` - AST parsing and inference
- `PyYAML` - PyMetricor configuration and Schema for Reasoning Engine

## Configuration

### `pymetricor.yml` - Project Configuration

Controls all scoring weights and per-metric tuning parameters.

**Section weights** - how much each dimension contributes to the final score:
```yaml
weights:
  sections:
    readability: 0.30
    efficiency: 0.20
    maintainability: 0.20
    security: 0.30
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
      preferred_line_length: 140
      ideal_comment_ratio: 0.10
    sensitivity:
      line_length: 0.4
      comment_density: 4.5

  security:
    sensitivity:
      broken_cryptography: 0.5
      arbitrary_code_execution: 0.5
```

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
| `PERFORM_REFLECTION` | `getattr`, `__import__` |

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

`__init__.py` files are always excluded.
