from pathlib import Path

from agent_skills.validators import (
    check_local_markdown_links,
    generate_skill_index,
    validate_repository,
    validate_skill_text,
)

REQUIRED_HEADINGS = (
    "Purpose", "Activation", "Required tools and inputs", "Recommended architecture",
    "Implementation workflow", "Coding standards", "Security requirements",
    "Error handling and observability", "Testing requirements", "Practical example",
    "Common mistakes and remedies", "Expected outputs", "Production-readiness checklist",
    "Quality-assurance checklist",
)


def complete_skill(name: str = "demo", description: str = "Demo skill") -> str:
    frontmatter = (
        "---\n"
        f"name: {name}\n"
        f'description: "{description}"\n'
        "version: 1.0.0\n"
        "---\n"
    )
    return frontmatter + "".join(
        f"## {heading}\nContent.\n" for heading in REQUIRED_HEADINGS
    )


def test_validator_rejects_missing_frontmatter() -> None:
    errors = validate_skill_text("# Not a skill", Path("SKILL.md"))
    assert errors == ["SKILL.md: missing YAML frontmatter"]


def test_validator_accepts_complete_skill() -> None:
    assert validate_skill_text(complete_skill()) == []


def test_validator_reports_missing_metadata_and_sections() -> None:
    errors = validate_skill_text("---\nname: demo\n---\n# Demo\n")
    assert any("missing frontmatter field 'description'" in error for error in errors)
    assert any("missing frontmatter field 'version'" in error for error in errors)
    assert any("missing required section 'Purpose'" in error for error in errors)


def test_repository_validation_handles_missing_and_empty_skill_directories(
    tmp_path: Path,
) -> None:
    assert "Missing skills directory" in validate_repository(tmp_path)[0]
    (tmp_path / "skills").mkdir()
    assert validate_repository(tmp_path) == ["No skills/*/SKILL.md files found"]


def test_validator_rejects_blank_frontmatter_values() -> None:
    content = complete_skill()
    content = content.replace("name: demo", "name: ''")
    content = content.replace('description: "Demo skill"', 'description: ""')
    content = content.replace("version: 1.0.0", "version: '   '")

    errors = validate_skill_text(content)
    assert set(errors) == {
        "SKILL.md: missing frontmatter field 'name'",
        "SKILL.md: missing frontmatter field 'description'",
        "SKILL.md: missing frontmatter field 'version'",
    }


def test_repository_validation_accepts_matching_single_quoted_name(
    tmp_path: Path,
) -> None:
    skill_dir = tmp_path / "skills" / "expected-name"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        complete_skill(name="'expected-name'"), encoding="utf-8"
    )

    assert validate_repository(tmp_path) == []


def test_repository_validation_checks_frontmatter_directory_name(tmp_path: Path) -> None:
    skill_dir = tmp_path / "skills" / "expected-name"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        complete_skill(name="different-name"), encoding="utf-8"
    )
    errors = validate_repository(tmp_path)
    assert any("frontmatter name does not match directory" in error for error in errors)


def test_link_checker_detects_missing_target(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "[missing](not-here.md)", encoding="utf-8"
    )
    errors = check_local_markdown_links(tmp_path)
    assert errors and "not-here.md" in errors[0]


def test_link_checker_accepts_existing_and_external_links(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "[guide](docs/guide.md) [web](https://example.com) [anchor](#top) "
        "[email](mailto:test@example.com)",
        encoding="utf-8",
    )
    assert check_local_markdown_links(tmp_path) == []


def test_link_checker_ignores_generated_dependency_directories(tmp_path: Path) -> None:
    for directory in (".git", ".venv", "node_modules"):
        ignored = tmp_path / directory
        ignored.mkdir()
        (ignored / "generated.md").write_text(
            "[missing](missing.md)", encoding="utf-8"
        )
    assert check_local_markdown_links(tmp_path) == []


def test_skill_index_normalizes_single_quoted_metadata(tmp_path: Path) -> None:
    skill_dir = tmp_path / "skills" / "quoted-skill"
    skill_dir.mkdir(parents=True)
    content = complete_skill("quoted-skill", "A single-quoted description")
    content = content.replace(
        'description: "A single-quoted description"',
        "description: 'A single-quoted description'",
    )
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")

    output = generate_skill_index(tmp_path)
    result = output.read_text(encoding="utf-8")
    assert "[quoted-skill]" in result
    assert "A single-quoted description" in result
    assert "'A single-quoted description'" not in result


def test_skill_index_is_sorted_and_skips_invalid_metadata(tmp_path: Path) -> None:
    skills = tmp_path / "skills"
    for slug, content in (
        ("zeta", complete_skill("zeta", "Last skill")),
        ("alpha", complete_skill("alpha", "First skill")),
        ("invalid", "# No frontmatter"),
        ("missing-description", "---\nname: missing-description\n---\n"),
    ):
        directory = skills / slug
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(content, encoding="utf-8")

    output = generate_skill_index(tmp_path)
    result = output.read_text(encoding="utf-8")
    assert result.index("[alpha]") < result.index("[zeta]")
    assert "First skill" in result
    assert "Last skill" in result
    assert "invalid" not in result


def test_link_checker_resolves_url_encoded_local_filenames(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "release notes.md").write_text(
        "# Release notes\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "[release notes](docs/release%20notes.md)", encoding="utf-8"
    )

    assert check_local_markdown_links(tmp_path) == []

def test_link_checker_rejects_existing_targets_outside_repository(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("# External file\n", encoding="utf-8")
    (repository / "README.md").write_text(
        "[outside](../outside.md)", encoding="utf-8"
    )

    errors = check_local_markdown_links(repository)
    assert errors and "escapes repository root" in errors[0]


def test_link_checker_rejects_symlink_targets_outside_repository(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    docs = repository / "docs"
    docs.mkdir(parents=True)
    outside = tmp_path / "outside.md"
    outside.write_text("# External file\n", encoding="utf-8")
    try:
        (docs / "external.md").symlink_to(outside)
    except (OSError, NotImplementedError):
        import pytest

        pytest.skip("Symlinks are not available on this platform.")

    (repository / "README.md").write_text(
        "[outside](docs/external.md)", encoding="utf-8"
    )
    errors = check_local_markdown_links(repository)
    assert errors and "escapes repository root" in errors[0]


def test_link_checker_supports_angle_bracket_paths_with_spaces(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    docs = repository / "docs"
    docs.mkdir(parents=True)
    (docs / "release notes.md").write_text("# Release notes\n", encoding="utf-8")
    (repository / "README.md").write_text(
        "[release notes](<docs/release notes.md>)", encoding="utf-8"
    )

    assert check_local_markdown_links(repository) == []


def test_link_checker_ignores_empty_destinations_safely(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    (repository / "README.md").write_text("[empty](   )", encoding="utf-8")

    assert check_local_markdown_links(repository) == []

def test_repository_validator_rejects_skills_directory_symlink(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    outside = tmp_path / "outside-skills"
    outside.mkdir()
    (outside / "demo").mkdir()
    (outside / "demo" / "SKILL.md").write_text(
        complete_skill("demo"), encoding="utf-8"
    )
    try:
        (repository / "skills").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        import pytest

        pytest.skip("Symlinks are not available on this platform.")

    assert validate_repository(repository) == [
        "Skills directory cannot be a symbolic link."
    ]


def test_repository_validator_rejects_symlinked_skill_file(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    skill_dir = repository / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    outside = tmp_path / "outside-skill.md"
    outside.write_text(complete_skill("demo"), encoding="utf-8")
    try:
        (skill_dir / "SKILL.md").symlink_to(outside)
    except (OSError, NotImplementedError):
        import pytest

        pytest.skip("Symlinks are not available on this platform.")

    errors = validate_repository(repository)
    assert errors and "symbolic links" in errors[0]

def test_skill_index_rejects_symlinked_skill_file(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    skill_dir = repository / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    outside = tmp_path / "outside-skill.md"
    outside.write_text(complete_skill("demo"), encoding="utf-8")
    try:
        (skill_dir / "SKILL.md").symlink_to(outside)
    except (OSError, NotImplementedError):
        import pytest

        pytest.skip("Symlinks are not available on this platform.")

    import pytest

    with pytest.raises(ValueError, match="symbolic links"):
        generate_skill_index(repository)


def test_skill_index_rejects_symlinked_output_file(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    skills = repository / "skills"
    (skills / "demo").mkdir(parents=True)
    (skills / "demo" / "SKILL.md").write_text(
        complete_skill("demo"), encoding="utf-8"
    )
    outside = tmp_path / "outside-index.md"
    outside.write_text("keep me", encoding="utf-8")
    try:
        (skills / "INDEX.md").symlink_to(outside)
    except (OSError, NotImplementedError):
        import pytest

        pytest.skip("Symlinks are not available on this platform.")

    import pytest

    with pytest.raises(ValueError, match="index cannot be a symbolic link"):
        generate_skill_index(repository)
    assert outside.read_text(encoding="utf-8") == "keep me"

def test_skill_index_escapes_table_pipes_and_url_encodes_directory_names(
    tmp_path: Path,
) -> None:
    skill_name = "my skill [pro]"
    skill_dir = tmp_path / "skills" / skill_name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        complete_skill(skill_name, "Research | verify | report"),
        encoding="utf-8",
    )

    output = generate_skill_index(tmp_path)
    result = output.read_text(encoding="utf-8")

    assert "./my%20skill%20%5Bpro%5D/SKILL.md" in result
    assert r"[my skill \[pro\]]" in result
    assert r"Research \| verify \| report" in result


def test_skill_index_generation_is_atomic_on_replace_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    skill_dir = tmp_path / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(complete_skill(), encoding="utf-8")

    output = tmp_path / "skills" / "INDEX.md"
    output.write_text("previous complete index\\n", encoding="utf-8")

    def fail_replace(_source, _destination) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr("agent_skills.validators.os.replace", fail_replace)

    import pytest

    with pytest.raises(OSError, match="simulated replace failure"):
        generate_skill_index(tmp_path)

    assert output.read_text(encoding="utf-8") == "previous complete index\\n"
    assert list((tmp_path / "skills").glob(".INDEX.md.*.tmp")) == []

