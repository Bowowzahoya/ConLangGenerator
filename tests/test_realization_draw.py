"""The unified per-position realization draw that replaced the old
``cluster_generation_share``/``vowel_glide_generation_share`` cascade
(``word_builder._build_onset``/``_build_coda``/``_choose_nucleus``) --
see ``architecture/OVERVIEW.md`` for the full design writeup and the user
feedback that prompted it. A single consonant/vowel is a genuine
candidate in the *same* distribution a cluster/diphthong is in -- scored
by ``word_builder._realization_weight`` and drawn in one shot -- not a
fallback reached only when a separate cluster roll fails. Kept separate
from ``test_phonology_realism.py`` (already large and focused on
phonotactic *legality*, not this draw mechanic specifically)."""

import inspect
import random

import pytest

from conlang_generator.core.phonology import (
    Consonant,
    Manner,
    PhonemeInventory,
    Place,
    SyllableStructure,
    Vowel,
    VowelBackness,
    VowelHeight,
)
from conlang_generator.generation import word_builder


def _consonant(ipa: str, prevalence: float) -> Consonant:
    return Consonant(ipa=ipa, place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=prevalence)


def _vowel(ipa: str, prevalence: float, diphthong: bool = False) -> Vowel:
    return Vowel(
        ipa=ipa, height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False,
        prevalence=prevalence, diphthong=diphthong,
    )


_P, _T, _S, _K, _L = (
    _consonant("p", 0.4), _consonant("t", 0.3), _consonant("s", 0.2), _consonant("k", 0.1), _consonant("l", 0.5),
)
_CONSONANTS = (_P, _T, _S, _K, _L)
_VOWEL_A = _vowel("a", 0.6)


def test_cluster_generation_share_and_vowel_glide_generation_share_are_fully_retired():
    for fn in (
        word_builder.build_word, word_builder.build_syllable, word_builder._build_syllable_parts,
        word_builder._build_onset, word_builder._build_coda, word_builder._choose_nucleus,
    ):
        params = inspect.signature(fn).parameters
        assert "cluster_generation_share" not in params
        assert "vowel_glide_generation_share" not in params
    assert not hasattr(word_builder, "_cluster_draw_rates")
    assert not hasattr(word_builder, "_cluster_weight")


def test_realization_weight_is_the_product_of_every_member_not_just_the_first_two():
    by_symbol = {"p": 0.4, "t": 0.3, "s": 0.2, "k": 0.1}
    assert word_builder._realization_weight(("p",), by_symbol) == pytest.approx(0.4)
    assert word_builder._realization_weight(("p", "t"), by_symbol) == pytest.approx(0.4 * 0.3)
    assert word_builder._realization_weight(("p", "t", "s"), by_symbol) == pytest.approx(0.4 * 0.3 * 0.2)
    assert word_builder._realization_weight(("p", "t", "s", "k"), by_symbol) == pytest.approx(0.4 * 0.3 * 0.2 * 0.1)
    # The old `_cluster_weight` this replaces only ever read the first
    # two members -- confirm the quad's weight here is strictly smaller
    # than that old (wrong) formula would have given, since the 3rd/4th
    # members now actually count.
    old_formula_result = 0.4 * 0.3
    assert word_builder._realization_weight(("p", "t", "s", "k"), by_symbol) < old_formula_result


def test_realization_weight_applies_symbol_and_cluster_multipliers():
    by_symbol = {"p": 0.4, "t": 0.3}
    multipliers = {"p": 2.0}
    cluster_multipliers = {("p", "t"): 3.0}
    assert word_builder._realization_weight(("p",), by_symbol, multipliers) == pytest.approx(0.4 * 2.0)
    assert word_builder._realization_weight(
        ("p", "t"), by_symbol, multipliers, cluster_multipliers
    ) == pytest.approx(0.4 * 2.0 * 0.3 * 3.0)


def _onset_structure() -> tuple[PhonemeInventory, SyllableStructure]:
    inventory = PhonemeInventory(consonants=_CONSONANTS, vowels=(_VOWEL_A,))
    structure = SyllableStructure(max_onset=2, max_coda=0, allowed_onset_clusters=(("p", "t"),))
    return inventory, structure


def test_build_onset_draws_a_single_consonant_and_a_pair_from_one_pool():
    inventory, structure = _onset_structure()
    rng = random.Random(1)
    outcomes = [word_builder._build_onset(rng, inventory, structure) for _ in range(4000)]
    singles = sum(1 for o in outcomes if len(o) == 1)
    pairs = sum(1 for o in outcomes if o == ("p", "t"))
    # Both genuinely reachable -- a single consonant is a real candidate
    # here, not a fallback only reached when the (one and only) cluster
    # roll fails.
    assert singles > 0 and pairs > 0

    by_symbol = {c.ipa: c.prevalence for c in _CONSONANTS}
    pair_weight = word_builder._realization_weight(("p", "t"), by_symbol)
    total_weight = sum(c.prevalence for c in _CONSONANTS) + pair_weight
    expected_pair_rate = pair_weight / total_weight
    assert pairs / len(outcomes) == pytest.approx(expected_pair_rate, abs=0.02)


def test_build_onset_single_consonant_rates_track_their_own_prevalence():
    inventory, structure = _onset_structure()
    rng = random.Random(2)
    outcomes = [word_builder._build_onset(rng, inventory, structure) for _ in range(6000)]
    p_rate = sum(1 for o in outcomes if o == ("p",)) / len(outcomes)
    l_rate = sum(1 for o in outcomes if o == ("l",)) / len(outcomes)

    by_symbol = {c.ipa: c.prevalence for c in _CONSONANTS}
    pair_weight = word_builder._realization_weight(("p", "t"), by_symbol)
    total_weight = sum(c.prevalence for c in _CONSONANTS) + pair_weight
    assert p_rate == pytest.approx(_P.prevalence / total_weight, abs=0.02)
    assert l_rate == pytest.approx(_L.prevalence / total_weight, abs=0.02)
    assert l_rate > p_rate  # "l" has higher prevalence than "p" in this fixture


def test_build_coda_draws_a_single_consonant_and_a_pair_from_one_pool():
    inventory = PhonemeInventory(consonants=_CONSONANTS, vowels=(_VOWEL_A,))
    structure = SyllableStructure(max_onset=0, max_coda=2, allowed_coda_clusters=(("p", "t"),))
    rng = random.Random(3)
    outcomes = [word_builder._build_coda(rng, inventory, structure, "a") for _ in range(6000)]
    non_empty = [o for o in outcomes if o]
    assert any(len(o) == 1 for o in non_empty)
    assert any(o == ("p", "t") for o in non_empty)


def test_onset_and_coda_draw_independently_from_their_own_multiplier_tables():
    inventory = PhonemeInventory(consonants=_CONSONANTS, vowels=(_VOWEL_A,))
    structure = SyllableStructure(
        max_onset=1, max_coda=1,
        onset_symbol_multipliers=(("p", 100.0),),  # onset-only boost; must never leak into coda
    )
    rng = random.Random(4)
    onset_outcomes = [word_builder._build_onset(rng, inventory, structure) for _ in range(2000)]
    onset_p_rate = sum(1 for o in onset_outcomes if o == ("p",)) / len(onset_outcomes)
    assert onset_p_rate > 0.9  # the onset-only boost overwhelms every other single there

    rng2 = random.Random(4)
    coda_outcomes = [word_builder._build_coda(rng2, inventory, structure, "a") for _ in range(3000)]
    non_empty_coda = [o for o in coda_outcomes if o]
    coda_p_rate = sum(1 for o in non_empty_coda if o == ("p",)) / len(non_empty_coda)
    # Coda has no such boost on "p" -- there's no shared dial left to tie
    # the two positions together, so "p" shouldn't dominate coda-side the
    # way it does onset-side.
    assert coda_p_rate < 0.5


def test_choose_nucleus_draws_diphthongs_and_plain_vowels_from_one_pool_by_prevalence():
    plain = _vowel("a", 0.3)
    diphthong = _vowel("ai", 0.6, diphthong=True)
    inventory = PhonemeInventory(consonants=(), vowels=(plain, diphthong))
    structure = SyllableStructure(max_onset=0, max_coda=0)
    rng = random.Random(5)
    outcomes = [word_builder._choose_nucleus(rng, inventory, structure) for _ in range(4000)]
    diphthong_rate = sum(1 for v in outcomes if v.diphthong) / len(outcomes)
    expected = diphthong.prevalence / (plain.prevalence + diphthong.prevalence)
    assert diphthong_rate == pytest.approx(expected, abs=0.02)
    # No separate dial suppresses or boosts the diphthong here -- it just
    # has the higher prevalence in this fixture, so it wins more often.
    assert diphthong_rate > 0.5
