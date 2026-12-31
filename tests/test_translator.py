"""Tests for translation.translator's real-inflection application (Stage 4:
real articles, an overt copula with tense/agreement marking, and case
marking under both alignments) and its generate-and-compare decoding back
out again (Stage 5)."""

import random

from conlang_generator.core.phonology import BorderRule, ToneLevel
from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation import ipa_tokenizer
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.inflection_gen import _known_symbols_for
from conlang_generator.llm.fake_client import FakeLLMClient
from conlang_generator.translation import sentence_planner, translator
from conlang_generator.translation.translator import translate_to_conlang, translate_to_english

# seed=4 (default traits): has_articles=True, has_overt_copula=True,
# cases=("nominative", "accusative"), alignment=nominative_accusative,
# word_order=SVO, adjective_after_noun=True -- every core word this file's
# own tests need is already core vocabulary at this seed (translate_to_
# conlang never needs to coin anything, confirmed via `.coined == ()`
# below), so these tests stay fully deterministic with no LLM involved.
# (Re-found from seed=2 -> 83 -> 278 after the "Missing symbols still" batch's own new
# _EXOTIC_POOL/_VOWEL_EXTRAS content (ʘ/ʛ/ʜ/ʢ and ɚ/ɻ̩, among others)
# shifted downstream rng draws -- same "seed-shift from new content, not a
# functional regression" pattern this file's own history already has. The
# "Punctuation" pass's own `punctuation_style` roll deliberately uses its
# own independent rng stream specifically so it never needs this seed
# re-found a third time. Re-found again from seed=278 -> 4 after phonology
# generation moved to its own independent `random.Random(f"{seed}:phonology")`
# stream instead of sharing the single spec-seeded stream with
# romanization/grammar/lexicon -- same "seed-shift from new content, not a
# functional regression" pattern, this time from the phonology rng split
# rather than new phoneme-pool content. Re-found again, seed=4 -> 30, after
# romanization generation moved to its own independent
# `random.Random(f"{seed}:romanization")` stream instead of sharing the
# shared `rng` with grammar/lexicon -- same pattern once more, this time
# from the romanization rng split (docs/ROADMAP.md section 7).)
_NOM_ACC_SEED = 30

# seed=7 (default traits): alignment=ergative_absolutive,
# cases=("ergative", "absolutive"), word_order=SOV, has_overt_copula=True,
# adjective_after_noun=False -- same "no coinage needed" property.
# (Re-found from seed=283, same "Missing symbols still" batch and reason
# as _NOM_ACC_SEED just above. Re-found again from seed=28 -> 7, same
# phonology-rng-split reason as _NOM_ACC_SEED's own latest re-find.
# Re-found again, seed=7 -> 149, same romanization-rng-split reason as
# _NOM_ACC_SEED's own latest re-find.)
_ERGATIVE_SEED = 149

# seed=33 (default traits): has_articles=False, has_overt_copula=False,
# cases=() -- the "none of these features exist" baseline, confirming
# nothing spurious gets inserted when a language genuinely lacks them.
# (Re-found from seed=4, same batch/reason as the two seeds just above.
# Re-found again from seed=11 -> 33, same phonology-rng-split reason as
# the two seeds just above's own latest re-find.)
_NO_FEATURES_SEED = 33


def _language(seed: int):
    """The fixture language without noun classes: these tests exercise
    article/copula/case/tense behaviour in isolation (agreement is covered in
    ``test_agreement.py``), so a seed that happens to roll classes is stripped
    of them rather than re-found."""
    language = generate_language("Test", GenerationSpec(prompt="p", seed=seed), FakeLLMClient())
    grammar = language.grammar
    person_affixes = tuple(a for a in grammar.agreement_affixes if not a.label.startswith("class:"))
    classless = grammar.model_copy(
        update={
            "noun_classes": (),
            "class_affixes": (),
            "agreement_affixes": person_affixes,
            "object_agreement": False,
            "object_agreement_affixes": (),
            "pro_drop": False,
            "uses_classifiers": False,
            "class_marking": "none",
            "class_marker_affixes": (),
            "number_agreement_targets": (),
            "case_agreement_targets": (),
            "periphrastic_labels": (),
            "negation_strategy": "particle",
            "verb_negative_affixes": (),
            "evidentials": (),
            "evidential_affixes": (),
            "mood_affixes": tuple(a for a in grammar.mood_affixes if a.label != "prohibitive"),
        }
    )
    return language.model_copy(update={"grammar": classless})


def test_nom_acc_language_has_the_expected_grammar_shape():
    # Pins down this file's own fixture assumptions -- if a future change
    # shifts _NOM_ACC_SEED's own rolled grammar, this fails first and
    # clearly, rather than the more specific tests below failing for a
    # confusing reason.
    grammar = _language(_NOM_ACC_SEED).grammar
    assert grammar.has_articles is True
    assert grammar.has_overt_copula is True
    assert grammar.cases[:2] == ("nominative", "accusative")  # later follow-ups may add spatial cases
    assert grammar.alignment.value == "nominative_accusative"


def test_article_is_inserted_before_a_non_pronoun_noun_when_has_articles():
    language = _language(_NOM_ACC_SEED)
    the_entry = language.lexicon.by_gloss("the")
    mountain_entry = language.lexicon.by_gloss("mountain")
    result = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    assert result.coined == ()
    words = result.text.split()
    assert words[0] == the_entry.romanization
    assert words[1] == mountain_entry.romanization


def test_article_never_prefixes_a_pronoun_subject():
    language = _language(_NOM_ACC_SEED)
    the_entry = language.lexicon.by_gloss("the")
    i_entry = language.lexicon.by_gloss("I")
    result = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    assert result.coined == ()
    words = result.text.split()
    assert words[0] == i_entry.romanization  # "I" itself, never preceded by "the"
    assert the_entry.romanization in words  # the object still gets its own article


def test_no_article_or_copula_inserted_when_the_language_lacks_them():
    language = _language(_NO_FEATURES_SEED)
    grammar = language.grammar
    assert grammar.has_articles is False
    assert grammar.has_overt_copula is False
    the_entry = language.lexicon.by_gloss("the")
    be_entry = language.lexicon.by_gloss("be")
    assert the_entry is None and be_entry is None  # never coined at all
    result = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    assert result.coined == ()
    assert len(result.text.split()) == 2  # just subject + adjective, no article, no copula


def test_overt_copula_is_inserted_between_subject_and_adjective():
    language = _language(_NOM_ACC_SEED)
    mountain_entry = language.lexicon.by_gloss("mountain")
    high_entry = language.lexicon.by_gloss("high")
    result = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    words = result.text.split()
    assert len(words) == 4  # the, mountain, copula, high
    assert words[1] == mountain_entry.romanization
    assert words[3].rstrip(".") == high_entry.romanization  # declarative gets a trailing "."
    copula_word = words[2]
    assert copula_word != language.lexicon.by_gloss("be").romanization  # tense/agreement-marked, not the bare form


def test_copula_tense_marking_differs_between_present_and_past_input():
    language = _language(_NOM_ACC_SEED)
    present = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    past = translate_to_conlang("the mountain was high", language, FakeLLMClient())
    present_copula = present.text.split()[2]
    past_copula = past.text.split()[2]
    assert present_copula != past_copula


def test_object_gets_accusative_case_marking_under_nominative_accusative_alignment():
    language = _language(_NOM_ACC_SEED)
    mountain_entry = language.lexicon.by_gloss("mountain")
    result = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    assert result.coined == ()
    words = result.text.split()
    # word_order is SVO at this seed -- subject, verb, then the
    # article-prefixed, case-marked object.
    object_word = words[-1]
    assert object_word != mountain_entry.romanization  # accusative-marked, not the bare citation form


def test_subject_is_unmarked_under_nominative_accusative_alignment():
    language = _language(_NOM_ACC_SEED)
    i_entry = language.lexicon.by_gloss("I")
    result = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    words = result.text.split()
    assert words[0] == i_entry.romanization  # bare -- nominative stays zero-marked


def test_ergative_language_has_the_expected_grammar_shape():
    grammar = _language(_ERGATIVE_SEED).grammar
    assert grammar.alignment.value == "ergative_absolutive"
    assert grammar.cases[:2] == ("ergative", "absolutive")  # a later follow-up may add an instrumental


def test_subject_gets_ergative_case_marking_under_ergative_absolutive_alignment():
    language = _language(_ERGATIVE_SEED)
    i_entry = language.lexicon.by_gloss("I")
    result = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    assert result.coined == ()
    words = result.text.split()
    assert words[0] != i_entry.romanization  # ergative-marked, not the bare pronoun


def test_translation_is_deterministic_for_the_same_input():
    language = _language(_NOM_ACC_SEED)
    first = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    second = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    assert first.text == second.text
    assert first.ipa == second.ipa


# --- Stage 5: decoding real inflection back out (translate_to_english) ---


def test_predicate_adjective_with_copula_round_trips_present_tense():
    language = _language(_NOM_ACC_SEED)
    to_conlang = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert "mountain" in back.text.lower()
    assert "high" in back.text.lower()
    assert "is" in back.text.lower()


def test_predicate_adjective_with_copula_round_trips_past_tense():
    language = _language(_NOM_ACC_SEED)
    to_conlang = translate_to_conlang("the mountain was high", language, FakeLLMClient())
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert "was" in back.text.lower()


def test_svo_with_accusative_object_round_trips_and_disambiguates_from_copula_pattern():
    # The 3-token copula-vs-SVO ambiguity this module's own docstring
    # describes: has_overt_copula is true for this fixture language too,
    # so this confirms the copula hypothesis correctly fails (the middle
    # token isn't "be") and falls through to the real transitive reading.
    language = _language(_NOM_ACC_SEED)
    to_conlang = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert back.text.lower().rstrip(".").split() == ["i", "see", "mountain"]


def test_svo_round_trips_past_tense_with_irregular_verb():
    language = _language(_NOM_ACC_SEED)
    to_conlang = translate_to_conlang("I saw the mountain", language, FakeLLMClient())
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert back.text.lower().rstrip(".").split() == ["i", "saw", "mountain"]


def test_ergative_language_svo_round_trips_with_ergative_marked_subject():
    # This fixture's own word_order is SOV, not SVO -- the generic,
    # structure-agnostic decoder (see translator.py's own module
    # docstring) no longer reorders tokens back into canonical English
    # SVO itself; that's now the real fluency-polish LLM's own job (it
    # reads each word's "(case: ...)" annotation to work out its role),
    # which FakeLLMClient's "passthrough" strategy deliberately doesn't
    # attempt. Checking gloss membership (not exact order) is the correct
    # thing for a fake/no-real-understanding backend either way.
    language = _language(_ERGATIVE_SEED)
    to_conlang = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert set(back.text.lower().rstrip(".").split()) == {"i", "see", "mountain"}


def test_no_features_language_predicate_adjective_still_round_trips():
    language = _language(_NO_FEATURES_SEED)
    to_conlang = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert "mountain" in back.text.lower()
    assert "high" in back.text.lower()


def test_predicate_adjective_with_copula_round_trips_when_adjective_precedes_noun():
    # Originally a regression guard against a positional-assumption bug in
    # the old decoder (it wrongly reused word_order's own S/V/O role
    # mapping for the copula pattern too, which happened to work by
    # coincidence for _NOM_ACC_SEED but silently failed for
    # _ERGATIVE_SEED's own adjective_after_noun=False order). The new
    # per-token, structure-agnostic decoder (see translator.py's own
    # module docstring) has no positional assumption left to get wrong --
    # every token decodes independently regardless of where it sits --
    # but it also no longer reorders the result back into canonical
    # English itself (that's the real fluency LLM's own job now), so this
    # keeps the same fixture as coverage for the copula/tense decode path
    # while checking gloss membership rather than exact order.
    language = _language(_ERGATIVE_SEED)
    assert language.grammar.has_overt_copula is True
    assert language.grammar.adjective_after_noun is False
    present = translate_to_conlang("the mountain is high", language, FakeLLMClient())
    back_present = translate_to_english(present.text, present.language, FakeLLMClient())
    assert back_present.pattern == "llm-plan"
    assert set(back_present.text.lower().rstrip(".").split()) == {"mountain", "is", "high"}
    past = translate_to_conlang("the mountain was high", present.language, FakeLLMClient())
    back_past = translate_to_english(past.text, past.language, FakeLLMClient())
    assert back_past.pattern == "llm-plan"
    assert set(back_past.text.lower().rstrip(".").split()) == {"mountain", "was", "high"}


def test_svo_round_trips_when_verb_affix_salt_cant_reuse_the_original_english_token():
    # Regression guard: _apply_verb_inflection/_apply_case originally
    # seeded their rng from the raw English token (e.g. the verb "see" or
    # subject "I"), which decoding can never reconstruct from an observed
    # conlang word alone -- encode and decode silently used *different*
    # rng streams for the identical (entry, tense, agreement) combination,
    # occasionally landing on different stress placement and therefore a
    # different rendered spelling, so the verb failed to decode at all.
    # Found by hand while demonstrating the feature via the real CLI
    # against a German-biased language at seed=0 (seed=1 now: the present and
    # past forms collided at seed=0 after the word-final devoicing change) -- this project's own
    # test suite never happened to roll a case where the two salts
    # actually diverged in their rendered output before that.
    language = generate_language(
        "T",
        GenerationSpec(prompt="p", seed=1, traits=TraitProfile(source_languages=("German",), source_language_strictness=1.0)),
        FakeLLMClient(),
    )
    to_conlang = translate_to_conlang("I see the mountain", language, FakeLLMClient())
    assert to_conlang.coined == ()
    back = translate_to_english(to_conlang.text, to_conlang.language, FakeLLMClient())
    assert back.pattern == "llm-plan"
    assert back.text.lower().rstrip(".").split() == ["i", "see", "mountain"]

    past = translate_to_conlang("I saw the mountain", to_conlang.language, FakeLLMClient())
    back_past = translate_to_english(past.text, past.language, FakeLLMClient())
    assert back_past.pattern == "llm-plan"
    assert back_past.text.lower().rstrip(".").split() == ["i", "saw", "mountain"]


# --- negation and coordination (newly reachable via the LLM-drafted plan) ---


def test_negated_predicate_adjective_includes_the_not_particle_and_round_trips():
    language = _language(_NOM_ACC_SEED)
    not_entry = language.lexicon.by_gloss("not")
    result = translate_to_conlang("the mountain is not high", language, FakeLLMClient())
    assert result.coined == ()
    assert not_entry.romanization in result.text.split()
    back = translate_to_english(result.text, result.language, FakeLLMClient())
    assert "not" in back.text.lower()
    assert "mountain" in back.text.lower()
    assert "high" in back.text.lower()


def test_negation_still_works_for_a_language_with_no_copula_or_articles():
    language = _language(_NO_FEATURES_SEED)
    not_entry = language.lexicon.by_gloss("not")
    result = translate_to_conlang("the mountain is not high", language, FakeLLMClient())
    assert not_entry.romanization in result.text.split()
    back = translate_to_english(result.text, result.language, FakeLLMClient())
    assert "not" in back.text.lower()


def test_coordinated_object_noun_phrases_both_render_and_round_trip():
    language = _language(_NOM_ACC_SEED)
    and_entry = language.lexicon.by_gloss("and")
    result = translate_to_conlang("I see the mountain and the river", language, FakeLLMClient())
    assert and_entry.romanization in result.text.split()
    back = translate_to_english(result.text, result.language, FakeLLMClient())
    words = back.text.lower().rstrip(".").split()
    assert "mountain" in words
    assert "river" in words
    assert "and" in words


def test_a_sentence_shape_neither_old_fixed_pattern_covered_still_round_trips():
    # 5 content words ("I", "see", "mountain", "and", "river") -- neither
    # of the two hand-written shapes translate_to_conlang used to
    # recognize (2-word predicate-adjective, 3-word SVO) covers this, the
    # exact gap the LLM-drafted plan replaces the old rigid pattern
    # matching to close.
    language = _language(_NOM_ACC_SEED)
    result = translate_to_conlang("I see the mountain and the river", language, FakeLLMClient())
    assert len(result.text.split()) >= 5
    back = translate_to_english(result.text, result.language, FakeLLMClient())
    for word in ("i", "see", "mountain", "and", "river"):
        assert word in back.text.lower()


def test_lexical_tone_sandhi_changes_not_before_a_real_falling_tone_neighbor():
    # End-to-end version of the pure tone_sandhi.apply_sandhi tests in
    # test_reference_only_symbols_and_tones.py: a real strict-Mandarin-
    # sourced generated language, translating a real sentence, actually
    # applies LexicalToneSandhiRule through the whole sentence_planner ->
    # translate_to_conlang -> tone_sandhi pipeline, not just the isolated
    # function. seed=2 -- found by searching for a seed whose own "not"
    # (real citation tone, whatever it happens to be) sits immediately
    # before a real word whose own citation tone is falling, the exact
    # environment this profile's own curated rule ("not" + falling ->
    # rising) targets. (Re-found, seed=6 -> 2, after the word-length-
    # preference/basicness trait work changed CORE_MEANINGS words' own
    # length distribution; re-found again, seed=2 -> 3, after the word-
    # formation pass's own core-lexicon planning pre-pass made every
    # eligible gloss roll `compound_likelihood` during generation itself --
    # same "seed-shift from new content" pattern documented elsewhere in
    # this project's history. Re-found again, seed=3 -> 5, after `word_
    # builder._build_onset`/`_build_coda`/`_choose_nucleus` were rewritten
    # to draw from one flat weighted pool instead of a cascade of
    # independent cluster-vs-single rolls, changing how many `rng` draws
    # each syllable consumes. Re-found again, seed=5 -> 6, after roadmap
    # section 5's syllable-border-rule lottery added a new per-language
    # `rng` draw to `generate_phonology` itself.)
    traits = TraitProfile(source_languages=("Mandarin",), source_language_strictness=1.0)
    language = generate_language("T", GenerationSpec(prompt="p", seed=6, traits=traits), FakeLLMClient())
    assert language.tone_system.lexical_sandhi  # sanity: the curated rules are actually present
    not_entry = language.lexicon.by_gloss("not")
    plan = sentence_planner.plan_sentence("the mountain is not high", language, FakeLLMClient())
    kinds = [s.kind for s in plan.slots]
    neg_index = kinds.index("negation")
    next_entry = language.lexicon.by_gloss(plan.slots[neg_index + 1].gloss)
    assert next_entry.tones[0] == ToneLevel.FALLING  # this seed's own real fixture precondition

    result = translate_to_conlang("the mountain is not high", language, FakeLLMClient())
    assert result.coined == ()
    spoken_not = result.ipa.split()[neg_index]
    assert spoken_not != not_entry.ipa  # sandhi actually changed something
    # The real rule's own target: "not" now carries a rising tone,
    # whatever its own citation tone started as (the rule only checks
    # the *following* syllable's tone, not "not"'s own).
    assert "̌" in spoken_not  # combining caron -- ToneLevel.RISING's own mark


# Yoruba's own vowel-hiatus BorderRule (roadmap section 5's second
# follow-up) fires inside a single root via word_phonology._resolve_
# vowel_hiatus (tested directly in test_word_phonology.py), but real
# Yoruba hiatus is actually a compound/phrase-boundary phenomenon --
# word_builder._build_onset never produces the bare, onset-less medial
# syllable this rule needs inside one root. So it's also wired into
# translator._compound_entry via this helper, tested directly here the
# same way test_word_phonology.py tests the engine-level passes directly.
_YORUBA_HIATUS_RULE = BorderRule(delete_first_vowel_in_hiatus=True, hiatus_elision_exception="i")


def _hiatus_language():
    """A real generated language (not a hand-built fake) with Yoruba's own
    hiatus rule spliced onto its syllable_structure -- mirrors this file's
    own ``_language`` fixture pattern of adjusting one real generated
    language via ``model_copy`` rather than constructing one from scratch."""
    language = generate_language("T", GenerationSpec(prompt="p", seed=30), FakeLLMClient())
    structure = language.syllable_structure.model_copy(update={"border_rules": (_YORUBA_HIATUS_RULE,)})
    return language.model_copy(update={"syllable_structure": structure})


def _tokenize(language, ipa):
    known = _known_symbols_for(language.phonology)
    return ipa_tokenizer.tokenize(ipa, known)


def _joined(tokens):
    return tuple(symbol + deco for symbol, deco in tokens)


def test_hiatus_elision_drops_the_first_words_final_vowel_at_a_compound_boundary():
    language = _hiatus_language()
    vowels = list(language.phonology.vowel_symbols())
    consonants = list(language.phonology.consonant_symbols())
    first_tokens = _tokenize(language, consonants[0] + vowels[0])
    second_ipa = vowels[1] + consonants[1]
    result = translator._elide_first_vowel_in_hiatus(language, random.Random(1), first_tokens, second_ipa)
    assert result == (consonants[0],)  # the trailing vowel is dropped, its own onset survives


def test_hiatus_elision_is_blocked_by_its_own_exception_vowel():
    language = _hiatus_language()
    vowels = list(language.phonology.vowel_symbols())
    consonants = list(language.phonology.consonant_symbols())
    if "i" not in vowels:
        return  # this seed's own inventory doesn't include the exception vowel -- nothing to test
    first_tokens = _tokenize(language, consonants[0] + vowels[0])
    second_ipa = "i" + consonants[1]
    result = translator._elide_first_vowel_in_hiatus(language, random.Random(1), first_tokens, second_ipa)
    assert result == _joined(first_tokens)  # unchanged: /i/ blocks elision even though both sides are vowels


def test_hiatus_elision_is_a_no_op_when_the_first_word_ends_in_a_consonant():
    language = _hiatus_language()
    vowels = list(language.phonology.vowel_symbols())
    consonants = list(language.phonology.consonant_symbols())
    first_tokens = _tokenize(language, vowels[0] + consonants[0])
    second_ipa = vowels[1] + consonants[1]
    result = translator._elide_first_vowel_in_hiatus(language, random.Random(1), first_tokens, second_ipa)
    assert result == _joined(first_tokens)  # no genuine V#V contact -- the boundary is consonant-mediated


def test_hiatus_elision_is_a_no_op_when_the_language_has_no_hiatus_rule():
    # Explicitly stripped to () rather than just using this file's own
    # _language fixture unmodified -- any generated language can land the
    # Yoruba hiatus rule via the cross-profile lottery regardless of its
    # own source(s), so an arbitrary seed isn't a reliable "no rule" case.
    language = _language(_NOM_ACC_SEED)
    structure = language.syllable_structure.model_copy(update={"border_rules": ()})
    language = language.model_copy(update={"syllable_structure": structure})
    vowels = list(language.phonology.vowel_symbols())
    consonants = list(language.phonology.consonant_symbols())
    first_tokens = _tokenize(language, consonants[0] + vowels[0])
    second_ipa = vowels[1] + consonants[1]
    result = translator._elide_first_vowel_in_hiatus(language, random.Random(1), first_tokens, second_ipa)
    assert result == _joined(first_tokens)


def test_hiatus_elision_is_a_no_op_when_the_grammar_inserts_a_compound_linker():
    language = _hiatus_language()
    linked_grammar = language.grammar.model_copy(update={"compound_linker": ("o",)})
    language = language.model_copy(update={"grammar": linked_grammar})
    vowels = list(language.phonology.vowel_symbols())
    consonants = list(language.phonology.consonant_symbols())
    first_tokens = _tokenize(language, consonants[0] + vowels[0])
    second_ipa = vowels[1] + consonants[1]
    result = translator._elide_first_vowel_in_hiatus(language, random.Random(1), first_tokens, second_ipa)
    assert result == _joined(first_tokens)  # an inserted linker means there's no genuine V#V contact to begin with
