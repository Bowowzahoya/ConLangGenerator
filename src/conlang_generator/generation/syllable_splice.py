"""Coining a word by splicing together syllables lifted from real curated
source-language vocabulary (``reference_languages/lexicons``), instead of
generating one from this run's own rolled inventory/structure the normal
way (``word_builder.build_word``'s own per-syllable generation loop).

Distinct from the two other ``source_languages``-derived mechanisms:
``phonology_gen``'s reference-biased phoneme/structure rolls (statistical --
nudges this run's own inventory and in-word sampling frequencies toward a
source language's declared tendencies, never copies an actual real word) and
``real_words.py``'s whole-word borrowing (copies or deviates one entire real
word, verbatim, per gloss). This module sits in between: each *syllable* of
a coined word is an actual fragment lifted from a real word, but the
syllables making up one coined word usually come from different real words
(even different glosses, even different source languages when more than one
is named) -- the result has no real-world counterpart at all, unlike
``real_words.py``'s output.

Gated per word by ``TraitProfile.syllable_splice_rate`` (the caller rolls
this; this module is unconditional once asked) and, per spliced syllable,
deviated -- exactly one of its onset/nucleus/coda, chosen uniformly --
with probability ``TraitProfile.syllable_splice_deviation_rate`` -- see
``_deviate``. One roll per syllable, not three independent per-slot rolls,
so ``syllable_splice_deviation_rate`` is directly "what fraction of
spliced syllables end up with a replacement," matching how it reads.

Known, deliberate simplifications (explicit limitations, not oversights):
* Only a "clean" syllable -- exactly one vowel token, no fused diphthong/
  offglide nucleus -- is ever lifted as a donor (see ``_donor_syllables``).
  A real word's syllable with a fused nucleus is skipped entirely rather
  than mis-split into a coda that isn't actually consonants.
* A deviation replaces a whole onset/coda slot with one new single symbol,
  never adjusts one member of a multi-consonant cluster in isolation.
* Vowel harmony (when this run's own structure has it) is not enforced on
  a spliced syllable's donor nucleus -- a spliced word can read as a harmony
  exception, the same way a real loanword often does.
"""

from __future__ import annotations

import functools
import random
from typing import NamedTuple

from conlang_generator.core.phonology import PhonemeInventory, SyllableStructure
from conlang_generator.core.spec import SeedExample
from conlang_generator.generation import ipa_tokenizer, phoneme_fit, phonology_gen, word_builder
from conlang_generator.generation.reference_languages import FREQUENCY_TIER_WEIGHTS, ReferenceLanguageProfile
from conlang_generator.generation.reference_languages import real_stress
from conlang_generator.generation.reference_languages.real_lexicon import real_words

_VOWEL_SYMBOLS = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)


class DonorSyllable(NamedTuple):
    onset: tuple[str, ...]
    nucleus: str
    coda: tuple[str, ...]


class SplicedWord(NamedTuple):
    syllables: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...]
    source_languages: tuple[str, ...]
    """Every distinct profile a donor syllable was actually drawn from, in
    first-encountered order (deduplicated) -- lets a caller (``lexicon_
    gen.build_pending_word``) record which real language(s) a spliced word
    actually came from, the same way ``real_words.py`` records one for a
    whole-word borrowing (``LexicalEntry.notes``)."""


@functools.lru_cache(maxsize=None)
def _donor_syllables(profile_name: str) -> tuple[DonorSyllable, ...]:
    """Every "clean" (single-vowel-nucleus) syllable found across
    ``profile_name``'s own curated real vocabulary -- empty for a profile
    with none (``real_lexicon.real_words`` is itself empty for it). Cached:
    this is static per profile, the same convention ``real_words`` and
    ``loan_glosses`` already use."""
    donors: list[DonorSyllable] = []
    for _gloss, (_spelling, ipa) in real_words(profile_name).items():
        toks = real_stress.tokens(ipa, profile_name)
        plain = tuple(s for s, _ in toks)
        starts = real_stress.syllable_starts(toks, profile_name)
        for k, start in enumerate(starts):
            end = starts[k + 1] if k + 1 < len(starts) else len(plain)
            span = plain[start:end]
            vowel_positions = [i for i, s in enumerate(span) if s in _VOWEL_SYMBOLS]
            if len(vowel_positions) != 1:
                continue  # a fused diphthong/offglide nucleus, or a vowelless span -- skip, see module docstring
            v = vowel_positions[0]
            donors.append(DonorSyllable(onset=span[:v], nucleus=span[v], coda=span[v + 1:]))
    return tuple(donors)


def seed_donor_syllables(
    seed_examples: tuple[SeedExample, ...], inventory: PhonemeInventory, structure: SyllableStructure,
) -> tuple[DonorSyllable, ...]:
    """The same "clean syllable" extraction ``_donor_syllables`` does for a
    named profile's curated vocabulary, but for the user's own seed words --
    deliberately *not* routed through ``_donor_syllables``'s ``lru_cache``
    (keyed by profile *name* alone): the pseudo-profile is always named
    ``"seed words"``, but its actual content varies per generation run, so
    caching by that name would leak one run's syllables into another's (a
    real hazard in the long-running web server). Also deliberately not
    ``real_stress.tokens``/``syllable_starts`` (which need a *named*
    profile's own curated phoneme inventory and syllable structure to
    tokenize/syllabify against) -- there's no such curated data for seed
    words, so this tokenizes against *this run's own* ``inventory`` and
    finds the maximal-onset split against *this run's own* ``structure``
    instead. A word whose IPA doesn't resolve to a clean, single-vowel-
    nucleus-per-syllable split abstains entirely for that syllable, same
    "abstain rather than guess wrong" discipline ``phonology_gen.
    _seed_orthography_profile`` already uses for seed spelling."""
    symbols = inventory.all_symbols()
    vowel_symbols = frozenset(inventory.vowel_symbols())
    donors: list[DonorSyllable] = []
    for example in seed_examples:
        if example.ipa is None:
            continue
        tokens = ipa_tokenizer.symbols_only(example.ipa, symbols)
        vowel_positions = [i for i, t in enumerate(tokens) if t in vowel_symbols]
        if not vowel_positions:
            continue  # no nucleus at all -- nothing to lift a syllable from
        starts = [0]
        for prev, nxt in zip(vowel_positions, vowel_positions[1:]):
            run = tokens[prev + 1 : nxt]
            onset_len = 0
            for length in range(min(len(run), 4), 0, -1):
                if structure.is_valid_syllable(run[len(run) - length :], tokens[nxt], ()):
                    onset_len = length
                    break
            starts.append(nxt - onset_len)
        for k, start in enumerate(starts):
            end = starts[k + 1] if k + 1 < len(starts) else len(tokens)
            span = tokens[start:end]
            span_vowel_positions = [i for i, s in enumerate(span) if s in vowel_symbols]
            if len(span_vowel_positions) != 1:
                continue  # fused diphthong/offglide nucleus, or a vowelless span -- skip
            v = span_vowel_positions[0]
            donors.append(DonorSyllable(onset=span[:v], nucleus=span[v], coda=span[v + 1 :]))
    return tuple(donors)


def has_donors(
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    extra_donor_syllables: tuple[DonorSyllable, ...] = (),
) -> bool:
    """Whether any matched profile has curated real vocabulary to splice
    from at all -- the caller's own cheap gate before rolling
    ``syllable_splice_rate``, so a sourceless or uncurated-only run never
    spends an ``rng`` draw it would with every other axis in this project
    stay a no-op for. ``extra_donor_syllables`` (the seed-word pool, see
    ``seed_donor_syllables``) counts too -- matched by the profile literally
    named ``"seed words"``, the same fold-in ``phonology_gen.generate_
    phonology`` already does for its own weighted profiles."""
    return any(_donors_for(p, extra_donor_syllables) for p, _ in weighted_profiles)


def _tier_weight(symbol: str, tiers: dict[str, tuple[str, ...]]) -> float:
    for tier, members in tiers.items():
        if symbol in members:
            return FREQUENCY_TIER_WEIGHTS[tier]
    return FREQUENCY_TIER_WEIGHTS["common"]  # untiered: neutral, same default _resolve_position_multipliers uses


def _commonness(donor: DonorSyllable, profile: ReferenceLanguageProfile) -> float:
    """How "common" ``donor`` is in ``profile``'s own declared positional
    tiers -- the average of each of its member symbols' own tier weight,
    each checked against *its own position's* tier dict (an onset consonant
    against ``onset_frequency_tiers``, etc., never cross-position). Used to
    weight which donor syllable gets picked -- "I also prefer it if common
    syllables are used more often.\""""
    weights = [_tier_weight(s, profile.onset_frequency_tiers) for s in donor.onset]
    weights.append(_tier_weight(donor.nucleus, profile.nucleus_frequency_tiers))
    weights.extend(_tier_weight(s, profile.coda_frequency_tiers) for s in donor.coda)
    return sum(weights) / len(weights)


def _tiered_draw(rng: random.Random, tiers: dict[str, tuple[str, ...]]) -> str | None:
    """A single symbol drawn from every tiered member of ``tiers``,
    weighted by its own tier -- ``None`` when ``tiers`` curates nothing at
    all for this position (a deviation roll is then a no-op, same "nothing
    to replace it with, leave it alone" discipline ``_build_coda`` etc.
    already use elsewhere in this project)."""
    members = [(symbol, FREQUENCY_TIER_WEIGHTS[tier]) for tier, symbols in tiers.items() for symbol in symbols]
    if not members:
        return None
    return rng.choices([symbol for symbol, _ in members], weights=[weight for _, weight in members])[0]


def _donors_for(
    profile: ReferenceLanguageProfile, extra_donor_syllables: tuple[DonorSyllable, ...]
) -> tuple[DonorSyllable, ...]:
    """Routes the seed-word pseudo-profile to its own per-run donor pool
    instead of the named-profile registry (see ``seed_donor_syllables``'s
    own docstring for why it can't be cached by name like every other
    profile)."""
    return extra_donor_syllables if profile.name == "seed words" else _donor_syllables(profile.name)


def _choose_donor(
    rng: random.Random,
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    extra_donor_syllables: tuple[DonorSyllable, ...] = (),
) -> tuple[DonorSyllable, ReferenceLanguageProfile]:
    """One donor syllable: first which matched profile to draw from
    (weighted by ``source_language_weights``, restricted to profiles that
    actually have donor syllables at all), then which of its own donor
    syllables (weighted by ``_commonness``) -- the same two-level "which
    language, then how common within it" shape ``_resolve_position_
    multipliers`` already composes elsewhere."""
    available = tuple((p, w) for p, w in weighted_profiles if _donors_for(p, extra_donor_syllables))
    profile = rng.choices([p for p, _ in available], weights=[w for _, w in available])[0]
    donors = _donors_for(profile, extra_donor_syllables)
    chosen = rng.choices(donors, weights=[_commonness(d, profile) for d in donors])[0]
    return chosen, profile


_DEVIATION_SLOTS = ("onset", "nucleus", "coda")


def _deviate(
    rng: random.Random, donor: DonorSyllable, profile: ReferenceLanguageProfile, deviation_rate: float
) -> DonorSyllable:
    """One roll per syllable (not three independent ones): with probability
    ``deviation_rate``, exactly one of this syllable's onset/nucleus/coda
    (chosen uniformly) is replaced by a fresh tier-weighted draw from
    ``profile``'s own frequency tiers for that position -- see the module
    docstring for why a replaced onset/coda is always a single symbol,
    whatever the donor's own cluster shape was. This one-roll-one-slot
    shape (rather than three independent per-slot rolls) is what makes
    ``deviation_rate`` itself the actual fraction of spliced syllables that
    end up with a replacement -- three independent rolls would compound to
    a noticeably higher rate (``1 - (1 - deviation_rate) ** 3``)."""
    if deviation_rate <= 0.0 or rng.random() >= deviation_rate:
        return donor
    slot = rng.choice(_DEVIATION_SLOTS)
    if slot == "onset":
        replacement = _tiered_draw(rng, profile.onset_frequency_tiers)
        return donor if replacement is None else donor._replace(onset=(replacement,))
    if slot == "nucleus":
        replacement = _tiered_draw(rng, profile.nucleus_frequency_tiers)
        return donor if replacement is None else donor._replace(nucleus=replacement)
    replacement = _tiered_draw(rng, profile.coda_frequency_tiers)
    return donor if replacement is None else donor._replace(coda=(replacement,))


def _fit_and_repair(
    rng: random.Random,
    donor: DonorSyllable,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    prev_coda_final: str | None,
    final: bool,
    initial: bool,
) -> tuple[tuple[str, ...], str, tuple[str, ...]]:
    """``donor``'s own symbols fitted to ``inventory`` (``phoneme_fit.
    nearest_symbol``, the same single-symbol fit ``word_class_gen`` already
    uses to adopt a curated profile's own literal phonemes) and then
    progressively simplified until ``structure`` actually accepts the
    result -- dropping the coda, then narrowing the onset to just its
    nucleus-adjacent consonant (the one real syllabification would also
    call "this syllable's own onset" under maximal-onset), then dropping
    the onset too. Falls all the way back to a freshly-built syllable only
    if none of that is legal either (rare) -- an honest fresh syllable
    beats forcing an invalid one, the same fallback discipline
    ``word_builder._build_coda`` already practices for its own callers."""
    onset = tuple(phoneme_fit.nearest_symbol(s, inventory) for s in donor.onset)
    nucleus = phoneme_fit.nearest_symbol(donor.nucleus, inventory)
    coda = tuple(phoneme_fit.nearest_symbol(s, inventory) for s in donor.coda)
    narrowed_onset = (onset[-1],) if onset else ()
    for candidate_onset, candidate_coda in ((onset, coda), (onset, ()), (narrowed_onset, ()), ((), ())):
        if structure.is_valid_syllable(candidate_onset, nucleus, candidate_coda, final, initial):
            return candidate_onset, nucleus, candidate_coda
    return word_builder._build_syllable_parts(rng, inventory, structure, None, None, prev_coda_final, final, initial)


def build_spliced_word(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    num_syllables: int,
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    deviation_rate: float = 0.0,
    extra_donor_syllables: tuple[DonorSyllable, ...] = (),
) -> SplicedWord | None:
    """A ``num_syllables``-syllable ``SplicedWord``, each syllable
    independently spliced from a real donor syllable (see
    ``_choose_donor``) and optionally deviated (``_deviate``), fitted to
    ``inventory``/``structure`` (``_fit_and_repair``) -- ``.syllables`` is
    ready to pass as ``word_builder.build_word``'s own ``prebuilt_
    syllables``. ``None`` when no profile in ``weighted_profiles`` has any
    curated real vocabulary at all (the caller should fall back to
    ordinary generation). ``extra_donor_syllables`` is the seed-word donor
    pool (see ``seed_donor_syllables``) for whichever profile in
    ``weighted_profiles`` is literally named ``"seed words"``."""
    if not has_donors(weighted_profiles, extra_donor_syllables):
        return None
    syllables: list[tuple[tuple[str, ...], str, tuple[str, ...]]] = []
    languages: list[str] = []
    prev_coda_final: str | None = None
    for i in range(num_syllables):
        donor, profile = _choose_donor(rng, weighted_profiles, extra_donor_syllables)
        donor = _deviate(rng, donor, profile, deviation_rate)
        onset, nucleus, coda = _fit_and_repair(
            rng, donor, inventory, structure, prev_coda_final, i == num_syllables - 1, i == 0,
        )
        syllables.append((onset, nucleus, coda))
        prev_coda_final = coda[-1] if coda else None
        if profile.name not in languages:
            languages.append(profile.name)
    return SplicedWord(tuple(syllables), tuple(languages))
