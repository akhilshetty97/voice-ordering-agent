import json
from pathlib import Path

import voice_ordering_agent

MENU_PATH = Path(__file__).parents[1] / "data" / "menu.json"


def test_package_imports():
    assert voice_ordering_agent.__name__ == "voice_ordering_agent"


def test_menu_file_is_valid_json():
    menu = json.loads(MENU_PATH.read_text())
    assert menu["restaurant"]["name"]
    assert len(menu["items"]) >= 25
