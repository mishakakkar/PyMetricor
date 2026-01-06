# My stuff
from core   import Analyser, S0TokenScan, S1ASTScan

# Python stuff
from typing import List
import sys

def Main(files: List[str]):
    analyser: Analyser = Analyser([S0TokenScan(), S1ASTScan()])
    ctx, has_errors = analyser.Run(files)

    if has_errors:
        ctx.PrettyPrintErrors()

    if ctx.aborted_analysis:
        print("[PyMetricor]: Analysis aborted, no score was computed")
    else:
        print(f"[PyMetricor]: Computed score {"(with errors)" if has_errors else ''}"
              f": {ctx.ComputeFinalScore([0.8, 0.2, 0.0])}")

if __name__ == "__main__":
    files: List[str] = sys.argv[1:]
    if not files:
        print("Usage: python -m pymetricor.main <source.py> [...]")
    else:
        Main(files)
