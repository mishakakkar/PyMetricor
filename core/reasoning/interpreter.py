'''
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
  Loops: iterate the body (without recording) until the entry state stops
  changing, then one recording pass. Terminates because transfer functions
  are monotone over a finite lattice; MAX_LOOP_ITERS is a safety bound.
  Import aliases (import x as y, from m import f) are resolved before schema lookup.
  String recursion bounded by string_analyzer.MAX_DEPTH (default 5).
'''

# My stuff
from .loader          import SchemaBundle
from .state           import AbstractValue, CapabilityRecord, Environment, make_constant, make_external, make_unknown
from .transfer        import TransferExpr, TransferCallExpr, ApplyRefinement, ExtractCallName, ResolveCallName, TryConcatStrings, COMPAREOP_TO_SCHEMA
from .string_analyzer import AnalyzeStringLiteral, StringAnalysisResult

# Python stuff
from astroid import nodes  # type: ignore
from typing  import Callable, List, Optional
import fnmatch

# vvv Constants vvv
MAX_LOOP_ITERS: int = 10

# vvv Main Stuff vvv
class Interpreter:
    '''
    Abstract interpreter over astroid nodes.
    Call Analyze(module) to get all CapabilityRecords.
    Returned list includes synthetic records from recursive string analysis.
    '''

    __slots__ = ("_schema", "_capabilities", "_string_analyses", "_recording")

    def __init__(self, schema: SchemaBundle) -> None:
        self._schema:          SchemaBundle                         = schema
        self._capabilities:    List[CapabilityRecord]               = []
        self._string_analyses: List[Optional[StringAnalysisResult]] = []
        self._recording:       bool                                 = True

    def Analyze(self, module: nodes.Module) -> List[CapabilityRecord]:
        '''Analyze an astroid Module node. Returns all detected capability records.'''
        self._capabilities    = []
        self._string_analyses = []
        self._recording       = True
        env: Environment      = Environment()

        self._SeedGlobals(env)
        self._ExecBody(module.body, env)

        return list(self._capabilities)

    def GetStringAnalyses(self) -> List[Optional[StringAnalysisResult]]:
        '''Return string analysis results parallel to the capabilities list.'''
        return list(self._string_analyses)

    # vvv Statement Execution vvv
    def _ExecBody(self, stmts: List[nodes.NodeNG], env: Environment) -> Environment:  # type: ignore
        for stmt in stmts:
            env = self._ExecStmt(stmt, env)

        return env

    def _ExecStmt(self, node: nodes.NodeNG, env: Environment) -> Environment:
        # x = expr
        if isinstance(node, nodes.Assign):
            val: AbstractValue = self._EvalAndDetect(node.value, env)
            for target in node.targets:
                env = self._ExecAssign(target, val, env)

        # x: T = expr
        elif isinstance(node, nodes.AnnAssign):
            if node.value:
                val = self._EvalAndDetect(node.value, env)
                env = self._ExecAssign(node.target, val, env)

        # x += expr
        elif isinstance(node, nodes.AugAssign):
            current: AbstractValue = self._ReadTarget(node.target, env)
            new_val: AbstractValue = self._EvalAndDetect(node.value, env)
            env                    = self._ExecAssign(node.target, current.join(new_val), env)

        # expr;  (standalone call)
        elif isinstance(node, nodes.Expr):
            self._EvalAndDetect(node.value, env)

        # if / else
        elif isinstance(node, nodes.If):
            env = self._ExecIf(node, env)

        # for
        elif isinstance(node, nodes.For):
            env = self._ExecFor(node, env)

        # while
        elif isinstance(node, nodes.While):
            env = self._ExecWhile(node, env)

        # try / except
        elif isinstance(node, nodes.Try):
            env = self._ExecTry(node, env)

        # with
        elif isinstance(node, nodes.With):
            # astroid With.items: list of (context_expr_node, optional_vars_node | None)
            for context_expr, as_name in node.items:
                cm_val: AbstractValue = self._EvalAndDetect(context_expr, env)
                if as_name is not None:
                    env = self._ExecAssign(as_name, cm_val, env)
            env = self._ExecBody(node.body, env)

        # def / async def
        elif isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            env = self._ExecFuncDef(node, env)

        # class
        elif isinstance(node, nodes.ClassDef):
            env = self._ExecClassDef(node, env)

        # return
        elif isinstance(node, nodes.Return):
            if node.value:
                self._EvalAndDetect(node.value, env)

        # import / from import
        elif isinstance(node, nodes.Import):
            for name, asname in node.names:
                local: str = asname or name.split(".")[0]
                env.set(local, make_constant("module", node.lineno or 0))
                if asname:
                    env.aliases[asname] = name
                else:
                    env.aliases.pop(local, None)

        elif isinstance(node, nodes.ImportFrom):
            for name, asname in node.names:
                if name == "*":
                    continue
                local = asname or name
                env.set(local, make_constant("module", node.lineno or 0))
                # Relative imports (from . import x) name project code, never the stdlib sinks
                if node.level:
                    env.aliases.pop(local, None)
                else:
                    env.aliases[local] = f"{node.modname}.{name}"

        return env

    # vvv Core: Evaluate + Detect vvv
    def _EvalAndDetect(self, node: nodes.NodeNG, env: Environment) -> AbstractValue:
        '''
        Evaluate an astroid expression node AND detect any capabilities it invokes.

        For capability-producing calls:
          1. Record the CapabilityRecord.
          2. If any argument is a string literal, parse it with astroid and run
             a recursive sub-analysis, injecting inner capabilities as synthetic
             records so the query system sees them.
        '''
        line: int = node.lineno or 0

        if isinstance(node, nodes.Call):
            # Chained calls: in hashlib.md5(x).hexdigest() or os.popen(c).read() the
            # capability-producing call is the receiver, so detect inside it too
            if isinstance(node.func, nodes.Attribute):
                self._EvalAndDetect(node.func.expr, env)

            # Evaluate arguments first (also detects nested call capabilities)
            arg_vals: List[AbstractValue] = [self._EvalAndDetect(a, env) for a in node.args]
            for kw in node.keywords:
                if kw.value:
                    arg_vals.append(self._EvalAndDetect(kw.value, env))

            func_name: str = ResolveCallName(node.func, env)
            spec            = self._schema.functions.lookup(func_name)

            if spec.produces_capability and self._recording:
                record: CapabilityRecord = CapabilityRecord(
                    capability_used = spec.produces_capability,
                    call_name       = func_name,
                    argument_state  = list(arg_vals),
                    line            = line,
                )
                self._capabilities.append(record)

                string_analysis: Optional[StringAnalysisResult] = self._AnalyzeStringArgs(node.args, func_name)
                self._string_analyses.append(string_analysis)

                if string_analysis is not None:
                    self._InjectStringCapabilities(string_analysis, line, func_name)

            return TransferCallExpr(node, env, self._schema)

        # Non-call: evaluate via transfer function, recurse into sub-expressions
        result: AbstractValue = TransferExpr(node, env, self._schema)
        for child in node.get_children():
            if not isinstance(node, nodes.Call):
                self._EvalAndDetect(child, env)

        return result

    def _AnalyzeStringArgs(self, args: List[nodes.NodeNG], func_name: str) -> Optional[StringAnalysisResult]:
        '''Check if any argument is a string literal or concatenation that parses as Python.'''
        for arg in args:
            # Direct string constant: exec("code here")
            if isinstance(arg, nodes.Const) and isinstance(arg.value, str):
                result: Optional[StringAnalysisResult] = AnalyzeStringLiteral(
                    arg.value, self._schema, depth=0, outer_call_name=func_name
                )
                if result is not None:
                    return result

            # String concatenation: exec("part1" + "part2")
            elif isinstance(arg, nodes.BinOp) and arg.op == "+":
                combined: Optional[str] = TryConcatStrings(arg)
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
        '''
        Inject capabilities found inside a string literal as synthetic CapabilityRecords
        so the query system evaluates them at the outer call site.

        Arguments are tagged with embedded_depth_N and "embedded_code" origins so
        findings clearly show nesting context in their output.
        '''
        depth_tag: str = f"embedded_depth_{string_result.depth + 1}"

        for inner_cap in string_result.capabilities:
            marked_args: List[AbstractValue] = [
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
        then_env: Environment = self._ApplyTestRefinements(node.test, env.copy(), negate=False)
        else_env: Environment = self._ApplyTestRefinements(node.test, env.copy(), negate=True)
        then_env              = self._ExecBody(node.body,   then_env)
        else_env              = self._ExecBody(node.orelse, else_env)
        # A branch that always leaves (raise, return, abort()) does not reach the code
        # after the if, so `if not safe(p): abort(403)` leaves only the guarded state.
        then_exits: bool = self._Exits(node.body, env)
        else_exits: bool = bool(node.orelse) and self._Exits(node.orelse, env)
        if then_exits and not else_exits:
            return else_env
        if else_exits and not then_exits:
            return then_env
        return then_env.join(else_env)

    def _Exits(self, stmts: List[nodes.NodeNG], env: Environment) -> bool:
        if not stmts:
            return False
        last: nodes.NodeNG = stmts[-1]
        if isinstance(last, (nodes.Raise, nodes.Return, nodes.Break, nodes.Continue)):
            return True
        if isinstance(last, nodes.Expr) and isinstance(last.value, nodes.Call):
            name: str = ResolveCallName(last.value.func, env)
            terms     = self._schema.control.terminators
            return name in terms or name.rsplit(".", 1)[-1] in terms
        if isinstance(last, nodes.If):
            return self._Exits(last.body, env) and self._Exits(last.orelse, env)
        return False

    def _ApplyGuard(self, call: nodes.Call, env: Environment) -> Environment:
        '''If call is a schema guard (e.g. is_safe_path(base, p)), refine its Name arguments.'''
        name: str  = ResolveCallName(call.func, env)
        short: str = name.rsplit(".", 1)[-1]
        for guard in self._schema.guards:
            if any(fnmatch.fnmatchcase(name, pat) or fnmatch.fnmatchcase(short, pat) for pat in guard.patterns):
                lat = self._schema.lattice
                if guard.receiver:
                    recv = call.func.expr if isinstance(call.func, nodes.Attribute) else None
                    targets = [recv] if isinstance(recv, nodes.Name) else []
                else:
                    targets = [arg for arg in call.args if isinstance(arg, nodes.Name)]
                for arg in targets:
                    if guard.requires and not all(r in env.get(arg.name).property_set for r in guard.requires):
                        continue
                    cur: AbstractValue = env.get(arg.name)
                    props              = cur.property_set
                    for prop in guard.effect.remove: props = lat.remove(props, prop)
                    for prop in guard.effect.add:    props = lat.add(props, prop)
                    env.set(arg.name, AbstractValue(type_set=cur.type_set, property_set=props,
                                                    origin_set=cur.origin_set, source_line=cur.source_line))
                break
        return env

    def _ApplyTestRefinements(self, test: nodes.NodeNG, env: Environment, negate: bool) -> Environment:
        # astroid Compare: .left and .ops is list of (op_string, comparator_node)
        if isinstance(test, nodes.Compare) and not negate:
            for op_str, comparator in test.ops:
                schema_op: Optional[str] = COMPAREOP_TO_SCHEMA.get(op_str)
                if not schema_op:
                    continue
                op_def = self._schema.operators.get(schema_op)
                if not op_def or not op_def.refinement:
                    continue
                if isinstance(test.left, nodes.Name):
                    env = ApplyRefinement(op_def.refinement, test.left.name, env, self._schema, comparator)

        if isinstance(test, nodes.Call) and not negate:
            env = self._ApplyGuard(test, env)

        # `if not guard(p): ...` -- the else branch (and code after an exiting body) has the guard holding
        if (isinstance(test, nodes.UnaryOp) and test.op == "not" and negate
                and isinstance(test.operand, nodes.Call)):
            env = self._ApplyGuard(test.operand, env)

        if isinstance(test, nodes.Call) and not negate:
            fname: str = ExtractCallName(test.func)
            if fname == "isinstance" and len(test.args) >= 1:
                if isinstance(test.args[0], nodes.Name):
                    env = ApplyRefinement("isinstance", test.args[0].name, env, self._schema)

        # astroid BoolOp.op is a string "and" / "or"
        if isinstance(test, nodes.BoolOp) and test.op == "and" and not negate:
            for val in test.values:
                env = self._ApplyTestRefinements(val, env, negate=False)

        return env

    def _ExecFor(self, node: nodes.For, env: Environment) -> Environment:
        iter_val: AbstractValue = self._EvalAndDetect(node.iter, env)
        elt_val: AbstractValue  = iter_val.with_props("DYNAMIC")

        def body(e: Environment) -> Environment:
            return self._ExecBody(node.body, self._ExecAssign(node.target, elt_val, e))

        return self._ExecLoop(body, env)

    def _ExecWhile(self, node: nodes.While, env: Environment) -> Environment:
        return self._ExecLoop(lambda e: self._ExecBody(node.body, e), env)

    def _ExecLoop(self, body: Callable[[Environment], Environment], env: Environment) -> Environment:
        '''
        Iterate the loop body to a fixed point of its entry state without recording
        capabilities, then run one recording pass from the stable state, so that
        loop-carried taint (x = input() on iteration 1, exec(x) on iteration 2) is seen
        and each call site is recorded once.
        '''
        was_recording: bool = self._recording
        self._recording     = False

        state: Environment = env
        for _ in range(MAX_LOOP_ITERS):
            nxt: Environment = state.join(body(state.copy()))
            if nxt == state:
                break
            state = nxt

        self._recording = was_recording
        return state.join(body(state.copy()))

    def _ExecTry(self, node: nodes.Try, env: Environment) -> Environment:
        try_env: Environment           = self._ExecBody(node.body, env.copy())
        branch_envs: List[Environment] = [try_env]

        for handler in node.handlers:
            h_env: Environment = env.copy()

            if handler.name:
                exc_name: str = handler.name.name
                h_env.set(exc_name, make_unknown(handler.lineno or 0))

            branch_envs.append(self._ExecBody(handler.body, h_env))

        if node.orelse:    branch_envs.append(self._ExecBody(node.orelse,    env.copy()))
        if node.finalbody: branch_envs.append(self._ExecBody(node.finalbody, env.copy()))

        result: Environment = branch_envs[0]
        for e in branch_envs[1:]:
            result = result.join(e)

        return result

    def _ExecFuncDef(
        self,
        node:      nodes.FunctionDef | nodes.AsyncFunctionDef,
        outer_env: Environment,
    ) -> Environment:
        inner: Environment = outer_env.copy()
        line: int          = node.lineno or 0

        # astroid Arguments: .args, .posonlyargs, .kwonlyargs are lists of AssignName
        all_args = (
            (node.args.args        or []) +
            (node.args.posonlyargs or []) +
            (node.args.kwonlyargs  or [])
        )
        # Web handlers (@app.route('/<name>'), @router.get(...)): parameters arrive from the request
        external: bool = self._IsRouteHandler(node)
        for k, arg in enumerate(all_args):
            seeded = external and not (k == 0 and arg.name in ("self", "cls"))
            inner.set(arg.name, make_external("str", line) if seeded else make_unknown(line))

        # vararg / kwarg are plain strings in astroid
        if node.args.vararg: inner.set(node.args.vararg, make_unknown(line))
        if node.args.kwarg:  inner.set(node.args.kwarg,  make_unknown(line))

        self._ExecBody(node.body, inner)
        return outer_env

    def _IsRouteHandler(self, node: nodes.FunctionDef | nodes.AsyncFunctionDef) -> bool:
        names = self._schema.sources.route_decorators
        for dec in (node.decorators.nodes if node.decorators else []):
            func = dec.func if isinstance(dec, nodes.Call) else dec
            if isinstance(func, nodes.Attribute) and func.attrname in names:
                return True
        return False

    def _ExecClassDef(self, node: nodes.ClassDef, env: Environment) -> Environment:
        self._ExecBody(node.body, env.copy())
        env.set(node.name, AbstractValue(
            type_set     = frozenset({"callable"}),
            property_set = frozenset({"CONSTANT"}),
            source_line  = node.lineno or 0,
        ))
        return env

    # vvv Helpers vvv
    def _ExecAssign(self, target: nodes.NodeNG, val: AbstractValue, env: Environment) -> Environment:
        # astroid uses AssignName (not Name) for assignment targets
        if isinstance(target, nodes.AssignName):
            env.set(target.name, val)
            env.aliases.pop(target.name, None)  # Rebinding shadows an import alias

        elif isinstance(target, (nodes.Tuple, nodes.List)):
            spread: AbstractValue = val.with_props("DYNAMIC")
            for elt in target.elts:
                env = self._ExecAssign(elt, spread, env) # type: ignore

        return env

    def _ReadTarget(self, target: nodes.NodeNG, env: Environment) -> AbstractValue:
        if isinstance(target, nodes.AssignName):
            return env.get(target.name)
        return make_unknown()

    def _SeedGlobals(self, env: Environment) -> None:
        env.set("sys", make_constant("module"))
        env.set("os",  make_constant("module"))
        for name, type_name in self._schema.sources.globals.items():
            env.set(name, make_external(type_name))