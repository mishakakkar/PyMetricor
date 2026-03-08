# My stuff
from core   import Analyser, S0TokenScan, S1ASTScan
from config import Config

# Python stuff
from typing import List
import sys

def Main(files: List[str]):
    global_config: Config = Config() # This also initializes the singleton

    analyser: Analyser = Analyser([S0TokenScan(), S1ASTScan()])
    ctx, has_errors = analyser.Run(files)

    if has_errors:
        ctx.PrettyPrintErrors()

    if ctx.aborted_analysis:
        print("[PyMetricor]: Analysis aborted, no score was computed")
    else:
        print(f"[PyMetricor]: Computed score {"(with errors)" if has_errors else ''}"
              f": {ctx.ComputeFinalScore([
                    global_config.metrics.weights.sections.readability,
                    global_config.metrics.weights.sections.efficiency,
                    global_config.metrics.weights.sections.maintainability,
                    global_config.metrics.weights.sections.security
                ])}")

if __name__ == "__main__":
    files: List[str] = sys.argv[1:]
    if not files:
        print("Usage: python main.py [...]")
    else:
        Main(files)
