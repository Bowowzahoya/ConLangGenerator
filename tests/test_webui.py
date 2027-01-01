"""Tests for webui.app -- the local JSON API driving the browser front
end. Skipped entirely when the optional ``web`` dependency group isn't
installed (``pytest.importorskip``), so the main suite stays green
without it. Fake-LLM-only (``llm="fake"``), matching this project's own
fake-LLM-first testing rule -- no real Anthropic calls here. The one
exception is ``/api/pronounce``'s real-backend tests, gated behind actual
backend availability the same way ``tests/test_tts.py`` already gates
its own -- no LLM involved either way."""

import sys

import pytest

fastapi = pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from conlang_generator.speech import tts  # noqa: E402
from conlang_generator.webui import app as webui_app  # noqa: E402

_ESPEAK_AVAILABLE = tts.available_backends()["espeak"]
_IS_WINDOWS = sys.platform.startswith("win")
_PIPER_AVAILABLE = tts.available_backends()["piper"]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(webui_app, "CACHE_DIR", tmp_path / ".cache")
    monkeypatch.setattr(webui_app, "LANGUAGES_DIR", tmp_path / "conlangs")
    return TestClient(webui_app.app)


def test_generate_returns_a_language_summary_with_words_grammar_and_cost(client):
    response = client.post(
        "/api/generate",
        json={"prompt": "a language spoken in the mountains", "name": "Webtest", "seed": 2, "llm": "fake"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Webtest"
    assert body["slug"] == "webtest"
    assert len(body["lexicon"]) > 0
    assert {"gloss", "pos", "romanization", "ipa", "spoken_ipa", "provenance"} <= body["lexicon"][0].keys()
    assert "word_order" in body["grammar"]
    assert "alignment" in body["grammar"]
    assert body["cost"]["delta_usd"] == 0.0  # fake backend never spends


def test_lexicon_entries_report_their_own_compound_or_derived_word_formation(client):
    # Seed/trait combo already confirmed (test_word_formation.py) to build "teacher" via a real
    # agent-derivation rule for this exact seed -- a real structured cross-reference, not a guess.
    # seed=8 -- re-found repeatedly, each time the border-rule lottery's own `rng` draw shifted:
    # 9 -> 8, 8 -> 9, and now back to 9 -> 8 again (see test_word_formation.py's own re-find for
    # the full history); kept in sync with that file's own re-find.
    body = client.post(
        "/api/generate",
        json={
            "prompt": "a plain language", "name": "Webformation", "seed": 8, "llm": "fake",
            "vocabulary_size": 496, "trait_overrides": {"compound_likelihood": 1.0},
        },
    ).json()
    assert {"compound_of", "derived_from", "notes"} <= body["lexicon"][0].keys()
    teacher = next(e for e in body["lexicon"] if e["gloss"] == "teacher")
    assert teacher["derived_from"] == "teach"
    assert teacher["compound_of"] is None
    assert "agent of teach" in teacher["notes"]
    # An ordinary, unrelated word carries neither -- a no-op, not an empty-but-present marker.
    water = next(e for e in body["lexicon"] if e["gloss"] == "water")
    assert water["compound_of"] is None and water["derived_from"] is None


def test_lexicon_entries_report_per_sound_and_romanization_provenance(client):
    body = client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Provenanceweb", "seed": 1, "llm": "fake",
            "source_languages": [{"name": "Korean", "weight": 0.6}, {"name": "Latin", "weight": 0.4}],
            "strictness": 0.8,
            "vocabulary_size": 20,
        },
    ).json()
    entry = body["lexicon"][0]
    assert "sound_provenance" in entry and "romanization_provenance" in entry
    segments = entry["sound_provenance"]
    assert segments and all({"text", "sources"} <= s.keys() for s in segments)
    assert "".join(s["text"] for s in segments) == entry["ipa"]
    # At least one real sound (not just a structural stress/accent mark)
    # traces to a concrete source -- the detailed per-case logic (cluster
    # vs. symbol, multi-source, "own" fallback) is covered in
    # tests/test_sound_provenance.py; this only confirms the API wires it
    # through at all.
    assert any(s["sources"] for s in segments)
    rom = entry["romanization_provenance"]
    assert "segments" in rom and "approximate" in rom


def test_lexicon_entries_attribute_seed_word_sounds_to_seed_words_not_own(client):
    # Regression: the provenance feature used to only ever know about
    # *named* `source_languages` -- a verbatim seed word's own sounds
    # (tautologically covered by the seed-words pseudo-profile derived
    # from that very word) used to misleadingly read as "own" (attested
    # by no *named* source) instead of being attributed to the user's own
    # words specifically.
    body = client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Seedprovweb", "seed": 1, "llm": "fake",
            "source_languages": [{"name": "Korean", "weight": 1.0}],
            "strictness": 0.8,
            "examples": [
                {"gloss": "captain", "form": "kzator", "ipa": "kzator", "pos": "noun"},
                {"gloss": "southern", "form": "belshkin", "ipa": "belʃkin", "pos": "adjective"},
            ],
            "vocabulary_size": 20,
        },
    ).json()
    assert "seed words" in body["provenance_sources"]
    seed_entry = next(e for e in body["lexicon"] if e["gloss"] == "captain")
    assert seed_entry["romanization"] == "kzator"  # verbatim, not re-coined
    for segment in seed_entry["sound_provenance"]:
        if not segment["sources"]:
            continue  # a structural mark, never attributed to anyone
        assert "seed words" in segment["sources"]
        assert segment["sources"] != ["own"]


def test_examples_source_weight_zero_drops_seed_words_from_provenance():
    # `examples_source_weight` isn't wired into the web API's own
    # `GenerateRequest` (CLI-only, `--examples-source-weight`) -- built
    # directly via `generate_language` instead of `client.post`, mirroring
    # how `tests/test_phonology_realism.py`/`test_syllable_splice.py`
    # already construct a `GenerationSpec` for this trait.
    from conlang_generator.core.spec import GenerationSpec, SeedExample
    from conlang_generator.core.traits import TraitProfile
    from conlang_generator.generation.generator import generate_language
    from conlang_generator.llm.fake_client import FakeLLMClient

    spec = GenerationSpec(
        prompt="p", seed=1,
        traits=TraitProfile(examples_source_weight=0.0),
        seed_examples=(SeedExample(gloss="captain", form="kzator", ipa="kzator", pos=None),),
    )
    language = generate_language("Seedprovzero", spec, FakeLLMClient())
    assert webui_app._seed_provenance_profile(language) is None


def test_generate_pregenerates_audio_when_requested(client):
    response = client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "pregen-webtest", "seed": 1, "llm": "fake",
            "vocabulary_size": 8, "pregenerate_audio": "espeak",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["pregenerated_audio"]["total"] == len(body["lexicon"])
    assert body["pregenerated_audio"]["synthesized"] == body["pregenerated_audio"]["total"]
    assert body["pregenerated_audio"]["failed"] == 0


def test_generate_defaults_to_no_pregeneration(client):
    response = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "pregen-webtest-default", "seed": 1, "llm": "fake"},
    )
    assert response.status_code == 200
    assert "pregenerated_audio" not in response.json()


def test_generate_accepts_sapi_and_auto_for_pregenerate_audio(client):
    # Used to be rejected here (measured ~3.7s/word, tens of minutes for
    # a full vocabulary, too long for a synchronous request) -- now that
    # speech.pregenerate shares one persistent speech.sapi_worker.
    # SapiWorker across the whole lexicon (confirmed: ~2.7s for a full
    # 400-word vocabulary), both are accepted here too. Doesn't assume
    # SAPI is actually available on the machine running this test --
    # just that the endpoint accepts the value and reports a real
    # summary either way (0 synthesized is still a clean 200, same
    # "unavailable is normal" contract every TTSClient already has).
    for value, name in (
        ("sapi", "pregen-webtest-sapi"), ("piper", "pregen-webtest-piper"), ("auto", "pregen-webtest-auto"),
    ):
        response = client.post(
            "/api/generate",
            json={
                "prompt": "p", "name": name, "seed": 1, "llm": "fake",
                "vocabulary_size": 5, "pregenerate_audio": value,
            },
        )
        assert response.status_code == 200
        full_body = response.json()
        audio_summary = full_body["pregenerated_audio"]
        assert audio_summary["total"] == len(full_body["lexicon"])
        assert audio_summary["synthesized"] + audio_summary["failed"] == audio_summary["total"]


def test_generated_language_is_saved_and_listed(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Listed Lang", "seed": 1, "llm": "fake"})
    response = client.get("/api/languages")
    assert response.status_code == 200
    assert "listed-lang" in response.json()["languages"]


def test_get_language_by_slug_matches_generate_response_shape(client):
    generated = client.post("/api/generate", json={"prompt": "p", "name": "Reload Me", "seed": 3, "llm": "fake"}).json()
    fetched = client.get("/api/languages/reload-me").json()
    assert fetched["name"] == generated["name"]
    assert fetched["grammar"] == generated["grammar"]
    assert [w["gloss"] for w in fetched["lexicon"]] == [w["gloss"] for w in generated["lexicon"]]


def test_generate_response_includes_a_phoneme_inventory_for_every_sound_in_the_language(client):
    body = client.post("/api/generate", json={"prompt": "p", "name": "Sound Guide Test", "seed": 1, "llm": "fake"}).json()
    inventory = body["phoneme_inventory"]
    assert inventory  # a generated language always has at least one consonant and vowel
    assert all({"ipa", "kind", "label", "description"} <= entry.keys() for entry in inventory)
    assert all(entry["description"].endswith(".") for entry in inventory)
    assert len(inventory) == len({entry["ipa"] for entry in inventory})  # no duplicates


def test_word_sounds_endpoint_returns_only_that_words_own_sounds_in_order(client):
    body = client.post("/api/generate", json={"prompt": "p", "name": "Word Sounds Test", "seed": 1, "llm": "fake"}).json()
    word = body["lexicon"][0]
    response = client.get(f"/api/languages/{body['slug']}/sounds", params={"word": word["ipa"]})
    assert response.status_code == 200
    payload = response.json()
    assert payload["slug"] == body["slug"] and payload["word"] == word["ipa"]
    inventory_ipas = {entry["ipa"] for entry in body["phoneme_inventory"]}
    sound_ipas = [entry["ipa"] for entry in payload["sounds"]]
    assert sound_ipas  # a real word has at least one sound
    assert all(ipa in inventory_ipas for ipa in sound_ipas)
    assert len(sound_ipas) == len(set(sound_ipas))  # deduplicated


def test_word_sounds_endpoint_404s_for_an_unknown_language(client):
    assert client.get("/api/languages/does-not-exist/sounds", params={"word": "pata"}).status_code == 404


def test_word_sounds_endpoint_400s_for_an_empty_word(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Empty Word Test", "seed": 1, "llm": "fake"})
    assert client.get("/api/languages/empty-word-test/sounds", params={"word": "  "}).status_code == 400


def test_export_language_returns_the_full_model_with_a_download_header(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Export Test", "seed": 1, "llm": "fake"})
    response = client.get("/api/languages/export-test/export")
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="export-test.json"'
    data = response.json()
    # The full model (phonology/grammar/romanization/spec), not the
    # trimmed _language_summary view -- a real generation-consuming
    # field only the full dump has.
    assert data["name"] == "Export Test"
    assert len(data["lexicon"]["entries"]) > 0
    assert "phonology" in data and "grammar" in data and "romanization" in data


def test_export_unknown_language_is_404(client):
    assert client.get("/api/languages/does-not-exist/export").status_code == 404


def test_import_round_trips_an_exported_language_into_a_fresh_store(client, tmp_path):
    client.post("/api/generate", json={"prompt": "p", "name": "Roundtrip", "seed": 1, "llm": "fake"})
    original_summary = client.get("/api/languages/roundtrip").json()
    exported = client.get("/api/languages/roundtrip/export").json()

    # A genuinely fresh store -- as if this were a different install
    # entirely, not just re-saving over the same one.
    webui_app.LANGUAGES_DIR = tmp_path / "elsewhere"
    imported = client.post("/api/languages/import", json={"data": exported}).json()
    assert imported["name"] == "Roundtrip"
    assert [w["gloss"] for w in imported["lexicon"]] == [w["gloss"] for w in original_summary["lexicon"]]
    assert "roundtrip" in client.get("/api/languages").json()["languages"]


def test_import_refuses_to_silently_overwrite_an_existing_language(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Dup Test", "seed": 1, "llm": "fake"})
    exported = client.get("/api/languages/dup-test/export").json()

    blocked = client.post("/api/languages/import", json={"data": exported})
    assert blocked.status_code == 409

    allowed = client.post("/api/languages/import", json={"data": exported, "overwrite": True})
    assert allowed.status_code == 200


def test_import_rejects_data_that_is_not_a_valid_language(client):
    response = client.post("/api/languages/import", json={"data": {"not": "a language"}})
    assert response.status_code == 400


def test_list_reference_languages_only_includes_ones_with_a_curated_lexicon(client):
    body = client.get("/api/reference-languages").json()
    names = {entry["name"] for entry in body["languages"]}
    assert "Dutch" in names
    dutch = next(e for e in body["languages"] if e["name"] == "Dutch")
    assert dutch["words"] > 0
    assert dutch["tonal"] is False
    # Every listed language genuinely has a real lexicon -- curated_profiles
    # itself already filters this, confirmed here rather than trusted blind.
    from conlang_generator.generation.reference_languages import real_lexicon

    for entry in body["languages"]:
        assert real_lexicon.real_words(entry["name"])


def test_get_reference_lexicon_returns_real_curated_words(client):
    body = client.get("/api/reference-languages/Dutch/lexicon").json()
    assert body["name"] == "Dutch"
    water = next(e for e in body["words"] if e["gloss"] == "water")
    assert water["spelling"] == "water"
    assert {"gloss", "spelling", "ipa", "loan", "flagged"} <= water.keys()


def test_get_reference_lexicon_flags_a_known_transcription_issue(client):
    body = client.get("/api/reference-languages/Dutch/lexicon").json()
    news = next(e for e in body["words"] if e["gloss"] == "news")
    assert news["flagged"]  # "illegal cluster/coda" -- niws's own real transcription issue
    assert not news["loan"]


def test_get_reference_lexicon_marks_loanwords(client):
    body = client.get("/api/reference-languages/Basque/lexicon").json()
    loans = [e for e in body["words"] if e["loan"]]
    assert loans
    assert all(e["flagged"] is None for e in loans)  # never flagged on being a loan alone


def test_get_reference_lexicon_for_an_unknown_language_is_404(client):
    response = client.get("/api/reference-languages/NotARealLanguage/lexicon")
    assert response.status_code == 404


def test_generate_reports_source_language_weights_in_the_saved_spec(client):
    # The form's own per-source-language weight input (index.html's own
    # ".sl-weight" rows) -- confirms a weight actually reaches the saved
    # language's own traits, not just that the request is accepted.
    client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Weighted", "seed": 3, "llm": "fake",
            "source_languages": [{"name": "Dutch", "weight": 0.8}, {"name": "German", "weight": 0.2}],
        },
    )
    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    language = YamlLanguageRepository(webui_app.LANGUAGES_DIR).load("weighted")
    traits = language.spec.traits
    weight_by_name = dict(zip(traits.source_languages, traits.source_language_weights))
    assert weight_by_name["Dutch"] == 0.8
    assert weight_by_name["German"] == 0.2


def test_generate_applies_axis_source_language_weights_to_the_saved_spec(client):
    # The web equivalent of the CLI's own repeatable
    # --<axis>-source-language-weight NAME=VALUE flags -- confirms an
    # axis-specific override reaches the saved language's own traits,
    # independently of the shared source_language_weights field.
    client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Axis Weighted", "seed": 3, "llm": "fake",
            "source_languages": [{"name": "Korean", "weight": 0.5}, {"name": "Mongolian", "weight": 0.5}],
            "axis_source_language_weights": {
                "phonology_onset": {"Korean": 0.9, "Mongolian": 0.1},
                "romanization": {"Korean": 0.1, "Mongolian": 0.9},
            },
        },
    )
    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    language = YamlLanguageRepository(webui_app.LANGUAGES_DIR).load("axis-weighted")
    traits = language.spec.traits
    onset_by_name = dict(zip(traits.source_languages, traits.phonology_onset_source_language_weights))
    romanization_by_name = dict(zip(traits.source_languages, traits.romanization_source_language_weights))
    assert onset_by_name == {"Korean": 0.9, "Mongolian": 0.1}
    assert romanization_by_name == {"Korean": 0.1, "Mongolian": 0.9}
    # An axis left out of the request must stay untouched (empty -- still
    # inheriting source_language_weights), not silently defaulted to
    # something else.
    assert traits.grammar_source_language_weights == ()


def test_generate_rejects_an_unknown_axis_name_in_axis_source_language_weights(client):
    response = client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Axis Bad", "seed": 1, "llm": "fake",
            "source_languages": [{"name": "Korean", "weight": 1.0}],
            "axis_source_language_weights": {"not_a_real_axis": {"Korean": 1.0}},
        },
    )
    assert response.status_code == 400


def test_generate_applies_trait_overrides(client):
    # The web equivalent of the CLI's own repeatable --trait NAME=VALUE.
    body = client.post(
        "/api/generate",
        json={
            "prompt": "a plain language", "name": "Trait Web", "seed": 1, "llm": "fake",
            "trait_overrides": {"tone_sandhi": 0.9, "altitude": -0.7},
        },
    ).json()
    assert body["traits"]["tone_sandhi"] == 0.9
    assert body["traits"]["altitude"] == -0.7


def test_generate_rejects_an_unknown_trait_override_name(client):
    response = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Bad Trait", "seed": 1, "llm": "fake", "trait_overrides": {"not_a_trait": 0.5}},
    )
    assert response.status_code == 400
    assert "not_a_trait" in response.json()["detail"]


def test_generate_rejects_an_out_of_range_trait_override_value(client):
    response = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Bad Trait Range", "seed": 1, "llm": "fake", "trait_overrides": {"altitude": 2.0}},
    )
    assert response.status_code == 400


def test_generate_rejects_the_dedicated_strictness_fields_own_names_as_trait_overrides(client):
    # source_language_strictness/source_word_strictness already have their
    # own dedicated strictness/word_strictness request fields -- one way
    # to set each, not two, the same exclusion cli/main.py's own
    # _parse_trait_overrides makes.
    response = client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Strictness As Trait", "seed": 1, "llm": "fake",
            "trait_overrides": {"source_language_strictness": 0.5},
        },
    )
    assert response.status_code == 400


def test_options_endpoint_lists_the_graded_trait_fields(client):
    opts = client.get("/api/options").json()
    assert "tone_sandhi" in opts["graded_trait_fields"]
    assert "altitude" in opts["graded_trait_fields"]
    assert "source_language_strictness" not in opts["graded_trait_fields"]
    assert len(opts["graded_trait_fields"]) == 24


def test_options_endpoint_serves_the_grammar_trait_glossary(client):
    glossary = client.get("/api/options").json()["glossary"]
    assert glossary["traits"]["altitude"]["kind"] == "bipolar"
    assert glossary["grammar"]["has_overt_copula"]["values"]["true"]
    assert glossary["simple"]["cases"]
    assert glossary["advanced_options"]["force_tonal"]["summary"]
    assert glossary["advanced_options"]["orthography_style"]["values"]["wade-giles-style"]


def test_options_endpoint_lists_models_with_a_price_per_task(client):
    models = client.get("/api/options").json()["models"]
    assert len(models) == 4  # the real, paid models -- "fake-llm" is excluded, it has no real price
    for entry in models:
        assert entry["id"] and entry["label"]
        assert entry["price_per_million"]["input"] > 0 and entry["price_per_million"]["output"] > 0
        for task in ("classifier", "word_selection", "translation"):
            assert entry["estimated_price"][task] > 0


def test_generate_reports_the_chosen_models_in_the_saved_spec(client):
    client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Model Web", "seed": 1, "llm": "fake",
            "model": "claude-sonnet-5", "word_model": "claude-opus-5",
        },
    )
    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    language = YamlLanguageRepository(webui_app.LANGUAGES_DIR).load("model-web")
    assert language.spec.classifier_model == "claude-sonnet-5"
    assert language.spec.word_selection_model == "claude-opus-5"


def test_generate_response_reports_the_chosen_models(client):
    # Recorded in the saved spec already (see the test above) but never
    # surfaced in the API response itself before the web UI's "Generation
    # Details" summary section needed them.
    body = client.post(
        "/api/generate",
        json={
            "prompt": "p", "name": "Model Summary Web", "seed": 1, "llm": "fake",
            "model": "claude-sonnet-5", "word_model": "claude-opus-5",
        },
    ).json()
    assert body["classifier_model"] == "claude-sonnet-5"
    assert body["word_selection_model"] == "claude-opus-5"


def test_translate_accepts_a_translate_model_field(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Translate Model Web", "seed": 1, "llm": "fake"})
    response = client.post(
        "/api/translate",
        json={
            "lang": "translate-model-web", "text": "I see the mountain", "to": "conlang", "llm": "fake",
            "translate_model": "claude-sonnet-5",
        },
    )
    assert response.status_code == 200


def test_generate_reports_no_tone_data_for_a_non_tonal_language(client):
    # seed=19 -- re-found from seed=10 -> 25 -> 19. The first re-find (10
    # -> 25) was roadmap section 5's second follow-up pass porting two
    # more border rules (Swedish/Norwegian retroflexion-with-merger and
    # Yoruba vowel hiatus), growing the lottery's own candidate pool (13
    # -> 16); the second (25 -> 19) was that same pass's own follow-up
    # fix -- the lottery's `_select_border_rules` now filters out any
    # candidate rule whose own written symbols aren't in this run's own
    # resulting phoneme inventory (a real caught bug, see architecture/
    # OVERVIEW.md's entry), which changes how many `rng.random()` draws
    # the lottery consumes for a given seed. Same "seed-shift from new
    # content" pattern documented elsewhere in this project's history,
    # now the third re-find for this exact fixture.
    body = client.post("/api/generate", json={"prompt": "p", "name": "Silent Lang", "seed": 19, "llm": "fake"}).json()
    assert not body["grammar"]["tonal"]
    assert body["tone_system"] == {"levels": [], "sandhi": [], "lexical_sandhi": []}


def test_generate_reports_tone_levels_and_sandhi_for_a_tonal_language(client):
    # Strict Zulu -- real Meeussen's Rule (target="after", see
    # sound_change.py's own progressive-tone-sandhi work) round-trips all
    # the way out to the API, not just through internal generation.
    body = client.post(
        "/api/generate",
        json={
            "prompt": "Zulu", "name": "Zulu Web", "seed": 0, "llm": "fake",
            "source_languages": [{"name": "Zulu", "weight": None}], "strictness": 1.0,
        },
    ).json()
    assert body["grammar"]["tonal"]
    levels = body["tone_system"]["levels"]
    assert {entry["level"] for entry in levels} == {"high", "low"}
    # Real Chao pitch-level digits (core.phonology.TONE_CONTOURS), not just
    # the bare level name -- the exact gap architecture/OVERVIEW.md's own
    # "Contour representation" entry left open for the web UI specifically.
    assert {entry["digits"] for entry in levels} == {"55", "21"}
    assert all(entry["contour"] for entry in levels)
    assert body["tone_system"]["sandhi"] == [{"before": "high", "after": "high", "becomes": "low", "target": "after"}]


def test_tone_levels_include_a_real_example_word_from_this_languages_own_lexicon(client):
    # A tone has no language-independent "how to pronounce it" the way a
    # sound does, so its own example (for the frontend's click-to-popover
    # tone badge, mirroring the sound-inventory badges) is a real word
    # from *this* generated lexicon that actually carries the tone,
    # rather than a curated cross-language one.
    from conlang_generator.core.phonology import TONE_DIACRITICS

    body = client.post(
        "/api/generate",
        json={
            "prompt": "Zulu", "name": "Zulu Tone Example Web", "seed": 0, "llm": "fake",
            "source_languages": [{"name": "Zulu", "weight": None}], "strictness": 1.0,
        },
    ).json()
    levels = body["tone_system"]["levels"]
    assert levels
    found_one_example = False
    for entry in levels:
        assert "example" in entry
        if entry["example"] is not None:
            found_one_example = True
            assert TONE_DIACRITICS[entry["level"]] in entry["example"]["ipa"]
            assert entry["example"]["gloss"]
            assert entry["example"]["romanization"]
    assert found_one_example


def test_lexicon_entries_report_their_own_real_spoken_sandhi_form(client):
    # Same strict-Zulu fixture as the tone_system test above -- a
    # per-lexicon-row "play" button needs each word's own real spoken
    # form (sandhi applied within that one word, isolated from every
    # other dictionary entry -- see _language_summary's own comment on
    # why this is never batched across the whole lexicon), not just its
    # unmodified citation IPA.
    # seed=17 -- re-found from seed=16 after the word-formation pass's own
    # core-lexicon planning pre-pass made every eligible gloss roll
    # `compound_likelihood` during generation itself, shifting the shared
    # rng stream's own draw sequence, which shifted which word at this
    # strict-Zulu fixture actually ends up as "dog" and whether Meeussen's
    # Rule fires on it -- same "seed-shift from new content" pattern
    # documented elsewhere in this project's history. Re-found again,
    # seed=17 -> 40, after the romanization rng split (docs/ROADMAP.md
    # section 7) shifted downstream draws the same way. Re-found again,
    # seed=40 -> 6, after `word_builder._build_onset`/`_build_coda`/
    # `_choose_nucleus` were rewritten to draw from one flat weighted pool
    # instead of a cascade of independent cluster-vs-single rolls,
    # changing how many `rng` draws each syllable consumes. Re-found again,
    # seed=6 -> 20, after roadmap section 5's follow-up survey pass ported
    # four more border rules, growing the lottery's own candidate pool.
    # Re-found again, seed=20 -> 31, after that survey's own voicing-
    # assimilation follow-up ported four more (Polish/Russian/Serbo-
    # Croatian/Dutch), growing the pool again.
    body = client.post(
        "/api/generate",
        json={
            "prompt": "Zulu", "name": "Zulu Sandhi Web", "seed": 31, "llm": "fake",
            "source_languages": [{"name": "Zulu", "weight": None}], "strictness": 1.0,
        },
    ).json()
    dog = next(e for e in body["lexicon"] if e["gloss"] == "dog")
    assert dog["ipa"] != dog["spoken_ipa"]  # Meeussen's Rule firing on its own internal High-High
    assert len(dog["ipa"]) == len(dog["spoken_ipa"])  # a tone mark swapped, not a symbol added/removed
    # Every entry has the field, even when sandhi changes nothing.
    assert all("spoken_ipa" in e for e in body["lexicon"])
    unaffected = [e for e in body["lexicon"] if e["ipa"] == e["spoken_ipa"]]
    assert unaffected  # most words have no internal trigger at all


def test_lexicon_entries_report_their_own_real_word_provenance(client):
    body = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Real Dutch Web", "seed": 3, "llm": "fake", "vocabulary_size": 60,
              "source_languages": [{"name": "Dutch", "weight": None}], "strictness": 1.0, "word_strictness": 1.0},
    ).json()
    real_entries = [e for e in body["lexicon"] if e["provenance"]]
    assert len(real_entries) == body["real_words"]
    assert all(e["provenance"].startswith("real") and "Dutch" in e["provenance"] for e in real_entries)
    invented = [e for e in body["lexicon"] if e not in real_entries]
    assert all(e["provenance"] is None for e in invented)


def test_get_unknown_language_is_404(client):
    response = client.get("/api/languages/does-not-exist")
    assert response.status_code == 404


def test_lexicon_edit_updates_romanization_and_persists(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Test", "seed": 1, "llm": "fake"})
    body = client.post(
        "/api/languages/edit-test/lexicon/edit", json={"gloss": "water", "romanization": "wassermann"}
    ).json()
    water = next(e for e in body["lexicon"] if e["gloss"] == "water")
    assert water["romanization"] == "wassermann"

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    reloaded = YamlLanguageRepository(webui_app.LANGUAGES_DIR).load("edit-test")
    assert reloaded.lexicon.by_gloss("water").romanization == "wassermann"
    assert "manually edited 'water'" in reloaded.history[-1]
    assert "(manually edited)" in reloaded.lexicon.by_gloss("water").notes


def test_lexicon_edit_updates_ipa_and_recomputes_tones(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Tones", "seed": 1, "llm": "fake"})
    body = client.post("/api/languages/edit-tones/lexicon/edit", json={"gloss": "water", "ipa": "akwa"}).json()
    water = next(e for e in body["lexicon"] if e["gloss"] == "water")
    assert water["ipa"] == "akwa"
    assert water["spoken_ipa"] == "akwa"  # no sandhi rule fires on this toneless word


def test_lexicon_edit_twice_does_not_duplicate_the_edited_note(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Twice", "seed": 1, "llm": "fake"})
    client.post("/api/languages/edit-twice/lexicon/edit", json={"gloss": "water", "romanization": "a"})
    client.post("/api/languages/edit-twice/lexicon/edit", json={"gloss": "water", "romanization": "b"})

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    entry = YamlLanguageRepository(webui_app.LANGUAGES_DIR).load("edit-twice").lexicon.by_gloss("water")
    assert entry.notes.count("(manually edited)") == 1


def test_lexicon_edit_rejects_ipa_with_an_unmodeled_symbol(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Bad Ipa", "seed": 1, "llm": "fake"})
    response = client.post("/api/languages/edit-bad-ipa/lexicon/edit", json={"gloss": "water", "ipa": "xyz123"})
    assert response.status_code == 400


def test_lexicon_edit_rejects_empty_romanization_or_ipa(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Empty", "seed": 1, "llm": "fake"})
    assert client.post("/api/languages/edit-empty/lexicon/edit", json={"gloss": "water", "romanization": "  "}).status_code == 400
    assert client.post("/api/languages/edit-empty/lexicon/edit", json={"gloss": "water", "ipa": ""}).status_code == 400


def test_lexicon_edit_rejects_an_unknown_gloss(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Unknown", "seed": 1, "llm": "fake"})
    response = client.post(
        "/api/languages/edit-unknown/lexicon/edit", json={"gloss": "not-a-real-gloss", "romanization": "x"}
    )
    assert response.status_code == 404


def test_lexicon_edit_rejects_an_unknown_language(client):
    response = client.post("/api/languages/does-not-exist/lexicon/edit", json={"gloss": "water", "romanization": "x"})
    assert response.status_code == 404


def test_lexicon_edit_requires_at_least_one_field(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Edit Nothing", "seed": 1, "llm": "fake"})
    response = client.post("/api/languages/edit-nothing/lexicon/edit", json={"gloss": "water"})
    assert response.status_code == 400


def test_translate_to_conlang_and_back_round_trips(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Translator Test", "seed": 2, "llm": "fake"})
    to_conlang = client.post(
        "/api/translate", json={"lang": "Translator Test", "text": "I see the mountain", "to": "conlang", "llm": "fake"}
    )
    assert to_conlang.status_code == 200
    conlang_body = to_conlang.json()
    assert conlang_body["text"]
    assert conlang_body["ipa"]

    to_english = client.post(
        "/api/translate", json={"lang": "Translator Test", "text": conlang_body["text"], "to": "english", "llm": "fake"}
    )
    assert to_english.status_code == 200
    assert "mountain" in to_english.json()["text"].lower()


def test_translate_against_unknown_language_is_404(client):
    response = client.post("/api/translate", json={"lang": "nope", "text": "hi", "to": "conlang", "llm": "fake"})
    assert response.status_code == 404


def test_translate_rejects_an_invalid_direction(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Dir Test", "seed": 2, "llm": "fake"})
    response = client.post("/api/translate", json={"lang": "Dir Test", "text": "hi", "to": "sideways", "llm": "fake"})
    assert response.status_code == 400


def test_cost_endpoint_reflects_generation_spend(client):
    before = client.get("/api/cost").json()
    client.post("/api/generate", json={"prompt": "p", "name": "Cost Test", "seed": 2, "llm": "fake"})
    after = client.get("/api/cost").json()
    assert after["total_cost_usd"] == before["total_cost_usd"] == 0.0  # fake backend, always free


def test_cost_reset_zeroes_calls_and_empties_the_log(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Cost Reset Test", "seed": 2, "llm": "fake"})
    assert client.get("/api/cost").json()["num_calls"] > 0
    assert client.get("/api/llm-log").json()["entries"]

    after_reset = client.post("/api/cost/reset").json()

    assert after_reset == {"total_cost_usd": 0.0, "num_calls": 0, "by_model": {}}
    assert client.get("/api/cost").json()["num_calls"] == 0
    assert client.get("/api/llm-log").json()["entries"] == []


def test_cost_reset_is_a_no_op_when_there_is_nothing_to_discard(client):
    assert client.post("/api/cost/reset").json()["num_calls"] == 0


def test_llm_log_endpoint_is_empty_before_any_call(client):
    response = client.get("/api/llm-log")
    assert response.status_code == 200
    assert response.json() == {"entries": []}


def test_llm_log_endpoint_records_fake_backend_calls_with_full_text(client):
    # docs/DEFERRED.md's "See the actual LLM prompts used for a translation"
    # item -- the fake backend's own calls are logged too, just at $0 (it is
    # still wrapped in `CostTrackingLLMClient`, only `CachingLLMClient` is
    # skipped for it).
    client.post("/api/generate", json={"prompt": "p", "name": "Log Test", "seed": 2, "llm": "fake"})

    response = client.get("/api/llm-log")
    assert response.status_code == 200
    entries = response.json()["entries"]
    assert len(entries) > 0
    first = entries[0]
    assert first["model"]
    assert first["purpose"]
    assert first["cost_usd"] == 0.0
    assert first["system"] or first["prompt"]  # real text was recorded, not just metadata
    assert first["response_text"]


def test_llm_log_endpoint_respects_limit_query_param(client):
    client.post("/api/generate", json={"prompt": "p", "name": "Log Limit Test", "seed": 2, "llm": "fake"})
    response = client.get("/api/llm-log?limit=1")
    assert response.status_code == 200
    assert len(response.json()["entries"]) == 1


def test_options_endpoint_lists_orthography_choices(client):
    response = client.get("/api/options")
    assert response.status_code == 200
    body = response.json()
    assert "monoletter" in body["exotic_symbol_styles"]
    assert "none" in body["vowel_length_styles"]
    assert isinstance(body["orthography_styles"], list) and len(body["orthography_styles"]) > 0


def test_generate_rejects_an_unknown_orthography_style(client):
    response = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Bad Style", "seed": 0, "llm": "fake", "orthography_style": "not-a-real-style"},
    )
    assert response.status_code == 400


def test_options_endpoint_reports_tts_backend_availability(client):
    response = client.get("/api/options")
    backends = response.json()["tts_backends"]
    assert backends["none"] is True
    assert backends["espeak"] == _ESPEAK_AVAILABLE
    assert backends["sapi"] == _IS_WINDOWS
    assert backends["piper"] == (tts.available_backends()["piper"])


def test_pronounce_rejects_the_none_backend(client):
    response = client.post("/api/pronounce", json={"ipa": "kat", "tts": "none"})
    assert response.status_code == 400


def test_pronounce_rejects_empty_ipa(client):
    response = client.post("/api/pronounce", json={"ipa": "   ", "tts": "espeak"})
    assert response.status_code == 400


def test_pronounce_reports_503_when_the_backend_is_unavailable(client, monkeypatch):
    class _AlwaysFailsClient:
        def synthesize(self, ipa_text, output_path):
            return False

        def cache_identity(self):
            return "always-fails"

    monkeypatch.setattr(
        webui_app.tts, "build_tts_client", lambda kind, sapi_worker=None, piper_client=None: _AlwaysFailsClient()
    )
    response = client.post("/api/pronounce", json={"ipa": "kat", "tts": "espeak"})
    assert response.status_code == 503


@pytest.mark.skipif(not _IS_WINDOWS, reason="SAPI is Windows-only")
def test_pronounce_synthesizes_a_single_word_with_sapi(client):
    response = client.post("/api/pronounce", json={"ipa": "kat", "tts": "sapi"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert len(response.content) > 0


@pytest.mark.skipif(not _IS_WINDOWS, reason="SAPI is Windows-only")
@pytest.mark.slow
def test_pronounce_synthesizes_a_multi_word_sentence_with_sapi(client):
    single = client.post("/api/pronounce", json={"ipa": "kat", "tts": "sapi"}).content
    sentence = client.post("/api/pronounce", json={"ipa": "kat mat", "tts": "sapi"}).content
    assert len(sentence) > len(single)  # two words (plus inter-word silence) outlasts one


@pytest.mark.skipif(not _ESPEAK_AVAILABLE, reason="espeak-ng not installed on this machine")
def test_pronounce_synthesizes_with_espeak(client):
    response = client.post("/api/pronounce", json={"ipa": "kat", "tts": "espeak"})
    assert response.status_code == 200
    assert len(response.content) > 0


@pytest.mark.skipif(not _PIPER_AVAILABLE, reason="piper not installed or voice not downloaded on this machine")
def test_pronounce_synthesizes_with_piper(client):
    response = client.post("/api/pronounce", json={"ipa": "kat", "tts": "piper"})
    assert response.status_code == 200
    assert len(response.content) > 0


@pytest.mark.skipif(not _PIPER_AVAILABLE, reason="piper not installed or voice not downloaded on this machine")
def test_the_webui_reuses_one_piper_client_across_separate_pronounce_requests(client, monkeypatch):
    # Same reasoning as the SAPI-worker reuse test -- a uvicorn server
    # process is long-lived across many requests, so only the very first
    # "piper"/"auto" request on that server should pay Piper's own real
    # ~2.2-2.4s voice-load cost.
    monkeypatch.setattr(webui_app, "_piper_client", None)  # isolate from any other test's leftover singleton
    constructed = []
    real_init = tts.PiperTTSClient.__init__

    def counting_init(self):
        constructed.append(self)
        real_init(self)

    monkeypatch.setattr(tts.PiperTTSClient, "__init__", counting_init)

    first = client.post("/api/pronounce", json={"ipa": "kat", "tts": "piper"})
    second = client.post("/api/pronounce", json={"ipa": "mat", "tts": "piper"})
    assert first.status_code == 200 and second.status_code == 200
    assert len(constructed) == 1  # the same client served both requests

    monkeypatch.setattr(webui_app, "_piper_client", None)  # don't leak into other tests


def test_generate_word_selection_defaults_to_algorithmic_and_round_trips(client):
    body = client.post("/api/generate", json={"prompt": "p", "name": "Ws Default", "seed": 2, "llm": "fake"}).json()
    assert body["grammar"]["word_selection"] == "algorithmic"
    fetched = client.get("/api/languages/ws-default").json()
    assert fetched["grammar"]["word_selection"] == "algorithmic"


def test_generate_accepts_llm_word_selection(client):
    body = client.post(
        "/api/generate", json={"prompt": "p", "name": "Ws Llm", "seed": 2, "llm": "fake", "word_selection": "llm"}
    ).json()
    assert body["grammar"]["word_selection"] == "llm"
    assert len(body["lexicon"]) > 40


def test_generate_rejects_an_invalid_word_selection(client):
    response = client.post(
        "/api/generate", json={"prompt": "p", "name": "Ws Bad", "seed": 2, "llm": "fake", "word_selection": "psychic"}
    )
    assert response.status_code == 400


def test_generate_respects_vocabulary_size_and_defaults_to_400(client):
    default = client.post("/api/generate", json={"prompt": "p", "name": "Vs Default", "seed": 2, "llm": "fake"}).json()
    assert len(default["lexicon"]) >= 390
    small = client.post(
        "/api/generate", json={"prompt": "p", "name": "Vs Small", "seed": 2, "llm": "fake", "vocabulary_size": 60}
    ).json()
    assert 55 <= len(small["lexicon"]) <= 70


def test_generate_rejects_an_out_of_range_vocabulary_size(client):
    for bad in (0, 100000):
        response = client.post(
            "/api/generate", json={"prompt": "p", "name": "Vs Bad", "seed": 2, "llm": "fake", "vocabulary_size": bad}
        )
        assert response.status_code == 400


def test_options_endpoint_reports_the_max_vocabulary_size(client):
    assert client.get("/api/options").json()["max_vocabulary_size"] > 400


def test_generate_reports_and_accepts_the_foreign_names_trait(client):
    auto = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Fn Auto", "seed": 2, "llm": "fake", "vocabulary_size": 40,
              "source_languages": [{"name": "Mandarin", "weight": None}], "strictness": 1.0},
    ).json()
    assert auto["grammar"]["foreign_names"] == "adapt"  # derived from the source language
    forced = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Fn Keep", "seed": 2, "llm": "fake", "vocabulary_size": 40,
              "foreign_names": "keep"},
    ).json()
    assert forced["grammar"]["foreign_names"] == "keep"


def test_generate_rejects_an_invalid_foreign_names_value(client):
    response = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Fn Bad", "seed": 2, "llm": "fake", "foreign_names": "translate"},
    )
    assert response.status_code == 400


def test_generate_with_real_words_and_evolution_reports_them_and_warns_on_a_split_vocabulary(client):
    body = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Real Dutch", "seed": 3, "llm": "fake", "vocabulary_size": 60,
              "source_languages": [{"name": "Dutch", "weight": None}], "strictness": 1.0,
              "word_strictness": 1.0, "evolve_years": 200},
    ).json()
    assert body["real_words"] > 30
    assert body["grammar"]["evolved_years"] == 200
    assert body["warnings"] == []
    split = client.post(
        "/api/generate",
        json={"prompt": "p", "name": "Split", "seed": 3, "llm": "fake", "vocabulary_size": 60,
              "source_languages": [{"name": "Dutch", "weight": None}], "strictness": 0.1, "word_strictness": 1.0},
    ).json()
    assert len(split["warnings"]) == 1


def test_generate_rejects_out_of_range_word_strictness_and_evolve_years(client):
    for extra in ({"word_strictness": 1.5}, {"evolve_years": -1}):
        response = client.post(
            "/api/generate", json={"prompt": "p", "name": "Bad Range", "seed": 3, "llm": "fake", **extra}
        )
        assert response.status_code == 400
