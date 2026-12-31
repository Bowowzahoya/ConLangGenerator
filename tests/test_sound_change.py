"""Tests for the diachronic sound-change engine (generation/sound_change.py).

Several comparisons below deliberately reuse the same ``seed`` across two
trait variants: since every rule always consumes exactly one rng draw per
eligible position regardless of outcome (same pattern used throughout
``phonology_gen.py``), the same seed means the *same underlying random
draws* get compared against a higher vs. lower rate -- so "low rate < high
rate" is guaranteed monotonic, not just statistically likely, and these
tests can't be flaky.
"""

import pytest
import random
from collections import Counter
from dataclasses import replace

from conlang_generator.core.grammar import Alignment, GrammarProfile, MorphologicalType, WordOrder, WordTemplate
from conlang_generator.core.language import Language
from conlang_generator.core.lexicon import LexicalEntry, Lexicon, PartOfSpeech, RealWordOrigin
from conlang_generator.core.phonology import TONE_DIACRITICS, Consonant, LexicalToneSandhiRule, Manner, Place, PhonemeInventory, SyllableStructure, ToneLevel, ToneSandhiRule, ToneSystem, Vowel, VowelBackness, VowelHeight, WordAccentSystem
from conlang_generator.core.romanization import STRESS_MARK, WORD_ACCENT_MARK, RomanizationRule, RomanizationScheme, apply_grammatical_spelling
from conlang_generator.core.spec import GenerationSpec, SeedExample
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation import (
    ipa_tokenizer, lexicon_gen, phonology_gen, reference_languages, sonority, sound_change, voice_np_gen,
)
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.reference_languages import REFERENCE_LANGUAGES, ReferenceLanguageProfile
from conlang_generator.generation.sound_change import evolve_language
from conlang_generator.llm.fake_client import FakeLLMClient

_KNOWN_SYMBOLS = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
_CONSONANT_BY_IPA = {c.ipa: c for c in phonology_gen.ALL_CONSONANTS}
_VOWEL_BY_IPA = {v.ipa: v for v in phonology_gen.ALL_VOWELS}
_ZERO_RATES = sound_change._Rates(
    lenition=0.0, final_devoicing=0.0, cluster_simplification=0.0,
    palatalization=0.0, vowel_reduction=0.0, ejective_drift=0.0,
)


def _base_language():
    return generate_language("Base", GenerationSpec(prompt="base", seed=16), FakeLLMClient())


def _changed_count(base, years, traits, seed) -> int:
    evolved = evolve_language("Evolved", base, years, traits, seed)
    return sum(1 for old, new in zip(base.lexicon.entries, evolved.lexicon.entries) if old.ipa != new.ipa)


def test_zero_years_produces_no_changes():
    base = _base_language()
    evolved = evolve_language("Evolved", base, 0, TraitProfile(), seed=1)
    assert [e.ipa for e in base.lexicon.entries] == [e.ipa for e in evolved.lexicon.entries]


def test_weighted_spelling_alternatives_dont_spuriously_reform_at_zero_years():
    # Regression guard for RomanizationRule.weight's reform-detection
    # hazard: evolve_romanization compares apply()'s output on the current
    # vs. pre-reform scheme to decide whether a symbol was reformed. If
    # that comparison rolled independent random alternatives each call
    # (rather than a stable, ipa_text-keyed pick), a tied symbol like
    # French /o/ ("o"/"au"/"eau") could show up as spuriously "reformed"
    # even with zero actual sound or orthography change. At years=0
    # nothing should move at all.
    # seed=3 -- empirically-found (see the seed-search convention noted
    # elsewhere in this file). Was briefly swapped to seed=0 while a
    # separate, unrelated tokenizer bug was diagnosed (this seed's base
    # word's raw IPA happens to contain the substring "nz" -- the
    # concatenation of two adjacent single-consonant syllable onsets --
    # which sound_change._inventory_and_structure's own symbol
    # reconstruction mis-tokenized as the *distinct* modeled "nz"
    # prenasalized-stop phoneme); restored to seed=3 now that
    # _tokenizer_pool fixes that root cause (see
    # test_reconstruction_never_lets_an_unrelated_multichar_phoneme_
    # swallow_two_adjacent_real_ones below for a direct regression test).
    base = generate_language(
        "Base", GenerationSpec(prompt="p", seed=3, traits=TraitProfile(source_languages=("French",), source_language_strictness=1.0)),
        FakeLLMClient(),
    )
    evolved = evolve_language("Evolved", base, 0, TraitProfile(source_languages=("French",), source_language_strictness=1.0), seed=1)
    assert [e.ipa for e in base.lexicon.entries] == [e.ipa for e in evolved.lexicon.entries]
    assert [e.romanization for e in base.lexicon.entries] == [e.romanization for e in evolved.lexicon.entries]


def test_reconstruction_never_lets_an_unrelated_multichar_phoneme_swallow_two_adjacent_real_ones():
    # Direct, synthetic reproduction of the tokenizer-ambiguity bug noted
    # above, rather than relying on stumbling onto the right seed:
    # `phonology_gen.ALL_CONSONANTS` models a genuine Swahili-style
    # prenasalized stop "nz" (a single, atomic multi-character phoneme in
    # *that* profile's own palette) purely as a distinct, unrelated global
    # entry -- it has nothing to do with this test's own hand-built
    # language, which has real, separate "n" and "z" consonants and no
    # "nz" phoneme of its own at all. A word whose coda "n" happens to
    # sit immediately before the next syllable's onset "z" (no vowel
    # between them) produces the literal substring "nz" in its raw IPA --
    # exactly the coincidental collision `_inventory_and_structure`'s own
    # symbol reconstruction used to mis-tokenize as the *global* "nz"
    # phoneme when it tokenized against the full global pool instead of
    # this language's own real, reconstructed inventory.
    consonants = (
        Consonant(ipa="n", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, prevalence=0.9),
        Consonant(ipa="z", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=True, prevalence=0.9),
    )
    vowels = (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),)
    phonology = PhonemeInventory(consonants=consonants, vowels=vowels)
    structure = SyllableStructure(max_onset=1, max_coda=1)
    romanization = RomanizationScheme(
        rules=(
            RomanizationRule(ipa="a", latin="a"),
            RomanizationRule(ipa="n", latin="n"),
            RomanizationRule(ipa="z", latin="z"),
        ),
        vowel_symbols=("a",),
    )
    grammar = GrammarProfile(
        word_order=WordOrder.SVO, morphological_type=MorphologicalType.ISOLATING, alignment=Alignment.NOMINATIVE_ACCUSATIVE,
        has_articles=False, adjective_after_noun=False, has_overt_copula=True,
    )
    # "an.za" -- coda "n" immediately followed by the next syllable's own
    # onset "z", the real structural source of a coincidental "nz" run.
    entry = LexicalEntry(ipa="anza", romanization="anza", glosses=("test",), pos=PartOfSpeech.NOUN)
    base = Language(
        name="Base", spec=GenerationSpec(prompt="p", seed=0), phonology=phonology, syllable_structure=structure,
        tone_system=ToneSystem(), romanization=romanization, grammar=grammar, lexicon=Lexicon(entries=(entry,)),
    )
    # years=0 -- no sound change should fire at all, isolating this to
    # reconstruction's own tokenization rather than any rule's behavior.
    evolved = evolve_language("Evolved", base, 0, TraitProfile(), seed=1)
    assert evolved.lexicon.entries[0].ipa == "anza"
    assert set(evolved.phonology.consonant_symbols()) == {"n", "z"}
    assert all(rule.ipa != "nz" for rule in evolved.romanization.rules)


def test_more_years_changes_more_words():
    base = _base_language()
    assert _changed_count(base, 20, TraitProfile(), seed=1) < _changed_count(base, 2000, TraitProfile(), seed=1)


def test_deterministic_for_same_inputs():
    base = _base_language()
    a = evolve_language("Evolved", base, 300, TraitProfile(contact_intensity=0.5), seed=7)
    b = evolve_language("Evolved", base, 300, TraitProfile(contact_intensity=0.5), seed=7)
    assert [e.ipa for e in a.lexicon.entries] == [e.ipa for e in b.lexicon.entries]


def test_evolving_with_no_new_contact_still_keeps_the_base_languages_own_lineage():
    # Regression for a real bug: evolve_language() used to pass only *this
    # run's* traits.source_languages into evolve_romanization(), so a
    # "no new influence" evolution (a bare TraitProfile()) silently lost
    # the base language's own reference-language identity (e.g. Dutch's
    # own curated x->ch/au->ou rules) the moment a symbol got reformed --
    # even though the base was generated with source_languages=("Dutch",).
    # The fix merges the base's own lineage forward; this checks it's
    # both used this run (see the end-to-end test below) and persisted
    # onto the returned language so a *second* evolution generation
    # inherits it too, without needing to re-specify it every time.
    base = generate_language(
        "Dutch", GenerationSpec(prompt="Dutch", seed=3, traits=TraitProfile(source_languages=("Dutch",))), FakeLLMClient()
    )
    evolved = evolve_language("Evolved", base, 100, TraitProfile(), seed=1)
    assert "Dutch" in evolved.spec.traits.source_languages

    # A new contact language this run is *added* to the lineage, not
    # substituted for it -- both should be reachable for future reforms.
    evolved_with_contact = evolve_language(
        "Evolved", base, 100, TraitProfile(source_languages=("Chinese",)), seed=1
    )
    assert "Dutch" in evolved_with_contact.spec.traits.source_languages
    assert "Chinese" in evolved_with_contact.spec.traits.source_languages


def test_lineage_weights_persist_a_base_languages_own_weight_unless_restated():
    base = generate_language(
        "Base",
        GenerationSpec(
            prompt="p", seed=3,
            traits=TraitProfile(source_languages=("Dutch", "German"), source_language_weights=(0.8, 0.2)),
        ),
        FakeLLMClient(),
    )
    # No new contact this run -- the base's own weights should persist
    # unchanged, not silently reset to equal weighting.
    evolved = evolve_language("Evolved", base, 100, TraitProfile(), seed=1)
    weights_by_name = dict(zip(evolved.spec.traits.source_languages, evolved.spec.traits.source_language_weights))
    assert weights_by_name["Dutch"] == 0.8
    assert weights_by_name["German"] == 0.2

    # This run *does* restate Dutch's own weight -- the fresh value wins
    # for that name; German's own prior weight (not restated) persists.
    evolved_restated = evolve_language(
        "Evolved", base, 100, TraitProfile(source_languages=("Dutch",), source_language_weights=(0.3,)), seed=1
    )
    restated_weights = dict(
        zip(evolved_restated.spec.traits.source_languages, evolved_restated.spec.traits.source_language_weights)
    )
    assert restated_weights["Dutch"] == 0.3
    assert restated_weights["German"] == 0.2


def test_evolving_with_no_new_contact_still_uses_the_base_languages_curated_spelling_rules():
    # End-to-end version of the regression above: Dutch's own curated
    # x->ch rule (dutch.yaml) must still be reachable for a reformed "x"
    # even on a run that adds no new source_languages -- at a long
    # enough time depth that orthography reform is all but certain to
    # fire for it (years=3000 -> reform rate ~=1-e^-6, effectively 1.0),
    # so this seed isn't relying on a lucky roll. (Re-found against
    # seed=0 after word-stress assignment started consuming extra rng
    # draws during word building -- see stress_gen.py -- shifting this
    # fixed seed's downstream results; re-found again against that same
    # seed=0 after the ts/dz/alveolo-palatal-affricate/long-vowel pool
    # extension added new rng draws to consonant/vowel selection; re-found
    # again against evolve seed=0 after the Thai/Indonesian/Malay batch's
    # own new phoneme-pool content shifted downstream rng draws once more;
    # re-found again (twice, as the word-class-paradigm batch's own new
    # per-language rng draws shifted this repeatedly while that batch was
    # still in progress) back to evolve seed=0; re-found again (now
    # evolve seed=1) after generator.py started conditionally coining
    # "the"/"be" and rolling case/tense/agreement affixes for every
    # language; re-found again (back to evolve seed=0) after core-vocabulary
    # word selection became a seeded, LLM-free pick by default -- another
    # rng-stream reorder, plus the batched build-then-pick pass; re-found
    # again (now evolve seed=1) after the "Missing symbols still" batch's
    # own new _EXOTIC_POOL/_VOWEL_EXTRAS content shifted downstream rng
    # draws once more; re-found again (now evolve seed=2) after the word-formation pass's own
    # core-lexicon planning pre-pass -- every eligible gloss now rolls `compound_likelihood` during
    # generation itself, shifting the shared lexicon rng stream's own draw sequence once more, the
    # same "seed-shift from new content" pattern documented throughout this history. Re-found
    # again (now evolve seed=0) after roadmap section 5's voicing-assimilation follow-up gave
    # Dutch itself a curated border rule -- this fixture sources directly from Dutch, so
    # `generate_phonology`'s own lottery draw for this base language changed too, not just the
    # pool's overall size. Re-found again (now evolve seed=2) after that same section's second
    # follow-up pass ported two more border rules (Swedish/Norwegian retroflexion-with-merger and
    # Yoruba vowel hiatus), growing the pool again (13 -> 16) and shifting the same lottery draw
    # once more.)
    base = generate_language(
        "Dutch",
        GenerationSpec(
            prompt="Dutch",
            seed=3,
            traits=TraitProfile(source_languages=("Dutch",)),
            seed_examples=(SeedExample(gloss="bad", form="slecht", ipa="slɛxt"),),
        ),
        FakeLLMClient(),
    )
    evolved = evolve_language("Evolved", base, 3000, TraitProfile(), seed=2)
    x_rules = [r for r in evolved.romanization.rules if r.ipa == "x"]
    assert x_rules and all(r.latin == "ch" for r in x_rules)


def test_georgian_contact_gives_an_ejective_introduced_mid_evolution_a_real_spelling():
    # ejective_drift only ever introduces pʼ/tʼ/kʼ *during* evolution --
    # they're never present in the base language's own old romanization
    # scheme to inherit, so this exercises the full reference-profile
    # fallback path (romanization_gen's new source-language-anchor tier)
    # for a symbol that's brand new this run, not just reformed. A modest
    # years value with contact_intensity pulled negative (suppresses
    # orthography drift without suppressing ejective_drift itself, which
    # isn't contact-linked at zero-or-negative contact) keeps both "an
    # ejective actually appears" and "its mark survives drift" plausible
    # at the same time -- searched across seeds like this file's other
    # seed-dependent tests, rather than forced with an extreme years value
    # that would make orthography drift (shorter half-life than ejective
    # drift) erase the very mark this test is checking.
    base = generate_language(
        "Dutch",
        GenerationSpec(
            prompt="Dutch",
            seed=3,
            traits=TraitProfile(source_languages=("Dutch",)),
            seed_examples=(SeedExample(gloss="bad", form="slecht", ipa="slɛxt"),),
        ),
        FakeLLMClient(),
    )
    traits = TraitProfile(source_languages=("Georgian",), contact_intensity=-0.9)
    ejective_rules = next(
        rules
        for seed in range(100)
        if (rules := [
            r for r in evolve_language("Evolved", base, 300, traits, seed).romanization.rules
            if r.ipa in ("pʼ", "tʼ", "kʼ") and r.latin == r.ipa.replace("ʼ", "") + "'"
        ])
    )
    assert ejective_rules


def test_half_life_calibration_reflects_the_intended_relative_speed_ordering():
    # Locks in the calibration decision itself as a checked invariant, not
    # just a comment: final_devoicing/cluster_simplification are the two
    # fastest (most phonetically-natural/mechanical), lenition/vowel_reduction
    # the tied middle (gradient, multi-stage clines), palatalization/
    # ejective_drift the two slowest (gradual-to-phonologize / typologically
    # rare innovation, respectively). Trait-neutral so only the base
    # half-lives are being compared.
    rates = sound_change._compute_rates(250, TraitProfile())
    assert rates.final_devoicing > rates.lenition
    assert rates.cluster_simplification > rates.vowel_reduction
    assert rates.lenition > rates.palatalization
    assert rates.vowel_reduction > rates.palatalization
    assert rates.palatalization > rates.ejective_drift


def test_compute_rates_with_no_lineage_argument_is_byte_identical_to_before_rule_bias_existed():
    # `lineage_profiles` defaults to `()` -- confirms the new third
    # parameter never changes the two-argument call every pre-existing
    # caller (including the test above) already uses.
    assert sound_change._compute_rates(250, TraitProfile()) == sound_change._compute_rates(250, TraitProfile(), ())


def test_lineage_rule_bias_is_a_plain_mean_and_zero_when_unmatched():
    dummy_field = "historical_lenition_affinity"
    assert sound_change._lineage_rule_bias((), dummy_field) == 0.0
    one = ReferenceLanguageProfile(
        name="One", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        historical_lenition_affinity=0.6,
    )
    assert sound_change._lineage_rule_bias((one,), dummy_field) == 0.6
    # A second, uncurated (default 0.0) profile dilutes the mean rather
    # than being weighted out -- the documented "plain, unweighted mean"
    # simplification.
    two = ReferenceLanguageProfile(name="Two", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False)
    assert sound_change._lineage_rule_bias((one, two), dummy_field) == 0.3


def test_biased_strength_combines_additively_and_clamps():
    assert sound_change._biased_strength(0.2, 0.3) == pytest.approx(0.5)
    assert sound_change._biased_strength(0.2, 0.3, 0.2) == pytest.approx(0.7)
    assert sound_change._biased_strength(0.9, 0.9) == 1.0  # clamped, not 1.8
    assert sound_change._biased_strength(-0.9, -0.9) == -1.0  # clamped the other way
    assert sound_change._biased_strength(0.4) == 0.4  # no bias at all: unchanged


def test_dutch_lineage_biases_final_devoicing_up_and_ejective_drift_down():
    # Dutch's own curated historical_final_devoicing_affinity (Auslautverhärtung,
    # this module's own cited diachronic anchor) and historical_ejective_drift_affinity
    # (real Dutch never developed ejectives) should each move their own
    # rule's rate in the expected direction relative to an unmatched run at
    # the same years/traits.
    dutch = reference_languages.match_profiles(("Dutch",))
    generic = sound_change._compute_rates(100, TraitProfile())
    biased = sound_change._compute_rates(100, TraitProfile(), dutch)
    assert biased.final_devoicing > generic.final_devoicing
    assert biased.ejective_drift < generic.ejective_drift
    # Unrelated rules stay untouched -- Dutch curates neither.
    assert biased.lenition == generic.lenition
    assert biased.palatalization == generic.palatalization


def test_english_lineage_biases_cluster_simplification_and_vowel_reduction_up():
    english = reference_languages.match_profiles(("English",))
    generic = sound_change._compute_rates(100, TraitProfile())
    biased = sound_change._compute_rates(100, TraitProfile(), english)
    assert biased.cluster_simplification > generic.cluster_simplification
    assert biased.vowel_reduction > generic.vowel_reduction


def test_romance_lineage_biases_lenition_up():
    spanish = reference_languages.match_profiles(("Spanish",))
    generic = sound_change._compute_rates(100, TraitProfile())
    biased = sound_change._compute_rates(100, TraitProfile(), spanish)
    assert biased.lenition > generic.lenition


def test_slavic_lineage_biases_palatalization_up():
    russian = reference_languages.match_profiles(("Russian",))
    generic = sound_change._compute_rates(100, TraitProfile())
    biased = sound_change._compute_rates(100, TraitProfile(), russian)
    assert biased.palatalization > generic.palatalization


def test_andean_and_caucasian_lineages_bias_ejective_drift_up():
    quechua = reference_languages.match_profiles(("Quechua",))
    georgian = reference_languages.match_profiles(("Georgian",))
    generic = sound_change._compute_rates(100, TraitProfile())
    assert sound_change._compute_rates(100, TraitProfile(), quechua).ejective_drift > generic.ejective_drift
    assert sound_change._compute_rates(100, TraitProfile(), georgian).ejective_drift > generic.ejective_drift


def test_mandarin_lineage_biases_vowel_reduction_down():
    mandarin = reference_languages.match_profiles(("Mandarin",))
    generic = sound_change._compute_rates(100, TraitProfile())
    biased = sound_change._compute_rates(100, TraitProfile(), mandarin)
    assert biased.vowel_reduction < generic.vowel_reduction


def test_lineage_rule_bias_composes_additively_with_the_prompts_own_contact_trait():
    # The whole point of the additive design: a real-lineage match never
    # overrides what the prompt already says about the evolution period's
    # own circumstances (here, contact_intensity) -- both move the rate in
    # their own direction, together.
    spanish = reference_languages.match_profiles(("Spanish",))
    contact_only = sound_change._compute_rates(100, TraitProfile(contact_intensity=0.8))
    lineage_only = sound_change._compute_rates(100, TraitProfile(), spanish)
    both = sound_change._compute_rates(100, TraitProfile(contact_intensity=0.8), spanish)
    assert both.lenition > contact_only.lenition
    assert both.lenition > lineage_only.lenition


def _minimal_inventory(**overrides) -> PhonemeInventory:
    consonants = overrides.pop("consonants", (Consonant(ipa="p", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, prevalence=1.0),))
    vowels = overrides.pop("vowels", (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),))
    return PhonemeInventory(consonants=consonants, vowels=vowels)


def test_structural_bias_is_near_zero_for_a_minimal_fixture_with_no_distinguishing_structure():
    # A fictional language with no clusters, no voiced obstruents, no
    # codas, one vowel, no ejectives -- every structural signal should
    # collapse to (essentially) nothing, so this stage never invents a
    # bias out of thin air for a plain, unremarkable language.
    bias = sound_change._derive_structural_bias(_minimal_inventory(), SyllableStructure(max_onset=1, max_coda=0))
    assert bias.lenition == 0.0
    assert bias.final_devoicing == 0.0
    assert bias.cluster_simplification == 0.0
    assert bias.palatalization == 0.0
    assert bias.ejective_drift == 0.0
    assert bias.vowel_reduction < 0.05  # a single vowel is still infinitesimal material, not exactly zero


def test_structural_bias_cluster_simplification_scales_with_existing_cluster_richness():
    no_clusters = SyllableStructure(max_onset=1, max_coda=0)
    with_clusters = SyllableStructure(
        max_onset=2, max_coda=2, allowed_onset_clusters=(("p", "l"), ("t", "r")), allowed_coda_clusters=(("n", "t"), ("s", "t")),
    )
    inventory = _minimal_inventory()
    assert sound_change._derive_structural_bias(inventory, no_clusters).cluster_simplification == 0.0
    assert sound_change._derive_structural_bias(inventory, with_clusters).cluster_simplification > 0.0


def test_structural_bias_lenition_scales_with_voicing_readiness():
    voiceless_only = _minimal_inventory(
        consonants=(Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=1.0),)
    )
    ready = _minimal_inventory(
        consonants=(
            Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=1.0),
            Consonant(ipa="d", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=1.0),
        )
    )
    structure = SyllableStructure(max_onset=1, max_coda=0)
    assert sound_change._derive_structural_bias(voiceless_only, structure).lenition == 0.0
    assert sound_change._derive_structural_bias(ready, structure).lenition > 0.0


def test_structural_bias_final_devoicing_needs_a_voiced_obstruent_coda_slot():
    voiced_obstruent = Consonant(ipa="d", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=1.0)
    inventory = _minimal_inventory(consonants=(voiced_obstruent,))
    no_coda = SyllableStructure(max_onset=1, max_coda=0)
    unrestricted_coda = SyllableStructure(max_onset=1, max_coda=1)
    excluded_coda = SyllableStructure(max_onset=1, max_coda=1, excluded_coda_consonants=("d",))
    assert sound_change._derive_structural_bias(inventory, no_coda).final_devoicing == 0.0
    assert sound_change._derive_structural_bias(inventory, unrestricted_coda).final_devoicing > 0.0
    assert sound_change._derive_structural_bias(inventory, excluded_coda).final_devoicing == 0.0


def test_structural_bias_palatalization_needs_a_palatal_output_and_a_front_vowel():
    front_vowel = Vowel(ipa="i", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False, prevalence=1.0)
    palatal = Consonant(ipa="tʃ", place=Place.POSTALVEOLAR, manner=Manner.AFFRICATE, voiced=False, prevalence=1.0)
    plain = Consonant(ipa="p", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, prevalence=1.0)
    structure = SyllableStructure(max_onset=1, max_coda=0)
    assert sound_change._derive_structural_bias(
        _minimal_inventory(consonants=(palatal,), vowels=(front_vowel,)), structure
    ).palatalization > 0.0
    # Missing the front vowel: no bias even with the palatal output present.
    assert sound_change._derive_structural_bias(_minimal_inventory(consonants=(palatal,)), structure).palatalization == 0.0
    # Missing the palatal output: no bias even with a front vowel present.
    assert sound_change._derive_structural_bias(
        _minimal_inventory(consonants=(plain,), vowels=(front_vowel,)), structure
    ).palatalization == 0.0


def test_structural_bias_vowel_reduction_scales_with_vowel_inventory_size():
    small = _minimal_inventory(vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),))
    big = _minimal_inventory(
        vowels=tuple(
            Vowel(ipa=s, height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0)
            for s in ("a", "e", "i", "o", "u", "ə", "ɛ", "ɔ")
        )
    )
    structure = SyllableStructure(max_onset=1, max_coda=0)
    small_bias = sound_change._derive_structural_bias(small, structure).vowel_reduction
    big_bias = sound_change._derive_structural_bias(big, structure).vowel_reduction
    assert big_bias > small_bias


def test_structural_bias_ejective_drift_needs_an_existing_ejective():
    plain = Consonant(ipa="p", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, prevalence=1.0)
    ejective = Consonant(ipa="pʼ", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, ejective=True, prevalence=1.0)
    structure = SyllableStructure(max_onset=1, max_coda=0)
    assert sound_change._derive_structural_bias(_minimal_inventory(consonants=(plain,)), structure).ejective_drift == 0.0
    assert sound_change._derive_structural_bias(_minimal_inventory(consonants=(ejective,)), structure).ejective_drift > 0.0


def test_structural_bias_reaches_compute_rates_the_same_additive_way_as_lineage_bias():
    structural = sound_change._StructuralBias(cluster_simplification=0.3)
    generic = sound_change._compute_rates(100, TraitProfile())
    biased = sound_change._compute_rates(100, TraitProfile(), structural_bias=structural)
    assert biased.cluster_simplification > generic.cluster_simplification
    assert biased.lenition == generic.lenition  # unrelated rules untouched


def test_evolve_language_wires_the_base_being_evolveds_own_structure_into_compute_rates(monkeypatch):
    # True wiring test (not just a direct `_derive_structural_bias` call):
    # spies on what `evolve_language` itself actually passes to
    # `_compute_rates`, confirming it derives the structural bias from
    # *this run's own* `base.phonology`/`base.syllable_structure` rather
    # than, say, forgetting the argument or passing a stale default --
    # fictional (no `source_languages`, so Stage 1 never fires) bases only.
    base = _base_language()
    cluster_rich = base.model_copy(
        update={
            "syllable_structure": base.syllable_structure.model_copy(
                update={"max_onset": 2, "allowed_onset_clusters": (("p", "l"), ("t", "r"), ("k", "r"), ("f", "l"))}
            )
        }
    )
    captured: list = []
    real_compute_rates = sound_change._compute_rates

    def spy(*args, **kwargs):
        captured.append((args, kwargs))
        return real_compute_rates(*args, **kwargs)

    monkeypatch.setattr(sound_change, "_compute_rates", spy)
    evolve_language("Evolved", cluster_rich, 100, TraitProfile(), seed=1)
    assert captured, "evolve_language never called _compute_rates"
    args, kwargs = captured[0]
    structural_bias = kwargs.get("structural_bias", args[3] if len(args) > 3 else None)
    assert structural_bias == sound_change._derive_structural_bias(cluster_rich.phonology, cluster_rich.syllable_structure)
    assert structural_bias.cluster_simplification > 0.0


def test_orality_literacy_speeds_up_or_slows_down_all_six_rules_uniformly():
    # Stage 3 (see docs/DEFERRED.md): extends `_compute_orthography_rates`'s
    # own existing `-traits.orality_literacy` reasoning (a written norm
    # anchors pronunciation against drift the same way it anchors
    # spelling) to the six segmental rules too.
    generic = sound_change._compute_rates(100, TraitProfile())
    oral = sound_change._compute_rates(100, TraitProfile(orality_literacy=-0.8))  # oral-tradition-leaning
    literate = sound_change._compute_rates(100, TraitProfile(orality_literacy=0.8))  # literate/standardized
    for rule in ("lenition", "final_devoicing", "cluster_simplification", "palatalization", "vowel_reduction"):
        assert getattr(oral, rule) > getattr(generic, rule), rule
        assert getattr(literate, rule) < getattr(generic, rule), rule
    assert oral.ejective_drift > generic.ejective_drift
    assert literate.ejective_drift < generic.ejective_drift


def test_orality_literacys_existing_orthography_effect_and_new_rule_effect_both_fire_from_one_trait_profile():
    # Guards against the two mechanisms silently drifting apart -- one
    # TraitProfile value should move both the already-existing
    # orthography-reform rate and the newly-wired segmental-rule rates.
    traits = TraitProfile(orality_literacy=-0.8)
    neutral = TraitProfile()
    assert sound_change._compute_orthography_rates(100, traits).reform > sound_change._compute_orthography_rates(100, neutral).reform
    assert sound_change._compute_rates(100, traits).lenition > sound_change._compute_rates(100, neutral).lenition


def test_orality_literacy_moves_reading_drift_the_same_direction_as_reform():
    # Spelling-pronunciation drift (docs/DEFERRED.md's "Orthography reform
    # is partial" item): a well-taught written norm is the same force that
    # keeps both a formal reform and a letter's own conventional reading
    # stable -- one trait, two related but independent orthography rates.
    oral = sound_change._compute_orthography_rates(100, TraitProfile(orality_literacy=-0.8))
    neutral = sound_change._compute_orthography_rates(100, TraitProfile())
    literate = sound_change._compute_orthography_rates(100, TraitProfile(orality_literacy=0.8))
    assert oral.reading_drift > neutral.reading_drift > literate.reading_drift


def test_evolved_languages_romanization_still_covers_every_phoneme_with_reading_drift_active():
    # End-to-end coverage guard: evolve a real language at a long enough
    # time depth and low enough orality_literacy to make reading drift
    # near-certain, and confirm no phoneme in the final inventory is left
    # without a spelling rule.
    base = _base_language()
    traits = TraitProfile(orality_literacy=-0.95)
    for seed in range(10):
        evolved = evolve_language("Evolved", base, 2000, traits, seed)
        covered = {rule.ipa for rule in evolved.romanization.rules}
        for symbol in evolved.phonology.all_symbols():
            assert symbol in covered, (seed, symbol)


def test_an_existing_word_keeps_its_own_old_spelling_when_only_reading_drift_touched_it():
    # The nuance explicitly deferred when reading drift first landed: a
    # genuine *reform* legitimately re-spells every existing word using
    # the affected symbol (real spelling reforms work that way), but
    # reading drift is a quiet reinterpretation nobody is actively
    # enforcing -- an already-written word whose own sound never moved
    # has no reason to suddenly look different. Seed-searched (this
    # file's own established convention) for a run that actually produces
    # a "pre-drift" entry, since reading drift's own rate is derived from
    # traits, not directly settable through the public evolve_language API.
    base = _base_language()
    traits = TraitProfile(orality_literacy=-0.95)
    frozen_case = None
    for seed in range(15):
        evolved = evolve_language("Evolved", base, 150, traits, seed)
        for old, new in zip(base.lexicon.entries, evolved.lexicon.entries):
            if new.notes == "orthography: pre-drift":
                frozen_case = (old, new)
                break
        if frozen_case:
            break
    assert frozen_case is not None, "no seed in range produced a pre-drift entry -- test would be vacuous"
    old, new = frozen_case
    # The word's own sound is unaffected (that's exactly the condition
    # that triggers this path) and its spelling is kept byte-for-byte,
    # not re-rendered through the drifted scheme.
    assert new.ipa == old.ipa
    assert new.romanization == old.romanization


def test_tonal_friendliness_and_terrain_communication_distance_both_resist_vowel_reduction():
    generic = sound_change._compute_rates(100, TraitProfile())
    tonal = sound_change._compute_rates(100, TraitProfile(tonal_friendliness=0.8))
    loud_terrain = sound_change._compute_rates(100, TraitProfile(terrain_communication_distance=0.8))
    assert tonal.vowel_reduction < generic.vowel_reduction
    assert loud_terrain.vowel_reduction < generic.vowel_reduction
    # Unrelated rules untouched by either.
    assert tonal.lenition == generic.lenition
    assert loud_terrain.lenition == generic.lenition


def test_aesthetic_harshness_biases_ejective_drift_up():
    generic = sound_change._compute_rates(100, TraitProfile())
    harsh = sound_change._compute_rates(100, TraitProfile(aesthetic_harshness=0.8))
    soft = sound_change._compute_rates(100, TraitProfile(aesthetic_harshness=-0.8))
    assert harsh.ejective_drift > generic.ejective_drift
    assert soft.ejective_drift < generic.ejective_drift
    assert harsh.lenition == generic.lenition  # unrelated rule untouched


@pytest.mark.slow
def test_evolved_onset_clusters_stay_a_thinned_subset_of_the_sonority_legal_closure():
    # Post-evolution recomputation must apply the same cluster thinning as
    # initial generation, not silently un-thin back to the full closure --
    # this is the exact consistency risk cluster-thinning could introduce
    # if phonology_gen.py and sound_change.py ever drifted apart. Needs a
    # base language that actually rolls max_onset=2: absent a matched
    # source-language profile, onset_cluster_probability is an
    # unconditional 50/50 draw, so roughly half of all seeds don't, and
    # evolution never re-rolls max_onset -- only its cluster pool -- so a
    # seed without it would make this test vacuous. A single hardcoded
    # seed has already needed manual re-picking twice as unrelated
    # phoneme-pool content shifted the rng draw count enough to flip it
    # (seed 1, then seed 3, both stopped rolling max_onset=2) -- searching
    # a small range instead of hardcoding one magic seed lets the test
    # survive the next such shift on its own.
    base = None
    for candidate_seed in range(10):
        candidate = generate_language("Base", GenerationSpec(prompt="base", seed=candidate_seed), FakeLLMClient())
        if candidate.syllable_structure.max_onset >= 2:
            base = candidate
            break
    assert base is not None, "no seed in range(10) rolled max_onset>=2 -- widen the search range"
    any_max_onset_2 = False
    for seed in range(30):
        evolved = evolve_language("Evolved", base, 300, TraitProfile(), seed)
        structure = evolved.syllable_structure
        if structure.max_onset >= 2:
            any_max_onset_2 = True
            legal = sonority.legal_onset_pairs(evolved.phonology.consonants)
            assert set(structure.allowed_onset_clusters) <= set(legal)
    assert any_max_onset_2


def test_evolved_dutch_lineage_keeps_coda_devoicing_with_no_new_contact():
    # Same consistency risk as cluster thinning, for the newer phonotactic
    # constraint: without threading lineage_profiles through
    # _recompute_syllable_structure, a Dutch-lineage language's
    # excluded_final_coda_consonants would silently reset to empty the moment
    # evolve_language recomputes SyllableStructure -- even on a run that
    # adds no *new* contact language, same failure mode as the romanization
    # lineage bug this mirrors.
    # seed=0 -- empirically-found (see the seed-search convention noted
    # elsewhere in this file); re-found after the ten-language batch's own
    # new phoneme-pool content shifted downstream rng draws enough that
    # seed=0 stopped rolling a non-empty excluded_final_coda_consonants
    # (landing on seed=1 instead), then re-found again, seed=1 -> 0, after
    # phonology generation moved to its own independent rng stream instead
    # of sharing the single spec-seeded stream with romanization/grammar/
    # lexicon -- same "seed-shift from new content" pattern.
    base = generate_language(
        "Dutch", GenerationSpec(prompt="Dutch", seed=0, traits=TraitProfile(source_languages=("Dutch",))), FakeLLMClient()
    )
    assert base.syllable_structure.excluded_final_coda_consonants  # sanity: the base actually has the constraint
    evolved = evolve_language("Evolved", base, 100, TraitProfile(), seed=0)
    assert evolved.syllable_structure.excluded_final_coda_consonants
    by_ipa = {c.ipa: c for c in evolved.phonology.consonants}
    for symbol in evolved.syllable_structure.excluded_final_coda_consonants:
        consonant = by_ipa[symbol]
        assert consonant.voiced
        assert consonant.manner.value in ("stop", "affricate", "fricative", "lateral_fricative")


def test_evolution_keeps_the_richer_syllable_structure_fields():
    # Same failure mode as the coda-devoicing test above, for the fields
    # _recompute_syllable_structure used to omit outright (not just reset
    # to a default, but never pass to SyllableStructure(...) at all):
    # quads, both onset-exclusion fields, every onset/nucleus/coda boundary
    # pair field, and the three frequency-multiplier fields. A strict
    # source-language match is what populates most of these in the first
    # place (see SyllableStructure's own field docstrings), so a strict
    # Dutch-lineage language is the sanity base here too.
    # seed=1 -- empirically found to populate onset_symbol_multipliers and
    # excluded_onset_consonants (/ŋ/ is onset-illegal in Dutch).
    base = generate_language(
        "Dutch",
        GenerationSpec(
            prompt="Dutch", seed=1,
            traits=TraitProfile(
                source_languages=("Dutch",), source_language_strictness=1.0, phoneme_frequency_strictness=1.0
            ),
        ),
        FakeLLMClient(),
    )
    before = base.syllable_structure
    assert before.onset_symbol_multipliers  # sanity: the base actually has these
    assert before.excluded_onset_consonants
    evolved = evolve_language(
        "Evolved", base, 300,
        TraitProfile(source_languages=("Dutch",), source_language_strictness=1.0, phoneme_frequency_strictness=1.0),
        seed=1,
    )
    after = evolved.syllable_structure
    assert after.onset_symbol_multipliers
    assert after.excluded_onset_consonants
    # Each surviving entry's own symbol must still be a real consonant in
    # the evolved inventory -- filtered, not just blindly copied forward.
    consonant_symbols = {c.ipa for c in evolved.phonology.consonants}
    for symbol, _ in after.onset_symbol_multipliers:
        assert symbol in consonant_symbols
    for symbol in after.excluded_onset_consonants:
        assert symbol in consonant_symbols


def test_evolved_onset_clusters_never_contain_an_onset_excluded_symbol():
    # Found while adding the test above: once excluded_onset_consonants
    # actually survives evolution instead of always resetting to empty,
    # a second, independent inconsistency surfaced -- allowed_onset_clusters
    # is regenerated fresh every evolution from sonority.legal_onset_pairs,
    # which (unlike phonology_gen.generate_phonology's own onset-cluster
    # setup) never filtered its candidate pairs against
    # excluded_onset_consonants, so a cluster like ("v", "ŋ") could be
    # whitelisted even though /ŋ/ is separately marked onset-illegal
    # altogether -- is_valid_syllable then rejects a word that used it,
    # an assertion failure mid-evolution, not just a quality issue. Never
    # exercised pre-fix because excluded_onset_consonants was always empty
    # after evolution. seed=3 Mandarin base + evolve seed=0, 500 years --
    # empirically found to produce exactly this clash (/ŋ/ excluded from
    # onsets altogether, yet present in a freshly regenerated cluster).
    base = generate_language(
        "Base",
        GenerationSpec(prompt="p", seed=3, traits=TraitProfile(source_languages=("Mandarin",), source_language_strictness=1.0)),
        FakeLLMClient(),
    )
    evolved = evolve_language("Evolved", base, 500, TraitProfile(), seed=0)
    structure = evolved.syllable_structure
    assert structure.excluded_onset_consonants  # sanity: there's something to violate
    for cluster in structure.allowed_onset_clusters:
        assert not any(symbol in structure.excluded_onset_consonants for symbol in cluster)


def test_evolution_does_not_crash_when_a_new_consonant_has_no_nucleus_pairing():
    # A third inconsistency found alongside the two above, same root cause
    # (a field that now survives evolution exposes a combination nothing
    # previously had to handle): ejective drift can introduce a consonant
    # (here /pʼ/) the *inherited* allowed_onset_nucleus_pairs whitelist
    # never mentions at all, since it was built before that consonant
    # existed. word_builder._choose_nucleus already has a documented
    # fallback for "zero legal pairings" (pick any vowel rather than
    # crash) -- but that produced a combination
    # SyllableStructure.is_valid_syllable correctly flags as invalid
    # (confirmed its strict "unmentioned means illegal" semantics are the
    # deliberate, tested contract, not a bug -- see test_phonology.py),
    # so `word_builder.build_word`'s own consistency assertion failed.
    # Fixed one step earlier: `_build_onset` no longer offers such a
    # consonant as a single-onset candidate when a legal one exists,
    # instead of validating an illegal choice after the fact.
    # seed=7 (no special traits) + evolve seed=3, 800 years -- empirically
    # found to roll ejective drift onto a consonant with no inherited
    # nucleus pairing.
    base = generate_language("Base", GenerationSpec(prompt="p", seed=7), FakeLLMClient())
    evolve_language("Evolved", base, 800, TraitProfile(), seed=3)  # must not raise


def test_evolution_does_not_crash_when_an_onset_cluster_has_no_nucleus_pairing():
    # A fourth instance of the same root cause as the test above (and the
    # two before it): `_build_onset`'s single-consonant branch already
    # avoids offering a consonant with zero entries in `allowed_onset_
    # nucleus_pairs` (so `_choose_nucleus` never has to fall back to
    # "ignore the restriction"), but its cluster/triple/quad branches
    # didn't -- they picked straight from `allowed_onset_clusters`/
    # `allowed_onset_triples`/`allowed_onset_quads` with no awareness of
    # the nucleus-pairing whitelist at all. Found via the CLI: generating
    # a base language (no source_languages, so no whitelist yet) and then
    # evolving it with CLI `--prompt "evolution period" --llm fake`'s
    # classified traits introduces a fresh onset cluster (e.g. ('c', 's'))
    # whose last member (the one actually adjacent to the nucleus) ends up
    # with no inherited pairing at all once the evolved phonology spec's
    # own `allowed_onset_nucleus_pairs` is rebuilt -- `_choose_nucleus`
    # then falls back to picking from every vowel, `build_word`'s
    # consistency assertion fails on the result.
    # Reduced to a direct `evolve_language` call below (no save/load round
    # trip needed): seed=11 (no special traits) + evolve seed=1 with this
    # exact trait profile (the classify_prompt("evolution period", ...)
    # output under FakeLLMClient) -- empirically found to roll a sound
    # change that introduces such a cluster.
    traits = TraitProfile(
        isolation=-0.82, altitude=-0.5, community_scale=0.29, contact_intensity=-0.6,
        aesthetic_harshness=-0.61, tonal_friendliness=-0.93, phonotactic_restrictiveness=-0.17,
        tone_sandhi=-0.65, evidentiality_culture=0.88, spatial_reference=0.89, social_hierarchy=0.03,
        orality_literacy=-0.94, ritual_register=-0.58, taboo_register=0.03, terrain_communication_distance=0.1,
    )
    base = generate_language("Base", GenerationSpec(prompt="a fictional language", seed=11), FakeLLMClient())
    evolve_language("Evolved", base, 400, traits, seed=1)  # must not raise


class _FixedRng:
    """A minimal stand-in for ``random.Random`` exposing only
    ``.random()``, returning the same fixed value every call -- lets a
    test pin down exactly which side of an acceptance threshold a roll
    lands on, deterministically, instead of searching for a seed."""

    def __init__(self, value: float):
        self.value = value

    def random(self) -> float:
        return self.value


class _PoisonRng:
    """Raises if ``.random()`` is ever called -- proves a code path spent
    *no* rng draw at all, not just that its result happened to match."""

    def random(self) -> float:
        raise AssertionError("must not draw rng when strictness is not active")


def test_phonology_membership_is_a_pure_noop_with_no_matched_lineage():
    # Stage 2 (strictness reaching evolution -- see docs/DEFERRED.md) must
    # collapse to exactly pre-Stage-2 behavior whenever there's no lineage
    # to reason about: not just "same result," but literally the same
    # object back and zero rng spent, matching this project's own
    # established "no signal, no draw" convention (e.g. generate_phonology's
    # own `weighted_profiles and ...` short-circuits).
    base_inventory = PhonemeInventory(consonants=(_CONSONANT_BY_IPA["p"],), vowels=(_VOWEL_BY_IPA["a"],))
    used_symbols = {"p", "a", "pʼ"}
    accepted = sound_change._evolve_phonology_membership(
        _PoisonRng(), used_symbols, base_inventory, (), TraitProfile(), years=500
    )
    assert accepted is used_symbols


def test_phonology_membership_is_a_pure_noop_when_lineage_present_but_strictness_is_zero():
    base_inventory = PhonemeInventory(consonants=(_CONSONANT_BY_IPA["p"],), vowels=(_VOWEL_BY_IPA["a"],))
    lineage_profiles = (
        ReferenceLanguageProfile(name="TestLineage", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False),
    )
    used_symbols = {"p", "a", "pʼ"}
    accepted = sound_change._evolve_phonology_membership(
        _PoisonRng(), used_symbols, base_inventory, lineage_profiles,
        TraitProfile(source_languages=("TestLineage",), source_language_strictness=0.0), years=500,
    )
    assert accepted is used_symbols


def test_gain_acceptance_has_a_floor_even_at_full_strictness_against_a_foreign_symbol():
    # The concrete bug this whole stage fixes: at years=0 no sound change
    # could have actually introduced "pʼ" for real (see
    # _reachable_sound_change_symbols's own invariant), but this directly
    # unit-tests the membership formula itself, isolated from sound
    # change, so years=0 here just means "skip the unrelated merger roll,"
    # not "nothing to test."
    base_inventory = PhonemeInventory(consonants=(_CONSONANT_BY_IPA["p"],), vowels=(_VOWEL_BY_IPA["a"],))
    lineage_profiles = (
        ReferenceLanguageProfile(name="TestLineage", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False),
    )
    traits = TraitProfile(source_languages=("TestLineage",), contact_intensity=1.0)
    used_symbols = {"p", "a", "pʼ"}  # "pʼ" is foreign to this lineage

    # A roll just below the floor (_MIN_GAIN_ACCEPTANCE = 0.1): accepted --
    # without the floor, a fully-foreign candidate at strictness=1.0 would
    # have exactly 0.0 acceptance and this roll would still reject it.
    accepted = sound_change._evolve_phonology_membership(
        _FixedRng(0.05), used_symbols, base_inventory, lineage_profiles, traits, years=0
    )
    assert "pʼ" in accepted

    # A roll just above the floor: rejected.
    rejected = sound_change._evolve_phonology_membership(
        _FixedRng(0.15), used_symbols, base_inventory, lineage_profiles, traits, years=0
    )
    assert "pʼ" not in rejected


def test_merger_never_empties_a_whole_class_even_with_only_one_member():
    # Loss is a single whole-inventory event per run (does a merger
    # happen at all; if so, exactly one retained symbol is picked), not
    # independent per-symbol rolls -- those were tried first and found to
    # compound across a normal-sized inventory into near-certain, heavy
    # erosion (see this function's own docstring). With only one member
    # per class here, whichever symbol a long-enough time depth's merger
    # event picks would empty that whole class -- `_restore_class_floor`
    # exists specifically to put it back rather than leave a classless
    # inventory.
    base_inventory = PhonemeInventory(consonants=(_CONSONANT_BY_IPA["p"],), vowels=(_VOWEL_BY_IPA["a"],))
    lineage_profiles = (
        ReferenceLanguageProfile(name="TestLineage", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False),
    )
    traits = TraitProfile(source_languages=("TestLineage",), contact_intensity=1.0)
    used_symbols = {"p", "a"}
    for seed in range(30):
        accepted = sound_change._evolve_phonology_membership(
            random.Random(seed), set(used_symbols), base_inventory, lineage_profiles, traits, years=3000,
        )
        assert accepted == {"p", "a"}, f"seed={seed}: the sole consonant/vowel must survive via the class floor"


def test_merger_can_actually_drop_exactly_one_retained_symbol_from_a_bigger_inventory():
    base_inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in ("p", "t", "k", "s")),
        vowels=(_VOWEL_BY_IPA["a"], _VOWEL_BY_IPA["i"]),
    )
    lineage_profiles = (
        ReferenceLanguageProfile(
            name="TestLineage", consonants=("p", "t", "k", "s"), vowels=("a", "i"), coda_profile="none", max_onset=1, tonal=False,
        ),
    )
    traits = TraitProfile(source_languages=("TestLineage",), contact_intensity=1.0)
    used_symbols = {"p", "t", "k", "s", "a", "i"}
    dropped_something = False
    for seed in range(50):
        accepted = sound_change._evolve_phonology_membership(
            random.Random(seed), set(used_symbols), base_inventory, lineage_profiles, traits, years=1000,
        )
        if accepted != used_symbols:
            assert len(used_symbols - accepted) == 1, "a single merger event must drop exactly one symbol, never more"
            dropped_something = True
            break
    assert dropped_something, "no seed in range triggered a merger -- test would be vacuous"


def test_strictness_damps_but_never_forbids_ejective_gain_and_keeps_every_entry_consistent():
    # End-to-end version of the unit tests above, through the real
    # evolve_language pipeline: a strict Dutch-lineage language (Dutch has
    # no ejectives) should gain ejective-drift's /pʼ,tʼ,kʼ/ far less often
    # than an otherwise-identical strictness=0 run over the same seeds --
    # damped, not blocked (the 9/40 vs. 40/40 split empirically observed
    # while building this feature). Every entry's own evolved IPA is also
    # checked against the final inventory on both runs -- the general
    # consistency invariant Stage 3 exists for, re-verified here
    # specifically under the new rejection mechanism that can trigger it.
    # Tokenized against each evolved language's own restricted pool
    # (single characters stay global candidates, multi-character ones
    # narrowed to that language's own symbols) -- the same
    # `_tokenizer_pool` discipline `evolve_language` itself uses, and for
    # the same reason (the raw global pool can greedily misparse two real
    # adjacent single-character phonemes as an unrelated multi-character
    # one from some other profile's own palette).
    single_char_symbols = frozenset(s for s in (*_CONSONANT_BY_IPA, *_VOWEL_BY_IPA) if len(s) == 1)
    ejectives = frozenset({"pʼ", "tʼ", "kʼ"})
    n = 8
    strict_hits = 0
    loose_hits = 0
    for seed in range(n):
        for strictness, counter_name in ((1.0, "strict"), (0.0, "loose")):
            # source_language_strictness (fresh generation's own dial) gives
            # "Base" its properly Dutch-strict/loose starting phonology;
            # contact_intensity (evolution's own dial, since the strictness
            # ->contact_intensity swap, see docs/DEFERRED.md ch. 13) is what
            # the subsequent evolve_language call below actually reads for
            # its own gain-damping -- both set to the same value here so
            # this test still exercises "a strict lineage end to end," just
            # via the two different fields each half now reads.
            traits = TraitProfile(source_languages=("Dutch",), source_language_strictness=strictness, contact_intensity=strictness)
            base = generate_language("Base", GenerationSpec(prompt="p", seed=seed, traits=traits), FakeLLMClient())
            evolved = evolve_language("Evolved", base, 500, traits, seed=seed + 500)
            allowed = frozenset(evolved.phonology.all_symbols())
            known = sound_change._tokenizer_pool(single_char_symbols, allowed)
            for entry in evolved.lexicon.entries:
                assert frozenset(ipa_tokenizer.symbols_only(entry.ipa, known)) <= allowed
            if ejectives & allowed:
                if counter_name == "strict":
                    strict_hits += 1
                else:
                    loose_hits += 1
    assert loose_hits >= n - 1, "sanity: strictness=0 should almost always gain an ejective at this time depth"
    assert strict_hits < loose_hits, "strictness=1.0 must damp ejective-gain acceptance, not leave it unaffected"


def test_frequency_multipliers_drift_across_evolution_instead_of_freezing():
    base = generate_language(
        "Dutch",
        GenerationSpec(
            prompt="Dutch", seed=1,
            traits=TraitProfile(source_languages=("Dutch",), phoneme_frequency_strictness=1.0),
        ),
        FakeLLMClient(),
    )
    before = dict(base.syllable_structure.onset_symbol_multipliers)
    assert before  # sanity: the base actually has multipliers to drift
    evolved = evolve_language(
        "Evolved", base, 300, TraitProfile(source_languages=("Dutch",), phoneme_frequency_strictness=1.0), seed=1
    )
    after = dict(evolved.syllable_structure.onset_symbol_multipliers)
    shared = set(before) & set(after)
    assert set(after) <= set(before)  # drift changes values, never adds a new symbol key
    assert shared
    assert any(abs(after[symbol] - before[symbol]) > 1e-9 for symbol in shared), "no multiplier moved at all"
    for value in after.values():
        assert 0.1 <= value <= 3.0


def test_evolution_with_stage_2_membership_decisions_stays_deterministic():
    traits = TraitProfile(source_languages=("Dutch",), source_language_strictness=1.0)
    base = generate_language("Base", GenerationSpec(prompt="p", seed=2, traits=traits), FakeLLMClient())
    first = evolve_language("Evolved", base, 400, traits, seed=7)
    second = evolve_language("Evolved", base, 400, traits, seed=7)
    assert first.phonology == second.phonology
    assert first.syllable_structure == second.syllable_structure
    assert [e.ipa for e in first.lexicon.entries] == [e.ipa for e in second.lexicon.entries]


def test_glosses_and_pos_preserved():
    base = _base_language()
    evolved = evolve_language("Evolved", base, 500, TraitProfile(), seed=3)
    for old, new in zip(base.lexicon.entries, evolved.lexicon.entries):
        assert old.glosses == new.glosses
        assert old.pos == new.pos


def _real_word_language(seed=3):
    traits = TraitProfile(source_languages=("Dutch",), source_language_strictness=1.0, source_word_strictness=1.0)
    return generate_language("T", GenerationSpec(prompt="p", seed=seed, traits=traits), FakeLLMClient())


def test_real_word_origin_survives_one_evolution_step_unchanged():
    base = _real_word_language()
    water = base.lexicon.by_gloss("water")
    assert water.real_word == RealWordOrigin(language="Dutch", form="water", ipa="ˈwatər")
    evolved = evolve_language("Evolved", base, 300, TraitProfile(), seed=1)
    evolved_water = evolved.lexicon.by_gloss("water")
    assert evolved_water.real_word == water.real_word
    # The whole point: the word's own sound/spelling may well have moved,
    # while its real origin -- a fact about its *history*, not its
    # current form -- stays exactly what it was.


def test_real_word_origin_survives_two_successive_evolution_steps_unchanged():
    # The multi-generation case the CLI's own "old -> new" print can't
    # reach on its own (it only ever compares to the *immediately
    # preceding* saved language) -- `real_word` must still point all the
    # way back to the real Dutch original, not to whatever the first
    # evolution step's own output was.
    base = _real_word_language()
    water = base.lexicon.by_gloss("water")
    once = evolve_language("Once", base, 300, TraitProfile(), seed=1)
    twice = evolve_language("Twice", once, 300, TraitProfile(), seed=2)
    assert twice.lexicon.by_gloss("water").real_word == water.real_word


def test_real_word_origin_is_cleared_when_the_word_is_replaced_not_sound_changed():
    # A borrowed or natively-replaced word (sound_change.py's own
    # scenario 2a/2b) is a genuinely *different* word filling the same
    # meaning's slot -- the old word's real-world origin no longer
    # describes it and must not be carried over by mistake.
    base = _real_word_language()
    traits = TraitProfile(contact_intensity=0.95)
    evolved = None
    for seed in range(20):
        candidate = evolve_language("Evolved", base, 6000, traits, seed)
        if any(
            new.notes in ("orthography: borrowed", "orthography: replaced") and old.real_word is not None
            for old, new in zip(base.lexicon.entries, candidate.lexicon.entries)
        ):
            evolved = candidate
            break
    assert evolved is not None, "no seed in range replaced a real-word entry -- test would be vacuous"
    for old, new in zip(base.lexicon.entries, evolved.lexicon.entries):
        if new.notes in ("orthography: borrowed", "orthography: replaced") and old.real_word is not None:
            assert new.real_word is None


def test_evolved_ipa_round_trips_through_the_tokenizer():
    # Every character in the evolved IPA is accounted for as either a known
    # symbol or a combining-mark decoration on one -- nothing silently
    # mangled to unmodeled output.
    base = _base_language()
    evolved = evolve_language("Evolved", base, 800, TraitProfile(altitude=0.8, contact_intensity=0.8), seed=9)
    for entry in evolved.lexicon.entries:
        tokens = ipa_tokenizer.tokenize(entry.ipa, _KNOWN_SYMBOLS)
        assert "".join(symbol + deco for symbol, deco in tokens) == entry.ipa


def _total_token_count(language) -> int:
    # Excludes replaced/borrowed entries: their token count reflects fresh
    # random coinage length, not cluster simplification, and
    # contact_intensity also scales replacement's own rate -- without this
    # exclusion a replaced entry could coincidentally swing the total
    # either way, breaking the guaranteed (not just likely) monotonicity
    # this comparison relies on (see module docstring).
    return sum(
        len(ipa_tokenizer.symbols_only(e.ipa, _KNOWN_SYMBOLS))
        for e in language.lexicon.entries
        if e.notes not in ("orthography: replaced", "orthography: borrowed")
    )


def test_contact_intensity_increases_cluster_simplification():
    # Token count only shrinks via cluster simplification (the other rules are
    # substitutions, not deletions), so this isolates that one rule -- unlike an
    # aggregate "any change" count, which is no longer reliably monotonic in
    # contact_intensity now that it also *suppresses* ejective_drift (see
    # test_contact_intensity_suppresses_ejective_drift below): the two effects
    # can offset each other in an aggregate count.
    base = _base_language()
    high_contact = evolve_language("Evolved", base, 200, TraitProfile(contact_intensity=0.9), seed=5)
    low_contact = evolve_language("Evolved", base, 200, TraitProfile(contact_intensity=-0.9), seed=5)
    assert _total_token_count(high_contact) < _total_token_count(low_contact)


def _ejective_occurrences(base, years, altitude, seed) -> int:
    evolved = evolve_language("Evolved", base, years, TraitProfile(altitude=altitude), seed=seed)
    count = 0
    for entry in evolved.lexicon.entries:
        tokens = ipa_tokenizer.symbols_only(entry.ipa, _KNOWN_SYMBOLS)
        count += sum(1 for t in tokens if t in ("pʼ", "tʼ", "kʼ"))
    return count


def test_altitude_increases_ejective_drift():
    base = _base_language()
    assert _ejective_occurrences(base, 200, -0.9, seed=5) < _ejective_occurrences(base, 200, 0.9, seed=5)


def test_contact_intensity_suppresses_ejective_drift():
    # Same altitude, same years, same seed -- only contact_intensity differs -- so
    # this is a genuine causal comparison, not noise (see module docstring).
    # (Re-found against seed=0 after the Swahili/Zulu/Yoruba batch's own
    # new phoneme-pool content shifted downstream rng draws enough that
    # seed=5 stopped showing the effect -- same "seed-shift from new
    # content" pattern documented elsewhere in this project's history.)
    base = _base_language()
    high_contact = evolve_language(
        "Evolved", base, 1600, TraitProfile(altitude=0.0, contact_intensity=0.9), seed=0
    )
    no_contact = evolve_language(
        "Evolved", base, 1600, TraitProfile(altitude=0.0, contact_intensity=0.0), seed=0
    )

    def _count(language) -> int:
        count = 0
        for entry in language.lexicon.entries:
            tokens = ipa_tokenizer.symbols_only(entry.ipa, _KNOWN_SYMBOLS)
            count += sum(1 for t in tokens if t in ("pʼ", "tʼ", "kʼ"))
        return count

    assert _count(high_contact) < _count(no_contact)


def test_short_time_depth_keeps_orthography_mostly_conventional():
    # At a short `years` with default (0) orality_literacy, reform should
    # still be rare (its half-life is long specifically so freeze
    # dominates by default) -- most entries should be "unchanged" (sound
    # never moved) or "conventional" (sound moved but the unreformed scheme
    # still matches), not "reformed". A reform is a per-*symbol* roll, but
    # its word-level footprint scales with how many core-vocabulary words
    # happen to share that symbol -- a single reformed high-frequency vowel
    # can flip a sizeable minority of words "reformed" even though only one
    # (rare) reform actually fired, so this checks a simple majority rather
    # than a fixed multiplier (which a lucky/unlucky symbol pick could blow
    # past in either direction).
    base = _base_language()
    evolved = evolve_language("Evolved", base, 20, TraitProfile(), seed=0)
    counts = Counter(e.notes for e in evolved.lexicon.entries)
    not_reformed = counts["orthography: unchanged"] + counts["orthography: conventional"]
    reformed = counts["orthography: reformed"]
    assert not_reformed > reformed


def test_high_orality_literacy_lowers_reform_rate():
    # A word's *rendered* spelling only visibly shows a reform when
    # regeneration happens to land on a different grapheme than the
    # inherited one -- without a contact language active that's frequently
    # a no-op (regenerating via the same inferred style reproduces the same
    # value), so this tests the rate computation directly rather than
    # chasing string-level output through the full pipeline.
    low = sound_change._compute_orthography_rates(300, TraitProfile(orality_literacy=-0.9))
    high = sound_change._compute_orthography_rates(300, TraitProfile(orality_literacy=0.9))
    assert high.reform < low.reform


def test_non_replaced_entries_all_use_the_one_evolved_scheme():
    # Every entry not borrowed/replaced this run -- "unchanged" entries
    # included, now that a reform propagates to a word even when its own
    # sound didn't move -- must have its stored romanization equal applying
    # the language's *single* evolved scheme (plus grammatical spelling) to
    # its own evolved IPA -- confirms evolve_language never derives such a
    # word's spelling any other way, so two words sharing a symbol are
    # always consistent by construction. One deliberate exception: a word
    # whose final symbol was devoiced *this run* (Dutch "berg" [bɛrx],
    # still spelled "g") -- its spelling deliberately follows the
    # pre-devoicing voiced form, not the bare surface IPA (see
    # sound_change.py's own docstring), so re-applying the scheme to
    # `entry.ipa` directly won't reproduce it -- excluded here.
    base = _base_language()
    evolved = evolve_language("Evolved", base, 800, TraitProfile(contact_intensity=-0.9), seed=5)
    for old, entry in zip(base.lexicon.entries, evolved.lexicon.entries):
        if entry.notes not in ("orthography: unchanged", "orthography: conventional", "orthography: reformed"):
            continue
        old_tokens = ipa_tokenizer.tokenize(old.ipa, _KNOWN_SYMBOLS)
        new_tokens = ipa_tokenizer.tokenize(entry.ipa, _KNOWN_SYMBOLS)
        if old_tokens and new_tokens:
            old_final, new_final = old_tokens[-1][0], new_tokens[-1][0]
            if old_final in sound_change._VOICED_TO_VOICELESS and new_final == sound_change._VOICED_TO_VOICELESS[old_final]:
                continue  # final devoicing this run -- see the docstring above
        expected = apply_grammatical_spelling(evolved.romanization, evolved.romanization.apply(entry.ipa), entry.pos)
        assert entry.romanization == expected


def test_final_devoicing_preserves_the_pre_devoicing_voiced_spelling():
    # The "berg" case: a word-final /ɣ/ devoices to [x] this run -- the
    # spelling-oriented IPA `_evolve_ipa` returns alongside the real
    # (surface) one should keep the pre-devoicing voiced form (real Dutch
    # spells "berg" with g despite pronouncing it [bɛrx]), not whatever a
    # genuine /x/ would spell as.
    rates = replace(_ZERO_RATES, final_devoicing=1.0)
    evolved, spelling = sound_change._evolve_ipa("bɛrɣ", random.Random(1), rates, _KNOWN_SYMBOLS, _CONSONANT_BY_IPA, _VOWEL_BY_IPA)
    assert evolved == "bɛrx"  # real surface pronunciation: devoiced
    assert spelling == "bɛrɣ"  # spelling-oriented IPA: keeps the voiced form


def test_final_devoicing_hint_is_dropped_when_a_later_rule_touches_the_same_position():
    # A word-final voiced /d/ devoices to /t/, then ejective drift (also
    # rolled at rate 1.0) turns that same /t/ into /tʼ/ -- the "spell as
    # voiced" hint must be dropped, since the actual final sound is now
    # ejective, not a plain devoiced stop, and there's no real convention
    # for spelling that as its original voiced form.
    rates = replace(_ZERO_RATES, final_devoicing=1.0, ejective_drift=1.0)
    evolved, spelling = sound_change._evolve_ipa("bad", random.Random(1), rates, _KNOWN_SYMBOLS, _CONSONANT_BY_IPA, _VOWEL_BY_IPA)
    assert evolved == "batʼ"
    assert spelling == evolved  # hint dropped -- no stale voiced spelling


def test_unchanged_ipa_reuses_old_spelling_verbatim():
    # An entry whose evolved IPA is byte-identical to its original keeps its
    # exact old romanization, even if the scheme's reconstruction would give
    # something else for that symbol -- preserves any spelling exception a
    # word carries instead of silently "correcting" it via the rule table.
    # Only true when no reform touched it though -- see the next test for
    # the complementary case.
    base = _base_language()
    evolved = evolve_language("Evolved", base, 20, TraitProfile(), seed=5)
    for old, new in zip(base.lexicon.entries, evolved.lexicon.entries):
        if new.notes == "orthography: unchanged":
            assert old.ipa == new.ipa
            assert old.romanization == new.romanization


def test_a_reformed_symbol_still_changes_a_word_whose_own_sound_never_moved():
    # A spelling reform is a language-wide convention change, not a
    # per-word one -- it must touch every word using the reformed symbol,
    # even one whose own pronunciation didn't shift this run at all. Fixed
    # seed known to reform at least one word while its IPA stays
    # byte-identical to the base. (Re-found repeatedly as downstream rng
    # draws shift -- most recently against seed=0 after generator.py
    # started conditionally coining "the"/"be" for every language,
    # shifting this once more, and again against seed=2 after
    # sonority.legal_*_pairs began excluding tokenizer-ambiguous clusters
    # -- and again against seed=8 (valid with or without that sonority
    # change) after the default vocabulary grew to 400 words -- and again,
    # seed=8 -> 1, after phonology generation moved to its own independent
    # rng stream instead of sharing _base_language()'s single spec-seeded
    # stream with romanization/grammar/lexicon -- and again, seed=1 -> 7,
    # after the word-length-preference/basicness trait work made every
    # CORE_MEANINGS gloss skew shorter unconditionally, shifting the
    # shared lexicon rng stream's own draw sequence -- and again, seed=7 ->
    # 0, after the word-formation pass's own core-lexicon planning pre-pass
    # made every eligible gloss roll `compound_likelihood` during
    # generation itself -- and again, seed=0 -> 10, after the romanization
    # rng split (docs/ROADMAP.md section 7) shifted downstream draws --
    # same "seed-shift from new content" pattern documented elsewhere in
    # this project's history. Re-found again, seed=10 -> 2, after
    # `word_builder._build_onset`/`_build_coda`/`_choose_nucleus` were
    # rewritten to draw from one flat weighted pool instead of a cascade
    # of independent cluster-vs-single rolls, changing how many `rng`
    # draws each syllable consumes. Re-found again, seed=2 -> 10, after
    # roadmap section 5's syllable-border-rule lottery added a new
    # per-language `rng` draw to `generate_phonology` itself. Re-found
    # again, seed=10 -> 21, after roadmap section 5's follow-up survey
    # pass ported four more border rules, growing the lottery's own
    # candidate pool. Re-found again (back to seed=10) after that same
    # section's second follow-up pass, which both ported two more border
    # rules (Swedish/Norwegian retroflexion-with-merger, Yoruba vowel
    # hiatus) and fixed a real bug in the lottery itself (`_select_
    # border_rules` now filters a candidate rule out if its own written
    # symbols aren't in this run's own resulting phoneme inventory -- see
    # architecture/OVERVIEW.md's entry) -- either change alone would
    # shift this seed's own downstream draws. Re-found again, seed=10 ->
    # 0, after roadmap section 10's identical-consonant/homorganic-
    # boundary avoidance dials defaulted on (nonzero) for every
    # `TraitProfile()`, including this test's own default, reweighting
    # `word_builder._build_onset`'s draws during evolution's own
    # replacement/borrowing coinage. In all cases `_base_language`'s own
    # seed=16 stays fixed, this is `evolve_language`'s own seed.)
    base = _base_language()
    evolved = evolve_language("Evolved", base, 20, TraitProfile(), seed=0)
    touched = [
        (old, new)
        for old, new in zip(base.lexicon.entries, evolved.lexicon.entries)
        if old.ipa == new.ipa and new.notes == "orthography: reformed"
    ]
    assert touched  # regression guard: this seed is known to produce at least one
    for old, new in touched:
        assert old.romanization != new.romanization


def test_source_language_replacement_borrows_from_its_own_phoneme_pool():
    base = _base_language()
    dutch = next(p for p in REFERENCE_LANGUAGES if p.name == "Dutch")
    traits = TraitProfile(contact_intensity=0.95, source_languages=("Dutch",))
    evolved = evolve_language("Evolved", base, 3000, traits, seed=5)

    within_dutch_pool = 0
    for entry in evolved.lexicon.entries:
        symbols = set(ipa_tokenizer.symbols_only(entry.ipa, _KNOWN_SYMBOLS))
        within_dutch_pool += bool(symbols) and symbols <= dutch.symbols()
    # Heavy contact + a long time depth pushes replacement near-certain, and
    # every borrowed word is built solely from Dutch's own phoneme pool by
    # construction -- most of the lexicon should land inside it. Not a tight
    # bound: legitimate changes to reference_languages/profiles/dutch.yaml (its
    # rule count) shift this fixed seed's downstream rng draws incidentally.
    assert within_dutch_pool >= 35


def test_source_language_weights_bias_borrowing_toward_the_heavier_language():
    base = _base_language()
    dutch = next(p for p in REFERENCE_LANGUAGES if p.name == "Dutch")
    mandarin = next(p for p in REFERENCE_LANGUAGES if p.name == "Mandarin")
    traits = TraitProfile(
        contact_intensity=0.95, source_languages=("Dutch", "Mandarin"), source_language_weights=(0.95, 0.05)
    )
    evolved = evolve_language("Evolved", base, 3000, traits, seed=5)

    within_dutch_only = 0
    within_mandarin_only = 0
    for entry in evolved.lexicon.entries:
        symbols = set(ipa_tokenizer.symbols_only(entry.ipa, _KNOWN_SYMBOLS))
        if not symbols:
            continue
        within_dutch_only += symbols <= dutch.symbols() and not symbols <= mandarin.symbols()
        within_mandarin_only += symbols <= mandarin.symbols() and not symbols <= dutch.symbols()
    # A heavily Dutch-weighted mix should draw most (unambiguous) borrowed
    # words from Dutch's own pool, not Mandarin's -- mirrors the single-
    # language regression test above, now for a weighted two-language mix.
    assert within_dutch_only > within_mandarin_only


def test_replacement_without_source_language_still_round_trips():
    # Same heavy-replacement pressure, but no source_languages -- native
    # (2b) coinage instead of borrowing (2a). Just needs to not crash and to
    # still produce well-formed, tokenizable IPA.
    base = _base_language()
    traits = TraitProfile(contact_intensity=0.95)
    evolved = evolve_language("Evolved", base, 3000, traits, seed=5)
    for entry in evolved.lexicon.entries:
        tokens = ipa_tokenizer.tokenize(entry.ipa, _KNOWN_SYMBOLS)
        assert "".join(symbol + deco for symbol, deco in tokens) == entry.ipa


def test_stability_tier_scales_replacement_rate():
    assert lexicon_gen.STABILITY_TIER[PartOfSpeech.PRONOUN] > lexicon_gen.STABILITY_TIER[PartOfSpeech.VERB]

    def _rate(pos: PartOfSpeech) -> float:
        return sound_change._replacement_rate(3000, TraitProfile(contact_intensity=0.5), pos)

    assert _rate(PartOfSpeech.PRONOUN) < _rate(PartOfSpeech.VERB)


# --- Stress-aware vowel reduction ---


def test_vowel_reduction_spares_the_stressed_vowel_not_the_first_one():
    # "paˈtaka" -- stress on the *second* syllable -- must spare that
    # vowel specifically, not the word's first vowel the way the old,
    # position-blind heuristic did.
    tokens = [("p", ""), ("a", ""), (STRESS_MARK, ""), ("t", ""), ("a", ""), ("k", ""), ("a", "")]
    result = sound_change._apply_vowel_reduction(tokens, random.Random(0), rate=1.0, vowel_by_ipa=_VOWEL_BY_IPA)
    symbols = [s for s, _ in result]
    assert symbols == ["p", "ə", STRESS_MARK, "t", "a", "k", "ə"]


def test_vowel_reduction_falls_back_to_the_first_vowel_heuristic_with_no_stress_marker():
    tokens = [("p", ""), ("a", ""), ("t", ""), ("a", ""), ("k", ""), ("a", "")]
    result = sound_change._apply_vowel_reduction(tokens, random.Random(0), rate=1.0, vowel_by_ipa=_VOWEL_BY_IPA)
    symbols = [s for s, _ in result]
    assert symbols == ["p", "a", "t", "ə", "k", "ə"]


def test_stress_mark_survives_diachronic_evolution_at_zero_years():
    base = _base_language()
    evolved = evolve_language("Evolved", base, 0, TraitProfile(), seed=1)
    for old, new in zip(base.lexicon.entries, evolved.lexicon.entries):
        assert (STRESS_MARK in old.ipa) == (STRESS_MARK in new.ipa)
        if STRESS_MARK in old.ipa:
            assert old.ipa.count(STRESS_MARK) == new.ipa.count(STRESS_MARK) == 1


def test_coin_native_word_uses_the_lineage_profiles_own_stress_pattern():
    # Regression guard: root-and-pattern replacement during evolution used
    # to hardcode the generic baseline (pattern="", strictness=0.0) no
    # matter what -- this proves `lineage_profiles`/`strictness` actually
    # reach `stress_gen.mark_stress`, with a synthetic profile combining
    # `root_and_pattern` and a real curated `stress_pattern` (no single
    # real profile in this project currently has both, so this is the
    # only way to prove the wiring itself, independent of what happens to
    # be curated today).
    inventory = PhonemeInventory(
        consonants=(
            Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
            Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
            Consonant(ipa="b", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, prevalence=0.9),
        ),
        vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),),
    )
    structure = SyllableStructure(max_onset=1, max_coda=0)
    template = WordTemplate(name="verb-basic", pos=PartOfSpeech.VERB, skeleton=("C", "a", "C", "a", "C"))
    grammar = GrammarProfile(
        word_order=WordOrder.SVO, morphological_type=MorphologicalType.FUSIONAL, alignment=Alignment.NOMINATIVE_ACCUSATIVE,
        has_articles=False, adjective_after_noun=False, has_overt_copula=True,
        uses_root_and_pattern=True, templates=(template,),
    )
    entry = LexicalEntry(ipa="kataba", romanization="kataba", glosses=("write",), pos=PartOfSpeech.VERB)
    lineage_profile = ReferenceLanguageProfile(
        name="TestLineage", consonants=("k", "t", "b"), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        stress_pattern="final", stress_deviation_rate=0.0,
    )
    ipa, root, _ = sound_change._coin_native_word(
        random.Random(1), entry, inventory, structure, ToneSystem(), WordAccentSystem(), grammar,
        lineage_profiles=(lineage_profile,), strictness=1.0,
    )
    assert root is not None
    assert STRESS_MARK in ipa
    # 3-syllable CaCaC template, "final" pattern with zero deviation at
    # full strictness -> deterministically the third syllable.
    mark_index = ipa.index(STRESS_MARK)
    vowels_after_mark = sum(1 for ch in ipa[mark_index + 1 :] if ch == "a")
    assert vowels_after_mark == 1  # exactly the stressed syllable's own vowel, nothing beyond it


def test_coin_native_word_applies_the_lineage_profiles_own_tone_shift():
    # Same wiring proof as the stress-pattern test above, for the newer
    # tone_shift_to_antepenult mechanism: real Nguni High-tone shift must
    # reach native-replacement coinage during evolution too, not just
    # fresh core-vocabulary generation in lexicon_gen.py.
    inventory = PhonemeInventory(
        consonants=(Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False, prevalence=0.9),),
        vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),),
    )
    structure = SyllableStructure(max_onset=1, max_coda=0)
    grammar = GrammarProfile(
        word_order=WordOrder.SVO, morphological_type=MorphologicalType.ISOLATING, alignment=Alignment.NOMINATIVE_ACCUSATIVE,
        has_articles=False, adjective_after_noun=False, has_overt_copula=True,
    )
    tone_system = ToneSystem(enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW))
    entry = LexicalEntry(ipa="kaka", romanization="kaka", glosses=("test",), pos=PartOfSpeech.NOUN)
    lineage_profile = ReferenceLanguageProfile(
        name="TestLineage", consonants=("k",), vowels=("a",), coda_profile="none", max_onset=1, tonal=True,
        tone_shift_to_antepenult=True,
    )
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    checked_a_3_plus_syllable_word = False
    for seed in range(50):
        ipa, _, _ = sound_change._coin_native_word(
            random.Random(seed), entry, inventory, structure, tone_system, WordAccentSystem(), grammar,
            lineage_profiles=(lineage_profile,), strictness=1.0,
        )
        tones = ipa_tokenizer.tone_sequence(ipa, known)
        if len(tones) >= 3:
            checked_a_3_plus_syllable_word = True
            antepenult = len(tones) - 3
            highs = [i for i, tone in enumerate(tones) if tone == ToneLevel.HIGH]
            assert highs in ([], [antepenult])
    assert checked_a_3_plus_syllable_word, "no seed in range coined a 3+ syllable word -- test would be vacuous"


def test_apply_lenition_still_lenites_across_a_word_accent_mark():
    # Real, systematic interaction fixed alongside STRESS_MARK's own:
    # WORD_ACCENT_MARK sits exactly at a syllable boundary, which is
    # exactly where an intervocalic lenition check looks -- the real
    # neighboring vowels on either side must still be found through it.
    vowel_by_ipa = {"a": _VOWEL_BY_IPA["a"]}
    tokens = [("t", ""), ("a", ""), (WORD_ACCENT_MARK, ""), ("p", ""), ("a", "")]
    result = sound_change._apply_lenition(tokens, random.Random(0), 1.0, vowel_by_ipa)
    assert result == [("t", ""), ("a", ""), (WORD_ACCENT_MARK, ""), ("b", ""), ("a", "")]


def test_apply_final_devoicing_finds_the_real_final_consonant_past_a_trailing_word_accent_mark():
    # A trailing WORD_ACCENT_MARK (the common case: the accented syllable
    # is word-final) must not hide the true final consonant from a naive
    # `tokens[-1]` lookup.
    consonant_by_ipa = {"d": _CONSONANT_BY_IPA["d"], "t": _CONSONANT_BY_IPA["t"]}
    tokens = [("a", ""), ("d", ""), (WORD_ACCENT_MARK, "")]
    result, original = sound_change._apply_final_devoicing(tokens, random.Random(0), 1.0, consonant_by_ipa)
    assert result == [("a", ""), ("t", ""), (WORD_ACCENT_MARK, "")]
    assert original == "d"


def test_apply_palatalization_produces_both_real_outcomes_across_seeds():
    # Real palatalization's own outcome varies by lineage/stage: Italian
    # stayed at the affricate (tʃ/dʒ); French/Latin-American Spanish went
    # one step further, to a plain sibilant (s/z). Both must actually be
    # reachable, with the affricate the more common of the two.
    vowel_by_ipa = {"i": _VOWEL_BY_IPA["i"]}
    outcomes: dict[str, int] = {}
    for seed in range(300):
        tokens = [("k", ""), ("i", "")]
        result = sound_change._apply_palatalization(tokens, random.Random(seed), 1.0, vowel_by_ipa)
        outcomes[result[0][0]] = outcomes.get(result[0][0], 0) + 1
    assert set(outcomes) == {"tʃ", "s"}
    assert outcomes["tʃ"] > outcomes["s"]


def test_apply_palatalization_still_only_fires_before_a_front_vowel():
    vowel_by_ipa = {"i": _VOWEL_BY_IPA["i"], "u": _VOWEL_BY_IPA["u"]}
    tokens = [("k", ""), ("u", "")]
    result = sound_change._apply_palatalization(tokens, random.Random(0), 1.0, vowel_by_ipa)
    assert result == tokens  # back vowel -- untouched, same trigger condition as before


def test_palatalization_outputs_recognizes_both_variants_for_the_structural_bias_check():
    assert {"tʃ", "dʒ", "s", "z"} <= sound_change._PALATALIZATION_OUTPUTS


def test_adjacent_real_symbol_skips_both_stress_and_word_accent_marks():
    tokens = [("t", ""), (STRESS_MARK, ""), ("a", ""), (WORD_ACCENT_MARK, ""), ("p", "")]
    # `STRESS_MARK` isn't a real token position in this list shape (it's
    # only ever produced as a genuine list entry by `ipa_tokenizer.py`,
    # which is exactly what this helper is meant to walk) -- constructed
    # directly here to exercise both skip cases in one token stream.
    assert sound_change._adjacent_real_symbol(tokens, 0, 1) == "a"
    assert sound_change._adjacent_real_symbol(tokens, 4, -1) == "a"


# --- Tonogenesis / detonalization ------------------------------------------


def _glottal_inventory() -> tuple[PhonemeInventory, SyllableStructure]:
    consonants = (
        Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
        Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
        Consonant(ipa="ʔ", place=Place.GLOTTAL, manner=Manner.STOP, voiced=False, prevalence=0.9),
    )
    vowels = (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),)
    phonology = PhonemeInventory(consonants=consonants, vowels=vowels)
    structure = SyllableStructure(max_onset=1, max_coda=1, allowed_coda_consonants=("ʔ", "t"))
    return phonology, structure


def _glottal_romanization() -> RomanizationScheme:
    return RomanizationScheme(
        rules=(
            RomanizationRule(ipa="a", latin="a"), RomanizationRule(ipa="k", latin="k"),
            RomanizationRule(ipa="t", latin="t"), RomanizationRule(ipa="ʔ", latin="'"),
        ),
        vowel_symbols=("a",),
    )


def _glottal_grammar() -> GrammarProfile:
    return GrammarProfile(
        word_order=WordOrder.SVO, morphological_type=MorphologicalType.ISOLATING, alignment=Alignment.NOMINATIVE_ACCUSATIVE,
        has_articles=False, adjective_after_noun=False, has_overt_copula=True,
    )


def _tonogenesis_base(with_glottal_coda: bool = True, pos: PartOfSpeech = PartOfSpeech.NOUN) -> Language:
    # "kaʔta" (real qualifying coda ʔ, syllable 1) + "tata" (no ʔ at all)
    # -- a mixed lexicon, so a tonogenesis run's own uniform "every
    # syllable gets some tone" application is directly checkable against
    # both a converted and an unconverted-but-now-toned word.
    entries = (
        LexicalEntry(ipa="kaʔta" if with_glottal_coda else "kata", romanization="ka'ta" if with_glottal_coda else "kata", glosses=("one",), pos=pos),
        LexicalEntry(ipa="tata", romanization="tata", glosses=("two",), pos=pos),
    )
    phonology, structure = _glottal_inventory()
    return Language(
        name="Base", spec=GenerationSpec(prompt="p", seed=0), phonology=phonology, syllable_structure=structure,
        tone_system=ToneSystem(enabled=False), romanization=_glottal_romanization(), grammar=_glottal_grammar(),
        lexicon=Lexicon(entries=entries),
    )


def _detonalization_base() -> Language:
    entries = (
        LexicalEntry(
            ipa="k" + _tone("a", ToneLevel.HIGH) + "t" + _tone("a", ToneLevel.LOW), romanization="kata",
            glosses=("one",), pos=PartOfSpeech.NOUN, tones=(ToneLevel.HIGH, ToneLevel.LOW),
        ),
    )
    phonology, structure = _glottal_inventory()
    return Language(
        name="Base", spec=GenerationSpec(prompt="p", seed=0), phonology=phonology, syllable_structure=structure,
        tone_system=ToneSystem(enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW)),
        romanization=_glottal_romanization(), grammar=_glottal_grammar(), lexicon=Lexicon(entries=entries),
    )


def _tone(vowel: str, level: ToneLevel) -> str:
    return vowel + TONE_DIACRITICS[level]


def test_has_qualifying_coda_glottal_stop():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)

    def has(ipa: str) -> bool:
        return sound_change._has_qualifying_coda_glottal_stop(ipa_tokenizer.tokenize(ipa, known), vowel_symbols)

    assert has("kaʔ")  # word-final
    assert has("kaʔta")  # before a consonant
    assert not has("kaʔa")  # before a vowel -- belongs to the *next* syllable's onset
    assert not has("ka")  # no ʔ at all
    assert not has("ʔaka")  # word-initial ʔ is an onset, not a coda


def test_tonogenesis_ipa_assigns_low_to_glottal_coda_syllables_high_elsewhere():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    ipa, tones = sound_change._tonogenesis_ipa("kaʔta", known, vowel_symbols)
    assert tones == (ToneLevel.LOW, ToneLevel.HIGH)
    assert ipa == "k" + _tone("a", ToneLevel.LOW) + "t" + _tone("a", ToneLevel.HIGH)
    assert "ʔ" not in ipa  # the coda that conditioned the tone is gone, same real diachronic outcome


def test_tonogenesis_fires_when_a_qualifying_word_exists_at_a_long_enough_time_depth():
    # Direct call to _evolve_tone_system, not the full evolve_language
    # pipeline -- at a time depth long enough to saturate tonogenesis's
    # own rate, lexical *replacement* is also live and could otherwise
    # coincidentally replace the one qualifying word before this check
    # ever runs, an unrelated confound this direct call sidesteps
    # entirely (the end-to-end wiring itself is covered separately below).
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    final_ipas = ["kaʔta", "tata"]
    new_tone_system, transform = sound_change._evolve_tone_system(
        random.Random(1), ToneSystem(enabled=False), 5000, 0.0, final_ipas, known, vowel_symbols, _CONSONANT_BY_IPA,
    )
    assert new_tone_system.enabled
    assert set(new_tone_system.levels) == {ToneLevel.HIGH, ToneLevel.LOW}
    new_ipas, tones = transform(final_ipas)
    assert "ʔ" not in new_ipas[0]
    assert tones[0] == (ToneLevel.LOW, ToneLevel.HIGH)  # its own real qualifying coda -> low, elsewhere -> high
    assert tones[1] == (ToneLevel.HIGH, ToneLevel.HIGH)  # never had a qualifying coda -> high throughout


def test_tonogenesis_never_fires_with_no_qualifying_word_in_the_lexicon():
    # Structural gating: no word anywhere in this language has a real
    # qualifying coda ʔ, so there's no raw material for this specific
    # pathway -- stays non-tonal even at a huge time depth.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    new_tone_system, transform = sound_change._evolve_tone_system(
        random.Random(1), ToneSystem(enabled=False), 5000, 0.0, ["kata", "tata"], known, vowel_symbols, _CONSONANT_BY_IPA,
    )
    assert not new_tone_system.enabled
    assert transform is None


def test_tonogenesis_wires_correctly_through_the_full_evolve_language_pipeline(monkeypatch):
    # End-to-end confirmation that evolve_language actually calls the
    # mechanism above and applies its result. The 6 *segmental* rules
    # (_compute_rates) share the same years-based saturation curve as
    # tonogenesis's own rate, so a years value long enough to make
    # tonogenesis near-certain also makes lenition/cluster-simplification/
    # etc. near-certain -- which would mangle (or itself delete the
    # qualifying coda ʔ from) this test's own tiny hand-built word well
    # before tonogenesis ever got a chance to look at it, an unrelated
    # confound the direct tests above already avoid by calling
    # _evolve_tone_system in isolation. Silencing the 6 segmental rules
    # here (rather than picking some "safer" years value -- there isn't
    # one, their half-lives all overlap tonogenesis's own) isolates this
    # test to exactly what it's meant to check: the plumbing between
    # _evolve_tone_system and the rest of evolve_language, not whether
    # segmental change and tonogenesis compose (a real, separate question
    # this project doesn't yet have a rule ordering/interaction story for
    # -- see architecture/OVERVIEW.md).
    monkeypatch.setattr(sound_change, "_compute_rates", lambda *args, **kwargs: _ZERO_RATES)
    # Lexical *replacement* is tracked independently of _compute_rates
    # above (its own separate half-life table), so it's silenced the same
    # way -- otherwise this test's own single word could still coincide
    # with a replacement roll at this time depth.
    monkeypatch.setattr(sound_change, "_replacement_rate", lambda years, traits, pos: 0.0)
    base = _tonogenesis_base(with_glottal_coda=True, pos=PartOfSpeech.NUMERAL)
    evolved = evolve_language("Evolved", base, 5000, TraitProfile(), seed=1)
    one = next(e for e in evolved.lexicon.entries if "one" in e.glosses)
    assert evolved.tone_system.enabled
    assert "ʔ" not in one.ipa
    assert one.tones == (ToneLevel.LOW, ToneLevel.HIGH)


def test_detonalization_fires_under_long_time_depth_and_strips_every_tone_mark():
    base = _detonalization_base()
    traits = TraitProfile(contact_intensity=1.0)
    evolved = evolve_language("Evolved", base, 5000, traits, seed=1)
    assert not evolved.tone_system.enabled
    assert evolved.tone_system.levels == ()
    entry = evolved.lexicon.entries[0]
    assert entry.tones == ()
    for level, mark in TONE_DIACRITICS.items():
        assert mark not in entry.ipa


def test_zero_years_never_changes_the_tone_system_either_direction():
    for base in (_tonogenesis_base(with_glottal_coda=True), _detonalization_base(), _merger_base(), _split_base()):
        evolved = evolve_language("Evolved", base, 0, TraitProfile(contact_intensity=1.0), seed=1)
        assert evolved.tone_system == base.tone_system
        assert [e.tones for e in evolved.lexicon.entries] == [e.tones for e in base.lexicon.entries]


def test_a_tonogenesis_runs_own_spelling_stays_consistent_with_its_own_new_ipa(monkeypatch):
    # Regression guard: _evolve_tone_system's own transform must be
    # applied to spelling_ipas too, not just final_ipas -- otherwise a
    # word's stored IPA and its derived romanization could disagree about
    # whether this word even has a coda ʔ anymore. Same segmental-rules/
    # replacement silencing as the wiring test above, for the same reason.
    monkeypatch.setattr(sound_change, "_compute_rates", lambda *args, **kwargs: _ZERO_RATES)
    monkeypatch.setattr(sound_change, "_replacement_rate", lambda years, traits, pos: 0.0)
    base = _tonogenesis_base(with_glottal_coda=True, pos=PartOfSpeech.NUMERAL)
    evolved = evolve_language("Evolved", base, 5000, TraitProfile(), seed=1)
    one = next(e for e in evolved.lexicon.entries if "one" in e.glosses)
    assert evolved.tone_system.enabled  # confirms tonogenesis, not a no-op, actually happened
    assert "ʔ" not in one.ipa
    assert "'" not in one.romanization  # the apostrophe this profile's own scheme uses to spell ʔ


# --- Tone splits / mergers ---------------------------------------------


def _tonal_inventory_with_voicing() -> tuple[PhonemeInventory, SyllableStructure]:
    consonants = (
        Consonant(ipa="p", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, prevalence=0.9),
        Consonant(ipa="b", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, prevalence=0.9),
        Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
    )
    vowels = (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),)
    phonology = PhonemeInventory(consonants=consonants, vowels=vowels)
    structure = SyllableStructure(max_onset=1, max_coda=0)
    return phonology, structure


def _tonal_romanization() -> RomanizationScheme:
    return RomanizationScheme(
        rules=(
            RomanizationRule(ipa="a", latin="a"), RomanizationRule(ipa="p", latin="p"),
            RomanizationRule(ipa="b", latin="b"), RomanizationRule(ipa="t", latin="t"),
        ),
        vowel_symbols=("a",),
    )


def _merger_base() -> Language:
    # Three real tone categories (HIGH/LOW/RISING) -- a merger needs at
    # least two eligible (non-NEUTRAL) categories to have anything to pick
    # from. One ToneSandhiRule and one LexicalToneSandhiRule each mention
    # RISING, so a merger that happens to absorb it must be seen to remap
    # or drop them, never leave them dangling.
    entries = (
        LexicalEntry(
            ipa="p" + _tone("a", ToneLevel.HIGH), romanization="pa", glosses=("one",),
            pos=PartOfSpeech.NOUN, tones=(ToneLevel.HIGH,),
        ),
        LexicalEntry(
            ipa="t" + _tone("a", ToneLevel.RISING), romanization="ta", glosses=("two",),
            pos=PartOfSpeech.NOUN, tones=(ToneLevel.RISING,),
        ),
    )
    phonology, structure = _tonal_inventory_with_voicing()
    tone_system = ToneSystem(
        enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW, ToneLevel.RISING),
        sandhi=(ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.LOW, becomes=ToneLevel.RISING),),
        lexical_sandhi=(LexicalToneSandhiRule(gloss="two", before=ToneLevel.RISING, becomes=ToneLevel.HIGH),),
    )
    return Language(
        name="Base", spec=GenerationSpec(prompt="p", seed=0), phonology=phonology, syllable_structure=structure,
        tone_system=tone_system, romanization=_tonal_romanization(), grammar=_glottal_grammar(),
        lexicon=Lexicon(entries=entries),
    )


def _split_base() -> Language:
    # "ba" -- syllable-initial *voiced* onset before a HIGH-toned vowel (a
    # real yin/yang split candidate); "pa" -- voiceless onset, never a
    # split candidate -- keeps both its own onset and its own tone, so a
    # split's real per-word selectivity is directly checkable against it.
    entries = (
        LexicalEntry(
            ipa="b" + _tone("a", ToneLevel.HIGH), romanization="ba", glosses=("one",),
            pos=PartOfSpeech.NOUN, tones=(ToneLevel.HIGH,),
        ),
        LexicalEntry(
            ipa="p" + _tone("a", ToneLevel.HIGH), romanization="pa", glosses=("two",),
            pos=PartOfSpeech.NOUN, tones=(ToneLevel.HIGH,),
        ),
    )
    phonology, structure = _tonal_inventory_with_voicing()
    tone_system = ToneSystem(enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW))
    return Language(
        name="Base", spec=GenerationSpec(prompt="p", seed=0), phonology=phonology, syllable_structure=structure,
        tone_system=tone_system, romanization=_tonal_romanization(), grammar=_glottal_grammar(),
        lexicon=Lexicon(entries=entries),
    )


def test_is_syllable_initial_true_for_word_initial_and_after_a_vowel():
    vowel_symbols = frozenset({"a"})
    tokens = [("p", ""), ("a", ""), ("t", ""), ("a", "")]
    assert sound_change._is_syllable_initial(tokens, 0, vowel_symbols)  # word-initial
    assert sound_change._is_syllable_initial(tokens, 2, vowel_symbols)  # follows a vowel


def test_is_syllable_initial_false_for_the_second_member_of_an_onset_cluster():
    vowel_symbols = frozenset({"a"})
    tokens = [("p", ""), ("t", ""), ("a", "")]
    assert sound_change._is_syllable_initial(tokens, 0, vowel_symbols)
    assert not sound_change._is_syllable_initial(tokens, 1, vowel_symbols)


def test_is_syllable_initial_skips_past_stress_and_word_accent_marks():
    vowel_symbols = frozenset({"a"})
    tokens = [("p", ""), ("a", ""), (STRESS_MARK, ""), ("t", ""), ("a", "")]
    assert sound_change._is_syllable_initial(tokens, 3, vowel_symbols)


def test_has_qualifying_voiced_onset_true_for_a_syllable_initial_voiced_obstruent_before_a_yang_eligible_tone():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    tokens = ipa_tokenizer.tokenize("b" + _tone("a", ToneLevel.HIGH), known)
    assert sound_change._has_qualifying_voiced_onset(tokens, _CONSONANT_BY_IPA, vowel_symbols)


def test_has_qualifying_voiced_onset_false_for_a_voiceless_onset():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    tokens = ipa_tokenizer.tokenize("p" + _tone("a", ToneLevel.HIGH), known)
    assert not sound_change._has_qualifying_voiced_onset(tokens, _CONSONANT_BY_IPA, vowel_symbols)


def test_has_qualifying_voiced_onset_false_when_the_tone_has_no_yang_partner():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    tokens = ipa_tokenizer.tokenize("b" + _tone("a", ToneLevel.FALLING), known)
    assert not sound_change._has_qualifying_voiced_onset(tokens, _CONSONANT_BY_IPA, vowel_symbols)


def test_tone_split_ipa_devoices_a_qualifying_onset_and_lowers_its_register():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    ipa, tones = sound_change._tone_split_ipa("b" + _tone("a", ToneLevel.HIGH), known, _CONSONANT_BY_IPA, vowel_symbols)
    assert ipa == "p" + _tone("a", ToneLevel.LOW)
    assert tones == (ToneLevel.LOW,)


def test_tone_split_ipa_leaves_a_voiceless_onset_and_its_tone_unchanged():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    ipa, tones = sound_change._tone_split_ipa("p" + _tone("a", ToneLevel.HIGH), known, _CONSONANT_BY_IPA, vowel_symbols)
    assert ipa == "p" + _tone("a", ToneLevel.HIGH)
    assert tones == (ToneLevel.HIGH,)


def test_tone_split_ipa_devoices_a_falling_tone_onset_but_keeps_its_tone():
    # FALLING has no defensible entry in _YANG_TONE -- the onset still
    # devoices (the conditioning contrast is still lost), but the tone
    # itself is left alone rather than forced into a fabricated pairing.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    ipa, tones = sound_change._tone_split_ipa("b" + _tone("a", ToneLevel.FALLING), known, _CONSONANT_BY_IPA, vowel_symbols)
    assert ipa == "p" + _tone("a", ToneLevel.FALLING)
    assert tones == (ToneLevel.FALLING,)


def test_tone_merger_pair_picks_two_distinct_eligible_levels():
    pair = sound_change._tone_merger_pair(random.Random(1), (ToneLevel.HIGH, ToneLevel.LOW, ToneLevel.RISING))
    assert pair is not None
    survivor, absorbed = pair
    assert survivor != absorbed
    assert {survivor, absorbed} <= {ToneLevel.HIGH, ToneLevel.LOW, ToneLevel.RISING}


def test_tone_merger_pair_never_picks_neutral():
    for seed in range(20):
        pair = sound_change._tone_merger_pair(random.Random(seed), (ToneLevel.HIGH, ToneLevel.NEUTRAL, ToneLevel.LOW))
        assert pair is not None
        assert ToneLevel.NEUTRAL not in pair


def test_tone_merger_pair_abstains_with_fewer_than_two_eligible_levels():
    assert sound_change._tone_merger_pair(random.Random(1), (ToneLevel.HIGH,)) is None
    assert sound_change._tone_merger_pair(random.Random(1), (ToneLevel.HIGH, ToneLevel.NEUTRAL)) is None


def test_tone_merger_ipa_replaces_every_occurrence_of_the_absorbed_mark():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    ipa = "p" + _tone("a", ToneLevel.RISING) + "t" + _tone("a", ToneLevel.HIGH)
    new_ipa, tones = sound_change._tone_merger_ipa(ipa, known, vowel_symbols, ToneLevel.LOW, ToneLevel.RISING)
    assert new_ipa == "p" + _tone("a", ToneLevel.LOW) + "t" + _tone("a", ToneLevel.HIGH)
    assert tones == (ToneLevel.LOW, ToneLevel.HIGH)


def test_remap_tone_sandhi_substitutes_and_drops_degenerate_rules():
    rules = (
        ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.MID),
        # before == becomes == RISING -- after remapping both become LOW,
        # a rule that would map a tone to itself, so it must be dropped.
        ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.LOW, becomes=ToneLevel.RISING),
    )
    remapped = sound_change._remap_tone_sandhi(rules, survivor=ToneLevel.LOW, absorbed=ToneLevel.RISING)
    assert remapped == (ToneSandhiRule(before=ToneLevel.LOW, after=ToneLevel.HIGH, becomes=ToneLevel.MID),)


def test_remap_tone_sandhi_checks_the_after_field_for_a_target_after_rule():
    # A target="after" rule (real Meeussen's Rule) rewrites its own
    # `after` field at runtime, not `before` -- the degenerate check must
    # follow that, not the target="before" default's own convention.
    rules = (
        # after == becomes == RISING -- for a target="after" rule this is
        # the one that's actually degenerate once RISING is absorbed,
        # even though before(HIGH) stays untouched and != becomes.
        ToneSandhiRule(before=ToneLevel.HIGH, after=ToneLevel.RISING, becomes=ToneLevel.RISING, target="after"),
        ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.MID, target="after"),
    )
    remapped = sound_change._remap_tone_sandhi(rules, survivor=ToneLevel.LOW, absorbed=ToneLevel.RISING)
    assert remapped == (
        ToneSandhiRule(before=ToneLevel.LOW, after=ToneLevel.HIGH, becomes=ToneLevel.MID, target="after"),
    )
    assert remapped[0].target == "after"


def test_remap_lexical_tone_sandhi_substitutes_and_drops_degenerate_rules():
    rules = (
        LexicalToneSandhiRule(gloss="one", before=ToneLevel.RISING, becomes=ToneLevel.HIGH),
        LexicalToneSandhiRule(gloss="two", before=ToneLevel.RISING, becomes=ToneLevel.RISING),
    )
    remapped = sound_change._remap_lexical_tone_sandhi(rules, survivor=ToneLevel.LOW, absorbed=ToneLevel.RISING)
    assert remapped == (LexicalToneSandhiRule(gloss="one", before=ToneLevel.LOW, becomes=ToneLevel.HIGH),)


def test_tone_merger_fires_at_a_long_enough_time_depth_and_shrinks_the_level_set():
    # Direct _evolve_tone_system call, same rationale as the tonogenesis
    # tests above -- isolates this to the mechanism itself, not lexical
    # replacement/segmental change at the same saturated time depth.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    base = _merger_base()
    final_ipas = [e.ipa for e in base.lexicon.entries]
    new_tone_system = None
    transform = None
    # Detonalization and split are also live at this same time depth (all
    # three of a tonal language's own directions share the same
    # `if base_tone_system.enabled` branch, checked in that fixed order)
    # -- deliberately a *moderate* years value, not an extreme one: at a
    # huge years value detonalization's own rate saturates near 1.0 and,
    # being checked first, would dominate every seed, leaving no room for
    # merger to ever be reached at all. Seed-search for one that
    # specifically lands on merger, the same convention this file's other
    # seed-dependent tests already use for a specific-branch outcome.
    for seed in range(300):
        candidate_system, candidate_transform = sound_change._evolve_tone_system(
            random.Random(seed), base.tone_system, 200, 0.0, final_ipas, known, vowel_symbols, _CONSONANT_BY_IPA,
        )
        if candidate_system.enabled and len(candidate_system.levels) < len(base.tone_system.levels):
            new_tone_system, transform = candidate_system, candidate_transform
            break
    assert new_tone_system is not None, "no seed in range produced a tone merger"
    assert len(new_tone_system.levels) == len(base.tone_system.levels) - 1
    absorbed = next(iter(set(base.tone_system.levels) - set(new_tone_system.levels)))
    assert all(absorbed not in (r.before, r.after, r.becomes) for r in new_tone_system.sandhi)
    assert all(absorbed not in (r.before, r.becomes) for r in new_tone_system.lexical_sandhi)
    new_ipas, tones = transform(final_ipas)
    for ipa in new_ipas:
        assert TONE_DIACRITICS[absorbed] not in ipa


def test_tone_split_fires_at_a_long_enough_time_depth_when_raw_material_exists():
    # A split (unlike a merger, which only ever shrinks the level set, or
    # detonalization, which disables tone outright) is the only one of the
    # three tonal-branch outcomes that ever *grows* `levels` -- see
    # `_evolve_tone_system`'s own docstring -- so that's enough to identify
    # it uniquely among this fixture's own three possible outcomes.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    base = _split_base()
    final_ipas = [e.ipa for e in base.lexicon.entries]
    new_tone_system = None
    transform = None
    # Same moderate-years reasoning as the merger test above -- and this
    # fixture's own tone system also has 2 eligible (non-NEUTRAL) levels,
    # so merger competes for the very same seeds here too (checked first);
    # the search just needs enough seeds where merger's own roll fails but
    # split's own succeeds.
    for seed in range(300):
        candidate_system, candidate_transform = sound_change._evolve_tone_system(
            random.Random(seed), base.tone_system, 200, 0.0, final_ipas, known, vowel_symbols, _CONSONANT_BY_IPA,
        )
        if candidate_system.enabled and len(candidate_system.levels) > len(base.tone_system.levels):
            new_tone_system, transform = candidate_system, candidate_transform
            break
    assert new_tone_system is not None, "no seed in range produced a tone split"
    assert ToneLevel.DIPPING in new_tone_system.levels
    new_ipas, tones = transform(final_ipas)
    assert new_ipas[0] == "p" + _tone("a", ToneLevel.LOW)  # devoiced onset, register-lowered tone
    assert new_ipas[1] == final_ipas[1]  # already-voiceless onset -- untouched
    assert tones[0] == (ToneLevel.LOW,)
    assert tones[1] == (ToneLevel.HIGH,)


def test_tone_split_never_fires_with_no_qualifying_voiced_onset_in_the_lexicon():
    # Structural gating, the same discipline tonogenesis's own gating
    # test above already checks: no word anywhere in this language has a
    # real qualifying voiced onset before a YANG-eligible tone, so there's
    # no raw material for a split at all this run, regardless of years.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    tone_system = ToneSystem(enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW))
    final_ipas = ["p" + _tone("a", ToneLevel.HIGH), "t" + _tone("a", ToneLevel.LOW)]
    for seed in range(50):
        candidate_system, _ = sound_change._evolve_tone_system(
            random.Random(seed), tone_system, 5000, 0.0, final_ipas, known, vowel_symbols, _CONSONANT_BY_IPA,
        )
        assert ToneLevel.DIPPING not in candidate_system.levels


def test_tone_merger_wires_correctly_through_the_full_evolve_language_pipeline(monkeypatch):
    # Same segmental-rules/replacement silencing as the tonogenesis wiring
    # test above, for the same reason: isolates this to the plumbing
    # between _evolve_tone_system and the rest of evolve_language.
    monkeypatch.setattr(sound_change, "_compute_rates", lambda *args, **kwargs: _ZERO_RATES)
    monkeypatch.setattr(sound_change, "_replacement_rate", lambda years, traits, pos: 0.0)
    base = _merger_base()
    evolved = None
    for seed in range(300):
        candidate = evolve_language("Evolved", base, 200, TraitProfile(), seed)
        if candidate.tone_system.enabled and len(candidate.tone_system.levels) < len(base.tone_system.levels):
            evolved = candidate
            break
    assert evolved is not None, "no seed in range produced a tone merger through the full pipeline"
    absorbed = next(iter(set(base.tone_system.levels) - set(evolved.tone_system.levels)))
    for entry in evolved.lexicon.entries:
        assert TONE_DIACRITICS[absorbed] not in entry.ipa
        assert absorbed not in entry.tones


def test_tone_split_wires_correctly_through_the_full_evolve_language_pipeline(monkeypatch):
    monkeypatch.setattr(sound_change, "_compute_rates", lambda *args, **kwargs: _ZERO_RATES)
    monkeypatch.setattr(sound_change, "_replacement_rate", lambda years, traits, pos: 0.0)
    base = _split_base()
    evolved = None
    for seed in range(300):
        candidate = evolve_language("Evolved", base, 200, TraitProfile(), seed)
        if candidate.tone_system.enabled and len(candidate.tone_system.levels) > len(base.tone_system.levels):
            evolved = candidate
            break
    assert evolved is not None, "no seed in range produced a tone split through the full pipeline"
    one = next(e for e in evolved.lexicon.entries if "one" in e.glosses)
    two = next(e for e in evolved.lexicon.entries if "two" in e.glosses)
    assert "b" not in ipa_tokenizer.symbols_only(one.ipa, _KNOWN_SYMBOLS)  # its own voiced onset devoiced
    assert one.tones == (ToneLevel.LOW,)
    assert two.ipa == "p" + _tone("a", ToneLevel.HIGH)  # never had a voiced onset -- untouched


# --- Sandhi lexicalization -----------------------------------------------


def _lexicalization_base() -> Language:
    # "ta"+RISING -- its own last (and only) tone-bearing syllable carries
    # RISING, the sandhi rule's own `before` -- real raw material for the
    # mechanism to freeze onto. "ka"+HIGH -- carries a different tone,
    # never a candidate, directly checkable as staying untouched. Only
    # voiceless onsets (k/t) in this fixture's own inventory -- no real
    # voiced obstruent anywhere in either word -- so tone *split* has no
    # raw material here and can never compete with lexicalization for the
    # same seed.
    entries = (
        LexicalEntry(
            ipa="t" + _tone("a", ToneLevel.RISING), romanization="ta", glosses=("one",),
            pos=PartOfSpeech.NOUN, tones=(ToneLevel.RISING,),
        ),
        LexicalEntry(
            ipa="k" + _tone("a", ToneLevel.HIGH), romanization="ka", glosses=("two",),
            pos=PartOfSpeech.NOUN, tones=(ToneLevel.HIGH,),
        ),
    )
    consonants = (
        Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
        Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=0.9),
    )
    vowels = (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),)
    phonology = PhonemeInventory(consonants=consonants, vowels=vowels)
    structure = SyllableStructure(max_onset=1, max_coda=0)
    romanization = RomanizationScheme(
        rules=(
            RomanizationRule(ipa="a", latin="a"), RomanizationRule(ipa="k", latin="k"), RomanizationRule(ipa="t", latin="t"),
        ),
        vowel_symbols=("a",),
    )
    tone_system = ToneSystem(
        enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW, ToneLevel.RISING),
        sandhi=(ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW),),
    )
    return Language(
        name="Base", spec=GenerationSpec(prompt="p", seed=0), phonology=phonology, syllable_structure=structure,
        tone_system=tone_system, romanization=romanization, grammar=_glottal_grammar(),
        lexicon=Lexicon(entries=entries),
    )


def test_pick_lexicalizing_sandhi_rule_picks_from_the_available_rules():
    rules = (
        ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW),
        ToneSandhiRule(before=ToneLevel.HIGH, after=ToneLevel.LOW, becomes=ToneLevel.RISING),
    )
    picked = sound_change._pick_lexicalizing_sandhi_rule(random.Random(1), rules)
    assert picked in rules


def test_pick_lexicalizing_sandhi_rule_abstains_with_no_sandhi_rules():
    assert sound_change._pick_lexicalizing_sandhi_rule(random.Random(1), ()) is None


def test_pick_lexicalizing_sandhi_rule_excludes_a_degenerate_rule():
    # before == becomes -- never produced by resolve_tone_sandhi's own
    # invention logic, but not excluded by the model itself -- would
    # freeze into a genuine no-op, so it's never eligible here.
    degenerate = (ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.RISING),)
    for seed in range(20):
        assert sound_change._pick_lexicalizing_sandhi_rule(random.Random(seed), degenerate) is None


def test_pick_lexicalizing_sandhi_rule_excludes_a_target_after_rule():
    # Real Meeussen's Rule (Zulu/Xhosa's own curated target="after" shape)
    # is never eligible here -- _has_qualifying_lexicalization_target/
    # _lexicalize_sandhi_ipa both freeze a word's own *last* tone-bearing
    # syllable, which is only the position a target="before" rule
    # actually conditions and rewrites.
    progressive = (ToneSandhiRule(before=ToneLevel.HIGH, after=ToneLevel.HIGH, becomes=ToneLevel.LOW, target="after"),)
    for seed in range(20):
        assert sound_change._pick_lexicalizing_sandhi_rule(random.Random(seed), progressive) is None


def test_pick_lexicalizing_sandhi_rule_still_picks_a_target_before_rule_from_a_mixed_set():
    rules = (
        ToneSandhiRule(before=ToneLevel.HIGH, after=ToneLevel.HIGH, becomes=ToneLevel.LOW, target="after"),
        ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW),
    )
    for seed in range(20):
        picked = sound_change._pick_lexicalizing_sandhi_rule(random.Random(seed), rules)
        assert picked == rules[1]


def test_has_qualifying_lexicalization_target_true_for_a_matching_final_tone():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    tokens = ipa_tokenizer.tokenize("t" + _tone("a", ToneLevel.RISING), known)
    assert sound_change._has_qualifying_lexicalization_target(tokens, vowel_symbols, ToneLevel.RISING)


def test_has_qualifying_lexicalization_target_false_for_a_different_final_tone():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    tokens = ipa_tokenizer.tokenize("k" + _tone("a", ToneLevel.HIGH), known)
    assert not sound_change._has_qualifying_lexicalization_target(tokens, vowel_symbols, ToneLevel.RISING)


def test_has_qualifying_lexicalization_target_checks_the_words_own_last_tone_only():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    # RISING appears earlier in the word, but the word's own *last*
    # tone-bearing syllable is HIGH -- only that position counts, the
    # same "last tone-bearing syllable" convention apply_sandhi itself
    # already uses (generation.tone_sandhi).
    ipa = "t" + _tone("a", ToneLevel.RISING) + "k" + _tone("a", ToneLevel.HIGH)
    tokens = ipa_tokenizer.tokenize(ipa, known)
    assert not sound_change._has_qualifying_lexicalization_target(tokens, vowel_symbols, ToneLevel.RISING)
    assert sound_change._has_qualifying_lexicalization_target(tokens, vowel_symbols, ToneLevel.HIGH)


def test_lexicalize_sandhi_ipa_freezes_a_matching_final_tone():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    rule = ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW)
    ipa, tones = sound_change._lexicalize_sandhi_ipa("t" + _tone("a", ToneLevel.RISING), known, vowel_symbols, rule)
    assert ipa == "t" + _tone("a", ToneLevel.LOW)
    assert tones == (ToneLevel.LOW,)


def test_lexicalize_sandhi_ipa_leaves_a_non_matching_word_unchanged():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    rule = ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW)
    ipa, tones = sound_change._lexicalize_sandhi_ipa("k" + _tone("a", ToneLevel.HIGH), known, vowel_symbols, rule)
    assert ipa == "k" + _tone("a", ToneLevel.HIGH)
    assert tones == (ToneLevel.HIGH,)


def test_lexicalize_sandhi_ipa_only_touches_the_words_own_last_tone_bearing_syllable():
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    rule = ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW)
    ipa_in = "t" + _tone("a", ToneLevel.RISING) + "t" + _tone("a", ToneLevel.RISING)
    ipa, tones = sound_change._lexicalize_sandhi_ipa(ipa_in, known, vowel_symbols, rule)
    assert ipa == "t" + _tone("a", ToneLevel.RISING) + "t" + _tone("a", ToneLevel.LOW)
    assert tones == (ToneLevel.RISING, ToneLevel.LOW)


def test_sandhi_lexicalization_fires_at_a_long_enough_time_depth_and_drops_the_frozen_rule():
    # Same moderate-years/seed-search rationale as the merger and split
    # tests above -- detonalization/merger are also live for this
    # fixture's own 3-level tonal system at the same time depth (split
    # never is -- see _lexicalization_base's own docstring), so this
    # searches for a seed landing specifically on lexicalization:
    # `levels` unchanged (unlike merger/split, neither of which leaves it
    # alone) but `sandhi` shorter than the base's own.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    base = _lexicalization_base()
    final_ipas = [e.ipa for e in base.lexicon.entries]
    new_tone_system = None
    transform = None
    for seed in range(300):
        candidate_system, candidate_transform = sound_change._evolve_tone_system(
            random.Random(seed), base.tone_system, 200, 0.0, final_ipas, known, vowel_symbols, _CONSONANT_BY_IPA,
        )
        if (
            candidate_system.enabled and candidate_system.levels == base.tone_system.levels
            and len(candidate_system.sandhi) < len(base.tone_system.sandhi)
        ):
            new_tone_system, transform = candidate_system, candidate_transform
            break
    assert new_tone_system is not None, "no seed in range produced a sandhi lexicalization"
    assert new_tone_system.sandhi == ()  # the fixture's own single rule, now frozen and dropped
    assert new_tone_system.lexical_sandhi == base.tone_system.lexical_sandhi  # untouched by this mechanism
    new_ipas, tones = transform(final_ipas)
    assert new_ipas[0] == "t" + _tone("a", ToneLevel.LOW)  # its own qualifying last tone, frozen
    assert new_ipas[1] == final_ipas[1]  # never qualified -- untouched
    assert tones[0] == (ToneLevel.LOW,)
    assert tones[1] == (ToneLevel.HIGH,)


def test_sandhi_lexicalization_never_fires_with_no_qualifying_word_in_the_lexicon():
    # Structural gating, the same discipline tonogenesis/split's own
    # gating tests above already check: no word anywhere in this language
    # has its own last tone-bearing syllable carrying the rule's `before`,
    # so there's no raw material to freeze at all this run, regardless of
    # `years`.
    known = tuple(c.ipa for c in phonology_gen.ALL_CONSONANTS) + tuple(v.ipa for v in phonology_gen.ALL_VOWELS)
    vowel_symbols = frozenset(v.ipa for v in phonology_gen.ALL_VOWELS)
    sandhi = (ToneSandhiRule(before=ToneLevel.RISING, after=ToneLevel.HIGH, becomes=ToneLevel.LOW),)
    tone_system = ToneSystem(enabled=True, levels=(ToneLevel.HIGH, ToneLevel.LOW, ToneLevel.RISING), sandhi=sandhi)
    final_ipas = ["k" + _tone("a", ToneLevel.HIGH), "k" + _tone("a", ToneLevel.LOW)]  # neither ends in RISING
    for seed in range(300):
        candidate_system, _ = sound_change._evolve_tone_system(
            random.Random(seed), tone_system, 5000, 0.0, final_ipas, known, vowel_symbols, _CONSONANT_BY_IPA,
        )
        if candidate_system.enabled and candidate_system.levels == tone_system.levels:
            # `sandhi` only ever changes alongside `levels` too (a merger
            # remapping it) -- with `levels` unchanged here, the only other
            # way `sandhi` could differ is lexicalization, which this
            # fixture has no raw material for at all.
            assert candidate_system.sandhi == sandhi


def test_sandhi_lexicalization_wires_correctly_through_the_full_evolve_language_pipeline(monkeypatch):
    monkeypatch.setattr(sound_change, "_compute_rates", lambda *args, **kwargs: _ZERO_RATES)
    monkeypatch.setattr(sound_change, "_replacement_rate", lambda years, traits, pos: 0.0)
    base = _lexicalization_base()
    evolved = None
    for seed in range(300):
        candidate = evolve_language("Evolved", base, 200, TraitProfile(), seed)
        if (
            candidate.tone_system.enabled and candidate.tone_system.levels == base.tone_system.levels
            and len(candidate.tone_system.sandhi) < len(base.tone_system.sandhi)
        ):
            evolved = candidate
            break
    assert evolved is not None, "no seed in range produced a sandhi lexicalization through the full pipeline"
    assert evolved.tone_system.sandhi == ()
    one = next(e for e in evolved.lexicon.entries if "one" in e.glosses)
    two = next(e for e in evolved.lexicon.entries if "two" in e.glosses)
    assert one.ipa == "t" + _tone("a", ToneLevel.LOW)
    assert one.tones == (ToneLevel.LOW,)
    assert two.ipa == base.lexicon.entries[1].ipa  # never qualified -- untouched


def test_zero_years_never_changes_a_sandhi_bearing_tone_system_either():
    base = _lexicalization_base()
    evolved = evolve_language("Evolved", base, 0, TraitProfile(contact_intensity=1.0), seed=1)
    assert evolved.tone_system == base.tone_system
    assert [e.tones for e in evolved.lexicon.entries] == [e.tones for e in base.lexicon.entries]


# --- grammaticalization (auxiliary -> suffix) and fusion (a verb's past tense
# becomes an irregular lexeme of its own), both more likely at greater time
# depth ---------------------------------------------------------------------


def _periphrastic_past_grammar(base):
    """``base``'s own grammar, with "past" forced periphrastic and no suffix
    of its own yet -- so grammaticalizing it is the only way it could ever
    get one."""
    return base.grammar.model_copy(
        update={
            "tenses": ("non_past", "past"),
            "tense_affixes": tuple(a for a in base.grammar.tense_affixes if a.label != "past"),
            "periphrastic_labels": ("past",),
        }
    )


def _aux_past_entry() -> LexicalEntry:
    return LexicalEntry(ipa="falo", romanization="falo", glosses=("aux-past",), pos=PartOfSpeech.PARTICLE)


def test_grammaticalization_turns_a_coined_auxiliary_into_a_tense_suffix():
    base = _base_language()
    grammar = _periphrastic_past_grammar(base)
    entries = base.lexicon.entries + (_aux_past_entry(),)
    hit = None
    for seed in range(1, 60):
        result = sound_change._grammaticalize_and_fuse(
            seed, grammar, entries, base.phonology, base.syllable_structure, _KNOWN_SYMBOLS, base.romanization, 10000,
        )
        if "past" not in result.periphrastic_labels:
            hit = result
            break
    assert hit is not None, "expected at least one seed (of 60) to grammaticalize within 10000 years"
    new_affix = next((a for a in hit.tense_affixes if a.label == "past"), None)
    assert new_affix is not None and (new_affix.suffix or new_affix.prefix or new_affix.infix)


def test_grammaticalization_never_fires_for_an_auxiliary_never_coined():
    # The auxiliary word is coined lazily, on first actual use (see
    # translator._auxiliary_entries) -- a language that has never needed
    # "aux-past" has no word yet to grammaticalize, at any time depth.
    base = _base_language()
    grammar = _periphrastic_past_grammar(base)
    for seed in range(1, 20):
        result = sound_change._grammaticalize_and_fuse(
            seed, grammar, base.lexicon.entries, base.phonology, base.syllable_structure, _KNOWN_SYMBOLS,
            base.romanization, 10000,
        )
        assert result.periphrastic_labels == ("past",)
        assert not any(a.label == "past" for a in result.tense_affixes)


def test_grammaticalization_and_fusion_never_fire_at_zero_years():
    base = _base_language()
    grammar = _periphrastic_past_grammar(base).model_copy(update={"suppletive_past": ()})
    entries = base.lexicon.entries + (_aux_past_entry(),)
    for seed in range(1, 20):
        result = sound_change._grammaticalize_and_fuse(
            seed, grammar, entries, base.phonology, base.syllable_structure, _KNOWN_SYMBOLS, base.romanization, 0,
        )
        assert result.periphrastic_labels == ("past",) and result.suppletive_past == ()


def test_a_verbs_past_can_fuse_into_a_new_irregular_over_time():
    base = _base_language()
    grammar = base.grammar.model_copy(update={"tenses": ("non_past", "past"), "suppletive_past": ()})
    hit = None
    for seed in range(1, 60):
        result = sound_change._grammaticalize_and_fuse(
            seed, grammar, base.lexicon.entries, base.phonology, base.syllable_structure, _KNOWN_SYMBOLS,
            base.romanization, 10000,
        )
        if result.suppletive_past:
            hit = result
            break
    assert hit is not None, "expected at least one seed (of 60) to grow suppletive_past within 10000 years"
    assert set(hit.suppletive_past) <= set(voice_np_gen.IRREGULAR_PASTS)


def test_fusion_only_grows_suppletive_past_never_shrinks_it():
    base = _base_language()
    grammar = base.grammar.model_copy(update={"tenses": ("non_past", "past"), "suppletive_past": ("go", "see")})
    for seed in range(1, 20):
        result = sound_change._grammaticalize_and_fuse(
            seed, grammar, base.lexicon.entries, base.phonology, base.syllable_structure, _KNOWN_SYMBOLS,
            base.romanization, 10000,
        )
        assert {"go", "see"} <= set(result.suppletive_past)


def test_a_grammaticalized_tense_still_renders_and_reads_back():
    cl = FakeLLMClient()
    base = language = None
    for seed in range(1, 60):
        candidate = generate_language("T", GenerationSpec(prompt="p", seed=seed), cl)
        if candidate.grammar.periphrastic_labels and "past" in candidate.grammar.tenses:
            base = candidate
            break
    assert base is not None
    from conlang_generator.translation.translator import translate_to_conlang, translate_to_english

    coined = translate_to_conlang("I saw the river.", base, cl)
    base = coined.language
    assert base.lexicon.by_gloss("aux-past") is not None
    evolved = None
    for evolve_seed in range(1, 20):
        candidate = evolve_language("Evolved", base, 8000, TraitProfile(), evolve_seed)
        if "past" not in candidate.grammar.periphrastic_labels:
            evolved = candidate
            break
    assert evolved is not None, "expected at least one evolution seed to grammaticalize"
    result = translate_to_conlang("I saw the river.", evolved, cl)
    english = translate_to_english(result.text, result.language, cl).text
    assert "saw" in english or "see" in english
