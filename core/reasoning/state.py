'''
Abstract state model.

Each variable:
  { type_set: set, property_set: set, origin_set: set }

Each call site:
  { capability_used, call_name, argument_state, line }
'''

# Python stuff
from dataclasses import dataclass, field
from typing      import Dict, FrozenSet, List, Optional

# vvv Abstract Value vvv
@dataclass(frozen=True)
class AbstractValue:
    '''
    Abstract representation of a single runtime value.

    type_set     : which abstract types this value could have
    property_set : current lattice element (set of property names)
    origin_set   : provenance strings for reporting
    source_line  : where this value was first introduced
    '''
    type_set:     FrozenSet[str] = field(default_factory=frozenset)  # type: ignore
    property_set: FrozenSet[str] = field(default_factory=frozenset)  # type: ignore
    origin_set:   FrozenSet[str] = field(default_factory=frozenset)  # type: ignore
    source_line:  int            = 0

    # vvv Lattice Operations vvv
    def join(self, other: "AbstractValue") -> "AbstractValue":
        '''Merge two abstract values at a control-flow join point.'''
        return AbstractValue(
            type_set     = self.type_set     | other.type_set,
            property_set = self.property_set | other.property_set,
            origin_set   = self.origin_set   | other.origin_set,
            source_line  = (
                min(self.source_line, other.source_line)
                if self.source_line and other.source_line
                else self.source_line or other.source_line
            ),
        )

    def with_props(self, *props: str) -> "AbstractValue":
        return AbstractValue(
            type_set     = self.type_set,
            property_set = self.property_set | frozenset(props),
            origin_set   = self.origin_set,
            source_line  = self.source_line,
        )

    def without_props(self, *props: str) -> "AbstractValue":
        return AbstractValue(
            type_set     = self.type_set,
            property_set = self.property_set - frozenset(props),
            origin_set   = self.origin_set,
            source_line  = self.source_line,
        )

    def with_types(self, *types: str) -> "AbstractValue":
        return AbstractValue(
            type_set     = self.type_set | frozenset(types),
            property_set = self.property_set,
            origin_set   = self.origin_set,
            source_line  = self.source_line,
        )

    # vvv Predicates vvv
    def has_prop(self, p: str) -> bool:
        return p in self.property_set

    def has_all_props(self, props: List[str]) -> bool:
        return all(p in self.property_set for p in props)

    def has_any_prop(self, props: List[str]) -> bool:
        return any(p in self.property_set for p in props)

    def lacks_all(self, props: List[str]) -> bool:
        return not self.has_any_prop(props)

    def __repr__(self) -> str:
        parts: List[str] = []
        if self.property_set: parts.append(f"props={{{', '.join(sorted(self.property_set))}}}")
        if self.type_set:     parts.append(f"types={{{', '.join(sorted(self.type_set))}}}")
        if self.origin_set:   parts.append(f"origins={{{', '.join(sorted(self.origin_set))}}}")
        parts.append(f"line={self.source_line}")
        return f"Value({', '.join(parts)})"

# vvv Canonical Constructors vvv
def make_constant(type_name: str = "", line: int = 0) -> AbstractValue:
    types: FrozenSet[str] = frozenset({type_name}) if type_name else frozenset()
    return AbstractValue(
        type_set     = types,
        property_set = frozenset({"CONSTANT"}),
        origin_set   = frozenset({"literal"}),
        source_line  = line,
    )

def make_external(type_name: str = "str", line: int = 0) -> AbstractValue:
    return AbstractValue(
        type_set     = frozenset({type_name}),
        property_set = frozenset({"EXTERNAL_ORIGIN", "DYNAMIC", "TEXTUAL"}),
        origin_set   = frozenset({"external"}),
        source_line  = line,
    )

def make_unknown(line: int = 0) -> AbstractValue:
    return AbstractValue(
        type_set     = frozenset(),
        property_set = frozenset({"DYNAMIC"}),
        origin_set   = frozenset({"unknown"}),
        source_line  = line,
    )

def make_bottom(line: int = 0) -> AbstractValue:
    '''⊥ — no information at all.'''
    return AbstractValue(source_line=line)

# vvv Capability Record vvv
@dataclass
class CapabilityRecord:
    '''Records a single capability use at a call site.'''
    capability_used: str
    call_name:       str
    argument_state:  List[AbstractValue]
    line:            int

    def argument_lacks(self, props: List[str]) -> bool:
        '''True if NO argument carries ANY of the listed properties.'''
        return not any(av.has_any_prop(props) for av in self.argument_state)

# vvv Environment vvv
class Environment:
    '''
    Maps variable names → AbstractValue.
    join() returns a new merged Environment; set() mutates in-place for
    performance during the forward pass.

    aliases maps a local name to the qualified name it was imported as, e.g.
      import subprocess as sp      ->  sp     : subprocess
      from os import system        ->  system : os.system
    '''
    def __init__(
        self,
        bindings: Optional[Dict[str, AbstractValue]] = None,
        aliases:  Optional[Dict[str, str]]           = None,
    ) -> None:
        self._env:    Dict[str, AbstractValue] = dict(bindings or {})
        self.aliases: Dict[str, str]           = dict(aliases or {})

    def get(self, name: str) -> AbstractValue:
        '''Return value for name, or DYNAMIC if not bound.'''
        return self._env.get(name, make_unknown())

    def set(self, name: str, value: AbstractValue) -> None:
        self._env[name] = value

    def join(self, other: "Environment") -> "Environment":
        '''Merge two environments at a control-flow join point.'''
        all_names = set(self._env) | set(other._env)
        merged: Dict[str, AbstractValue] = {
            name: self._env.get(name, make_unknown()).join(other._env.get(name, make_unknown()))
            for name in all_names
        }
        return Environment(merged, {**other.aliases, **self.aliases})

    def copy(self) -> "Environment":
        return Environment(self._env, self.aliases)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Environment) and self._env == other._env and self.aliases == other.aliases

    def __repr__(self) -> str:
        lines = [f"  {k}: {v}" for k, v in sorted(self._env.items())]
        return "Environment{\n" + "\n".join(lines) + "\n}"