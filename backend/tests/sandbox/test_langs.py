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
    assert variant("python").key == "python"
    assert canonical(["cpp", "python", "cpp17", "brainfuck"]) == ["cpp17", "python"]
    assert canonical(None) == []
    with pytest.raises(KeyError):
        variant("cpp99")


def test_base_language() -> None:
    assert base_lang("cpp20") == base_lang("cpp") == "cpp"
    assert base_lang("python") == "python"
    assert base_lang("brainfuck") == "brainfuck"


@pytest.mark.parametrize(
    ("lang", "allowed", "picked"),
    [
        ("cpp20", ["cpp17", "cpp20"], "cpp20"),
        ("cpp20", ["cpp"], None),  # the task takes C++ 17 only
        ("cpp17", ["cpp"], "cpp17"),
        ("cpp", ["python", "cpp20", "cpp17"], "cpp20"),  # a base: the task's first
        ("cpp", ["python"], None),
        ("python", ["python"], "python"),
        ("go", None, None),
    ],
)
def test_pick(lang: str, allowed: list[str] | None, picked: str | None) -> None:
    assert pick(lang, allowed) == picked


def test_names_carry_versions() -> None:
    assert VARIANTS["cpp20"].name == "C++ 20 (GCC 9.2.0)"
    assert VARIANTS["python"].name == "Python (3.8.1)"
    assert all(
        v.base in ("c", "cpp", "python", "go", "rust", "java")
        for v in VARIANTS.values()
    )


def test_display_name() -> None:
    assert display_name("cpp20") == "C++ 20 (GCC 9.2.0)"
    assert display_name("cpp") == "C++ 17 (GCC 9.2.0)"  # stored before the variants
    assert display_name("brainfuck") == "brainfuck"
