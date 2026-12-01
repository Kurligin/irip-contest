"""Language variants: a language with its exact version, the one the work is run with.

A task lists variants (`cpp17`, `cpp20`, `python`); a submission stores the one it was
sent in. Analysis, highlighting and file extensions go by the base language (`cpp`).
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Variant:
    key: str
    title: str  # "C++ 20"
    base: str  # "cpp": for analysis, highlighting and file extensions
    judge0_id: int
    compiler: str  # its version in Judge0 CE 1.13.1, as Judge0's /languages names it
    # compiler options, the same in Judge0 (compiler_options) and Jobe (compileargs);
    # Jobe has one version of each language, so there a variant differs only by these
    flags: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"{self.title} ({self.compiler})"


# shortcut: ids and versions are of Judge0 CE 1.13.1 (compose.yaml): one GCC, one
# Python 3. judge0.versions() checks the ids against its /languages, and /api/languages
# shows only the variants found there. A newer Python or a full C++20 needs another
# Judge0 image: add a row here.
VARIANTS = {
    v.key: v
    for v in (
        Variant("c", "C", "c", 50, "GCC 9.2.0"),
        Variant("cpp17", "C++ 17", "cpp", 54, "GCC 9.2.0", ("-std=gnu++17",)),
        # GCC 9 has only part of C++20: concepts, but no ranges and no <format>
        Variant("cpp20", "C++ 20", "cpp", 54, "GCC 9.2.0", ("-std=gnu++2a",)),
        Variant("python", "Python", "python", 71, "3.8.1"),
        Variant("go", "Go", "go", 60, "1.13.5"),
        Variant("rust", "Rust", "rust", 73, "1.40.0"),
        Variant("java", "Java", "java", 62, "OpenJDK 13.0.1"),
    )
}
# values stored before the variants: a base language means its default variant
ALIASES = {"cpp": "cpp17"}


def variant(key: str) -> Variant:
    """The variant of a key or an old value ("cpp"); KeyError when unknown."""
    return VARIANTS[ALIASES.get(key, key)]


def base_lang(key: str) -> str:
    """Base language of a variant; an unknown key is returned as it is."""
    v = VARIANTS.get(ALIASES.get(key, key))
    return v.base if v else key


def display_name(key: str) -> str:
    """Name with the version, "C++ 17 (GCC 9.2.0)"; an unknown key as it is."""
    v = VARIANTS.get(ALIASES.get(key, key))
    return v.name if v else key


def canonical(keys: Iterable[str] | None) -> list[str]:
    """Stored task languages -> variant keys: old values mapped, unknown dropped."""
    found = [ALIASES.get(k, k) for k in keys or ()]
    return list(dict.fromkeys(k for k in found if k in VARIANTS))


def pick(lang: str, allowed: Iterable[str] | None) -> str | None:
    """The variant a work is run with: `lang` is a variant key or a base language (from
    the file extension, an older client) that takes the task's first variant of it.
    None when the task does not take it."""
    keys = canonical(allowed)
    if lang in VARIANTS:
        return lang if lang in keys else None
    return next((k for k in keys if VARIANTS[k].base == lang), None)
