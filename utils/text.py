# Python stuff
import re

'''
Constants
'''
_RE_SNAKE   = re.compile(r"^[a-z][a-z0-9_]*_[a-z0-9_]*$")
_RE_CAMEL   = re.compile(r"^[a-z]+(?:[A-Z][a-z0-9]+)+$")
_RE_PASCAL  = re.compile(r"^(?:[A-Z][a-z0-9]+)+$")
_RE_UPPER   = re.compile(r"^[A-Z0-9_]+$")
_RE_LOWER   = re.compile(r"^[a-z0-9]+$")

'''
Functions
'''
def ClassifyIdentifierStyle(name: str) -> str:
    '''
    Classify identifier naming style with minimal regex passes.
    '''
    if _RE_UPPER.fullmatch(name) and "_" in name:
        return "UPPER_CASE"
    if _RE_SNAKE.fullmatch(name):
        return "snake_case"
    if _RE_PASCAL.fullmatch(name):
        return "PascalCase"
    if _RE_CAMEL.fullmatch(name):
        return "camelCase"
    if _RE_LOWER.fullmatch(name):
        return "lower"
    return "mixed"

def LeadingIndent(l: str) -> str:
    i = 0
    while i < len(l) and l[i] in (" ", "\t"):
        i += 1
    return l[:i]