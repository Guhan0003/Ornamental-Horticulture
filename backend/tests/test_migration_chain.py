"""
The migrations must form one straight line, each with a number of its own.

Two branches that each add "the next" migration both take the same number. Alembic
does not refuse that: it warns, keeps one of the two files and skips the other, so
the deploy's `alembic upgrade head` succeeds and one feature's tables are never
made. This test reads the files themselves, not Alembic's view of them, and fails
before such a pair can be deployed. The fix is to renumber the later one: its
`revision` takes the next number and its `down_revision` the one before it.
"""

import ast
from pathlib import Path

from tests.test_price_migration import BACKEND

VERSIONS = BACKEND / "migrations" / "versions"


def _read(path: Path) -> tuple[str | None, str | None]:
    """The file's `revision` and `down_revision`, read without running it."""
    found: dict[str, str | None] = {}
    for node in ast.parse(path.read_text()).body:
        # `revision = "0014"`, or `revision: str = "0014"` as `alembic revision` writes it
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
            found[target.id] = ast.literal_eval(value)
    return found.get("revision"), found.get("down_revision")


def chain_problems(versions: Path) -> list[str]:
    """Everything that stops the migrations in `versions` being one straight line."""
    problems: list[str] = []
    by_revision: dict[str, list[str]] = {}
    parent_of: dict[str, str | None] = {}

    for path in sorted(versions.glob("*.py")):
        revision, down = _read(path)
        if not revision:
            problems.append(f"{path.name} has no revision")
            continue
        if not path.name.startswith(f"{revision}_"):
            problems.append(f"{path.name} says it is revision {revision}: the name and number should agree")
        by_revision.setdefault(revision, []).append(path.name)
        parent_of[revision] = down

    for revision, names in by_revision.items():
        if len(names) > 1:
            problems.append(f"revision {revision} is used by {', '.join(names)}: renumber the later one")

    children: dict[str | None, list[str]] = {}
    for revision, down in parent_of.items():
        if down is not None and down not in parent_of:
            problems.append(f"revision {revision} follows {down}, which no file provides")
        children.setdefault(down, []).append(revision)
    for down, after in children.items():
        if len(after) > 1:
            problems.append(f"{', '.join(sorted(after))} all follow {down}: only one may")

    heads = [r for r in parent_of if r not in children]
    if len(heads) != 1:
        problems.append(f"there should be one latest migration, not {len(heads)}: {', '.join(sorted(heads))}")
    return problems


def test_the_migrations_are_one_straight_line():
    assert chain_problems(VERSIONS) == []


def _migration(folder: Path, name: str, revision: str, down: str | None) -> None:
    (folder / name).write_text(f'revision = "{revision}"\ndown_revision = {down!r}\n')


def test_two_migrations_with_one_number_are_caught(tmp_path):
    _migration(tmp_path, "0001_first.py", "0001", None)
    _migration(tmp_path, "0002_reviews.py", "0002", "0001")
    _migration(tmp_path, "0002_whatsapp.py", "0002", "0001")

    problems = chain_problems(tmp_path)

    assert any("revision 0002 is used by 0002_reviews.py, 0002_whatsapp.py" in p for p in problems)


def test_two_migrations_after_the_same_one_are_caught(tmp_path):
    _migration(tmp_path, "0001_first.py", "0001", None)
    _migration(tmp_path, "0002_reviews.py", "0002", "0001")
    _migration(tmp_path, "0003_whatsapp.py", "0003", "0001")

    problems = chain_problems(tmp_path)

    assert "0002, 0003 all follow 0001: only one may" in problems
    assert any("one latest migration, not 2" in p for p in problems)


def test_a_missing_link_and_a_misnamed_file_are_caught(tmp_path):
    _migration(tmp_path, "0001_first.py", "0001", None)
    _migration(tmp_path, "0003_late.py", "0003", "0002")
    _migration(tmp_path, "0004_named_wrong.py", "0005", "0003")

    problems = chain_problems(tmp_path)

    assert "revision 0003 follows 0002, which no file provides" in problems
    assert any("0004_named_wrong.py says it is revision 0005" in p for p in problems)


def test_a_migration_written_with_type_hints_is_read(tmp_path):
    _migration(tmp_path, "0001_first.py", "0001", None)
    (tmp_path / "0002_hinted.py").write_text('revision: str = "0002"\ndown_revision: str | None = "0001"\n')

    assert chain_problems(tmp_path) == []


def test_renumbering_the_later_one_clears_it(tmp_path):
    _migration(tmp_path, "0001_first.py", "0001", None)
    _migration(tmp_path, "0002_reviews.py", "0002", "0001")
    _migration(tmp_path, "0003_whatsapp.py", "0003", "0002")

    assert chain_problems(tmp_path) == []
