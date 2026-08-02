from pathlib import Path
from lantern import tools


def test_write_file_appends_sources_section_markdown(tmp_path):
    tools.write_file(
        tmp_path, "out/briefing.md", "# Editor's Note\n\nSome content.",
        overwrite=False, sources=["notes/a.md", "notes/b.md"],
    )
    content = tools.read_file(tmp_path, "out/briefing.md")
    assert "## Sources" in content
    assert "- notes/a.md" in content
    assert "- notes/b.md" in content


def test_write_file_without_sources_has_no_sources_section(tmp_path):
    tools.write_file(tmp_path, "out/plain.md", "Just text.", overwrite=False)
    content = tools.read_file(tmp_path, "out/plain.md")
    assert "## Sources" not in content


def test_write_docx_renders_headings_and_bullets(tmp_path):
    content = "# Title\n\nIntro paragraph.\n\n## Section\n\n- point one\n- point two\n"
    tools.write_file(tmp_path, "out/briefing.docx", content, overwrite=False, sources=["a.md"])

    from docx import Document
    doc = Document(str(tmp_path / "out" / "briefing.docx"))
    styles = [p.style.name for p in doc.paragraphs]
    texts = [p.text for p in doc.paragraphs]

    assert "Heading 1" in styles
    assert "Heading 2" in styles
    assert "List Bullet" in styles
    assert "Title" in texts
    assert "point one" in texts
    assert any("Sources" in t for t in texts)


def test_docx_readback_roundtrip(tmp_path):
    tools.write_file(tmp_path, "out/note.docx", "# Hello\n\nWorld.", overwrite=False)
    text = tools.read_file(tmp_path, "out/note.docx")
    assert "Hello" in text
    assert "World." in text
