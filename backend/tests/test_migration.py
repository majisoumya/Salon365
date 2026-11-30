"""Unit Tests for Alembic Migration Configuration."""

from pathlib import Path
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_alembic_config_and_script_discovery():
    """Verify Alembic configuration correctly locates versions and metadata."""
    backend_dir = Path(__file__).resolve().parent.parent
    ini_path = backend_dir / "alembic.ini"
    assert ini_path.exists(), "alembic.ini missing"

    alembic_cfg = Config(str(ini_path))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))

    script_dir = ScriptDirectory.from_config(alembic_cfg)
    revisions = list(script_dir.walk_revisions())
    assert len(revisions) >= 1, "At least one migration revision must be detected"

    head_rev = script_dir.get_current_head()
    assert head_rev == "0001_foundational"
