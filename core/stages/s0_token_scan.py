# My stuff
from core.interface import BasePipelineStage
from core.context   import FileContext, SignalContext
from core.error     import ErrorContext, ErrorKind
from core.enums     import ReadabilityMetric
from utils.math     import ShannonEntropyFromCounts
from config         import Config, ConfigNamespace

# Python stuff
from io             import StringIO
from collections    import Counter
from typing         import List, Set, Tuple, override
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
        "_ignore_token_types",
        "_max_blank_lines",

        "_k_line_length",
        "_k_indent_stability",
        "_k_blank_rhythm",
    )

    def __init__(self) -> None:
        super().__init__()

        # Global config
        self._readability_tuning: ConfigNamespace = Config().metrics.tuning.readability

        # vvv Thresholds vvv
        self._preferred_line_length: int     = self._readability_tuning.thresholds.preferred_line_length
        self._ideal_comment_ratio: float     = self._readability_tuning.thresholds.ideal_comment_ratio
        self._comment_ratio_tolerance: float = self._readability_tuning.thresholds.comment_ratio_tolerance
        self._max_blank_lines: int           = self._readability_tuning.thresholds.max_blank_lines
        self._blank_lines_tolerance: int     = self._readability_tuning.thresholds.blank_lines_tolerance

        # vvv Sensitivity Coefficients (Higher the harsher) vvv
        self._k_line_length: float        = self._readability_tuning.sensitivity.line_length
        self._k_indent_stability: float   = self._readability_tuning.sensitivity.indent_stability
        self._k_comment_density: float    = self._readability_tuning.sensitivity.comment_density
        self._k_blank_rhythm: float       = self._readability_tuning.sensitivity.blank_rhythm

        # vvv Internals vvv
        self._ignore_token_types: Set[int] = {
            tokenize.ENCODING,
            tokenize.ENDMARKER,
            tokenize.NL,       # Non-significant newline
        }

    # vvv Internal Functions vvv
    def _ScanLines(self, source: str) \
        -> Tuple[int, int, int, List[int], List[int], Counter[str], List[int]]:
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
        indent_char_counter: Counter[str] = Counter()
        indent_delta_list: List[int]      = []

        in_docstring: bool = False
        doc_delimiter: str = ""

        # Process file line by line
        for line in source.splitlines():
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

            # Docstring state check
            inside_docstring_body: bool = in_docstring
            for delim in ["'''", "'''"]:
                if delim in s:
                    # Closing existing docstring
                    if in_docstring and doc_delimiter == delim:
                        if s.count(delim) % 2 != 0:
                            in_docstring = False
                            doc_delimiter = ""
                    # Opening new docstring
                    elif not in_docstring:
                        if s.count(delim) % 2 != 0:
                            in_docstring = True
                            doc_delimiter = delim
                            # Start line is structural, do not skip its indent
                            inside_docstring_body = False

            # Physical line length
            raw_line_length: int = len(raw)
            line_lengths.append(raw_line_length)

            # Indentation Analysis (Skipped if inside docstring body)
            if not inside_docstring_body:
                # 'indent' is the physical width (len of leading whitespace)
                indent: int = raw_line_length - len(s)
                
                # Count individual indentation characters (tabs vs spaces)
                if indent:
                    indent_char_counter.update(raw[:indent])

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
        )

    def _CalculateIndentConsistency(self, deltas: List[int]) -> float:
        '''
        Calculates indentation consistency score and detects the base step.
        Returns penalty [0.0 - 1.0]
        '''
        valid_moves: List[int] = [c for c in deltas if c != 0]

        # Default assumption if no valid moves exists
        if not valid_moves:
            return 0.0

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
            return 0.0

        # Mean Squared Error
        mse: float = sum(squared_errors) / len(squared_errors)
        
        # Tanh with 2.0 multiplier:
        #   Small errors (mse < 0.1) -> Score < 0.2
        #   Large errors (mse > 1.0) -> Score > 0.96
        score: float = tanh(mse * 2.0)
        
        return round(score, 3)

    # vvv Main Function vvv
    @override
    def Run(self, ctx: FileContext) -> bool:
        # All file checks are done before invoking stages
        source: str = ctx.file_data # type: ignore

        # vvv Line Scans vvv
        (
            loc,
            blank_lines,
            hash_comments,
            line_lengths,
            blank_runs,
            indent_char_counter,
            indent_delta_list
        ) = self._ScanLines(source)

        # vvv Token Scans vvv
        token_count: int = 0

        # Tokenize requires a 'readline' like interface, 'StringIO' provides this
        stream: StringIO = StringIO(source)
        try:
            for t in tokenize.generate_tokens(stream.readline):
                if t.type in self._ignore_token_types:
                    continue
                token_count += 1

        # Add errors to file context for upstream reporting
        except tokenize.TokenError as e:
            ctx.AddError(ErrorContext(
                kind    = ErrorKind.FILE,
                message = f"{str(e)}",
                file    = ctx.file_path,
                stage   = "S0TokenScan"
            ))
            return False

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
            step_penalty: float = self._CalculateIndentConsistency(indent_delta_list)

            # Apply sensitivity to the combined stability score
            is_score = (char_entropy + step_penalty) * self._k_indent_stability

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
        # Naive check to allow 0 blank spaces for very simple code
        blr_score: float = 100.0 if loc > self._blank_lines_tolerance else 0.0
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

        return True