'''Robustness: a bad file is recorded as an error instead of aborting the run.'''

# Python stuff
from pathlib import Path

# My stuff
from core         import Analyser, S0TokenScan, S1ASTScan
from core.context import FileContext

def _Run(tmp_path: Path, files: dict[str, str]):
    for name, src in files.items():
        (tmp_path / name).write_text(src)
    return Analyser([S0TokenScan(), S1ASTScan()]).Run([str(tmp_path)], progress_callback=lambda *_: None)

def test_mixed_tabs_and_spaces_is_a_file_error_not_a_crash(tmp_path: Path):
    ctx, has_errors = _Run(tmp_path, {"tabs.py": "if x:\n    a = 1\n\tb = 2\n", "ok.py": "y = 1\n"})
    assert has_errors
    by_name: dict[str, FileContext] = {Path(f.file_path).name: f for f in ctx.GetFileOutputs()}
    assert by_name["tabs.py"].HasErrors()
    assert not by_name["ok.py"].HasErrors()

def test_syntax_error_is_a_file_error(tmp_path: Path):
    ctx, has_errors = _Run(tmp_path, {"broken.py": "def f(:\n    pass\n"})
    assert has_errors and ctx.GetFileOutputs()[0].HasErrors()

def test_non_utf8_file_does_not_abort(tmp_path: Path):
    (tmp_path / "latin1.py").write_bytes("s = 'caf\xe9'\n".encode("latin-1"))
    ctx, _ = Analyser([S0TokenScan(), S1ASTScan()]).Run([str(tmp_path)], progress_callback=lambda *_: None)
    assert len(ctx.GetFileOutputs()) == 1

def test_empty_file_is_skipped_cleanly(tmp_path: Path):
    ctx, has_errors = _Run(tmp_path, {"empty.py": ""})
    assert not has_errors
