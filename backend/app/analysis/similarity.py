"""Code similarity that survives renamed variables, other comments and layout.

Tokens come from the pygments lexer of the language; names become N, literals L.
Fingerprints are winnowed hashes of token k-grams, as in MOSS.
"""

from collections import Counter
from hashlib import blake2b
from itertools import combinations

from pygments.lexer import Lexer
from pygments.lexers import get_lexer_by_name, guess_lexer
from pygments.lexers.special import TextLexer
from pygments.token import Comment, Literal, Name
from pygments.util import ClassNotFound

from app.analysis.thresholds import COMMON_MIN_WORKS, COMMON_SHARE, K, W

# preprocessor lines (#include <vector>) are code, the rest of Comment is not
_KEPT_COMMENTS = (Comment.Preproc, Comment.PreprocFile)


def _lexer(lang: str, source: str) -> Lexer:
    try:
        return get_lexer_by_name(lang)
    except ClassNotFound:
        pass
    try:
        return guess_lexer(source)
    except ClassNotFound:
        return TextLexer()


def _tokens(lang: str, source: str) -> list[str]:
    tokens: list[str] = []
    for kind, value in _lexer(lang, source).get_tokens(source):
        value = value.strip()
        if not value:
            continue
        if kind in Comment and not any(kind in kept for kept in _KEPT_COMMENTS):
            continue
        if kind in Name:
            tokens.append("N")
        elif kind in Literal:
            # a string is split into quote, body and escape tokens: keep one L
            if not tokens or tokens[-1] != "L":
                tokens.append("L")
        else:
            tokens.append(value)
    return tokens


def _hash(gram: list[str]) -> int:
    # stable across processes, unlike hash() of a str
    digest = blake2b("\x00".join(gram).encode(), digest_size=8).digest()
    return int.from_bytes(digest)


def fingerprint(lang: str, source: str) -> frozenset[int]:
    tokens = _tokens(lang, source)
    if not tokens:
        return frozenset()
    hashes = [_hash(tokens[i : i + K]) for i in range(max(len(tokens) - K + 1, 1))]
    if len(hashes) < W:
        return frozenset({min(hashes)})
    return frozenset(min(hashes[i : i + W]) for i in range(len(hashes) - W + 1))


def similarity(a: frozenset[int], b: frozenset[int]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def find_similar(
    subs: list[tuple[int, str, str]], threshold: float
) -> dict[int, list[tuple[int, float]]]:
    """Pairs of submissions of one task at or over the threshold, both ways.

    Works in different languages are not compared: tokens of two languages
    do not tell anything about copying.
    """
    prints = [
        (sub_id, lang, fingerprint(lang, source)) for sub_id, lang, source in subs
    ]
    found: dict[int, list[tuple[int, float]]] = {sub_id: [] for sub_id, _, _ in subs}
    for (id_a, lang_a, fp_a), (id_b, lang_b, fp_b) in combinations(prints, 2):
        if lang_a != lang_b:
            continue
        score = similarity(fp_a, fp_b)
        if score >= threshold:
            found[id_a].append((id_b, score))
            found[id_b].append((id_a, score))
    for peers in found.values():
        peers.sort(key=lambda peer: (-peer[1], peer[0]))
    return found


def common_prints(prints: list[frozenset[int]]) -> frozenset[int]:
    """Fingerprints most works of a task share (as MOSS takes away the template):
    reading input, printing the answer. Empty when there are too few works."""
    if len(prints) < COMMON_MIN_WORKS:
        return frozenset()
    counts = Counter(h for fp in prints for h in fp)
    return frozenset(h for h, c in counts.items() if c >= COMMON_SHARE * len(prints))
