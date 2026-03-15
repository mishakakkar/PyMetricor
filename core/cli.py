# My stuff
from .context import FileContext, ProjectContext

# Python stuff
from typing   import Any, Dict, List, Tuple
import os
import sys
import json

# vvv Constants vvv
_BOLD: str   = "\033[1m"
_DIM: str    = "\033[2m"
_RED: str    = "\033[91m"
_YELLOW: str = "\033[93m"
_GREEN: str  = "\033[92m"
_CYAN: str   = "\033[96m"
_WHITE: str  = "\033[97m"
_RESET: str  = "\033[0m"

_BAR_WIDTH: int = 26

_W: int        = 64
_RULE_FAT: str = "━" * _W

# vvv Flags vvv
_use_color: bool = True

def SetColorEnabled(enabled: bool) -> None:
    global _use_color
    _use_color = enabled

def _C(code: str, text: str) -> str:
    return f"{code}{text}{_RESET}" if _use_color else text

def _ScoreColor(score: float) -> str:
    if score >= 75: return _GREEN
    if score >= 50: return _YELLOW
    return _RED

# vvv Score Rendering vvv
def _Bar(score: float, colored: bool = True) -> str:
    filled: int = round(max(0.0, min(100.0, score)) / 100 * _BAR_WIDTH)
    bar: str    = "█" * filled + "░" * (_BAR_WIDTH - filled)

    if colored and _use_color:
        return f"{_ScoreColor(score)}{bar}{_RESET}"

    return bar

def _Score(score: float, width: int = 5) -> str:
    s: str = f"{score:{width}.1f}"
    return _C(_ScoreColor(score), s) if _use_color else s

def _Warn(score: float) -> str:
    if score < 50:
        return _C(_RED + _BOLD, " ⚠")

    return ""

# vvv Layout vvv
def _Header(text: str) -> None:
    print(_C(_BOLD, _RULE_FAT))
    print(_C(_BOLD, f"  {text}"))
    print(_C(_BOLD, _RULE_FAT))

def _SectionRow(label: str, score: float, label_w: int = 17) -> str:
    return (
        f"  {_C(_WHITE, label.ljust(label_w))}"
        f"  {_Score(score)}"
        f"  {_Bar(score)}"
        f"{_Warn(score)}"
    )

def _MetricRow(label: str, score: float, note: str = "", label_w: int = 30) -> str:
    note_str: str = _C(_DIM, f"  ← {note}") if note else ""
    return (
        f"  {label.ljust(label_w)}"
        f"  {_Score(score)}"
        f"  {_Bar(score)}"
        f"{_Warn(score)}"
        f"{note_str}"
    )

# vvv Progress (written to stderr so --json stays clean on stdout) vvv
def PrintProgress(current: int, total: int, filepath: str) -> None:
    bar_w: int  = 22
    filled: int = round(current / total * bar_w) if total else 0
    bar: str    = "█" * filled + "░" * (bar_w - filled)
    name: str   = os.path.basename(filepath)

    if len(name) > 32:
        name = "…" + name[-31:]

    line: str = f"  [{bar}] {current}/{total}  {_C(_DIM, name)}"

    sys.stderr.write(f"\r\033[2K{line}" if _use_color else f"\r{line:<70}")

    if current == total:
        sys.stderr.write("\n")

    sys.stderr.flush()


# vvv Main Results Printer vvv
def PrintResults(
    ctx:             ProjectContext,
    final_score:     float,
    section_weights: List[float],
    section_names:   List[str],
    depth:           int,
    top_metrics:     int,
) -> None:
    """
    Print the full results panel:
      - Header with file/error counts
      - Overall score + section breakdown
      - Worst N files with per-section breakdown
      - Top M globally worst metrics
    """
    files: List[FileContext] = ctx.GetFileOutputs()
    file_count: int          = len(files)
    error_count: int         = sum(1 for f in files if f.HasErrors())

    # Header
    parts: List[str] = [_C(_CYAN + _BOLD, "PyMetricor")]
    parts.append(f"{file_count} file{'s' if file_count != 1 else ''}")

    if error_count:
        parts.append(_C(_RED, f"{error_count} error{'s' if error_count != 1 else ''}"))

    if ctx.aborted_analysis:
        parts.append(_C(_RED + _BOLD, "ABORTED"))

    print()
    _Header("  ·  ".join(parts))
    print()

    # Overall score
    print(
        f"  {_C(_BOLD, 'Score')}"
        f"  {_C(_ScoreColor(final_score) + _BOLD, f'{final_score:.1f} / 100')}"
        f"  {_Bar(final_score)}"
        f"{_Warn(final_score)}"
    )
    print()

    # Section breakdown (average across all files)
    n_sections: int = len(section_names)
    section_avgs: List[float] = [
        sum(f.GetSectionScore(i) for f in files) / max(file_count, 1)
        for i in range(n_sections)
    ]

    for i, (name, avg) in enumerate(zip(section_names, section_avgs)):
        if section_weights[i] > 0:
            print(_SectionRow(name.capitalize(), avg))

    print()

    # Worst N files
    if file_count == 0:
        return

    # Compute per-file total score using section weights
    def _FileScore(f: FileContext) -> float:
        return sum(f.GetSectionScore(i) * section_weights[i] for i in range(n_sections))

    ranked_files: List[FileContext] = sorted(files, key=_FileScore)
    worst_files: List[FileContext]  = ranked_files[:depth]
    shown_depth: int                = min(depth, len(worst_files))

    _Header(f"  {shown_depth} WORST FILE{'S' if shown_depth != 1 else ''}")
    print()

    for rank, fc in enumerate(worst_files, 1):
        file_score: float = _FileScore(fc)
        rel_path: str     = _RelPath(fc.file_path)

        # Truncate long paths from the left
        if len(rel_path) > 45:
            rel_path = "…" + rel_path[-44:]

        score_str: str = _C(_ScoreColor(file_score) + _BOLD, f"{file_score:.1f}")

        print(f"  {_C(_BOLD, f'#{rank}')}  {rel_path.ljust(46)}  {score_str}")

        # Show all 4 sections sorted worst → best
        sections: List[Tuple[str, float]] = sorted(
            [(section_names[i], fc.GetSectionScore(i)) for i in range(n_sections)],
            key=lambda x: x[1],
        )

        for sec_name, sec_score in sections:
            print(_SectionRow(f"    {sec_name.lower()}", sec_score, label_w=21))

        print()

    # Worst metrics (averaged across all files)
    # Build: metric_name -> (avg_score, worst_file_path, worst_score)
    metric_totals: Dict[str, List[float]] = {}
    metric_worst:  Dict[str, Tuple[float, str]] = {}  # (worst_score, path)

    for fc in files:
        for metric_name, score in fc.GetAllMetricScores():
            metric_totals.setdefault(metric_name, []).append(score)
            prev_worst, _ = metric_worst.get(metric_name, (999.0, ""))

            if score < prev_worst:
                metric_worst[metric_name] = (score, _RelPath(fc.file_path))

    metric_avgs: List[Tuple[str, float, str]] = []
    for name, scores in metric_totals.items():
        avg  = sum(scores) / len(scores)
        _, worst_file = metric_worst.get(name, (0.0, ""))
        metric_avgs.append((name, avg, worst_file))

    metric_avgs.sort(key=lambda x: x[1])
    shown: List[Tuple[str, float, str]] = metric_avgs[:top_metrics]

    _Header(f"  {len(shown)} WORST METRICS  (avg across all files)")
    print()

    for metric_name, avg, worst_file in shown:
        note: str = os.path.basename(worst_file) if worst_file else ""
        print(_MetricRow(metric_name.lower(), avg, note))

    print()

# vvv JSON Output vvv
def PrintJSON(
    ctx:             ProjectContext,
    final_score:     float,
    section_weights: List[float],
    section_names:   List[str],
) -> None:
    files: List[FileContext] = ctx.GetFileOutputs()
    n_sections: int          = len(section_names)

    def _FileScore(f: FileContext) -> float:
        return sum(f.GetSectionScore(i) * section_weights[i] for i in range(n_sections))

    file_data: List[Dict[str, Any]] = []

    for fc in files:
        file_data.append({
            "path":     fc.file_path,
            "score":    round(_FileScore(fc), 2),
            "sections": {
                section_names[i]: round(fc.GetSectionScore(i), 2)
                for i in range(n_sections)
            },
            "metrics": {
                name: round(score, 2)
                for name, score in fc.GetAllMetricScores()
            },
            "errors": fc.HasErrors(),
        })

    # Global metric averages
    metric_totals: Dict[str, List[float]] = {}
    for fc in files:
        for name, score in fc.GetAllMetricScores():
            metric_totals.setdefault(name, []).append(score)

    metric_avgs: Dict[str, float] = {
        name: round(sum(scores) / len(scores), 2)
        for name, scores in metric_totals.items()
    }

    output: Dict[str, Any] = {
        "score":          round(final_score, 2),
        "aborted":        ctx.aborted_analysis,
        "file_count":     len(files),
        "error_count":    sum(1 for f in files if f.HasErrors()),
        "section_averages": {
            section_names[i]: round(
                sum(f.GetSectionScore(i) for f in files) / max(len(files), 1), 2
            )
            for i in range(n_sections)
        },
        "metric_averages": metric_avgs,
        "files":          sorted(file_data, key=lambda x: x["score"]),
    }

    print(json.dumps(output, indent=2))


# vvv Helpers vvv
def _RelPath(path: str) -> str:
    """Return path relative to cwd if possible, otherwise absolute."""
    try:
        return os.path.relpath(path)
    except ValueError:
        return path