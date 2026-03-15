"""
engine/interpreter.py

Abstract interpreter — astroid node edition.

Walks an astroid Module node, propagates abstract values through the program,
detects capability invocations, and collects CapabilityRecords.

Because the SecurityRiskVisitor already parses files via astroid, this
interpreter works directly on astroid nodes — no double-parsing.

Recursive string analysis is applied when exec/eval/compile receive a string
literal argument. The string is re-parsed with astroid.builder.parse() and
run as a full sub-analysis. This catches:

    exec("a = input(); exec(a)")     →  critical, not just low
    exec("os.system(input())")       →  spawn + external origin

Design:
  Single forward pass per function scope.
  Control-flow join at if/try branches (join = set union per lattice).
  Loop widening: one pass + join with pre-loop state.
  Fixed-point guaranteed by monotone transfer functions + finite lattice.
  String recursion bounded by string_analyzer.MAX_DEPTH (default 5).
"""

# My stuff
from .loader          import SchemaBundle
from .state           import AbstractValue, CapabilityRecord, Environment, make_constant, make_external, make_unknown
from .transfer        import TransferExpr, TransferCallExpr, ApplyRefinement, ExtractCallName, TryConcatStrings, _COMPAREOP_TO_SCHEMA
from .string_analyzer import AnalyzeStringLiteral, StringAnalysisResult

# Python stuff
from astroid import nodes                             # type: ignore
from typing  import List, Optional


# vvv Main Stuff vvv
class Interpreter:
    """
    Abstract interpreter over astroid nodes.
    Call Analyze(module) to get all CapabilityRecords.
    Returned list includes synthetic records from recursive string analysis.
    """

    __slots__ = ("_schema", "_capabilities", "_string_analyses")

    def __init__(self, schema: SchemaBundle) -> None:
        self._schema:          SchemaBundle                         = schema
        self._capabilities:    List[CapabilityRecord]               = []
        self._string_analyses: List[Optional[StringAnalysisResult]] = []

    def Analyze(self, module: nodes.Module) -> List[CapabilityRecord]:
        """Analyze an astroid Module node. Returns all detected capability records."""
        self._capabilities    = []
        self._string_analyses = []
        env                   = Environment()
        self._SeedGlobals(env)
        self._ExecBody(module.body, env)
        return list(self._capabilities)

    def GetStringAnalyses(self) -> List[Optional[StringAnalysisResult]]:
        """Return string analysis results parallel to the capabilities list."""
        return list(self._string_analyses)

    # vvv Statement Execution vvv
    def _ExecBody(self, stmts: list, env: Environment) -> Environment:  # type: ignore
        for stmt in stmts:
            env = self._ExecStmt(stmt, env)
        return env

    def _ExecStmt(self, node: nodes.NodeNG, env: Environment) -> Environment:

        # ── x = expr ──────────────────────────────────────────────────────────
        if isinstance(node, nodes.Assign):
            val = self._EvalAndDetect(node.value, env)
            for target in node.targets:
                env = self._ExecAssign(target, val, env)

        # ── x: T = expr ───────────────────────────────────────────────────────
        elif isinstance(node, nodes.AnnAssign):
            if node.value:
                val = self._EvalAndDetect(node.value, env)
                env = self._ExecAssign(node.target, val, env)

        # ── x += expr ─────────────────────────────────────────────────────────
        elif isinstance(node, nodes.AugAssign):
            current = self._ReadTarget(node.target, env)
            new_val = self._EvalAndDetect(node.value, env)
            env     = self._ExecAssign(node.target, current.join(new_val), env)

        # ── expr;  (standalone call) ───────────────────────────────────────────
        elif isinstance(node, nodes.Expr):
            self._EvalAndDetect(node.value, env)

        # ── if / else ─────────────────────────────────────────────────────────
        elif isinstance(node, nodes.If):
            env = self._ExecIf(node, env)

        # ── for ───────────────────────────────────────────────────────────────
        elif isinstance(node, nodes.For):
            env = self._ExecFor(node, env)

        # ── while ─────────────────────────────────────────────────────────────
        elif isinstance(node, nodes.While):
            env = self._ExecWhile(node, env)

        # ── try / except ──────────────────────────────────────────────────────
        elif isinstance(node, nodes.Try):
            env = self._ExecTry(node, env)

        # ── with ──────────────────────────────────────────────────────────────
        elif isinstance(node, nodes.With):
            # astroid With.items: list of (context_expr_node, optional_vars_node | None)
            for context_expr, as_name in node.items:
                cm_val = self._EvalAndDetect(context_expr, env)
                if as_name is not None:
                    env = self._ExecAssign(as_name, cm_val, env)
            env = self._ExecBody(node.body, env)

        # ── def / async def ───────────────────────────────────────────────────
        elif isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            env = self._ExecFuncDef(node, env)

        # ── class ─────────────────────────────────────────────────────────────
        elif isinstance(node, nodes.ClassDef):
            env = self._ExecClassDef(node, env)

        # ── return ────────────────────────────────────────────────────────────
        elif isinstance(node, nodes.Return):
            if node.value:
                self._EvalAndDetect(node.value, env)

        # ── import / from import ───────────────────────────────────────────────
        elif isinstance(node, nodes.Import):
            for name, asname in node.names:
                env.set(asname or name, make_constant("module", node.lineno or 0))

        elif isinstance(node, nodes.ImportFrom):
            for name, asname in node.names:
                env.set(asname or name, make_constant("module", node.lineno or 0))

        return env

    # vvv Core: Evaluate + Detect vvv
    def _EvalAndDetect(self, node: nodes.NodeNG, env: Environment) -> AbstractValue:
        """
        Evaluate an astroid expression node AND detect any capabilities it invokes.

        For capability-producing calls:
          1. Record the CapabilityRecord.
          2. If any argument is a string literal, parse it with astroid and run
             a recursive sub-analysis, injecting inner capabilities as synthetic
             records so the query system sees them.
        """
        line = node.lineno or 0

        if isinstance(node, nodes.Call):
            # Evaluate arguments first (also detects nested call capabilities)
            arg_vals: List[AbstractValue] = [self._EvalAndDetect(a, env) for a in node.args]
            for kw in node.keywords:
                if kw.value:
                    arg_vals.append(self._EvalAndDetect(kw.value, env))

            func_name = ExtractCallName(node.func)
            spec      = self._schema.functions.lookup(func_name)

            if spec.produces_capability:
                record = CapabilityRecord(
                    capability_used = spec.produces_capability,
                    call_name       = func_name,
                    argument_state  = list(arg_vals),
                    line            = line,
                )
                self._capabilities.append(record)

                string_analysis = self._AnalyzeStringArgs(node.args, func_name)
                self._string_analyses.append(string_analysis)

                if string_analysis is not None:
                    self._InjectStringCapabilities(string_analysis, line, func_name)

            return TransferCallExpr(node, env, self._schema)

        # Non-call: evaluate via transfer function, recurse into sub-expressions
        result = TransferExpr(node, env, self._schema)
        for child in node.get_children():
            if isinstance(child, nodes.NodeNG) and not isinstance(node, nodes.Call):
                self._EvalAndDetect(child, env)
        return result

    def _AnalyzeStringArgs(
        self,
        args:      list,  # type: ignore
        func_name: str,
    ) -> Optional[StringAnalysisResult]:
        """Check if any argument is a string literal or concatenation that parses as Python."""
        for arg in args:

            # Direct string constant: exec("code here")
            if isinstance(arg, nodes.Const) and isinstance(arg.value, str):
                result = AnalyzeStringLiteral(
                    arg.value, self._schema, depth=0, outer_call_name=func_name
                )
                if result is not None:
                    return result

            # String concatenation: exec("part1" + "part2")
            elif isinstance(arg, nodes.BinOp) and arg.op == "+":
                combined = TryConcatStrings(arg)
                if combined is not None:
                    result = AnalyzeStringLiteral(
                        combined, self._schema, depth=0, outer_call_name=func_name
                    )
                    if result is not None:
                        return result

        return None

    def _InjectStringCapabilities(
        self,
        string_result: StringAnalysisResult,
        outer_line:    int,
        outer_func:    str,
    ) -> None:
        """
        Inject capabilities found inside a string literal as synthetic CapabilityRecords
        so the query system evaluates them at the outer call site.

        Arguments are tagged with embedded_depth_N and "embedded_code" origins so
        findings clearly show nesting context in their output.
        """
        depth_tag = f"embedded_depth_{string_result.depth + 1}"

        for inner_cap in string_result.capabilities:
            marked_args = [
                AbstractValue(
                    type_set     = av.type_set,
                    property_set = av.property_set,
                    origin_set   = av.origin_set | frozenset({depth_tag, "embedded_code"}),
                    source_line  = av.source_line,
                )
                for av in inner_cap.argument_state
            ]
            self._capabilities.append(CapabilityRecord(
                capability_used = inner_cap.capability_used,
                call_name       = f"{outer_func}(→{inner_cap.call_name})",
                argument_state  = marked_args,
                line            = outer_line,
            ))
            self._string_analyses.append(None)

        for nested in string_result.nested:
            self._InjectStringCapabilities(nested, outer_line, outer_func)

    # vvv Control Flow vvv
    def _ExecIf(self, node: nodes.If, env: Environment) -> Environment:
        then_env = self._ApplyTestRefinements(node.test, env.copy(), negate=False)
        else_env = self._ApplyTestRefinements(node.test, env.copy(), negate=True)
        then_env = self._ExecBody(node.body,   then_env)
        else_env = self._ExecBody(node.orelse, else_env)
        return then_env.join(else_env)

    def _ApplyTestRefinements(
        self,
        test:   nodes.NodeNG,
        env:    Environment,
        negate: bool,
    ) -> Environment:
        # astroid Compare: .left and .ops is list of (op_string, comparator_node)
        if isinstance(test, nodes.Compare) and not negate:
            for op_str, comparator in test.ops:
                schema_op = _COMPAREOP_TO_SCHEMA.get(op_str)
                if not schema_op:
                    continue
                op_def = self._schema.operators.get(schema_op)
                if not op_def or not op_def.refinement:
                    continue
                if isinstance(test.left, nodes.Name):
                    env = ApplyRefinement(op_def.refinement, test.left.name, env, self._schema, comparator)

        if isinstance(test, nodes.Call) and not negate:
            fname = ExtractCallName(test.func)
            if fname == "isinstance" and len(test.args) >= 1:
                if isinstance(test.args[0], nodes.Name):
                    env = ApplyRefinement("isinstance", test.args[0].name, env, self._schema)

        # astroid BoolOp.op is a string "and" / "or"
        if isinstance(test, nodes.BoolOp) and test.op == "and" and not negate:
            for val in test.values:
                env = self._ApplyTestRefinements(val, env, negate=False)

        return env

    def _ExecFor(self, node: nodes.For, env: Environment) -> Environment:
        iter_val = self._EvalAndDetect(node.iter, env)
        elt_val  = iter_val.with_props("DYNAMIC")
        env_loop = self._ExecAssign(node.target, elt_val, env.copy())
        env_loop = self._ExecBody(node.body, env_loop)
        return env.join(env_loop)

    def _ExecWhile(self, node: nodes.While, env: Environment) -> Environment:
        env_loop = self._ExecBody(node.body, env.copy())
        return env.join(env_loop)

    def _ExecTry(self, node: nodes.Try, env: Environment) -> Environment:
        try_env     = self._ExecBody(node.body, env.copy())
        branch_envs = [try_env]

        for handler in node.handlers:
            h_env = env.copy()
            # astroid ExceptHandler.name is AssignName node or None
            if handler.name:
                exc_name = handler.name.name if isinstance(handler.name, nodes.AssignName) else str(handler.name)
                h_env.set(exc_name, make_unknown(handler.lineno or 0))
            branch_envs.append(self._ExecBody(handler.body, h_env))

        if node.orelse:    branch_envs.append(self._ExecBody(node.orelse,    env.copy()))
        if node.finalbody: branch_envs.append(self._ExecBody(node.finalbody, env.copy()))

        result = branch_envs[0]
        for e in branch_envs[1:]:
            result = result.join(e)
        return result

    def _ExecFuncDef(
        self,
        node:      nodes.FunctionDef | nodes.AsyncFunctionDef,
        outer_env: Environment,
    ) -> Environment:
        inner = outer_env.copy()
        line  = node.lineno or 0

        # astroid Arguments: .args, .posonlyargs, .kwonlyargs are lists of AssignName
        all_args = (
            (node.args.args         or []) +
            (node.args.posonlyargs  or []) +
            (node.args.kwonlyargs   or [])
        )
        for arg in all_args:
            inner.set(arg.name, make_unknown(line))

        # vararg / kwarg are plain strings in astroid
        if node.args.vararg: inner.set(node.args.vararg, make_unknown(line))
        if node.args.kwarg:  inner.set(node.args.kwarg,  make_unknown(line))

        self._ExecBody(node.body, inner)
        return outer_env

    def _ExecClassDef(self, node: nodes.ClassDef, env: Environment) -> Environment:
        self._ExecBody(node.body, env.copy())
        env.set(node.name, AbstractValue(
            type_set     = frozenset({"callable"}),
            property_set = frozenset({"CONSTANT"}),
            source_line  = node.lineno or 0,
        ))
        return env

    # vvv Helpers vvv
    def _ExecAssign(
        self,
        target: nodes.NodeNG,
        val:    AbstractValue,
        env:    Environment,
    ) -> Environment:
        # astroid uses AssignName (not Name) for assignment targets
        if isinstance(target, nodes.AssignName):
            env.set(target.name, val)
        elif isinstance(target, (nodes.Tuple, nodes.List)):
            spread = val.with_props("DYNAMIC")
            for elt in target.elts:
                env = self._ExecAssign(elt, spread, env)
        return env

    def _ReadTarget(self, target: nodes.NodeNG, env: Environment) -> AbstractValue:
        if isinstance(target, nodes.AssignName):
            return env.get(target.name)
        return make_unknown()

    def _SeedGlobals(self, env: Environment) -> None:
        env.set("sys",     make_constant("module"))
        env.set("os",      make_constant("module"))
        env.set("request", make_external("object"))