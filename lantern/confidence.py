

from enum import Enum


class Confidence(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


DESTRUCTIVE_TOOLS = {"write_file", "move_file", "delete_file"}


class GateDecision:
    def __init__(self, needs_human: bool, level: Confidence, reason: str):
        self.needs_human = needs_human
        self.level = level
        self.reason = reason

    def __repr__(self):
        return f"GateDecision(needs_human={self.needs_human}, level={self.level.value}, reason={self.reason!r})"


def gate_tool_call(tool_name: str, args: dict, policy_verdict: dict | None = None) -> GateDecision:
    """
    Decide whether a specific tool call needs a human before it runs.

    Hard rules, in priority order (none of these can be downgraded by
    the model's own stated confidence):

    1. A policy verdict that says the action is disallowed -> HIGH,
       and the caller should treat this as a refusal-pending-explanation,
       not an approval prompt (policy conflicts explain, they don't ask
       "are you sure").
    2. A policy verdict that says the action requires a human -> HIGH.
    3. write_file with overwrite=True, or move_file, or delete_file ->
       HIGH, unconditionally, because they can destroy existing work.
    4. write_file creating a brand-new file -> NONE by default (creation
       alone isn't destructive), UNLESS a policy verdict says otherwise.
    5. Anything else (list/read/search/find_policies/check_policy) -> NONE.
    """
    if policy_verdict is not None:
        if not policy_verdict.get("allowed", True):
            return GateDecision(
                True, Confidence.HIGH,
                f"Policy disallows this action: {policy_verdict.get('explanation', '')}",
            )
        if policy_verdict.get("requires_human", False):
            return GateDecision(
                True, Confidence.HIGH,
                f"Policy requires human sign-off: {policy_verdict.get('explanation', '')}",
            )

    if tool_name == "edit_file":
        return GateDecision(
            True, Confidence.MEDIUM,
            "edit_file modifies an existing file — user must confirm the exact change.",
        )
    if tool_name == "write_file" and args.get("overwrite"):
        return GateDecision(True, Confidence.HIGH, "Overwriting an existing file is destructive.")
    if tool_name in {"move_file", "delete_file"}:
        return GateDecision(True, Confidence.HIGH, f"{tool_name} is always destructive.")

    return GateDecision(False, Confidence.NONE, "No destructive effect, no policy objection.")
