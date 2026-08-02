"""
tools.py — The only way the agent touches the filesystem.

Each function here is exposed to the LLM as a "tool". Every one resolves
its path arguments through sandbox.safe_path() first. If a tool is asked
to act outside the desk, it raises SandboxViolation, which the agent loop
catches and reports back to the model (never silently swallowed, never
retried with a workaround).

Doc parsing (docx/pdf) is intentionally isolated in _read_* helpers so
step 4+ can extend format support without touching the tool interface.
"""

import shutil
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from lantern.sandbox import safe_path, SandboxViolation

SUPPORTED_READ_EXTS = {".txt", ".md", ".docx", ".pdf"}
SUPPORTED_WRITE_EXTS = {".txt", ".md", ".docx"}

HISTORY_SUBDIR = ".lantern/history"
MAX_HISTORY_PER_FILE = 5


class ToolError(Exception):
    """Generic recoverable tool failure (bad extension, missing file, etc.)."""
    pass


# ---------------------------------------------------------------------------
# Shared path helpers
# ---------------------------------------------------------------------------

def _resolve_existing_file(base_dir: Path, path: str, not_a_file_msg: str | None = None) -> Path:
    """Sandbox-resolve `path` and assert it points at an existing regular file."""
    target = safe_path(base_dir, path)
    if not target.exists():
        raise ToolError(f"File not found: {path}")
    if not target.is_file():
        raise ToolError(not_a_file_msg or f"Not a file: {path}")
    return target


def iter_readable_files(
    root: Path,
    base_dir: Path,
    skip_metadata: bool = False,
) -> Iterator[tuple[Path, str]]:
    """
    Yield (absolute_path, path_relative_to_base_dir) for every file under
    `root` whose extension is readable by read_file, in sorted order.

    Set skip_metadata to exclude the .lantern/ bookkeeping tree.
    """
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        if skip_metadata and ".lantern" in item.parts:
            continue
        if item.suffix.lower() not in SUPPORTED_READ_EXTS:
            continue
        yield item, str(item.relative_to(base_dir))


def _history_dir(base_dir: Path, rel_path: str) -> Path:
    return Path(base_dir).resolve() / HISTORY_SUBDIR / rel_path


def _sorted_backups(history_dir: Path, newest_first: bool = False) -> list[Path]:
    """Backups for one file ordered by modification time."""
    if not history_dir.exists():
        return []
    return sorted(
        (p for p in history_dir.iterdir() if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=newest_first,
    )


# ---------------------------------------------------------------------------
# Rollback / undo log
# ---------------------------------------------------------------------------

def _backup(base_dir: Path, rel_path: str) -> Path | None:
    """
    Copy an existing file into .lantern/history/<rel_path>/ with a
    timestamp suffix before any destructive operation touches it.

    Keeps at most MAX_HISTORY_PER_FILE versions per file (oldest pruned).
    Returns the backup path, or None if the file didn't exist yet.
    """
    base_dir = Path(base_dir).resolve()
    target = base_dir / rel_path
    if not target.exists() or not target.is_file():
        return None

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    history_dir = _history_dir(base_dir, rel_path)
    history_dir.mkdir(parents=True, exist_ok=True)

    backup_path = history_dir / f"{ts}{target.suffix}"
    shutil.copy2(target, backup_path)

    for old in _sorted_backups(history_dir)[:-MAX_HISTORY_PER_FILE]:
        old.unlink(missing_ok=True)

    return backup_path


def list_undo_history(base_dir: Path, rel_path: str) -> list[str]:
    """Return relative paths of saved backups for a file, newest first."""
    base_dir = Path(base_dir).resolve()
    backups = _sorted_backups(_history_dir(base_dir, rel_path), newest_first=True)
    return [str(p.relative_to(base_dir)) for p in backups]


def restore_backup(base_dir: Path, rel_path: str, backup_rel: str | None = None) -> str:
    """
    Restore a file from its most recent backup (or a specific backup_rel).
    Returns a confirmation message. Raises ToolError if nothing to restore.

    Called directly by the 'lantern undo' CLI command, not exposed as an
    LLM tool (undo is always a human-initiated command, not an agent action).
    """
    base_dir = Path(base_dir).resolve()

    if backup_rel:
        backup_path = safe_path(base_dir, backup_rel)
    else:
        backups = _sorted_backups(_history_dir(base_dir, rel_path), newest_first=True)
        if not backups:
            raise ToolError(f"No backup history found for '{rel_path}'.")
        backup_path = backups[0]

    target = base_dir / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_path, target)
    return f"Restored '{rel_path}' from backup '{backup_path.name}'."


def list_files(base_dir: Path, path: str = ".") -> list[str]:
    """List files and folders under `path`, relative to the desk root."""
    base_dir = base_dir.resolve()
    target = safe_path(base_dir, path)
    if not target.exists():
        raise ToolError(f"Path not found: {path}")
    if not target.is_dir():
        raise ToolError(f"Not a directory: {path}")

    results = []
    for item in sorted(target.rglob("*")):
        rel = item.relative_to(base_dir)
        kind = "dir" if item.is_dir() else "file"
        results.append(f"[{kind}] {rel}")
    return results


def read_file(
    base_dir: Path,
    path: str,
    start_line: int | None = None,
    end_line: int | None = None,
    page_number: int | None = None,
) -> str:
    """
    Read a file's text content with optional pagination.

    - start_line / end_line: 1-based, inclusive. Works on .txt, .md, .docx.
    - page_number: 1-based page number for .pdf files.

    When a window is used, the returned string is prefixed with a header
    showing total lines/pages so the model knows whether to paginate further:
        [Lines 1-50 of 320 total. Use start_line/end_line to read more.]

    If no window is specified the full content is returned (existing behaviour).
    """
    target = _resolve_existing_file(base_dir, path)

    ext = target.suffix.lower()
    if ext not in SUPPORTED_READ_EXTS:
        raise ToolError(f"Unsupported file type '{ext}' for {path}")

    if ext == ".pdf":
        full_text = _read_pdf(target)
        if page_number is not None:
            pages = _pdf_pages(target)
            total = len(pages)
            if page_number < 1 or page_number > total:
                raise ToolError(f"PDF has {total} page(s); page_number {page_number} is out of range.")
            page_text = pages[page_number - 1]
            return f"[Page {page_number} of {total}. Use page_number to read other pages.]\n\n{page_text}"
        return full_text

    if ext in {".txt", ".md"}:
        raw = target.read_text(encoding="utf-8", errors="replace")
    elif ext == ".docx":
        raw = _read_docx(target)
    else:
        raise ToolError(f"No reader implemented for '{ext}'")

    if start_line is None and end_line is None:
        return raw

    lines = raw.splitlines()
    total = len(lines)
    s = max(1, start_line or 1)
    e = min(total, end_line or total)
    window = "\n".join(lines[s - 1 : e])
    return f"[Lines {s}-{e} of {total} total. Use start_line/end_line to read more.]\n\n{window}"


def write_file(base_dir: Path, path: str, content: str, overwrite: bool = False,
                sources: list[str] | None = None) -> str:
    """
    Create (or overwrite, if explicitly allowed) a text/markdown/docx file.

    NOTE: whether overwrite/creation requires human confirmation is decided
    by the agent's confidence gate BEFORE this function is ever called.
    This function assumes it has already been cleared to act.

    If `sources` is provided (filenames the content was generated from),
    a standardized "Sources" section is appended deterministically. This
    exists so policy requirements like "generated material must include
    source filenames" are enforced by code, not left to the model
    remembering to type them out.
    """
    target = safe_path(base_dir, path)
    ext = target.suffix.lower()
    if ext not in SUPPORTED_WRITE_EXTS:
        raise ToolError(f"Unsupported output type '{ext}' for {path}")
    if target.exists() and not overwrite:
        raise ToolError(f"File already exists and overwrite=False: {path}")

    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists() and overwrite:
        _backup(base_dir, path)

    full_content = content
    if sources:
        source_lines = "\n".join(f"- {s}" for s in sources)
        full_content = f"{content.rstrip()}\n\n## Sources\n\n{source_lines}\n"

    if ext in {".txt", ".md"}:
        target.write_text(full_content, encoding="utf-8")
    elif ext == ".docx":
        _write_docx(target, full_content)

    return f"Wrote {len(full_content)} chars to {path}" + (f" (with {len(sources)} source(s) recorded)" if sources else "")


def move_file(base_dir: Path, src: str, dst: str, overwrite: bool = False) -> str:
    """Move/rename a file within the desk. Destructive — agent must HIGH-gate this."""
    src_path = safe_path(base_dir, src)
    dst_path = safe_path(base_dir, dst)
    if not src_path.exists():
        raise ToolError(f"Source not found: {src}")
    if dst_path.exists() and not overwrite:
        raise ToolError(f"Destination already exists and overwrite=False: {dst}")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src_path.rename(dst_path)
    return f"Moved {src} -> {dst}"


def delete_file(base_dir: Path, path: str) -> str:
    """Delete a file within the desk. Destructive — agent must HIGH-gate this."""
    target = _resolve_existing_file(base_dir, path, f"Refusing to delete non-file: {path}")
    _backup(base_dir, path)   # backup before deleting — enables undo
    target.unlink()
    return f"Deleted {path} (backup saved; run 'lantern undo {path}' to restore)"


def edit_file(base_dir: Path, path: str, target_text: str, replacement: str) -> str:
    """
    Surgical diff-based edit: find the first occurrence of `target_text`
    in a file and replace it with `replacement`. Only .txt and .md are
    supported (docx run-level patching is out of scope).

    Why this exists instead of write_file:
      - Sends only the changed fragment to the model, not the whole document.
      - No risk of the LLM hallucinating unchanged paragraphs.
      - Tokens: a 2000-word doc with a one-line fix costs ~3 tokens with
        edit_file vs ~500 tokens with write_file.

    Backs up the original before modifying, so 'lantern undo <path>' works.
    Raises ToolError if target_text is not found (caller must re-read first).
    """
    target = _resolve_existing_file(base_dir, path)

    ext = target.suffix.lower()
    if ext not in {".txt", ".md"}:
        raise ToolError(
            f"edit_file only supports .txt and .md (got '{ext}'). "
            "Use write_file with overwrite=true for other formats."
        )

    original = target.read_text(encoding="utf-8", errors="replace")
    if target_text not in original:
        raise ToolError(
            f"target_text not found in '{path}'. "
            "Use read_file to get the exact current text before editing."
        )

    _backup(base_dir, path)
    patched = original.replace(target_text, replacement, 1)  # replace first occurrence only
    target.write_text(patched, encoding="utf-8")

    old_lines = target_text.count("\n") + 1
    new_lines = replacement.count("\n") + 1
    return (
        f"Patched '{path}': replaced {old_lines} line(s) with {new_lines} line(s). "
        f"Backup saved. Run 'lantern undo {path}' to revert."
    )


def search_files(base_dir: Path, query: str, path: str = ".") -> list[dict]:
    """
    Naive keyword search across filenames + content under `path`.
    Returns list of {file, matches: [snippet, ...]}.
    Good enough for step 4 baseline; can be upgraded to embeddings later.
    """
    base_dir = base_dir.resolve()
    target = safe_path(base_dir, path)
    query_lower = query.lower()
    results = []

    for item, rel in iter_readable_files(target, base_dir):
        name_hit = query_lower in item.name.lower()

        try:
            text = read_file(base_dir, rel)
        except ToolError:
            continue

        snippets = _find_snippets(text, query_lower)
        if name_hit or snippets:
            results.append({"file": rel, "matches": snippets})

    return results


def _find_snippets(text: str, query_lower: str, context: int = 60, max_snippets: int = 3) -> list[str]:
    lower = text.lower()
    out = []
    start = 0
    while len(out) < max_snippets:
        idx = lower.find(query_lower, start)
        if idx == -1:
            break
        s = max(0, idx - context)
        e = min(len(text), idx + len(query_lower) + context)
        out.append(flatten_snippet(text[s:e]))
        start = idx + len(query_lower)
    return out


def flatten_snippet(text: str, limit: int | None = None) -> str:
    """Collapse a text fragment onto one line, optionally truncated."""
    return text[:limit].replace("\n", " ").strip() if limit else text.replace("\n", " ").strip()


def _pdf_pages(target: Path) -> list[str]:
    """Return a list of text strings, one per PDF page."""
    from pypdf import PdfReader
    reader = PdfReader(str(target))
    return [page.extract_text() or "" for page in reader.pages]


def _read_docx(target: Path) -> str:
    from docx import Document
    doc = Document(str(target))
    return "\n".join(p.text for p in doc.paragraphs)


def _read_pdf(target: Path) -> str:
    return "\n".join(_pdf_pages(target))


def _write_docx(target: Path, content: str):
    """
    Renders a constrained markdown subset into a real Word document:
    '#'/'##'/'###' -> heading styles, '- ' -> bullet list items,
    blank-line-separated text -> normal paragraphs. Anything else is
    written as plain paragraphs, so this never fails on unexpected input.
    """
    from docx import Document
    doc = Document()

    for raw_line in content.split("\n"):
        line = raw_line.rstrip()
        if not line:
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:], level=3)
        elif line.startswith("## "):
            doc.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            doc.add_heading(line[2:], level=1)
        elif line.startswith("- ") or line.startswith("* "):
            doc.add_paragraph(line[2:], style="List Bullet")
        else:
            doc.add_paragraph(line)

    doc.save(str(target))
