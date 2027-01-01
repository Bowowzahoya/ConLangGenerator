"""Per-sound/cluster provenance for an already-generated word: which
matched source(s), if any, actually attest a given symbol or consonant
run, vs. ``"own"`` (drawn from the generic pool, attested by none of
them). Explainability for the web UI's word list -- answering "where did
this sound/cluster come from?" for a word that was *coined*, not borrowed
wholesale (that's the pre-existing, unrelated whole-word ``LexicalEntry.
real_word`` provenance).

``matched`` is deliberately generic -- this module has no idea whether a
given entry is a real named ``TraitProfile.source_languages`` profile or
the caller's own "seed words" pseudo-profile (``phonology_gen.seed_
structural_profile``); either way it's just a ``ReferenceLanguageProfile``
with a ``.name`` and some curated symbols/clusters. The web UI (``webui/
app.py``'s own ``_seed_provenance_profile``) is what actually appends the
seed profile to ``matched`` when the user's own seed words are in play --
without that, a verbatim seed word's own sounds would misleadingly read as
``"own"`` (attested by no *named* source) instead of being correctly
attributed to the user's own words.

Deliberately a read-only, post-hoc computation over a finished word's own
IPA, not something recorded during generation -- the same "derived, not
curated, computed on demand" shape ``cluster_mining.py`` already uses for
mined cluster frequency, and cheap enough (tiny profile inventories, one
pass over one word's tokens) to run per request rather than cache.
"""

from __future__ import annotations

from conlang_generator.core.romanization import STRESS_MARK, WORD_ACCENT_MARK, RomanizationScheme
from conlang_generator.generation import ipa_tokenizer, phonology_gen
from conlang_generator.generation.reference_languages import ReferenceLanguageProfile

_VOWEL_SYMBOLS = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
_GLOBAL_SYMBOLS = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(_VOWEL_SYMBOLS)
_KNOWN_SYMBOLS = _GLOBAL_SYMBOLS + (STRESS_MARK, WORD_ACCENT_MARK)
"""Every symbol the generator can ever draw from, plus the two structural
marks -- unlike ``lexicon_audit._known_symbols``, not scoped to one
profile's own curated set: a generated word's IPA can mix symbols from
several matched sources (or none), so tokenizing needs the *whole* pool to
always split correctly, regardless of which profiles happen to be
matched. Attribution (which profile(s) actually declare a symbol/cluster)
is a separate, later step -- see ``_symbol_sources``/``_cluster_sources``."""

MatchedProfiles = tuple[tuple[ReferenceLanguageProfile, float], ...]

_ONSET_CLUSTER_FIELDS = {
    2: "attested_onset_clusters",
    3: "attested_onset_triples",
    4: "attested_onset_quads",
}
_CODA_CLUSTER_FIELDS = {
    2: "attested_coda_clusters",
    3: "attested_coda_triples",
    4: "attested_coda_quads",
}


def _symbol_sources(symbol: str, matched: MatchedProfiles) -> list[str]:
    hits = [profile.name for profile, _ in matched if symbol in profile.symbols()]
    return hits if hits else ["own"]


def _cluster_sources(run: tuple[str, ...], matched: MatchedProfiles, *, coda: bool) -> list[str]:
    """Only the exact curated cluster list counts (a profile declaring
    ``k`` and ``r`` individually does *not* mean it attests ``kr`` as a
    cluster) -- empty, not ``["own"]``, when nothing matches: callers fall
    back to per-symbol attribution in that case, the same split this
    project's own ``cluster_inventory_strictness`` already treats
    differently from plain symbol-inventory membership."""
    field = (_CODA_CLUSTER_FIELDS if coda else _ONSET_CLUSTER_FIELDS).get(len(run))
    if field is None:
        return []
    return [profile.name for profile, _ in matched if run in getattr(profile, field)]


def _token_kind(symbol: str) -> str:
    if symbol in (STRESS_MARK, WORD_ACCENT_MARK):
        return "mark"
    if symbol in _VOWEL_SYMBOLS:
        return "vowel"
    return "consonant"


def word_sound_provenance(ipa: str, matched: MatchedProfiles) -> list[dict]:
    """An ordered list of ``{"text": <ipa substring>, "sources": [...]}``
    segments that concatenate back to ``ipa`` exactly. A maximal consonant
    run (onset-side, or coda-side when it reaches the very end of the word
    -- mirrors ``cluster_mining._runs``'s own onset-vs-coda split) becomes
    one segment, attributed to whichever matched profile(s) curate that
    *exact* cluster, when at least one does;
    otherwise it falls back to one segment per symbol. A structural mark
    (``STRESS_MARK``/``WORD_ACCENT_MARK``) is its own segment with
    ``sources: []`` -- not a sound, so never attributed to anyone.
    ``matched`` empty (no source languages at all) makes every real sound
    ``["own"]`` -- correct, not a special case."""
    tokens = ipa_tokenizer.tokenize(ipa, _KNOWN_SYMBOLS)
    runs: list[tuple[str, int, int]] = []
    i = 0
    while i < len(tokens):
        kind = _token_kind(tokens[i][0])
        j = i + 1
        while j < len(tokens) and _token_kind(tokens[j][0]) == kind:
            j += 1
        runs.append((kind, i, j))
        i = j

    segments: list[dict] = []
    for kind, start, end in runs:
        run_tokens = tokens[start:end]
        if kind == "mark":
            segments.append({"text": "".join(sym + deco for sym, deco in run_tokens), "sources": []})
            continue
        if kind == "vowel":
            for symbol, deco in run_tokens:
                segments.append({"text": symbol + deco, "sources": _symbol_sources(symbol, matched)})
            continue
        run = tuple(symbol for symbol, _ in run_tokens)
        if len(run) >= 2:
            # Coda-side (an unambiguous word-final consonant run) only
            # when nothing follows it at all -- *not* "the last consonant
            # run in the word", which would wrongly call a word-*initial*
            # cluster ("tra", with no trailing consonants at all) coda-
            # side just for having no later consonant run to beat it.
            # Mirrors `cluster_mining._runs`'s own onset-vs-coda split.
            sources = _cluster_sources(run, matched, coda=end == len(tokens))
            if sources:
                segments.append({"text": "".join(sym + deco for sym, deco in run_tokens), "sources": sources})
                continue
        for symbol, deco in run_tokens:
            segments.append({"text": symbol + deco, "sources": _symbol_sources(symbol, matched)})
    return segments


def word_romanization_provenance(
    ipa_segments: list[dict], scheme: RomanizationScheme, actual_romanization: str
) -> dict:
    """Best-effort spelling breakdown mirroring ``ipa_segments``: each
    segment's own IPA substring is romanized in isolation via this
    language's own already-resolved ``scheme.apply`` (the same call a
    whole word's spelling already goes through), carrying over its
    ``sources``. Structural marks (``sources: []``) are skipped -- they're
    consumed silently by ``apply()`` on a real full word and carry no
    letter of their own.

    Applying each segment in isolation necessarily drops any *cross*-
    segment context a real romanization can depend on (Korean's own p/t/k
    onset-vs-coda spelling; Spanish's stress-dependent accent marking,
    which needs the stress mark this function already strips out as its
    own segment) -- so the reconstruction is compared against this word's
    real, already-stored ``actual_romanization`` and flagged ``approximate``
    when they differ, rather than silently shown as if it were exact. See
    this module's own docstring: a disclosed simplification, not a bug."""
    chunks = [
        {"text": scheme.apply(segment["text"]), "sources": segment["sources"]}
        for segment in ipa_segments
        if segment["sources"]
    ]
    reconstructed = "".join(chunk["text"] for chunk in chunks)
    return {"segments": chunks, "approximate": reconstructed != actual_romanization}
