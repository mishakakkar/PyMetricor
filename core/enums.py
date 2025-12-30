from enum import IntEnum, auto

# vvv Section Indexing vvv
class Section(IntEnum):
    READABILITY     = 0
    EFFICIENCY      = auto()
    MAINTAINABILITY = auto()
    COUNT = auto()

# vvv Metric Indexing vvv
class ReadabilityMetric(IntEnum):
    LINE_LENGTH_DISTRIBUTION      = 0
    INDENTATION_STABILITY         = auto()
    IDENTIFIER_STYLE              = auto()
    COMMENT_DENSITY               = auto()
    NESTING_DEPTH                 = auto()
    BLANK_LINE_RHYTHM             = auto()
    MAGIC_NUMBERS                 = auto()
    STRING_FORMATTING_CONSISTENCY = auto()
    COUNT = auto()

class EfficiencyMetric(IntEnum):
    CYCLOMATIC_COMPLEXITY         = 0
    LOOP_STRENGTH                 = auto()
    COMPREHENSION_VECTORIZABILITY = auto()
    UNNECESSARY_COPIES            = auto()
    ALGORITHMIC_SMELLS            = auto()
    IO_IN_HOT_PATHS               = auto()
    RECURSION_RISK                = auto()
    EXCEPTION_COST                = auto()
    DEAD_BRANCHES                 = auto()
    COUNT = auto()

class MaintainabilityMetric(IntEnum):
    DUPLICATION_CLONES  = 0
    COUPLING            = auto()
    COHESION            = auto()
    API_SURFACE_SIZE    = auto()
    PARAMETER_BLOAT     = auto()
    EXCEPTION_HYGIENE   = auto()
    RESOURCE_MANAGEMENT = auto()
    MUTABLE_DEFAULTS    = auto()
    TYPE_CONSISTENCY    = auto()
    COUNT = auto()