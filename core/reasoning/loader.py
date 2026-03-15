"""
engine/loader.py

Loads schema.yml and builds every data structure the engine needs.

Produces:
  SchemaBundle
    .lattice      — PropertyLattice
    .capabilities — dict[name → CapabilityDef]
    .functions    — FunctionTable
    .operators    — dict[name → OperatorDef]
    .refinements  — dict[name → RefinementDef]
    .queries      — list[QueryDef]
"""

# Python stuff
import yaml
from dataclasses import dataclass, field
from pathlib     import Path
from typing      import Dict, FrozenSet, List, Optional


# ─────────────────────────────────────────────────────────────────────────────
# Schema Data Classes  (1:1 with YAML structure)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PropertyDef:
    name:    str
    kind:    str            # "base" | "refinement"
    refines: Optional[str]

@dataclass
class CapabilityDef:
    name:     str
    consumes: List[str]

@dataclass
class ReturnSpec:
    type:               Optional[str]
    adds:               List[str]
    removes:            List[str]
    propagate_args:     bool
    dynamic_if_unknown: bool

@dataclass
class FunctionSpec:
    name:                str
    returns:             ReturnSpec
    produces_capability: Optional[str]

@dataclass
class OperatorDef:
    name:       str
    propagate:  bool
    refinement: Optional[str]

@dataclass
class RefinementEffect:
    remove:      List[str]
    add:         List[str]
    narrow_type: bool

@dataclass
class RefinementDef:
    name:    str
    pattern: Optional[str]
    effect:  RefinementEffect

@dataclass
class QueryCondition:
    capability:     str
    argument_has:   List[str]
    argument_lacks: List[str]
    origin_has:     List[str]
    type_is:        List[str]

@dataclass
class QueryDef:
    name:      str
    condition: QueryCondition
    severity:  str          # info | low | medium | high | critical


# ─────────────────────────────────────────────────────────────────────────────
# Derived Structures
# ─────────────────────────────────────────────────────────────────────────────

class PropertyLattice:
    """
    Property lattice. Join = set union. Meet = intersection.
    Bot = empty set. Fixed-point guaranteed by monotone transfer + finite lattice.
    """
    def __init__(self, defs: Dict[str, PropertyDef]) -> None:
        self._defs: Dict[str, PropertyDef] = defs

    def join(self, a: FrozenSet[str], b: FrozenSet[str]) -> FrozenSet[str]:
        """a ⊔ b = a ∪ b  (least upper bound)"""
        return a | b

    def add(self, props: FrozenSet[str], *names: str) -> FrozenSet[str]:
        return props | frozenset(names)

    def remove(self, props: FrozenSet[str], *names: str) -> FrozenSet[str]:
        return props - frozenset(names)

    def has(self, props: FrozenSet[str], name: str) -> bool:
        return name in props


class FunctionTable:
    """
    Lookup table for function specs.
    Resolution order: exact qualified name → base name → wildcard "*".
    """
    def __init__(self, specs: Dict[str, FunctionSpec]) -> None:
        self._specs:   Dict[str, FunctionSpec] = specs
        self._default: Optional[FunctionSpec]  = specs.get("*")

    def lookup(self, qualified_name: str) -> FunctionSpec:
        if qualified_name in self._specs:
            return self._specs[qualified_name]
        base = qualified_name.split(".")[-1]
        if base in self._specs:
            return self._specs[base]
        return self._default or _MakeDefaultSpec()


def _MakeDefaultSpec() -> FunctionSpec:
    """Fallback spec: propagate args, mark DYNAMIC."""
    return FunctionSpec(
        name    = "*",
        returns = ReturnSpec(
            type               = None,
            adds               = [],
            removes            = [],
            propagate_args     = True,
            dynamic_if_unknown = True,
        ),
        produces_capability = None,
    )


@dataclass
class SchemaBundle:
    """Everything the engine needs, built once from the YAML."""
    version:      int
    lattice:      PropertyLattice
    capabilities: Dict[str, CapabilityDef]
    functions:    FunctionTable
    operators:    Dict[str, OperatorDef]
    refinements:  Dict[str, RefinementDef]
    queries:      List[QueryDef]


# ─────────────────────────────────────────────────────────────────────────────
# Parser
# ─────────────────────────────────────────────────────────────────────────────

def LoadSchema(path: str | Path) -> SchemaBundle:
    """Parse schema.yml and build the full SchemaBundle. Raises ValueError on bad schema."""
    with open(path) as f:
        raw = yaml.safe_load(f)

    version: int = raw.get("version", 1)

    # ── Properties ────────────────────────────────────────────────────────────
    prop_defs: Dict[str, PropertyDef] = {}
    for name, spec in (raw.get("properties") or {}).items():
        prop_defs[name] = PropertyDef(
            name    = name,
            kind    = spec.get("kind", "base"),
            refines = spec.get("refines"),
        )
    for p in prop_defs.values():
        if p.refines and p.refines not in prop_defs:
            raise ValueError(f"Property '{p.name}' refines unknown '{p.refines}'")

    # ── Capabilities ──────────────────────────────────────────────────────────
    cap_defs: Dict[str, CapabilityDef] = {}
    for name, spec in (raw.get("capabilities") or {}).items():
        cap_defs[name] = CapabilityDef(
            name     = name,
            consumes = spec.get("consumes", []),
        )

    # ── Functions ─────────────────────────────────────────────────────────────
    func_specs: Dict[str, FunctionSpec] = {}
    for name, spec in (raw.get("functions") or {}).items():
        ret_raw = spec.get("returns", {})
        func_specs[name] = FunctionSpec(
            name    = name,
            returns = ReturnSpec(
                type               = ret_raw.get("type"),
                adds               = ret_raw.get("adds", []),
                removes            = ret_raw.get("removes", []),
                propagate_args     = ret_raw.get("propagate_args", False),
                dynamic_if_unknown = ret_raw.get("dynamic_if_unknown", False),
            ),
            produces_capability = spec.get("produces_capability"),
        )

    # ── Operators ─────────────────────────────────────────────────────────────
    op_defs: Dict[str, OperatorDef] = {}
    for name, spec in (raw.get("operators") or {}).items():
        op_defs[name] = OperatorDef(
            name       = name,
            propagate  = spec.get("propagate", False),
            refinement = spec.get("refinement"),
        )

    # ── Refinements ───────────────────────────────────────────────────────────
    ref_defs: Dict[str, RefinementDef] = {}
    for name, spec in (raw.get("refinements") or {}).items():
        eff_raw = spec.get("effect", {})
        ref_defs[name] = RefinementDef(
            name    = name,
            pattern = spec.get("pattern"),
            effect  = RefinementEffect(
                remove      = eff_raw.get("remove", []),
                add         = eff_raw.get("add", []),
                narrow_type = eff_raw.get("narrow_type", False),
            ),
        )

    # ── Queries ───────────────────────────────────────────────────────────────
    query_list: List[QueryDef] = []
    for name, spec in (raw.get("queries") or {}).items():
        when = spec.get("when", {})
        query_list.append(QueryDef(
            name      = name,
            condition = QueryCondition(
                capability     = when.get("capability", ""),
                argument_has   = when.get("argument_has", []),
                argument_lacks = when.get("argument_lacks", []),
                origin_has     = when.get("origin_has", []),
                type_is        = when.get("type_is", []),
            ),
            severity = spec.get("severity", "info"),
        ))

    return SchemaBundle(
        version      = version,
        lattice      = PropertyLattice(prop_defs),
        capabilities = cap_defs,
        functions    = FunctionTable(func_specs),
        operators    = op_defs,
        refinements  = ref_defs,
        queries      = query_list,
    )
