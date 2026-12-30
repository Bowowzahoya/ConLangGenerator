"""Deterministic, phonotactically-valid word construction from a seeded RNG.

This is the one place that actually assembles IPA strings; it's reused for
whole lexicon entries (multiple syllables) and short grammatical affixes
(one syllable), so both are guaranteed to obey the language's own
``SyllableStructure`` -- with one documented exception: a matched
reference profile's own *curated* ``WordClass`` prefix/suffix is real
morpheme data, not built by this module at all, and can assume a stem
shape its own real source language usually has but an arbitrary invented
stem doesn't always share. See ``safe_affix_junction``'s own docstring.

Phoneme selection is weighted by each candidate's ``prevalence`` (see
``core/phonology.py``) rather than uniform -- the same phonemes that are
more likely to be *in* a language's inventory are also more likely to show
up often *within* words once they are (the schwa-in-English effect).
"""

from __future__ import annotations

import random
from typing import Callable

from conlang_generator.core.phonology import (
    Consonant,
    Manner,
    PhonemeInventory,
    SyllableStructure,
    Vowel,
    VowelBackness,
    VowelHeight,
)
from conlang_generator.generation import phoneme_fit, stress_gen, word_accent_gen, word_phonology

_SMALL_HEIGHTS = (VowelHeight.CLOSE, VowelHeight.NEAR_CLOSE)
_BIG_HEIGHTS = (VowelHeight.OPEN, VowelHeight.NEAR_OPEN)
_OPEN_HEIGHTS = (VowelHeight.OPEN, VowelHeight.NEAR_OPEN)


def weighted_choice(rng: random.Random, options: tuple, multipliers: dict[str, float] | None = None):
    """``multipliers`` (symbol -> multiplier on top of its own
    ``prevalence``, e.g. ``SyllableStructure.onset_symbol_multipliers``)
    is an in-word sampling-frequency adjustment, not a replacement for
    ``prevalence`` -- a symbol absent from it keeps its plain
    ``prevalence`` unchanged (multiplier ``1.0``). ``None`` (every
    existing caller except ``_build_onset``/``_build_coda``/
    ``_choose_nucleus``) is a full no-op, byte-identical to this
    function before ``multipliers`` existed."""
    m = multipliers or {}
    weights = [max(o.prevalence * m.get(o.ipa, 1.0), 0.001) for o in options]
    return rng.choices(options, weights=weights)[0]


def _cluster_weight(
    cluster: tuple[str, str],
    by_symbol: dict[str, float],
    multipliers: dict[str, float] | None = None,
    cluster_multipliers: dict[tuple[str, ...], float] | None = None,
) -> float:
    m = multipliers or {}
    w0 = by_symbol.get(cluster[0], 0.001) * m.get(cluster[0], 1.0)
    w1 = by_symbol.get(cluster[1], 0.001) * m.get(cluster[1], 1.0)
    cluster_m = (cluster_multipliers or {}).get(cluster, 1.0)
    return max(w0 * w1 * cluster_m, 0.001)


def _cluster_draw_rates(
    cluster_generation_share: float | None, default_pair: float, default_triple: float
) -> tuple[float, float]:
    """``cluster_generation_share`` (``TraitProfile``'s own field) replaces
    the pair-cluster draw rate directly and scales the triple/quad rate to
    preserve this position's own existing pair:triple ratio (so the dial
    stays a single number, not two independently-tuned ones); ``None``
    (the default -- every caller before this field existed) returns both
    literal rates unchanged."""
    if cluster_generation_share is None:
        return default_pair, default_triple
    return cluster_generation_share, cluster_generation_share * (default_triple / default_pair)


def _filter_by_adjacency(items: tuple, key: Callable, is_legal: Callable[[str], bool]) -> tuple:
    """Narrows ``items`` (cluster tuples or single-consonant/vowel
    candidates) to those whose adjacency-relevant member -- extracted by
    ``key`` -- ``is_legal`` accepts. Same "only narrow if it doesn't go
    empty" defensive shape used throughout this module for every other
    hard local constraint (``_choose_nucleus``'s onset-nucleus filter,
    ``excluded_onset_consonants``/``excluded_coda_consonants`` above)."""
    legal = tuple(item for item in items if is_legal(key(item)))
    return legal or items


def _build_onset(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    prev_coda_final: str | None = None,
    initial: bool = True,
    cluster_generation_share: float | None = None,
) -> tuple[str, ...]:
    """``initial``: the word's first syllable (also the default, for a lone
    syllable), which the word-initial-only restriction applies to."""
    if structure.max_onset == 0:
        return ()
    onset_multipliers = dict(structure.onset_symbol_multipliers)
    onset_cluster_multipliers = dict(structure.onset_cluster_multipliers)
    excluded_first = structure.excluded_initial_onset_consonants if initial else ()
    pair_rate, triple_rate = _cluster_draw_rates(cluster_generation_share, 0.3, 0.1)
    # Only a language with curated triples spends this draw (see `allowed_onset_triples`).
    if (structure.allowed_onset_triples or structure.allowed_onset_quads) and rng.random() < triple_rate:
        triples = tuple(
            t for t in structure.allowed_onset_triples + structure.allowed_onset_quads if t[0] not in excluded_first
        )
        if structure.allowed_onset_nucleus_pairs is not None:
            # Same "zero legal pairings for the nucleus-adjacent symbol"
            # guard as the single-consonant candidates below, extended to
            # the cluster's *last* member -- that's the one `_choose_
            # nucleus` actually filters against, not the cluster's first.
            paired_onsets = {pair[0] for pair in structure.allowed_onset_nucleus_pairs}
            triples = tuple(t for t in triples if t[-1] in paired_onsets) or triples
        if prev_coda_final is not None:
            triples = _filter_by_adjacency(
                triples, key=lambda c: c[0], is_legal=lambda s: structure.is_valid_boundary(prev_coda_final, s)
            )
        if triples:
            by_symbol = {c.ipa: c.prevalence for c in inventory.consonants}
            return rng.choices(
                triples, weights=[_cluster_weight(c, by_symbol, onset_multipliers, onset_cluster_multipliers) for c in triples]
            )[0]
    if structure.max_onset >= 2 and structure.allowed_onset_clusters and rng.random() < pair_rate:
        clusters = tuple(c for c in structure.allowed_onset_clusters if c[0] not in excluded_first) or structure.allowed_onset_clusters
        if structure.allowed_onset_nucleus_pairs is not None:
            # Same guard as the triples/quads branch above and the single-
            # consonant branch below: a cluster whose last member (the one
            # adjacent to the nucleus) has zero entries in the whitelist at
            # all would otherwise force `_choose_nucleus` into its "ignore
            # the restriction rather than crash" fallback, producing a
            # pair `is_valid_syllable` then correctly rejects.
            paired_onsets = {pair[0] for pair in structure.allowed_onset_nucleus_pairs}
            clusters = tuple(c for c in clusters if c[-1] in paired_onsets) or clusters
        if prev_coda_final is not None:
            clusters = _filter_by_adjacency(
                clusters, key=lambda c: c[0], is_legal=lambda s: structure.is_valid_boundary(prev_coda_final, s)
            )
        by_symbol = {c.ipa: c.prevalence for c in inventory.consonants}
        weights = [_cluster_weight(c, by_symbol, onset_multipliers, onset_cluster_multipliers) for c in clusters]
        return rng.choices(clusters, weights=weights)[0]
    candidates = inventory.consonants
    if excluded_first:
        candidates = tuple(c for c in candidates if c.ipa not in excluded_first) or candidates
    if structure.excluded_onset_consonants:
        # `or candidates` is defensive, same fallback shape `_build_coda`
        # already uses for `excluded_coda_consonants` -- not expected to
        # fire in practice, since a restricted-onset symbol is only ever
        # added when it's already present in the inventory.
        restricted = tuple(c for c in candidates if c.ipa not in structure.excluded_onset_consonants) or candidates
        candidates = restricted
    if structure.allowed_onset_nucleus_pairs is not None:
        # A consonant with zero entries at all in the whitelist (e.g. one
        # sound change introduced after the whitelist was built) would
        # force `_choose_nucleus` into its own documented "ignore the
        # restriction rather than crash" fallback -- avoided here instead,
        # by never choosing such a consonant as a single-onset candidate
        # in the first place when a legal one is available. Same `or
        # candidates` defensive shape as the exclusion filter just above.
        paired_onsets = {pair[0] for pair in structure.allowed_onset_nucleus_pairs}
        candidates = tuple(c for c in candidates if c.ipa in paired_onsets) or candidates
    if prev_coda_final is not None:
        candidates = _filter_by_adjacency(
            candidates, key=lambda c: c.ipa, is_legal=lambda s: structure.is_valid_boundary(prev_coda_final, s)
        )
    return (weighted_choice(rng, candidates, onset_multipliers).ipa,)


def _build_coda(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    nucleus: str,
    final: bool = True,
    cluster_generation_share: float | None = None,
) -> tuple[str, ...]:
    """``final``: the word's last syllable (also the default, for a lone
    syllable or a suffix), which the word-final-only restriction applies to."""
    if structure.max_coda == 0 or rng.random() < 0.4:
        return ()
    coda_multipliers = dict(structure.coda_symbol_multipliers)
    coda_cluster_multipliers = dict(structure.coda_cluster_multipliers)
    by_symbol = {c.ipa: c.prevalence for c in inventory.consonants}
    pair_rate, triple_rate = _cluster_draw_rates(cluster_generation_share, 0.2, 0.08)

    def is_legal_nucleus_coda(c: str) -> bool:
        pair = (nucleus, c)
        if structure.allowed_nucleus_coda_pairs is not None and pair not in structure.allowed_nucleus_coda_pairs:
            return False
        return pair not in structure.excluded_nucleus_coda_pairs

    if (structure.allowed_coda_triples or structure.allowed_coda_quads) and rng.random() < triple_rate:
        triples = tuple(
            c for c in structure.allowed_coda_triples + structure.allowed_coda_quads
            if is_legal_nucleus_coda(c[0]) and not (final and c[-1] in structure.excluded_final_coda_consonants)
            and c[-1] not in structure.excluded_coda_consonants
        )
        if triples:
            by_symbol = {c.ipa: c.prevalence for c in inventory.consonants}
            return rng.choices(
                triples, weights=[_cluster_weight(c, by_symbol, coda_multipliers, coda_cluster_multipliers) for c in triples]
            )[0]
    if structure.max_coda >= 2 and structure.allowed_coda_clusters and rng.random() < pair_rate:
        clusters = tuple(
            c for c in structure.allowed_coda_clusters
            if is_legal_nucleus_coda(c[0]) and not (final and c[-1] in structure.excluded_final_coda_consonants)
        )
        if clusters:
            weights = [_cluster_weight(c, by_symbol, coda_multipliers, coda_cluster_multipliers) for c in clusters]
            return rng.choices(clusters, weights=weights)[0]
        # No coda cluster is nucleus-coda-legal for this specific vowel --
        # fall through to the single-consonant branch below rather than
        # fabricating an illegal cluster (unlike `_build_onset`'s
        # "or candidates" fallbacks, a coda is always optional, so there's
        # an honest option here that doesn't exist for a mandatory onset).

    candidates = structure.allowed_coda_consonants or inventory.consonant_symbols()
    if final and structure.excluded_final_coda_consonants:
        candidates = tuple(c for c in candidates if c not in structure.excluded_final_coda_consonants) or candidates
    if structure.excluded_coda_consonants:
        # `or candidates` is defensive, not expected to fire in practice --
        # devoicing only excludes voiced obstruents, and the implicational
        # voiced-only-if-voiceless-present selection rule guarantees
        # plenty of non-excluded consonants (every voiceless obstruent,
        # every sonorant) always remain.
        candidates = tuple(c for c in candidates if c not in structure.excluded_coda_consonants) or candidates
    legal_candidates = tuple(c for c in candidates if is_legal_nucleus_coda(c))
    if not legal_candidates:
        # Same "honest empty result preferred over fabrication" choice as
        # `sonority.grade_against_attested`: a coda-eligible consonant set
        # this narrow (e.g. a sonorant-only coda profile combined with a
        # restrictive nucleus-coda pairing for this specific vowel) can
        # legitimately have zero legal codas for this syllable -- correctly
        # having no coda this time beats forcing an illegal one just to
        # have one, unlike the mandatory-onset case.
        return ()
    weights = [by_symbol.get(c, 0.001) * coda_multipliers.get(c, 1.0) for c in legal_candidates]
    return (rng.choices(legal_candidates, weights=weights)[0],)


def _choose_nucleus(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    onset_final: str | None = None,
    harmony_class: VowelBackness | None = None,
    size_bias: str | None = None,
    vowel_glide_generation_share: float | None = None,
) -> Vowel:
    """``size_bias`` ("small"/"big") is sound symbolism, not phonotactics --
    high front vowels statistically evoke smallness cross-linguistically,
    low back vowels largeness (Sapir 1929 and later replications). Applied
    as a soft preference, same as ``harmony_class``, and after it, so the
    two compose rather than one silently overriding the other.

    ``onset_final``'s legal-partner filtering runs *first*, as a hard
    constraint underneath both of those soft preferences (real
    onset+nucleus co-occurrence restrictions -- e.g. real English "dw-"
    never precedes a rounded vowel -- aren't a stylistic nudge the way
    harmony/size-bias are). Same defensive "only narrow the pool if it
    doesn't go empty" shape those two already use, so a stray/overly
    restrictive combination gets ignored rather than crashing generation.

    ``vowel_glide_generation_share`` (roadmap section 2's "generation
    share" level, nucleus side) runs *last*, narrowing whatever pool
    survives the filters above to diphthongs-only or plain-vowels-only by
    one roll -- same composing-filter shape, not an override. ``None``
    (the default) skips it entirely: zero extra ``rng`` draws, byte-
    identical to before this field existed."""
    vowels: tuple[Vowel, ...] = inventory.vowels
    if onset_final is not None:
        if structure.allowed_onset_nucleus_pairs is not None:
            legal = tuple(v for v in vowels if (onset_final, v.ipa) in structure.allowed_onset_nucleus_pairs)
            if legal:
                vowels = legal
        elif structure.excluded_onset_nucleus_pairs:
            legal = tuple(v for v in vowels if (onset_final, v.ipa) not in structure.excluded_onset_nucleus_pairs)
            if legal:
                vowels = legal
    if harmony_class is not None:
        matching = tuple(v for v in vowels if v.backness in (harmony_class, VowelBackness.CENTRAL))
        if matching and rng.random() < 0.9:  # small leak, like real harmony exceptions/loans
            vowels = matching
    if size_bias is not None:
        heights = _SMALL_HEIGHTS if size_bias == "small" else _BIG_HEIGHTS
        matching = tuple(v for v in vowels if v.height in heights)
        if matching and rng.random() < 0.8:
            vowels = matching
    if vowel_glide_generation_share is not None:
        diphthongs = tuple(v for v in vowels if v.diphthong)
        plain = tuple(v for v in vowels if not v.diphthong)
        if diphthongs and plain:
            vowels = diphthongs if rng.random() < vowel_glide_generation_share else plain
    return weighted_choice(rng, vowels, dict(structure.nucleus_symbol_multipliers))


def _build_syllable_parts(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    harmony_class: VowelBackness | None = None,
    size_bias: str | None = None,
    prev_coda_final: str | None = None,
    final: bool = True,
    initial: bool = True,
    cluster_generation_share: float | None = None,
    vowel_glide_generation_share: float | None = None,
) -> tuple[tuple[str, ...], str, tuple[str, ...]]:
    """The shared core of ``build_syllable``/``build_word``: builds one
    syllable's ``(onset, nucleus, coda)``. ``prev_coda_final`` -- the
    previous syllable's final coda consonant, when building a
    multi-syllable word -- lets the onset choice respect a cross-syllable
    coda-then-onset boundary restriction; ``None`` (word start, or a
    standalone single-syllable use like ``build_syllable``) skips that
    check entirely, same as every other position-dependent filter in this
    module being a no-op when its trigger is absent."""
    onset = _build_onset(rng, inventory, structure, prev_coda_final, initial, cluster_generation_share)
    onset_final = onset[-1] if onset else None
    nucleus = _choose_nucleus(
        rng, inventory, structure, onset_final, harmony_class, size_bias, vowel_glide_generation_share
    ).ipa
    coda = _build_coda(rng, inventory, structure, nucleus, final, cluster_generation_share)
    assert structure.is_valid_syllable(onset, nucleus, coda, final, initial), (onset, nucleus, coda)
    # No assert on `is_valid_boundary` here, unlike the line above: unlike
    # a coda (always optional -- `_build_coda` can honestly return `()`
    # rather than fabricate an illegal one), an onset is mandatory
    # whenever `max_onset >= 1`, so `_build_onset`'s boundary filter falls
    # back to its unfiltered candidate pool (the same defensive shape
    # `excluded_onset_consonants` already uses) rather than leaving the
    # onset unbuildable -- a best-effort choice by construction, not
    # always a provably legal one, so asserting it here would risk
    # crashing generation on the rare case that fallback actually fires.
    return onset, nucleus, coda


def build_syllable(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    tone_mark: str = "",
    harmony_class: VowelBackness | None = None,
    size_bias: str | None = None,
    cluster_generation_share: float | None = None,
    vowel_glide_generation_share: float | None = None,
) -> str:
    onset, nucleus, coda = _build_syllable_parts(
        rng, inventory, structure, harmony_class, size_bias,
        cluster_generation_share=cluster_generation_share,
        vowel_glide_generation_share=vowel_glide_generation_share,
    )
    return "".join(onset) + nucleus + tone_mark + "".join(coda)


def build_class_suffix(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    harmony_class: VowelBackness | None = None,
) -> tuple[str, ...]:
    """An invented citation-form class *suffix* (``generation.word_
    class_gen``'s own real Latin-``-us``/French-``-er``-style ending, for
    a language with no matched reference profile of its own) -- a
    nucleus plus optional legal coda, deliberately with **no onset**, so
    ``[any stem-final segment] + [this suffix]`` is always phonotactically
    safe by construction (vowel-initial can never form an illegal
    cluster) without needing a general phonotactic-repair mechanism. A
    real, if simplified, pattern -- many real declension endings genuinely
    are vowel-only (Latin's own ``-a``, Italian's ``-o``/``-a``/``-e``).

    ``harmony_class``, when given, soft-prefers a nucleus of that backness
    the same way ``_choose_nucleus`` already does everywhere else -- used
    by ``word_class_gen``'s own invented ``condition="vowel_harmony"``
    path to build the front/back allomorph pair (``suffix``/``suffix_
    alt``) a harmonizing invented class needs."""
    nucleus = _choose_nucleus(rng, inventory, structure, harmony_class=harmony_class).ipa
    coda = _build_coda(rng, inventory, structure, nucleus)
    return (nucleus,) + coda


def build_class_prefix(rng: random.Random, inventory: PhonemeInventory, structure: SyllableStructure) -> tuple[str, ...]:
    """The prefixing counterpart of ``build_class_suffix`` -- an onset
    plus nucleus, deliberately with **no coda**, so ``[this prefix] +
    [any stem-initial segment]`` is always safe the same way (real Bantu
    noun-class prefixes like Swahili's own ``m-``/``ki-`` are exactly
    this CV shape)."""
    onset = _build_onset(rng, inventory, structure)
    nucleus = _choose_nucleus(rng, inventory, structure, onset[-1] if onset else None).ipa
    return onset + (nucleus,)


def _consonant_run(symbols: tuple[str, ...], vowel_symbols: frozenset[str], from_end: bool) -> tuple[str, ...]:
    """The run of consonants at one end of ``symbols``, stopping at the
    first vowel (or the whole tuple, if it has none) -- the trailing run
    when ``from_end``, else the leading run."""
    ordered = reversed(symbols) if from_end else symbols
    run: list[str] = []
    for symbol in ordered:
        if symbol in vowel_symbols:
            break
        run.append(symbol)
    if from_end:
        run.reverse()
    return tuple(run)


def safe_affix_junction(
    left: tuple[str, ...], right: tuple[str, ...], inventory: PhonemeInventory, structure: SyllableStructure | None,
    *, at_right_is_suffix: bool,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(left, right)``, with this language's own epenthetic vowel
    inserted at the ``left``/``right`` boundary if concatenating them
    directly would create a consonant cluster ``structure`` doesn't
    actually allow there.

    ``build_class_suffix``/``build_class_prefix`` above each guarantee
    this by construction for an *invented* class (a suffix always starts
    with a vowel, a prefix always ends with one) -- but a matched
    reference profile's own *curated* ``WordClass.suffix``/``.prefix``
    (``word_class_gen.generate_word_classes``'s own ``profile_classes_
    for_pos`` branch) is real morpheme data taken verbatim, not run
    through either builder, and can be consonant-only on purpose (real
    French's own "-re" verb class is genuinely just /ʁ/, its spelled "e"
    silent -- ``french.yaml``'s own ``suffix: ["ʁ"]``; real Swahili's own
    "m-"/"n-" noun-class prefixes are genuinely bare nasals --
    ``swahili.yaml``'s own ``prefix: [m]``) -- a real morpheme shape,
    assuming whatever stem shape its own real source language's stems
    usually have. An arbitrary invented stem doesn't always oblige: found
    directly reproducing a reported Tweak bug, where a French-sourced
    language's own freshly-coined "ʃəf" ("begin"'s own stem) plus this
    exact curated ``["ʁ"]`` suffix produced "ʃəfʁ", an illegal two-
    consonant coda under that run's own rolled ``max_coda=1``, with
    nothing validating it.

    ``at_right_is_suffix=True`` checks the *coda* this boundary would
    extend (``left``'s own trailing run + ``right``'s own leading run);
    ``False`` checks the *onset* it would extend instead (mirrored). Only
    ever changes anything when both sides of the boundary are consonants
    in the first place -- a single legal consonant, or any vowel-adjacent
    boundary, is always left alone. ``structure=None`` (``root_pattern.
    py``'s own optional case) always abstains, same "no structure to
    check against, don't guess" convention as everywhere else in this
    project a structure check is conditionally unavailable."""
    if structure is None or not left or not right:
        return left, right
    vowel_symbols = frozenset(inventory.vowel_symbols())
    if left[-1] in vowel_symbols or right[0] in vowel_symbols:
        return left, right
    trailing = _consonant_run(left, vowel_symbols, from_end=True)
    leading = _consonant_run(right, vowel_symbols, from_end=False)
    combined = trailing + leading
    if len(combined) <= 1:
        return left, right
    nucleus = phoneme_fit.epenthetic_vowel(inventory)
    if at_right_is_suffix:
        is_valid = structure.is_valid_syllable((), nucleus, combined, final=True, initial=False)
        return (left, right) if is_valid else (left, (nucleus,) + right)
    is_valid = structure.is_valid_syllable(combined, nucleus, (), final=False, initial=True)
    return (left, right) if is_valid else (left + (nucleus,), right)


def attach_affix_and_restress(
    rng: random.Random,
    prefix: tuple[str, ...],
    stem_symbols: tuple[str, ...],
    suffix: tuple[str, ...],
    inventory: PhonemeInventory,
    stress_pattern: str,
    stress_deviation_rate: float | None,
    stress_strictness: float,
    word_accent_realization: str = "",
    word_accent_pattern: str = "",
    word_accent_deviation_rate: float | None = None,
    word_accent_length_rate: float | None = None,
    word_accent_window: int | None = None,
) -> str:
    """Concatenates ``prefix + stem_symbols + suffix`` and re-derives
    stress/word-accent on the resulting, now-longer symbol sequence via
    ``word_accent_gen.mark_stress_and_word_accent`` -- the shared, low-
    level "attach a bound morpheme, re-mark stress" mechanism both
    ``word_class_gen.apply_word_class`` (a lexeme-fixed citation-class
    affix, chosen once at coinage) and ``generation.inflection_gen.
    apply_affix`` (a sentence-role-driven case/tense/agreement affix,
    applied fresh per use) call -- see ``core.grammar.InflectionAffix``'s
    own docstring for why those two are different types that still need
    the identical mechanical treatment. Re-deriving stress here, rather
    than trusting whatever the caller's own ``ipa`` already had baked in,
    matters for the same reason it always has: a real position-dependent
    pattern (French's own final-syllable stress being the clearest case)
    would otherwise still land on the stem's own former final syllable,
    no longer the word's true final syllable once a suffix syllable
    follows it."""
    filled_symbols = prefix + stem_symbols + suffix
    vowel_symbols = frozenset(inventory.vowel_symbols())
    return word_accent_gen.mark_stress_and_word_accent(
        rng, filled_symbols, vowel_symbols, stress_pattern, stress_deviation_rate, stress_strictness,
        word_accent_realization=word_accent_realization,
        word_accent_pattern=word_accent_pattern,
        word_accent_deviation_rate=word_accent_deviation_rate,
        word_accent_length_rate=word_accent_length_rate,
        word_accent_window=word_accent_window,
    )


_STRESS_REDUCTION_RATE = 0.6
"""How often an eligible non-stressed syllable's nucleus reduces to
schwa when ``reduce_unstressed_vowels`` fires, at ``stress_strictness=1.0``
-- illustrative, not a corpus statistic (same honesty standard as every
other curated rate in this project), scaled to describe real English's
own famously aggressive reduction (about/sofa, item/silent) without
claiming every single non-stressed vowel in every language with this
feature reduces every time."""


def build_word(
    rng: random.Random,
    inventory: PhonemeInventory,
    structure: SyllableStructure,
    num_syllables: int,
    tone_marks: tuple[str, ...] = (),
    size_bias: str | None = None,
    stress_pattern: str = "",
    stress_deviation_rate: float | None = None,
    stress_strictness: float = 0.0,
    reduce_unstressed_vowels: bool = False,
    word_accent_realization: str = "",
    word_accent_pattern: str = "",
    word_accent_deviation_rate: float | None = None,
    word_accent_strictness: float = 0.0,
    word_accent_length_rate: float | None = None,
    word_accent_window: int | None = None,
    word_level_phonology: str = "",
    word_level_phonology_strictness: float = 0.0,
    prebuilt_syllables: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] | None = None,
    cluster_generation_share: float | None = None,
    vowel_glide_generation_share: float | None = None,
) -> str:
    """``stress_pattern``/``stress_deviation_rate``/``stress_strictness``
    are the already-resolved values from whichever matched
    ``ReferenceLanguageProfile`` won (see
    ``lexicon_gen._resolve_stress_pattern``) -- this module has no
    dependency on ``reference_languages`` itself, only on
    ``stress_gen``, which doesn't either. Stress can't be decided until
    *after* every syllable is built (unlike a tone mark, which is fixed
    per syllable in advance): real Spanish's own default rule depends on
    the word's actual final coda, which only exists once the last
    syllable has actually been chosen -- so this collects every
    syllable's ``(onset, nucleus, coda)`` first, calls
    ``stress_gen.assign_stress`` with the real final syllable's own
    coda, and only then assembles the final string with
    ``stress_gen.STRESS_MARK`` prepended to the stressed syllable's own
    onset.

    ``word_level_phonology`` (this run's matched
    ``ReferenceLanguageProfile.word_level_phonology`` -- see its own
    docstring) runs first, right after every syllable's own
    ``(onset, nucleus, coda)`` is chosen and before anything downstream
    reads ``num_syllables`` again -- see ``word_phonology.py`` for the
    actual rules (Hindi schwa deletion, Bengali's own narrower word-final
    counterpart). Gated by one all-or-nothing roll against
    ``word_level_phonology_strictness`` per word, not a per-syllable rate
    the way ``reduce_unstressed_vowels`` below is -- this is real,
    citable phonology that always applies to a real word meeting its
    environment, not a generic tendency to lean into more at higher
    strictness.

    ``reduce_unstressed_vowels`` (this run's matched
    ``ReferenceLanguageProfile.stress_driven_vowel_reduction`` -- see
    its own docstring) is real English/German/Dutch-style *synchronic*
    reduction, distinct from ``sound_change.py``'s own diachronic
    ``vowel_reduction`` rule (a generic drift-over-time tendency applied
    regardless of this flag): once stress is known, every *other*
    syllable's own already-chosen nucleus is a candidate to be swapped
    for "ə" outright (never re-drawn through the normal weighted
    machinery -- this is a targeted rewrite of one already-valid choice
    for another, the same "post-hoc probabilistic rewrite" shape
    ``sound_change._apply_vowel_reduction`` already uses), at
    ``_STRESS_REDUCTION_RATE`` scaled by ``stress_strictness``. A no-op
    whenever "ə" isn't actually in this run's own generated vowel
    inventory, or whenever swapping it in would violate this language's
    own nucleus-coda pairing rules (e.g. real English's own /ŋ/-only-
    after-a-checked-vowel restriction -- schwa doesn't license it) --
    checked via ``structure.is_valid_syllable`` before committing,
    skipped (not fabricated) rather than forced through, same
    "honest empty result over an invalid one" discipline
    ``_build_coda`` already practices.

    ``word_accent_*`` (this run's matched ``ReferenceLanguageProfile``'s
    own word-accent axes -- see ``generation.word_accent_gen``) marks the
    word's *accented* syllable -- its stressed syllable, or syllable 0
    for a monosyllable. Deliberately **not** ``stress_index`` directly:
    unlike ``STRESS_MARK``, which skips monosyllables (nothing to
    contrast against), real Danish stød is canonically a monosyllable
    phenomenon, so a monosyllable still needs an accented-syllable index
    even though ``stress_index`` is ``None`` for it. An empty
    ``word_accent_pattern`` (the common case -- most languages don't have
    this feature) makes this whole block a no-op, mirroring how an empty
    ``stress_pattern`` already falls through to a generic default rather
    than raising. ``"positional_pitch_accent"`` (real Japanese) is the one
    exception to "marks the accented syllable" above -- it marks every
    syllable at once, entirely independent of stress, via its own
    ``accent_marks`` array rather than the single ``accented_index`` this
    paragraph otherwise describes.

    ``prebuilt_syllables`` (``None`` -- the default, and every existing
    caller before this parameter existed -- generates every syllable the
    normal way below) lets a caller supply its own already-decided
    ``(onset, nucleus, coda)`` sequence instead, skipping only the
    generation loop immediately below; everything downstream (word-level
    phonology, stress, word accent, vowel reduction, final assembly) still
    runs exactly as it does for a normally-generated word. See
    ``generation.syllable_splice.build_spliced_word``, the one caller that
    passes this -- a spliced word still gets *this* language's own
    suprasegmental dressing (tone/stress/accent), only its raw segmental
    material comes from elsewhere."""
    harmony_class: VowelBackness | None = None
    if structure.vowel_harmony:
        harmony_class = rng.choice([VowelBackness.FRONT, VowelBackness.BACK])
    if prebuilt_syllables is not None:
        syllables: list[tuple[tuple[str, ...], str, tuple[str, ...]]] = list(prebuilt_syllables)
        num_syllables = len(syllables)
    else:
        syllables = []
        prev_coda_final: str | None = None
        for syllable_index in range(num_syllables):
            onset, nucleus, coda = _build_syllable_parts(
                rng, inventory, structure, harmony_class, size_bias, prev_coda_final, syllable_index == num_syllables - 1,
                syllable_index == 0,
                cluster_generation_share=cluster_generation_share,
                vowel_glide_generation_share=vowel_glide_generation_share,
            )
            syllables.append((onset, nucleus, coda))
            prev_coda_final = coda[-1] if coda else None
    marks = tone_marks or ("",) * num_syllables
    if word_level_phonology and rng.random() < word_level_phonology_strictness:
        # Before stress is assigned (this can shorten the word by a whole
        # syllable, which the stress rule needs to already see) and before
        # any word-class affix attaches (see word_phonology.py's own
        # docstring for why). Gated by a single per-word roll, the same
        # "certain at strictness 1.0, a no-op at 0.0" shape every other
        # probabilistic reference-language bias in this project already
        # uses -- unlike `reduce_unstressed_vowels` below, this is real,
        # citable phonology (Hindi schwa deletion *always* applies to a
        # real word that meets its environment), not a generic tendency,
        # so it's an all-or-nothing draw per word rather than a per-vowel
        # rate.
        syllables = word_phonology.apply(syllables, word_level_phonology, structure)
        num_syllables = len(syllables)
        marks = marks[:num_syllables] + ("",) * max(0, num_syllables - len(marks))
    # A monosyllable's own single syllable is trivially "the stressed
    # one" -- marking it conveys nothing (there's no other syllable to
    # contrast it with), the same reasoning real dictionary transcription
    # conventions already use to omit it there.
    stress_index = (
        stress_gen.assign_stress(
            rng, num_syllables, syllables[-1][2], stress_pattern, stress_deviation_rate, stress_strictness,
            syllables[-1][1], stress_gen.first_long_vowel_index(tuple(s[1] for s in syllables)),
        )
        if num_syllables > 1
        else None
    )
    accented_index = stress_index if stress_index is not None else 0
    accent_marks: tuple[str, ...] = ("",) * num_syllables
    if word_accent_pattern:
        if word_accent_realization == "positional_pitch_accent":
            # Unlike every other realization below, this one marks
            # potentially *every* syllable (not just the accented/stressed
            # one), entirely independent of stress -- see
            # `word_accent_gen.assign_positional_pitch_accent`'s own
            # docstring for why real Japanese kernel placement has no
            # shape-based default to compute here at all.
            kernel_index = word_accent_gen.assign_positional_pitch_accent(
                rng, num_syllables, word_accent_strictness, word_accent_window
            )
            long_nucleus_at_kernel = kernel_index is not None and syllables[kernel_index][1].endswith("ː")
            accent_marks = word_accent_gen.mark_positional_pitch_accent(kernel_index, num_syllables, long_nucleus_at_kernel)
        else:
            accented_nucleus, accented_coda = syllables[accented_index][1], syllables[accented_index][2]
            if word_accent_realization == "pitch_and_length":
                accent = word_accent_gen.assign_word_accent_with_length(
                    rng, num_syllables, accented_index,
                    word_accent_pattern, word_accent_deviation_rate, word_accent_length_rate, word_accent_strictness,
                )
                accent_mark = word_accent_gen.mark_word_accent_with_length(accent)
            else:
                accent_category = word_accent_gen.assign_word_accent(
                    rng, num_syllables, accented_nucleus, accented_coda,
                    word_accent_pattern, word_accent_deviation_rate, word_accent_strictness,
                )
                accent_mark = word_accent_gen.mark_word_accent(accent_category, word_accent_realization)
            accent_marks = tuple(accent_mark if i == accented_index else "" for i in range(num_syllables))
    if reduce_unstressed_vowels and num_syllables > 1 and "ə" in inventory.vowel_symbols():
        reduction_rate = _STRESS_REDUCTION_RATE * max(0.0, min(1.0, stress_strictness))
        for i, (onset, nucleus, coda) in enumerate(syllables):
            if i == stress_index or nucleus == "ə" or rng.random() >= reduction_rate:
                continue
            if structure.is_valid_syllable(onset, "ə", coda, i == num_syllables - 1, i == 0):
                syllables[i] = (onset, "ə", coda)
    parts: list[str] = []
    for i, (onset, nucleus, coda) in enumerate(syllables):
        prefix = stress_gen.STRESS_MARK if i == stress_index else ""
        this_accent_mark = accent_marks[i]
        if word_accent_realization == "glottalization":
            # Stød marks the whole rime, not just the vowel -- appended
            # after the coda rather than riding the nucleus.
            parts.append(prefix + "".join(onset) + nucleus + marks[i] + "".join(coda) + this_accent_mark)
        else:
            # A combining pitch diacritic (or no word accent at all) needs
            # a base vowel to ride -- goes right after the nucleus, same
            # position `marks[i]` (tone) already uses.
            parts.append(prefix + "".join(onset) + nucleus + this_accent_mark + marks[i] + "".join(coda))
    return "".join(parts)


def build_reduplicated_word(
    rng: random.Random,
    inventory: PhonemeInventory,
    manner_classes: tuple[Manner, ...],
    tone_mark: str = "",
    second_tone_mark: str | None = None,
    excluded_onset_consonants: tuple[str, ...] = (),
    stress_pattern: str = "",
    stress_deviation_rate: float | None = None,
    stress_strictness: float = 0.0,
    word_accent_realization: str = "",
    word_accent_pattern: str = "",
    word_accent_deviation_rate: float | None = None,
    word_accent_strictness: float = 0.0,
    word_accent_length_rate: float | None = None,
    word_accent_window: int | None = None,
) -> str | None:
    """A same-syllable-twice word (``mama``/``papa``-shaped): one onset
    consonant restricted to ``manner_classes``, one vowel preferring open
    height, repeated. Models the cross-linguistic convergence of basic
    kinship terms on the simplest sounds a human infant can produce
    (Jakobson 1960) -- not a phonotactic *style* rule, so it deliberately
    bypasses most of ``SyllableStructure`` (no coda, no cluster, no
    frequency weighting). ``excluded_onset_consonants`` (this language's
    ``SyllableStructure.excluded_onset_consonants``) is the one exception
    still enforced -- unlike everything else this function skips, it's a
    hard phonotactic fact, not a stylistic preference (real Dutch /ŋ/
    categorically cannot open *any* syllable, kinship term or not; a
    naive manner-only filter would otherwise happily produce "ŋaŋa" for
    a Dutch-biased language, which no real Dutch word could ever be).

    Structurally this is just an ordinary 2-syllable, coda-less word for
    stress-assignment purposes (the two syllables happen to be
    segmentally identical, but real stress placement is still audible
    and still governed by the same language-specific rule -- English
    "mama" is genuinely MA-ma, not interchangeable with a hypothetical
    ma-MA), so ``stress_pattern``/``stress_deviation_rate``/
    ``stress_strictness`` are resolved and applied the same way
    ``build_word`` does, via the same ``stress_gen.assign_stress``.
    ``word_accent_*`` get the same treatment, via the same
    ``word_accent_gen`` calls ``build_word`` uses -- the accented syllable
    is always whichever of the two stress picked (never syllable 0 by a
    monosyllable fallback, since a reduplicated word is always 2
    syllables).

    Returns ``None`` if the inventory has no consonant in any of
    ``manner_classes`` (the caller should fall back to normal generation).

    ``second_tone_mark`` (``None`` -- the common, non-tonal-language case --
    means "same as ``tone_mark``", the original behavior): real Mandarin
    kinship reduplication (妈妈 māma, 爸爸 bàba, 哥哥 gēge) canonically
    carries its own real tone only on the *first* syllable, with the
    second surfacing neutral -- ``_propose_kinship_word`` passes the
    language's own neutral-tone mark here whenever one exists, so the two
    syllables of a tonal-language kinship word are deliberately *not*
    just two copies of the same marked syllable the way every other axis
    of this function's own output is.
    """
    candidates: tuple[Consonant, ...] = tuple(
        c
        for c in inventory.consonants
        if c.manner in manner_classes
        and c.ipa not in excluded_onset_consonants
        and not (c.ejective or c.aspirated or c.pharyngealized or c.long or c.palatalized or c.breathy)
    )
    if not candidates:
        return None
    consonant = weighted_choice(rng, candidates)
    simple_vowels = tuple(v for v in inventory.vowels if not v.diphthong and not v.nasalized)
    open_vowels = tuple(v for v in simple_vowels if v.height in _OPEN_HEIGHTS)
    vowel = weighted_choice(rng, open_vowels or simple_vowels or inventory.vowels)
    base_syllable = consonant.ipa + vowel.ipa
    second_mark = tone_mark if second_tone_mark is None else second_tone_mark
    reduplicated_first_long = stress_gen.first_long_vowel_index((vowel.ipa, vowel.ipa))
    stress_index = stress_gen.assign_stress(
        rng, 2, (), stress_pattern, stress_deviation_rate, stress_strictness, vowel.ipa, reduplicated_first_long
    )
    accent_marks: tuple[str, str] = ("", "")
    if word_accent_pattern:
        if word_accent_realization == "positional_pitch_accent":
            kernel_index = word_accent_gen.assign_positional_pitch_accent(
                rng, 2, word_accent_strictness, word_accent_window
            )
            long_nucleus_at_kernel = kernel_index is not None and vowel.ipa.endswith("ː")
            accent_marks = word_accent_gen.mark_positional_pitch_accent(kernel_index, 2, long_nucleus_at_kernel)
        elif word_accent_realization == "pitch_and_length":
            accent = word_accent_gen.assign_word_accent_with_length(
                rng, 2, stress_index,
                word_accent_pattern, word_accent_deviation_rate, word_accent_length_rate, word_accent_strictness,
            )
            accent_mark = word_accent_gen.mark_word_accent_with_length(accent)
            accent_marks = (accent_mark if stress_index == 0 else "", accent_mark if stress_index == 1 else "")
        else:
            accent_category = word_accent_gen.assign_word_accent(
                rng, 2, vowel.ipa, (), word_accent_pattern, word_accent_deviation_rate, word_accent_strictness,
            )
            accent_mark = word_accent_gen.mark_word_accent(accent_category, word_accent_realization)
            accent_marks = (accent_mark if stress_index == 0 else "", accent_mark if stress_index == 1 else "")
    first_syllable = base_syllable + tone_mark + accent_marks[0]
    second_syllable = base_syllable + second_mark + accent_marks[1]
    first = (stress_gen.STRESS_MARK if stress_index == 0 else "") + first_syllable
    second = (stress_gen.STRESS_MARK if stress_index == 1 else "") + second_syllable
    return first + second
