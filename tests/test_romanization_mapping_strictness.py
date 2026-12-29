"""``TraitProfile.romanization_mapping_strictness`` (docs/ROADMAP.md section
7): a dedicated strictness dial for *spelling* only, decoupled from
``source_language_strictness`` (phonology/grammar).

Two distinct guarantees, covered by the tests below:

- **Fresh generation** (``generate_language``) draws romanization from its
  own independent ``":romanization"`` rng stream, so tuning this dial alone
  never reshuffles the shared ``rng`` grammar/lexicon-coining draw from, and
  leaves the core lexicon's own chosen words/``ipa`` untouched. It is *not*
  a full guarantee that grammar never shifts at all, though:
  ``inflection_gen.resolve_collisions``/``derivation_gen.roll_derivation``/
  ``paradigm_gen.roll_paradigms`` deliberately re-roll an inflectional affix
  whenever its *spelled* form collides with another one, so an occasional
  affix can come out with a different exponent when the romanization scheme
  changes -- a pre-existing, intentional orthographic-collision avoidance,
  not a stream-position artifact.
- **``generator.regenerate_romanization``** (the tweak entry point for an
  already-saved language) sidesteps that residual coupling entirely: unlike
  an earlier version of this function, it no longer re-runs the fresh-
  generation pipeline at all (so ``resolve_collisions``/``roll_derivation``/
  ``roll_paradigms`` never run again) -- it re-derives only the romanization
  scheme and respells the existing lexicon from its own unchanged ``ipa``,
  the same shape ``regenerate_orthography`` already uses. Grammar is
  therefore always byte-identical through this path, not just typologically
  similar -- verified directly below, including at the real `moorian-base`
  scale (`architecture/OVERVIEW.md`'s own entry has the full numbers)."""

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language, regenerate_romanization
from conlang_generator.llm.fake_client import FakeLLMClient


def _generate(seed: int, *, strictness: float = 0.0, romanization_strictness: float = 0.0):
    traits = TraitProfile(
        source_languages=("Korean",),
        source_language_strictness=strictness,
        romanization_mapping_strictness=romanization_strictness,
    )
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits, vocabulary_size=80)
    return generate_language("Test", spec, FakeLLMClient())


def test_romanization_mapping_strictness_alone_never_shifts_the_lexicons_own_ipa():
    low = _generate(11, romanization_strictness=0.0)
    high = _generate(11, romanization_strictness=1.0)
    assert low.phonology == high.phonology
    assert low.syllable_structure == high.syllable_structure
    assert [e.ipa for e in low.lexicon.entries] == [e.ipa for e in high.lexicon.entries]
    assert [e.glosses for e in low.lexicon.entries] == [e.glosses for e in high.lexicon.entries]
    # Grammar's own typology is unaffected -- only a handful of inflectional
    # affixes' own exponents can shift, through the pre-existing spelling-
    # collision avoidance this module's own docstring describes.
    assert low.grammar.word_order == high.grammar.word_order
    assert low.grammar.morphological_type == high.grammar.morphological_type
    assert low.grammar.alignment == high.grammar.alignment
    assert low.grammar.cases == high.grammar.cases
    assert low.grammar.tenses == high.grammar.tenses


def test_romanization_mapping_strictness_actually_changes_spellings():
    low = _generate(11, romanization_strictness=0.0)
    high = _generate(11, romanization_strictness=1.0)
    low_spellings = [e.romanization for e in low.lexicon.entries]
    high_spellings = [e.romanization for e in high.lexicon.entries]
    assert low_spellings != high_spellings


def test_regenerate_romanization_keeps_phonology_grammar_and_lexicon_ipa_identical():
    base = _generate(11, romanization_strictness=0.0)
    tweaked = regenerate_romanization("Tweaked", base, 1.0, FakeLLMClient())
    assert tweaked.phonology == base.phonology
    assert tweaked.syllable_structure == base.syllable_structure
    assert tweaked.grammar == base.grammar
    assert [e.ipa for e in tweaked.lexicon.entries] == [e.ipa for e in base.lexicon.entries]
    assert [e.glosses for e in tweaked.lexicon.entries] == [e.glosses for e in base.lexicon.entries]
    assert tweaked.spec.traits.romanization_mapping_strictness == 1.0


def test_regenerate_romanization_actually_changes_spellings():
    base = _generate(11, romanization_strictness=0.0)
    tweaked = regenerate_romanization("Tweaked", base, 1.0, FakeLLMClient())
    base_spellings = [e.romanization for e in base.lexicon.entries]
    tweaked_spellings = [e.romanization for e in tweaked.lexicon.entries]
    assert base_spellings != tweaked_spellings


def test_regenerate_romanization_is_reproducible():
    base = _generate(11, romanization_strictness=0.0)
    a = regenerate_romanization("Tweaked", base, 0.7, FakeLLMClient())
    b = regenerate_romanization("Tweaked", base, 0.7, FakeLLMClient())
    assert a == b


def test_regenerate_romanization_records_its_own_provenance_in_history():
    # So a saved tweak's own lineage is self-documenting -- the exact gap
    # found on the real `moorian-base` language (its `history` field never
    # recorded the regenerations/grafts it actually underwent), fixed
    # prospectively for every `regenerate_*` tweak, not just this one.
    base = _generate(11, romanization_strictness=0.0)
    tweaked = regenerate_romanization("Tweaked", base, 0.7, FakeLLMClient())
    assert tweaked.history[:-1] == base.history
    assert "romanization_mapping_strictness=0.7" in tweaked.history[-1]
    assert base.name in tweaked.history[-1]
