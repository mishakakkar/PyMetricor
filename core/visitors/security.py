# My stuff
from core.context               import FileContext, SignalContext
from core.enums                 import SecurityMetric
from core.interface             import BaseVisitor
from config                     import Config, ConfigNamespace

from core.reasoning.loader      import LoadSchema, SchemaBundle
from core.reasoning.interpreter import Interpreter
from core.reasoning.queries     import EvaluateAll, Finding

# Python stuff
from astroid  import nodes # type: ignore
from math     import exp
from pathlib  import Path
from typing   import Dict, List, Optional, override

# Schema is loaded once at import time, not per-file, not per-visitor instance
# security.py -> visitors/ -> core/ -> root/ (where schema.yml is located)
_SCHEMA_BUNDLE: SchemaBundle = LoadSchema(Path(__file__).parent.parent.parent / "schema.yml")

# Capabilities that map to each SecurityMetric
_RCE_CAPABILITIES:    frozenset[str] = frozenset({"INVOKE_DYNAMIC", "SPAWN_PROCESS", "PERFORM_REFLECTION"})
_CRYPTO_CAPABILITIES: frozenset[str] = frozenset({"PERFORM_CRYPTO"})

# vvv Main Visitor vvv
class SecurityRiskVisitor(BaseVisitor):
    __slots__ = (
        "_k_crypto",
        "_k_rce",
        "_module",
    )

    def __init__(self) -> None:
        _tuning: ConfigNamespace = Config().metrics.tuning.security

        # vvv Settings vvv
        self._k_crypto: float = _tuning.sensitivity.broken_cryptography
        self._k_rce: float    = _tuning.sensitivity.arbitrary_code_execution

        # vvv Internals vvv
        self._module: Optional[nodes.Module] = None

    # vvv Main Functions vvv
    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None:  # type: ignore
        # Capture the module root on first visit, engine does the full walk internally
        if isinstance(node, nodes.Module) and self._module is None:
            self._module = node

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None:  # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        if self._module is None:
            # Module never visited, emit worst-case scores
            ctx.AddSecuritySignal(SecurityMetric.ARBITRARY_CODE_EXECUTION, SignalContext(0.0, 1.0))
            ctx.AddSecuritySignal(SecurityMetric.BROKEN_CRYPTOGRAPHY,      SignalContext(0.0, 1.0))
            return

        # Run reasoning engine on the already-parsed astroid module
        findings: List[Finding] = EvaluateAll(
            Interpreter(_SCHEMA_BUNDLE).Analyze(self._module),
            _SCHEMA_BUNDLE,
        )

        # Compute scores and emit signals
        ctx.AddSecuritySignal(
            SecurityMetric.ARBITRARY_CODE_EXECUTION,
            SignalContext(self._ComputeScore(findings, _RCE_CAPABILITIES, self._k_rce), 1.0),
        )
        ctx.AddSecuritySignal(
            SecurityMetric.BROKEN_CRYPTOGRAPHY,
            SignalContext(self._ComputeScore(findings, _CRYPTO_CAPABILITIES, self._k_crypto), 1.0),
        )

    # vvv Internals vvv
    def _ComputeScore(self, findings: List[Finding], capabilities: frozenset[str], k: float) -> float:
        """
        Compute a 0-100 score for a capability group via severity-weighted
        exponential decay.

        Weight is the sum of per-finding severity multipliers, preserving the
        original k tuning:
          info     -> 0.0    no penalty
          low      -> 0.1    mild penalty
          medium   -> 1.0    equivalent to one violation in the original formula
          high     -> 2.0    equivalent to two violations
          critical -> 4.0    equivalent to four violations
        """
        _SEVERITY_WEIGHT: Dict[str, float] = {
            "info":     0.0,
            "low":      0.1,
            "medium":   1.0,
            "high":     2.0,
            "critical": 4.0,
        }
        weight: float = sum(
            _SEVERITY_WEIGHT.get(f.severity, 1.0)
            for f in findings
            if f.capability in capabilities
        )
        return 100.0 * exp(-weight * k)