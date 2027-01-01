"""Foreign proper names in translation: recognized as names (never coined as
ordinary words), kept as written or adapted to the language's own phonology
per the ``foreign_names`` trait, reused on later requests, and kept apart
from a same-spelled ordinary word."""

import pytest

from conlang_generator.core.lexicon import LexicalEntry, PartOfSpeech
from conlang_generator.core.spec import GenerationSpec, SeedExample
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation import phoneme_fit
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.seed_examples import resolve_seed_examples
from conlang_generator.llm.fake_client import FakeLLMClient
from conlang_generator.storage.yaml_backend import YamlLanguageRepository
from conlang_generator.translation import names
from conlang_generator.translation.sentence_planner import PlannedSlot, SentencePlan
from conlang_generator.translation.translator import _render_plan, translate_to_conlang, translate_to_english


def _language(seed=2, **spec_kwargs):
    return generate_language("T", GenerationSpec(prompt="p", seed=seed, vocabulary_size=120, **spec_kwargs), FakeLLMClient())


def test_a_name_is_kept_as_written_and_never_coined_as_an_ordinary_word():
    result = translate_to_conlang("I see Bruno", _language(foreign_names="keep"), FakeLLMClient())
    assert "Bruno" in result.text.rstrip(".").split()
    assert [(e.primary_gloss, e.notes) for e in result.coined] == [("Bruno", names.NAME_NOTE)]
    back = translate_to_english(result.text, result.language, FakeLLMClient())
    assert "Bruno" in back.text


def test_an_adapted_name_uses_only_the_languages_own_sounds_and_syllable_rules():
    language = _language(foreign_names="adapt")
    result = translate_to_conlang("I see Bruno", language, FakeLLMClient())
    entry = result.coined[0]
    inventory = set(language.phonology.all_symbols())
    from conlang_generator.generation import ipa_tokenizer

    symbols = ipa_tokenizer.symbols_only(entry.ipa, tuple(inventory))
    assert "".join(symbols) == entry.ipa  # nothing outside the inventory
    tokens = [(s, s in {v.ipa for v in language.phonology.vowels}) for s in symbols]
    assert phoneme_fit.first_problem(tokens, language.syllable_structure) is None  # phonotactically legal
    assert entry.romanization[:1].isupper()
    back = translate_to_english(result.text, result.language, FakeLLMClient())
    assert "Bruno" in back.text


@pytest.mark.slow
def test_adapting_is_deterministic_and_always_legal_across_languages_and_names():
    for seed in range(15):
        for source in ((), ("Mandarin",), ("Hawaiian",)):
            traits = TraitProfile(source_languages=source, source_language_strictness=1.0 if source else 0.0)
            language = _language(seed=seed, traits=traits)
            for name in ("Bruno", "Christopher", "Strasbourg", "Xi"):
                guess = resolve_seed_examples((SeedExample(gloss=name, form=name),), FakeLLMClient())[0].ipa
                first = phoneme_fit.fit_ipa(guess, language.phonology, language.syllable_structure)
                assert first and first == phoneme_fit.fit_ipa(guess, language.phonology, language.syllable_structure)
                from conlang_generator.generation import ipa_tokenizer

                symbols = ipa_tokenizer.symbols_only(first, tuple(language.phonology.all_symbols()))
                assert "".join(symbols) == first
                vowels = {v.ipa for v in language.phonology.vowels}
                assert phoneme_fit.first_problem([(s, s in vowels) for s in symbols], language.syllable_structure) is None


def test_the_trait_derives_from_source_languages_unless_set_explicitly():
    dutch = _language(traits=TraitProfile(source_languages=("Dutch",), source_language_strictness=0.5))
    mandarin = _language(traits=TraitProfile(source_languages=("Mandarin",), source_language_strictness=0.5))
    assert names.resolve_foreign_names(_language()) == "keep"  # nothing curated: keep
    assert names.resolve_foreign_names(dutch) == "keep"
    assert names.resolve_foreign_names(mandarin) == "adapt"
    override = _language(traits=TraitProfile(source_languages=("Mandarin",)), foreign_names="keep")
    assert names.resolve_foreign_names(override) == "keep"


def test_the_classifiers_own_reading_sits_between_the_explicit_override_and_the_vote():
    # Mandarin's own curated foreign_name_handling votes "adapt" -- the
    # classifier's requested_foreign_names overrides that vote when the
    # prompt explicitly addressed it, but an explicit spec.foreign_names
    # still wins over even that.
    mandarin = _language(traits=TraitProfile(source_languages=("Mandarin",), source_language_strictness=0.5))
    classifier_says_keep = _language(
        traits=TraitProfile(
            source_languages=("Mandarin",), source_language_strictness=0.5, requested_foreign_names="keep",
        )
    )
    assert names.resolve_foreign_names(mandarin) == "adapt"
    assert names.resolve_foreign_names(classifier_says_keep) == "keep"
    explicit_wins = _language(
        traits=TraitProfile(
            source_languages=("Mandarin",), source_language_strictness=0.5, requested_foreign_names="keep",
        ),
        foreign_names="adapt",
    )
    assert names.resolve_foreign_names(explicit_wins) == "adapt"


def test_foreign_name_source_language_weights_overrides_the_global_mix():
    # Dutch votes "keep", Mandarin votes "adapt" -- with no override, an
    # even split ties and falls back to "keep" (votes["adapt"] >
    # votes["keep"] is False on a tie); overriding the foreign-name axis
    # toward Mandarin alone flips the vote to "adapt" without touching
    # phonology's own even split.
    tied = _language(traits=TraitProfile(source_languages=("Dutch", "Mandarin"), source_language_strictness=0.5))
    assert names.resolve_foreign_names(tied) == "keep"
    leaning_mandarin = _language(
        traits=TraitProfile(
            source_languages=("Dutch", "Mandarin"),
            source_language_strictness=0.5,
            foreign_name_source_language_weights=(0.0, 1.0),
        )
    )
    assert names.resolve_foreign_names(leaning_mandarin) == "adapt"


def test_foreign_name_source_language_weights_defaults_to_a_complete_no_op():
    plain = _language(traits=TraitProfile(source_languages=("Mandarin",), source_language_strictness=0.5))
    explicit_empty = _language(
        traits=TraitProfile(
            source_languages=("Mandarin",), source_language_strictness=0.5, foreign_name_source_language_weights=(),
        )
    )
    assert names.resolve_foreign_names(plain) == names.resolve_foreign_names(explicit_empty)


def test_a_name_is_reused_not_regenerated_including_after_save_and_reload(tmp_path):
    language = _language(foreign_names="adapt")
    first = translate_to_conlang("I see Bruno", language, FakeLLMClient())
    repo = YamlLanguageRepository(tmp_path)
    repo.save(first.language)
    reloaded = repo.load(language.name)
    again = translate_to_conlang("I see Bruno", reloaded, FakeLLMClient())
    assert again.coined == () and again.text == first.text


def test_a_name_and_a_same_spelled_ordinary_word_stay_distinct():
    language = _language()
    language = language.with_new_words(
        (LexicalEntry(ipa="boat", romanization="Boat", glosses=("Boat",), pos=PartOfSpeech.NOUN, notes=names.NAME_NOTE),),
        reason="test name",
    )
    assert language.lexicon.by_gloss("canoe") is None
    result = translate_to_conlang("I see the canoe", language, FakeLLMClient())
    assert [e.primary_gloss for e in result.coined] == ["canoe"]
    word = translate_to_conlang("the boat is red", language, FakeLLMClient())
    assert "boat" in [e.primary_gloss for e in word.coined]  # the ordinary word, not the name entry


def test_a_name_slot_reuses_an_existing_ordinary_word_instead_of_coining_a_duplicate():
    # Real user-reported bug: a sentence that's just one standalone,
    # capitalized word ("Water.") gets planned by a real LLM as a "name"
    # slot (no context to tell it otherwise) -- the renderer used to
    # never check whether an ordinary word with that exact gloss already
    # existed, and coined a brand-new, completely unrelated word instead
    # of reusing it, discarding e.g. a user's own manually-edited spelling.
    language = _language()
    water = language.lexicon.by_gloss("water")
    assert water is not None
    edited = water.model_copy(update={"romanization": "Oogadamaritifrancini", "notes": "(manually edited)"})
    language = language.with_edited_entry("water", edited, reason="test manual edit")

    name_slot = PlannedSlot(kind="name", gloss="Water")
    _, rom_parts, _, gloss_parts, _ = _render_plan(SentencePlan(slots=(name_slot,)), language, FakeLLMClient(), [])
    assert rom_parts == ["Oogadamaritifrancini"]
    assert gloss_parts == ["water"]


def test_is_name_entry_survives_a_manual_edit_appending_to_notes():
    # webui/app.py's lexicon-edit endpoint appends " (manually edited)"
    # onto whatever notes an entry already had -- a genuine name's own
    # notes becomes "proper name (manually edited)", which must still
    # count as a name (the old exact-equality check broke this).
    name_entry = LexicalEntry(
        ipa="bruno", romanization="Bruno", glosses=("Bruno",), pos=PartOfSpeech.NOUN,
        notes=f"{names.NAME_NOTE} (manually edited)",
    )
    assert names.is_name_entry(name_entry)
    ordinary_entry = LexicalEntry(
        ipa="watr", romanization="watr", glosses=("water",), pos=PartOfSpeech.NOUN, notes="(manually edited)",
    )
    assert not names.is_name_entry(ordinary_entry)


def test_adapting_a_multi_word_name_adapts_each_segment_independently():
    # Real gap: "New York" has no generic descriptor to split on (unlike "Lake Baikal"), so the
    # whole two-word string used to be fitted to the language's own phonology as one literal
    # string -- one unrecognizable fused blob with no trace it was ever two words.
    language = _language(foreign_names="adapt")
    entry = names.make_name_entry(language, "New York", FakeLLMClient())
    assert " " in entry.romanization  # two independently-adapted, space-joined words
    assert " " in entry.ipa
    latin_segments = entry.romanization.split(" ")
    ipa_segments = entry.ipa.split(" ")
    assert len(latin_segments) == 2 and len(ipa_segments) == 2
    inventory = tuple(language.phonology.all_symbols())
    from conlang_generator.generation import ipa_tokenizer

    for segment, latin_segment in zip(ipa_segments, latin_segments):
        symbols = ipa_tokenizer.symbols_only(segment, inventory)
        assert "".join(symbols) == segment  # each segment alone is phonologically legal
        assert phoneme_fit.first_problem(
            [(s, s in {v.ipa for v in language.phonology.vowels}) for s in symbols], language.syllable_structure
        ) is None
        assert latin_segment[:1].isupper()  # each segment capitalized, like a real multi-word name


def test_adapting_a_single_word_name_is_unaffected_by_the_multi_word_fix():
    language = _language(foreign_names="adapt")
    entry = names.make_name_entry(language, "Bruno", FakeLLMClient())
    assert " " not in entry.romanization
    assert " " not in entry.ipa


def test_a_descriptive_word_plus_name_splits_into_an_ordinary_word_and_a_name():
    # Real user-reported bug: "Lake Baikal" passed through as one literal,
    # untranslated unit. The fake planner now splits a recognized
    # geographic descriptor ("Lake") from the specific name after it
    # ("Baikal") the same way a real LLM is now instructed to.
    language = _language()
    result = translate_to_conlang("I see Lake Baikal", language, FakeLLMClient())
    by_gloss = {t.gloss: t for t in result.tokens if t.gloss}
    assert by_gloss["lake"].coined is False or by_gloss["lake"].pos == "noun"  # the ordinary word "lake"
    assert "Baikal" in [e.primary_gloss for e in result.coined]
    # A plain single-word name is completely unaffected by the new check.
    plain = translate_to_conlang("I see Bruno", language, FakeLLMClient())
    assert "Bruno" in [e.primary_gloss for e in plain.coined]
