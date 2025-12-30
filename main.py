# My stuff
from core   import Analyser, S0TokenScan

# Python stuff
from typing import List
import sys

def Main(files: List[str]):
    analyser = Analyser([S0TokenScan()])
    ctx      = analyser.Run(files)

    if ctx.aborted_analysis:
        print("[PyMetricor]: Analysis aborted, no score was computed")
    else:
        print(f"[PyMetricor]: Computed Score: {ctx.ComputeFinalScore([0.8, 0.2, 0.0])}")

if __name__ == "__main__":
    files = sys.argv[1:]
    if not files:
        print("Usage: python -m pymetricor.main <source.py> [...]")
    else:
        Main(files)
