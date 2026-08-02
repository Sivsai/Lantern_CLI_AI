

import argparse
import sys
import traceback
from pathlib import Path

from lantern.agent import Agent, NeedsUserInput, LoopAborted
from lantern import tools
from lantern.sandbox import SandboxViolation
from lantern.tools import restore_backup, list_undo_history
from lantern.session import SessionStore, SessionError, generate_session_id
from lantern_scaffold import ANTHROPIC_API_KEY 

def main():
    parser = argparse.ArgumentParser(prog="lantern", description="The Lantern editorial desk assistant.")
    parser.add_argument("--desk", default=".", help="Working directory (the desk). Default: current dir.")
    parser.add_argument(
        "--session",
        default=None,
        help="Session id to create or resume. Omit to start a fresh auto-named session.",
    )
    parser.add_argument("--list-sessions", action="store_true", help="List saved sessions for this desk and exit.")

    subparsers = parser.add_subparsers(dest="subcommand")
    undo_parser = subparsers.add_parser("undo", help="Restore the most recent backup of a file.")
    undo_parser.add_argument("path", help="Relative path of the file to restore.")
    undo_parser.add_argument("--list", action="store_true", help="List available backups instead of restoring.")

    args = parser.parse_args()

    if args.subcommand == "undo":
        base_dir = Path(args.desk).resolve()
        if args.list:
            history = list_undo_history(base_dir, args.path)
            if not history:
                print(f"No backup history found for '{args.path}'.")
            else:
                print(f"Backups for '{args.path}' (newest first):")
                for h in history:
                    print(f"  {h}")
        else:
            try:
                msg = restore_backup(base_dir, args.path)
                print(msg)
            except SandboxViolation as e:
                print(f"Error: refused unsafe path: {e}", file=sys.stderr)
                sys.exit(1)
            except tools.ToolError as e:
                print(f"Error: {e}", file=sys.stderr)
                sys.exit(1)
            except OSError as e:
                print(f"Error: could not restore '{args.path}': {e}", file=sys.stderr)
                sys.exit(1)
        return

    base_dir = Path(args.desk).resolve()
    if not base_dir.is_dir():
        print(f"Error: {base_dir} is not a directory.")
        sys.exit(1)

    store = SessionStore(base_dir)

    if args.list_sessions:
        for sid in store.list_sessions():
            print(sid)
        return

    session_id = args.session or generate_session_id()
    try:
        session = store.load(session_id) if store.exists(session_id) else store.new(session_id)
    except SessionError as e:
        print(f"Error: {e}", file=sys.stderr)
        print("Start a fresh session with a different --session id, or fix/remove the file above.",
              file=sys.stderr)
        sys.exit(1)

    print(f"Lantern is ready. Desk: {base_dir}")
    print(f"Session: {session_id}  (resume later with --session {session_id})")
    print("Type a request, or 'exit' to quit.\n")

    agent = Agent(base_dir,ANTHROPIC_API_KEY)
    
    #REPLACE WITH API KEY HERE

    if session["pending"] is not None:
        print("Resuming a question from a previous session:")
        if not prompt_and_resolve_pending(agent, session, store):
            return  # user exited without answering; state stays saved

    while True:
        try:
            user_input = input("editor> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSession saved. Resume anytime with --session " + session_id)
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Session saved. Resume anytime with --session " + session_id)
            break

        session["messages"].append({"role": "user", "content": user_input})
        store.save(session)

        if not run_turn_with_pauses(agent, session, store):
            break


def run_turn_with_pauses(agent: Agent, session: dict, store: SessionStore) -> bool:
    """
    Runs agent.run_turn, persisting state at every pause. Returns False if
    the user chose to exit while a question was pending (session stays
    saved with that pending question for later --session resume), True
    otherwise.
    """
    while True:
        try:
            final_text, session["messages"] = agent.run_turn(session["messages"])
            session["pending"] = None
            store.save(session)
            print(f"\nLantern> {final_text}\n")
            return True
        except NeedsUserInput as need:
            session["pending"] = {
                "question": need.question,
                "options": need.options,
                "confidence": need.confidence,
                "tool_use_id": need.tool_use_id,
                "pending_tool_call": need.pending_tool_call,
            }
            store.save(session)  # persisted BEFORE prompting, so a kill here is resumable
            if not prompt_and_resolve_pending(agent, session, store):
                return False
        except LoopAborted as e:
            session["pending"] = None
            store.save(session)
            print(f"\n[circuit breaker] {e}\n")
            return True


def prompt_and_resolve_pending(agent: Agent, session: dict, store: SessionStore) -> bool:
    """
    Prints the pending question, reads an answer (or 'exit' to defer),
    appends the resolved tool_result to the conversation, and saves.
    Returns False if the user chose to exit instead of answering.
    """
    pending = session["pending"]
    print(f"\n[confidence: {pending['confidence']}] {pending['question']}")
    for i, opt in enumerate(pending.get("options") or [], 1):
        print(f"  {i}. {opt}")

    answer = input("your answer> ").strip()
    if answer.lower() in {"exit", "quit"}:
        print("Leaving this question pending. Resume with the same --session id to answer it.")
        return False

    if pending["pending_tool_call"]:
        _resolve_destructive(agent, session, pending, answer)
    else:
        session["messages"].append({
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": pending["tool_use_id"],
                "content": answer,
            }],
        })

    session["pending"] = None
    store.save(session)
    return True


def _resolve_destructive(agent: Agent, session: dict, pending: dict, answer: str):
    approved = answer.strip().lower() in {"1", "approve", "yes", "y"}

    if not approved:
        content = "User declined. Action was NOT performed."
    else:
        call = pending["pending_tool_call"]
        approved_args = {**call["args"], "_approved": True}
        try:
            result = agent._dispatch(call["name"], approved_args)
            content = result if isinstance(result, str) else str(result)
        except SandboxViolation as e:
            content = f"REFUSED (sandbox boundary): {e}"
        except tools.ToolError as e:
            content = f"ERROR: {e}"
        except Exception as e:
            # A destructive action is dispatched directly here (bypassing
            # agent._execute_tool), so its error handling must be mirrored:
            # an unexpected failure must be reported back to the model, not
            # crash the whole REPL and drop the running session.
            print(f"[lantern] unexpected failure resolving '{call['name']}': {e}",
                  file=sys.stderr)
            traceback.print_exc()
            content = f"ERROR: unexpected failure - {e}"

    session["messages"].append({
        "role": "user",
        "content": [{
            "type": "tool_result",
            "tool_use_id": pending["tool_use_id"],
            "content": content,
        }],
    })


if __name__ == "__main__":
    main()
