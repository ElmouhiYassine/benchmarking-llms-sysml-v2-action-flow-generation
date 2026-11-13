import pytest

from scripts import prepare_eval_set


def row(wid):
    return {"origin": wid, "detailed_description": f"Description {wid}",
            "sysml_model": f"package {wid} {{}}", "user_prompt": ""}


def test_fresh_random_sample_excludes_old_and_corpus(monkeypatch):
    monkeypatch.setattr(prepare_eval_set, "overlap_audit",
                        lambda rows, corpus, threshold:
                        {r["origin"]: {} for r in rows if r["origin"] == "corpus"})
    monkeypatch.setattr(prepare_eval_set, "exclude_test_leakage",
                        lambda corpus, tests, threshold: (corpus, []))
    pool = [row(wid) for wid in ["old", "corpus", "a", "b", "c", "d"]]
    args = dict(size=3, seed=43, threshold=0.8)
    sample, _ = prepare_eval_set.sample_rows(pool, [], {"old"}, **args)
    assert len(sample) == 3
    assert not {"old", "corpus"} & {r["origin"] for r in sample}
    assert prepare_eval_set.sample_rows(pool, [], {"old"}, **args)[0] == sample


def test_insufficient_pool_fails(monkeypatch):
    monkeypatch.setattr(prepare_eval_set, "overlap_audit", lambda *args: {})
    with pytest.raises(ValueError, match="Insufficient"):
        prepare_eval_set.sample_rows([row("old")], [], {"old"},
                                    size=2, seed=43, threshold=0.8)


def test_duplicate_ids_fail():
    with pytest.raises(ValueError, match="duplicate"):
        prepare_eval_set.sample_rows([row("a"), row("a")], [], set(),
                                    size=1, seed=43, threshold=0.8)
