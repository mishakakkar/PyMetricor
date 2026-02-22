# My stuff
from core.context   import FileContext, SignalContext
from core.enums     import MaintainabilityMetric
from core.interface import BaseVisitor
from utils.math     import ShannonEntropyFromCounts

# Python stuff
from astroid        import nodes # type: ignore
from typing         import List, override
from math           import exp
from collections    import Counter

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

        elif isinstance(node, nodes.Lambda):
            print(node.args)

        elif isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            # Skip __init__
            if node.name == "__init__":
                return

            args: nodes.Arguments = node.args

            param_count: int = len(args.args)    # type: ignore (normal positional args)
            param_count += len(args.kwonlyargs)  # keyword only args
            param_count += len(args.posonlyargs) # position only args

            if self._class_scopes != 0:
                # Check if it's a static method
                is_static: bool = False
                if node.decorators:
                    for decorator in node.decorators.nodes:
                        # 'decorator' could be Name or Attribute
                        if (isinstance(decorator, nodes.Name) and decorator.name == "staticmethod") or \
                            (isinstance(decorator, nodes.Attribute) and decorator.attrname == "staticmethod"):
                            is_static = True
                            break

                if not is_static and param_count > 0:
                    # Subtract 1 for self / cls
                    param_count -= 1

            # Track if parameter count exceeds max feasible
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
        "_instance_receivers",
        "_class_receivers",
        "_k_entropy_penalty",
    )

    def __init__(self) -> None:
        self._class_scopes: int = 0
        self._instance_receivers: Counter[str] = Counter()
        self._class_receivers: Counter[str] = Counter()

        # vvv Thresholds vvv 
        self._k_entropy_penalty: float = 1.5

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._class_scopes += 1

        elif isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef)):
            if self._class_scopes == 0:
                return

            args: nodes.Arguments = node.args
            if not args.args:
                return

            is_static: bool = False
            is_class_method: bool = False

            if node.decorators:
                for decorator in node.decorators.nodes:
                    if isinstance(decorator, nodes.Name):
                        if decorator.name == "staticmethod":
                            is_static = True
                        elif decorator.name == "classmethod":
                            is_class_method = True
                    elif isinstance(decorator, nodes.Attribute):
                        if decorator.attrname == "staticmethod":
                            is_static = True
                        elif decorator.attrname == "classmethod":
                            is_class_method = True

            if is_static:
                return

            receiver_name: str = args.args[0].name # type: ignore

            if is_class_method:
                self._class_receivers[receiver_name] += 1
            else:
                self._instance_receivers[receiver_name] += 1

    @override
    def Leave(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        if isinstance(node, nodes.ClassDef):
            self._class_scopes -= 1

    @override
    def Finalize(self, ctx: FileContext) -> None:
        inst_entropy: float = ShannonEntropyFromCounts(self._instance_receivers)
        cls_entropy: float = ShannonEntropyFromCounts(self._class_receivers)
        
        total_entropy: float = inst_entropy + cls_entropy
        score: float = 100.0 * exp(-self._k_entropy_penalty * total_entropy)

        ctx.AddMaintainabilitySignal(
            MaintainabilityMetric.METHOD_RECEIVER_NAMING_CONSISTENCY, 
            SignalContext(max(0.0, score), 1.0)
        )