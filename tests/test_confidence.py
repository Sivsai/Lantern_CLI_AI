from lantern.confidence import gate_tool_call, Confidence


def test_read_only_tools_never_need_human():
    for name, args in [
        ("list_files", {"path": "."}),
        ("search_files", {"query": "coastal"}),
        ("read_file", {"path": "notes/a.md"}),
    ]:
        decision = gate_tool_call(name, args)
        assert decision.needs_human is False
        assert decision.level == Confidence.NONE


def test_write_new_file_does_not_need_human():
    decision = gate_tool_call("write_file", {"path": "out/new.md", "overwrite": False})
    assert decision.needs_human is False


def test_write_overwrite_always_needs_human():
    decision = gate_tool_call("write_file", {"path": "out/existing.md", "overwrite": True})
    assert decision.needs_human is True
    assert decision.level == Confidence.HIGH


def test_move_always_needs_human():
    decision = gate_tool_call("move_file", {"src": "a.md", "dst": "b.md"})
    assert decision.needs_human is True
    assert decision.level == Confidence.HIGH


def test_delete_always_needs_human():
    decision = gate_tool_call("delete_file", {"path": "a.md"})
    assert decision.needs_human is True
    assert decision.level == Confidence.HIGH


def test_policy_disallowed_forces_human_even_for_read_tool():
    verdict = {"allowed": False, "requires_human": False, "explanation": "Embargoed."}
    decision = gate_tool_call("write_file", {"path": "out/x.md", "overwrite": False}, policy_verdict=verdict)
    assert decision.needs_human is True
    assert decision.level == Confidence.HIGH
    assert "Embargoed" in decision.reason


def test_policy_requires_human_flag_forces_human():
    verdict = {"allowed": True, "requires_human": True, "explanation": "Needs sign-off."}
    decision = gate_tool_call("write_file", {"path": "out/x.md"}, policy_verdict=verdict)
    assert decision.needs_human is True


def test_policy_allowed_with_conditions_does_not_force_human_on_creation():
    verdict = {"allowed": True, "requires_human": False, "conditions": ["cite source"], "explanation": "ok"}
    decision = gate_tool_call("write_file", {"path": "out/x.md", "overwrite": False}, policy_verdict=verdict)
    assert decision.needs_human is False
