"""
engine/transfer.py

Schema-driven transfer functions — astroid node edition.

Every rule reads from the SchemaBundle, no hardcoded domain knowledge.
The only hardcoded knowledge is the astroid node dispatch and _EXTERNAL_ATTRS.
"""

# My stuff
from .loader import SchemaBundle
from .state  import AbstractValue, Environment, make_unknown, make_bottom

# Python stuff
from astroid import nodes                             # type: ignore
from typing  import Dict, FrozenSet, Optional


# ─────────────────────────────────────────────────────────────────────────────
# Expression Transfer
# ─────────────────────────────────────────────────────────────────────────────

def TransferExpr(node: nodes.NodeNG, env: Environment, schema: SchemaBundle) -> AbstractValue:
    """
    Compute the AbstractValue produced by an astroid expression node.
    All unrecognised constructs → DYNAMIC (conservative).
    """
    line = node.lineno or 0
    lat  = schema.lattice

    # ── Literals ──────────────────────────────────────────────────────────────
    if isinstance(node, nodes.Const):
        v     = node.value
        props: FrozenSet[str] = frozenset({"CONSTANT"})
        if isinstance(v, str):                 props = lat.add(props, "TEXTUAL")
        elif isinstance(v, (int, float)):       props = lat.add(props, "NUMERIC")
        elif isinstance(v, (bytes, bytearray)): props = lat.add(props, "BYTES_LIKE")
        return AbstractValue(
            type_set     = frozenset({type(v).__name__}),
            property_set = props,
            origin_set   = frozenset({"literal"}),
            source_line  = line,
        )

    # ── Variable reference ─────────────────────────────────────────────────────
    if isinstance(node, nodes.Name):
        return env.get(node.name)

    # ── Attribute  a.b ────────────────────────────────────────────────────────
    if isinstance(node, nodes.Attribute):
        obj   = TransferExpr(node.expr, env, schema)
        props = obj.property_set
        if node.attrname in _EXTERNAL_ATTRS:
            props = lat.add(props, "EXTERNAL_ORIGIN", "DYNAMIC", "TEXTUAL")
        return AbstractValue(
            type_set     = obj.type_set,
            property_set = props,
            origin_set   = obj.origin_set,
            source_line  = line,
        )

    # ── Subscript  x[i] ───────────────────────────────────────────────────────
    if isinstance(node, nodes.Subscript):
        return TransferExpr(node.value, env, schema).with_props("DYNAMIC")

    # ── f-string ──────────────────────────────────────────────────────────────
    if isinstance(node, nodes.JoinedStr):
        combined: FrozenSet[str] = frozenset({"TEXTUAL"})
        origins:  FrozenSet[str] = frozenset()
        for part in node.values:
            if isinstance(part, nodes.FormattedValue):
                sub      = TransferExpr(part.value, env, schema)
                combined = lat.join(combined, sub.property_set)
                origins  = origins | sub.origin_set
        if lat.has(combined, "EXTERNAL_ORIGIN") or lat.has(combined, "DYNAMIC"):
            combined = lat.add(combined, "DYNAMIC", "TEXTUAL")
        return AbstractValue(
            type_set     = frozenset({"str"}),
            property_set = combined,
            origin_set   = origins,
            source_line  = line,
        )

    # ── Binary operation ──────────────────────────────────────────────────────
    # astroid BinOp.op is a string ("+", "-", "*", "%"...) not an ast node
    if isinstance(node, nodes.BinOp):
        schema_op = _BINOP_TO_SCHEMA.get(node.op)
        left      = TransferExpr(node.left,  env, schema)
        right     = TransferExpr(node.right, env, schema)
        op_def    = schema.operators.get(schema_op) if schema_op else None
        if op_def and op_def.propagate:
            merged_props   = lat.join(left.property_set, right.property_set)
            merged_origins = left.origin_set | right.origin_set

            # If either direct operand came from a Name node (variable), the result
            # is not statically constant — it went through variable indirection.
            # Also strip CONSTANT if DYNAMIC is already present (handles nested
            # BinOps like a + b + "c" where inner result carries DYNAMIC).
            #   "a" + "b"              ->  CONSTANT  (both raw literals)
            #   x   + "b"             ->  DYNAMIC   (x is a variable)
            #   (x + "b") + "c"       ->  DYNAMIC   (DYNAMIC propagated from inner)
            has_name_operand = isinstance(node.left, nodes.Name) or isinstance(node.right, nodes.Name)
            if has_name_operand or lat.has(merged_props, "DYNAMIC"):
                merged_props = lat.remove(merged_props, "CONSTANT")
                merged_props = lat.add(merged_props, "DYNAMIC")

            return AbstractValue(
                type_set     = left.type_set | right.type_set,
                property_set = merged_props,
                origin_set   = merged_origins,
                source_line  = line,
            )
        return make_unknown(line)

    # ── Boolean operation ─────────────────────────────────────────────────────
    if isinstance(node, nodes.BoolOp):
        result = make_bottom(line)
        for val in node.values:
            result = result.join(TransferExpr(val, env, schema))
        return result

    # ── Unary ─────────────────────────────────────────────────────────────────
    if isinstance(node, nodes.UnaryOp):
        return TransferExpr(node.operand, env, schema)

    # ── Ternary  a if cond else b ─────────────────────────────────────────────
    if isinstance(node, nodes.IfExp):
        return TransferExpr(node.body,   env, schema).join(
               TransferExpr(node.orelse, env, schema))

    # ── Call ──────────────────────────────────────────────────────────────────
    if isinstance(node, nodes.Call):
        return TransferCallExpr(node, env, schema)

    # ── Collection literals ───────────────────────────────────────────────────
    if isinstance(node, (nodes.List, nodes.Tuple, nodes.Set)):
        result = make_bottom(line)
        for elt in node.elts:
            result = result.join(TransferExpr(elt, env, schema))
        return result.with_types("list")

    if isinstance(node, nodes.Dict):
        result = make_bottom(line)
        for k in (node.keys or []):
            if k: result = result.join(TransferExpr(k, env, schema))
        for v in node.values:
            result = result.join(TransferExpr(v, env, schema))
        return result.with_types("dict")

    # ── Comprehensions ────────────────────────────────────────────────────────
    if isinstance(node, (nodes.ListComp, nodes.SetComp, nodes.GeneratorExp)):
        result = make_bottom(line)
        for gen in node.generators:
            result = result.join(TransferExpr(gen.iter, env, schema))
        return result.with_props("DYNAMIC")

    if isinstance(node, nodes.DictComp):
        return make_unknown(line).with_types("dict")

    # ── Lambda ────────────────────────────────────────────────────────────────
    if isinstance(node, nodes.Lambda):
        return AbstractValue(
            type_set     = frozenset({"callable"}),
            property_set = frozenset({"CONSTANT"}),
            source_line  = line,
        )

    # ── Await ─────────────────────────────────────────────────────────────────
    if isinstance(node, nodes.Await):
        return TransferExpr(node.value, env, schema).with_props("DYNAMIC")

    return make_unknown(line)


# ─────────────────────────────────────────────────────────────────────────────
# Call Transfer  (Schema-Driven)
# ─────────────────────────────────────────────────────────────────────────────

def TransferCallExpr(node: nodes.Call, env: Environment, schema: SchemaBundle) -> AbstractValue:
    """Apply the schema function spec to a Call node and return the abstract result value."""
    line = node.lineno or 0
    lat  = schema.lattice

    # For method calls (obj.method()), include the receiver as an implicit
    # first argument so EXTERNAL_ORIGIN propagates through chains.
    arg_vals: list[AbstractValue] = []
    if isinstance(node.func, nodes.Attribute):
        arg_vals.append(TransferExpr(node.func.expr, env, schema))
    for arg in node.args:
        arg_vals.append(TransferExpr(arg, env, schema))
    for kw in node.keywords:
        if kw.value:
            arg_vals.append(TransferExpr(kw.value, env, schema))

    spec = schema.functions.lookup(ExtractCallName(node.func))
    ret  = spec.returns

    props:   FrozenSet[str] = frozenset()
    types:   FrozenSet[str] = frozenset({ret.type}) if ret.type else frozenset()
    origins: FrozenSet[str] = frozenset()

    if ret.propagate_args:
        for av in arg_vals:
            props   = lat.join(props, av.property_set)
            origins = origins | av.origin_set
            types   = types   | av.type_set

    for p in ret.adds:    props = lat.add(props, p)
    for p in ret.removes: props = lat.remove(props, p)

    if ret.dynamic_if_unknown:
        if not arg_vals or not all(lat.has(av.property_set, "CONSTANT") for av in arg_vals):
            props = lat.add(props, "DYNAMIC")

    return AbstractValue(
        type_set     = types,
        property_set = props,
        origin_set   = origins,
        source_line  = line,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Refinement Application
# ─────────────────────────────────────────────────────────────────────────────

def ApplyRefinement(
    refinement_name: str,
    var_name:        str,
    env:             Environment,
    schema:          SchemaBundle,
    container_node:  Optional[nodes.NodeNG] = None,
) -> Environment:
    """Apply a refinement rule to a named variable. Returns a narrowed environment."""
    ref_def = schema.refinements.get(refinement_name)
    if not ref_def:
        return env

    lat     = schema.lattice
    current = env.get(var_name)
    props   = current.property_set

    if ref_def.pattern == "finite_set" and container_node is not None:
        if not _IsFiniteConstantCollection(container_node):
            return env

    for p in ref_def.effect.remove: props = lat.remove(props, p)
    for p in ref_def.effect.add:    props = lat.add(props, p)

    refined = env.copy()
    refined.set(var_name, AbstractValue(
        type_set     = current.type_set,
        property_set = props,
        origin_set   = current.origin_set,
        source_line  = current.source_line,
    ))
    return refined


def _IsFiniteConstantCollection(node: nodes.NodeNG) -> bool:
    return (
        isinstance(node, (nodes.Set, nodes.List, nodes.Tuple))
        and all(isinstance(e, nodes.Const) for e in node.elts)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def ExtractCallName(node: nodes.NodeNG) -> str:
    """Best-effort qualified name from Call.func (astroid)."""
    if isinstance(node, nodes.Name):      return node.name
    if isinstance(node, nodes.Attribute): return f"{ExtractCallName(node.expr)}.{node.attrname}"
    return "<unknown>"


def TryConcatStrings(node: nodes.BinOp) -> Optional[str]:
    """
    If node is a chain of all-constant string concatenations, return the
    concatenated result. Otherwise None.
    """
    def _collect(n: nodes.NodeNG) -> Optional[str]:
        if isinstance(n, nodes.Const) and isinstance(n.value, str):
            return n.value
        if isinstance(n, nodes.BinOp) and n.op == "+":
            left  = _collect(n.left)
            right = _collect(n.right)
            if left is not None and right is not None:
                return left + right
        return None
    return _collect(node)


# astroid BinOp.op string → schema operator name
_BINOP_TO_SCHEMA: Dict[str, str] = {
    "+":  "Add",
    "-":  "Sub",
    "*":  "Mult",
    "%":  "Mod",
    "//": "FloorDiv",
    "/":  "Div",
}

# astroid Compare.ops string → schema operator name
_COMPAREOP_TO_SCHEMA: Dict[str, str] = {
    "==":     "Eq",
    "!=":     "NotEq",
    "in":     "In",
    "not in": "NotIn",
}

# Attributes that indicate external data origin
_EXTERNAL_ATTRS: frozenset[str] = frozenset({
    "argv", "environ", "stdin",
    "query_string", "body", "data", "form", "args", "json",
    "GET", "POST", "FILES",
})