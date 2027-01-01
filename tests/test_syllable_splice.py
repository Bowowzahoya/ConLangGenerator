"""Syllable splicing: coining a word from real donor syllables lifted from
curated source-language vocabulary, a third ``source_languages``-derived
mechanism alongside the statistical phoneme-frequency bias
(``phonology_gen``) and whole-word borrowing (``real_words.py``)."""

import random

from conlang_generator.core.phonology import SyllableStructure
from conlang_generator.core.spec import GenerationSpec, SeedExample
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation import phonology_gen, syllable_splice
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.reference_languages import REFERENCE_LANGUAGES, match_profiles_weighted
from conlang_generator.llm.fake_client import FakeLLMClient

_VOWELS = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
_KOREAN = next(p for p in REFERENCE_LANGUAGES if p.name == "Korean")
_MONGOLIAN = next(p for p in REFERENCE_LANGUAGES if p.name == "Mongolian")


def _phonology(seed: int, source_languages: tuple[str, ...] = ()):
    traits = TraitProfile(source_languages=source_languages)
    return phonology_gen.generate_phonology(random.Random(seed), GenerationSpec(prompt="p", seed=seed, traits=traits))


def _language(splice, deviation=0.0, source=("Korean", "Mongolian"), seed=3, client=None):
    traits = TraitProfile(
        source_languages=source, source_language_strictness=0.3, syllable_splice_rate=splice,
        syllable_splice_deviation_rate=deviation,
    )
    return generate_language("T", GenerationSpec(prompt="p", seed=seed, traits=traits), client or FakeLLMClient())


def test_donor_syllables_extracts_clean_single_vowel_nucleus_syllables():
    donors = syllable_splice._donor_syllables("Korean")
    assert donors
    for donor in donors:
        assert donor.nucleus in _VOWELS
        assert all(s not in _VOWELS for s in donor.onset)
        assert all(s not in _VOWELS for s in donor.coda)


def test_donor_syllables_is_empty_for_an_unknown_profile_name():
    assert syllable_splice._donor_syllables("Not A Real Language") == ()


def test_donor_syllables_is_cached_and_deterministic():
    assert syllable_splice._donor_syllables("Korean") is syllable_splice._donor_syllables("Korean")


def test_has_donors_true_for_a_curated_profile_false_otherwise():
    assert syllable_splice.has_donors(((_KOREAN, 1.0),))
    assert not syllable_splice.has_donors(())


def test_seed_donor_syllables_extracts_clean_single_vowel_nucleus_syllables():
    inventory, structure, _, _ = _phonology(1)
    examples = (
        SeedExample(gloss="a", form="a", ipa="tapa"),
        SeedExample(gloss="b", form="b", ipa="kona"),
    )
    donors = syllable_splice.seed_donor_syllables(examples, inventory, structure)
    assert donors
    for donor in donors:
        assert donor.nucleus in inventory.vowel_symbols()
        assert all(s not in inventory.vowel_symbols() for s in donor.onset)
        assert all(s not in inventory.vowel_symbols() for s in donor.coda)


def test_seed_donor_syllables_is_empty_without_any_seed_examples():
    inventory, structure, _, _ = _phonology(1)
    assert syllable_splice.seed_donor_syllables((), inventory, structure) == ()


def test_seed_donor_syllables_skips_a_word_with_no_ipa():
    inventory, structure, _, _ = _phonology(1)
    examples = (SeedExample(gloss="a", form="a"),)  # ipa=None
    assert syllable_splice.seed_donor_syllables(examples, inventory, structure) == ()


def test_has_donors_with_extra_donor_syllables_for_the_seed_words_profile():
    from conlang_generator.generation import phonology_gen as pg

    inventory, structure, _, _ = _phonology(1)
    examples = (SeedExample(gloss="a", form="a", ipa="tapa"),)
    seed_profile, weight = pg.seed_structural_profile(
        examples, tuple(c.ipa for c in pg.ALL_CONSONANTS), tuple(v.ipa for v in pg.ALL_VOWELS), (),
    )
    donors = syllable_splice.seed_donor_syllables(examples, inventory, structure)
    assert syllable_splice.has_donors(((seed_profile, weight),), donors)
    assert not syllable_splice.has_donors(((seed_profile, weight),), ())  # no extra pool -> nothing to draw


def test_commonness_ranks_a_very_common_onset_above_a_rare_one():
    very_common = next(s for tier, syms in _KOREAN.onset_frequency_tiers.items() for s in syms if tier == "very_common")
    rare = next(s for tier, syms in _KOREAN.onset_frequency_tiers.items() for s in syms if tier == "rare")
    common_donor = syllable_splice.DonorSyllable(onset=(very_common,), nucleus="a", coda=())
    rare_donor = syllable_splice.DonorSyllable(onset=(rare,), nucleus="a", coda=())
    assert syllable_splice._commonness(common_donor, _KOREAN) > syllable_splice._commonness(rare_donor, _KOREAN)


def test_tiered_draw_only_returns_members_of_the_tiers_and_none_when_empty():
    rng = random.Random(1)
    all_onsets = {s for syms in _KOREAN.onset_frequency_tiers.values() for s in syms}
    for _ in range(20):
        drawn = syllable_splice._tiered_draw(rng, _KOREAN.onset_frequency_tiers)
        assert drawn in all_onsets
    assert syllable_splice._tiered_draw(random.Random(1), {}) is None


def test_deviate_at_zero_rate_is_a_no_op():
    donor = syllable_splice.DonorSyllable(onset=("k",), nucleus="a", coda=("n",))
    assert syllable_splice._deviate(random.Random(1), donor, _KOREAN, 0.0) == donor


def test_deviate_at_full_rate_always_targets_exactly_one_slot(monkeypatch):
    """One roll per syllable, not three independent ones: at rate 1.0 a
    deviation always fires, but it only ever touches one of onset/nucleus/
    coda, never more than one -- the shape that makes ``deviation_rate``
    itself the real fraction of spliced syllables with *any* replacement.
    Stubs ``_tiered_draw`` to a fixed, guaranteed-different symbol so the
    before/after comparison below is unambiguous -- without this, a real
    tiered draw could coincidentally redraw the donor's own original
    symbol and look like "no change" despite the slot having fired."""
    monkeypatch.setattr(syllable_splice, "_tiered_draw", lambda rng, tiers: "Z")
    donor = syllable_splice.DonorSyllable(onset=("k",), nucleus="a", coda=("n",))
    seen_slots = set()
    for seed in range(30):
        deviated = syllable_splice._deviate(random.Random(seed), donor, _KOREAN, 1.0)
        changed = [
            deviated.onset != donor.onset, deviated.nucleus != donor.nucleus, deviated.coda != donor.coda,
        ]
        assert sum(changed) == 1, "exactly one slot should change at deviation_rate=1.0"
        seen_slots.add(changed.index(True))
    assert seen_slots == {0, 1, 2}, "all three slot kinds should show up across enough seeds"


def test_deviation_rate_is_directly_the_measured_fraction_of_syllables_with_a_replacement(monkeypatch):
    monkeypatch.setattr(syllable_splice, "_tiered_draw", lambda rng, tiers: "Z")
    donor = syllable_splice.DonorSyllable(onset=("k",), nucleus="a", coda=("n",))
    rng = random.Random(11)
    changed = sum(syllable_splice._deviate(rng, donor, _KOREAN, 0.3) != donor for _ in range(4000))
    rate = changed / 4000
    assert 0.25 < rate < 0.35, f"measured deviation rate {rate:.3f} should sit close to the 0.3 parameter"


def test_choose_donor_respects_source_language_weights():
    weighted = ((_KOREAN, 0.95), (_MONGOLIAN, 0.05))
    rng = random.Random(7)
    counts = {"Korean": 0, "Mongolian": 0}
    for _ in range(200):
        _donor, profile = syllable_splice._choose_donor(rng, weighted)
        counts[profile.name] += 1
    assert counts["Korean"] > counts["Mongolian"]


def test_build_spliced_word_returns_none_without_any_curated_donor():
    inventory, structure, _, _ = _phonology(1)
    result = syllable_splice.build_spliced_word(random.Random(1), inventory, structure, 2, (), 0.0)
    assert result is None


def test_build_spliced_word_produces_the_requested_syllable_count_all_structurally_valid():
    inventory, structure, _, _ = _phonology(2, source_languages=("Korean", "Mongolian"))
    weighted = match_profiles_weighted(("Korean", "Mongolian"), ())
    rng = random.Random(5)
    for _ in range(10):
        spliced = syllable_splice.build_spliced_word(rng, inventory, structure, 3, weighted, 0.3)
        assert spliced is not None
        assert len(spliced.syllables) == 3
        for i, (onset, nucleus, coda) in enumerate(spliced.syllables):
            assert structure.is_valid_syllable(onset, nucleus, coda, i == 2, i == 0)
            assert nucleus in inventory.vowel_symbols()
            assert all(s in inventory.consonant_symbols() for s in onset + coda)


def test_build_spliced_word_can_draw_from_more_than_one_source_language():
    """Answers "can it be used on multiple languages": with two matched
    profiles, a long-enough spliced word's own ``source_languages`` can
    legitimately include both -- different syllables of the same word
    drawing from different donor languages."""
    inventory, structure, _, _ = _phonology(2, source_languages=("Korean", "Mongolian"))
    weighted = match_profiles_weighted(("Korean", "Mongolian"), (0.5, 0.5))
    seen_both = False
    for seed in range(50):
        spliced = syllable_splice.build_spliced_word(random.Random(seed), inventory, structure, 5, weighted, 0.0)
        assert set(spliced.source_languages) <= {"Korean", "Mongolian"}
        seen_both |= set(spliced.source_languages) == {"Korean", "Mongolian"}
    assert seen_both, "a 5-syllable word across 50 seeds should mix both languages at least once"


def test_build_spliced_word_is_deterministic_for_the_same_rng_state():
    inventory, structure, _, _ = _phonology(2, source_languages=("Korean",))
    weighted = match_profiles_weighted(("Korean",), ())
    first = syllable_splice.build_spliced_word(random.Random(9), inventory, structure, 4, weighted, 0.2)
    second = syllable_splice.build_spliced_word(random.Random(9), inventory, structure, 4, weighted, 0.2)
    assert first == second


def test_word_builder_build_word_with_prebuilt_syllables_uses_them_verbatim():
    from conlang_generator.generation import word_builder

    inventory, structure, _, _ = _phonology(1)
    syllables = (((), "a", ()), (("t",), "o", ()))
    word = word_builder.build_word(random.Random(1), inventory, structure, 2, prebuilt_syllables=syllables)
    assert word.replace(word_builder.stress_gen.STRESS_MARK, "") == "ato"


def test_word_builder_build_word_default_none_matches_pre_splice_behavior():
    from conlang_generator.generation import word_builder

    inventory, structure, _, _ = _phonology(1)
    a = word_builder.build_word(random.Random(3), inventory, structure, 2)
    b = word_builder.build_word(random.Random(3), inventory, structure, 2, prebuilt_syllables=None)
    assert a == b


def test_syllable_splice_rate_zero_matches_plain_generation():
    plain = generate_language(
        "T", GenerationSpec(prompt="p", seed=3, traits=TraitProfile(source_languages=("Korean",), source_language_strictness=0.3)),
        FakeLLMClient(),
    )
    spliced_off = _language(0.0, source=("Korean",))
    assert [e.ipa for e in plain.lexicon.entries] == [e.ipa for e in spliced_off.lexicon.entries]


def test_syllable_splice_rate_one_still_produces_a_full_phonotactically_valid_lexicon():
    language = _language(1.0, deviation=0.3)
    assert len(language.lexicon.entries) > 50
    # Every entry's own IPA only uses symbols actually in this run's own inventory -- stripped of
    # stress/word-accent/tone decorations first (a spliced word still gets this language's own
    # suprasegmental dressing, by design, so a tonal run's own tone diacritics are expected here).
    from conlang_generator.core.romanization import STRESS_MARK, WORD_ACCENT_MARK
    from conlang_generator.generation import ipa_tokenizer

    symbols = tuple(language.phonology.all_symbols())
    for entry in language.lexicon.entries:
        plain = ipa_tokenizer.strip_tones(entry.ipa.replace(STRESS_MARK, "").replace(WORD_ACCENT_MARK, ""))
        assert "".join(ipa_tokenizer.symbols_only(plain, symbols)) == plain


def test_syllable_splice_without_a_matched_source_language_is_a_no_op():
    language = _language(1.0, source=())
    plain = generate_language(
        "T", GenerationSpec(prompt="p", seed=3, traits=TraitProfile()), FakeLLMClient(),
    )
    assert [e.ipa for e in plain.lexicon.entries] == [e.ipa for e in language.lexicon.entries]


def test_spliced_entries_record_which_real_language_they_came_from_in_notes():
    language = _language(1.0, deviation=0.0, source=("Korean", "Mongolian"))
    spliced = [e for e in language.lexicon.entries if e.notes.startswith("spliced word:")]
    # Not literally every entry: a few core meanings route around the normal
    # candidate-building loop entirely (kinship words, compounds like
    # "understand") and are unaffected by syllable_splice_rate by design.
    assert len(spliced) / len(language.lexicon.entries) > 0.95
    for entry in spliced:
        languages = entry.notes.removeprefix("spliced word: ").split(", ")
        assert languages and all(name in ("Korean", "Mongolian") for name in languages)


def test_syllable_splice_source_language_weights_overrides_the_donor_mix():
    def _mongolian_rate(weights):
        traits = TraitProfile(
            source_languages=("Korean", "Mongolian"), source_language_strictness=0.3,
            syllable_splice_rate=1.0, syllable_splice_deviation_rate=0.0,
            syllable_splice_source_language_weights=weights,
        )
        language = generate_language("T", GenerationSpec(prompt="p", seed=3, traits=traits), FakeLLMClient())
        spliced = [e for e in language.lexicon.entries if e.notes.startswith("spliced word:")]
        return sum(1 for e in spliced if "Mongolian" in e.notes) / len(spliced)

    assert _mongolian_rate((1.0, 0.0)) == 0.0
    assert _mongolian_rate((0.0, 1.0)) == 1.0


def test_syllable_splice_source_language_weights_empty_inherits_source_language_weights():
    # Leaving the axis field empty (the default) must reproduce the exact
    # same output as explicitly restating the global weights on the axis
    # field itself -- confirming `resolve_axis_weights`'s fallback is
    # really wired into this call site, not just unit-tested in isolation.
    def _generate(syllable_splice_weights):
        traits = TraitProfile(
            source_languages=("Korean", "Mongolian"), source_language_strictness=0.3, source_language_weights=(0.3, 0.7),
            syllable_splice_rate=1.0, syllable_splice_deviation_rate=0.0,
            syllable_splice_source_language_weights=syllable_splice_weights,
        )
        return generate_language("T", GenerationSpec(prompt="p", seed=3, traits=traits), FakeLLMClient())

    inherited = _generate(())
    restated = _generate((0.3, 0.7))
    assert [e.ipa for e in inherited.lexicon.entries] == [e.ipa for e in restated.lexicon.entries]


def test_syllable_splice_rate_measured_across_a_real_lexicon_lands_near_the_requested_rate():
    language = _language(0.8, deviation=0.3, source=("Korean", "Mongolian"), seed=7)
    entries = language.lexicon.entries
    spliced = [e for e in entries if e.notes.startswith("spliced word:")]
    rate = len(spliced) / len(entries)
    assert 0.65 < rate < 0.95, f"measured splice rate {rate:.2f} across {len(entries)} words should sit near 0.8"


# --- splicing from the user's own seed words, with no named source language


_SEED_EXAMPLES = tuple(
    SeedExample(gloss=f"w{i}", form="w", ipa=f"{'kz' if i % 2 == 0 else 'tm'}{'aoeiu'[i % 5]}t{'aoeiu'[(i + 2) % 5]}")
    for i in range(30)
)


def _seed_language(examples_source_weight=1.0, seed_examples=_SEED_EXAMPLES, seed=3):
    traits = TraitProfile(
        source_languages=(), syllable_splice_rate=1.0, syllable_splice_deviation_rate=0.0,
        examples_source_weight=examples_source_weight,
    )
    spec = GenerationSpec(prompt="p", seed=seed, traits=traits, seed_examples=seed_examples)
    return generate_language("T", spec, FakeLLMClient())


def test_seed_words_donate_syllables_when_no_named_source_language_has_any():
    language = _seed_language()
    spliced = [e for e in language.lexicon.entries if e.notes.startswith("spliced word:")]
    assert spliced, "a seed-only run with syllable_splice_rate=1.0 should still splice from its own seed words"
    for entry in spliced:
        assert entry.notes == "spliced word: seed words"


def test_examples_source_weight_zero_suppresses_seed_word_splicing():
    language = _seed_language(examples_source_weight=0.0)
    spliced = [e for e in language.lexicon.entries if e.notes.startswith("spliced word:")]
    assert not spliced
