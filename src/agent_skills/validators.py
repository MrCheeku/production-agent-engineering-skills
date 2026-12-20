from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

REQUIRED_HEADINGS = (
    "## Purpose", "## Activation", "## Required tools and inputs",
    "## Recommended architecture", "## Implementation workflow", "## Coding standards",
    "## Security requirements", "## Error handling and observability", "## Testing requirements",
    "## Practical example", "## Common mistakes and remedies", "## Expected outputs",
    "## Production-readiness checklist", "## Quality-assurance checklist",
)
LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
META_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)


def _frontmatter_value(metadata: str, key: str) -> str | None:
    """Return a non-empty scalar value, unquoting simple YAML strings."""
    match = re.search(rf"^{re.escape(key)}:\s*(.*?)\s*$", metadata, re.MULTILINE)
    if not match:
        return None
    value = match.group(1).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value or None


def validate_skill_text(text: str, source: Path | str = Path("SKILL.md")) -> list[str]:
    errors: list[str] = []
    label = str(source)
    match = META_PATTERN.match(text)
    if not match:
        return [f"{label}: missing YAML frontmatter"]
    metadata = match.group(1)
    for key in ("name", "description", "version"):
        if _frontmatter_value(metadata, key) is None:
            errors.append(f"{label}: missing frontmatter field '{key}'")
    for heading in REQUIRED_HEADINGS:
        if heading not in text:
            errors.append(f"{label}: missing required section '{heading[3:]}'")
    return errors


def validate_repository(root: Path) -> list[str]:
    repository_root = root.resolve()
    skill_root = repository_root / "skills"
    if skill_root.is_symlink():
        return ["Skills directory cannot be a symbolic link."]
    if not skill_root.is_dir():
        return [f"Missing skills directory: {skill_root}"]

    paths = sorted(skill_root.glob("*/SKILL.md"))
    if not paths:
        return ["No skills/*/SKILL.md files found"]

    errors: list[str] = []
    for path in paths:
        relative = path.relative_to(repository_root)
        if path.parent.is_symlink() or path.is_symlink():
            errors.append(f"{relative}: skill paths cannot contain symbolic links")
            continue
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(repository_root)
            if not resolved.is_file():
                raise ValueError("expected a regular file")
            content = resolved.read_text(encoding="utf-8")
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(f"{relative}: skill file cannot be safely read: {exc}")
            continue

        errors.extend(validate_skill_text(content, relative))
        match = META_PATTERN.match(content)
        if match:
            name = _frontmatter_value(match.group(1), "name")
            if name is not None and name != path.parent.name:
                errors.append(
                    f"{relative}: frontmatter name does not match directory"
                )
    return errors

def check_local_markdown_links(root: Path) -> list[str]:
    """Check local links without allowing paths to escape the repository."""
    repository_root = root.resolve()
    errors: list[str] = []
    ignored_directories = {".git", ".venv", "node_modules"}

    for markdown in repository_root.rglob("*.md"):
        relative_markdown = markdown.relative_to(repository_root)
        if any(part in ignored_directories for part in relative_markdown.parts):
            continue

        try:
            markdown_file = markdown.resolve(strict=True)
            markdown_file.relative_to(repository_root)
            content = markdown_file.read_text(encoding="utf-8")
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(
                f"{relative_markdown}: Markdown file cannot be safely read: {exc}"
            )
            continue

        for raw in LINK_PATTERN.findall(content):
            raw_target = raw.strip()
            if not raw_target:
                continue

            # Markdown permits angle-bracket destinations containing spaces.
            if raw_target.startswith("<") and ">" in raw_target:
                target = raw_target[1 : raw_target.index(">")]
            else:
                target = raw_target.split(maxsplit=1)[0]

            if not target or target.startswith("#"):
                continue

            parsed = urlparse(target)
            if parsed.scheme or parsed.netloc:
                continue

            path_part = unquote(parsed.path)
            if not path_part:
                continue

            candidate = (markdown_file.parent / path_part).resolve()
            try:
                candidate.relative_to(repository_root)
            except ValueError:
                errors.append(
                    f"{relative_markdown}: local link escapes repository root '{target}'"
                )
                continue

            if not candidate.exists():
                errors.append(
                    f"{relative_markdown}: broken local link '{target}'"
                )

    return errors

def _escape_markdown_link_label(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _escape_markdown_table_cell(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", " ")
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("|", "\\|")
    )


def generate_skill_index(root: Path) -> Path:
    """Build a valid Markdown index from regular skill files inside the repository."""
    repository_root = root.resolve()
    skill_root = repository_root / "skills"
    if skill_root.is_symlink() or not skill_root.is_dir():
        raise ValueError("Skills directory must be a regular directory inside the repository.")

    rows: list[tuple[str, str, str]] = []
    for path in sorted(skill_root.glob("*/SKILL.md")):
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError(f"Skill paths cannot contain symbolic links: {path}")
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(repository_root)
            if not resolved.is_file():
                raise ValueError("expected a regular file")
            content = resolved.read_text(encoding="utf-8")
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"Cannot safely read skill file {path}: {exc}") from exc

        match = META_PATTERN.match(content)
        if not match:
            continue
        metadata = match.group(1)
        name = _frontmatter_value(metadata, "name")
        description = _frontmatter_value(metadata, "description")
        if name is not None and description is not None:
            rows.append((path.parent.name, name, description))

    output = skill_root / "INDEX.md"
    if output.is_symlink():
        raise ValueError("Skill index cannot be a symbolic link.")

    body = "# Skill index\\n\\nThese skills use portable Markdown and YAML frontmatter.\\n\\n"
    body += "| Skill | Description |\\n|---|---|\\n"
    for directory_name, display_name, description in rows:
        safe_label = _escape_markdown_link_label(display_name)
        safe_description = _escape_markdown_table_cell(description)
        target = quote(directory_name, safe="-_.")
        body += f"| [{safe_label}](./{target}/SKILL.md) | {safe_description} |\\n"

    # Publish with an atomic replacement so interrupted writes never leave a
    # truncated index visible to readers.
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=skill_root,
            prefix=".INDEX.md.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(body)
            temporary.flush()
            os.fsync(temporary.fileno())

        if output.is_symlink():
            raise ValueError("Skill index cannot be a symbolic link.")
        os.replace(temporary_path, output)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return output
