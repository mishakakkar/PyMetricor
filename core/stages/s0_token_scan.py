# My stuff
from core.interface import BasePipelineStage
from core.context   import FileContext, SignalContext
from core.enums     import ReadabilityMetric
from utils.math     import ShannonEntropyFromCounts

# Python stuff
from collections    import Counter
from typing         import List, Optional, Set, TextIO, Tuple, override
from math           import exp, tanh
import tokenize
import statistics

class S0TokenScan(BasePipelineStage):
    '''
    Stage 0 - Pure lexical analysis.

    Metrics Handled:
    - LINE_LENGTH_DISTRIBUTION
        - Average excess per line (Mean Squared Error)
        - Penalizes 'extreme' outliers (e.g: 140 chars) significantly more than minor overflows
    - INDENTATION_STABILITY
        - Number of indentation levels used
        - Mixed indentation detection (tabs vs spaces)
        - Inconsistent indent width (e.g. 2 vs 4 spaces)
    - COMMENT_DOC_DENSITY
        - Relative Squared Error against ideal comment ratio
        - Tolerance for acceptable deviation
        - Heavy penalty for 'Ghost code' (0% comments) or 'Comment noise' (say > 30%)
    - BLANK_LINE_RHYTHM
        - Quadratic penalty for excessive vertical gaps (e.g: > 2 blank lines)
        - Adaptive mode detection
        - Variance penalty for inconsistent rhythm (noise around the mode)
    - STRING_FORMATTING_CONSISTENCY
        - f-string usage count via Shannon Entropy
    '''

    __slots__ = (
        "_preferred_line_length",
        "_ideal_comment_ratio",
        "_max_acceptable_indent_level",
        "_ignore_token_types",
        "_max_blank_lines",

        "_k_line_length",
        "_k_indent_stability",
        "_k_blank_rhythm",
        "_k_string_consistency",
    )

    def __init__(self) -> None:
        super().__init__()

        # vvv Defaults vvv
        self._preferred_line_length: int       = 120
        self._ideal_comment_ratio: float       = 0.10
        self._comment_ratio_tolerance: float   = 0.035
        self._max_acceptable_indent_level: int = 4
        self._max_blank_lines: int             = 2

        # vvv Sensitivity Coefficients (Higher the harsher) vvv
        self._k_line_length: float        = 0.01
        self._k_comment_density: float    = 4.5
        self._k_indent_stability: float   = 1.0
        self._k_blank_rhythm: float       = 0.15
        self._k_string_consistency: float = 3.0

        # vvv Internals vvv
        self._ignore_token_types: Set[int] = {
            tokenize.ENCODING,
            tokenize.ENDMARKER,
            tokenize.NL,       # Non-significant newline
        }

    # vvv Internal Functions vvv
    def _ScanLines(self, fh: TextIO) \
        -> Tuple[int, int, int, List[int], List[int], Counter[str], List[int], int]:
        '''
        First pass: Raw line processing. Basic metrics extracted.
        '''
        # vvv Accumulators vvv
        loc: int           = 0
        blank_lines: int   = 0
        hash_comments: int = 0

        line_lengths: List[int] = []
        blank_runs: List[int]   = []
        cur_blank_run: int      = 0

        prev_indent: int                  = 0
        max_indent_depth: int             = 0
        indent_char_counter: Counter[str] = Counter()
        indent_delta_list: List[int]      = []

        # Reset the file cursor
        fh.seek(0)

        # Process file line by line
        for line in fh:
            loc += 1

            raw: str = line.rstrip("\n")
            s: str   = raw.strip()

            # Blank line detection
            if not s:
                blank_lines += 1
                cur_blank_run += 1
                continue

            # End of a blank run
            if cur_blank_run:
                blank_runs.append(cur_blank_run)
                cur_blank_run = 0

            # Hash comment detection
            if s.startswith("#"):
                hash_comments += 1
                continue

            # Physical line length
            raw_line_length: int = len(raw)
            line_lengths.append(raw_line_length)

            # Indentation Analysis
            # 'indent' is the physical width (len of leading whitespace)
            indent: int = raw_line_length - len(s)
            
            # Count individual indentation characters (tabs vs spaces)
            if indent:
                indent_char_counter.update(raw[:indent])
                if indent > max_indent_depth:
                    max_indent_depth = indent

            # Delta tracking for consistency
            if indent != prev_indent:
                indent_delta_list.append(indent - prev_indent)
                prev_indent = indent

        # Capture trailing blank run
        if cur_blank_run:
            blank_runs.append(cur_blank_run)

        return (
            loc,
            blank_lines,
            hash_comments,
            line_lengths,
            blank_runs,
            indent_char_counter,
            indent_delta_list,
            max_indent_depth,
        )

    def _CalculateIndentConsistency(self, deltas: List[int]) -> Tuple[float, float]:
        '''
        Calculates indentation consistency score and detects the base step.
        Returns: (Penalty [0.0 - 1.0], Detected Step Size [float])
        '''
        valid_moves: List[int] = [c for c in deltas if c != 0]

        # Default assumption if no indentation exists
        if not valid_moves:
            return 0.0, 4.0

        increments: List[int] = [c for c in valid_moves if c > 0]
        step: float = 0

        # Use 'Median' of increments / decrements to ignore outliers like +16 jumps
        if increments:
            step = max(1.0, round(statistics.median(increments)))
        else:
            step = max(1.0, round(statistics.median(abs(c) for c in valid_moves)))

        squared_errors: List[float] = []

        for vm in valid_moves:
            # Increment: Must match step exactly
            if vm > 0:
                error: float = abs(vm - step) / step
                squared_errors.append(error * error)

            # Decrement: Must be divisible by step
            else:
                abs_vm: int         = abs(vm)
                remainder: float    = abs_vm % step
                dist_to_sync: float = min(remainder, step - remainder)
                
                error = dist_to_sync / step
                squared_errors.append(error * error)

        if not squared_errors:
            return 0.0, step

        # Mean Squared Error
        mse: float = sum(squared_errors) / len(squared_errors)
        
        # Tanh with 2.0 multiplier:
        #   Small errors (mse < 0.1) -> Score < 0.2
        #   Large errors (mse > 1.0) -> Score > 0.96
        score: float = tanh(mse * 2.0)
        
        return round(score, 3), step

    # vvv Main Function vvv
    @override
    def Run(self, ctx: FileContext) -> bool:
        fh: Optional[TextIO] = ctx.file_handle
        if fh is None:
            return False

        # vvv Line Scans vvv
        (
            loc,
            blank_lines,
            hash_comments,
            line_lengths,
            blank_runs,
            indent_char_counter,
            indent_delta_list,
            max_indent_depth,
        ) = self._ScanLines(fh)

        # vvv Token Scans vvv
        token_count: int         = 0
        fmt_counts: Counter[str] = Counter()

        # Reset the file cursor
        fh.seek(0)

        for t in tokenize.generate_tokens(fh.readline):
            if t.type in self._ignore_token_types:
                continue

            token_count += 1

            # For Python 3.10+
            if t.type == tokenize.STRING:
                s = t.string
                if (
                    s.startswith(('f', 'F')) or 
                    s.startswith(('fr', 'Fr', 'fR', 'FR', 'rf', 'rF', 'Rf', 'RF'))
                ):
                    fmt_counts["f"] += 1
            
            # For Python 3.12+
            elif hasattr(tokenize, "FSTRING_START"):
                 if t.type == tokenize.FSTRING_START:
                    fmt_counts["f"] += 1

        ctx.SetLOC(loc)
        ctx.SetTokenCount(token_count)

        # vvv Readability Metrics vvv
        #   LINE_LENGTH_DISTRIBUTION
        lld_penalty: float = 0.0
        if line_lengths:
            # Square the excess to punish large outliers heavily
            squared_excess = [max(0, l - self._preferred_line_length) ** 2 for l in line_lengths]

            # Mean Squared Error
            mse = sum(squared_excess) / len(line_lengths)

            # Normalize by multiplying 'mse' by sensitivity factor to scale it reasonably
            lld_penalty = mse * self._k_line_length

        ctx.AddReadabilitySignal(
            ReadabilityMetric.LINE_LENGTH_DISTRIBUTION,
            SignalContext(max(0.0, 100.0 * exp(-lld_penalty)), 1.0)
        )

        #   INDENTATION_STABILITY
        is_score: float = 0.0
        if indent_char_counter:
            char_entropy: float = ShannonEntropyFromCounts(indent_char_counter)
            step_penalty, step_size = self._CalculateIndentConsistency(indent_delta_list)

            # Calculate actual levels deep (e.g: 20 spaces / 4 step = 5 levels)
            current_level_depth: float = max_indent_depth / step_size
            
            depth_penalty: float = 0.0
            
            # Linear penalty for every level exceeding the max
            if current_level_depth > self._max_acceptable_indent_level:
                excess_depth: float = current_level_depth - self._max_acceptable_indent_level
                depth_penalty = excess_depth / self._max_acceptable_indent_level

            # Apply sensitivity to the combined stability score
            is_score = (char_entropy + step_penalty + depth_penalty) * self._k_indent_stability

        ctx.AddReadabilitySignal(
            ReadabilityMetric.INDENTATION_STABILITY,
            SignalContext(max(0.0, 100.0 * exp(-is_score)), 1.0)
        )

        #   HASH_COMMENT_DENSITY
        hcd_penalty: float = 100.0
        if hash_comments > 0:
            total_non_blank: int = loc - blank_lines
            actual_ratio: float = hash_comments / total_non_blank

            # Calculate the raw distance from the ideal
            raw_deviation: float = abs(actual_ratio - self._ideal_comment_ratio)

            # If we are within the tolerance, the deviation becomes 0.0
            effective_deviation: float = max(0.0, raw_deviation - self._comment_ratio_tolerance)

            # Quadratic penalty
            if effective_deviation > 0:
                # We divide effective by the ideal to see how bad the miss is relative to our goal
                relative_miss: float = effective_deviation / self._ideal_comment_ratio
                hcd_penalty = (relative_miss ** 2) * self._k_comment_density
            # No penalty
            else:
                hcd_penalty = 0.0

        ctx.AddReadabilitySignal(
            ReadabilityMetric.COMMENT_DENSITY,
            SignalContext(max(0.0, 100.0 * exp(-hcd_penalty)), 1.0)
        )

        #   BLANK_LINE_RHYTHM
        blr_score: float = 100.0
        if blank_runs:
            excess_penalty: float = 0.0
            sane_gaps: List[int]  = []

            for gap in blank_runs:
                if gap > self._max_blank_lines:
                    # Quadratic penalty
                    excess_gap: int = gap - self._max_blank_lines
                    excess_penalty += (excess_gap ** 2)
                    sane_gaps.append(self._max_blank_lines)
                else:
                    sane_gaps.append(gap)

            counts = Counter(sane_gaps)
            modes = [m[0] for m in counts.most_common(2)]
            
            noise_penalty: float = 0.0
            if modes:
                for gap in sane_gaps:
                    dist = min(abs(gap - m) for m in modes)
                    # Square the distance to punish 'rhythm breakers'
                    noise_penalty += (dist ** 2)

            avg_excess: float = excess_penalty / len(blank_runs)
            avg_noise: float  = noise_penalty / len(blank_runs)

            blr_score = (avg_excess + avg_noise) * self._k_blank_rhythm

        ctx.AddReadabilitySignal(
            ReadabilityMetric.BLANK_LINE_RHYTHM,
            SignalContext(max(0.0, 100.0 * exp(-blr_score)), 1.0)
        )

        #   STRING_FORMATTING_CONSISTENCY
        sfc_score: float = 0.0
        if fmt_counts:
            sfc_score = ShannonEntropyFromCounts(fmt_counts) * self._k_string_consistency

        ctx.AddReadabilitySignal(
            ReadabilityMetric.STRING_FORMATTING_CONSISTENCY,
            SignalContext(max(0.0, 100.0 * exp(-sfc_score)), 1.0)
        )

        return True