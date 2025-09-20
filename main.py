# Python stuff
import sys

# My stuff
from core import Pipeline, P0TokenScan

def Main(files):
    pipeline = Pipeline([P0TokenScan])
    ctx      = pipeline.Run(files)
    
    print(ctx.Summary())

if __name__ == "__main__":
    files = sys.argv[1:]
    if not files:
        print("Usage: python -m pymetricor.main <source.py> [...]")
    else:
        Main(files)
