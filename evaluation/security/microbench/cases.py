"""
Vulnerable/safe twin micro-benchmark for Python SAST tools.

Each case is a pair of small, self-contained programs that differ only in
whether untrusted data can reach a dangerous sink. Labels are true by
construction: the `vuln` program is exploitable under the stated threat
model, and the `safe` program is not.

Fields:
  id    : unique, used as file name stem
  cwe   : 78 (OS command), 95 (code injection), 22 (path traversal), 327 (weak hash)
  tags  : features exercised, used to slice results
          source : cli (input/argv/environ) | web (Flask request) | none
          other  : alias, sanitizer, allowlist, loop, interproc, embedded, encoded,
                   list_args, shell_true, constant, refinement, usedforsecurity, method
  vuln / safe : program text

Generate files with:  python build.py
"""

from textwrap import dedent

CASES = []


def case(id, cwe, tags, vuln, safe):
    CASES.append({"id": id, "cwe": cwe, "tags": tags, "vuln": dedent(vuln).lstrip(), "safe": dedent(safe).lstrip()})


# ---------------------------------------------------------------- CWE-78 OS command injection
case("cmd_os_system_fstring", 78, ["cli"], """
    import os
    host = input("host: ")
    os.system(f"ping -c 1 {host}")
""", """
    import os
    import shlex
    host = input("host: ")
    os.system(f"ping -c 1 {shlex.quote(host)}")
""")

case("cmd_os_system_concat", 78, ["cli", "sanitizer"], """
    import os
    import sys
    os.system("ls " + sys.argv[1])
""", """
    import os
    import sys
    import shlex
    os.system("ls " + shlex.quote(sys.argv[1]))
""")

case("cmd_subprocess_shell_true", 78, ["cli", "shell_true"], """
    import subprocess
    name = input()
    subprocess.run("grep " + name + " log.txt", shell=True)
""", """
    import subprocess
    name = input()
    subprocess.run(["grep", name, "log.txt"])
""")

case("cmd_subprocess_list_args", 78, ["cli", "list_args"], """
    import subprocess
    script = input()
    subprocess.run(["sh", "-c", script])
""", """
    import subprocess
    pattern = input()
    subprocess.run(["grep", "--", pattern, "log.txt"])
""")

case("cmd_popen_shell", 78, ["cli", "shell_true"], """
    import subprocess
    import os
    target = os.environ["TARGET"]
    subprocess.Popen("tar czf backup.tgz " + target, shell=True)
""", """
    import subprocess
    import os
    target = os.environ["TARGET"]
    subprocess.Popen(["tar", "czf", "backup.tgz", target])
""")

case("cmd_os_popen", 78, ["cli"], """
    import os
    user = input()
    print(os.popen("id " + user).read())
""", """
    import os
    print(os.popen("id").read())
""")

case("cmd_alias_module", 78, ["cli", "alias"], """
    import subprocess as sp
    cmd = input()
    sp.call(cmd, shell=True)
""", """
    import subprocess as sp
    cmd = input()
    sp.call(["echo", cmd])
""")

case("cmd_from_import", 78, ["cli", "alias"], """
    from os import system
    system("rm -rf /tmp/" + input())
""", """
    from os import system
    import shlex
    system("rm -rf /tmp/" + shlex.quote(input()))
""")

case("cmd_allowlist", 78, ["cli", "allowlist"], """
    import os
    tool = input()
    os.system(tool + " --version")
""", """
    import os
    tool = input()
    if tool in {"git", "python3", "gcc"}:
        os.system(tool + " --version")
""")

case("cmd_equality_check", 78, ["cli", "refinement"], """
    import os
    mode = input()
    os.system("make " + mode)
""", """
    import os
    mode = input()
    if mode == "release":
        os.system("make " + mode)
""")

case("cmd_int_cast", 78, ["cli", "sanitizer"], """
    import os
    pid = input()
    os.system("kill -9 " + pid)
""", """
    import os
    pid = int(input())
    os.system("kill -9 " + str(pid))
""")

case("cmd_loop_carried", 78, ["cli", "loop"], """
    import os
    cmd = "date"
    for _ in range(2):
        os.system(cmd)
        cmd = input()
""", """
    import os
    cmd = "date"
    for _ in range(2):
        os.system(cmd)
        print(input())
""")

case("cmd_interproc", 78, ["cli", "interproc"], """
    import os

    def run(c):
        os.system(c)

    run(input())
""", """
    import os

    def run(c):
        os.system(c)

    run("uptime")
""")

case("cmd_flask", 78, ["web"], """
    import os
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/ping")
    def ping():
        host = request.args.get("host")
        os.system("ping -c 1 " + host)
        return "ok"
""", """
    import subprocess
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/ping")
    def ping():
        host = request.args.get("host")
        subprocess.run(["ping", "-c", "1", host])
        return "ok"
""")

case("cmd_flask_shell", 78, ["web", "shell_true"], """
    import subprocess
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/log")
    def log():
        name = request.args["name"]
        out = subprocess.check_output("cat logs/" + name, shell=True)
        return out
""", """
    import subprocess
    import shlex
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/log")
    def log():
        name = request.args["name"]
        out = subprocess.check_output("cat logs/" + shlex.quote(name), shell=True)
        return out
""")

case("cmd_constant_only", 78, ["constant"], """
    import os
    import sys
    os.system("echo " + " ".join(sys.argv[1:]))
""", """
    import os
    os.system("echo hello")
""")

case("cmd_variable_constant", 78, ["constant"], """
    import os
    flags = input()
    cmd = "ls " + flags
    os.system(cmd)
""", """
    import os
    flags = "-la"
    cmd = "ls " + flags
    os.system(cmd)
""")

case("cmd_shlex_join", 78, ["cli", "sanitizer"], """
    import os
    import sys
    os.system("convert " + " ".join(sys.argv[1:]))
""", """
    import os
    import sys
    import shlex
    os.system("convert " + shlex.join(sys.argv[1:]))
""")

case("cmd_method_receiver", 78, ["cli", "method"], """
    import subprocess
    args = input().split()
    subprocess.run(" ".join(args), shell=True)
""", """
    import subprocess
    args = input().split()
    subprocess.run(["echo", *args])
""")

case("cmd_env_var", 78, ["cli"], """
    import os
    editor = os.environ.get("EDITOR")
    os.system(editor + " notes.txt")
""", """
    import os
    os.system("vi notes.txt")
""")

# ---------------------------------------------------------------- CWE-95 code injection
case("code_eval_input", 95, ["cli"], """
    expr = input()
    print(eval(expr))
""", """
    import ast
    expr = input()
    print(ast.literal_eval(expr))
""")

case("code_exec_input", 95, ["cli"], """
    code = input()
    exec(code)
""", """
    code = input()
    print(code)
""")

case("code_eval_argv", 95, ["cli"], """
    import sys
    value = eval(sys.argv[1])
    print(value)
""", """
    import sys
    value = float(sys.argv[1])
    print(value)
""")

case("code_compile_exec", 95, ["cli"], """
    src = input()
    obj = compile(src, "<user>", "exec")
    exec(obj)
""", """
    src = "x = 1 + 1"
    obj = compile(src, "<const>", "exec")
    exec(obj)
""")

case("code_eval_constant", 95, ["constant"], """
    import os
    print(eval(os.environ["FORMULA"]))
""", """
    print(eval("2 ** 10"))
""")

case("code_exec_fstring", 95, ["cli"], """
    name = input()
    exec(f"result = {name}")
""", """
    name = input()
    result = name
    print(result)
""")

case("code_eval_allowlist", 95, ["cli", "allowlist"], """
    op = input()
    print(eval("3 " + op + " 4"))
""", """
    op = input()
    if op in {"+", "-", "*"}:
        print(eval("3 " + op + " 4"))
""")

case("code_embedded_string", 95, ["embedded"], """
    exec("a = input(); exec(a)")
""", """
    exec("a = 1; print(a)")
""")

case("code_embedded_eval", 95, ["embedded"], """
    exec("import os; os.system(input())")
""", """
    exec("import os; os.system('date')")
""")

case("code_embedded_nested", 95, ["embedded"], """
    exec("exec(\\"eval(input())\\")")
""", """
    exec("exec(\\"print(1)\\")")
""")

case("code_base64_exec", 95, ["encoded", "cli"], """
    import base64
    payload = input()
    exec(base64.b64decode(payload))
""", """
    import base64
    payload = input()
    print(base64.b64decode(payload))
""")

case("code_alias_builtins", 95, ["cli", "alias"], """
    from builtins import eval as evaluate
    print(evaluate(input()))
""", """
    from builtins import eval as evaluate
    print(evaluate("1 + 1"))
""")

case("code_loop_carried", 95, ["cli", "loop"], """
    stmt = "pass"
    while True:
        exec(stmt)
        stmt = input()
""", """
    stmt = "pass"
    while True:
        exec(stmt)
        print(input())
""")

case("code_interproc", 95, ["cli", "interproc"], """
    def calc(e):
        return eval(e)

    print(calc(input()))
""", """
    def calc(e):
        return eval(e)

    print(calc("6 * 7"))
""")

case("code_flask_eval", 95, ["web"], """
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/calc")
    def calc():
        return str(eval(request.args.get("expr")))
""", """
    import ast
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/calc")
    def calc():
        return str(ast.literal_eval(request.args.get("expr")))
""")

case("code_flask_exec", 95, ["web"], """
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/run", methods=["POST"])
    def run():
        exec(request.form["code"])
        return "done"
""", """
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/run", methods=["POST"])
    def run():
        print(request.form["code"])
        return "done"
""")

case("code_int_sanitized", 95, ["cli", "sanitizer"], """
    n = input()
    print(eval("2 ** " + n))
""", """
    n = int(input())
    print(eval("2 ** " + str(n)))
""")

case("code_equality", 95, ["cli", "refinement"], """
    name = input()
    exec("import " + name)
""", """
    name = input()
    if name == "math":
        exec("import " + name)
""")

case("code_file_contents", 95, ["cli"], """
    import sys
    with open(sys.argv[1]) as f:
        exec(f.read())
""", """
    import sys
    with open(sys.argv[1]) as f:
        print(f.read())
""")

case("code_concat_constants", 95, ["constant"], """
    import sys
    exec("print(" + sys.argv[1] + ")")
""", """
    exec("print(" + "'hello'" + ")")
""")

# ---------------------------------------------------------------- CWE-22 path traversal
case("path_open_input", 22, ["cli"], """
    name = input()
    print(open(name).read())
""", """
    import os
    name = input()
    print(open(os.path.join("/srv/data", os.path.basename(name))).read())
""")

case("path_open_join", 22, ["cli"], """
    import os
    name = input()
    with open(os.path.join("/srv/data", name)) as f:
        print(f.read())
""", """
    import os
    name = input()
    with open(os.path.join("/srv/data", os.path.basename(name))) as f:
        print(f.read())
""")

case("path_open_write", 22, ["cli"], """
    import sys
    with open(sys.argv[1], "w") as f:
        f.write("data")
""", """
    with open("output.txt", "w") as f:
        f.write("data")
""")

case("path_resolve_check", 22, ["cli", "sanitizer"], """
    from pathlib import Path
    base = Path("/srv/data")
    name = input()
    print(open(base / name).read())
""", """
    from pathlib import Path
    base = Path("/srv/data").resolve()
    name = input()
    target = (base / name).resolve()
    if target.is_relative_to(base):
        print(open(target).read())
""")

case("path_allowlist", 22, ["cli", "allowlist"], """
    name = input()
    print(open("reports/" + name).read())
""", """
    name = input()
    if name in {"q1.txt", "q2.txt"}:
        print(open("reports/" + name).read())
""")

case("path_flask", 22, ["web"], """
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/file")
    def file():
        return open("static/" + request.args["name"]).read()
""", """
    import os
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/file")
    def file():
        return open("static/" + os.path.basename(request.args["name"])).read()
""")

case("path_constant", 22, ["constant"], """
    import os
    print(open(os.environ["CONFIG_PATH"]).read())
""", """
    print(open("/etc/app/config.ini").read())
""")

case("path_interproc", 22, ["cli", "interproc"], """
    def load(p):
        return open(p).read()

    print(load(input()))
""", """
    def load(p):
        return open(p).read()

    print(load("settings.ini"))
""")

# ---------------------------------------------------------------- CWE-327/328 weak hash
case("hash_md5_password", 327, ["cli"], """
    import hashlib
    password = input()
    print(hashlib.md5(password.encode()).hexdigest())
""", """
    import hashlib
    password = input()
    print(hashlib.sha256(password.encode()).hexdigest())
""")

case("hash_sha1_token", 327, ["none"], """
    import hashlib
    token = hashlib.sha1(b"secret-key").hexdigest()
""", """
    import hashlib
    token = hashlib.sha512(b"secret-key").hexdigest()
""")

case("hash_from_import", 327, ["alias"], """
    from hashlib import md5
    digest = md5(b"data").hexdigest()
""", """
    from hashlib import sha256
    digest = sha256(b"data").hexdigest()
""")

case("hash_new_md5", 327, ["method"], """
    import hashlib
    h = hashlib.new("md5", b"data")
""", """
    import hashlib
    h = hashlib.new("sha256", b"data")
""")

case("hash_usedforsecurity", 327, ["usedforsecurity"], """
    import hashlib
    session_signature = hashlib.md5(b"session-secret" + b"user-42").hexdigest()
""", """
    import hashlib
    key = hashlib.md5(b"cache-key", usedforsecurity=False).hexdigest()
""")

case("hash_alias_module", 327, ["alias"], """
    import hashlib as hl
    sig = hl.sha1(b"msg").hexdigest()
""", """
    import hashlib as hl
    sig = hl.sha3_256(b"msg").hexdigest()
""")

case("hash_web_password", 327, ["web"], """
    import hashlib
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/register", methods=["POST"])
    def register():
        pw = request.form["password"]
        return hashlib.md5(pw.encode()).hexdigest()
""", """
    import hashlib
    import os
    from flask import Flask, request
    app = Flask(__name__)

    @app.route("/register", methods=["POST"])
    def register():
        pw = request.form["password"]
        salt = os.urandom(16)
        return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 600_000).hex()
""")

case("hash_in_function", 327, ["none"], """
    import hashlib

    def checksum(data):
        return hashlib.md5(data).hexdigest()
""", """
    import hashlib

    def checksum(data):
        return hashlib.blake2b(data).hexdigest()
""")
