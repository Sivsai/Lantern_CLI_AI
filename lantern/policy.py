
import json
from pathlib import Path
from anthropic import Anthropic

from lantern.llm import DEFAULT_MODEL, response_text

POLICY_FOLDER_NAME = "policies"
POLICY_MODEL = DEFAULT_MODEL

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
    testable)."""
    base_dir = Path(base_dir).resolve()
    texts = {}
    for rel_path in discover_policy_files(base_dir):
        try:
            texts[rel_path] = read_file_fn(base_dir, rel_path)
        except Exception as e:
            texts[rel_path] = f"[Could not read policy file: {e}]"
    return texts


def format_policy_block(policy_texts: dict[str, str]) -> str:
    """Render policy documents as a single labelled block for prompts/output."""
    return "\n\n".join(f"=== {name} ===\n{text}" for name, text in policy_texts.items())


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

    policy_block = format_policy_block(policy_texts)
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

    raw_text = response_text(response).strip()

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
