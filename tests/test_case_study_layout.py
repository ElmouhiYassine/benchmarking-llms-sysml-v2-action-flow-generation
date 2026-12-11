import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_case_study_workflows_are_canonical_and_not_duplicated(monkeypatch):
    base = load_script("run_case_study", ROOT / "case_study/run_case_study.py")
    monkeypatch.setitem(sys.modules, "run_case_study", base)
    advanced = load_script(
        "run_advanced_case_study", ROOT / "case_study/advanced/run_advanced_case_study.py"
    )
    for study in (base, advanced):
        assert not (study.HERE / "workflows_corrected").exists()
        for _, _, stem in study.CASES:
            text = (study.WORKFLOWS / f"{stem}.sysml").read_text(encoding="utf-8")
            corrected, corrections = base.correct_syntax(text)
            assert not corrections
            assert corrected == text
