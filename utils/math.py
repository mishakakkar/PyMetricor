# Python stuff
import math
from   collections import Counter
from   typing      import List

'''
Constants
'''
EPS = 1e-12

'''
Functions
'''
def Quantile(sorted_list: List[float], q: float) -> float:
    if not sorted_list:
        return 0.0
    
    n = len(sorted_list)
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    
    if lo == hi:
        return sorted_list[lo]
    
    w = pos - lo
    return sorted_list[lo] * (1 - w) + sorted_list[hi] * w

def ShannonEntropyFromCounts(counter: Counter) -> float:
    total = sum(counter.values())
    
    if total == 0:
        return 0.0
    
    ent = 0.0
    for v in counter.values():
        p = v / total
        if p > 0:
            ent -= p * math.log(p)
    
    return ent
