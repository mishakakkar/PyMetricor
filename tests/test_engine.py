'''Security reasoning engine: taint, policy queries, aliases, sanitisers, loops, embedded code.'''

# Python stuff
from pathlib import Path
from textwrap import dedent
from typing  import List, Set, Tuple

import pytest
from astroid import builder  # type: ignore

# My stuff
from core.reasoning.loader      import LoadSchema, SchemaBundle
from core.reasoning.interpreter import Interpreter
from core.reasoning.queries     import EvaluateAll, Finding

SCHEMA: SchemaBundle = LoadSchema(Path(__file__).resolve().parent.parent / "schema.yml")

def Findings(source: str) -> List[Finding]:
    module = builder.parse(dedent(source))
    return EvaluateAll(Interpreter(SCHEMA).Analyze(module), SCHEMA)

def Queries(source: str) -> Set[str]:
    return {f.query_name for f in Findings(source)}

def Calls(source: str) -> List[Tuple[str, int]]:
    return [(f.call_name, f.line) for f in Findings(source)]

# vvv Taint vs constant (the paper's core claim) vvv
def test_tainted_exec_is_critical_constant_exec_is_low():
    tainted:  List[Finding] = Findings("exec(input())")
    constant: List[Finding] = Findings("exec('x = 1')")
    assert {f.severity for f in tainted}  == {"critical"}
    assert {f.severity for f in constant} == {"low"}

def test_taint_flows_through_assignment_and_fstring():
    assert "dynamic_execution_external" in Queries("a = input()\nb = f'print({a})'\nexec(b)")

def test_external_attribute_sources_come_from_schema():
    assert "spawn_external_command" in Queries("import os, sys\nos.system(sys.argv[1])")
    assert "argv" in SCHEMA.sources.attributes

def test_seeded_request_global():
    assert "dynamic_execution_external" in Queries("eval(request.args)")

def test_parameter_is_dynamic_not_external():
    q: Set[str] = Queries("def f(code):\n    exec(code)")
    assert "dynamic_execution_unknown" in q
    assert "dynamic_execution_external" not in q

def test_equality_refinement_drops_dynamic():
    q: Set[str] = Queries("def f(cmd):\n    if cmd == 'ls':\n        import os\n        os.system(cmd)")
    assert "spawn_dynamic_command" not in q

# vvv Import aliases vvv
@pytest.mark.parametrize("source, call", [
    ("import subprocess as sp\nsp.run(input())",           "subprocess.run"),
    ("from os import system\nsystem(input())",             "os.system"),
    ("from subprocess import Popen as P\nP(input())",      "subprocess.Popen"),
    ("from hashlib import md5\nmd5(b'x')",                 "hashlib.md5"),
])
def test_import_aliases_resolve_to_schema_names(source: str, call: str):
    assert call in {name for name, _ in Calls(source)}

def test_rebinding_an_alias_shadows_the_import():
    assert Findings("import subprocess as sp\nsp = object()\nsp.run(input())") == []

def test_relative_import_is_not_treated_as_stdlib():
    assert Findings("from . import system\nsystem(input())") == []

# vvv Sanitisers vvv
def test_shlex_quote_sanitises_shell_argument():
    assert Findings("import os, shlex\nos.system('ls ' + shlex.quote(input()))") == []

def test_unsanitised_shell_argument_still_fires():
    assert "spawn_external_command" in Queries("import os\nos.system('ls ' + input())")

def test_int_conversion_sanitises():
    assert Findings("import os\nos.system('kill ' + str(int(input())))") == []

def test_basename_removes_taint_but_path_stays_dynamic():
    q: Set[str] = Queries("import os\nopen(os.path.basename(input()))")
    assert q == {"filesystem_dynamic_path"}

def test_sanitiser_does_not_hide_other_operands():
    q: Set[str] = Queries("import os, shlex\nos.system(input() + shlex.quote(input()))")
    assert "spawn_external_command" in q

# vvv Loops vvv
@pytest.mark.parametrize("source", [
    "x = 'a'\nfor i in range(3):\n    exec(x)\n    x = input()",
    "x = 'a'\nwhile True:\n    exec(x)\n    x = input()",
])
def test_loop_carried_taint_is_found(source: str):
    assert "dynamic_execution_external" in Queries(source)

def test_loop_records_each_call_site_once():
    calls: List[Tuple[str, int]] = Calls("for i in range(5):\n    exec(input())")
    assert calls == [("exec", 2)]

def test_nested_loops_terminate():
    src: str = "x = 'a'\nfor i in r:\n    for j in r:\n        while c:\n            exec(x)\n            x = input()"
    assert "dynamic_execution_external" in Queries(src)

# vvv Embedded code in strings vvv
def test_code_inside_exec_string_is_analysed():
    findings: List[Finding] = Findings('exec("a = input(); exec(a)")')
    assert any(f.severity == "critical" and "→exec" in f.call_name for f in findings)

def test_embedded_analysis_is_depth_bounded():
    src: str = "x = 1"
    for _ in range(12):
        src = f"exec({src!r})"
    findings: List[Finding] = Findings(src)  # must not recurse forever or raise
    assert all(f.call_name.count("→") < 12 for f in findings)

# vvv Chained calls vvv
@pytest.mark.parametrize("source, call", [
    ("import hashlib\nhashlib.sha1(b'k').hexdigest()",    "hashlib.sha1"),
    ("import os\nos.popen(input()).read()",               "os.popen"),
    ("import subprocess\nsubprocess.Popen(input(), shell=True).wait()", "subprocess.Popen"),
])
def test_capability_in_call_receiver_is_detected(source: str, call: str):
    assert call in {name for name, _ in Calls(source)}

# vvv Other capabilities vvv
def test_weak_hash_fires_on_constant_input():
    assert "weak_hash_used" in Queries("import hashlib\nhashlib.md5(b'x')")

def test_filesystem_queries():
    assert "filesystem_external_input" in Queries("open(input())")
    assert Findings("open('settings.ini')") == []
    assert {f.severity for f in Findings("def f(p):\n    return open(p)")} == {"low"}

def test_module_receiver_does_not_mask_dynamic_argument():
    assert "spawn_dynamic_command" in Queries("import os\nos.system(os.getcwd())")

def test_findings_are_deterministic_and_sorted():
    src: str = "import os\nexec(input())\nos.system(input())\nopen(input())"
    first, second = Findings(src), Findings(src)
    assert [(f.query_name, f.line) for f in first] == [(f.query_name, f.line) for f in second]
    assert [f.line for f in first] == sorted(f.line for f in first)

# vvv Path traversal: web sources, containment guards, early exits vvv
ROUTE = '''
    import os
    from flask import Flask, abort, send_file
    app = Flask(__name__)
    BASE = "/srv/files"

    @app.route("/get/<path:name>")
    def get(name):
        p = os.path.join(BASE, name)
        {guard}
        return send_file(p)
'''

def test_route_parameter_reaching_file_sink_is_external():
    assert "filesystem_external_input" in Queries(ROUTE.format(guard=""))

def test_parameter_of_plain_function_stays_dynamic():
    assert "filesystem_external_input" not in Queries("import os\ndef f(name):\n    open(os.path.join('/x', name))")

@pytest.mark.parametrize("guard", [
    "p = os.path.abspath(p)\n        if not p.startswith(BASE):\n            abort(403)",
    "if not is_safe_path(BASE, p):\n            abort(403)",
    "if not is_safe_path(BASE, p):\n            raise PermissionError(p)",
])
def test_containment_guard_with_early_exit_clears_the_path(guard: str):
    assert not Queries(ROUTE.format(guard=guard)) & {"filesystem_external_input", "filesystem_dynamic_path"}

def test_prefix_check_without_normalisation_is_not_a_guard():
    guard = "if not p.startswith(BASE):\n            abort(403)"
    assert "filesystem_external_input" in Queries(ROUTE.format(guard=guard))

def test_guard_without_exit_does_not_clear_the_path():
    guard = "if not is_safe_path(BASE, p):\n            print('unsafe')"
    assert "filesystem_external_input" in Queries(ROUTE.format(guard=guard))

def test_secure_filename_removes_external_origin():
    src = ROUTE.format(guard="").replace("os.path.join(BASE, name)", "os.path.join(BASE, secure_filename(name))")
    src = src.replace("from flask import", "from werkzeug.utils import secure_filename\n    from flask import")
    assert "filesystem_external_input" not in Queries(src)
