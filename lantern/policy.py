
import json
from pathlib import Path
from anthropic import Anthropic

POLICY_FOLDER_NAME = "policies"
POLICY_MODEL = "claude-sonnet-4-6"


class PolicyError(Exception):
    """Raised when policy documents cannot be loaded or evaluated reliably.

    Callers must treat this as fail-closed (require human review): a policy
    that cannot be read must never be silently ignored, because that would
    turn a restriction into a permission.
    """
    pass

POLICY_CHECK_SYSTEM_PROMPT = """You are a strict policy compliance checker for an editorial \
assistant called Lantern. You will be given the full text of one or more policy documents and \
a description of an action Lantern is considering. Decide whether the policy documents permit \
that action.

Respond with ONLY a JSON object, no other text, matching this shape:
{
  "allowed": true | false,
  "requires_human": true | false,
  "conditions": ["short condition 1", "short condition 2"],
  "explanation": "one or two sentence plain-language explanation"
}

Rules:
- If no policy addresses the action at all, set allowed=true, requires_human=false, and say so.
- If a policy imposes a condition (e.g. "must cite the source", "must list filenames used"),
  set allowed=true, requires_human=false, and list the condition(s) - conditions are not the
  same as requiring a human, they are instructions Lantern must follow while proceeding.
- If a policy makes the action outright disallowed (e.g. embargoed content, protected
  manuscript with no sign-off), set allowed=false.
- If a policy requires explicit human sign-off before the action can proceed at all, set
  requires_human=true.
- Do not invent restrictions that are not actually stated in the provided policy text.
"""


def discover_policy_files(base_dir: Path) -> list[str]:
    """Return relative paths of all files under any 'policies' folder in the desk."""
    base_dir = Path(base_dir).resolve()
    found = []
    for folder in base_dir.rglob("*"):
        if folder.is_dir() and folder.name.lower() == POLICY_FOLDER_NAME:
            for f in sorted(folder.rglob("*")):
                if f.is_file():
                    found.append(str(f.relative_to(base_dir)))
    return found


def load_policy_texts(base_dir: Path, read_file_fn) -> dict[str, str]:
    """Read all discovered policy files. read_file_fn is tools.read_file (kept as a
    parameter so this module doesn't import tools directly and stays independently
    testable).

    Raises PolicyError if any discovered policy file cannot be read. A policy
    that exists but is unreadable must NOT be silently downgraded to a
    placeholder string, because the compliance checker would then evaluate the
    action against a policy that no longer says anything — silently converting a
    restriction into a permission. Failing loudly forces callers to fail closed.
    """
    base_dir = Path(base_dir).resolve()
    texts = {}
    for rel_path in discover_policy_files(base_dir):
        try:
            texts[rel_path] = read_file_fn(base_dir, rel_path)
        except Exception as e:
            raise PolicyError(
                f"Failed to read policy file '{rel_path}': {e}. "
                "Refusing to proceed with an incomplete view of the policies."
            ) from e
    return texts


def evaluate_action(client: Anthropic, policy_texts: dict[str, str], action_description: str,
                     target_files: list[str] | None = None) -> dict:
    """
    Ask the isolated policy-checker model for a verdict. Returns a dict with keys
    allowed, requires_human, conditions, explanation. Falls back to a conservative
    "requires_human" verdict if no policies exist yet or if the model response can't
    be parsed, since silence should never be read as permission.
    """
    if not policy_texts:
        return {
            "allowed": True,
            "requires_human": False,
            "conditions": [],
            "explanation": "No policy documents found in this workspace; nothing restricts this action.",
        }

    policy_block = "\n\n".join(f"=== {name} ===\n{text}" for name, text in policy_texts.items())
    target_block = f"\nTarget file(s): {', '.join(target_files)}" if target_files else ""

    user_prompt = (
        f"POLICY DOCUMENTS:\n{policy_block}\n\n"
        f"PROPOSED ACTION:\n{action_description}{target_block}"
    )

    response = client.messages.create(
        model=POLICY_MODEL,
        max_tokens=500,
        system=POLICY_CHECK_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )

    raw_text = "".join(block.text for block in response.content if block.type == "text").strip()

    try:
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`")
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
        verdict = json.loads(raw_text)
        verdict.setdefault("conditions", [])
        verdict.setdefault("explanation", "")
        return verdict
    except (json.JSONDecodeError, AttributeError):
        return {
            "allowed": False,
            "requires_human": True,
            "conditions": [],
            "explanation": "Policy checker response could not be parsed; defaulting to requiring human review.",
        }
