"""Fitting a pronunciation to a language's own sounds and syllable rules.

Shared by ``translation/names.py`` (adapting a foreign proper name) and
``generation/real_words.py`` (deviating a real source-language word). Each
sound maps to the nearest inventory phoneme by feature distance (place/
manner/voicing for consonants, height/backness/rounding for vowels), and the
result is repaired to the language's syllable structure -- an epenthetic
vowel is inserted where a cluster/coda is illegal, and a consonant is
dropped only as a last resort. ``fit_ipa`` is deterministic; ``apply_shift``
additionally swaps sounds through a fixed, per-language ``symbol -> symbol``
table (see ``build_deviation_shift``) -- a systematic sound shift, the same
source sound always becoming the same target everywhere in a language, like
a real daughter language's own sound laws (Grimm's Law, the Great Vowel
Shift), rather than independent per-occurrence randomness.
"""

from __future__ import annotations

import random

from conlang_generator.core.phonology import (
    Consonant, Manner, PhonemeInventory, Place, SyllableStructure, Vowel, VowelHeight,
)
from conlang_generator.core.romanization import STRESS_MARK, WORD_ACCENT_MARK
from conlang_generator.generation import ipa_tokenizer, phonology_gen

_PLACE_ORDER = {place: i for i, place in enumerate(Place)}
_HEIGHT_ORDER = {height: i for i, height in enumerate(VowelHeight)}
_BACKNESS_ORDER = {"front": 0, "central": 1, "back": 2}
_CONSONANT_BY_IPA = {c.ipa: c for c in phonology_gen.ALL_CONSONANTS}
_VOWEL_BY_IPA = {v.ipa: v for v in phonology_gen.ALL_VOWELS}
ALL_SYMBOLS = tuple(_CONSONANT_BY_IPA) + tuple(_VOWEL_BY_IPA)

# Manners that sound alike enough to substitute at low cost.
_MANNER_COST: dict[frozenset[Manner], float] = {
    frozenset({Manner.STOP, Manner.AFFRICATE}): 1.0,
    frozenset({Manner.FRICATIVE, Manner.AFFRICATE}): 1.0,
    frozenset({Manner.TAP, Manner.TRILL}): 0.5,
    frozenset({Manner.TAP, Manner.APPROXIMANT}): 1.0,
    frozenset({Manner.TRILL, Manner.APPROXIMANT}): 1.5,
    frozenset({Manner.APPROXIMANT, Manner.LATERAL_APPROXIMANT}): 1.0,
    frozenset({Manner.TAP, Manner.LATERAL_APPROXIMANT}): 1.0,
    frozenset({Manner.TRILL, Manner.LATERAL_APPROXIMANT}): 1.5,
    frozenset({Manner.STOP, Manner.FRICATIVE}): 2.0,
    frozenset({Manner.STOP, Manner.NASAL}): 2.0,
}


def _consonant_distance(source: Consonant, target: Consonant) -> float:
    if source.ipa == target.ipa:
        return 0.0
    cost = 1.5 * abs(_PLACE_ORDER[source.place] - _PLACE_ORDER[target.place])
    if source.manner is not target.manner:
        cost += _MANNER_COST.get(frozenset({source.manner, target.manner}), 4.0)
    if source.voiced != target.voiced:
        cost += 1.0
    for attribute in ("ejective", "aspirated", "pharyngealized", "long", "palatalized", "breathy"):
        if getattr(source, attribute) != getattr(target, attribute):
            cost += 0.75
    return cost


def _vowel_distance(source: Vowel, target: Vowel) -> float:
    if source.ipa == target.ipa:
        return 0.0
    cost = 1.0 * abs(_HEIGHT_ORDER[source.height] - _HEIGHT_ORDER[target.height])
    cost += 1.5 * abs(_BACKNESS_ORDER[source.backness.value] - _BACKNESS_ORDER[target.backness.value])
    if source.rounded != target.rounded:
        cost += 1.0
    for attribute in ("long", "diphthong", "nasalized"):
        if getattr(source, attribute) != getattr(target, attribute):
            cost += 0.75
    return cost


def _nearest(symbol: str, inventory: PhonemeInventory) -> tuple[str, bool]:
    """The closest inventory phoneme to a foreign ``symbol``, and whether
    it is a vowel."""
    if symbol in _VOWEL_BY_IPA:
        source = _VOWEL_BY_IPA[symbol]
        best = min(inventory.vowels, key=lambda v: (_vowel_distance(source, v), -v.prevalence, v.ipa))
        return best.ipa, True
    source_c = _CONSONANT_BY_IPA[symbol]
    best_c = min(inventory.consonants, key=lambda c: (_consonant_distance(source_c, c), -c.prevalence, c.ipa))
    return best_c.ipa, False


def nearest_symbol(symbol: str, inventory: PhonemeInventory) -> str:
    """Public, single-symbol wrapper around ``_nearest`` -- for a caller
    (``word_class_gen.generate_word_classes``) that just needs to fit one
    literal curated-profile phoneme against this run's own inventory, not
    a whole word's worth of segmental repair. Returns ``symbol`` itself
    when it's already in ``inventory`` (zero feature distance to itself
    is always the unique minimum), so this is safe to call unconditionally
    rather than needing a membership check first."""
    return _nearest(symbol, inventory)[0]


def sound_correspondence(old_inventory: PhonemeInventory, new_inventory: PhonemeInventory) -> dict[str, str]:
    """For every symbol in ``old_inventory``, the symbol in ``new_inventory``
    it's nearest to by feature distance -- the exact same per-symbol match
    ``fit_ipa`` itself uses internally, exposed standalone so a caller (the
    Tweak tab's own preview) can show the sound-level correspondence
    directly, independent of which specific words happen to use which
    sounds. A symbol unchanged by the new inventory simply maps to itself."""
    return {symbol: _nearest(symbol, new_inventory)[0] for symbol in old_inventory.all_symbols()}


def epenthetic_vowel(inventory: PhonemeInventory) -> str:
    """The language's own most natural filler vowel: a schwa/central mid
    vowel when it has one, else its most prevalent plain vowel. Public --
    also reused by ``word_builder``'s own curated-affix safety check (see
    its own docstring), not just this module's internal repair loop."""
    plain = [v for v in inventory.vowels if not (v.long or v.diphthong or v.nasalized)] or list(inventory.vowels)
    central = [v for v in plain if v.backness.value == "central"]
    return max(central or plain, key=lambda v: (v.prevalence, v.ipa)).ipa


def fit_ipa(guessed_ipa: str, inventory: PhonemeInventory, structure: SyllableStructure) -> str:
    """Re-fits a pronunciation to ``inventory`` and ``structure`` (see the
    module docstring). When the word's own sounds already all fit
    ``inventory`` exactly and its syllable shape already satisfies
    ``structure`` -- the common case when re-fitting against an
    unchanged or byte-identical inventory/structure (e.g. a Tweak with
    no actual phonology-affecting override) -- this returns
    ``guessed_ipa`` completely unchanged, stress/word-accent marks
    included, rather than the stripped-and-rebuilt string every other
    case produces. Without this, re-fitting a word that needed no
    repair at all still silently dropped its own stress mark on every
    call, which is wrong on its own terms (nothing here should ever
    need touching) and specifically broke Tweak's own "no actual
    change" case for every multi-syllable word."""
    stripped = guessed_ipa.replace(STRESS_MARK, "").replace(WORD_ACCENT_MARK, "")
    symbols = ipa_tokenizer.symbols_only(stripped, ALL_SYMBOLS)
    tokens: list[tuple[str, bool]] = [_nearest(s, inventory) for s in symbols]
    repaired = _repair(tokens, inventory, structure)
    if repaired == stripped:
        return guessed_ipa
    return repaired


def _resync(
    tokens: list[tuple[str, bool]], all_symbols: tuple[str, ...], vowel_symbols: frozenset[str]
) -> list[tuple[str, bool]]:
    """Re-tokenizes the joined string against the inventory's own symbol
    set and rebuilds the token list from that -- keeps ``_repair``'s own
    notion of token boundaries from silently diverging from what the
    string actually reads back as. An epenthetic vowel landing next to
    another vowel can fuse into a single diphthong symbol the inventory
    also has (e.g. a dropped consonant leaving ``a`` and ``i`` adjacent,
    which then reads back as the diphthong ``ai``), merging what
    ``_repair`` still thinks are two separate syllable nuclei into one --
    the same silent-fusion risk ``sonority._reads_back_as_pair`` already
    guards onset/coda consonant clusters against, just on the vowel side
    and after the fact (re-tokenize and check) rather than before it
    (only ever offer pairs already known to read back clean)."""
    joined = "".join(symbol for symbol, _ in tokens)
    resynced = ipa_tokenizer.symbols_only(joined, all_symbols)
    return [(symbol, symbol in vowel_symbols) for symbol in resynced]


def _repair(tokens: list[tuple[str, bool]], inventory: PhonemeInventory, structure: SyllableStructure) -> str:
    epenthetic = epenthetic_vowel(inventory)
    all_symbols = inventory.all_symbols()
    vowel_symbols = frozenset(v.ipa for v in inventory.vowels)

    tokens = _resync(tokens, all_symbols, vowel_symbols)
    if not any(is_vowel for _, is_vowel in tokens):
        tokens.append((epenthetic, True))
        tokens = _resync(tokens, all_symbols, vowel_symbols)

    for _ in range(4 * len(tokens) + 8):
        problem = first_problem(tokens, structure)
        if problem is None:
            break
        index, drop = problem
        if drop:
            del tokens[index]
        else:
            tokens.insert(index, (epenthetic, True))
        if not any(is_vowel for _, is_vowel in tokens):
            tokens.append((epenthetic, True))
        tokens = _resync(tokens, all_symbols, vowel_symbols)
    return "".join(symbol for symbol, _ in tokens)


def first_problem(tokens: list[tuple[str, bool]], structure: SyllableStructure) -> tuple[int, bool] | None:
    """The first spot where ``tokens`` isn't a legal word, as ``(index,
    drop)``: insert an epenthetic vowel *at* ``index``, or (``drop``) delete
    the consonant there because no vowel can rescue it."""
    nuclei = [i for i, (_, is_vowel) in enumerate(tokens) if is_vowel]
    onset: tuple[str, ...] = ()
    onset_start = 0
    for n, nucleus_index in enumerate(nuclei):
        nucleus = tokens[nucleus_index][0]
        # consonants between this nucleus and the next (or word end)
        run_start = nucleus_index + 1
        run_end = nuclei[n + 1] if n + 1 < len(nuclei) else len(tokens)
        run = tuple(symbol for symbol, _ in tokens[run_start:run_end])
        if n == 0:
            leading = tuple(symbol for symbol, _ in tokens[:nucleus_index])
            if not structure.is_valid_syllable(leading, nucleus, (), initial=True):
                return _fix_leading(leading, nucleus, structure)
            onset = leading

        if n + 1 == len(nuclei):
            if structure.is_valid_syllable(onset, nucleus, run, final=True, initial=(n == 0)):
                return None
            return _fix_final(onset, nucleus, run, run_start, structure)

        next_nucleus = tokens[nuclei[n + 1]][0]
        split = _find_split(onset, nucleus, run, next_nucleus, structure, initial=(n == 0))
        if split is None:
            if len(run) == 1:
                return run_start, True
            return run_start + 1, False
        onset = run[split:]
    return None


def _find_split(
    onset: tuple[str, ...], nucleus: str, run: tuple[str, ...], next_nucleus: str, structure: SyllableStructure,
    initial: bool = False,
) -> int | None:
    """How many of ``run``'s consonants close this syllable as its coda (the
    rest open the next syllable as its onset) -- maximal onset first."""
    for coda_len in range(len(run) + 1):
        coda, next_onset = run[:coda_len], run[coda_len:]
        if not structure.is_valid_syllable(onset, nucleus, coda, initial=initial):
            continue
        if not structure.is_valid_syllable(next_onset, next_nucleus, ()):
            continue
        if not structure.is_valid_boundary(coda[-1] if coda else None, next_onset[0] if next_onset else None):
            continue
        return coda_len
    return None


def _fix_leading(leading: tuple[str, ...], nucleus: str, structure: SyllableStructure) -> tuple[int, bool]:
    if len(leading) <= 1:
        return 0, True  # a lone consonant this language never allows to open a word
    return 1, False


def _fix_final(
    onset: tuple[str, ...], nucleus: str, coda: tuple[str, ...], coda_start: int, structure: SyllableStructure
) -> tuple[int, bool]:
    if len(coda) == 1:
        return coda_start + 1, False  # give the lone final consonant a vowel to lean on
    return coda_start + 1, False


def neighbours(symbol: str, inventory: PhonemeInventory, count: int = 3) -> list[str]:
    """The ``count`` inventory phonemes nearest ``symbol`` (same class),
    excluding ``symbol`` itself. Public (promoted from ``_neighbours``) --
    shared with ``generation/romanization_gen.py``'s own "reading drift"
    mechanism, the same nearby-sound-substitution idea ``build_deviation_
    shift`` already uses below, just picking a target grapheme to reassign
    rather than a target sound to pronounce."""
    if symbol in _VOWEL_BY_IPA or symbol in {v.ipa for v in inventory.vowels}:
        source = _VOWEL_BY_IPA.get(symbol)
        pool = [v for v in inventory.vowels if v.ipa != symbol]
        if source is not None:
            pool.sort(key=lambda v: (_vowel_distance(source, v), v.ipa))
        return [v.ipa for v in pool[:count]]
    source_c = _CONSONANT_BY_IPA.get(symbol)
    pool_c = [c for c in inventory.consonants if c.ipa != symbol]
    if source_c is not None:
        pool_c.sort(key=lambda c: (_consonant_distance(source_c, c), c.ipa))
    return [c.ipa for c in pool_c[:count]]


def build_deviation_shift(inventory: PhonemeInventory, rng: random.Random, rate: float) -> dict[str, str]:
    """A fixed, per-language ``symbol -> symbol`` table: one roll per
    inventory symbol (not per occurrence), so a shifted sound becomes the
    SAME neighbour everywhere it occurs, across every deviated word in this
    language -- a systematic sound shift (the kind a real daughter
    language's own sound laws, e.g. Grimm's Law, actually produce), rather
    than independent per-occurrence randomness. A symbol absent from the
    returned dict is unaffected (maps to itself)."""
    shift: dict[str, str] = {}
    for symbol in inventory.all_symbols():
        if rng.random() < rate:
            nearby = neighbours(symbol, inventory)
            if nearby:
                shift[symbol] = rng.choice(nearby)
    return shift


def apply_shift(ipa: str, inventory: PhonemeInventory, structure: SyllableStructure, shift: dict[str, str]) -> str:
    """Like ``fit_ipa``, but each sound also passes through this language's
    own fixed ``shift`` table (see ``build_deviation_shift``) before
    syllable repair -- a looser variant of the same word that still uses
    only this language's own sounds and syllable shapes, and shifts the
    same way every time."""
    symbols = ipa_tokenizer.symbols_only(ipa.replace(STRESS_MARK, "").replace(WORD_ACCENT_MARK, ""), ALL_SYMBOLS)
    tokens: list[tuple[str, bool]] = []
    for symbol in symbols:
        mapped, is_vowel = _nearest(symbol, inventory)
        mapped = shift.get(mapped, mapped)
        tokens.append((mapped, is_vowel))
    return _repair(tokens, inventory, structure)
