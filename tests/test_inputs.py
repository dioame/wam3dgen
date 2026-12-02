from pathlib import Path

import pytest

from wam3dgen.inputs import expand_inputs, find_view, safe_name


@pytest.mark.parametrize(
    ("stem", "expected"),
    [("dark pendukz", "dark_pendukz"), ("click150", "click150"), ("a--b c!", "a_b_c"), ("!!!", "asset")],
)
def test_safe_name(stem, expected):
    assert safe_name(stem) == expected


def test_expand_inputs_skips_extra_views(tmp_path: Path):
    for name in ("ranger.png", "ranger_back.png", "ranger_side.jpg", "notes.txt", "car.JPG"):
        (tmp_path / name).write_bytes(b"x")
    found = [p.name for p in expand_inputs([str(tmp_path)])]
    assert found == ["car.JPG", "ranger.png"]


def test_expand_inputs_missing_exits(tmp_path: Path):
    with pytest.raises(SystemExit):
        expand_inputs([str(tmp_path / "nope.png")])


def test_find_view_case_insensitive(tmp_path: Path):
    front = tmp_path / "Ranger.png"
    front.write_bytes(b"x")
    (tmp_path / "ranger_BACK.webp").write_bytes(b"x")
    assert find_view(front, "_back").name == "ranger_BACK.webp"
    assert find_view(front, "_side") is None
