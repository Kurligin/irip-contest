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
    judge0_id: int | None  # None: Judge0 CE 1.13.1 cannot run this version
    compiler: str  # its version in our Jobe image (sandbox/jobe), as Jobe reports it
    # compiler options, the same in Judge0 (compiler_options) and Jobe (compileargs)
    flags: tuple[str, ...] = ()
    jobe_id: str | None = None  # Jobe's language_id; None: not in our Jobe image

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
    # Python, Go, Rust: the family without its minor, then the exact version
    return f"{v.title.split()[0]} {number}"


# Versions are of our Jobe image (sandbox/jobe/Dockerfile): change them together. Both
# sandboxes check them by their /languages, and /api/languages shows what they report.
# shortcut: Judge0 CE 1.13.1, the second sandbox, runs a variant on its one version of
# the language (GCC 9.2, Python 3.8.1) and names it: "Python 3.12 (3.8.1)".
VARIANTS = {
    v.key: v
    for v in (
        Variant("c", "C", "c", 50, "GCC 14.2.0", jobe_id="c"),
        Variant("cpp17", "C++ 17", "cpp", 54, "GCC 14.2.0", ("-std=gnu++17",), "cpp"),
        # gnu++2a, not gnu++20: the only name Judge0's GCC 9 knows; GCC 14 takes it too
        Variant("cpp20", "C++ 20", "cpp", 54, "GCC 14.2.0", ("-std=gnu++2a",), "cpp"),
        Variant("cpp23", "C++ 23", "cpp", None, "GCC 14.2.0", ("-std=gnu++23",), "cpp"),
        Variant("python312", "Python 3.12", "python", 71, "3.12.3", jobe_id="python3"),
        Variant(
            "python313", "Python 3.13", "python", None, "3.13.18", jobe_id="python313"
        ),
        Variant("go", "Go", "go", 60, "1.27.4", jobe_id="go"),
        # not in our Jobe image: the Rust toolchain alone is 525 MB
        Variant("rust", "Rust", "rust", 73, "1.40.0"),
        Variant("java", "Java", "java", 62, "OpenJDK 21.0.13.1", jobe_id="java"),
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
