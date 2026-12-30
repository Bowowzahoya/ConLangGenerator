"""Roadmap section 2's "generation share" level: ``TraitProfile.cluster_
generation_share``/``vowel_glide_generation_share`` and the ``word_
builder`` mechanisms they control (see ``architecture/OVERVIEW.md`` for
the full design writeup). Kept separate from ``test_phonology_realism.py``
(already large and focused on phonotactic *legality*, not these draw-rate
mechanics specifically)."""

import random

import pytest

from conlang_generator.core.phonology import PhonemeInventory, SyllableStructure
from conlang_generator.generation import phonology_gen, word_builder

_CONSONANTS = tuple(c for c in phonology_gen.ALL_CONSONANTS if c.ipa in ("p", "t", "s", "k", "l"))
_VOWELS_PLAIN = tuple(v for v in phonology_gen.ALL_VOWELS if v.ipa in ("a", "i"))
_VOWELS_WITH_DIPHTHONG = tuple(v for v in phonology_gen.ALL_VOWELS if v.ipa in ("a", "i", "ai"))


def _cluster_inventory_and_structure() -> tuple[PhonemeInventory, SyllableStructure]:
    inventory = PhonemeInventory(consonants=_CONSONANTS, vowels=_VOWELS_PLAIN)
    structure = SyllableStructure(
        max_onset=2, max_coda=2,
        allowed_onset_clusters=(("s", "t"), ("p", "l")),
        allowed_coda_clusters=(("s", "t"),),
        allowed_coda_consonants=("s", "t", "k"),
    )
    return inventory, structure


def test_cluster_draw_rates_helper_preserves_each_positions_own_ratio():
    assert word_builder._cluster_draw_rates(None, 0.3, 0.1) == (0.3, 0.1)
    assert word_builder._cluster_draw_rates(None, 0.2, 0.08) == (0.2, 0.08)
    assert word_builder._cluster_draw_rates(0.6, 0.3, 0.1) == pytest.approx((0.6, 0.2))
    assert word_builder._cluster_draw_rates(0.6, 0.2, 0.08) == pytest.approx((0.6, 0.24))
    assert word_builder._cluster_draw_rates(0.0, 0.3, 0.1) == (0.0, 0.0)
    assert word_builder._cluster_draw_rates(1.0, 0.3, 0.1) == pytest.approx((1.0, 1 / 3))


def _onset_cluster_rate(cluster_generation_share: float | None, trials: int = 600) -> float:
    inventory, structure = _cluster_inventory_and_structure()
    rng = random.Random(1)
    hits = sum(
        len(word_builder._build_onset(rng, inventory, structure, cluster_generation_share=cluster_generation_share)) == 2
        for _ in range(trials)
    )
    return hits / trials


def _coda_cluster_rate(cluster_generation_share: float | None, trials: int = 600) -> float:
    inventory, structure = _cluster_inventory_and_structure()
    rng = random.Random(1)
    hits = sum(
        word_builder._build_coda(rng, inventory, structure, "a", cluster_generation_share=cluster_generation_share)
        == ("s", "t")
        for _ in range(trials)
    )
    return hits / trials


def test_cluster_generation_share_none_reproduces_todays_literal_onset_rate():
    # No curated triples/quads in this structure, so `_build_onset`'s own
    # triple branch never fires regardless -- isolates the pair rate,
    # today's literal 0.3.
    assert _onset_cluster_rate(None) == pytest.approx(0.3, abs=0.05)


def test_cluster_generation_share_none_reproduces_todays_literal_coda_rate():
    # `_build_coda` also has its own unrelated "no coda at all" gate
    # (``rng.random() < 0.4``, unaffected by this dial), so the cluster
    # rate measured here is diluted by that ~0.6 "has a coda" factor --
    # the expected ~0.12 (0.6 * today's literal 0.2), not 0.2 on its own.
    assert _coda_cluster_rate(None) == pytest.approx(0.6 * 0.2, abs=0.05)


def test_cluster_generation_share_zero_never_builds_a_cluster():
    assert _onset_cluster_rate(0.0) == 0.0
    assert _coda_cluster_rate(0.0) == 0.0


def test_cluster_generation_share_one_always_builds_a_cluster_when_legal():
    assert _onset_cluster_rate(1.0) == 1.0
    # Same ~0.6 "has a coda at all" dilution as above -- a coda is always
    # optional, so even share=1.0 can't force one into existence.
    assert _coda_cluster_rate(1.0) == pytest.approx(0.6, abs=0.05)


def test_cluster_generation_share_scales_monotonically():
    onset_rates = [_onset_cluster_rate(share) for share in (0.0, 0.3, 0.6, 1.0)]
    assert onset_rates == sorted(onset_rates)
    assert onset_rates[0] < onset_rates[-1]
    coda_rates = [_coda_cluster_rate(share) for share in (0.0, 0.3, 0.6, 1.0)]
    assert coda_rates == sorted(coda_rates)
    assert coda_rates[0] < coda_rates[-1]


def test_cluster_generation_share_is_a_no_op_with_no_legal_cluster_for_this_position():
    inventory = PhonemeInventory(consonants=_CONSONANTS, vowels=_VOWELS_PLAIN)
    structure = SyllableStructure(max_onset=1, max_coda=0)
    rng = random.Random(1)
    for _ in range(50):
        onset = word_builder._build_onset(rng, inventory, structure, cluster_generation_share=1.0)
        assert len(onset) == 1
        assert word_builder._build_coda(rng, inventory, structure, "a", cluster_generation_share=1.0) == ()


def _diphthong_rate(vowel_glide_generation_share: float | None, trials: int = 500) -> float:
    inventory = PhonemeInventory(consonants=(), vowels=_VOWELS_WITH_DIPHTHONG)
    structure = SyllableStructure(max_onset=0, max_coda=0)
    rng = random.Random(1)
    hits = sum(
        word_builder._choose_nucleus(
            rng, inventory, structure, vowel_glide_generation_share=vowel_glide_generation_share
        ).diphthong
        for _ in range(trials)
    )
    return hits / trials


def test_vowel_glide_generation_share_none_consumes_no_extra_rng_draw():
    # Proof-by-stream-position that the glide filter is a true no-op when
    # unset, the same "zero extra draws" guarantee every other optional
    # axis in this module already documents.
    inventory = PhonemeInventory(consonants=(), vowels=_VOWELS_WITH_DIPHTHONG)
    structure = SyllableStructure(max_onset=0, max_coda=0)
    rng_a = random.Random(7)
    rng_b = random.Random(7)
    word_builder._choose_nucleus(rng_a, inventory, structure, vowel_glide_generation_share=None)
    word_builder.weighted_choice(rng_b, _VOWELS_WITH_DIPHTHONG, dict(structure.nucleus_symbol_multipliers))
    assert rng_a.random() == rng_b.random()


def test_vowel_glide_generation_share_zero_never_selects_a_diphthong():
    assert _diphthong_rate(0.0) == 0.0


def test_vowel_glide_generation_share_one_always_selects_a_diphthong_when_available():
    assert _diphthong_rate(1.0) == 1.0


def test_vowel_glide_generation_share_scales_monotonically():
    rates = [_diphthong_rate(share) for share in (0.0, 0.3, 0.6, 1.0)]
    assert rates == sorted(rates)
    assert rates[0] < rates[-1]


def test_vowel_glide_generation_share_is_a_no_op_with_no_diphthong_in_inventory():
    inventory = PhonemeInventory(consonants=(), vowels=_VOWELS_PLAIN)
    structure = SyllableStructure(max_onset=0, max_coda=0)
    rng = random.Random(1)
    for _ in range(50):
        nucleus = word_builder._choose_nucleus(rng, inventory, structure, vowel_glide_generation_share=1.0)
        assert not nucleus.diphthong


def test_build_word_is_unaffected_by_the_new_params_defaults():
    inventory, structure = _cluster_inventory_and_structure()
    rng_a = random.Random(9)
    rng_b = random.Random(9)
    word_a = word_builder.build_word(rng_a, inventory, structure, num_syllables=2)
    word_b = word_builder.build_word(
        rng_b, inventory, structure, num_syllables=2, cluster_generation_share=None, vowel_glide_generation_share=None
    )
    assert word_a == word_b
