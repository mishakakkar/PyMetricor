# My stuff
from core.context       import FileContext, SignalContext
from core.enums         import SecurityMetric
from core.interface     import BaseVisitor
from core.matcher       import SECURITY_RISK_CONFIG, SecurityClass
from config             import Config, ConfigNamespace

# Python stuff
from astroid            import nodes                           # type: ignore
from astroid.exceptions import InferenceError, InferenceResult # type: ignore
from math               import exp
from typing             import Optional, override

# vvv Main Visitor vvv
class SecurityRiskVisitor(BaseVisitor):
    __slots__ = (
        "_crypto_violations",
        "_rce_violations",
        "_k_crypto",
        "_k_rce",
    )

    def __init__(self) -> None:
        # Global Config
        self._security_tuning: ConfigNamespace = Config().metrics.tuning.security

        # vvv Settings vvv
        self._k_crypto: float = self._security_tuning.sensitivity.broken_cryptography
        self._k_rce: float    = self._security_tuning.sensitivity.arbitrary_code_execution

        # vvv Internals vvv
        self._crypto_violations: int = 0
        self._rce_violations: int    = 0 

    # vvv Main Functions vvv
    @override
    def Visit(self, node: nodes.NodeNG, _: int) -> None: # type: ignore
        # We only care about function calls for these metrics
        if isinstance(node, nodes.Call):
            self._CheckSecurityRisk(node)

    @override
    def Leave(self, _: nodes.NodeNG, __: int) -> None: # type: ignore
        pass

    @override
    def Finalize(self, ctx: FileContext) -> None:
        # Calculate scores via Exponential Decay
        # 1 RCE -> 13.5%, 2 RCE -> 1.8%
        rce_score: float    = 100.0 * exp(-self._rce_violations * self._k_rce)
        # 1 Crypto -> 60.6%, 2 Crypto -> 36.7%
        crypto_score: float = 100.0 * exp(-self._crypto_violations * self._k_crypto)

        # Emit Signals
        ctx.AddSecuritySignal(
            SecurityMetric.ARBITRARY_CODE_EXECUTION,
            SignalContext(rce_score, 1.0)
        )

        ctx.AddSecuritySignal(
            SecurityMetric.BROKEN_CRYPTOGRAPHY,
            SignalContext(crypto_score, 1.0)
        )

    # vvv Internal Checks vvv
    def _CheckSecurityRisk(self, node: nodes.Call) -> None:
        # Resolve the actual underlying function using Inference
        qname: Optional[str] = self._GetInferredQName(node)
        if not qname:
            return

        # Match against the Security Map
        risk_class: Optional[SecurityClass] = SECURITY_RISK_CONFIG.get(qname)
        # Increment the correct violation counter
        if risk_class == SecurityClass.CODE_EXECUTION:
            self._rce_violations += 1
        elif risk_class == SecurityClass.WEAK_CRYPTO:
            self._crypto_violations += 1

    def _GetInferredQName(self, node: nodes.Call) -> Optional[str]:
        try:
            # Get the first inferred definition of the function being called
            inferred: InferenceResult = next(node.func.infer())
            
            # Ensure it is a callable definition with a qname
            if isinstance(inferred, (nodes.FunctionDef, nodes.ClassDef)):
                return inferred.qname()
                
        except (InferenceError, StopIteration):
            pass

        return None