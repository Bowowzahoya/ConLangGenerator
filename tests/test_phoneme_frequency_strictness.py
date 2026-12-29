"""``TraitProfile.phoneme_frequency_strictness`` (docs/ROADMAP.md section 1,
level 3, "individual sounds"): the companion to `phoneme_inventory_
strictness` -- not whether a symbol is *in* the inventory, but how closely
its own in-word sampling *frequency*, once included, tracks the matched
`source_languages`' own measured per-symbol frequency (separately for
onset/nucleus/coda). Feeds `phonology_gen._resolve_position_multipliers`
directly.

The multiplier shift itself is tested at the function level, against a real
matched profile (Korean) -- the aggregate in-word occurrence count a full
generation produces is a *net* effect of every tiered symbol's multiplier
moving at once (a "very_common" symbol's own relative share can still drop
if its tier-mates also move up together), so it is not a reliable per-symbol
assertion target; the function itself is the ground truth every one of those
generations is built from."""

import pytest

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.phonology_gen import _resolve_position_multipliers
from conlang_generator.generation.reference_languages import match_profiles_weighted
from conlang_generator.llm.fake_client import FakeLLMClient

_KOREAN = match_profiles_weighted(("Korean",))


def _generate(seed: int, language: str, *, phoneme_frequency_strictness: float = 0.0):
    traits = TraitProfile(
        source_languages=(language,),
        source_language_strictness=0.0,
        phoneme_frequency_strictness=phoneme_frequency_strictness,
    )
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits, vocabulary_size=40)
    return generate_language("Test", spec, FakeLLMClient())


def test_default_is_a_byte_identical_no_op():
    with_field = _generate(1, "Korean", phoneme_frequency_strictness=0.0)
    traits = TraitProfile(source_languages=("Korean",), source_language_strictness=0.0)
    spec = GenerationSpec(prompt="a test language", seed=1, traits=traits, vocabulary_size=40)
    without_field = generate_language("Test", spec, FakeLLMClient())
    assert with_field == without_field


def test_no_matched_profile_or_zero_strictness_is_a_no_op():
    assert _resolve_position_multipliers(("a", "t"), (), 1.0, "onset_frequency_tiers") == ()
    assert _resolve_position_multipliers(("a", "t"), _KOREAN, 0.0, "onset_frequency_tiers") == ()


def test_pulls_a_very_common_symbols_multiplier_toward_its_tier_weight():
    # Korean's own onset_frequency_tiers curate "k"/"t" as very_common
    # (tier weight 2.0) and "pʼ" as rare (tier weight 0.15).
    multipliers = dict(_resolve_position_multipliers(("k", "t", "pʼ"), _KOREAN, 1.0, "onset_frequency_tiers"))
    assert multipliers["k"] == multipliers["t"] == pytest.approx(2.0)
    assert multipliers["pʼ"] == pytest.approx(0.15)


def test_an_untiered_symbol_never_moves():
    # "ŋ" is excluded from onset entirely in Korean's own profile (see
    # restricted_onset_consonants/onset_frequency_tiers in korean.yaml) --
    # absent from every tier, so this dial has nothing to pull it toward,
    # same as a symbol with no matched profile at all.
    multipliers = dict(_resolve_position_multipliers(("ŋ",), _KOREAN, 1.0, "onset_frequency_tiers"))
    assert "ŋ" not in multipliers


def test_in_between_strictness_pulls_only_partway():
    loose = dict(_resolve_position_multipliers(("k",), _KOREAN, 0.25, "onset_frequency_tiers"))
    partial = dict(_resolve_position_multipliers(("k",), _KOREAN, 0.5, "onset_frequency_tiers"))
    strict = dict(_resolve_position_multipliers(("k",), _KOREAN, 1.0, "onset_frequency_tiers"))
    assert 1.0 < loose["k"] < partial["k"] < strict["k"]
    assert strict["k"] == pytest.approx(2.0)


def test_an_unchanged_inventory_still_lets_grammar_and_lexicon_differ():
    # Unlike phoneme_size_strictness/phoneme_inventory_strictness, this
    # dial never changes which symbols are in the inventory -- only how
    # often each already-included one is sampled -- so the inventory
    # itself is always identical regardless of this field's value. That is
    # *not* the same as "grammar/lexicon never change": lexicon coining
    # samples from the same shared `rng` the sampling-weight multipliers
    # themselves bias, so a full strictness pull can still shift which
    # words actually get built, the same content-dependency caveat
    # `test_phoneme_size_strictness.py` already establishes for its own,
    # more pervasive (inventory-membership) channel.
    loose = _generate(1, "Korean", phoneme_frequency_strictness=0.0)
    strict = _generate(1, "Korean", phoneme_frequency_strictness=1.0)
    assert loose.phonology.consonant_symbols() == strict.phonology.consonant_symbols()
    assert loose.phonology.vowel_symbols() == strict.phonology.vowel_symbols()
    assert [e.ipa for e in loose.lexicon.entries] != [e.ipa for e in strict.lexicon.entries]
