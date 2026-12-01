import pytest

from app.sandbox.langs import (
    VARIANTS,
    base_lang,
    canonical,
    display_name,
    pick,
    variant,
)


def test_old_values_map_to_default_variant() -> None:
    assert variant("cpp").key == "cpp17"
    assert variant("python").key == "python312"
    assert variant("cpp20").key == "cpp20"
    assert canonical(["cpp", "python", "cpp17", "brainfuck"]) == ["cpp17", "python312"]
    assert canonical(["python", "python312"]) == ["python312"]
    assert canonical(None) == []
    with pytest.raises(KeyError):
        variant("cpp99")


def test_base_language() -> None:
    assert base_lang("cpp20") == base_lang("cpp23") == base_lang("cpp") == "cpp"
    assert base_lang("python") == base_lang("python313") == "python"
    assert base_lang("brainfuck") == "brainfuck"


@pytest.mark.parametrize(
    ("lang", "allowed", "picked"),
    [
        ("cpp20", ["cpp17", "cpp20"], "cpp20"),
        ("cpp20", ["cpp"], None),  # the task takes C++ 17 only
        ("cpp17", ["cpp"], "cpp17"),
        ("cpp", ["python", "cpp20", "cpp17"], "cpp20"),  # a base: the task's first
        ("cpp", ["python"], None),
        ("python", ["python"], "python312"),  # an old task and an old client
        ("python", ["python313", "python312"], "python313"),
        ("python313", ["python"], None),
        ("python312", ["python"], "python312"),
        ("cpp23", ["cpp23"], "cpp23"),
        ("go", None, None),
    ],
)
def test_pick(lang: str, allowed: list[str] | None, picked: str | None) -> None:
    assert pick(lang, allowed) == picked


def test_names_carry_versions() -> None:
    assert VARIANTS["cpp23"].name == "C++ 23 (GCC 14.2.0)"
    assert VARIANTS["python312"].name == "Python 3.12 (3.12.3)"
    assert VARIANTS["python313"].name == "Python 3.13 (3.13.18)"
    assert all(
        v.base in ("c", "cpp", "python", "go", "rust", "java")
        for v in VARIANTS.values()
    )


def test_display_name() -> None:
    assert display_name("cpp20") == "C++ 20 (GCC 14.2.0)"
    assert display_name("cpp") == "C++ 17 (GCC 14.2.0)"  # stored before the variants
    assert display_name("python") == "Python 3.12 (3.12.3)"
    assert display_name("brainfuck") == "brainfuck"


def test_every_variant_runs_somewhere() -> None:
    assert all(v.judge0_id or v.jobe_id for v in VARIANTS.values())
    # C++ variants differ by -std only, both sandboxes compile with these flags
    assert {VARIANTS[k].flags for k in ("cpp17", "cpp20", "cpp23")} == {
        ("-std=gnu++17",),
        ("-std=gnu++2a",),
        ("-std=gnu++23",),
    }
