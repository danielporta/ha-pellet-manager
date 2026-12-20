import json
from pathlib import Path

import yaml
from homeassistant.helpers.selector import selector

from custom_components.pellet_manager.sensor import SENSORS, SUCTION


def test_package():
    root = Path("custom_components/pellet_manager")
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["domain"] == root.name
    assert all(
        manifest[k]
        for k in ("documentation", "issue_tracker", "codeowners", "version", "name")
    )
    assert (root / "brand/icon.png").read_bytes().startswith(b"\x89PNG")
    assert json.loads(Path("hacs.json").read_text())["name"] == manifest["name"]
    services = yaml.safe_load((root / "services.yaml").read_text())
    for action in services.values():
        for field in action["fields"].values():
            selector(field["selector"])
    for lang in ("de", "en"):
        data = json.loads((root / f"translations/{lang}.json").read_text())
        assert data["entity"]["sensor"].keys() == {**SENSORS, **SUCTION}.keys()
        assert data["services"].keys() == services.keys()
