"""``TraitProfile.phoneme_character_inventory_strictness`` (docs/ROADMAP.md
section 1, level 2, "group share" -- type-level half only). Does the
generated inventory's own presence/absence of each *marked* phonological
feature (ejective, aspirated, pharyngealized, geminate, palatalized,
breathy, click for consonants; long, diphthong, nasalized for vowels)
match the matched `source_languages`' own attested presence/absence --
"this language has ejectives," not "what share of its stops are ejective"
(that token-level companion, `phoneme_character_frequency_strictness`,
isn't built yet). `source_language_strictness` held at 0.0 throughout this
file so every observed difference comes from this dial alone, not group
gating; `phoneme_inventory_strictness`/`phoneme_size_strictness` likewise
stay at their own defaults.

Same byte-identity caveat `test_phoneme_size_strictness.py` already
establishes: a deterministic pad/trim that draws nothing from `rng` is not
the same as "grammar/lexicon never change," since both are built *from*
the inventory."""

from types import SimpleNamespace

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.phonology_gen import (
    ALL_CONSONANTS,
    _CONSONANT_MARKED_AXES,
    _DRAWN_CONSONANTS,
    _apply_phoneme_character_inventory_strictness,
)
from conlang_generator.llm.fake_client import FakeLLMClient


def _generate(seed: int, language: str | None, *, phoneme_character_inventory_strictness: float = 0.0):
    traits = TraitProfile(
        source_languages=(language,) if language else (),
        source_language_strictness=0.0,
        phoneme_character_inventory_strictness=phoneme_character_inventory_strictness,
    )
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits, vocabulary_size=40)
    return generate_language("Test", spec, FakeLLMClient())


def _marked_axes_present(consonants) -> set[str]:
    return {axis for axis in _CONSONANT_MARKED_AXES if any(getattr(c, axis, False) for c in consonants)}


def test_default_is_a_byte_identical_no_op():
    with_field = _generate(1, "Zulu", phoneme_character_inventory_strictness=0.0)
    traits = TraitProfile(source_languages=("Zulu",), source_language_strictness=0.0)
    spec = GenerationSpec(prompt="a test language", seed=1, traits=traits, vocabulary_size=40)
    without_field = generate_language("Test", spec, FakeLLMClient())
    assert with_field == without_field


def test_no_matched_profile_is_a_no_op():
    # No `source_languages` at all -- `generate_phonology` forces this
    # dial to 0.0 regardless of the trait's own value, same guard every
    # other §1 dial already has.
    loose = _generate(1, None, phoneme_character_inventory_strictness=0.0)
    strict = _generate(1, None, phoneme_character_inventory_strictness=1.0)
    assert loose.phonology == strict.phonology
    assert loose.grammar == strict.grammar
    assert [e.ipa for e in loose.lexicon.entries] == [e.ipa for e in strict.lexicon.entries]


def test_removes_a_marked_feature_absent_from_the_source():
    # Real Spanish's own curated consonant/vowel palette (spanish.yaml)
    # attests none of this dial's marked axes at all -- no ejective,
    # aspirated, pharyngealized, geminate, palatalized, breathy or click
    # consonant, no long/diphthong/nasalized vowel. At seed 5 the organic
    # (strictness=0.0) draw happens to fire the ejective group anyway;
    # full strictness grades it back out, since Spanish attests it nowhere.
    loose = _generate(5, "Spanish", phoneme_character_inventory_strictness=0.0)
    strict = _generate(5, "Spanish", phoneme_character_inventory_strictness=1.0)
    assert "ejective" in _marked_axes_present(loose.phonology.consonants)
    assert "ejective" not in _marked_axes_present(strict.phonology.consonants)


def test_keeps_an_attested_feature_while_removing_an_unattested_one():
    # Real Zulu's own curated palette (zulu.yaml) attests aspirated, click,
    # and breathy consonants, but no ejectives. At seed 5 the organic draw
    # fires both the ejective group and the (Zulu-attested) aspirated/
    # click/breathy groups; full strictness removes only the ejective
    # mismatch and leaves the three Zulu-attested features untouched --
    # this dial grades each marked feature independently, it doesn't
    # blanket-strip every optional-tier member.
    loose = _generate(5, "Zulu", phoneme_character_inventory_strictness=0.0)
    strict = _generate(5, "Zulu", phoneme_character_inventory_strictness=1.0)
    assert "ejective" in _marked_axes_present(loose.phonology.consonants)
    assert "ejective" not in _marked_axes_present(strict.phonology.consonants)
    for axis in ("aspirated", "click", "breathy"):
        assert axis in _marked_axes_present(loose.phonology.consonants)
        assert axis in _marked_axes_present(strict.phonology.consonants)


def test_adds_a_marked_feature_the_source_attests_but_the_draw_lacks():
    # Real Finnish's own curated palette (finnish.yaml) attests consonant
    # gemination (kː/tː/pː/etc, the `long` marked axis) -- at seed 1 the
    # organic draw happens to include none of them; full strictness adds
    # a representative geminate consonant to match.
    loose = _generate(1, "Finnish", phoneme_character_inventory_strictness=0.0)
    strict = _generate(1, "Finnish", phoneme_character_inventory_strictness=1.0)
    assert "long" not in _marked_axes_present(loose.phonology.consonants)
    assert "long" in _marked_axes_present(strict.phonology.consonants)


def test_in_between_strictness_corrects_mismatches_one_at_a_time():
    # Zulu seed 17's organic draw mismatches on three axes Zulu doesn't
    # attest: ejective, pharyngealized, long (in that fixed order, the
    # same order `_CONSONANT_MARKED_AXES` declares them) -- aspirated/
    # click/breathy are already attested and untouched throughout. Each
    # mismatch is corrected deterministically as strictness crosses the
    # threshold that rounds up to one more correction: ejective alone at
    # 0.4 (round(0.4*3)=1), plus pharyngealized at 0.6 (round(0.6*3)=2),
    # plus long only once strictness reaches 1.0 (round(1.0*3)=3).
    at_0_4 = _generate(17, "Zulu", phoneme_character_inventory_strictness=0.4)
    at_0_6 = _generate(17, "Zulu", phoneme_character_inventory_strictness=0.6)
    at_1_0 = _generate(17, "Zulu", phoneme_character_inventory_strictness=1.0)
    present_0_4 = _marked_axes_present(at_0_4.phonology.consonants)
    present_0_6 = _marked_axes_present(at_0_6.phonology.consonants)
    present_1_0 = _marked_axes_present(at_1_0.phonology.consonants)
    assert "ejective" not in present_0_4 and "pharyngealized" in present_0_4 and "long" in present_0_4
    assert "pharyngealized" not in present_0_6 and "long" in present_0_6
    assert "long" not in present_1_0
    for axis in ("aspirated", "click", "breathy"):
        assert axis in present_0_4 and axis in present_0_6 and axis in present_1_0


def test_never_drops_below_the_consonant_floor():
    # Direct unit-level check of the guardrail: `selected` sits exactly at
    # `_MIN_CONSONANTS` already, so even full strictness removing every
    # ejective member would breach the floor -- none are removed at all.
    by_ipa = {c.ipa: c for c in ALL_CONSONANTS}
    selected = [by_ipa[s] for s in ("pʼ", "tʼ", "kʼ", "m", "n", "s", "h", "l")]
    assert len(selected) == 8  # == _MIN_CONSONANTS
    fake_source = SimpleNamespace(consonants=("m", "n", "s", "h", "l"))  # attests none of the marked axes
    result = _apply_phoneme_character_inventory_strictness(
        list(selected),
        _DRAWN_CONSONANTS,
        ALL_CONSONANTS,
        ((fake_source, 1.0),),
        "consonants",
        1.0,
        8,
        frozenset(),
        frozenset(),
        _CONSONANT_MARKED_AXES,
    )
    assert len(result) == 8
    assert sum(1 for c in result if c.ejective) == 3

    # Two members above the floor: exactly that many ejectives get
    # removed (weakest/least-reference-backed first), not all three.
    selected_above_floor = selected + [by_ipa["f"], by_ipa["v"]]
    result_above_floor = _apply_phoneme_character_inventory_strictness(
        list(selected_above_floor),
        _DRAWN_CONSONANTS,
        ALL_CONSONANTS,
        ((fake_source, 1.0),),
        "consonants",
        1.0,
        8,
        frozenset(),
        frozenset(),
        _CONSONANT_MARKED_AXES,
    )
    assert len(result_above_floor) == 8
    assert sum(1 for c in result_above_floor if c.ejective) == 1


def test_an_unchanged_inventory_leaves_grammar_and_lexicon_untouched():
    # Zulu's own organic draw already matches its attested marked-feature
    # set exactly at this seed -- the inventory itself comes out identical
    # either way, and so does everything built from it.
    loose = _generate(8, "Zulu", phoneme_character_inventory_strictness=0.0)
    strict = _generate(8, "Zulu", phoneme_character_inventory_strictness=1.0)
    assert loose.phonology == strict.phonology
    assert loose.grammar == strict.grammar
    assert [e.ipa for e in loose.lexicon.entries] == [e.ipa for e in strict.lexicon.entries]


def test_a_changed_inventory_can_change_grammar_and_lexicon_content_too():
    # The honest converse -- a direct content dependency (grammar/lexicon
    # are built from the inventory), not a stream-position artifact.
    loose = _generate(5, "Zulu", phoneme_character_inventory_strictness=0.0)
    strict = _generate(5, "Zulu", phoneme_character_inventory_strictness=1.0)
    assert loose.phonology != strict.phonology
    assert [e.ipa for e in loose.lexicon.entries] != [e.ipa for e in strict.lexicon.entries]
