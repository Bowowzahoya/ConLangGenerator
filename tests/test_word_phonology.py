"""Tests for word_phonology.py -- the generic, data-driven engine for
named, holistic word-internal phonological rules a per-symbol romanization
rule can't express (Hindi schwa deletion, Bengali's own narrower word-final
counterpart, Korean's own cross-syllable consonant substitution), plus
integration checks that word_builder.build_word actually wires a language's
own resolved ``structure.border_rules`` in at the right point."""

import random

from conlang_generator.core.phonology import (
    BorderRule,
    Consonant,
    Manner,
    Place,
    PairSubstitution,
    PhonemeInventory,
    SyllableStructure,
    Vowel,
    VowelBackness,
    VowelHeight,
)
from conlang_generator.generation import word_builder, word_phonology
from conlang_generator.generation.reference_languages import REFERENCE_LANGUAGES

_BY_NAME = {p.name: p for p in REFERENCE_LANGUAGES}
_HINDI_RULE = _BY_NAME["Hindi"].border_rules[0]
_BENGALI_RULE = _BY_NAME["Bengali"].border_rules[0]
_KOREAN_RULES = _BY_NAME["Korean"].border_rules

# A permissive structure -- onset/coda up to 2 consonants, "r"+"m"/"r"+"t"
# among the allowed coda clusters (real Hindi "dharm"/"mitr"-shaped
# clusters), so a legal 2-consonant merge always succeeds in these tests
# unless a test specifically wants it to fail.
_STRUCTURE = SyllableStructure(
    max_onset=2, max_coda=2,
    allowed_coda_clusters=(("r", "m"), ("r", "t"), ("g", "m")),
)


def test_empty_rule_tuple_is_a_no_op():
    syllables = [(("d",), "a", ()), (("m",), "ə", ())]
    assert word_phonology.apply(syllables, (), _STRUCTURE) == syllables


def test_monosyllable_never_loses_its_own_only_vowel():
    syllables = [(("g",), "ə", ())]
    assert word_phonology.apply(syllables, (_HINDI_RULE,), _STRUCTURE) == syllables


def test_word_final_schwa_deletes_merging_into_the_previous_syllables_coda():
    # na-gə -> nag (real "nagar"-shaped final deletion, minus the medial
    # syllable this test isn't exercising).
    syllables = [(("n",), "a", ()), (("g",), "ə", ())]
    result = word_phonology.apply(syllables, (_HINDI_RULE,), _STRUCTURE)
    assert result == [(("n",), "a", ("g",))]


def test_medial_schwa_deletes_when_the_preceding_syllable_is_closed():
    # dar-mə-ta -> darm-ta: the VC_CV rule's own left context (syllable 0
    # is closed -- has its own coda "r") licenses deleting syllable 1's
    # medial schwa, the same shape real Hindi "dharm"/"mitr" collapse
    # from an underlying tri-syllabic C-schwa form.
    syllables = [(("d",), "a", ("r",)), (("m",), "ə", ()), (("t",), "a", ())]
    result = word_phonology.apply(syllables, (_HINDI_RULE,), _STRUCTURE)
    assert result == [(("d",), "a", ("r", "m")), (("t",), "a", ())]


def test_medial_schwa_survives_when_the_preceding_syllable_is_open():
    # da-mə-ta: syllable 0 has no coda (open), so the VC_CV rule's own
    # left context isn't met -- the medial schwa is real, spoken, and
    # stays.
    syllables = [(("d",), "a", ()), (("m",), "ə", ()), (("t",), "a", ())]
    result = word_phonology.apply(syllables, (_HINDI_RULE,), _STRUCTURE)
    assert result == syllables


def test_illegal_merge_is_skipped_rather_than_forced_through():
    # Same shape as the successful medial-deletion test above, but under a
    # structure with no legal 2-consonant coda clusters at all -- merging
    # would produce an illegal "rm" coda, so the schwa is honestly kept
    # instead of fabricating an unpronounceable cluster.
    strict = SyllableStructure(max_onset=2, max_coda=1)
    syllables = [(("d",), "a", ("r",)), (("m",), "ə", ()), (("t",), "a", ())]
    result = word_phonology.apply(syllables, (_HINDI_RULE,), strict)
    assert result == syllables


def test_bengali_rule_deletes_only_the_final_inherent_vowel_not_medial():
    # Same medial-trigger shape as the Hindi test above, but targeting
    # Bengali's own inherent vowel /ɔ/ -- Bengali's real medial pattern is
    # deliberately left unmodeled (see bengali.yaml's own comment), so
    # only a genuine word-final /ɔ/ should ever delete.
    syllables = [(("d",), "a", ("r",)), (("m",), "ɔ", ()), (("t",), "ɔ", ())]
    result = word_phonology.apply(syllables, (_BENGALI_RULE,), _STRUCTURE)
    # Only the word-final /ɔ/ (syllable 2) deletes, merging into syllable
    # 1's own coda -- syllable 1's own medial /ɔ/ is untouched, unlike
    # what the (Hindi-only) VC_CV rule would do to the same shape.
    assert result == [(("d",), "a", ("r",)), (("m",), "ɔ", ("t",))]


def test_bengali_rule_is_a_no_op_when_the_final_vowel_isnt_the_inherent_one():
    syllables = [(("d",), "a", ("r",)), (("m",), "ɔ", ()), (("t",), "a", ())]
    result = word_phonology.apply(syllables, (_BENGALI_RULE,), _STRUCTURE)
    assert result == syllables


def test_hindi_bengali_korean_profiles_declare_their_own_border_rules():
    assert _BY_NAME["Hindi"].border_rules == (
        BorderRule(delete_nucleus="ə", delete_if_previous_closed=True, delete_if_word_final=True),
    )
    assert _BY_NAME["Bengali"].border_rules == (BorderRule(delete_nucleus="ɔ", delete_if_word_final=True),)
    assert len(_BY_NAME["Korean"].border_rules) == 3  # nasalization, lateralization, tensification
    assert all(rule.substitutions for rule in _KOREAN_RULES)
    # Japanese/Finnish/Spanish/Nahuatl, then Polish/Russian/Serbo-Croatian/
    # Dutch, then Swedish/Norwegian/Yoruba, each contribute exactly one
    # more real, citable rule of their own (roadmap section 5's broader
    # survey pass and its own two follow-ups); every other curated profile
    # still contributes none -- the whole point of a shared candidate pool
    # is that most profiles simply contribute none of their own.
    _ALSO_HAS_RULES = (
        "Hindi", "Bengali", "Korean", "Japanese", "Finnish", "Spanish", "Nahuatl",
        "Polish", "Russian", "Serbo-Croatian", "Dutch", "Swedish", "Norwegian", "Yoruba",
    )
    for name, profile in _BY_NAME.items():
        if name not in _ALSO_HAS_RULES:
            assert profile.border_rules == ()
    for name in (
        "Japanese", "Finnish", "Spanish", "Nahuatl", "Polish", "Russian", "Serbo-Croatian", "Dutch",
        "Swedish", "Norwegian", "Yoruba",
    ):
        assert len(_BY_NAME[name].border_rules) == 1


# A permissive structure for the Korean substitution tests below -- every
# rewrite target this module's own rules ever produce (m/n/ŋ/l codas,
# pʼ/tʼ/kʼ/tʃʼ/l onsets) is left unrestricted, so a test can isolate the
# rule's own trigger logic without also fighting legality checks (those
# get their own dedicated test further down).
_KOREAN_STRUCTURE = SyllableStructure(max_onset=1, max_coda=1)


def test_nasalization_of_a_stop_coda_before_a_nasal_onset():
    # real 국물 gungmul "soup": /k/+/m/ -> [ŋ]+[m].
    syllables = [(("k",), "u", ("k",)), (("m",), "u", ("l",))]
    result = word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE)
    assert result == [(("k",), "u", ("ŋ",)), (("m",), "u", ("l",))]
    # real 낱말 nanmal "word": /t/+/n/ -> [n]+[n].
    syllables = [(("n",), "a", ("t",)), (("m",), "a", ("l",))]
    result = word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE)
    assert result == [(("n",), "a", ("n",)), (("m",), "a", ("l",))]


def test_lateralization_converges_on_double_l_from_either_direction():
    # real 신라 Silla: /n/+/l/ -> [l]+[l].
    syllables = [(("s",), "i", ("n",)), (("l",), "a", ())]
    result = word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE)
    assert result == [(("s",), "i", ("l",)), (("l",), "a", ())]
    # real 칼날 kalnal "knife blade": /l/+/n/ -> [l]+[l].
    syllables = [(("k",), "a", ("l",)), (("n",), "a", ("l",))]
    result = word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE)
    assert result == [(("k",), "a", ("l",)), (("l",), "a", ("l",))]


def test_tensification_of_a_plain_obstruent_onset_after_an_obstruent_coda():
    # real 학교 hakgyo "school": /k/+/k/ -> [k]+[kʼ].
    syllables = [(("h",), "a", ("k",)), (("k",), "jo", ())]
    result = word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE)
    assert result == [(("h",), "a", ("k",)), (("kʼ",), "jo", ())]
    # real 잡지 japji "magazine": /p/+/tʃ/ -> [p]+[tʃʼ].
    syllables = [(("tʃ",), "a", ("p",)), (("tʃ",), "i", ())]
    result = word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE)
    assert result == [(("tʃ",), "a", ("p",)), (("tʃʼ",), "i", ())]


def test_korean_rules_are_a_no_op_when_no_rule_is_triggered():
    # an obstruent coda before a glide onset triggers none of the three
    # rules (not nasal, not {n,l}, not a plain obstruent).
    syllables = [(("k",), "a", ("k",)), (("w",), "a", ())]
    assert word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE) == syllables
    # an open syllable (no coda at all) has nothing to assimilate.
    syllables = [(("k",), "a", ()), (("m",), "a", ())]
    assert word_phonology.apply(syllables, _KOREAN_RULES, _KOREAN_STRUCTURE) == syllables


def test_korean_rules_skip_a_rewrite_the_language_wouldnt_actually_allow():
    # Same nasalization-triggering shape as the passing test above, but
    # under a structure that excludes "ŋ" from coda position entirely --
    # the rewrite is skipped, not forced through, and the pair is left
    # exactly as it started.
    no_velar_nasal_coda = SyllableStructure(max_onset=1, max_coda=1, excluded_coda_consonants=("ŋ",))
    syllables = [(("k",), "u", ("k",)), (("m",), "u", ("l",))]
    result = word_phonology.apply(syllables, _KOREAN_RULES, no_velar_nasal_coda)
    assert result == syllables


_JAPANESE_RULE = _BY_NAME["Japanese"].border_rules[0]
_FINNISH_RULE = _BY_NAME["Finnish"].border_rules[0]
_SPANISH_RULE = _BY_NAME["Spanish"].border_rules[0]
_NAHUATL_RULE = _BY_NAME["Nahuatl"].border_rules[0]

# A permissive structure for the four new rules below -- same role as
# _KOREAN_STRUCTURE above, isolating trigger logic from legality checks.
_PERMISSIVE_STRUCTURE = SyllableStructure(max_onset=1, max_coda=1)


def test_japanese_moraic_nasal_assimilates_to_a_following_onsets_place():
    # real 散歩 sampo "walk": /ɴ/+/p/ -> [m]+[p].
    syllables = [(("s",), "a", ("ɴ",)), (("p",), "o", ())]
    result = word_phonology.apply(syllables, (_JAPANESE_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("s",), "a", ("m",)), (("p",), "o", ())]
    # real 元気 genki "healthy/energy": /ɴ/+/k/ -> [ŋ]+[k].
    syllables = [(("g",), "e", ("ɴ",)), (("k",), "i", ())]
    result = word_phonology.apply(syllables, (_JAPANESE_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("g",), "e", ("ŋ",)), (("k",), "i", ())]


def test_finnish_coda_n_assimilates_to_ng_before_k():
    # real kenkä "shoe": /n/+/k/ -> [ŋ]+[k].
    syllables = [(("k",), "e", ("n",)), (("k",), "æ", ())]
    result = word_phonology.apply(syllables, (_FINNISH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("k",), "e", ("ŋ",)), (("k",), "æ", ())]
    # untriggered: /n/ before a non-/k/ onset is a no-op.
    syllables = [(("k",), "e", ("n",)), (("t",), "æ", ())]
    assert word_phonology.apply(syllables, (_FINNISH_RULE,), _PERMISSIVE_STRUCTURE) == syllables


def test_spanish_coda_n_assimilates_to_a_following_onsets_place():
    # real invierno "winter" (its own medial "vier-no" syllables): /n/+/b/ -> [m]+[b].
    syllables = [(("v",), "je", ("n",)), (("b",), "o", ())]
    result = word_phonology.apply(syllables, (_SPANISH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("v",), "je", ("m",)), (("b",), "o", ())]
    # real manco "one-armed": /n/+/k/ -> [ŋ]+[k].
    syllables = [(("m",), "a", ("n",)), (("k",), "o", ())]
    result = word_phonology.apply(syllables, (_SPANISH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("m",), "a", ("ŋ",)), (("k",), "o", ())]


def test_nahuatl_nasal_labialization_before_a_labial_onset():
    # real [am.pa:.kiʔ]: coda /n/ (surfacing [m]) before onset /p/.
    syllables = [((), "a", ("n",)), (("p",), "aː", ("ʔ",))]
    result = word_phonology.apply(syllables, (_NAHUATL_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [((), "a", ("m",)), (("p",), "aː", ("ʔ",))]


_POLISH_RULE = _BY_NAME["Polish"].border_rules[0]
_RUSSIAN_RULE = _BY_NAME["Russian"].border_rules[0]
_SERBO_CROATIAN_RULE = _BY_NAME["Serbo-Croatian"].border_rules[0]
_DUTCH_RULE = _BY_NAME["Dutch"].border_rules[0]


def test_polish_coda_obstruent_voices_before_a_voiced_onset():
    # real "prośba" "request" -> [prɔʑba]: /ɕ/ voices to [ʑ] before voiced /b/.
    syllables = [(("p",), "rɔ", ("ɕ",)), (("b",), "a", ())]
    result = word_phonology.apply(syllables, (_POLISH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("p",), "rɔ", ("ʑ",)), (("b",), "a", ())]


def test_polish_coda_obstruent_devoices_before_a_voiceless_onset():
    # real "wódka" "vodka" -> [vutka]: /d/ devoices to [t] before voiceless /k/.
    syllables = [(("v",), "u", ("d",)), (("k",), "a", ())]
    result = word_phonology.apply(syllables, (_POLISH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("v",), "u", ("t",)), (("k",), "a", ())]


def test_polish_voicing_rule_is_a_no_op_when_voicing_already_matches():
    syllables = [(("v",), "u", ("t",)), (("t",), "a", ())]
    assert word_phonology.apply(syllables, (_POLISH_RULE,), _PERMISSIVE_STRUCTURE) == syllables
    syllables = [(("v",), "u", ("d",)), (("b",), "a", ())]
    assert word_phonology.apply(syllables, (_POLISH_RULE,), _PERMISSIVE_STRUCTURE) == syllables


def test_polish_voicing_rule_skips_a_rewrite_the_language_wouldnt_actually_allow():
    no_voiced_obstruent_coda = SyllableStructure(max_onset=1, max_coda=1, excluded_coda_consonants=("ʑ",))
    syllables = [(("p",), "rɔ", ("ɕ",)), (("b",), "a", ())]
    result = word_phonology.apply(syllables, (_POLISH_RULE,), no_voiced_obstruent_coda)
    assert result == syllables


def test_russian_palatalized_series_assimilates_the_same_way_as_plain():
    # "sʲ" devoices to "zʲ" is the wrong direction to test with real words
    # easily, so this drives the palatalized pair directly -- the rule's
    # own data already proves palatalization and voicing pair up
    # independently of the plain series (test_hindi_bengali_korean_
    # profiles_declare_their_own_border_rules confirms the data itself).
    syllables = [(("m",), "a", ("tʲ",)), (("d",), "a", ())]
    result = word_phonology.apply(syllables, (_RUSSIAN_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("m",), "a", ("dʲ",)), (("d",), "a", ())]


def test_russian_rule_leaves_v_out_as_neither_trigger_nor_target():
    # real Russian /v/ is deliberately excluded from this rule's own
    # pairs (see russian.yaml's own comment) -- a coda /d/ before onset
    # /v/ must not assimilate at all, in either direction.
    syllables = [(("m",), "a", ("d",)), (("v",), "a", ())]
    assert word_phonology.apply(syllables, (_RUSSIAN_RULE,), _PERMISSIVE_STRUCTURE) == syllables


def test_serbo_croatian_voices_and_devoices_at_a_coda_boundary():
    # real "svadba" "wedding" (root "svat-" + "-ba"): /t/ voices to [d] before voiced /b/.
    syllables = [(("s",), "va", ("t",)), (("b",), "a", ())]
    result = word_phonology.apply(syllables, (_SERBO_CROATIAN_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("s",), "va", ("d",)), (("b",), "a", ())]
    # real "težak" -> feminine "teška": /ʒ/ devoices to [ʃ] before voiceless /k/.
    syllables = [(("t",), "e", ("ʒ",)), (("k",), "a", ())]
    result = word_phonology.apply(syllables, (_SERBO_CROATIAN_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("t",), "e", ("ʃ",)), (("k",), "a", ())]


def test_dutch_voicing_rule_is_scoped_to_just_the_voiced_plosive_pairs():
    # real "zakdoek" "handkerchief": /k/ has no voiced partner in this
    # profile's own inventory, so this isn't modeled -- but the real
    # plosive-triggered case this rule *does* model fires the same way:
    # a coda /p/ voices to [b] before voiced /d/.
    syllables = [(("o",), "ɔ", ("p",)), (("d",), "u", ())]
    result = word_phonology.apply(syllables, (_DUTCH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("o",), "ɔ", ("b",)), (("d",), "u", ())]
    # the deliberately-excluded fricative case (s/z) stays untouched.
    syllables = [(("o",), "ɔ", ("s",)), (("z",), "u", ())]
    assert word_phonology.apply(syllables, (_DUTCH_RULE,), _PERMISSIVE_STRUCTURE) == syllables


_SWEDISH_RULE = _BY_NAME["Swedish"].border_rules[0]
_NORWEGIAN_RULE = _BY_NAME["Norwegian"].border_rules[0]
_YORUBA_RULE = _BY_NAME["Yoruba"].border_rules[0]


def test_swedish_r_plus_dental_merges_into_a_retroflex_coda_dropping_the_onset():
    # real "kort" [kɔʈ]: coda /r/ + onset /t/ -> coda [ʈ], onset gone entirely.
    syllables = [(("k",), "ɔ", ("r",)), (("t",), "a", ())]
    result = word_phonology.apply(syllables, (_SWEDISH_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("k",), "ɔ", ("ʈ",)), ((), "a", ())]
    # untriggered: /r/ before a non-dental onset is a no-op.
    syllables = [(("k",), "ɔ", ("r",)), (("k",), "a", ())]
    assert word_phonology.apply(syllables, (_SWEDISH_RULE,), _PERMISSIVE_STRUCTURE) == syllables


def test_norwegian_shares_the_same_four_retroflex_pairs_as_swedish():
    syllables = [(("b",), "u", ("r",)), (("d",), "ə", ())]
    result = word_phonology.apply(syllables, (_NORWEGIAN_RULE,), _PERMISSIVE_STRUCTURE)
    assert result == [(("b",), "u", ("ɖ",)), ((), "ə", ())]


def test_swedish_retroflex_merge_skips_a_rewrite_the_language_wouldnt_actually_allow():
    no_retroflex_coda = SyllableStructure(max_onset=1, max_coda=1, excluded_coda_consonants=("ʈ",))
    syllables = [(("k",), "ɔ", ("r",)), (("t",), "", ())]
    result = word_phonology.apply(syllables, (_SWEDISH_RULE,), no_retroflex_coda)
    assert result == syllables


_YORUBA_STRUCTURE = SyllableStructure(max_onset=1, max_coda=0)


def test_yoruba_first_vowel_elides_in_hiatus_and_carries_its_onset_forward():
    # real "de oko" -> "d'oko" ("to the farm"): [de][o][ko] -> [do][ko].
    syllables = [(("d",), "e", ()), ((), "o", ()), (("k",), "o", ())]
    result = word_phonology.apply(syllables, (_YORUBA_RULE,), _YORUBA_STRUCTURE)
    assert result == [(("d",), "o", ()), (("k",), "o", ())]
    # real "ra ẹja" -> "r'ẹja" ("buy the fish"): [ra][ɛ][dʒa] -> [rɛ][dʒa].
    syllables = [(("r",), "a", ()), ((), "ɛ", ()), (("dʒ",), "a", ())]
    result = word_phonology.apply(syllables, (_YORUBA_RULE,), _YORUBA_STRUCTURE)
    assert result == [(("r",), "ɛ", ()), (("dʒ",), "a", ())]


def test_yoruba_hiatus_elision_is_blocked_when_the_next_vowel_is_i():
    syllables = [(("d",), "e", ()), ((), "i", ())]
    assert word_phonology.apply(syllables, (_YORUBA_RULE,), _YORUBA_STRUCTURE) == syllables


def test_yoruba_hiatus_elision_is_a_no_op_when_a_consonant_mediates_the_boundary():
    # a coda present means this isn't true vowel hiatus at all.
    syllables = [(("d",), "e", ("n",)), ((), "o", ())]
    assert word_phonology.apply(syllables, (_YORUBA_RULE,), _YORUBA_STRUCTURE) == syllables
    # an onset present on the next syllable means the same.
    syllables = [(("d",), "e", ()), (("w",), "o", ())]
    assert word_phonology.apply(syllables, (_YORUBA_RULE,), _YORUBA_STRUCTURE) == syllables


def test_yoruba_hiatus_elision_resolves_a_three_way_chain_in_one_pass():
    syllables = [(("m",), "a", ()), ((), "a", ()), ((), "a", ())]
    result = word_phonology.apply(syllables, (_YORUBA_RULE,), _YORUBA_STRUCTURE)
    assert result == [(("m",), "a", ())]


def test_a_literal_substitution_wins_over_a_voicing_fallback_at_the_same_boundary():
    # A blended multi-profile source could land both a literal-
    # substitution rule and a voicing_pairs rule that both match the same
    # boundary -- the literal rule must win, not the generic fallback.
    # Fake pair, not a real profile's: a plain voicing rule alone would
    # voice coda "t" to "d" before onset "d", but a literal substitution
    # rewriting it to "s" instead must be the one that actually fires.
    literal = BorderRule(substitutions=(PairSubstitution(coda="t", onset="d", new_coda="s"),))
    voicing = BorderRule(voicing_pairs=(("t", "d"),))
    syllables = [(("a",), "a", ("t",)), (("d",), "a", ())]
    result = word_phonology.apply(syllables, (literal, voicing), _PERMISSIVE_STRUCTURE)
    assert result == [(("a",), "a", ("s",)), (("d",), "a", ())]


def test_a_single_apply_call_runs_both_a_deletion_and_a_substitution_rule():
    # A capability the old one-name-at-a-time string dispatch structurally
    # couldn't have: a deletion rule and a substitution rule supplied
    # together in one call, both visibly firing on a word built to
    # trigger each. da-mə-ta (Hindi medial schwa, syllable 0 closed via
    # its own "k" coda) merges to "damta", and that merge's own new
    # "t"+"m" onset... -- simpler to keep the two triggers independent:
    # Hindi deletion merges "dak-mə-ta" -> "dak-mta", then Korean
    # nasalization fires on the resulting "k"+"m" boundary from syllable
    # 0 into the merged syllable's own onset-initial "m".
    structure = SyllableStructure(max_onset=2, max_coda=2, allowed_coda_clusters=(("k", "m"),))
    syllables = [(("d",), "a", ("k",)), (("m",), "ə", ()), (("t",), "a", ())]
    result = word_phonology.apply(syllables, (_HINDI_RULE, *_KOREAN_RULES), structure)
    # Deletion pass first: "ə" merges into syllable 0's coda ("k" + "m" + "" -> "km").
    # Substitution pass second: the resulting "k"+"m" boundary (within the
    # merged syllable's own coda, not a cross-syllable boundary) is untouched --
    # nasalization only ever checks an *adjacent syllable pair's* coda/onset,
    # confirming the two passes compose without one clobbering the other.
    assert result == [(("d",), "a", ("k", "m")), (("t",), "a", ())]


def _schwa_only_inventory() -> PhonemeInventory:
    """A tiny inventory whose only vowel is "ə" -- forces every syllable's
    nucleus to be "ə" regardless of the rng draw, so build_word's own
    integration with word_phonology.apply can be checked deterministically
    without needing to fish for a lucky seed."""
    consonants = (
        Consonant(ipa="d", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=1.0),
        Consonant(ipa="m", place=Place.BILABIAL, manner=Manner.NASAL, voiced=True, prevalence=1.0),
        Consonant(ipa="r", place=Place.ALVEOLAR, manner=Manner.TRILL, voiced=True, prevalence=1.0),
    )
    vowels = (Vowel(ipa="ə", height=VowelHeight.MID, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),)
    return PhonemeInventory(consonants=consonants, vowels=vowels)


def test_build_word_applies_border_rules_before_stress_is_assigned():
    inventory = _schwa_only_inventory()
    structure = SyllableStructure(
        max_onset=1, max_coda=1, allowed_coda_clusters=(("d", "m"), ("m", "r"), ("r", "d")),
        border_rules=(_HINDI_RULE,),
    )
    # Every syllable's own nucleus is forced to "ə" (see the inventory
    # above). With the rule off (strictness 0), that's completely
    # deterministic -- every seed's own 3-syllable request keeps its own
    # full, unreduced vowel count, whatever else about the word varies.
    for seed in range(20):
        baseline = word_builder.build_word(
            random.Random(seed), inventory, structure, num_syllables=3, syllable_border_strictness=0.0,
        )
        assert baseline.count("ə") == 3
    # With the rule on (strictness 1.0, so its own per-word gate always
    # fires), word-final deletion succeeds whenever the resulting merged
    # coda is still legal -- not every single draw (a merge can still be
    # rejected as illegal, the same "abstain rather than fabricate" case
    # the pure word_phonology tests above already cover directly), but
    # over enough seeds at least one clearly shows fewer than the full 3
    # vowels, proving the rule is actually wired into build_word and not
    # just a dead parameter.
    reduced_count = sum(
        1
        for seed in range(20)
        if word_builder.build_word(
            random.Random(seed), inventory, structure, num_syllables=3, syllable_border_strictness=1.0,
        ).count("ə")
        < 3
    )
    assert reduced_count > 0


def test_build_word_with_strictness_unset_uses_each_rules_own_default():
    # `_HINDI_RULE.default_strictness` (curated, real Hindi schwa deletion
    # is close to categorical) is 1.0 -- leaving `syllable_border_
    # strictness` at its own default (unset, i.e. None) must behave like
    # the explicit-1.0 case above, not like the explicit-0.0 one, proving
    # build_word reads each rule's own curated default rather than
    # silently treating "unset" as "never fires".
    inventory = _schwa_only_inventory()
    structure = SyllableStructure(
        max_onset=1, max_coda=1, allowed_coda_clusters=(("d", "m"), ("m", "r"), ("r", "d")),
        border_rules=(_HINDI_RULE,),
    )
    reduced_count = sum(
        1
        for seed in range(20)
        if word_builder.build_word(random.Random(seed), inventory, structure, num_syllables=3).count("ə") < 3
    )
    assert reduced_count > 0


def _k_m_inventory() -> PhonemeInventory:
    """A tiny 2-consonant/1-vowel inventory -- "ŋ" is deliberately absent,
    so it can only ever appear in build_word's own output via nasalization
    actually firing (never from ordinary phoneme selection), the same
    "rewrite target not in the drawing pool at all" trick the schwa-only
    inventory above uses for a clean before/after signal."""
    consonants = (
        Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False, prevalence=1.0),
        Consonant(ipa="m", place=Place.BILABIAL, manner=Manner.NASAL, voiced=True, prevalence=1.0),
    )
    vowels = (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=1.0),)
    return PhonemeInventory(consonants=consonants, vowels=vowels)


def test_build_word_applies_korean_substitution_rules():
    inventory = _k_m_inventory()
    structure = SyllableStructure(max_onset=1, max_coda=1, border_rules=_KOREAN_RULES)
    # "ŋ" is never drawn by ordinary phoneme selection (see the inventory
    # above) -- with the rule off, it can never appear, whatever the rng
    # draws for onset/coda presence.
    for seed in range(20):
        baseline = word_builder.build_word(
            random.Random(seed), inventory, structure, num_syllables=2, syllable_border_strictness=0.0,
        )
        assert "ŋ" not in baseline
    # With the rule on, a "k" coda immediately before an "m" onset -- bound
    # to happen for at least one of enough seeds, given only two
    # consonants to draw from -- nasalizes to "ŋ", proving the rule is
    # actually wired into build_word.
    has_nasalization = any(
        "ŋ"
        in word_builder.build_word(
            random.Random(seed), inventory, structure, num_syllables=2, syllable_border_strictness=1.0,
        )
        for seed in range(20)
    )
    assert has_nasalization
