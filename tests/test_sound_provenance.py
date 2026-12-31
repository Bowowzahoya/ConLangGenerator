"""Tests for ``generation.reference_languages.sound_provenance`` -- the
web UI's per-sound/cluster provenance breakdown (which matched source
language, or "own", each sound/cluster in a word traces to)."""

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.generator import generate_language
from conlang_generator.generation.reference_languages import REFERENCE_LANGUAGES, match_profiles_weighted
from conlang_generator.generation.reference_languages.sound_provenance import (
    word_romanization_provenance,
    word_sound_provenance,
)
from conlang_generator.llm.fake_client import FakeLLMClient

_KOREAN = next(p for p in REFERENCE_LANGUAGES if p.name == "Korean")
_LATIN = next(p for p in REFERENCE_LANGUAGES if p.name == "Latin")
_BOTH = ((_KOREAN, 0.5), (_LATIN, 0.5))


def _texts(segments):
    return [s["text"] for s in segments]


def test_segments_concatenate_back_to_the_exact_input_ipa():
    for ipa in ("tra", "hjo", "qan", "kʰatnuoː", "ˈdmainjoː"):
        segments = word_sound_provenance(ipa, _BOTH)
        assert "".join(_texts(segments)) == ipa


def test_an_attested_cluster_is_one_segment_attributed_to_its_source():
    # (t, r) is a curated Latin onset cluster, not a Korean one.
    segments = word_sound_provenance("tra", _BOTH)
    assert segments[0] == {"text": "tr", "sources": ["Latin"]}


def test_an_unattested_run_falls_back_to_per_symbol_attribution():
    # (t, m) is not a curated onset cluster in either profile, even though
    # both "t" and "m" individually are in both -- it must fall back to
    # each symbol's own individual attribution rather than disappear.
    segments = word_sound_provenance("tma", _BOTH)
    assert segments[0] == {"text": "t", "sources": ["Korean", "Latin"]}
    assert segments[1] == {"text": "m", "sources": ["Korean", "Latin"]}


def test_a_symbol_in_both_matched_profiles_lists_both_sources():
    segments = word_sound_provenance("ma", _BOTH)
    assert segments == [
        {"text": "m", "sources": ["Korean", "Latin"]},
        {"text": "a", "sources": ["Korean", "Latin"]},
    ]


def test_a_symbol_in_neither_matched_profile_is_own():
    # "q" (uvular stop) is in neither Korean's nor Latin's own inventory.
    segments = word_sound_provenance("qan", _BOTH)
    assert segments[0] == {"text": "q", "sources": ["own"]}


def test_no_matched_source_languages_makes_everything_own():
    segments = word_sound_provenance("kʰatnuō", ())
    assert all(s["sources"] == ["own"] for s in segments)


def test_a_structural_mark_is_its_own_unattributed_segment():
    segments = word_sound_provenance("ˈdmīnjoː", _BOTH)
    assert segments[0] == {"text": "ˈ", "sources": []}


def test_romanization_provenance_skips_structural_marks_and_carries_sources():
    segments = word_sound_provenance("ma", _BOTH)
    language = generate_language(
        "ProvenanceRomanization",
        GenerationSpec(prompt="p", seed=3, traits=TraitProfile(source_languages=("Korean",))),
        FakeLLMClient(),
    )
    result = word_romanization_provenance(segments, language.romanization, language.romanization.apply("ma"))
    assert [chunk["sources"] for chunk in result["segments"]] == [["Korean", "Latin"], ["Korean", "Latin"]]
    assert not result["approximate"]


def test_romanization_provenance_flags_itself_approximate_when_isolated_segments_diverge():
    # Regression fixture: this exact (seed, traits, vocabulary) combination
    # deterministically produces the word "nwátum" (romanized "nuádum"),
    # whose "nw" onset only spells as "nu" in the context of the full word
    # (a joint onset+nucleus spelling rule) -- applying "nw" in isolation
    # does not reproduce that, so this is a real, not contrived, case of
    # the disclosed approximation firing.
    traits = TraitProfile(source_languages=("Korean", "Latin"), source_language_weights=(0.6, 0.4), source_language_strictness=0.8)
    language = generate_language(
        "ProvenanceApprox", GenerationSpec(prompt="test", seed=1, traits=traits, vocabulary_size=20), FakeLLMClient()
    )
    entry = next(e for e in language.lexicon.entries if e.romanization == "nuádum")
    matched = match_profiles_weighted(traits.source_languages, traits.source_language_weights)
    segments = word_sound_provenance(entry.ipa, matched)
    result = word_romanization_provenance(segments, language.romanization, entry.romanization)
    assert result["approximate"]
    # Still a real, usable breakdown -- just not guaranteed to concatenate
    # back to the exact stored spelling.
    assert result["segments"]
