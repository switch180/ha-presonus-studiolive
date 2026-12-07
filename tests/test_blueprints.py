"""The shipped blueprints parse with Home Assistant's blueprint schema."""

from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.util.yaml import load_yaml

BLUEPRINTS = sorted(
    (Path(__file__).parent.parent / "blueprints" / "automation" / "presonus_studiolive").glob(
        "*.yaml"
    )
)


@pytest.mark.parametrize("path", BLUEPRINTS, ids=lambda p: p.stem)
def test_blueprint_valid(path: Path) -> None:
    bp = Blueprint(
        load_yaml(path), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA
    )
    assert bp.name.startswith("StudioLive")
    assert bp.metadata["source_url"].endswith(f"/{path.name}")


def test_three_blueprints() -> None:
    assert len(BLUEPRINTS) == 3
