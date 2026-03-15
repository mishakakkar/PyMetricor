# My stuff
from core.context   import FileContext, SignalContext
from core.enums     import MaintainabilityMetric
from core.interface import BaseVisitor
from config         import Config, ConfigNamespace

# Python stuff
from astroid        import nodes # type: ignore
from typing         import List, Set, override
from math           import exp

# vvv Visitors vvv
class ParameterBloat(BaseVisitor):
    __slots__ = (
        "_max_feasible_param_count",
        "_k_param_count_sensitivity",
        "_excessive_param_count",
        "_class_scopes",
    )

    def __init__(self) -> None:
        # Global Config
        self._maintainability_tuning: ConfigNamespace = Config().metrics.tuning.maintainability

        # vvv Settings vvv
        self._max_feasible_param_count: int = self._maintainability_tuning.thresholds.max_parameter_bloat
        self._k_param_count_sensitivity: float = self._maintainability_tuning.sensitivity.parameter_bloat

        # vvv Internals vvv
        self._excessive_param_count: List[int] = []
        self._class_scopes: int = 0

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._class_scopes += 1
            return

        # TODO: Handle lambda functions later on
        if not isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            return

        if node.name == "__init__":
            return

        args: nodes.Arguments = node.args

        param_count: int = len(args.args)    # type: ignore (normal positional args)
        param_count += len(args.kwonlyargs)  # keyword only args
        param_count += len(args.posonlyargs) # position only args

        if self._class_scopes > 0:
            dec_names: Set[str] = set()
            if node.decorators:
                for dec in node.decorators.nodes:
                    if isinstance(dec, nodes.Name):
                        dec_names.add(dec.name)
                    elif isinstance(dec, nodes.Attribute):
                        dec_names.add(dec.attrname)

            if "staticmethod" not in dec_names and param_count > 0:
                param_count -= 1 # Subtract 1 for self / cls

        if param_count > self._max_feasible_param_count:
            self._excessive_param_count.append(param_count)

    @override
    def Leave(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._class_scopes -= 1

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._excessive_param_count:
            # Simple sum of overages scaled by sensitivity
            penalty = sum(
                (p - self._max_feasible_param_count) / self._max_feasible_param_count
                for p in self._excessive_param_count
            ) * self._k_param_count_sensitivity

        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.PARAMETER_BLOAT,
            SignalContext(max(0.0, 100.0 * exp(-penalty)), 1.0)
        )

        # Rest for future use
        self._excessive_param_count = []
        self._class_scopes          = 0

class MethodReceiverNamingConsistency(BaseVisitor):
    __slots__ = (
        "_class_scopes",
        "_total_methods",
        "_violations",
        "_k_receiver_consistency",
    )

    def __init__(self) -> None:
        # Global Config
        self._maintainability_tuning: ConfigNamespace = Config().metrics.tuning.maintainability

        # vvv Settings vvv
        self._k_receiver_consistency: float = self._maintainability_tuning.sensitivity.method_receiver_naming

        # vvv Internals vvv
        self._class_scopes: int = 0
        self._total_methods: int = 0
        self._violations: int = 0

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._class_scopes += 1
            return

        if not isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            return

        if self._class_scopes == 0 or not node.args.args:
            return

        dec_names: Set[str] = set()
        if node.decorators:
            for dec in node.decorators.nodes:
                if isinstance(dec, nodes.Name):
                    dec_names.add(dec.name)
                elif isinstance(dec, nodes.Attribute):
                    dec_names.add(dec.attrname)

        if "staticmethod" in dec_names:
            return

        receiver_name: str = node.args.args[0].name # type: ignore
        self._total_methods += 1

        if "classmethod" in dec_names:
            if receiver_name != "cls":
                self._violations += 1
        else:
            # This covers @property and standard instance methods naturally
            if receiver_name != "self":
                self._violations += 1

    @override
    def Leave(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._class_scopes -= 1

    @override
    def Finalize(self, ctx: FileContext) -> None:
        score: float = 100.0
        if self._total_methods > 0:
            score = 100.0 * (1.0 - (self._violations / self._total_methods))

        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.METHOD_RECEIVER_NAMING_CONSISTENCY, 
            SignalContext(max(0.0, score), 1.0)
        )

        # Reset for future use
        self._class_scopes  = 0
        self._total_methods = 0
        self._violations    = 0

class FunctionLength(BaseVisitor):
    __slots__ = (
        "_max_feasible_length",
        "_k_length_sensitivity",
        "_excessive_lengths",
    )

    def __init__(self) -> None:
        # Global Config
        self._maintainability_tuning: ConfigNamespace = Config().metrics.tuning.maintainability

        # vvv Settings vvv
        self._max_feasible_length: int = self._maintainability_tuning.thresholds.max_function_length
        self._k_length_sensitivity: float = self._maintainability_tuning.sensitivity.function_length

        # vvv Internals vvv
        # List of functions exceeding the limit (exceeding depth)
        self._excessive_lengths: List[int] = []

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if not isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            return

        if node.lineno is None:
            return

        length: int = node.tolineno - node.lineno

        if length > self._max_feasible_length:
            self._excessive_lengths.append(length)

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None:  # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._excessive_lengths:
            penalty = sum(
                (length - self._max_feasible_length) / self._max_feasible_length
                for length in self._excessive_lengths
            ) * self._k_length_sensitivity

        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.FUNCTION_LENGTH,
            SignalContext(max(0.0, 100.0 * exp(-penalty)), 1.0)
        )

        # Reset for future use
        self._excessive_lengths = []

class InheritanceDepth(BaseVisitor):
    __slots__ = (
        "_max_feasible_depth",
        "_k_depth_sensitivity",
        "_excessive_depths",
    )

    def __init__(self) -> None:
        # Global Config
        self._maintainability_tuning: ConfigNamespace = Config().metrics.tuning.maintainability

        # vvv Settings vvv
        self._max_feasible_depth: int = self._maintainability_tuning.thresholds.max_inheritance_depth
        self._k_depth_sensitivity: float = self._maintainability_tuning.sensitivity.inheritance_depth

        # vvv Internals vvv
        # List of classes exceeding depth limit (exceeding depth)
        self._excessive_depths: List[int] = []

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if not isinstance(node, nodes.ClassDef):
            return

        try:
            depth: int = len(list(node.ancestors()))
        except Exception:
            # Fallback in case astroid cannot resolve the MRO
            depth = len(node.bases)

        if depth > self._max_feasible_depth:
            self._excessive_depths.append(depth)

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None:  # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._excessive_depths:
            penalty = sum(
                (depth - self._max_feasible_depth) / self._max_feasible_depth
                for depth in self._excessive_depths
            ) * self._k_depth_sensitivity

        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.INHERITANCE_DEPTH,
            SignalContext(max(0.0, 100.0 * exp(-penalty)), 1.0)
        )

        # Reset for future use
        self._excessive_depths = []

class ExceptionHygiene(BaseVisitor):
    '''
    This visitor flags the following four anti-patterns as violations:
    1. Bare except clauses (e.g., `except:`).
    2. Catching broad exceptions (`Exception` or `BaseException`).
    3. Raising broad exceptions (`Exception` or `BaseException`).
    4. Swallowing exceptions (an `except` block containing only `pass` or `...`).
    '''
    __slots__ = (
        "_max_allowed_violations",
        "_violations",
        "_k_penalty",
    )

    def __init__(self) -> None:
        # Global Config
        self._maintainability_tuning: ConfigNamespace = Config().metrics.tuning.maintainability

        # vvv Settings vvv
        self._max_allowed_violations: int = self._maintainability_tuning.thresholds.max_exception_violations
        self._k_penalty: float = self._maintainability_tuning.sensitivity.exception_violations

        # vvv Internals vvv
        self._violations: int = 0
        self._broad_names: Set[str] = {"Exception", "BaseException"}

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ExceptHandler):
            # Bare except
            if node.type is None:
                self._violations += 1
            
            # Catching Exception or BaseException
            elif isinstance(node.type, nodes.Name) and node.type.name in self._broad_names:
                self._violations += 1
            
            elif isinstance(node.type, nodes.Tuple):
                if any(isinstance(elt, nodes.Name) and elt.name in self._broad_names for elt in node.type.elts):
                    self._violations += 1

            # Swallowed exception (only pass or ...)
            if len(node.body) == 1:
                stmt: nodes.NodeNG = node.body[0]
                is_pass: bool = isinstance(stmt, nodes.Pass)
                is_ellipsis: bool = (
                    isinstance(stmt, nodes.Expr) and 
                    isinstance(stmt.value, nodes.Const) and 
                    stmt.value.value is Ellipsis
                )
                
                if is_pass or is_ellipsis:
                    self._violations += 1
            return

        if isinstance(node, nodes.Raise):
            if not node.exc:
                return

            exc_name: str = ""
            if isinstance(node.exc, nodes.Name):
                exc_name = node.exc.name
            elif isinstance(node.exc, nodes.Call) and isinstance(node.exc.func, nodes.Name):
                exc_name = node.exc.func.name
            
            # Raising Exception or BaseException
            if exc_name in self._broad_names:
                self._violations += 1
            return

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None:  # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._violations > self._max_allowed_violations:
            excess_violations = self._violations - self._max_allowed_violations
            penalty = excess_violations * self._k_penalty
        
        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.EXCEPTION_HYGIENE,
            SignalContext(max(0.0, 100.0 * exp(-penalty)), 1.0)
        )

        # Reset for future use
        self._violations = 0

class ClassComplexity(BaseVisitor):
    '''
    Composite complexity score for each ClassDef, built from three dimensions:

      1. Public method count  — methods whose names do not start with '_'.
         Threshold: 10. Dunder methods (__x__) are excluded; they are
         interface implementations, not complexity contributors.

      2. Instance attribute count — unique 'self.x' assignments found in any
         method body (detected via Attribute nodes where expr is 'self').
         Threshold: 10.

      3. Direct base class count — len(node.bases), ignoring 'object'.
         Threshold: 3. (InheritanceDepth handles deep chains; this targets
         wide multiple-inheritance fan-out.)

    Each dimension contributes independently to the penalty using the same
    normalised-sum + exp(-penalty) pattern. The three sub-penalties are
    summed before applying sensitivity scaling so that a class that is
    simultaneously wide, attribute-heavy, and multi-inherited is penalised
    proportionally harder than one that violates only a single dimension.
    '''
    __slots__ = (
        "_max_feasible_methods",
        "_max_feasible_attributes",
        "_max_feasible_bases",
        "_k_complexity_sensitivity",
        # per-class accumulators
        "_in_class_scope",
        "_current_method_count",
        "_current_attribute_names",
        "_current_base_count",
        # collected per-class penalties
        "_class_penalties",
    )

    def __init__(self) -> None:
        # Global Config
        self._maintainability_tuning: ConfigNamespace = Config().metrics.tuning.maintainability

        # vvv Settings vvv
        self._max_feasible_methods: int       = self._maintainability_tuning.thresholds.max_class_methods
        self._max_feasible_attributes: int    = self._maintainability_tuning.thresholds.max_class_attributes
        self._max_feasible_bases: int         = self._maintainability_tuning.thresholds.max_class_bases
        self._k_complexity_sensitivity: float = self._maintainability_tuning.sensitivity.class_complexity

        # vvv Internals vvv
        self._in_class_scope: int = 0
        self._current_method_count: int = 0
        self._current_attribute_names: Set[str] = set()
        self._current_base_count: int = 0
        self._class_penalties: List[float] = []

    def _is_dunder(self, name: str) -> bool:
        return name.startswith("__") and name.endswith("__")

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._in_class_scope += 1
            # Only initialise counters when entering the outermost class
            if self._in_class_scope == 1:
                self._current_method_count = 0
                self._current_attribute_names = set()
                # Count direct bases, excluding bare 'object'
                self._current_base_count = sum(
                    1 for base in node.bases
                    if not (isinstance(base, nodes.Name) and base.name == "object")
                )
            return

        if self._in_class_scope != 1:
            # Only inspect the immediate body of the outermost class
            return

        # Count public, non-dunder methods defined directly on the class
        if isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            if not node.name.startswith("_") or self._is_dunder(node.name):
                if not self._is_dunder(node.name):
                    self._current_method_count += 1
            return

        # Detect instance attribute assignments: self.x = ... or self.x: T = ...
        # These appear as Attribute nodes where expr is a Name("self")
        if isinstance(node, nodes.AssignAttr):
            if isinstance(node.expr, nodes.Name) and node.expr.name == "self":
                self._current_attribute_names.add(node.attrname)

    @override
    def Leave(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if not isinstance(node, nodes.ClassDef):
            return

        self._in_class_scope -= 1

        # Score only when leaving the outermost class
        if self._in_class_scope == 0:
            method_excess: float = max(
                0, self._current_method_count - self._max_feasible_methods
            ) / self._max_feasible_methods

            attr_excess: float = max(
                0, len(self._current_attribute_names) - self._max_feasible_attributes
            ) / self._max_feasible_attributes

            base_excess: float = max(
                0, self._current_base_count - self._max_feasible_bases
            ) / self._max_feasible_bases

            class_penalty: float = (method_excess + attr_excess + base_excess)
            if class_penalty > 0.0:
                self._class_penalties.append(class_penalty)

            # Reset for the next class
            self._current_method_count = 0
            self._current_attribute_names = set()
            self._current_base_count = 0

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._class_penalties:
            penalty = sum(self._class_penalties) * self._k_complexity_sensitivity

        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.CLASS_COMPLEXITY,
            SignalContext(max(0.0, 100.0 * exp(-penalty)), 1.0)
        )

        # Reset for future use
        self._in_class_scope           = 0
        self._current_method_count     = 0
        self._current_attribute_names  = set()
        self._current_base_count       = 0
        self._class_penalties          = []