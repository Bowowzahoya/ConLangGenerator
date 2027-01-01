"""Orchestrates one language's generation: phonology -> romanization ->
grammar -> core lexicon, all seeded from ``spec.seed`` for reproducibility."""

from __future__ import annotations

import random
import unicodedata

from conlang_generator.core.grammar import MorphologicalType
from conlang_generator.core.language import Language
from conlang_generator.core.lexicon import LexicalEntry, Lexicon, PartOfSpeech
from conlang_generator.core.phonology import PhonotacticsForce
from conlang_generator.core.romanization import OrthographyForce, apply_grammatical_spelling
from conlang_generator.core.script import ScriptTraits
from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import PHONOLOGY_ONLY_TRAIT_FIELDS, coining_context
from conlang_generator.generation.reference_languages import resolve_axis_weights
from conlang_generator.generation import (
    grammar_gen,
    inflection_gen,
    classifier_gen,
    lexicon_gen,
    noun_class_gen,
    voice_np_gen,
    np_followups_gen,
    affix_position_gen,
    derivation_gen,
    reduplication_gen,
    morphophonology_gen,
    comparison_gen,
    paradigm_gen,
    noun_phrase_gen,
    real_words,
    phoneme_fit,
    phonology_gen,
    pronoun_gen,
    romanization_gen,
    root_pattern,
    script_gen,
    seed_examples,
    sound_change,
    subordination_gen,
    word_builder,
    word_class_gen,
)
from conlang_generator.generation.word_relations import WordRelation
from conlang_generator.llm.base import LLMClient
from conlang_generator.translation import expansion, translator


def generate_language(name: str, spec: GenerationSpec, llm_client: LLMClient) -> Language:
    rng = random.Random(spec.seed)

    # Which pregenerated meanings follow a real source-language word (word
    # strictness) is planned first, because exact copies (strictness 1.0)
    # must force their phonemes into the inventory.
    meanings = lexicon_gen.select_meanings(spec.vocabulary_size)
    real_choices = real_words.plan_real_words(spec, meanings, llm_client)
    phonology_spec = spec.model_copy(
        update={
            "seed_examples": spec.seed_examples
            + real_words.exact_seed_examples(real_choices, spec.traits.source_word_strictness)
        }
    )

    # Own independent stream (same pattern as punctuation_rng/clause_rng
    # below) so a later scoped phonology-only regeneration (DEFERRED.md's
    # "Tweaking an existing language" item 1) can re-roll just this call
    # from an edited trait without shifting any of `rng`'s own downstream
    # romanization/grammar/lexicon draws -- today, before this stream
    # split, phonology's own draws were the *first* draws `rng` itself
    # made, so anything downstream was already implicitly entangled with
    # however many draws phonology happened to consume.
    phonology_rng = random.Random(f"{spec.seed}:phonology")
    inventory, syllable_structure, tone_system, word_accent_system = phonology_gen.generate_phonology(
        phonology_rng, phonology_spec
    )
    seed_orthography = romanization_gen._seed_orthography_profile(phonology_spec.seed_examples, inventory)
    # Own independent stream (same pattern as phonology_rng above) so tuning
    # `romanization_mapping_strictness` on a *fresh* generation never shifts
    # any of `rng`'s own downstream grammar/lexicon draws (verified: that
    # stream's own sequence is byte-identical regardless of this field).
    # `regenerate_romanization` (tweaking an *already-saved* language)
    # doesn't actually depend on this split -- it re-derives romanization
    # directly from its own separate `":romanization-tweak"` stream instead
    # of replaying this function at all, the same shape
    # `regenerate_orthography` already uses.
    romanization_rng = random.Random(f"{spec.seed}:romanization")
    romanization = romanization_gen.generate_romanization(
        romanization_rng,
        inventory,
        spec.traits.source_languages,
        spec.traits.requested_orthography_style,
        spec.forced_orthography,
        spec.allow_all_caps,
        spec.traits.romanization_mapping_strictness,
        resolve_axis_weights(spec.traits.romanization_source_language_weights, spec.traits.source_language_weights),
        extra_weighted_profiles=(seed_orthography,) if seed_orthography is not None else (),
    )
    # Own independent stream (same pattern as every other follow-up pass in
    # this file) so this roll never shifts any existing seed's own grammar/
    # lexicon output downstream.
    punctuation_rng = random.Random(f"{spec.seed}:punctuation")
    romanization = romanization.model_copy(
        update={"punctuation_style": romanization_gen._roll_punctuation_style(punctuation_rng)}
    )
    script = (
        script_gen.generate_script(
            f"{spec.seed}:script", inventory, spec.forced_script_traits, spec.forced_script_grid,
        )
        if script_gen.should_generate_script(spec)
        else None
    )
    grammar = grammar_gen.generate_grammar(rng, spec)

    # `grammar.tenses` is already final (set entirely inside generate_grammar,
    # never added to afterward) -- fold any seeded non_past/present/future
    # suppletive form in now, filtered to the tense labels this language
    # actually has (these 3 fields have no hardcoded-roll counterpart, unlike
    # suppletive_past, so this is the whole of their own first assignment).
    grammar = grammar.model_copy(
        update={
            field: tuple(seed_examples.seed_suppletive_lemmas(spec.seed_examples, cell))
            for cell, field in (
                ("non_past", "suppletive_non_past"),
                ("present", "suppletive_present"),
                ("future", "suppletive_future"),
            )
            if cell in grammar.tenses
        }
    )

    if grammar.morphological_type is not MorphologicalType.ISOLATING:
        affix = word_builder.build_syllable(rng, inventory, syllable_structure)
        grammar = grammar.model_copy(update={"plural_suffix": affix})

    if grammar.uses_root_and_pattern:
        templates = root_pattern.generate_templates(rng, inventory)
        grammar = grammar.model_copy(update={"templates": templates})

    word_classes, word_class_deviation_rate = word_class_gen.generate_word_classes(
        rng, spec, inventory, syllable_structure, grammar.uses_root_and_pattern, grammar.morphological_type
    )
    grammar = grammar.model_copy(
        update={"word_classes": word_classes, "word_class_deviation_rate": word_class_deviation_rate}
    )

    case_affixes = inflection_gen.generate_case_affixes(rng, inventory, syllable_structure, grammar.cases)
    tense_affixes = inflection_gen.generate_tense_affixes(rng, inventory, syllable_structure, grammar.tenses)
    agreement_affixes = inflection_gen.generate_agreement_affixes(rng, inventory, syllable_structure)
    grammar = grammar.model_copy(
        update={"case_affixes": case_affixes, "tense_affixes": tense_affixes, "agreement_affixes": agreement_affixes}
    )

    # An independent rng stream: adding clause/number grammar must not shift
    # any draw the lexicon generation below makes from `rng`.
    clause_rng = random.Random(f"{spec.seed}:clause-grammar")
    grammar = grammar.model_copy(
        update={
            "number_affixes": inflection_gen.generate_number_affixes(clause_rng, inventory, syllable_structure),
            "mood_affixes": inflection_gen.generate_mood_affixes(clause_rng, inventory, syllable_structure),
            "question_particle": inflection_gen.generate_question_particle(clause_rng, inventory, syllable_structure),
        }
    )

    # Aspect and verbal mood: another independent stream, for the same reason.
    aspect_mood_rng = random.Random(f"{spec.seed}:aspect-mood")
    aspects = inflection_gen.roll_aspects(aspect_mood_rng)
    moods = inflection_gen.roll_moods(aspect_mood_rng)
    taken = frozenset(
        affix.suffix
        for affix in (*grammar.tense_affixes, *grammar.agreement_affixes, *grammar.mood_affixes)
    )
    aspect_affixes = inflection_gen.generate_aspect_affixes(
        aspect_mood_rng, inventory, syllable_structure, aspects, taken
    )
    verbal_mood_affixes = inflection_gen.generate_verbal_mood_affixes(
        aspect_mood_rng, inventory, syllable_structure, moods, taken | {a.suffix for a in aspect_affixes}
    )
    grammar = grammar.model_copy(
        update={
            "aspects": aspects,
            "aspect_affixes": aspect_affixes,
            "moods": moods,
            "mood_affixes": grammar.mood_affixes + verbal_mood_affixes,
        }
    )

    # Noun classes and the agreement they drive: a fourth independent stream.
    class_rng = random.Random(f"{spec.seed}:noun-class")
    noun_classes = noun_class_gen.roll_noun_classes(class_rng)
    object_agreement = noun_class_gen.roll_object_agreement(class_rng)
    taken = frozenset(
        affix.suffix
        for affix in (
            *grammar.tense_affixes, *grammar.agreement_affixes, *grammar.mood_affixes, *grammar.aspect_affixes,
        )
    )
    class_affixes, class_subject_affixes, object_affixes = noun_class_gen.generate_noun_class_grammar(
        class_rng, inventory, syllable_structure, noun_classes, object_agreement, taken
    )
    grammar = grammar.model_copy(
        update={
            "noun_classes": noun_classes,
            "class_affixes": class_affixes,
            "agreement_affixes": grammar.agreement_affixes + class_subject_affixes,
            "object_agreement": object_agreement,
            "object_agreement_affixes": object_affixes,
        }
    )

    # Noun-phrase grammar (dual, demonstratives, indefinite article,
    # possession): a fifth independent stream.
    np_rng = random.Random(f"{spec.seed}:noun-phrase")
    grammar = grammar.model_copy(
        update=noun_phrase_gen.generate_noun_phrase_grammar(np_rng, inventory, syllable_structure, grammar)
    )

    # Voice (passive/antipassive/causative): a sixth independent stream.
    voice_rng = random.Random(f"{spec.seed}:voice")
    voices = inflection_gen.roll_voices(voice_rng, grammar.alignment.value == "ergative_absolutive")
    voice_taken = frozenset(
        affix.suffix
        for affix in (
            *grammar.tense_affixes, *grammar.agreement_affixes, *grammar.mood_affixes, *grammar.aspect_affixes,
            *grammar.object_agreement_affixes,
        )
    )
    grammar = grammar.model_copy(
        update={
            "voices": voices,
            "voice_affixes": inflection_gen.generate_voice_affixes(
                voice_rng, inventory, syllable_structure, voices, voice_taken
            ),
        }
    )

    # Existential and possession-clause strategies: a seventh independent stream.
    existence_rng = random.Random(f"{spec.seed}:existence")
    grammar = grammar.model_copy(
        update={
            "existential": "verb" if existence_rng.random() < 0.45 else "copula",
            "possession_clause": "have" if existence_rng.random() < 0.55 else "dative_be",
            "negative_existential": existence_rng.random() < 0.35,
        }
    )

    # Comparison and degree marking: an eighth independent stream.
    degree_rng = random.Random(f"{spec.seed}:degree")
    strategy_roll = degree_rng.random()
    oblique = next((c for c in ("locative", "dative", "genitive") if c in grammar.cases), "")
    if strategy_roll < 0.40 or (strategy_roll < 0.70 and not oblique):
        comparative_strategy = "particle"
    elif strategy_roll < 0.70:
        comparative_strategy = "case"
    else:
        comparative_strategy = "exceed"
    comparative_marking = "affix" if degree_rng.random() < 0.5 else "word"
    superlative_marking = "affix" if degree_rng.random() < 0.5 else "word"
    degree_labels = tuple(
        label
        for label, marking in (("comparative", comparative_marking), ("superlative", superlative_marking))
        if marking == "affix"
    )
    degree_taken = frozenset(
        affix.suffix for affix in (*grammar.class_affixes, *grammar.case_affixes, *grammar.number_affixes)
    )
    grammar = grammar.model_copy(
        update={
            "comparative_strategy": comparative_strategy,
            "comparative_case": oblique if comparative_strategy == "case" else "",
            "comparative_marking": comparative_marking,
            "superlative_marking": superlative_marking,
            "degree_affixes": inflection_gen.distinct_suffixes(
                degree_rng, inventory, syllable_structure, degree_labels, degree_taken
            ),
        }
    )

    # Classifiers and the pronoun system: a ninth and tenth independent stream.
    classifier_rng = random.Random(f"{spec.seed}:classifier")
    classifier_system = classifier_gen.roll_classifier_system(classifier_rng, grammar.morphological_type)
    uses_classifiers = bool(classifier_system["uses_classifiers"])
    pronoun_rng = random.Random(f"{spec.seed}:pronoun")
    pronoun_system = pronoun_gen.roll_pronoun_system(pronoun_rng, spec.traits.social_hierarchy)
    person_suffixes = [a.suffix for a in grammar.agreement_affixes if a.label in pronoun_gen.PERSON_LABELS]
    if len(set(person_suffixes)) < len(pronoun_gen.PERSON_LABELS):
        pronoun_system["pro_drop"] = False  # dropping a pronoun needs distinct person marking on the verb
    grammar = grammar.model_copy(
        update={
            **classifier_system,
            "plural_after_numeral": False if uses_classifiers else grammar.plural_after_numeral,
            **pronoun_system,
        }
    )

    # Reflexives, reciprocals, possessive pronouns, verb number/politeness and
    # object pro-drop: a further independent stream.
    extras_rng = random.Random(f"{spec.seed}:pronoun-extras")
    extras = pronoun_gen.roll_pronoun_extras(extras_rng)
    extras_taken = frozenset(
        affix.suffix
        for affix in (
            *grammar.tense_affixes, *grammar.agreement_affixes, *grammar.mood_affixes, *grammar.aspect_affixes,
            *grammar.voice_affixes, *grammar.object_agreement_affixes, *grammar.case_affixes,
            *grammar.number_affixes, *grammar.class_affixes, *grammar.possession_affixes, *grammar.degree_affixes,
        )
    )
    voice_labels = tuple(
        label
        for label, marking in (("reflexive", extras["reflexive_marking"]), ("reciprocal", extras["reciprocal_marking"]))
        if marking == "affix"
    )
    voice_extra_affixes = inflection_gen.distinct_suffixes(
        extras_rng, inventory, syllable_structure, voice_labels, extras_taken
    )
    extras_taken = extras_taken | {a.suffix for a in voice_extra_affixes}
    person_affix_labels = (
        pronoun_gen.PERSON_LABELS if extras["possessive_pronouns"] == "affix" else ()
    ) + (("self",) if extras["reflexive_possessive"] == "affix" else ())
    person_affixes = inflection_gen.distinct_suffixes(
        extras_rng, inventory, syllable_structure, person_affix_labels, extras_taken
    )
    extras_taken = extras_taken | {a.suffix for a in person_affixes}
    verb_number_affixes = (
        inflection_gen.distinct_suffixes(extras_rng, inventory, syllable_structure, ("plural",), extras_taken)
        if extras["verb_number_agreement"]
        else ()
    )
    extras_taken = extras_taken | {a.suffix for a in verb_number_affixes}
    verb_politeness = bool(
        (grammar.honorific_you or grammar.referent_honorifics) and extras["verb_politeness_wish"]
    )
    verb_polite_affixes = (
        inflection_gen.distinct_suffixes(extras_rng, inventory, syllable_structure, ("polite",), extras_taken)
        if verb_politeness
        else ()
    )
    object_person_suffixes = [
        a.suffix for a in grammar.object_agreement_affixes if a.label in pronoun_gen.PERSON_LABELS
    ]
    object_pro_drop = bool(
        grammar.object_agreement
        and extras["object_pro_drop_wish"]
        and len(set(object_person_suffixes)) == len(pronoun_gen.PERSON_LABELS)
    )
    grammar = grammar.model_copy(
        update={
            "reflexive_marking": extras["reflexive_marking"],
            "reciprocal_marking": extras["reciprocal_marking"],
            "voices": grammar.voices + voice_labels,
            "voice_affixes": grammar.voice_affixes + voice_extra_affixes,
            "possessive_pronouns": extras["possessive_pronouns"],
            "possessor_person_affixes": person_affixes,
            "suppletive_pronoun_persons": extras["suppletive_pronoun_persons"],
            "reflexive_possessive": extras["reflexive_possessive"],
            "verb_number_agreement": extras["verb_number_agreement"],
            "verb_number_affixes": verb_number_affixes,
            "verb_politeness": verb_politeness,
            "verb_polite_affixes": verb_polite_affixes,
            "object_pro_drop": object_pro_drop,
        }
    )

    # Subordination: another independent stream.
    subordination_rng = random.Random(f"{spec.seed}:subordination")
    subordination = subordination_gen.roll_subordination(
        subordination_rng, grammar.word_order.value, grammar.postpositional
    )
    subordination_taken = frozenset(
        affix.suffix
        for affix in (
            *grammar.tense_affixes, *grammar.agreement_affixes, *grammar.mood_affixes, *grammar.aspect_affixes,
            *grammar.voice_affixes, *grammar.object_agreement_affixes, *grammar.verb_number_affixes,
            *grammar.verb_polite_affixes,
        )
    )
    followups = subordination_gen.roll_subordination_followups(subordination_rng)
    converb = bool(followups.pop("converb"))
    verb_forms = tuple(subordination["verb_forms"]) + (("converb",) if converb else ())
    grammar = grammar.model_copy(
        update={
            **subordination,
            **followups,
            "verb_forms": verb_forms,
            "verb_form_affixes": inflection_gen.distinct_suffixes(
                subordination_rng, inventory, syllable_structure, verb_forms, subordination_taken,
            ),
            # a converb-coordinating language needs the medial form
            "clause_coordination": (
                "word" if followups["clause_coordination"] == "converb" and not converb
                else followups["clause_coordination"]
            ),
        }
    )

    # Subordination follow-ups, round two: another independent stream.
    grammar = grammar.model_copy(
        update=subordination_gen.roll_subordination_followups_2(random.Random(f"{spec.seed}:subordination2"))
    )

    # Agreement follow-ups: another independent stream.
    agreement_rng = random.Random(f"{spec.seed}:agreement")
    agreement_extras = noun_class_gen.roll_agreement_extras(agreement_rng)
    class_marking = agreement_extras["class_marking"] if grammar.noun_classes else "none"
    marker_taken = frozenset(
        affix.suffix
        for affix in (*grammar.class_affixes, *grammar.case_affixes, *grammar.number_affixes)
    )
    if class_marking == "suffix":
        class_marker_affixes = inflection_gen.distinct_suffixes(
            agreement_rng, inventory, syllable_structure, tuple(grammar.noun_classes), marker_taken
        )
    elif class_marking == "prefix":
        class_marker_affixes = noun_class_gen.generate_class_prefixes(
            agreement_rng, inventory, syllable_structure, tuple(grammar.noun_classes)
        )
    else:
        class_marker_affixes = ()
    grammar = grammar.model_copy(
        update={
            "noun_class_assignment": agreement_extras["noun_class_assignment"] if grammar.noun_classes else "hash",
            "class_marking": class_marking,
            "class_marker_affixes": class_marker_affixes,
            "class_agreement_targets": agreement_extras["class_agreement_targets"],
            "number_agreement_targets": agreement_extras["number_agreement_targets"],
            "case_agreement_targets": agreement_extras["case_agreement_targets"],
        }
    )

    # Aspect/mood follow-ups: evidentials, negation strategy, prohibitive,
    # periphrastic labels -- another independent stream.
    followup_rng = random.Random(f"{spec.seed}:aspect-followups")
    followups = inflection_gen.roll_aspect_followups(followup_rng, grammar, spec.traits.evidentiality_culture)
    taken = frozenset(
        affix.suffix
        for name in inflection_gen._VERB_SUFFIX_FIELDS
        for affix in getattr(grammar, name)
    )
    evidential_affixes = inflection_gen.distinct_suffixes(
        followup_rng, inventory, syllable_structure, tuple(followups["evidentials"]), taken
    )
    negative_affixes = (
        inflection_gen.distinct_suffixes(
            followup_rng, inventory, syllable_structure, ("negative",),
            taken | {a.suffix for a in evidential_affixes},
        )
        if followups["negation_strategy"] in ("affix", "both")
        else ()
    )
    connegative_affixes = (
        inflection_gen.distinct_suffixes(
            followup_rng, inventory, syllable_structure, ("connegative",),
            taken | {a.suffix for a in evidential_affixes} | {a.suffix for a in negative_affixes},
        )
        if followups["negation_strategy"] == "negative_verb"
        else ()
    )
    prohibitive_affixes = (
        inflection_gen.distinct_suffixes(
            followup_rng, inventory, syllable_structure, ("prohibitive",),
            taken | {a.suffix for a in (*evidential_affixes, *negative_affixes, *connegative_affixes)},
        )
        if followups["prohibitive"]
        else ()
    )
    # Whether a periphrastic auxiliary agrees with the subject: its own
    # independent stream, not a further draw on `followup_rng` above, since
    # that rng is still reused below for the evidential/negative/prohibitive
    # suffixes -- an extra draw here would shift those for every seed.
    auxiliary_agreement = random.Random(f"{spec.seed}:auxiliary-agreement").random() < 0.35
    grammar = grammar.model_copy(
        update={
            "evidentials": followups["evidentials"],
            "evidential_affixes": evidential_affixes,
            "negation_strategy": followups["negation_strategy"],
            "verb_negative_affixes": negative_affixes,
            "connegative_affixes": connegative_affixes,
            "mood_affixes": grammar.mood_affixes + prohibitive_affixes,
            "periphrastic_labels": followups["periphrastic_labels"],
            "auxiliary_position": followups["auxiliary_position"],
            "auxiliary_agreement": auxiliary_agreement,
        }
    )
    # Voice and noun-phrase follow-ups: one more independent stream.
    vnp_rng = random.Random(f"{spec.seed}:voice-np-followups")
    vnp = voice_np_gen.roll_followups(vnp_rng, grammar)
    vnp_taken = frozenset(
        affix.suffix
        for name in (*inflection_gen._VERB_SUFFIX_FIELDS, *inflection_gen._NOUN_SUFFIX_FIELDS)
        for affix in getattr(grammar, name)
    )
    vnp_voice_affixes = inflection_gen.distinct_suffixes(
        vnp_rng, inventory, syllable_structure, tuple(vnp["voices"]), vnp_taken
    )
    vnp_number_affixes = inflection_gen.distinct_suffixes(
        vnp_rng, inventory, syllable_structure, tuple(vnp["numbers"]), vnp_taken | {a.suffix for a in vnp_voice_affixes}
    )
    vnp_case_affixes = inflection_gen.distinct_suffixes(
        vnp_rng, inventory, syllable_structure, tuple(vnp["cases"]),
        vnp_taken | {a.suffix for a in (*vnp_voice_affixes, *vnp_number_affixes)},
    )
    grammar = grammar.model_copy(
        update={
            "voices": grammar.voices + tuple(vnp["voices"]),
            "voice_affixes": grammar.voice_affixes + vnp_voice_affixes,
            "number_affixes": grammar.number_affixes + vnp_number_affixes,
            "cases": grammar.cases + tuple(vnp["cases"]),
            "case_affixes": grammar.case_affixes + vnp_case_affixes,
            "passive_agreement": vnp["passive_agreement"],
            "passive_agent": vnp["passive_agent"],
            "adposition_case_strategy": vnp["adposition_case_strategy"],
            "suppletive_plurals": vnp["suppletive_plurals"] + tuple(
                g for g in seed_examples.seed_suppletive_lemmas(spec.seed_examples, "plural")
                if g not in vnp["suppletive_plurals"]
            ),
            "suppletive_degrees": vnp["suppletive_degrees"] + tuple(
                g for g in (
                    seed_examples.seed_suppletive_lemmas(spec.seed_examples, "comparative")
                    + seed_examples.seed_suppletive_lemmas(spec.seed_examples, "superlative")
                )
                if g not in vnp["suppletive_degrees"]
            ),
            "inalienable_possession": vnp["inalienable_possession"],
            "has_serial_verbs": vnp["has_serial_verbs"],
            "serial_result_verbs": vnp["serial_result_verbs"],
            "serial_directional_verbs": vnp["serial_directional_verbs"],
        }
    )
    # Deduplicates a lemma seeded for both degree cells, since
    # suppletive_degrees doesn't distinguish which of the two it has.
    grammar = grammar.model_copy(
        update={"suppletive_degrees": tuple(dict.fromkeys(grammar.suppletive_degrees))}
    )

    seed_entries = tuple(
        LexicalEntry(
            ipa=example.ipa,
            # The user's own spelling, verbatim -- not reconstructed from
            # `example.ipa` via the scheme. A seed word's IPA is often
            # itself an approximation (e.g. this project doesn't model
            # diphthongs, so a real diphthong gets collapsed to its nearest
            # monophthong), so rule-based reconstruction can never recover
            # the real spelling even in principle; `form` already has it.
            romanization=unicodedata.normalize("NFC", example.form),
            glosses=(example.gloss,),
            pos=example.pos or PartOfSpeech.NOUN,
            notes="seed word",
        )
        for example in spec.seed_examples
    )
    seed_entries = seed_entries + seed_examples.seed_suppletive_entries(spec.seed_examples)
    real_entries = real_words.build_real_entries(
        real_choices, spec.traits.source_word_strictness, spec.seed, inventory, syllable_structure, romanization,
        tone_system,
    )
    seed_entries = seed_entries + real_entries
    seeded_glosses = {example.gloss.lower() for example in spec.seed_examples} | {
        entry.primary_gloss.lower() for entry in real_entries
    }

    def build_core_pending(gloss: str, pos: PartOfSpeech) -> lexicon_gen.PendingWord | LexicalEntry:
        if grammar.uses_root_and_pattern and pos in root_pattern.TEMPLATIC_POS:
            return root_pattern.build_pending_templatic_word(
                rng,
                inventory,
                grammar.templates,
                romanization,
                gloss,
                pos,
                structure=syllable_structure,
                source_languages=spec.traits.source_languages,
                strictness=spec.traits.source_language_strictness,
                word_accent_system=word_accent_system,
                word_classes=grammar.word_classes,
                word_class_deviation_rate=grammar.word_class_deviation_rate,
            )
        return lexicon_gen.build_pending_word(
            rng,
            inventory,
            syllable_structure,
            tone_system,
            word_accent_system,
            romanization,
            gloss,
            pos,
            source_languages=spec.traits.source_languages,
            strictness=spec.traits.source_language_strictness,
            word_classes=grammar.word_classes,
            word_class_deviation_rate=grammar.word_class_deviation_rate,
            word_length_preference=spec.traits.word_length_preference,
            vowel_reduction_affinity=spec.traits.vowel_reduction_affinity,
            source_language_weights=resolve_axis_weights(
                spec.traits.syllable_splice_source_language_weights, spec.traits.source_language_weights
            ),
            syllable_splice_rate=spec.traits.syllable_splice_rate,
            syllable_splice_deviation_rate=spec.traits.syllable_splice_deviation_rate,
            syllable_border_strictness=spec.traits.syllable_border_strictness,
            identical_consonant_avoidance=spec.traits.identical_consonant_avoidance,
            homorganic_boundary_avoidance=spec.traits.homorganic_boundary_avoidance,
            seed_examples=spec.seed_examples,
            examples_source_weight=spec.traits.examples_source_weight,
        )

    def normalized_form(romanization_str: str) -> str:
        return unicodedata.normalize("NFC", romanization_str).lower()

    known_forms = {normalized_form(entry.romanization) for entry in seed_entries}

    # Derivation and compounding rolled here, well before its own later position below (own
    # independent rng stream -- `random.Random(f"{spec.seed}:derivation")`, untouched by anything
    # else, so moving *when* it's called changes nothing else's draw sequence) -- `traits.compound_
    # likelihood`'s own word-formation pre-pass right below needs `grammar.derivations`/`compounding`
    # to already exist, since (unlike translation-time coinage) there is no later point to roll them
    # at before the core lexicon itself is built.
    grammar = grammar.model_copy(
        update=derivation_gen.roll_derivation(
            random.Random(f"{spec.seed}:derivation"), grammar, inventory, syllable_structure, romanization
        )
    )

    eligible_meanings = []
    for gloss, pos in meanings:
        if gloss.lower() in seeded_glosses:
            continue
        gate_attr = lexicon_gen.CONDITIONAL_MEANINGS.get(gloss)
        if gate_attr is not None and not getattr(grammar, gate_attr):
            continue
        eligible_meanings.append((gloss, pos))

    # Planning pre-pass for `traits.compound_likelihood` (see `derivation_gen`'s own word-formation
    # docstring): decide *before* the batch build below which glosses are plain roots (the existing,
    # unchanged path) versus realized as a compound/derivation/ablaut of another gloss -- there is no
    # incrementally-growing lexicon to look up a sibling against inside `build_and_pick` itself (it
    # builds every word in one batch), so related words get their own, separate assembly pass further
    # down, once the plain-root subset actually exists to be looked up.
    plain_meanings: list[tuple[str, PartOfSpeech]] = []
    related_meanings: list[tuple[str, PartOfSpeech, WordRelation]] = []
    for gloss, pos in eligible_meanings:
        gloss_key = gloss.lower()
        relation = None
        if pos in (PartOfSpeech.NOUN, PartOfSpeech.VERB, PartOfSpeech.ADJECTIVE) and derivation_gen.should_attempt_word_formation(
            rng, spec.traits.compound_likelihood, pos, gloss_key in lexicon_gen._CORE_MEANING_GLOSSES,
        ):
            relation = derivation_gen.relation_for(gloss_key, pos, spec.word_formation, llm_client, spec.word_selection_model)
        if relation is not None:
            related_meanings.append((gloss, pos, relation))
        else:
            plain_meanings.append((gloss, pos))

    def build_and_pick(meanings: list[tuple[str, PartOfSpeech]], use_llm: bool) -> list[LexicalEntry]:
        # Build every word's candidate pool (algorithmic), then make every
        # pick at once -- one batched LLM request when word_selection is
        # "llm" (instead of one call per word), or a plain seeded pick, with
        # no LLM call at all, otherwise.
        built = [build_core_pending(gloss, pos) for gloss, pos in meanings]
        pending_words = [item for item in built if isinstance(item, lexicon_gen.PendingWord)]
        if use_llm and spec.word_selection == "llm":
            chosen_candidates = lexicon_gen.choose_best_candidates_batch(
                pending_words, llm_client, name, coining_context(spec.traits), spec.word_selection_model
            )
        else:
            chosen_candidates = [
                lexicon_gen.resolve_candidate(
                    rng, pw.candidates, pw.gloss, pw.pos, llm_client, name, coining_context(spec.traits),
                    "algorithmic", spec.word_selection_model,
                )
                for pw in pending_words
            ]
        chosen_iter = iter(chosen_candidates)
        return [item if isinstance(item, LexicalEntry) else item.finish(next(chosen_iter)) for item in built]

    generated_entries = build_and_pick(plain_meanings, use_llm=True)

    # Retry a romanization collision with a word already placed in this
    # lexicon (same discipline as translation.expansion.coin_word), since
    # Lexicon.by_form returns only the first match and a homograph would
    # make the other word unreachable via it. Retries re-pick every still-
    # colliding word together and never call the LLM (an aesthetic pick
    # is pointless when the point is just to avoid a clash); after 20
    # rounds a still-colliding word is accepted as-is.
    unresolved: list[int] = []
    for index, entry in enumerate(generated_entries):
        if normalized_form(entry.romanization) in known_forms:
            unresolved.append(index)
        else:
            known_forms.add(normalized_form(entry.romanization))
    for _ in range(20):
        if not unresolved:
            break
        retried = build_and_pick([plain_meanings[i] for i in unresolved], use_llm=False)
        still_colliding: list[int] = []
        for index, entry in zip(unresolved, retried):
            generated_entries[index] = entry
            if normalized_form(entry.romanization) in known_forms:
                still_colliding.append(index)
            else:
                known_forms.add(normalized_form(entry.romanization))
        unresolved = still_colliding
    for index in unresolved:
        known_forms.add(normalized_form(generated_entries[index].romanization))
    generated_entries = tuple(generated_entries)

    if related_meanings:
        # Assembly pass for the compound/derived/ablaut subset flagged above -- the plain-root
        # lexicon now exists to look siblings up against, so build a real (temporary) `Language`
        # around it and reuse `translation.translator`'s own word-formation builders (the one place
        # `generation.generator` depends on `translation.translator` rather than the other way
        # around, since this is genuinely shared logic -- see `translator._build_from_relation`'s
        # own docstring). Resolved in dependency-respecting rounds (a related gloss may itself be
        # another related gloss's own component), not a single linear pass.
        interim_language = Language(
            name=name, spec=spec, phonology=inventory, syllable_structure=syllable_structure,
            tone_system=tone_system, word_accent=word_accent_system, romanization=romanization,
            grammar=grammar, lexicon=Lexicon(entries=seed_entries + generated_entries),
        )
        coined: list[LexicalEntry] = []
        pending = list(related_meanings)
        progressed = True
        while pending and progressed:
            progressed = False
            still_pending = []
            for gloss, pos, relation in pending:
                if interim_language.lexicon.by_gloss(gloss) is not None:
                    continue  # already resolved as an earlier sibling's own recursive component
                built = translator._build_from_relation(
                    interim_language, gloss, pos, relation, coined, llm_client, spec.word_selection_model, depth=2,
                )
                if built is not None:
                    interim_language, _entry = built
                    progressed = True
                else:
                    still_pending.append((gloss, pos, relation))
            pending = still_pending
        # Never silently dropped: anything left over (a rule mismatch, a spelling collision, a
        # component that itself never resolved) is coined as its own plain root instead.
        for gloss, pos, _relation in pending:
            if interim_language.lexicon.by_gloss(gloss) is not None:
                continue
            entry = expansion.coin_word(interim_language, gloss, pos, llm_client)
            interim_language = interim_language.with_new_words(
                (entry,), reason=f"coined '{entry.romanization}' for '{gloss}' (word-formation fallback)",
            )
        generated_entries = generated_entries + interim_language.lexicon.entries[len(seed_entries) + len(generated_entries):]

    # The question particle is a free word: re-roll it (own rng stream) if it
    # spells the same as a lexicon word, so it can be told apart on decoding.
    particle = grammar.question_particle
    for _ in range(50):
        if normalized_form(romanization.apply(particle)) not in known_forms:
            break
        particle = inflection_gen.generate_question_particle(clause_rng, inventory, syllable_structure)
    grammar = grammar.model_copy(update={"question_particle": particle})
    # Likewise the possessive particle (also distinct from the question particle).
    possessive = grammar.possessive_particle
    if possessive:
        taken_forms = known_forms | {normalized_form(romanization.apply(particle))}
        for _ in range(50):
            if normalized_form(romanization.apply(possessive)) not in taken_forms:
                break
            possessive = inflection_gen.generate_question_particle(np_rng, inventory, syllable_structure)
        grammar = grammar.model_copy(update={"possessive_particle": possessive})

    # Topic particle ("as for X, ..."): own independent rng stream, rolled
    # here rather than a dedicated roll_* module since it's a single
    # boolean-shaped draw, the same weight class as the particles above.
    topic_rng = random.Random(f"{spec.seed}:topic")
    topic = (
        inflection_gen.generate_question_particle(topic_rng, inventory, syllable_structure)
        if topic_rng.random() < 0.4 else ""
    )
    if topic:
        taken_forms = known_forms | {normalized_form(romanization.apply(particle))} | (
            {normalized_form(romanization.apply(possessive))} if possessive else set()
        )
        for _ in range(50):
            if normalized_form(romanization.apply(topic)) not in taken_forms:
                break
            topic = inflection_gen.generate_question_particle(topic_rng, inventory, syllable_structure)
    grammar = grammar.model_copy(update={"topic_particle": topic})

    # Quotative particle (a speech-verb complement clause's own marker):
    # own independent rng stream, same shape as the topic particle above.
    quotative_rng = random.Random(f"{spec.seed}:quotative")
    quotative = (
        inflection_gen.generate_question_particle(quotative_rng, inventory, syllable_structure)
        if quotative_rng.random() < 0.4 else ""
    )
    if quotative:
        taken_forms = (
            known_forms | {normalized_form(romanization.apply(particle))}
            | ({normalized_form(romanization.apply(possessive))} if possessive else set())
            | ({normalized_form(romanization.apply(topic))} if topic else set())
        )
        for _ in range(50):
            if normalized_form(romanization.apply(quotative)) not in taken_forms:
                break
            quotative = inflection_gen.generate_question_particle(quotative_rng, inventory, syllable_structure)
    grammar = grammar.model_copy(update={"quotative_particle": quotative})

    # Noun-phrase follow-ups, round two (own stream).
    np2 = np_followups_gen.roll_followups(random.Random(f"{spec.seed}:np-followups-2"), grammar)
    article_source = np2["article_source"]
    entries_now = list(seed_entries + generated_entries)
    if article_source == "demonstrative":
        the = next((i for i, e in enumerate(entries_now) if e.primary_gloss == "the"), None)
        that = next((e for e in entries_now if e.primary_gloss == "that"), None)
        derived = (
            np_followups_gen.derive_article_ipa(that.ipa, inventory)
            if that is not None and the is not None
            else None
        )
        if derived is not None:
            spelled = apply_grammatical_spelling(romanization, romanization.apply(derived), PartOfSpeech.PARTICLE)
            others = {normalized_form(e.romanization) for i, e in enumerate(entries_now) if i != the}
            if normalized_form(spelled) not in others:
                entries_now[the] = entries_now[the].model_copy(
                    update={"ipa": derived, "romanization": spelled, "tones": tuple(that.tones[:1])}
                )
            else:
                derived = None
        if derived is None:
            article_source = "own"
    grammar = grammar.model_copy(
        update={
            "suppletive_pronoun_case_limits": np2["suppletive_pronoun_case_limits"],
            "adjective_placement": np2["adjective_placement"],
            "adjective_before_classes": np2["adjective_before_classes"],
            "adjective_stack_order": np2["adjective_stack_order"],
            "adjective_stack_linker": np2["adjective_stack_linker"],
            "article_source": article_source,
            "has_specific_article": np2["has_specific_article"],
        }
    )

    # Noun-phrase follow-ups, round three (own stream).
    np3_rng = random.Random(f"{spec.seed}:np-followups-3")
    np3 = np_followups_gen.roll_round_three(np3_rng, grammar, spec.traits.spatial_reference)
    np3_taken = frozenset(
        affix.suffix
        for name in (*inflection_gen._VERB_SUFFIX_FIELDS, *inflection_gen._NOUN_SUFFIX_FIELDS)
        for affix in getattr(grammar, name)
    )
    np3_case_affixes = inflection_gen.distinct_suffixes(
        np3_rng, inventory, syllable_structure, tuple(np3["cases"]), np3_taken
    )
    entries_now = list(entries_now)
    grammar = grammar.model_copy(
        update={
            "cases": grammar.cases + tuple(np3["cases"]),
            "case_affixes": grammar.case_affixes + np3_case_affixes,
            "classifier_with_adjective": np3["classifier_with_adjective"],
            "drop_measure_of": np3["drop_measure_of"],
            "possessive_word_persons": np3["possessive_word_persons"],
            "suppletive_past": np3["suppletive_past"] + tuple(
                g for g in seed_examples.seed_suppletive_lemmas(spec.seed_examples, "past")
                if g not in np3["suppletive_past"]
            ),
            "deictic_articles": np3["deictic_articles"],
            "demonstrative_doubling": np3["demonstrative_doubling"],
        }
    )

    # `grammar.cases` is now final -- fold any seeded pronoun-case
    # suppletive form in, but only for a case this language actually has
    # (a case seeded for a language without it is caught by seed_examples.
    # unused_suppletive_form_warnings instead, never folded in here).
    seeded_persons_by_cell: dict[str, set[str]] = {}
    for cell in ("accusative", "ergative", "genitive", "dative", "locative"):
        if cell not in grammar.cases:
            continue
        for lemma in seed_examples.seed_suppletive_lemmas(spec.seed_examples, cell):
            person = pronoun_gen.person_label(lemma)
            if person is not None:
                seeded_persons_by_cell.setdefault(person, set()).add(cell)
    if seeded_persons_by_cell:
        existing_limits = dict(grammar.suppletive_pronoun_case_limits)
        updated_limits = dict(existing_limits)
        for person, cells in seeded_persons_by_cell.items():
            if person in existing_limits:
                # Already restricted to a subset of cases -- widen it so the
                # seeded case is included too, without disturbing the rest.
                updated_limits[person] = tuple(sorted(set(existing_limits[person]) | cells))
            elif person not in grammar.suppletive_pronoun_persons:
                # Newly suppletive because of seeding -- restrict to just the
                # seeded case(s), so an unseeded case of this person still
                # takes the ordinary case suffix instead of silently becoming
                # "suppletive" with no pre-created word of its own.
                updated_limits[person] = tuple(sorted(cells))
            # else: already unrestricted-suppletive for every case -- leave
            # it that way, widening nothing (narrowing it here would take
            # away pre-existing, unseeded suppletive behavior).
        new_persons = tuple(p for p in seeded_persons_by_cell if p not in grammar.suppletive_pronoun_persons)
        grammar = grammar.model_copy(
            update={
                "suppletive_pronoun_persons": grammar.suppletive_pronoun_persons + new_persons,
                "suppletive_pronoun_case_limits": tuple(sorted(updated_limits.items())),
            }
        )

    # Comparison follow-ups (own stream), once the cases are final.
    cmp_rng = random.Random(f"{spec.seed}:comparison-followups")
    cmp = comparison_gen.roll_followups(cmp_rng, grammar)
    cmp_labels = tuple(
        label
        for label, marking in (
            ("equative", cmp["equative_marking"]), ("excessive", cmp["excessive_marking"]),
            ("elative", cmp["elative_marking"]), ("sufficiency", cmp["sufficiency_marking"]),
            ("comparative_negative", comparative_marking), ("superlative_negative", superlative_marking),
        )
        if marking == "affix"
    )
    cmp_taken = frozenset(
        affix.suffix
        for name in (*inflection_gen._MODIFIER_SUFFIX_FIELDS, *inflection_gen._NOUN_SUFFIX_FIELDS)
        for affix in getattr(grammar, name)
    )
    grammar = grammar.model_copy(
        update={
            "comparative_strategy": cmp["comparative_strategy"],
            "comparative_case": cmp["comparative_case"],
            "equative_marking": cmp["equative_marking"],
            "excessive_marking": cmp["excessive_marking"],
            "elative_marking": cmp["elative_marking"],
            "sufficiency_marking": cmp["sufficiency_marking"],
            "adverb_degree": cmp["adverb_degree"],
            "equative_standard_case": cmp["equative_standard_case"],
            "degree_affixes": grammar.degree_affixes
            + inflection_gen.distinct_suffixes(
                cmp_rng, inventory, syllable_structure, cmp_labels, cmp_taken | {a.suffix for a in grammar.degree_affixes}
            ),
        }
    )

    # Last, once every inflectional affix exists: no two labels of a paradigm may spell alike.
    # The concatenation-collision pass only runs here (not in the second call
    # below): a paradigm override drawn just after this checks its own
    # suffix against this call's output, and affix_position_gen (next) only
    # reshapes an override to match a *repositioned* field, never
    # revalidates one against a further suffix redraw -- so a second
    # concatenation-driven redraw after paradigms are drawn could silently
    # make an already-built override collide (a real, once-observed case).
    grammar = inflection_gen.resolve_collisions(
        random.Random(f"{spec.seed}:distinct-suffixes"), inventory, syllable_structure, grammar, romanization
    )
    # Inflection classes and irregular lexemes, once the affixes are final (own stream, drawn last).
    grammar = grammar.model_copy(
        update=paradigm_gen.roll_paradigms(
            random.Random(f"{spec.seed}:paradigms"), grammar, inventory, syllable_structure, romanization
        )
    )
    # Where the affixes sit (prefix, circumfix, infix), last, from its own stream.
    grammar = affix_position_gen.roll_and_apply(
        random.Random(f"{spec.seed}:affix-positions"), grammar, inventory, syllable_structure
    )
    grammar = inflection_gen.resolve_collisions(
        random.Random(f"{spec.seed}:distinct-affixes"), inventory, syllable_structure, grammar, romanization,
        check_concatenations=False,
    )
    # Vowel harmony, boundary rules and mutation, last (own stream).
    grammar = grammar.model_copy(
        update=morphophonology_gen.roll_morphophonology(
            random.Random(f"{spec.seed}:morphophonology"), grammar, inventory
        )
    )
    # Root-and-pattern inflection and reduplication (own streams), before the derivation roll (its rules name templates).
    pattern_cells = root_pattern.roll_patterns(random.Random(f"{spec.seed}:patterns"), grammar, inventory)
    grammar = grammar.model_copy(update={"pattern_cells": pattern_cells})
    grammar = grammar.model_copy(
        update={"reduplications": reduplication_gen.roll_reduplication(random.Random(f"{spec.seed}:reduplication"), grammar)}
    )
    return Language(
        name=name,
        spec=spec,
        phonology=inventory,
        syllable_structure=syllable_structure,
        tone_system=tone_system,
        word_accent=word_accent_system,
        romanization=romanization,
        script=script,
        grammar=grammar,
        lexicon=Lexicon(entries=tuple(entries_now)),
        history=("generated core language",),
    )


def resolve_evolve_years(spec: GenerationSpec) -> int:
    """Explicit ``spec.evolve_years`` wins (``0`` meaning none); otherwise the
    time depth the prompt classifier inferred; otherwise ``0``."""
    years = spec.evolve_years if spec.evolve_years is not None else spec.traits.time_depth_years
    return max(0, years or 0)


def generate_evolved_language(name: str, spec: GenerationSpec, llm_client: LLMClient) -> Language:
    """``generate_language`` followed by ``resolve_evolve_years`` years of
    sound change (``sound_change.evolve_language``) when that is positive --
    e.g. "Dutch evolved forward 200 years": real Dutch words (word
    strictness), then two centuries of change. The result keeps the caller's
    own settings (word selection, vocabulary size, foreign names, ...) and
    records both steps in its history."""
    base = generate_language(name, spec, llm_client)
    years = resolve_evolve_years(spec)
    if years <= 0:
        return base
    evolved = sound_change.evolve_language(
        name, base, years, spec.traits, spec.seed, forced_orthography=spec.forced_orthography
    )
    kept_spec = evolved.spec.model_copy(
        update={
            "prompt": spec.prompt,
            "word_selection": spec.word_selection,
            "classifier_model": spec.classifier_model,
            "word_selection_model": spec.word_selection_model,
            "vocabulary_size": spec.vocabulary_size,
            "foreign_names": spec.foreign_names,
            "evolve_years": years,
            "force_tonal": spec.force_tonal,
            "forced_orthography": spec.forced_orthography,
            "allow_all_caps": spec.allow_all_caps,
        }
    )
    # Evolution overwrites each entry's note with its orthography path; keep
    # the real-word provenance (unless the word was replaced by a new one).
    carried = tuple(
        new.model_copy(update={"notes": f"{old.notes}; {new.notes}"})
        if old.notes.startswith("real") and "replaced" not in new.notes
        else new
        for old, new in zip(base.lexicon.entries, evolved.lexicon.entries)
    )
    lexicon = evolved.lexicon.model_copy(update={"entries": carried})
    return evolved.model_copy(update={"spec": kept_spec, "lexicon": lexicon})


def regenerate_phonology(
    name: str, language: Language, trait_overrides: dict[str, float], llm_client: LLMClient,
    forced_phonotactics: PhonotacticsForce | None = None,
) -> Language:
    """Re-rolls ``language``'s own phonology from ``trait_overrides`` (a
    dict of trait name -> new value, keys restricted to
    ``PHONOLOGY_ONLY_TRAIT_FIELDS`` -- see that constant's own docstring
    for exactly why those three and not others) -- "Tweaking an existing
    language" item 2 (``docs/DEFERRED.md``). Raises ``ValueError`` for any
    key outside that allowlist, rather than silently ignoring it or
    letting it quietly also shift grammar; a grammar-affecting trait has
    no equivalent regeneration path yet (item 8).

    ``forced_phonotactics``, when given, *replaces* (not merges with)
    ``language.spec``'s own existing value outright -- the CLI's own
    ``--force-onset-exclude``/``--force-coda-frequency`` flags are the
    only caller that ever passes one, and they're meant to fully
    describe the desired override each time, the same "explicit always
    wins outright, no silent accumulation across tweaks" precedent
    every other forced_* field in this project already follows. Left at
    its default ``None``, the base language's own existing
    ``forced_phonotactics`` (its default empty no-op, if it was never
    set) carries over completely unchanged, exactly like every other
    ``GenerationSpec`` field this function doesn't explicitly touch.

    Implementation is simpler than the original plan sketch: rather than
    a bespoke function that manually re-derives phonology/romanization/
    script while hand-copying `language.grammar` across unchanged, this
    just builds an edited `GenerationSpec` (same seed, same everything
    else, only `traits` updated) and calls `generate_language` on it
    again outright. That's sound specifically *because* of item 1 (this
    module's own phonology stream is independent of the shared one
    grammar/lexicon draw from) plus the fact that none of the three
    allowed trait fields are read anywhere outside `phonology_gen.py` in
    the fresh-generation path (confirmed by grepping every module under
    `generation/`, not assumed) -- so `generate_language`'s own grammar
    roll is guaranteed to reproduce byte-identical typological choices
    (word order, alignment, cases, tenses, morphology type, ...), while
    phonology, romanization, script, and the lexicon's own concrete
    spellings (built from the new phonology) all come out freshly
    rolled. This *is* "regenerate words" mode (item 3) already, for
    free -- "reuse old words, adapted" (item 4) is a separate, smaller
    function layered on top of this one's own output.

    Known v1 limitation, not yet handled: if ``language.spec.evolve_years``
    was set (the base language was itself produced via
    ``generate_evolved_language``), that evolution is not re-applied here
    -- this calls ``generate_language`` directly, not the evolved
    variant. Documented rather than silently wrong; revisit if a tweaked,
    previously-evolved language turns out to be a real need."""
    unknown = set(trait_overrides) - set(PHONOLOGY_ONLY_TRAIT_FIELDS)
    if unknown:
        raise ValueError(
            "regenerate_phonology only accepts phonology-only trait overrides "
            f"({', '.join(PHONOLOGY_ONLY_TRAIT_FIELDS)}), got: {', '.join(sorted(unknown))}"
        )
    new_traits = language.spec.traits.model_copy(update=trait_overrides)
    spec_updates: dict[str, object] = {"traits": new_traits}
    if forced_phonotactics is not None:
        spec_updates["forced_phonotactics"] = forced_phonotactics
    new_spec = language.spec.model_copy(update=spec_updates)
    regenerated = generate_language(name, new_spec, llm_client)
    overrides_text = ", ".join(f"{k}={v}" for k, v in trait_overrides.items())
    reason = f"tweaked phonology from '{language.name}' ({language.slug}): {overrides_text}"
    return regenerated.model_copy(update={"history": language.history + (reason,)})


def regenerate_phonology_adapt_words(
    name: str, language: Language, trait_overrides: dict[str, float], llm_client: LLMClient,
    forced_phonotactics: PhonotacticsForce | None = None,
) -> Language:
    """Like ``regenerate_phonology`` (same validation, same "grammar
    stays typologically identical" guarantee), except each of
    ``language``'s own existing lexicon entries is *adapted* to the
    newly rolled phonology instead of being recoined from scratch --
    "Tweaking an existing language" item 4 (``docs/DEFERRED.md``),
    "reuse old words, adapted" mode, layered on top of
    ``regenerate_phonology``'s own output (that function's own freshly-
    coined lexicon -- "regenerate words" mode, item 3 -- is simply
    discarded here in favor of this one).

    ``phoneme_fit.fit_ipa`` (built for adapting a foreign proper name/
    deviating a real source-language word -- ``translation.names``/
    ``generation.real_words``) does the real work: nearest-surviving-
    sound substitution plus syllable-structure repair, against the
    freshly rolled inventory/syllable structure, so each resulting word
    stays traceably "based on" its own previous form (same affix/root
    shape, nearest surviving sounds) rather than being a different,
    unrelated word. Romanization is then re-derived from the adapted
    IPA via the freshly rolled ``RomanizationScheme`` (the same
    ``apply`` + ``apply_grammatical_spelling`` pairing fresh coinage
    itself already uses). Every other field (``glosses``/``pos``/
    ``root``/``word_class``/``notes``/``real_word``) carries over
    unchanged -- only pronunciation and spelling are re-derived.

    Known v1 limitation: ``fit_ipa`` only ever fits the *segmental*
    (consonant/vowel) shape -- it already strips stress, word-accent,
    and tone marks for its other two existing callers, not a new gap
    introduced here. Every adapted entry's own ``tones`` is cleared to
    ``()`` to match (rather than silently leaving a stale tone reading
    attached to a now-unmarked IPA string) -- adapting a tonal
    language's own lexicon does not yet preserve its tones.

    An *exact* real-word copy (``real_words._build_real_entry``'s own
    ``notes="real word: ..."`` branch -- source_word_strictness 1.0,
    the word's own literal real-language spelling used verbatim,
    bypassing ``RomanizationScheme.apply`` entirely) whose own sounds
    all still fit the new inventory unchanged keeps that real spelling
    exactly as-is, rather than silently re-deriving one from this
    language's own (freshly rolled) orthography rules -- a real bug
    caught from a direct user report: real Dutch "leeg" (ipa unchanged)
    was coming out "leech" purely because this language's own romanization
    scheme spells /x/ differently than Dutch itself does, even though
    the word's own pronunciation never actually changed. Only when the
    new inventory can no longer represent the real word's own sounds
    verbatim (``fit_ipa`` actually had to substitute something) does it
    fall through to the normal re-derivation every other word gets --
    at that point it's no longer a pure, unmodified copy regardless."""
    regenerated = regenerate_phonology(name, language, trait_overrides, llm_client, forced_phonotactics)
    inventory = regenerated.phonology
    structure = regenerated.syllable_structure
    romanization = regenerated.romanization

    def adapt(entry: LexicalEntry) -> LexicalEntry:
        new_ipa = phoneme_fit.fit_ipa(entry.ipa, inventory, structure)
        if entry.notes.startswith("real word:") and new_ipa == entry.ipa:
            new_romanization = entry.romanization
        else:
            new_romanization = apply_grammatical_spelling(romanization, romanization.apply(new_ipa), entry.pos)
        return entry.model_copy(update={"ipa": new_ipa, "romanization": new_romanization, "tones": ()})

    adapted_entries = tuple(adapt(entry) for entry in language.lexicon.entries)
    return regenerated.model_copy(
        update={
            "lexicon": regenerated.lexicon.model_copy(update={"entries": adapted_entries}),
            "history": regenerated.history + ("adapted existing words to the new phonology (not recoined)",),
        }
    )


def regenerate_orthography(
    name: str, language: Language, orthography_overrides: OrthographyForce, llm_client: LLMClient
) -> Language:
    """Re-derives ``language``'s own Roman Orthography -- the romanization
    scheme itself, plus every lexicon entry's own spelling -- from
    ``orthography_overrides`` (only its non-``None`` fields are applied,
    layered on top of ``language``'s own current ``forced_orthography`` --
    the same "force just the axes you set, leave the rest alone" shape
    ``OrthographyForce`` itself already documents), leaving phonology/
    grammar/script and every word's own IPA completely untouched.
    "Tweaking an existing language" item 9 (``docs/DEFERRED.md``).
    Takes an already-validated ``OrthographyForce`` (not a raw dict of
    strings) deliberately -- its own enum-typed fields (``exotic_symbol_
    style``, ...) need real enum members, not strings, and
    ``model_copy(update=...)`` -- used below to merge just the non-``None``
    fields onto the existing one -- never coerces a raw string into an
    enum the way constructing a model fresh would; the caller (CLI/web UI)
    already does that coercion to build a fresh-generation ``OrthographyForce``
    today, so this reuses that exact same validated-input shape rather
    than re-validating a second time here.

    Fresh generation's own romanization call now also has its own
    independent ``":romanization"`` stream (added alongside
    ``romanization_mapping_strictness``, see ``generate_language``'s own
    comment on ``romanization_rng``), so ``regenerate_phonology``'s "just
    edit the spec and call ``generate_language`` again" simplification
    would technically be sound here too. This function predates that split
    and still re-derives the romanization scheme directly instead, from its
    own independent ``":orthography-tweak"`` stream (so repeated tweaks stay
    reproducible and never collide with any other stream), then re-spells
    each existing entry from its own unchanged ``ipa`` -- the *sound* of
    every word never changes here, only how it's written. Left as-is rather
    than refactored to match, since nothing about its own behavior needs to
    change and doing so is out of scope for the stream split itself.

    There is no "regenerate" vs. "adapt" words mode the way phonology
    tweaking has one: since the IPA itself never changes, every entry is
    always "re-spelled", never recoined -- the closest analogue is
    phonology tweaking's own "regenerate" mode, with no equivalent to its
    "adapt" mode at all.

    An *exact* real-word copy (``real_words._build_real_entry``'s own
    ``notes="real word: ..."`` branch) keeps its own real spelling
    verbatim, same as ``regenerate_phonology_adapt_words`` already
    guarantees for the phonology-tweak case -- a real word's own literal
    orthography was never derived from this language's own romanization
    scheme in the first place (it bypasses ``RomanizationScheme.apply``
    entirely by construction), so a Roman-Orthography tweak changing that
    scheme has nothing to do with it either."""
    overrides = {k: v for k, v in orthography_overrides.model_dump().items() if v is not None}
    new_forced = language.spec.forced_orthography.model_copy(update=overrides)
    rng = random.Random(f"{language.spec.seed}:orthography-tweak")
    traits = language.spec.traits
    seed_orthography = romanization_gen._seed_orthography_profile(language.spec.seed_examples, language.phonology)
    romanization = romanization_gen.generate_romanization(
        rng,
        language.phonology,
        traits.source_languages,
        traits.requested_orthography_style,
        new_forced,
        language.spec.allow_all_caps,
        traits.romanization_mapping_strictness,
        resolve_axis_weights(traits.romanization_source_language_weights, traits.source_language_weights),
        extra_weighted_profiles=(seed_orthography,) if seed_orthography is not None else (),
    )

    def respell(entry: LexicalEntry) -> LexicalEntry:
        if entry.notes.startswith("real word:"):
            return entry
        new_romanization = apply_grammatical_spelling(romanization, romanization.apply(entry.ipa), entry.pos)
        return entry.model_copy(update={"romanization": new_romanization})

    new_entries = tuple(respell(entry) for entry in language.lexicon.entries)
    new_spec = language.spec.model_copy(update={"forced_orthography": new_forced})
    overrides_text = ", ".join(f"{k}={v}" for k, v in overrides.items())
    reason = f"tweaked orthography from '{language.name}' ({language.slug}): {overrides_text}"
    return language.model_copy(
        update={
            "name": name,
            "romanization": romanization,
            "spec": new_spec,
            "lexicon": language.lexicon.model_copy(update={"entries": new_entries}),
            "history": language.history + (reason,),
        }
    )


def regenerate_romanization(name: str, language: Language, new_strictness: float, llm_client: LLMClient) -> Language:
    """Re-derives ``language``'s own romanization scheme at a new
    ``romanization_mapping_strictness`` -- the one dial controlling how
    often a symbol adopts a matched ``source_languages`` profile's own
    curated spelling convention outright (see that trait field's own
    docstring) -- leaving phonology, grammar, script, and the core
    lexicon's own chosen words/``ipa`` byte-identical. The roadmap item
    this implements (``docs/ROADMAP.md`` section 7).

    Same shape as ``regenerate_orthography`` (not ``regenerate_phonology``'s
    "edit the spec and call ``generate_language`` again" simplification,
    which an earlier version of this function used): re-derives the
    romanization scheme directly, from its own independent
    ``":romanization-tweak"`` stream (so repeated tweaks stay reproducible
    and never collide with ``generate_language``'s own ``":romanization"``
    stream or ``regenerate_orthography``'s own ``":orthography-tweak"``
    one), then re-spells every existing entry from its own unchanged
    ``ipa`` -- grammar is never touched at all, so it is never even at risk
    of ``resolve_collisions``/``roll_derivation``/``roll_paradigms``
    re-rolling an affix's exponent because the new romanization scheme
    changed which affixes now spell alike (the residual coupling an
    earlier, ``generate_language``-based version of this function had, see
    the trait field's own docstring history) -- those three functions run
    only during a *fresh* generation pass, which this never performs."""
    rng = random.Random(f"{language.spec.seed}:romanization-tweak")
    traits = language.spec.traits
    seed_orthography = romanization_gen._seed_orthography_profile(language.spec.seed_examples, language.phonology)
    romanization = romanization_gen.generate_romanization(
        rng,
        language.phonology,
        traits.source_languages,
        traits.requested_orthography_style,
        language.spec.forced_orthography,
        language.spec.allow_all_caps,
        new_strictness,
        resolve_axis_weights(traits.romanization_source_language_weights, traits.source_language_weights),
        extra_weighted_profiles=(seed_orthography,) if seed_orthography is not None else (),
    )

    def respell(entry: LexicalEntry) -> LexicalEntry:
        if entry.notes.startswith("real word:"):
            return entry
        new_romanization = apply_grammatical_spelling(romanization, romanization.apply(entry.ipa), entry.pos)
        return entry.model_copy(update={"romanization": new_romanization})

    new_entries = tuple(respell(entry) for entry in language.lexicon.entries)
    new_traits = traits.model_copy(update={"romanization_mapping_strictness": new_strictness})
    new_spec = language.spec.model_copy(update={"traits": new_traits})
    reason = (
        f"tweaked romanization from '{language.name}' ({language.slug}): "
        f"romanization_mapping_strictness={new_strictness}"
    )
    return language.model_copy(
        update={
            "name": name,
            "romanization": romanization,
            "spec": new_spec,
            "lexicon": language.lexicon.model_copy(update={"entries": new_entries}),
            "history": language.history + (reason,),
        }
    )


def regenerate_script(name: str, language: Language, trait_overrides: dict[str, float]) -> Language:
    """Re-rolls ``language``'s own invented script from ``trait_overrides`` (a dict of ``ScriptTraits``
    dial name -> new value, keys restricted to ``ScriptTraits.model_fields`` -- the same allowlist
    ``--script-trait`` already uses at fresh-generation time) -- "Tweaking an existing language" item
    11 (``docs/DEFERRED.md``). Raises ``ValueError`` for any key outside that allowlist (same
    convention ``regenerate_phonology`` already uses), and for a language with no script at all --
    regenerating a script this language never had makes no sense; "whether a script exists" (``--own-
    script``) and "what it looks like" (``--script-trait``) stay cleanly separate, per ``generation.
    script_gen``'s own module docstring. Direct the caller to ``generate --own-script yes`` first, the
    same message the ``script`` CLI command's own no-script error already gives.

    Simpler than ``regenerate_orthography``: script generation is 100% procedural (no LLM anywhere in
    ``script_gen.py``/``core.script``/``script.font_builder``) and depends on nothing but ``language.
    phonology`` and ``forced_script_traits`` -- confirmed by ``generate_language``'s own call site, so
    no ``llm_client`` parameter here at all. Also unlike orthography, script has had its own
    independent ``f"{seed}:script"`` rng stream from the start (``generate_language``'s own
    ``phonology_rng``/``punctuation_rng`` precedent) -- this reuses that exact literal key rather than
    minting a new one, so phonology/grammar/romanization/lexicon (IPA and spelling both) stay
    byte-identical; only ``script`` and ``spec.forced_script_traits`` change.

    This is where the redesigned ``generation.script_gen``'s own addressable, per-(glyph, stroke-
    index) seeding (see that module's docstring) pays off: redrawing the script from the same seed
    with different forced traits naturally redraws a given stroke *only* when something about that
    stroke's own inputs actually changed -- a stroke-count change only touches the new/dropped
    indices, a shifted pen-lift point only touches the indices whose own roll crosses a different
    threshold -- with no diff/splice logic needed here. A render-only trait edit (``weight``,
    ``slant``, ...) still rebuilds ``script.glyphs`` the same way; it just comes out byte-identical,
    since none of those dials are read anywhere in ``script_gen.py`` to begin with."""
    unknown = set(trait_overrides) - set(ScriptTraits.model_fields)
    if unknown:
        raise ValueError(
            "regenerate_script only accepts ScriptTraits dial overrides "
            f"({', '.join(ScriptTraits.model_fields)}), got: {', '.join(sorted(unknown))}"
        )
    if language.script is None:
        raise ValueError(
            f"'{language.name}' has no invented script. Regenerate with `generate --own-script yes` "
            "(or a prompt that asks for one) before tweaking its script."
        )
    new_forced = language.spec.forced_script_traits.model_copy(update=trait_overrides)
    script = script_gen.generate_script(
        f"{language.spec.seed}:script", language.phonology, new_forced, language.spec.forced_script_grid,
    )
    new_spec = language.spec.model_copy(update={"forced_script_traits": new_forced})
    overrides_text = ", ".join(f"{k}={v}" for k, v in trait_overrides.items())
    reason = f"tweaked script from '{language.name}' ({language.slug}): {overrides_text}"
    return language.model_copy(
        update={"name": name, "script": script, "spec": new_spec, "history": language.history + (reason,)}
    )
