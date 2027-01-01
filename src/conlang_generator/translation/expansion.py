"""Coins a new word for a gloss the language doesn't have yet.

Reuses ``generation.lexicon_gen.propose_word`` (or, for a root-and-pattern
language's noun/verb/adjective glosses, ``generation.root_pattern.
propose_templatic_word``) so a coined word is phonotactically identical in
kind to a word generated at creation time. The per-word RNG is derived
from a stable hash of ``(language.spec.seed, gloss)`` -- not from the
shared generation RNG stream -- so coining is reproducible independent of
what order words happen to be requested in.
"""

from __future__ import annotations

import hashlib
import random

from conlang_generator.core.language import Language
from conlang_generator.core.lexicon import LexicalEntry, PartOfSpeech
from conlang_generator.core.traits import coining_context
from conlang_generator.generation import real_words, root_pattern
from conlang_generator.generation.lexicon_gen import propose_word
from conlang_generator.generation.reference_languages import resolve_axis_weights
from conlang_generator.llm.base import LLMClient


def _derived_seed(language: Language, salt: str) -> int:
    payload = f"{language.spec.seed}:{salt}".encode("utf-8")
    return int(hashlib.sha256(payload).hexdigest(), 16) % (2**32)


def coin_word(
    language: Language, gloss: str, pos: PartOfSpeech, llm_client: LLMClient
) -> LexicalEntry:
    real_entry = real_words.coin_real_word(language, gloss, pos, llm_client)
    if real_entry is not None:
        return real_entry
    for attempt in range(40):
        salt = gloss if attempt == 0 else f"{gloss}#{attempt}"
        rng = random.Random(_derived_seed(language, salt))
        if language.grammar.uses_root_and_pattern and pos in root_pattern.TEMPLATIC_POS:
            entry = root_pattern.propose_templatic_word(
                rng,
                language.phonology,
                language.grammar.templates,
                language.romanization,
                gloss,
                pos,
                llm_client,
                language.name,
                structure=language.syllable_structure,
                context=coining_context(language.spec.traits),
                source_languages=language.spec.traits.source_languages,
                strictness=language.spec.traits.source_language_strictness,
                word_accent_system=language.word_accent,
                word_selection=language.spec.word_selection,
                model=language.spec.word_selection_model,
            )
        else:
            entry = propose_word(
                rng,
                language.phonology,
                language.syllable_structure,
                language.tone_system,
                language.word_accent,
                language.romanization,
                gloss,
                pos,
                llm_client,
                language.name,
                context=coining_context(language.spec.traits),
                favor_short=False,
                source_languages=language.spec.traits.source_languages,
                strictness=language.spec.traits.source_language_strictness,
                word_selection=language.spec.word_selection,
                model=language.spec.word_selection_model,
                word_length_preference=language.spec.traits.word_length_preference,
                vowel_reduction_affinity=language.spec.traits.vowel_reduction_affinity,
                source_language_weights=resolve_axis_weights(
                    language.spec.traits.syllable_splice_source_language_weights,
                    language.spec.traits.source_language_weights,
                ),
                syllable_splice_rate=language.spec.traits.syllable_splice_rate,
                syllable_splice_deviation_rate=language.spec.traits.syllable_splice_deviation_rate,
                syllable_border_strictness=language.spec.traits.syllable_border_strictness,
                identical_consonant_avoidance=language.spec.traits.identical_consonant_avoidance,
                homorganic_boundary_avoidance=language.spec.traits.homorganic_boundary_avoidance,
                seed_examples=language.spec.seed_examples,
                examples_source_weight=language.spec.traits.examples_source_weight,
            )
        if language.lexicon.by_form(entry.romanization) is None:
            return entry
    return entry  # a collision streak (a tiny inventory can run out of short words); accept it rather than loop forever
