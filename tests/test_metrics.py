'''
One test per metric: a clean snippet must score high and a snippet that
violates exactly that metric must score clearly lower. The coverage test
fails if a metric is added to core/enums.py without a test here.
'''

# Python stuff
import pytest

# My stuff
from conftest   import Metrics
from core.enums import ReadabilityMetric, EfficiencyMetric, MaintainabilityMetric, SecurityMetric

CLEAN: str = '''
"""Module docstring."""


def add(first: int, second: int) -> int:
    """Return the sum."""
    total: int = first + second
    return total


class Point:
    """A point."""

    def __init__(self, x_pos: int) -> None:
        """Store x."""
        self.x_pos: int = x_pos

    def get(self) -> int:
        """Return x."""
        return self.x_pos
'''

# Comment density is the one metric CLEAN does not satisfy: ~6% hash comments is the target
WELL_COMMENTED: str = (
    '"""Module docstring."""\n\n\n'
    'def compute(a: int) -> int:\n'
    '    """Compute a value."""\n'
    '    # Accumulate step by step\n'
    + "".join(f"    a = a + {i}\n" for i in range(14))
    + "    return a\n"
)

def _Lines(template: str, n: int) -> str:
    return "".join(template.format(i=i) for i in range(n))

BAD: dict[str, str] = {
    "LINE_LENGTH_DISTRIBUTION":           _Lines("value_{i} = '" + "a" * 300 + "'\n", 5),
    "INDENTATION_STABILITY":              "def f(a):\n    if a:\n          b = 2\n    if a:\n      c = 3\n"
                                          "    if a:\n            d = 4\n    for i in a:\n       e = 5\n",
    "IDENTIFIER_STYLE":                   "def BadName():\n    pass\nclass bad_class:\n    pass\nSomeVar = 1\nanotherVar = 2\n",
    "COMMENT_DENSITY":                    "def compute(a, b, c, d):\n" + _Lines("    v{i} = a + b + c + d + {i}\n", 25) + "    return v1\n",
    "NESTING_DEPTH":                      "def f(x):\n" + "".join("    " * (i + 1) + f"if x > {i}:\n" for i in range(10)) + "    " * 11 + "return x\n",
    "BLANK_LINE_RHYTHM":                  _Lines("v{i} = {i}\n" + "\n" * 6, 6),
    "ANNOTATION_CONSISTENCY":             "a: int = 1\nb = 2\nc: int = 3\nd = 4\ne: str = 'x'\nf = 'y'\n",
    "STRING_FORMATTING_CONSISTENCY":      "n = 1\na = f'{n}'\nb = '%s' % n\nc = '{}'.format(n)\nd = f'{n}'\ne = '%d' % n\nf = '{}'.format(n)\n",
    "CYCLOMATIC_COMPLEXITY":              "def f(x):\n" + _Lines("    if x == {i} and x > {i} or x < -{i}:\n        x += 1\n", 30) + "    return x\n",
    "REDUNDANT_CODE":                     "items = [1, 2]\na = [x for x in items]\nb = items[:]\nc = list(list(items))\nd = str('x')\n"
                                          + _Lines("def g{i}(v):\n    t = v + 1\n    t = t * 2\n    return t\n", 4),
    "DEAD_CODE":                          "import os\nimport sys\nimport json\ndef f():\n    unused_a = 1\n    unused_b = 2\n"
                                          "    return 1\n    print('never')\nif False:\n    x = 1\n",
    "INHERITANCE_DEPTH":                  "class A: pass\nclass C0(A): pass\n"
                                          + "".join(f"class C{i}(C{i - 1}): pass\n" for i in range(1, 10)),
    "METHOD_RECEIVER_NAMING_CONSISTENCY": "class K:\n    def a(this):\n        return 1\n    def b(me):\n        return 2\n"
                                          "    @classmethod\n    def c(klass):\n        return 3\n",
    "PARAMETER_BLOAT":                    "def f(" + ", ".join(f"p{i}" for i in range(20)) + "):\n    return p0\n",
    "EXCEPTION_HYGIENE":                  "def f():\n" + _Lines("    try:\n        pass\n    except:\n        pass\n", 6),
    "FUNCTION_LENGTH":                    "def f():\n" + _Lines("    v{i} = {i}\n", 600) + "    return v1\n",
    "CLASS_COMPLEXITY":                   "class Big(A, B, C, D, E):\n    def __init__(self):\n" + _Lines("        self.a{i} = {i}\n", 40)
                                          + _Lines("    def m{i}(self):\n        return {i}\n", 40),
    "BROKEN_CRYPTOGRAPHY":                "import hashlib\nh = hashlib.md5(b'x')\ng = hashlib.sha1(b'y')\n",
    "ARBITRARY_CODE_EXECUTION":           "import os\nexec(input())\nos.system(input())\n",
    "UNSAFE_FILE_ACCESS":                 "open(input())\nopen(input(), 'w')\n",
}

ALL_METRICS: set[str] = {
    m.name for enum in (ReadabilityMetric, EfficiencyMetric, MaintainabilityMetric, SecurityMetric)
    for m in enum if m.name != "COUNT"
}

def test_every_metric_has_a_test():
    assert set(BAD) == ALL_METRICS

@pytest.mark.parametrize("metric", sorted(BAD))
def test_violation_lowers_metric(metric: str):
    clean_src: str = WELL_COMMENTED if metric == "COMMENT_DENSITY" else CLEAN
    clean: float   = Metrics(clean_src)[metric]
    bad: float     = Metrics(BAD[metric])[metric]

    assert clean >= 90.0, f"{metric}: clean sample scored {clean:.1f}"
    assert bad <= clean - 10.0, f"{metric}: violation scored {bad:.1f} vs clean {clean:.1f}"

@pytest.mark.parametrize("metric", sorted(BAD))
def test_scores_stay_in_range(metric: str):
    for score in Metrics(BAD[metric]).values():
        assert 0.0 <= score <= 100.0

def test_more_violations_score_lower():
    one: float  = Metrics("import hashlib\nhashlib.md5(b'x')\n")["BROKEN_CRYPTOGRAPHY"]
    four: float = Metrics("import hashlib\n" + "hashlib.md5(b'x')\n" * 4)["BROKEN_CRYPTOGRAPHY"]
    assert four < one < 100.0

    shallow: float = Metrics("def f(" + ", ".join(f"p{i}" for i in range(10)) + "):\n    return p0\n")["PARAMETER_BLOAT"]
    deep: float    = Metrics(BAD["PARAMETER_BLOAT"])["PARAMETER_BLOAT"]
    assert deep < shallow

def test_identical_input_gives_identical_scores():
    assert Metrics(BAD["REDUNDANT_CODE"]) == Metrics(BAD["REDUNDANT_CODE"])


def test_empty_docstring_does_not_crash():
    """An empty or whitespace-only docstring used to raise IndexError and abort the whole run."""
    body = "".join(f"    x = x + {i}\n" for i in range(12))   # long enough to require a docstring
    m = Metrics('def f(x):\n    """   """\n' + body + '    return x\n')
    assert m
