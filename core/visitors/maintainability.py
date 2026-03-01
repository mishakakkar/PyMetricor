# My stuff
from core.context   import FileContext, SignalContext
from core.enums     import MaintainabilityMetric
from core.interface import BaseVisitor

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
        # vvv Thresholds vvv
        self._max_feasible_param_count: int = 6
        self._k_param_count_sensitivity: float = 0.6
        self._excessive_param_count: List[int] = []

        # Track class scopes to handle function params accordingly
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

class MethodReceiverNamingConsistency(BaseVisitor):
    __slots__ = (
        "_class_scopes",
        "_total_methods",
        "_violations",
    )

    def __init__(self) -> None:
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

class FunctionLength(BaseVisitor):
    __slots__ = (
        "_max_feasible_length",
        "_k_length_sensitivity",
        "_excessive_lengths",
    )

    def __init__(self) -> None:
        # vvv Thresholds vvv
        self._max_feasible_length: int = 150
        self._k_length_sensitivity: float = 0.6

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

class InheritanceDepth(BaseVisitor):
    __slots__ = (
        "_max_feasible_depth",
        "_k_depth_sensitivity",
        "_excessive_depths",
    )

    def __init__(self) -> None:
        # vvv Thresholds vvv
        self._max_feasible_depth: int = 3
        self._k_depth_sensitivity: float = 1.2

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

class ExceptionHygiene(BaseVisitor):
    """
    This visitor flags the following four anti-patterns as violations:
    1. Bare except clauses (e.g., `except:`).
    2. Catching broad exceptions (`Exception` or `BaseException`).
    3. Raising broad exceptions (`Exception` or `BaseException`).
    4. Swallowing exceptions (an `except` block containing only `pass` or `...`).
    """
    __slots__ = (
        "_max_allowed_violations",
        "_violations",
        "_k_penalty",
    )

    def __init__(self) -> None:
        # vvv Thresholds vvv
        self._max_allowed_violations: int = 2
        self._k_penalty: float = 0.5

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