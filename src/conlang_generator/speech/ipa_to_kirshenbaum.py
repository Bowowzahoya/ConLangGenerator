"""Converts this project's own IPA notation into espeak-ng's Kirshenbaum
ASCII-IPA phoneme mnemonics, for feeding into its ``[[...]]`` bracket
phonetic-input syntax -- espeak-ng has no *direct* IPA input (its own
``--ipa`` flag is output-only), so real synthesis from a word's stored IPA
needs this translation step first.

Kirshenbaum is a real, documented ASCII transliteration of IPA (not
espeak-ng's own arbitrary notation), so a systematic table is buildable --
but this project's own global phoneme pool
(``generation.phonology_gen.ALL_CONSONANTS``/``ALL_VOWELS``) models close
to 200 symbols, including several typologically exotic ones (click
clusters, pharyngealized/breathy/pre-aspirated consonants, apical-vs-
laminal distinctions) Kirshenbaum has no clean 1:1 equivalent for.
Illustrative, not exhaustive, the same honesty standard every other
curated table in this project already holds itself to: ``_BASE_BY_IPA``
covers every *plain* (unmodified) symbol directly; ``convert_symbol``
falls back to stripping a modifier (ejective/aspirated/palatalized/
pharyngealized/breathy/long/nasalized/apical/laminal/syllabic) one at a
time and re-checking the base table, approximating toward the nearest
representable phoneme rather than failing outright. Genuinely unmappable
symbols (most of the click-cluster combinations) fall back to their own
nearest manner-of-articulation letter.

Tone and word-accent marks have no real espeak-ng equivalent at all (it
has no lexical-tone input mechanism) and are dropped entirely -- a known,
permanent limitation, not something this module pretends to solve.

``convert_symbol`` reports which of the above actually happened for a
given symbol (``SymbolConversion.fidelity`` -- exact/approximate/poor),
not just the resulting mnemonic -- ``speech.phoneme_coverage`` builds
eSpeak's own per-word coverage rating directly from it, rather than
duplicating this module's own fallback logic in a second table.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

from conlang_generator.core.phonology import TONE_DIACRITICS, ToneLevel
from conlang_generator.core.romanization import STRESS_MARK, WORD_ACCENT_MARK
from conlang_generator.generation import ipa_tokenizer, phonology_gen

Fidelity = Literal["exact", "approximate", "poor"]
"""How faithfully a symbol's own Kirshenbaum mnemonic represents it --
consumed by ``speech.phoneme_coverage`` to build eSpeak's own per-word
coverage rating (see that module's docstring). ``"exact"``: a clean 1:1
mapping, or one that only appended a lossless marker (length/
nasalization); ``"approximate"``: a real distinction (ejective/
aspirated/palatalized/pharyngealized/breathy/...) was dropped to reach a
mapping; ``"poor"``: a last-resort fallback with no principled mapping
at all."""

_ALL_SYMBOLS: tuple[str, ...] = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(
    v.ipa for v in phonology_gen.ALL_VOWELS
)

_BASE_BY_IPA: dict[str, str] = {
    # --- Plain stops ---
    "p": "p", "b": "b", "t": "t", "d": "d", "k": "k", "g": "g", "ʔ": "?",
    "ʈ": "t.", "ɖ": "d",  # retroflex -- "d." is real Kirshenbaum, but espeak-ng's en-us voice
    # synthesizes it as pure silence (confirmed by direct WAV-amplitude measurement, not just a
    # fidelity guess -- see _ESPEAK_SILENT_UNDER_EN_US below); falls back to plain "d" instead.
    "c": "c", "ɟ": "gj",  # palatal stops -- no clean single letter, approximated
    "q": "q", "ɢ": "g",  # uvular stops -- "g<" is silent under en-us (same issue as "d." above);
    # falls back to plain "g", same as the "ʁ" fricative right below
    "ɓ": "b", "ɗ": "d", "ʄ": "gj`", "ɠ": "g", "ʛ": "q`",  # implosives -- Kirshenbaum's own trailing
    # backtick ("b`"/"d`"/"g`") is silent under en-us for the same reason; falls back to the plain
    # stop, same as "ɖ"/"ɢ" above
    # --- Affricates ---
    "tʃ": "tS", "dʒ": "dZ", "ts": "ts", "dz": "dz", "tɕ": "tS'", "dʑ": "dZ'",
    "tɬ": "tL", "tsʼ": "ts`", "tʃʼ": "tS`", "tɬʼ": "tL`",
    # --- Fricatives ---
    "s": "s", "z": "z", "ʃ": "S", "ʒ": "Z", "x": "x", "ɣ": "Q",
    "ʂ": "s.", "ʐ": "z.", "ɬ": "L", "ħ": "h", "ʕ": "?",  # "H"/"?<" are real Kirshenbaum, but
    # silent under espeak-ng's en-us voice (measured directly -- see _ESPEAK_SILENT_UNDER_EN_US);
    # falls back to plain "h"/"?" instead, losing the pharyngeal-vs-glottal distinction
    "ʜ": "h", "ʢ": "?",  # epiglottal fricatives -- no real Kirshenbaum letter exists for these
    # (genuinely obscure); already an approximation of their pharyngeal cousins just above, so
    # they inherit the same silent-under-en-us fallback those two now use
    "f": "f", "v": "v", "h": "h", "θ": "T", "ð": "D", "ç": "C", "ʝ": "C<",
    "χ": "X", "ʁ": "g",  # "g<" is silent under en-us (same issue as "ɢ" above); falls back to plain "g"
    "β": "B", "ɸ": "f", "ɕ": "S'", "ʑ": "Z'", "ɦ": "h<",  # "P" (ɸ) is silent under en-us;
    # falls back to "f", the nearest real fricative espeak-ng's en-us voice actually has
    "ɭ": "l.", "ɽ": "r", "ʈʂ": "ts.", "ɖʐ": "dz.", "ɴ": "N<", "ʋ": "v", "ɥ": "w",
    # "*." (ɽ, retroflex flap) is silent under en-us; falls back to plain "r"
    "ɫ": "l~",  # velarized ("dark") l -- Kirshenbaum's own tilde velarization mark
    "ɰ": "w",  # velar approximant -- no real Kirshenbaum letter exists; "M2" (extending ɯ's own
    # "M") is silent under en-us, so this falls back to "w" instead
    # --- Nasals ---
    "m": "m", "n": "n", "ŋ": "N", "ɳ": "n.", "ɲ": "nj", "ɱ": "m2",  # labiodental nasal -- no real Kirshenbaum letter; nearest cousin "m" extended the same way
    # --- Liquids/approximants ---
    "l": "l", "ɾ": "*", "r": "r", "j": "j", "w": "w", "ɻ": "r.", "ʎ": "lj",
    "rʲ": "r'",
    # --- Clicks (Kirshenbaum's own real click letters) ---
    # "ǃ" alone ("!", no preceding base letter) is silent under espeak-ng's en-us voice -- every
    # other click mnemonic here already pairs its click letter with a preceding consonant letter
    # ("l!"/"c!"/"lZ!"/"O!"), which is in fact what makes *them* audible; "t!" brings "ǃ" in line
    # with that same pattern instead of standing alone.
    "ǀ": "l!", "ǃ": "t!", "ǂ": "c!", "ǁ": "lZ!", "ʘ": "O!",
    # --- Prenasalized/labial-velar clusters -- no real single-phoneme
    # equivalent; approximated as the plain oral stop (the nasal onset is
    # lost, an honest, documented simplification) ---
    "mb": "b", "nd": "d", "ŋg": "g", "nz": "z", "gb": "gb",
    # --- Plain vowels ---
    "i": "i", "a": "a", "u": "u", "e": "e", "o": "o", "ɛ": "E", "ɔ": "O",
    "ə": "@", "ɪ": "I", "ʊ": "U",
    # The next 7 (+ "ɑ") are real Kirshenbaum codes that are silent under espeak-ng's en-us voice
    # (measured directly, not a guess -- see _ESPEAK_SILENT_UNDER_EN_US below). Each falls back to
    # the nearest vowel en-us *does* voice, consistently dropping rounding to keep frontness for a
    # front-rounded vowel (y/ø/œ -- unmarked cross-linguistically as unrounded) and dropping
    # unroundedness to keep backness for a back-unrounded one (ɯ/ɤ -- unmarked as rounded):
    "ɨ": "i", "æ": "a", "ɐ": "V", "ɑ": "0",
    "y": "i", "ø": "e", "œ": "E", "ɯ": "u", "ɤ": "o",
    "r̩": "3",  # syllabic r -- Kirshenbaum's own rhotic-vowel letter
    # Rhotacized schwa and Mandarin syllabic ɻ̩ -- the real X-SAMPA/
    # Kirshenbaum-family convention for an r-colored vowel is this same
    # "3" (r̩'s own letter just above) plus a trailing backtick, the same
    # rhotic marker the implosive series above reuses for a different
    # purpose. Deliberately identical for both -- see romanization_gen.py's
    # own comment on this pair for why the same collision is intentional
    # there too.
    "ɚ": "3`", "ɻ̩": "3`",
}
"""Every *plain*, unmodified symbol this project's own phoneme pool has --
see this module's own docstring for the fallback strategy covering
everything else (modified consonants, long/nasalized/diphthong vowels,
click clusters)."""

_MODIFIER_STRIP: tuple[tuple[str, str], ...] = (
    ("ʼ", ""),   # ejective
    ("ʰ", ""),   # aspirated (also appears as a *prefix* on a few pre-aspirated symbols)
    ("ʲ", ""),   # palatalized
    ("ˤ", ""),   # pharyngealized
    ("ʱ", ""),   # breathy voiced
    ("ː", ":"),  # long -- Kirshenbaum's own length marker, appended rather than dropped
    ("̃", "~"),  # nasalized (combining tilde) -- Kirshenbaum's own nasalization marker
    ("̥", ""),   # combining ring below (voicelessness)
    ("̺", ""),   # combining inverted bridge below (apical)
    ("̻", ""),   # combining square below (laminal)
)
"""Modifier characters stripped, one at a time, when a symbol has no
direct ``_BASE_BY_IPA`` entry -- each strip re-checks the base table
against the remaining string, so e.g. ``"kʼ"`` (ejective k) falls back to
plain ``"k"``, ``"aː"`` (long a) becomes ``"a:"`` (Kirshenbaum's own
length notation, not silently dropped), and ``"ẽ"`` (nasalized e) becomes
``"e~"``. Order matters only in that length/nasalization are *appended*
to the resolved base rather than just deleted -- every other modifier is
a pure loss of distinctiveness, an honest approximation, not an error.

Matched against the **NFD-decomposed** form of the symbol (see
``convert_symbol``): a nasalized vowel like ``"ã"`` is stored precomposed
(one real Unicode codepoint, U+00E3) in this project's own phoneme pool,
unlike every other modifier here, which is already its own standalone
character -- normalizing first means both cases fall through the same
single code path instead of needing a separate one for nasalization.

A modifier's own ``replacement`` tells fidelity apart too: length/
nasalization *append* a real Kirshenbaum marker (non-empty
``replacement``) -- nothing about the symbol is lost, so stripping only
these keeps ``"exact"`` fidelity; every other modifier here is stripped
to nothing (empty ``replacement``) -- a genuine loss of distinctiveness,
downgrading fidelity to ``"approximate"``."""

_ESPEAK_SILENT_UNDER_EN_US: frozenset[str] = frozenset(
    {
        "ɖ", "ɢ", "ɓ", "ɗ", "ɠ", "ħ", "ʕ", "ʜ", "ʢ", "ʁ", "ɸ", "ɰ", "ɽ", "ǃ",
        "ɨ", "æ", "ɐ", "ɑ", "y", "ø", "œ", "ɯ", "ɤ",
    }
)
"""Symbols whose *real* Kirshenbaum mnemonic (the one a written Kirshenbaum
reference would give -- still documented in this module's own history/
``git blame``) is a genuine 1:1 mapping, but measurably produces *pure
silence* (every PCM sample zero) when actually shelled out to espeak-ng
1.52.0's ``en-us`` voice via ``[[...]]``, not merely a poor approximation
-- verified directly by synthesizing each one (with a trailing schwa for
consonants, alone for vowels, matching ``webui``'s own per-sound playback)
and inspecting the resulting WAV's peak amplitude, not inferred from the
mnemonic's own plausibility. Silent ones all shared one of two shapes:
single bare ASCII digits/punctuation-suffixed codes (the vowels' "&"/"A"/
"6"/"1"/"y"/"Y"/"&2"/"M"/"7", the retroflex/uvular/implosive "."/"<"/"`"
suffixes) that this espeak-ng version's own ``en-us`` phoneme data simply
has no entry for, or (for "ǃ") a click letter used with no preceding base
consonant, unlike every other click mnemonic here. ``_BASE_BY_IPA`` now
maps every symbol in this set to a real, audible fallback instead (plain
"d"/"g"/"h"/"?"/"f"/"r"/"w", or the nearest vowel en-us does voice) --
this set exists purely so ``_APPROXIMATE_DIRECT_HITS`` below and this
module's own tests can point at *why* those particular fallbacks exist,
without re-deriving the measurement. Not consulted by ``convert_symbol``
itself."""

_APPROXIMATE_DIRECT_HITS: frozenset[str] = frozenset(
    {"ɟ", "ʜ", "ʢ", "ɰ", "ɱ", "ʁ", "ʋ", "ɥ", "mb", "nd", "ŋg", "nz"} | _ESPEAK_SILENT_UNDER_EN_US
)
"""Direct ``_BASE_BY_IPA`` entries that are themselves already-documented
approximations, not real 1:1 mappings -- each traceable to that table's
own comments ("no clean single letter"/"no real Kirshenbaum letter
exists"/"the nasal onset is lost") or to ``_ESPEAK_SILENT_UNDER_EN_US``
above (a real mapping that had to be abandoned for an audible one).
Without this, ``convert_symbol`` would report these as ``"exact"`` just
because they hit the table directly, silently defeating the whole point
of a fidelity rating. Deliberately excludes ``"ɚ"``/``"ɻ̩"`` sharing one
letter -- the table frames that convergence as intentional, not a loss."""


@dataclass(frozen=True)
class SymbolConversion:
    mnemonic: str
    fidelity: Fidelity


def convert_symbol(ipa_symbol: str) -> SymbolConversion:
    """Converts one IPA symbol (already tokenized -- see ``convert_word``)
    to its own Kirshenbaum mnemonic, falling back through
    ``_MODIFIER_STRIP`` when there's no direct entry, then (for a
    diphthong -- this project's own two-vowel compound symbols, e.g.
    ``"ai"``/``"au"``) trying to split it into two already-mapped base
    vowels. A genuinely unmappable symbol (most click-cluster
    combinations, e.g. ``"ŋǀʼ"``) falls back to its own nearest manner-
    of-articulation letter -- a click letter for a click cluster, ``"n"``
    for an unmapped nasal, or the symbol's own first character as a last
    resort, never a crash. Each result also carries a ``Fidelity`` rating
    of how faithful that mnemonic actually is -- see this module's own
    docstring and ``_APPROXIMATE_DIRECT_HITS``/``_MODIFIER_STRIP``'s own
    docstrings for the exact rule, consumed by ``speech.phoneme_
    coverage`` to build eSpeak's per-word coverage rating."""
    if ipa_symbol in _BASE_BY_IPA:
        fidelity: Fidelity = "approximate" if ipa_symbol in _APPROXIMATE_DIRECT_HITS else "exact"
        return SymbolConversion(_BASE_BY_IPA[ipa_symbol], fidelity)
    remaining = unicodedata.normalize("NFD", ipa_symbol)
    suffix = ""
    lossy = False
    for modifier, replacement in _MODIFIER_STRIP:
        if modifier in remaining:
            remaining = remaining.replace(modifier, "")
            suffix += replacement
            lossy = lossy or not replacement
            if remaining in _BASE_BY_IPA:
                return SymbolConversion(_BASE_BY_IPA[remaining] + suffix, "approximate" if lossy else "exact")
    for first_vowel, first_kirshenbaum in _BASE_BY_IPA.items():
        if ipa_symbol.startswith(first_vowel) and ipa_symbol[len(first_vowel):] in _BASE_BY_IPA:
            return SymbolConversion(first_kirshenbaum + _BASE_BY_IPA[ipa_symbol[len(first_vowel):]], "exact")
    # A click cluster (e.g. "ŋǀʼ") or other genuinely unmapped combination
    # -- fall back to whichever click letter it contains, else "n" for an
    # unmapped nasal cluster, else the first character as a last resort.
    # Every one of these is a "poor" fidelity fallback, not an approximation
    # of a specific sound. "ǃ" uses "t!" here, same as its own direct
    # _BASE_BY_IPA entry above and for the same reason -- a bare "!" is
    # silent under espeak-ng's en-us voice (see _ESPEAK_SILENT_UNDER_EN_US).
    for click, mnemonic in (("ǀ", "l!"), ("ǃ", "t!"), ("ǂ", "c!"), ("ǁ", "lZ!"), ("ʘ", "O!")):
        if click in ipa_symbol:
            return SymbolConversion(mnemonic, "poor")
    if ipa_symbol.startswith("ŋ"):
        return SymbolConversion("N", "poor")
    return SymbolConversion(remaining[:1] if remaining else "@", "poor")


def convert_word(ipa_text: str, tone_numbers: dict[ToneLevel, str] | None = None) -> str:
    """Converts a whole word's own stored IPA (as ``LexicalEntry.ipa``
    stores it, including ``STRESS_MARK``/``WORD_ACCENT_MARK``/tone
    diacritics) into a Kirshenbaum phoneme string ready to wrap in
    ``[[...]]`` for espeak-ng. ``STRESS_MARK`` becomes Kirshenbaum's own
    leading ``'`` primary-stress marker (placed immediately before the
    stressed syllable's own onset, matching Kirshenbaum's convention of
    marking stress on the syllable, not the vowel); tone diacritics and
    ``WORD_ACCENT_MARK`` are dropped entirely (no real espeak-ng
    equivalent -- see this module's own docstring) unless ``tone_numbers``
    is given: a ``ToneLevel`` -> pitch-contour digits map (eSpeak's Mandarin
    voice reads ``A55``/``A35``/``A214``/``A51`` as its four tones), appended
    right after the tone-bearing vowel."""
    raw_tokens = ipa_tokenizer.tokenize(ipa_text, _ALL_SYMBOLS + (STRESS_MARK, WORD_ACCENT_MARK))
    out: list[str] = []
    pending_stress = False
    for symbol, deco in raw_tokens:
        if symbol == STRESS_MARK:
            pending_stress = True
            continue
        if symbol == WORD_ACCENT_MARK:
            continue
        piece = convert_symbol(symbol).mnemonic
        if tone_numbers:
            tone = next((level for level, mark in TONE_DIACRITICS.items() if mark in deco), None)
            if tone is not None and tone in tone_numbers:
                piece += tone_numbers[tone]
        if pending_stress:
            piece = "'" + piece
            pending_stress = False
        out.append(piece)
    return "".join(out)
