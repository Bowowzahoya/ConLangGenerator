"""``TraitProfile.phoneme_size_strictness`` (docs/ROADMAP.md section 1, level
1): the first dial carved out of the single `source_language_strictness`,
governing only the generated consonant/vowel inventory's own *size*.

Draws nothing from `rng`, so it never shifts any other draw's own position in
the `":phonology"` stream -- but that is *not* the same as "grammar/lexicon
never change": both are built *from* the phonology's own inventory, so
whenever this dial actually changes which symbols end up in it, grammar and
lexicon content can change too, through that direct content dependency (see
`docs/ROADMAP.md` section 1's own design-principles note on this -- the same
failure mode section 7 found for romanization, via a more pervasive channel).
The only unconditional guarantee is a true no-op whenever the inventory
itself doesn't change, confirmed below alongside the size-pull itself."""

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language
from conlang_generator.llm.fake_client import FakeLLMClient


def _generate(seed: int, language: str, *, phoneme_size_strictness: float = 0.0):
    traits = TraitProfile(source_languages=(language,), phoneme_size_strictness=phoneme_size_strictness)
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits, vocabulary_size=40)
    return generate_language("Test", spec, FakeLLMClient())


def test_default_is_a_byte_identical_no_op():
    with_field = _generate(1, "Hawaiian", phoneme_size_strictness=0.0)
    traits = TraitProfile(source_languages=("Hawaiian",))
    spec = GenerationSpec(prompt="a test language", seed=1, traits=traits, vocabulary_size=40)
    without_field = generate_language("Test", spec, FakeLLMClient())
    assert with_field == without_field


def test_pulls_a_small_source_languages_organic_inventory_down():
    # Hawaiian is the smallest curated consonant inventory (8 -- exactly
    # `_MIN_CONSONANTS`). At seed 1 the organic (0.0) draw lands above the
    # floor, so full strictness has real room to pull it down.
    loose = _generate(1, "Hawaiian", phoneme_size_strictness=0.0)
    strict = _generate(1, "Hawaiian", phoneme_size_strictness=1.0)
    assert len(strict.phonology.consonants) == 8
    assert len(strict.phonology.consonants) < len(loose.phonology.consonants)


def test_pulls_a_large_source_languages_organic_inventory_up():
    # Arabic is the largest curated consonant inventory (48).
    loose = _generate(1, "Arabic", phoneme_size_strictness=0.0)
    strict = _generate(1, "Arabic", phoneme_size_strictness=1.0)
    assert len(strict.phonology.consonants) == 48
    assert len(strict.phonology.consonants) > len(loose.phonology.consonants)


def test_in_between_strictness_pulls_only_partway():
    loose = _generate(1, "Arabic", phoneme_size_strictness=0.0)
    partial = _generate(1, "Arabic", phoneme_size_strictness=0.5)
    strict = _generate(1, "Arabic", phoneme_size_strictness=1.0)
    assert len(loose.phonology.consonants) < len(partial.phonology.consonants) < len(strict.phonology.consonants)


def test_never_drops_below_the_existing_floor():
    # Even pulled toward a source far smaller than any floor would allow,
    # the result never drops below `_MIN_CONSONANTS`/`_MIN_VOWELS`.
    strict = _generate(1, "Hawaiian", phoneme_size_strictness=1.0)
    assert len(strict.phonology.consonants) >= 8
    assert len(strict.phonology.vowels) >= 3


def test_an_unchanged_inventory_leaves_grammar_and_lexicon_untouched():
    # Seed 7's own organic Hawaiian-sourced draw already sits at exactly 8
    # consonants, the same place strictness=1.0 would pull it to -- so the
    # inventory itself comes out identical either way, and so does
    # everything built from it.
    loose = _generate(7, "Hawaiian", phoneme_size_strictness=0.0)
    strict = _generate(7, "Hawaiian", phoneme_size_strictness=1.0)
    assert loose.phonology == strict.phonology
    assert loose.grammar == strict.grammar
    assert [e.ipa for e in loose.lexicon.entries] == [e.ipa for e in strict.lexicon.entries]


def test_a_changed_inventory_can_change_grammar_and_lexicon_content_too():
    # The honest converse of the above -- not a bug, a direct content
    # dependency (grammar/lexicon are built from the inventory), not a
    # stream-position artifact. Documented, not silently assumed away.
    loose = _generate(1, "Hawaiian", phoneme_size_strictness=0.0)
    strict = _generate(1, "Hawaiian", phoneme_size_strictness=1.0)
    assert loose.phonology != strict.phonology
    assert [e.ipa for e in loose.lexicon.entries] != [e.ipa for e in strict.lexicon.entries]
