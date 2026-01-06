# My stuff
from core.interface import BasePipelineStage
from core.context   import FileContext, SignalContext
from core.error     import ErrorContext, ErrorKind
from core.enums     import ReadabilityMetric
from utils.pattern  import *
from utils.math     import ShannonEntropyFromCounts

# Python stuff
from typing         import Any, Dict, List, Optional, Set, Tuple, Type, Pattern, override
from collections    import Counter
from astroid        import nodes, parse # type: ignore
from math           import exp

class S1ASTScan(BasePipelineStage):
    '''
    Stage 1 - Semantic Analysis using `Astroid`.
    
    Metrics Handled:
    - NESTING_DEPTH
    - IDENTIFIER_STYLE
    - COMMENT_DENSITY
    - ANNOTATION_CONSISTENCY
    '''

    __slots__ = (
        "_max_feasible_nesting",
        "_identifier_styling",
        "_doc_weights",
        "_k_nesting_sensitivity",
        "_k_style_sensitivity",
        "_k_doc_sensitivity",
        "_k_annotation_consistency",
        "_k_string_consistency",
        "_block_nodes",
        "_seen_constants",
        "_seen_assignments",
    )

    def __init__(self) -> None:
        super().__init__()
        
        # vvv Thresholds vvv
        self._max_feasible_nesting: int  = 4
        self._min_func_size_for_doc: int = 5

        self._identifier_styling: Dict[Type[nodes.NodeNG] | str, Pattern[str]] = {
            nodes.FunctionDef:      PASCAL_CASE,
            nodes.AsyncFunctionDef: PASCAL_CASE,
            nodes.ClassDef:         PASCAL_CASE,
            "instance_attr":        SNAKE_CASE,
        }

        # vvv Scoring Weights (Configurable) vvv
        self._doc_weights: Dict[str, float] = {
            'summary_presence': 0.25,
            'param_section':    0.10,
            'param_coverage':   0.30,
            'no_param_bonus':   0.40,
            'return_section':   0.20,
            'return_bonus':     0.20,
            'formatting':       0.15,
        }

        # vvv Sensitivity Coefficients vvv
        self._k_nesting_sensitivity: float    = 1.2
        self._k_style_sensitivity: float      = 3.5
        self._k_doc_sensitivity: float        = 2.0
        self._k_annotation_consistency: float = 1.4
        self._k_string_consistency: float     = 1.8

        # vvv Internals vvv
        self._block_nodes: Set[Type[nodes.NodeNG]] = {
            nodes.If, nodes.For, nodes.While, nodes.Try, nodes.With,
            nodes.FunctionDef, nodes.AsyncFunctionDef, nodes.ClassDef,
            nodes.Match, nodes.MatchCase,
        }
        self._seen_constants: Dict[nodes.NodeNG, Set[str]] = {}
        self._seen_assignments: Dict[nodes.NodeNG, Set[str]] = {}

    # vvv Internal Functions vvv
    def _GetNodeName(self, node: nodes.NodeNG) -> Optional[str]:
        return node.name if hasattr(node, "name") else None # type: ignore

    def _ResolveScope(self, node: nodes.NodeNG, name: str) -> nodes.NodeNG:
        current_scope: nodes.LocalsDictNodeNG = node.scope()
        if isinstance(current_scope, nodes.Module):
            return current_scope

        is_global: bool   = False
        is_nonlocal: bool = False

        if getattr(current_scope, 'body', None):
            for child in current_scope.body: # type: ignore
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

    def _CalculateStyleScore(self, node: nodes.NodeNG) -> float:
        node_type: Type[nodes.NodeNG] = type(node)
        target_pattern: Optional[Pattern[str]] = None
        name: Optional[str] = None

        if isinstance(node, nodes.AssignName):
            name = node.name
            if name.isupper():
                target_pattern = SCREAMING_SNAKE_CASE
                effective_scope: nodes.NodeNG = self._ResolveScope(node, name)
                
                if effective_scope not in self._seen_constants:
                    self._seen_constants[effective_scope] = set()
                
                if name in self._seen_constants[effective_scope]:
                    return 0.0
                
                self._seen_constants[effective_scope].add(name)
            else:
                target_pattern = SNAKE_CASE

        elif node_type in self._identifier_styling:
            target_pattern = self._identifier_styling[node_type] # type: ignore
            name = self._GetNodeName(node)

        elif isinstance(node, nodes.Attribute):
            if getattr(node.expr, 'name', None) == 'self':
                parent: Optional[nodes.NodeNG] = node.parent
                if isinstance(parent, (nodes.Assign, nodes.AnnAssign, nodes.AugAssign)):
                    target_pattern = self._identifier_styling["instance_attr"]
                    name = node.attrname

        if not target_pattern or not name or name.startswith("__"):
            return -1.0

        return GetMatchPercentage(name, target_pattern)

    def _AnalyzeDocstring(self, node: nodes.NodeNG) -> float:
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
            if (node.tolineno - node.fromlineno) < self._min_func_size_for_doc:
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

    def _ScanAST(
        self, root: nodes.NodeNG
    ) -> Tuple[List[int], float, int, float, int, Counter[str], Counter[str]]:
        excessive_depths: List[int] = []

        total_style_score: float = 0.0
        style_checked_count: int = 0

        total_doc_score: float = 0.0
        doc_checked_count: int = 0

        annotation_counter: Counter[str] = Counter()
        format_counter: Counter[str] = Counter()

        stack: List[tuple[nodes.NodeNG, int]] = [(root, 0)]

        while stack:
            current_node, current_depth = stack.pop()
            
            # Style Check
            s_score: float = self._CalculateStyleScore(current_node)
            if s_score >= 0.0:
                total_style_score += s_score
                style_checked_count += 1

            # Docstring Check
            d_score: float = self._AnalyzeDocstring(current_node)
            if d_score >= 0.0:
                total_doc_score += d_score
                doc_checked_count += 1

            # Nesting Check
            if type(current_node) in self._block_nodes:
                if current_depth > self._max_feasible_nesting:
                    excessive_depths.append(current_depth)
            
            # Specific Node Logic
            if isinstance(current_node, nodes.AssignName):
                if not current_node.name.startswith("__"):
                    name: str = current_node.name
                    scope: nodes.NodeNG = self._ResolveScope(current_node, name)

                    if scope not in self._seen_assignments:
                        self._seen_assignments[scope] = set()

                    if name not in self._seen_assignments[scope]:
                        self._seen_assignments[scope].add(name)

                        parent: Optional[nodes.NodeNG] = current_node.parent
                        if isinstance(parent, nodes.AnnAssign):
                            annotation_counter['antd'] += 1
                        elif isinstance(parent, nodes.Assign):
                            annotation_counter['unantd'] += 1

            elif isinstance(current_node, nodes.JoinedStr):
                format_counter['fstring'] += 1

            elif isinstance(current_node, nodes.BinOp):
                # Short-circuit: Check op first, then types
                if current_node.op == '%' and \
                   isinstance(current_node.left, nodes.Const) and \
                   isinstance(current_node.left.value, str):
                    format_counter['percent'] += 1

            elif isinstance(current_node, nodes.Call):
                func: nodes.NodeNG = current_node.func
                if isinstance(func, nodes.Attribute) and func.attrname == 'format':
                    if isinstance(func.expr, nodes.Const) and isinstance(func.expr.value, str):
                        format_counter['format_method'] += 1

            # Traversal
            children: List[nodes.NodeNG] = list(current_node.get_children()) # type: ignore
            if children:
                for child in reversed(children):
                    increment: int = 1 if type(child) in self._block_nodes else 0
                    stack.append((child, current_depth + increment))

        return (
            excessive_depths,
            total_style_score,
            style_checked_count,
            total_doc_score,
            doc_checked_count,
            annotation_counter,
            format_counter
        )

    @override
    def Run(self, ctx: FileContext) -> bool:
        source: str = ctx.file_data # type: ignore

        # Reset symbol tables
        self._seen_constants   = {} 
        self._seen_assignments = {}

        try:
            root_node: nodes.Module = parse(source)
        except Exception as e:
            ctx.AddError(ErrorContext(
                kind    = ErrorKind.FILE,
                message = f"{str(e).replace('\n', ' ')}",
                file    = ctx.file_path,
                stage   = "S1ASTScan"
            ))
            return False

        (
            excessive_depths,
            total_style_score,
            style_checked_count,
            total_doc_score,
            doc_checked_count,
            annotation_counter,
            format_counter
        ) = self._ScanAST(root_node)

        #   NESTING_DEPTH
        nd_penalty: float = 0.0
        if excessive_depths:
            nd_penalty = sum(
                (depth - self._max_feasible_nesting) / self._max_feasible_nesting 
                for depth in excessive_depths
            ) * self._k_nesting_sensitivity

        ctx.AddReadabilitySignal(
            ReadabilityMetric.NESTING_DEPTH,
            SignalContext(max(0.0, 100.0 * exp(-nd_penalty)), 1.0)
        )

        #   IDENTIFIER_STYLE
        is_score: float = 0.0
        if style_checked_count > 0:
            avg_match_ratio: float = (total_style_score / style_checked_count) / 100.0
            error_rate: float = 1.0 - avg_match_ratio
            is_score = error_rate * self._k_style_sensitivity

        ctx.AddReadabilitySignal(
            ReadabilityMetric.IDENTIFIER_STYLE,
            SignalContext(max(0.0, 100 * exp(-is_score)), 1.0)
        )

        #   COMMENT_DENSITY
        cd_penalty: float = 0.0
        if doc_checked_count > 0:
            avg_doc_quality: float = total_doc_score / doc_checked_count
            doc_gap: float = 1.0 - avg_doc_quality
            cd_penalty = doc_gap * self._k_doc_sensitivity
        
        ctx.AddReadabilitySignal(
            ReadabilityMetric.COMMENT_DENSITY,
            SignalContext(max(0.0, 100 * exp(-cd_penalty)), 1.0)
        )

        #   ANNOTATION_CONSISTENCY
        an_score: float = 0.0
        if annotation_counter:
            an_score = ShannonEntropyFromCounts(annotation_counter) * self._k_annotation_consistency

        ctx.AddReadabilitySignal(
            ReadabilityMetric.ANNOTATION_CONSISTENCY,
            SignalContext(max(0.0, 100.0 * exp(-an_score)), 1.0)
        )

        #   STRING_FORMATTING_CONSISTENCY
        sfc_score: float = 0.0
        if format_counter:
            sfc_score = ShannonEntropyFromCounts(format_counter) * self._k_string_consistency

        ctx.AddReadabilitySignal(
            ReadabilityMetric.STRING_FORMATTING_CONSISTENCY,
            SignalContext(max(0.0, 100.0 * exp(-sfc_score)), 1.0)
        )

        return True