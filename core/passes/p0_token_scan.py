"""
Pass P0 - Token Scan (first pass of pymetricor)
Analyzes raw source tokens and simple text metrics.

This pass writes results into:
    ctx.tokens[file] = { ... per-file metrics ... }
    ctx.metrics["p0_project"] = { ... aggregated metrics ... }
"""

# Python stuff
import io
import re
import tokenize
import keyword
from   collections import Counter, defaultdict
from   statistics  import median
from   typing      import Dict, Any

# My stuff
from utils.math import Quantile, ShannonEntropyFromCounts
from utils.text import ClassifyIdentifierStyle, LeadingIndent

'''
Classes
'''
class P0TokenScan:
    def __init__(self, line_length_limit: int = 88, indent_size: int = 4, store_raw_tokens: bool = False):
        self.line_length_limit = line_length_limit
        self.indent_size       = indent_size
        self.store_raw_tokens  = store_raw_tokens
        self.version           = "p0-1.0"

    # vvv Pipeline entry vvv
    def Run(self, ctx) -> None:
        ctx.tokens = {}
        for fp in ctx.source_files:
            try:
                ctx.tokens[fp] = self._ScanFile(fp)
            except Exception as e:
                ctx.tokens[fp] = {"error": f"scan_failed: {repr(e)}"}

        ctx.metrics["p0_project"] = self._AggregateProject(ctx.tokens)

    # vvv Internal scan vvv
    def _ScanFile(self, path: str) -> Dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            txt = f.read()

        # Lines and Blanks
        # TODO: For large files however, we cannot read it at once, just try to chunk it or-
        # -use generators
        lines        = txt.splitlines()
        line_count   = len(lines)
        line_lengths = [len(l.rstrip("\n")) for l in lines]

        blank_runs = []
        cur        = 0

        for l in lines:
            if l.strip() == "":
                cur += 1
            else:
                if cur > 0:
                    blank_runs.append(cur)
                cur = 0
        
        if cur > 0:
            blank_runs.append(cur)

        runs_ge_3   = sum(1 for r in blank_runs if r >= 3)
        avg_run_len = (sum(blank_runs) / len(blank_runs)) if blank_runs else 0.0

        # Tokenize python code via builtin generator functions
        try:
            tok_list = list(tokenize.generate_tokens(io.StringIO(txt).readline))
        except Exception:
            tok_list = list(tokenize.tokenize(io.BytesIO(txt.encode("utf-8")).readline))

        # Parameters
        token_counts      = Counter()
        ident_counts      = Counter()
        comment_lines_set = set()
        numeric_literals  = Counter()
        defs_lines        = []
        func_docstrings   = 0
        class_docstrings  = 0
        module_docstring  = False
        token_seq         = []

        # Detect module docstring
        for t in tok_list:
            if t.type in (tokenize.ENCODING, tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT):
                continue
            if t.type == tokenize.STRING:
                module_docstring = True
            break

        i = 0
        total_tokens = 0
        tok_list_len = len(tok_list)

        while i < tok_list_len:
            tok      = tok_list[i]
            tok_name = tokenize.tok_name.get(tok.type, str(tok.type))
            
            total_tokens += 1
            token_counts[tok_name] += 1
            token_seq.append((tok_name, tok.string, tok.start, tok.end))

            if tok.type == tokenize.NAME:
                if not keyword.iskeyword(tok.string):
                    ident_counts[tok.string] += 1
            elif tok.type == tokenize.COMMENT:
                comment_lines_set.add(tok.start[0])
            elif tok.type == tokenize.NUMBER:
                numeric_literals[tok.string] += 1

            # Detect def/class docstrings
            if tok.type == tokenize.NAME and tok.string in ("def", "class"):
                lineno     = tok.start[0]
                indent_col = tok.start[1]
                kind       = tok.string
                defs_lines.append((lineno, indent_col, kind))
                
                j = i
                colon_idx = None
                
                while j < tok_list_len:
                    if tok_list[j].type == tokenize.OP and tok_list[j].string == ":":
                        colon_idx = j
                        break
                    j += 1
                
                if colon_idx is not None:
                    k = colon_idx + 1
                    saw_indent = False
                    
                    while k < tok_list_len:
                        tk = tok_list[k]
                        if tk.type == tokenize.INDENT:
                            saw_indent = True
                            k += 1
                            break
                        if tk.type in (tokenize.NEWLINE, tokenize.NL):
                            k += 1
                            continue
                        break
                    
                    if saw_indent:
                        while k < tok_list_len and tok_list[k].type in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT):
                            k += 1
                        if k < tok_list_len and tok_list[k].type == tokenize.STRING:
                            if kind == "def":
                                func_docstrings += 1
                            else:
                                class_docstrings += 1
            i += 1

        # Identifiers style
        case_counts = Counter()
        for name in ident_counts:
            style = ClassifyIdentifierStyle(name)
            case_counts[style] += 1

        # pep8 blank lines before defs
        pep8_sep_ok = 0
        for lineno, indent_col, kind in defs_lines:
            idx = lineno - 2
            blanks = 0
            
            while idx >= 0 and lines[idx].strip() == "":
                blanks += 1
                idx -= 1
            
            top_level = (indent_col == 0)
            ok = (blanks >= 2) if top_level else (blanks >= 1)
            if ok:
                pep8_sep_ok += 1

        # Comment blocks
        comment_lines = sorted(comment_lines_set)
        comment_blocks, prev = 0, None
        for ln in comment_lines:
            if prev is None or ln != prev + 1:
                comment_blocks += 1
            prev = ln

        # Metrics
        non_empty_non_comment = sum(
            1 for idx, l in enumerate(lines, start=1)
            if l.strip() != "" and idx not in comment_lines_set
        )
        sorted_lengths = sorted(line_lengths)
        med = median(sorted_lengths) if sorted_lengths else 0
        p90 = Quantile(sorted_lengths, 0.90)
        p99 = Quantile(sorted_lengths, 0.99)
        fraction_gt_limit = sum(1 for L in sorted_lengths if L > self.line_length_limit) / (len(sorted_lengths) or 1)

        # Indentation
        tabs = space_indented_lines = mixed_indent_lines = 0
        indent_levels = []
        for l in lines:
            if l.strip() == "":
                continue
            
            leading = LeadingIndent(l)
            if leading == "":
                indent_levels.append(0)
                continue
            
            if "\t" in leading and " " in leading:
                mixed_indent_lines += 1
            
            if "\t" in leading:
                tabs += 1
            
            if leading.replace("\t", "") != "":
                space_indented_lines += 1
            
            indent_levels.append(len(leading.expandtabs(self.indent_size)))

        irregular_jumps = sum(
            1 for a, b in zip(indent_levels, indent_levels[1:])
            if abs(b - a) % self.indent_size != 0
        )

        token_entropy      = ShannonEntropyFromCounts(token_counts)
        identifier_entropy = ShannonEntropyFromCounts(ident_counts)
        frac_defs_pep8_ok  = pep8_sep_ok / (len(defs_lines) or 1)

        res = {
            "line_count": line_count,
            "loc": non_empty_non_comment,
            "line_lengths": {"median": med, "p90": p90, "p99": p99, "fraction_gt_limit": fraction_gt_limit},
            "indent": {"tabs": tabs, "space_indented_lines": space_indented_lines, "mixed_indent_lines": mixed_indent_lines, "irregular_indent_jumps": irregular_jumps},
            "identifiers": {"total": sum(ident_counts.values()), "unique": len(ident_counts), "case_counts": dict(case_counts), "entropy": identifier_entropy},
            "tokens": {"total": total_tokens, "unique": len(token_counts), "entropy": token_entropy},
            "comments": {"comment_lines": len(comment_lines_set), "comment_blocks": comment_blocks, "comment_loc_ratio": (len(comment_lines_set) / (non_empty_non_comment or 1))},
            "docstrings": {"module": bool(module_docstring), "functions_with_doc": func_docstrings, "classes_with_doc": class_docstrings, "coverage": None},
            "blanklines": {"runs_ge_3": runs_ge_3, "avg_run_len": avg_run_len, "frac_defs_with_pep8_sep": frac_defs_pep8_ok},
            "defs": {"num_functions": sum(1 for _, _, k in defs_lines if k == 'def'), "num_classes": sum(1 for _, _, k in defs_lines if k == 'class')},
            "numeric_literals": {"count": sum(numeric_literals.values()), "unique": len(numeric_literals), "top_literals": [k for k, _ in numeric_literals.most_common(5)]},
        }

        total_defs = res["defs"]["num_functions"] + res["defs"]["num_classes"]
        ds_count = func_docstrings + class_docstrings
        res["docstrings"]["coverage"] = ds_count / (total_defs or 1)

        if self.store_raw_tokens:
            res["_raw_tokens"] = [{"type": t[0], "s": t[1], "lineno": t[2][0]} for t in token_seq]

        return res

    # vvv Project aggregation vvv
    def _AggregateProject(self, files_map: Dict[str, Any]) -> Dict[str, Any]:
        total_files   = 0
        total_loc     = 0
        accum         = defaultdict(float)
        count_per_key = defaultdict(int)

        for _, info in files_map.items():
            if not isinstance(info, dict) or info.get("error"):
                continue
            
            loc = info.get("loc", 0)
            ll  = info.get("line_lengths", {})
            
            total_files += 1
            total_loc += loc
            
            accum["fraction_gt_limit_sum"] += ll.get("fraction_gt_limit", 0) * loc
            count_per_key["loc_sum"] += loc
            accum["total_tokens"] += info.get("tokens", {}).get("total", 0)
            accum["total_identifiers"] += info.get("identifiers", {}).get("total", 0)
            accum["median_line_lengths_sum"] += ll.get("median", 0)
            count_per_key["median_count"] += 1

        return {
            "file_count": total_files,
            "total_loc": total_loc,
            "avg_median_line_length": (accum.get("median_line_lengths_sum", 0) / max(1, count_per_key.get("median_count", 0))),
            "fraction_gt_limit_weighted": (accum.get("fraction_gt_limit_sum", 0) / (count_per_key.get("loc_sum", 1))),
            "total_tokens": int(accum.get("total_tokens", 0)),
            "total_identifiers": int(accum.get("total_identifiers", 0)),
        }