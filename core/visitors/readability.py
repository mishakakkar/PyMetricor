# My stuff
from core.context   import FileContext, SignalContext
from core.enums     import ReadabilityMetric
from core.interface import BaseVisitor
from utils.pattern  import *
from utils.math     import ShannonEntropyFromCounts
from config         import Config, ConfigNamespace

# Python stuff
from astroid        import nodes # type: ignore
from typing         import Any, Dict, List, Optional, Set, Type, Pattern, override
from collections    import Counter
from math           import exp

# vvv Base Helpers vvv
def _ResolveScope(node: nodes.NodeNG, name: str) -> nodes.NodeNG:
    current_scope: nodes.LocalsDictNodeNG = node.scope()
    if isinstance(current_scope, nodes.Module):
        return current_scope

    is_global: bool   = False
    is_nonlocal: bool = False

    body: List[nodes.NodeNG] = (
        getattr(current_scope, 'body', [])
        if not isinstance(current_scope, nodes.Lambda)
        else []
    )

    for child in body:
        if isinstance(child, nodes.Global) and name in child.names:
            is_global = True
            break
        if isinstance(child, nodes.Nonlocal) and name in child.names:
            is_nonlocal = True
            break

    if is_global:
        return node.root()

    if is_nonlocal:
        ancestor: Optional[nodes.NodeNG] = current_scope.parent
        while ancestor:
            scope: nodes.LocalsDictNodeNG = ancestor.scope()
            if name in scope.locals:
                return scope
            ancestor = ancestor.parent
        return node.root()

    return current_scope

def _GetNodeName(node: nodes.NodeNG) -> Optional[str]:
    return node.name if hasattr(node, "name") else None # type: ignore

# vvv Visitors vvv
class NestingVisitor(BaseVisitor):
    __slots__ = (
        "_max_feasible_nesting",
        "_k_nesting_sensitivity",
        "_excessive_depths",
    )

    def __init__(self) -> None:
        # Global Config
        self._readability_tuning: ConfigNamespace = Config().metrics.tuning.readability

        # vvv Settings vvv
        self._max_feasible_nesting: int    = self._readability_tuning.thresholds.max_feasible_nesting
        self._k_nesting_sensitivity: float = self._readability_tuning.sensitivity.nesting_depth

        # vvv Internals vvv
        self._excessive_depths: List[int]  = []

    @override
    def Visit(self, _: nodes.NodeNG, depth: int) -> None: # type: ignore
        if depth > self._max_feasible_nesting:
            self._excessive_depths.append(depth)

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None: # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._excessive_depths:
            penalty = sum(
                (d - self._max_feasible_nesting) / self._max_feasible_nesting 
                for d in self._excessive_depths
            ) * self._k_nesting_sensitivity

        ctx.AddReadabilitySignal(
            ReadabilityMetric.NESTING_DEPTH,
            SignalContext(max(0.0, 100.0 * exp(-penalty)), 1.0)
        )

class StyleVisitor(BaseVisitor):
    __slots__ = (
        "_identifier_styling", 
        "_k_style_sensitivity", 
        "_seen_constants",
        "_total_score",
        "_checked_count"
    )

    def __init__(self) -> None:
        # Global Config
        self._readability_tuning: ConfigNamespace = Config().metrics.tuning.readability

        # vvv Settings vvv
        self._identifier_styling: Dict[Type[nodes.NodeNG] | str, Pattern[str]] = {
            nodes.FunctionDef:      GetMatchingConfig(self._readability_tuning.identifier_style.function_def),
            nodes.AsyncFunctionDef: GetMatchingConfig(self._readability_tuning.identifier_style.async_function_def),
            nodes.ClassDef:         GetMatchingConfig(self._readability_tuning.identifier_style.class_def),
            "variable":             GetMatchingConfig(self._readability_tuning.identifier_style.variable),
            "instance_attr":        GetMatchingConfig(self._readability_tuning.identifier_style.instance_attr),
        }
        self._k_style_sensitivity: float = self._readability_tuning.sensitivity.identifier_style

        # vvv Internals vvv
        self._seen_constants: Dict[nodes.NodeNG, Set[str]] = {}
        self._total_score: float = 0.0
        self._checked_count: int = 0

    # vvv Main Functions vvv
    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None: # type: ignore
        score: float = self._CalculateScore(node)
        if score >= 0.0:
            self._total_score += score
            self._checked_count += 1

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None: # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        score: float = 0.0
        if self._checked_count > 0:
            avg_match: float = (self._total_score / self._checked_count) / 100.0
            error_rate: float = 1.0 - avg_match
            score = error_rate * self._k_style_sensitivity

        ctx.AddReadabilitySignal(
            ReadabilityMetric.IDENTIFIER_STYLE,
            SignalContext(max(0.0, 100 * exp(-score)), 1.0)
        )

    # vvv Internal Function vvv
    def _CalculateScore(self, node: nodes.NodeNG) -> float:
        node_type: Type[nodes.NodeNG] = type(node)
        target_pattern: Optional[Pattern[str]] = None
        name: Optional[str] = None

        if isinstance(node, nodes.AssignName):
            name = node.name
            if name.isupper():
                # Constants will always be fixed to screaming snake case
                target_pattern = SCREAMING_SNAKE_CASE
                effective_scope: nodes.NodeNG = _ResolveScope(node, name)
                
                if effective_scope not in self._seen_constants:
                    self._seen_constants[effective_scope] = set()
                
                if name in self._seen_constants[effective_scope]:
                    return 0.0
                
                self._seen_constants[effective_scope].add(name)
            else:
                target_pattern = self._identifier_styling["variable"]

        elif node_type in self._identifier_styling:
            target_pattern = self._identifier_styling[node_type] # type: ignore
            name = _GetNodeName(node)

        elif isinstance(node, nodes.Attribute):
            if getattr(node.expr, 'name', None) == 'self':
                parent: Optional[nodes.NodeNG] = node.parent
                if isinstance(parent, (nodes.Assign, nodes.AnnAssign, nodes.AugAssign)):
                    target_pattern = self._identifier_styling["instance_attr"]
                    name = node.attrname

        if not target_pattern or not name or name.startswith("__"):
            return -1.0

        return GetMatchPercentage(name, target_pattern)

class DocstringVisitor(BaseVisitor):
    __slots__ = (
        "_doc_weights",
        "_min_func_size",
        "_k_doc_sensitivity",
        "_total_score",
        "_checked_count"
    )

    def __init__(self) -> None:
        # Global Config
        self._readability_tuning: ConfigNamespace = Config().metrics.tuning.readability

        # vvv Settings vvv
        self._min_func_size: int = self._readability_tuning.thresholds.min_function_size
        self._k_doc_sensitivity: float = self._readability_tuning.sensitivity.docstring_quality

        # vvv Internals vvv
        self._doc_weights: Dict[str, float] = {
            'summary_presence': 0.25,
            'param_section':    0.10,
            'param_coverage':   0.30,
            'no_param_bonus':   0.40,
            'return_section':   0.20,
            'return_bonus':     0.20,
            'formatting':       0.15,
        }
        
        self._total_score: float = 0.0
        self._checked_count: int = 0

    # vvv Main Functions vvv
    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None: # type: ignore
        score: float = self._Analyze(node)
        if score >= 0.0:
            self._total_score += score
            self._checked_count += 1

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None: # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        penalty: float = 0.0
        if self._checked_count > 0:
            avg_quality: float = self._total_score / self._checked_count
            gap: float = 1.0 - avg_quality
            penalty = gap * self._k_doc_sensitivity
        
        ctx.AddReadabilitySignal(
            ReadabilityMetric.COMMENT_DENSITY,
            SignalContext(max(0.0, 100 * exp(-penalty)), 1.0)
        )

    # vvv Internal Function vvv
    def _Analyze(self, node: nodes.NodeNG) -> float:
        is_func: bool   = isinstance(node, (nodes.FunctionDef, nodes.AsyncFunctionDef))
        is_class: bool  = isinstance(node, nodes.ClassDef)
        is_module: bool = isinstance(node, nodes.Module)

        if not (is_func or is_class or is_module):
            return -1.0

        if is_func:
            name: str = node.name
            if name.startswith("__") and name != "__init__":
                return -1.0
            if node.decorators:
                for dec in node.decorators.nodes:
                    if isinstance(dec, nodes.Attribute) and dec.attrname in ('setter', 'deleter'):
                        return -1.0
            if (node.tolineno - node.fromlineno) < self._min_func_size:
                return -1.0

        doc_node: Any = getattr(node, 'doc_node', None)
        docstring: Optional[str] = doc_node.value if doc_node else None

        if not docstring:
            return 0.0

        score: float = 0.0
        doc_lower: str = docstring.lower()
        lines: List[str] = docstring.strip().split('\n')
        weights: Dict[str, float] = self._doc_weights

        if len(lines) > 0 and len(lines[0].strip()) > 5:
            score += weights['summary_presence']

        args_to_check: List[str] = []
        if is_func and node.args:
            args_to_check = [a.name for a in node.args.args if a.name not in ('self', 'cls')] # type: ignore

        if args_to_check:
            if any(x in doc_lower for x in ('args:', 'arguments:', 'parameters:', 'params:')):
                score += weights['param_section']
            mentioned_count: int = sum(1 for arg in args_to_check if arg in docstring)
            coverage: float = mentioned_count / len(args_to_check)
            score += (weights['param_coverage'] * coverage)
        else:
            if len(docstring) > 20:
                score += weights['no_param_bonus']

        expects_return: bool = False
        if is_func and node.returns: # type: ignore
            if not (isinstance(node.returns, nodes.Const) and node.returns.value is None): # type: ignore
                expects_return = True
        
        if expects_return:
            if any(x in doc_lower for x in ('return:', 'returns:', 'yields:', 'yield:')):
                score += weights['return_section']
        else:
            score += weights['return_bonus']

        if len(lines) > 1:
            if not lines[1].strip():
                score += weights['formatting']
        elif docstring.strip()[-1] in ".!":
            score += weights['formatting']

        return min(1.0, score)

class ConsistencyVisitor(BaseVisitor):
    __slots__ = (
        "_annotation_counter",
        "_format_counter",
        "_seen_assignments",
        "_k_annotation_consistency",
        "_k_string_consistency"
    )

    def __init__(self) -> None:        
        # Global Config
        self._readability_tuning: ConfigNamespace = Config().metrics.tuning.readability

        # vvv Settings vvv
        self._k_annotation_consistency: float    = self._readability_tuning.sensitivity.annotation_consistency
        self._k_string_format_consistency: float = self._readability_tuning.sensitivity.string_format_consistency

        # vvv Internals vvv
        self._annotation_counter: Counter[str] = Counter()
        self._format_counter: Counter[str] = Counter()
        self._seen_assignments: Dict[nodes.NodeNG, Set[str]] = {}

    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None: # type: ignore
        if isinstance(node, nodes.AssignName):
            if not node.name.startswith("__"):
                name: str = node.name
                scope: nodes.NodeNG = _ResolveScope(node, name)

                if scope not in self._seen_assignments:
                    self._seen_assignments[scope] = set()

                if name not in self._seen_assignments[scope]:
                    self._seen_assignments[scope].add(name)

                    parent: Optional[nodes.NodeNG] = node.parent
                    if isinstance(parent, nodes.AnnAssign):
                        self._annotation_counter['antd'] += 1
                    elif isinstance(parent, nodes.Assign):
                        self._annotation_counter['unantd'] += 1

        elif isinstance(node, nodes.JoinedStr):
            self._format_counter['fstring'] += 1

        elif isinstance(node, nodes.BinOp):
            if node.op == '%' and \
               isinstance(node.left, nodes.Const) and \
               isinstance(node.left.value, str):
                self._format_counter['percent'] += 1

        elif isinstance(node, nodes.Call):
            func: nodes.NodeNG = node.func
            if isinstance(func, nodes.Attribute) and func.attrname == 'format':
                if isinstance(func.expr, nodes.Const) and isinstance(func.expr.value, str):
                    self._format_counter['format_method'] += 1

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None: # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        # Annotation Consistency
        an_score: float = 0.0
        if self._annotation_counter:
            an_score = ShannonEntropyFromCounts(self._annotation_counter) * self._k_annotation_consistency

        ctx.AddReadabilitySignal(
            ReadabilityMetric.ANNOTATION_CONSISTENCY,
            SignalContext(max(0.0, 100.0 * exp(-an_score)), 1.0)
        )

        # String Formatting Consistency
        sfc_score: float = 0.0
        if self._format_counter:
            sfc_score = ShannonEntropyFromCounts(self._format_counter) * self._k_string_format_consistency

        ctx.AddReadabilitySignal(
            ReadabilityMetric.STRING_FORMATTING_CONSISTENCY,
            SignalContext(max(0.0, 100.0 * exp(-sfc_score)), 1.0)
        )