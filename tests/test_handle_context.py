# My stuff
from core.enums   import Section, ReadabilityMetric, EfficiencyMetric, MaintainabilityMetric
from core.context import FileContext, ProjectContext, SignalContext
from utils.math   import FLOAT_EPSILON

# Python stuff
import pytest
from math import isclose, log1p

# vvv Test Helpers vvv
def _PopulatePerfectSignals(fc: FileContext):
    """
    Injects a 100.0 score signal into EVERY metric slot for ALL sections.
    This guarantees that the computed section scores will be 100.0, 
    regardless of the internal weight distribution (as long as weights sum to 1.0).
    """
    for i in range(ReadabilityMetric.COUNT):
        fc.AddReadabilitySignal(ReadabilityMetric(i), SignalContext(100.0, 1.0))
    for i in range(EfficiencyMetric.COUNT):
        fc.AddEfficiencySignal(EfficiencyMetric(i), SignalContext(100.0, 1.0))
    for i in range(MaintainabilityMetric.COUNT):
        fc.AddMaintainabilitySignal(MaintainabilityMetric(i), SignalContext(100.0, 1.0))

# vvv FileContext Tests vvv
def test_ValidateScoreClamping():
    fc = FileContext()
    # In new context, invalid scores trigger logger.Fatal (SystemExit)
    # They do not clamp silently anymore.
    with pytest.raises(SystemExit):
        fc._ValidateScore(-10)
    
    with pytest.raises(SystemExit):
        fc._ValidateScore(150)
        
    # Normal value passes silently (returns None)
    fc._ValidateScore(42)

def test_ValidateMassNonNegative():
    fc = FileContext()
    with pytest.raises(SystemExit):
        fc._ValidateMass(-1)
    # Positive mass passes
    fc._ValidateMass(0)
    fc._ValidateMass(123)

def test_ComputeCompositeMassBasic():
    fc = FileContext()
    fc.SetLOC(100)
    fc.SetTokenCount(200)
    fc.SetASTNodeCount(50)

    # Weights must sum to 1.0
    mass = fc.ComputeCompositeMass(w_loc=0.2, w_tokens=0.4, w_ast=0.4)
    expected = 0.2*log1p(100) + 0.4*log1p(200) + 0.4*log1p(50)
    assert isclose(mass, expected, rel_tol=FLOAT_EPSILON)

def test_ComputeCompositeMassInvalidWeights():
    fc = FileContext()
    fc.SetLOC(1)
    fc.SetTokenCount(1)
    fc.SetASTNodeCount(1)
    # Weights sum to 0.0 -> Fatal
    with pytest.raises(SystemExit):
        fc.ComputeCompositeMass(w_loc=0.0, w_tokens=0.0, w_ast=0.0)

def test_ComputeCompositeMassLargeValues():
    fc = FileContext()
    fc.SetLOC(10**12)
    fc.SetTokenCount(10**12)
    fc.SetASTNodeCount(10**12)

    mass = fc.ComputeCompositeMass()
    assert mass > 0
    assert mass < float('inf')

def test_ComputeSectionScoresSums():
    fc = FileContext()
    
    # In new context, we cannot simply SetReadabilityScore.
    # We must AddSignals, and then ComputeSectionScores aggregates them.
    
    # 1. Readability: Add signals with score 10.0
    for i in range(ReadabilityMetric.COUNT):
        fc.AddReadabilitySignal(ReadabilityMetric(i), SignalContext(10.0, 1.0))
        
    # 2. Efficiency: Add signals with score 20.0
    for i in range(EfficiencyMetric.COUNT):
        fc.AddEfficiencySignal(EfficiencyMetric(i), SignalContext(20.0, 1.0))
        
    # 3. Maintainability: Add signals with score 30.0
    for i in range(MaintainabilityMetric.COUNT):
        fc.AddMaintainabilitySignal(MaintainabilityMetric(i), SignalContext(30.0, 1.0))

    # Define Uniform weights for testing
    r_weights = [1/ReadabilityMetric.COUNT]*ReadabilityMetric.COUNT
    e_weights = [1/EfficiencyMetric.COUNT]*EfficiencyMetric.COUNT
    m_weights = [1/MaintainabilityMetric.COUNT]*MaintainabilityMetric.COUNT

    fc.ComputeSectionScores(r_weights, e_weights, m_weights)

    # Expected results (Weighted Average)
    # Since all signals in a section are identical (e.g. 10.0), average is 10.0
    assert isclose(fc.GetSectionScore(Section.READABILITY), 10.0, rel_tol=FLOAT_EPSILON)
    assert isclose(fc.GetSectionScore(Section.EFFICIENCY), 20.0, rel_tol=FLOAT_EPSILON)
    assert isclose(fc.GetSectionScore(Section.MAINTAINABILITY), 30.0, rel_tol=FLOAT_EPSILON)

# ---------------------------------------------------------------------

# vvv ProjectContext Tests vvv
def test_ProjectFinalScoreEmpty():
    pc = ProjectContext(["file1.py"])
    # No file_outputs appended
    score = pc.ComputeFinalScore([0.4, 0.3, 0.3])
    assert score == 0.0
    assert pc._final_score == 0.0

def test_ProjectFinalScoreSingleFile():
    pc = ProjectContext(["file1.py"])
    
    # Setup File
    fc = FileContext("file1.py")
    fc.SetLOC(100)
    fc.SetTokenCount(200)
    fc.SetASTNodeCount(50)
    
    # Add perfect signals so internal ComputeSectionScores results in 100.0
    _PopulatePerfectSignals(fc)

    # Inject into list
    pc._file_outputs.append(fc)

    # Valid section weights summing to 1.0
    section_weights = [0.4, 0.3, 0.3]
    final_score = pc.ComputeFinalScore(section_weights)

    # Since file scores are 100 across the board:
    # Final = 0.4(100) + 0.3(100) + 0.3(100) = 100.0
    assert isclose(final_score, 100.0, rel_tol=FLOAT_EPSILON)
    assert isclose(pc._final_score, 100.0, rel_tol=FLOAT_EPSILON)

def test_ProjectFinalScoreMultipleFiles_WeightedMass():
    """
    Since ProjectContext enforces internal weights, we test
    aggregation by using one 0-score file and one 100-score file.
    """
    pc = ProjectContext(["f1.py", "f2.py"])
    
    # --- File 1: Small Mass, Score 0 ---
    fc1 = FileContext("f1.py")
    fc1.SetLOC(10)
    fc1.SetTokenCount(20)
    fc1.SetASTNodeCount(5)
    # No signals -> All scores 0.0

    # --- File 2: Large Mass, Score 100 ---
    fc2 = FileContext("f2.py")
    fc2.SetLOC(1000)
    fc2.SetTokenCount(2000)
    fc2.SetASTNodeCount(500)
    _PopulatePerfectSignals(fc2)

    pc._file_outputs = [fc1, fc2]

    section_weights = [0.4, 0.3, 0.3]
    final_score = pc.ComputeFinalScore(section_weights)

    # Validation:
    # Mass1 is small (~1.5). Mass2 is large (~8.0).
    # The score should be weighted heavily towards FC2 (100.0).
    # It should be significantly > 0 but < 100.
    assert final_score > 70.0
    assert final_score < 100.0

def test_ProjectFinalScoreWithLargeFile():
    pc = ProjectContext(["large_file.py"])
    
    fc = FileContext("large_file.py")
    fc.SetLOC(10**12)
    fc.SetTokenCount(10**12)
    fc.SetASTNodeCount(10**12)
    
    # Populate signals so scores are non-zero
    _PopulatePerfectSignals(fc)

    pc._file_outputs.append(fc)

    section_weights = [0.4, 0.3, 0.3]
    final_score = pc.ComputeFinalScore(section_weights)

    assert isclose(final_score, 100.0, rel_tol=FLOAT_EPSILON)

def test_ProjectFinalScoreMultipleLargeFiles():
    pc = ProjectContext(["file1.py", "file2.py"])

    for fname in ["file1.py", "file2.py"]:
        fc = FileContext(fname)
        fc.SetLOC(10**12)
        fc.SetTokenCount(10**12)
        fc.SetASTNodeCount(10**12)
        
        # Populate perfect signals
        _PopulatePerfectSignals(fc)
        
        pc._file_outputs.append(fc)

    section_weights = [0.4, 0.3, 0.3]
    final_score = pc.ComputeFinalScore(section_weights)

    assert isclose(final_score, 100.0, rel_tol=FLOAT_EPSILON)

def test_ComputeFinalScoreInvalidWeightsLength():
    pc = ProjectContext(["file.py"])
    with pytest.raises(SystemExit):
        pc.ComputeFinalScore([0.5, 0.5])  # length != Section.COUNT

def test_ComputeFinalScoreInvalidWeightsSum():
    pc = ProjectContext(["file.py"])
    with pytest.raises(SystemExit):
        pc.ComputeFinalScore([0.5, 0.5, 0.5])  # sum != 1.0 (Sum=1.5)