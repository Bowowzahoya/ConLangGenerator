"""``TraitProfile.phoneme_character_frequency_strictness`` (docs/ROADMAP.md
section 1, level 2, "group share" -- the token-level half): the companion to
`phoneme_character_inventory_strictness` -- not whether a marked feature
(ejective, aspirated, pharyngealized, geminate, palatalized, breathy, click
for consonants; long, diphthong, nasalized for vowels) is *in* the
inventory at all, but how closely the *share* of in-word sampling weight it
commands, once it's in, tracks the matched `source_languages`' own measured
share -- confidence-scaled down when too few tagged tiered symbols back the
measurement. Feeds `phonology_gen._apply_phoneme_character_frequency_
strictness` directly, layered on top of `_resolve_position_multipliers`'s
own level-3 result.

Same testing shape `test_phoneme_frequency_strictness.py` already
establishes for its own dial: the multiplier shift itself is tested at the
function level against a real matched profile (Korean), since a full
generation's aggregate in-word occurrence count is a *net* effect of every
tiered symbol's multiplier moving at once, not a reliable per-symbol
assertion target."""

import types

import pytest

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.phonology_gen import (
    ALL_CONSONANTS,
    _CONSONANT_MARKED_AXES,
    _apply_phoneme_character_frequency_strictness,
)
from conlang_generator.generation.reference_languages import match_profiles_weighted
from conlang_generator.llm.fake_client import FakeLLMClient

_KOREAN = match_profiles_weighted(("Korean",))
# korean.yaml's own onset_frequency_tiers: 20 total tiered onset symbols
# (roadmap section 9 added ɰ, rare tier), of which 4 (tʼ, tʃʼ, pʼ, kʼ) are
# ejective -- source_share 4/20 = 0.20, confidence min(1.0, 4/2) = 1.0 (full).
_LEGAL = ("k", "t", "pʼ", "kʼ")


def _generate(seed: int, language: str, *, phoneme_character_frequency_strictness: float = 0.0):
    traits = TraitProfile(
        source_languages=(language,),
        source_language_strictness=0.0,
        phoneme_character_frequency_strictness=phoneme_character_frequency_strictness,
    )
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits, vocabulary_size=40)
    return generate_language("Test", spec, FakeLLMClient())


def test_default_is_a_byte_identical_no_op():
    with_field = _generate(1, "Korean", phoneme_character_frequency_strictness=0.0)
    traits = TraitProfile(source_languages=("Korean",), source_language_strictness=0.0)
    spec = GenerationSpec(prompt="a test language", seed=1, traits=traits, vocabulary_size=40)
    without_field = generate_language("Test", spec, FakeLLMClient())
    assert with_field == without_field


def test_no_matched_profile_or_zero_strictness_is_a_no_op():
    current = (("k", 1.3),)
    assert _apply_phoneme_character_frequency_strictness(
        _LEGAL, current, ALL_CONSONANTS, (), "onset_frequency_tiers", 1.0, _CONSONANT_MARKED_AXES,
    ) == current
    assert _apply_phoneme_character_frequency_strictness(
        _LEGAL, current, ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 0.0, _CONSONANT_MARKED_AXES,
    ) == current


def test_pulls_a_marked_axiss_combined_weight_toward_its_source_share():
    # Korean's own ejective share among tiered onset symbols (4/20 = 0.20)
    # is below these four legal symbols' organic combined ejective share
    # (0.8 / 2.62 ≈ 0.31, from k/t's own plain prevalence alone), so full
    # strictness pulls pʼ/kʼ's own multiplier *down* towards that share.
    result = dict(_apply_phoneme_character_frequency_strictness(
        _LEGAL, (), ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 1.0, _CONSONANT_MARKED_AXES,
    ))
    assert result["pʼ"] == result["kʼ"] == pytest.approx(0.655)
    assert "k" not in result and "t" not in result


def test_in_between_strictness_pulls_only_partway():
    loose = dict(_apply_phoneme_character_frequency_strictness(
        _LEGAL, (), ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 0.25, _CONSONANT_MARKED_AXES,
    ))
    partial = dict(_apply_phoneme_character_frequency_strictness(
        _LEGAL, (), ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 0.5, _CONSONANT_MARKED_AXES,
    ))
    strict = dict(_apply_phoneme_character_frequency_strictness(
        _LEGAL, (), ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 1.0, _CONSONANT_MARKED_AXES,
    ))
    assert strict["kʼ"] < partial["kʼ"] < loose["kʼ"] < 1.0
    assert partial["kʼ"] == pytest.approx(0.8275)


def test_confidence_scales_down_with_fewer_tag_bearing_tiered_symbols():
    # A fake profile tiering only "k" (unmarked) and "kʼ" (ejective) at
    # this position -- a single ejective tiered symbol, so confidence is
    # min(1.0, 1/2) = 0.5, exactly half of the full-confidence pull.
    one_tag_profile = types.SimpleNamespace(onset_frequency_tiers={"very_common": ("k",), "rare": ("kʼ",)})
    result = dict(_apply_phoneme_character_frequency_strictness(
        _LEGAL, (), ALL_CONSONANTS, ((one_tag_profile, 1.0),), "onset_frequency_tiers", 1.0, ("ejective",),
    ))
    assert result["pʼ"] == result["kʼ"] == pytest.approx(1.31875)


def test_zero_tag_bearing_tiered_symbols_is_a_no_op_for_that_axis():
    # A fake profile that tiers this position but never tags anything
    # ejective -- confidence 0.0, so the axis is skipped entirely rather
    # than treating "no evidence" as "source has none of this."
    zero_tag_profile = types.SimpleNamespace(onset_frequency_tiers={"very_common": ("k",), "common": ("t",)})
    result = _apply_phoneme_character_frequency_strictness(
        _LEGAL, (), ALL_CONSONANTS, ((zero_tag_profile, 1.0),), "onset_frequency_tiers", 1.0, ("ejective",),
    )
    assert result == ()


def test_never_corrects_an_axis_with_no_legal_tag_bearing_symbol():
    # Neither "k" nor "t" is ejective or aspirated -- nothing legal here
    # for either axis to boost, so this never fabricates a symbol that
    # isn't actually legal at this position.
    result = _apply_phoneme_character_frequency_strictness(
        ("k", "t"), (), ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 1.0, _CONSONANT_MARKED_AXES,
    )
    assert result == ()


def test_composes_multiplicatively_with_an_existing_nonzero_multiplier():
    # "kʼ" already carries a 2.0 multiplier (as if level 3's own
    # phoneme_frequency_strictness had already boosted it) -- this dial's
    # own correction multiplies on top of that, it does not overwrite it.
    result = dict(_apply_phoneme_character_frequency_strictness(
        _LEGAL, (("kʼ", 2.0),), ALL_CONSONANTS, _KOREAN, "onset_frequency_tiers", 1.0, _CONSONANT_MARKED_AXES,
    ))
    assert result["kʼ"] == pytest.approx(1.0066666666666666)
    assert result["pʼ"] == pytest.approx(0.5033333333333333)
    # The combined factor is shared across every tag-bearing symbol, so
    # "kʼ"'s own pre-existing 2.0 head start survives proportionally.
    assert result["kʼ"] / result["pʼ"] == pytest.approx(2.0)


def test_an_unchanged_inventory_still_lets_lexicon_differ():
    # This dial never touches inventory membership, group firing, or any
    # other rng.random() draw -- a pure post-hoc lookup/interpolation over
    # the already-resolved multiplier tuple -- so it carries phoneme_
    # frequency_strictness's own stronger "no extra draws, no shifted
    # stream position" guarantee, not phoneme_inventory_strictness's
    # weaker one. The inventory is always byte-identical regardless of
    # this field's value; lexicon content still differs, since sampling-
    # weight bias feeds the shared `rng`'s own word-building draws.
    loose = _generate(1, "Korean", phoneme_character_frequency_strictness=0.0)
    strict = _generate(1, "Korean", phoneme_character_frequency_strictness=1.0)
    assert loose.phonology == strict.phonology
    assert [e.ipa for e in loose.lexicon.entries] != [e.ipa for e in strict.lexicon.entries]
