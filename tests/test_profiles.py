from pathlib import Path

from app.profiles.loader import load_profile


def test_programming_profile_loads():
    profile = load_profile("programming", Path("profiles"))
    assert profile.name == "programming"
    assert "python" in profile.keywords
