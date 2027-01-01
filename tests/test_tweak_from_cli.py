"""Tests for ``generate --tweak-from``/``--words`` -- the CLI entry point
for "Tweaking an existing language" item 5 (``docs/DEFERRED.md``), thin
plumbing over the already-tested ``generator.regenerate_phonology``/
``regenerate_phonology_adapt_words`` (mirrors how ``--evolve-from`` is
itself only plumbing over ``sound_change.evolve_language``, not separately
unit-tested beyond its own CLI-level validation)."""

import conlang_generator.cli.main as cli_main
from typer.testing import CliRunner


def _runner(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_main, "LANGUAGES_DIR", tmp_path / "conlangs")
    monkeypatch.setattr(cli_main, "CACHE_DIR", tmp_path / "cache")
    return CliRunner()


def _make_base(runner, name="tweak-base"):
    result = runner.invoke(
        cli_main.app,
        ["generate", "--prompt", "p", "--name", name, "--seed", "5", "--llm", "fake", "--vocabulary-size", "10"],
    )
    assert result.exit_code == 0
    return result


def test_tweak_from_requires_words(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)
    result = runner.invoke(
        cli_main.app,
        ["generate", "--tweak-from", "tweak-base", "--name", "x", "--prompt", "ignored", "--llm", "fake"],
    )
    assert result.exit_code == 1
    assert "--words" in result.output


def test_tweak_from_rejects_an_invalid_words_value(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)
    result = runner.invoke(
        cli_main.app,
        ["generate", "--tweak-from", "tweak-base", "--name", "x", "--words", "bogus", "--prompt", "ignored", "--llm", "fake"],
    )
    assert result.exit_code == 1
    assert "--words" in result.output


def test_tweak_from_rejects_a_grammar_affecting_trait(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base", "--name", "x", "--words", "regenerate",
            "--trait", "social_hierarchy=0.5", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 1
    assert "social_hierarchy" in result.output


def test_tweak_from_rejects_a_nonexistent_base_language(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        ["generate", "--tweak-from", "does-not-exist", "--name", "x", "--words", "regenerate", "--prompt", "p", "--llm", "fake"],
    )
    assert result.exit_code == 1
    assert "does-not-exist" in result.output


def test_tweak_from_regenerate_words_saves_a_new_language_with_a_fresh_lexicon(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base", "--name", "tweak-regen", "--words", "regenerate",
            "--trait", "aesthetic_harshness=0.9", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0
    assert "Tweaked 'tweak-base' -> 'tweak-regen'" in result.output
    assert "words: regenerate" in result.output

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    base = repo.load("tweak-base")
    tweaked = repo.load("tweak-regen")
    assert tweaked.grammar.word_order == base.grammar.word_order
    assert [e.ipa for e in tweaked.lexicon.entries] != [e.ipa for e in base.lexicon.entries]


def test_tweak_from_regenerate_words_threads_a_forced_onset_exclusion_through(tmp_path, monkeypatch):
    # Real gap this closes: regenerate_phonology used to only ever take
    # trait_overrides, so --force-onset-exclude/--force-coda-frequency
    # (CLI-only flags on the fresh-generation path) were silently inert
    # under --tweak-from --words regenerate even though both flags parse
    # fine there -- the override just never reached GenerationSpec.
    runner = _runner(tmp_path, monkeypatch)
    base_result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "tweak-base-q", "--seed", "5", "--llm", "fake",
            "--vocabulary-size", "10", "--example", "x=q|q|noun",
        ],
    )
    assert base_result.exit_code == 0
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base-q", "--name", "tweak-regen-q", "--words", "regenerate",
            "--force-onset-exclude", "q", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    tweaked = repo.load("tweak-regen-q")
    assert "q" in tweaked.phonology.consonant_symbols()
    assert "q" in tweaked.syllable_structure.excluded_onset_consonants


def test_tweak_from_regenerate_words_threads_a_forced_cluster_exclusion_through(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    base_result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "tweak-base-pp", "--seed", "5", "--llm", "fake",
            "--vocabulary-size", "10", "--trait", "contact_intensity=1.0",
        ],
    )
    assert base_result.exit_code == 0
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base-pp", "--name", "tweak-regen-pp", "--words", "regenerate",
            "--force-exclude-cluster", "p,p", "--force-exclude-cluster", "t,t", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    tweaked = repo.load("tweak-regen-pp")
    assert ("p", "p") not in tweaked.syllable_structure.allowed_onset_clusters
    assert ("p", "p") not in tweaked.syllable_structure.allowed_coda_clusters
    assert ("t", "t") not in tweaked.syllable_structure.allowed_onset_clusters
    assert ("t", "t") not in tweaked.syllable_structure.allowed_coda_clusters


def test_force_exclude_cluster_rejects_a_single_symbol(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "x", "--llm", "fake",
            "--force-exclude-cluster", "p",
        ],
    )
    assert result.exit_code == 1
    assert "--force-exclude-cluster" in result.output


def test_force_exclude_sound_removes_a_whole_ejective_from_the_inventory(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "no-ejectives", "--seed", "1", "--llm", "fake",
            "--source-language", "Georgian",
            "--force-exclude-sound", "tʼ", "--force-exclude-sound", "pʼ",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    language = repo.load("no-ejectives")
    symbols = language.phonology.consonant_symbols()
    assert "tʼ" not in symbols
    assert "pʼ" not in symbols


def test_exclude_romanization_bans_a_literal_spelling_outright(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "korean-no-doubling", "--seed", "1", "--llm", "fake",
            "--source-language", "Korean", "--strictness", "1.0",
            "--exclude-romanization", "tt", "--exclude-romanization", "pp", "--exclude-romanization", "kk",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    language = repo.load("korean-no-doubling")
    spellings = {rule.latin for rule in language.romanization.rules}
    assert "tt" not in spellings
    assert "pp" not in spellings
    assert "kk" not in spellings


def test_force_exclude_vowel_removes_a_vowel_from_the_inventory(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "no-oe", "--seed", "1", "--llm", "fake",
            "--source-language", "Korean",
            "--force-exclude-vowel", "øː", "--force-exclude-vowel", "ø",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    language = repo.load("no-oe")
    symbols = language.phonology.vowel_symbols()
    assert "øː" not in symbols
    assert "ø" not in symbols


def test_force_nucleus_frequency_overrides_a_vowels_own_sampling_weight(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "boosted-i", "--seed", "1", "--llm", "fake",
            "--force-nucleus-frequency", "i=7.5",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    language = repo.load("boosted-i")
    assert dict(language.syllable_structure.nucleus_symbol_multipliers)["i"] == 7.5


def test_force_romanization_wins_outright_over_a_korean_biased_schemes_own_curated_rule(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", "korean-th", "--seed", "1", "--llm", "fake",
            "--source-language", "Korean", "--strictness", "1.0",
            "--force-romanization", "tʼ=th",
        ],
    )
    assert result.exit_code == 0

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    language = repo.load("korean-th")
    by_ipa = {rule.ipa: rule.latin for rule in language.romanization.rules}
    assert by_ipa["tʼ"] == "th"


def test_tweak_from_adapt_words_keeps_the_same_glosses(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base", "--name", "tweak-adapt", "--words", "adapt",
            "--trait", "aesthetic_harshness=0.9", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0
    assert "words: adapt" in result.output

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    base = repo.load("tweak-base")
    tweaked = repo.load("tweak-adapt")
    assert [e.glosses for e in tweaked.lexicon.entries] == [e.glosses for e in base.lexicon.entries]


def test_tweak_from_with_an_orthography_flag_tweaks_spelling_not_phonology(tmp_path, monkeypatch):
    # "Tweaking an existing language" item 9 -- any orthography-forcing
    # flag set dispatches to regenerate_orthography instead, and doesn't
    # require --words at all (there's no regenerate/adapt distinction for
    # this axis).
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base", "--name", "tweak-ortho",
            "--orthography-style", "wade-giles-style", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0
    assert "orthography only" in result.output

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    base = repo.load("tweak-base")
    tweaked = repo.load("tweak-ortho")
    assert [e.ipa for e in tweaked.lexicon.entries] == [e.ipa for e in base.lexicon.entries]
    assert tweaked.grammar == base.grammar


def _make_base_with_script(runner, name="tweak-script-base"):
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--prompt", "p", "--name", name, "--seed", "5", "--llm", "fake",
            "--vocabulary-size", "10", "--own-script", "yes",
        ],
    )
    assert result.exit_code == 0
    return result


def test_tweak_from_with_a_script_trait_flag_tweaks_the_script_not_phonology(tmp_path, monkeypatch):
    # "Tweaking an existing language" item 11 -- any --script-trait set dispatches to
    # regenerate_script instead, doesn't require --words, and gives its own script-only diff tail
    # rather than the generic word-before/after loop.
    runner = _runner(tmp_path, monkeypatch)
    _make_base_with_script(runner)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-script-base", "--name", "tweak-script",
            "--script-trait", "stroke_continuity=1.0", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "script only" in result.output
    assert "Tweaked script traits: stroke_continuity=+1.00" in result.output

    from conlang_generator.storage.yaml_backend import YamlLanguageRepository

    repo = YamlLanguageRepository(tmp_path / "conlangs")
    base = repo.load("tweak-script-base")
    tweaked = repo.load("tweak-script")
    assert [e.ipa for e in tweaked.lexicon.entries] == [e.ipa for e in base.lexicon.entries]
    assert tweaked.grammar == base.grammar
    assert tweaked.script != base.script


def test_tweak_from_rejects_a_script_trait_on_a_language_with_no_script(tmp_path, monkeypatch):
    runner = _runner(tmp_path, monkeypatch)
    _make_base(runner)  # no --own-script -- no script to tweak
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-base", "--name", "x",
            "--script-trait", "stroke_continuity=1.0", "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 1
    assert "no invented script" in result.output


def test_tweak_from_with_both_orthography_and_script_flags_set_tweaks_orthography(tmp_path, monkeypatch):
    # Same silent-precedence convention as phonology-vs-orthography: orthography is checked first
    # and wins outright when both are set in one call.
    runner = _runner(tmp_path, monkeypatch)
    _make_base_with_script(runner)
    result = runner.invoke(
        cli_main.app,
        [
            "generate", "--tweak-from", "tweak-script-base", "--name", "tweak-both",
            "--orthography-style", "wade-giles-style", "--script-trait", "stroke_continuity=1.0",
            "--prompt", "ignored", "--llm", "fake",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "orthography only" in result.output
