from scripts.prepare_name_only_examples import strip_action_bodies


def test_remove_bodies_keep_names_types_outputs_and_flow():
    source = """action def W {
action receive : Step { description = "Receive"; agent = coordinator; }
action check : DecisionStep { description = "Check"; out result : Boolean; }
succession first receive then check;
if check.result then done;
}"""
    fixed = strip_action_bodies(source)
    assert "action receive : Step;" in fixed
    assert "out result : Boolean;" in fixed
    assert "description" not in fixed and "agent =" not in fixed
    assert "action def W {" in fixed
    assert "succession first receive then check;" in fixed
    assert "if check.result then done;" in fixed
    assert strip_action_bodies(fixed) == fixed


def test_original_prompt_and_target_input_are_unchanged():
    from prompts import few_shot_detailed_description as original
    from prompts import few_shot_name_only as copied
    assert original.SYSML_SYSTEM_PROMPT == copied.SYSML_SYSTEM_PROMPT
    for a, b in zip(original.FIXED_EXAMPLES, copied.FIXED_EXAMPLES):
        assert a["input"] == b["input"]
        assert b["target"] == strip_action_bodies(a["target"])
    assert original.build_prompts("TARGET", include_examples=False) == copied.build_prompts(
        "TARGET", include_examples=False)
    assert "TARGET" in copied.build_prompts("TARGET")[1]
