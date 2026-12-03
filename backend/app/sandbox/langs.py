"""Language variants: a language with its exact version, the one the work is run with.

A task lists variants (`cpp17`, `cpp20`, `python312`); a submission stores the one it
was sent in. Analysis, highlighting and file extensions go by the base language (`cpp`).
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Variant:
    key: str
    title: str  # "C++ 20"
    base: str  # "cpp": for analysis, highlighting and file extensions
    compiler: str  # its version in our Jobe image (sandbox/jobe), as Jobe reports it
    jobe_id: str  # Jobe's language_id
    # compiler options: Jobe's compileargs
    flags: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return label(self.key, self.compiler)


def label(key: str, version: str) -> str:
    """A variant with the version that runs it, one look everywhere: "Python 3.12.3",
    "C++17, GCC 14.2", "Go 1.27.4", "Java 21". `version` as a sandbox reports it:
    "GCC 14.2.0", "14.2.0", "OpenJDK 21.0.13.1"."""
    v = VARIANTS[ALIASES.get(key, key)]
    number = version.removeprefix("OpenJDK ").removeprefix("GCC ").strip()
    if v.base in ("c", "cpp"):
        # the patch level says nothing to a teacher
        return f"{v.title.replace(' ', '')}, GCC {'.'.join(number.split('.')[:2])}"
    if v.base == "java":
        return f"Java {number.split('.')[0]}"
    # Python, Go: the family without its minor, then the exact version
    return f"{v.title.split()[0]} {number}"


# The variants of our Jobe image (sandbox/jobe/Dockerfile), its versions: change them
# together. Jobe checks them by its /languages, /api/languages shows what it reports.
# No Rust: its toolchain alone is 525 MB.
VARIANTS = {
    v.key: v
    for v in (
        Variant("c", "C", "c", "GCC 14.2.0", "c"),
        Variant("cpp17", "C++ 17", "cpp", "GCC 14.2.0", "cpp", ("-std=gnu++17",)),
        Variant("cpp20", "C++ 20", "cpp", "GCC 14.2.0", "cpp", ("-std=gnu++20",)),
        Variant("cpp23", "C++ 23", "cpp", "GCC 14.2.0", "cpp", ("-std=gnu++23",)),
        Variant("python312", "Python 3.12", "python", "3.12.3", "python3"),
        Variant("python313", "Python 3.13", "python", "3.13.18", "python313"),
        Variant("go", "Go", "go", "1.27.4", "go"),
        Variant("java", "Java", "java", "OpenJDK 21.0.13.1", "java"),
    )
}
# values stored before the variants: a base language means its default variant
ALIASES = {"cpp": "cpp17", "python": "python312"}


def variant(key: str) -> Variant:
    """The variant of a key or an old value ("cpp"); KeyError when unknown."""
    return VARIANTS[ALIASES.get(key, key)]


def base_lang(key: str) -> str:
    """Base language of a variant; an unknown key is returned as it is."""
    v = VARIANTS.get(ALIASES.get(key, key))
    return v.base if v else key


def display_name(key: str) -> str:
    """Name with the version, "C++ 17 (GCC 14.2.0)"; an unknown key as it is."""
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
