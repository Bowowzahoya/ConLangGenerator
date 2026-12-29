"""``TraitProfile.phoneme_inventory_strictness`` (docs/ROADMAP.md section 1,
level 3, "individual sounds"): the second dial carved out of the single
`source_language_strictness`, governing only *which individual symbols* end
up in the inventory -- an ungrouped symbol's own inclusion roll
(`phonology_gen._reference_biased_rate`), an already-fired group's own
per-member grading (`_strict_group_members`), and padding-to-the-floor's own
palette preference. Deliberately narrower than `source_language_strictness`,
which alone still governs whether a whole group (aspirated/ejective/uvular/
etc.) fires *at all* -- held fixed at 0.0 throughout this file so every
observed difference below comes from this dial alone, not group gating.

Narrower byte-identity guarantee than `test_phoneme_size_strictness.py`'s own
dial: this one draws from the same already-isolated `":phonology"` stream
(never the shared `rng` grammar/lexicon read from directly), but its own
mechanism *does* consume `rng.random()` conditionally, so unlike `phoneme_
size_strictness` it can shift that stream's own internal position even when
the final inventory doesn't change -- see `test_an_unchanged_inventory_can_
still_change_downstream_content` below, confirmed directly by
instrumentation. So an unchanged inventory here is not the same as "grammar/
lexicon never change," and isn't even the same as "the phonology stream's
own position doesn't shift"."""

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language
from conlang_generator.llm.fake_client import FakeLLMClient


def _generate(seed: int, language: str, *, phoneme_inventory_strictness: float = 0.0):
    traits = TraitProfile(
        source_languages=(language,),
        source_language_strictness=0.0,
        phoneme_inventory_strictness=phoneme_inventory_strictness,
    )
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits, vocabulary_size=40)
    return generate_language("Test", spec, FakeLLMClient())


def test_default_is_a_byte_identical_no_op():
    with_field = _generate(1, "Korean", phoneme_inventory_strictness=0.0)
    traits = TraitProfile(source_languages=("Korean",), source_language_strictness=0.0)
    spec = GenerationSpec(prompt="a test language", seed=1, traits=traits, vocabulary_size=40)
    without_field = generate_language("Test", spec, FakeLLMClient())
    assert with_field == without_field


def test_excludes_an_ungrouped_symbol_absent_from_the_sources_own_palette():
    # Real Korean has one plain coronal stop /t/, not a separate /d/ -- "d"
    # is not in korean.yaml's curated `consonants` list at all. At full
    # strictness, `_reference_biased_rate`'s own pull on this ungrouped
    # stop/affricate-pair roll excludes it.
    loose = _generate(1, "Korean", phoneme_inventory_strictness=0.0)
    strict = _generate(1, "Korean", phoneme_inventory_strictness=1.0)
    assert "d" in loose.phonology.consonant_symbols()
    assert "d" not in strict.phonology.consonant_symbols()


def test_grades_an_already_fired_groups_own_members():
    # Korean curates a real plain/aspirated stop contrast -- "kʰ"/"pʰ"/"tʰ"/
    # "tʃʰ" are in korean.yaml's own palette, so once the (source_language_
    # strictness-gated, held fixed here) aspirated group fires at seed 5,
    # `_strict_group_members` keeps all four at full strictness even though
    # the loose (0.0) draw included none of them.
    loose_5 = _generate(5, "Korean", phoneme_inventory_strictness=0.0)
    strict_5 = _generate(5, "Korean", phoneme_inventory_strictness=1.0)
    for member in ("kʰ", "pʰ", "tʰ", "tʃʰ"):
        assert member not in loose_5.phonology.consonant_symbols()
        assert member in strict_5.phonology.consonant_symbols()

    # The converse at seed 2: the aspirated group's loose draw also pulled
    # in "tsʰ"/"tɕʰ"/"tɬʰ"/"ʈʰ" -- real Korean has none of them -- and full
    # strictness grades every one of them back out of that same already-
    # fired group, while keeping the group's own Korean-curated members
    # ("kʰ" included) untouched.
    loose_2 = _generate(2, "Korean", phoneme_inventory_strictness=0.0)
    strict_2 = _generate(2, "Korean", phoneme_inventory_strictness=1.0)
    for member in ("tsʰ", "tɕʰ", "tɬʰ", "ʈʰ"):
        assert member in loose_2.phonology.consonant_symbols()
        assert member not in strict_2.phonology.consonant_symbols()
    assert "kʰ" in loose_2.phonology.consonant_symbols()
    assert "kʰ" in strict_2.phonology.consonant_symbols()


def test_in_between_strictness_pulls_only_partway():
    # "kʰ" is reference-backed (weight 1.0 for a single matched profile) --
    # `biased_probability`'s own interpolation means a 0.0 < s < 1.0 draw can
    # land on either side of the loose/strict outcome, but never exceeds
    # what full strictness itself would do. Checked via the *rate*, not a
    # single seed's coin flip: the member's own graded inclusion odds move
    # monotonically from the loose baseline toward the strict target as
    # strictness rises, which is what `_strict_group_members`/`_reference_
    # biased_rate`'s shared `biased_probability` interpolation guarantees.
    from conlang_generator.generation.phonology_gen import _reference_biased_rate

    base = 0.4
    loose_rate = _reference_biased_rate(base, "kʰ", {"kʰ": 1.0}, 0.0)
    partial_rate = _reference_biased_rate(base, "kʰ", {"kʰ": 1.0}, 0.5)
    strict_rate = _reference_biased_rate(base, "kʰ", {"kʰ": 1.0}, 1.0)
    assert loose_rate < partial_rate < strict_rate


def test_an_unchanged_inventory_can_still_change_downstream_content():
    # Spanish's own organic draw already lands on exactly its curated
    # palette at this seed -- the inventory itself comes out byte-
    # identical either way (same consonants/vowels, same order). But
    # unlike `phoneme_size_strictness` (a pure rng-free pad/trim), this
    # dial's own mechanism (`_reference_biased_rate`'s conditional "roll
    # a pair's voiced member only if its voiceless member's own roll
    # passed" branch) can still consume a different number of
    # `":phonology"`-stream draws getting to that same final set --
    # confirmed directly by instrumentation (388 vs. 391 `rng.random()`
    # calls for this exact seed/profile pair). That shifts every later
    # phonology-stream draw's own position, so `syllable_structure`,
    # built from draws *after* consonant/vowel selection on that same
    # stream, differs anyway -- which is enough, on its own, to change
    # which words the lexicon coins. See `TraitProfile.phoneme_inventory_
    # strictness`'s own docstring and docs/ROADMAP.md's Design principles
    # section for the accurate, narrower guarantee this dial actually
    # has: unlike `phoneme_size_strictness`, an unchanged inventory here
    # does not imply an unchanged stream position, let alone unchanged
    # grammar/lexicon.
    loose = _generate(55, "Spanish", phoneme_inventory_strictness=0.0)
    strict = _generate(55, "Spanish", phoneme_inventory_strictness=1.0)
    assert loose.phonology.consonant_symbols() == strict.phonology.consonant_symbols()
    assert loose.phonology == strict.phonology
    assert loose.syllable_structure != strict.syllable_structure
    assert [e.ipa for e in loose.lexicon.entries] != [e.ipa for e in strict.lexicon.entries]


def test_a_changed_inventory_can_change_grammar_and_lexicon_content_too():
    # The honest converse -- a direct content dependency (grammar/lexicon
    # are built from the inventory), not a stream-position artifact.
    loose = _generate(1, "Korean", phoneme_inventory_strictness=0.0)
    strict = _generate(1, "Korean", phoneme_inventory_strictness=1.0)
    assert loose.phonology != strict.phonology
    assert [e.ipa for e in loose.lexicon.entries] != [e.ipa for e in strict.lexicon.entries]
