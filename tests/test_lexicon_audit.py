"""The curated-lexicon audit: flags words a reference profile cannot produce,
reads sounds relative to the profile (no phantom prenasalized stops), and is
reachable from the CLI."""

from typer.testing import CliRunner

from conlang_generator.cli.main import app
from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.reference_languages import REFERENCE_LANGUAGES, lexicon_audit


def _profile(name):
    return next(p for p in REFERENCE_LANGUAGES if p.name == name)


def _audit_words(monkeypatch, language, words):
    monkeypatch.setattr(lexicon_audit, "real_words", lambda name: words if name == language else {})
    return lexicon_audit.audit_language(_profile(language))


def test_a_sound_outside_the_profile_is_flagged_and_counted(monkeypatch):
    audit = _audit_words(monkeypatch, "Finnish", {"a": ("kala", "kala"), "b": ("gala", "ʈala"), "c": ("gula", "ʈula")})
    assert audit.words == 3 and len(audit.off_inventory) == 2
    assert audit.off_symbols["ʈ"] == 2 and audit.flagged_rate == 2 / 3


def test_an_illegal_cluster_is_flagged_with_its_position(monkeypatch):
    audit = _audit_words(monkeypatch, "Finnish", {"a": ("ptak", "ptak"), "b": ("kala", "kala")})
    assert [i.gloss for i in audit.structure] == ["a"]
    assert audit.illegal_runs[("initial", "pt")] == 1


def test_a_legal_word_is_not_flagged(monkeypatch):
    audit = _audit_words(monkeypatch, "Finnish", {"a": ("kala", "kala"), "b": ("talo", "talo"), "c": ("kuu", "kuː")})
    assert audit.flagged == 0


def test_a_profile_without_prenasalized_stops_reads_nd_as_n_plus_d():
    # Italian "andare" must not be audited as containing the pool's prenasalized /nd/.
    for name in ("Italian", "Spanish", "Turkish", "Latin", "Portuguese"):
        audit = lexicon_audit.audit_language(_profile(name))
        assert not {"nd", "mb", "ŋg", "nz"} & set(audit.off_symbols), name


def test_a_profile_that_lists_prenasalized_stops_keeps_them():
    known = lexicon_audit._known_symbols("Swahili")
    assert "mb" in known and "nd" in known
    assert "nd" not in lexicon_audit._known_symbols("Italian")


def test_the_report_summarizes_and_lists_examples():
    audits = lexicon_audit.audit_all(("Finnish", "Malay"))
    report = lexicon_audit.format_report(audits, examples=2)
    assert report.splitlines()[0].startswith("language")
    assert "Finnish" in report and "Malay" in report and "illegal consonant runs" in report
    assert all(a.flagged == len(a.off_inventory) + len(a.structure) for a in audits)


def test_the_cli_command_reports_and_can_fail_on_a_threshold():
    runner = CliRunner()
    ok = runner.invoke(app, ["audit-lexicons", "Yoruba"])
    assert ok.exit_code == 0 and "Yoruba" in ok.output
    strict = runner.invoke(app, ["audit-lexicons", "Finnish", "--fail-above", "0.0"])
    assert strict.exit_code == 1
    assert runner.invoke(app, ["audit-lexicons", "NoSuchLanguage"]).exit_code == 1


def test_attested_pairs_bypass_the_sonority_check():
    from conlang_generator.generation import phonology_gen, sonority

    consonants = tuple(c for c in phonology_gen.ALL_CONSONANTS if c.ipa in ("s", "t", "ʃ", "p"))
    base = sonority.legal_onset_pairs(consonants)
    assert ("ʃ", "t") not in base  # falling sonority, not the plain s+stop exception
    assert ("ʃ", "t") in sonority.with_attested(base, (("ʃ", "t"), ("x", "y")), consonants)  # unknown sounds ignored
    assert ("x", "y") not in sonority.with_attested(base, (("x", "y"),), consonants)


def test_german_words_can_end_in_uvular_r():
    from conlang_generator.generation.reference_languages import lexicon_audit

    structure = lexicon_audit.profile_structure("German")
    assert "ʁ" not in structure.excluded_coda_consonants


def test_final_devoicing_only_bars_word_final_codas():
    from conlang_generator.core.phonology import SyllableStructure

    structure = SyllableStructure(max_coda=1, excluded_final_coda_consonants=("d",))
    assert structure.is_valid_syllable((), "a", ("d",))  # medial coda: fine
    assert not structure.is_valid_syllable((), "a", ("d",), final=True)
    assert structure.is_valid_syllable((), "a", ("t",), final=True)


def test_generated_strict_russian_words_never_end_in_a_voiced_obstruent():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    for seed in range(15):
        spec = GenerationSpec(
            prompt="p", seed=seed, traits=TraitProfile(source_languages=("Russian",), source_language_strictness=1.0)
        )
        inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(seed), spec)
        if not structure.excluded_final_coda_consonants:
            continue
        rng = random.Random(seed)
        for _ in range(60):
            word = word_builder.build_word(rng, inventory, structure, rng.choice((1, 2, 3)))
            assert word[-1] not in structure.excluded_final_coda_consonants, word


def test_turkish_keeps_its_voiced_fricatives_word_finally():
    import random

    from conlang_generator.generation import phonology_gen

    spec = GenerationSpec(
        prompt="p", seed=3, traits=TraitProfile(source_languages=("Turkish",), source_language_strictness=1.0)
    )
    _, structure, _, _ = phonology_gen.generate_phonology(random.Random(3), spec)
    assert "z" not in structure.excluded_final_coda_consonants


def test_reference_only_geminate_twins_exist_and_are_never_drawn():
    from conlang_generator.generation import phonology_gen

    twins = {c.ipa for c in phonology_gen._REFERENCE_ONLY_CONSONANTS if c.long}
    assert {"bː", "mː", "rː", "tʃː", "dˤː"} <= twins
    assert not twins & {c.ipa for c in phonology_gen._DRAWN_CONSONANTS}


def test_italian_words_carry_real_geminates_and_pass_the_audit():
    from conlang_generator.generation.reference_languages.real_lexicon import real_words

    ipa = real_words("Italian")
    assert any("tː" in v[1] for v in ipa.values())  # fatto/otto-style words use one long consonant, not "tt"
    assert not any("tt" in v[1].replace("tts", "") for v in ipa.values())  # (/tts/ is a geminate affricate, not modeled)


def test_strict_italian_geminates_are_medial_only():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    for seed in range(15):
        spec = GenerationSpec(
            prompt="p", seed=seed, traits=TraitProfile(source_languages=("Italian",), source_language_strictness=1.0)
        )
        inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(seed), spec)
        rng = random.Random(seed)
        for _ in range(60):
            word = word_builder.build_word(rng, inventory, structure, rng.choice((1, 2, 3)))
            plain = word.replace("ˈ", "")
            assert not plain.endswith(("kː", "tː", "pː", "sː", "nː", "lː", "mː", "rː", "fː", "bː")), word


def test_three_consonant_onsets_and_codas_need_a_listed_triple():
    from conlang_generator.core.phonology import SyllableStructure

    structure = SyllableStructure(
        max_onset=2, max_coda=2,
        allowed_onset_clusters=(("s", "t"), ("t", "r")), allowed_coda_clusters=(("n", "t"),),
        allowed_onset_triples=(("s", "t", "r"),), allowed_coda_triples=(("n", "t", "s"),),
    )
    assert structure.is_valid_syllable(("s", "t", "r"), "a", ())
    assert not structure.is_valid_syllable(("s", "p", "r"), "a", ())
    assert structure.is_valid_syllable((), "a", ("n", "t", "s"))
    assert not structure.is_valid_syllable((), "a", ("n", "t", "s", "k"))
    # without any triple listed, three consonants are never legal
    assert not SyllableStructure(max_onset=2, allowed_onset_clusters=(("s", "t"),)).is_valid_syllable(("s", "t", "r"), "a", ())


def test_strict_english_generates_str_words_and_invented_languages_do_not():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    spec = GenerationSpec(prompt="p", seed=4, traits=TraitProfile(source_languages=("English",), source_language_strictness=1.0))
    inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(4), spec)
    for seed in range(8):  # the cluster roll decides per seed; most strict English seeds get triples
        s = GenerationSpec(prompt="p", seed=seed, traits=TraitProfile(source_languages=("English",), source_language_strictness=1.0))
        inv, st, _, _ = phonology_gen.generate_phonology(random.Random(seed), s)
        symbols = {c.ipa for c in inv.consonants}
        assert all(x in symbols for triple in st.allowed_onset_triples for x in triple)
        if st.allowed_onset_triples:
            break
    else:
        raise AssertionError("no strict English seed produced onset triples")
    plain = GenerationSpec(prompt="p", seed=4, traits=TraitProfile())
    _, plain_structure, _, _ = phonology_gen.generate_phonology(random.Random(4), plain)
    assert plain_structure.allowed_onset_triples == () and plain_structure.allowed_coda_triples == ()
    rng = random.Random(1)
    for _ in range(200):
        word = word_builder.build_word(rng, inventory, structure, 2)
        assert word  # builds without tripping the syllable-validity assertion


def test_audit_structure_carries_the_profiles_triples():
    structure = lexicon_audit.profile_structure("English")
    assert ("s", "t", "r") in structure.allowed_onset_triples


def test_old_norse_and_icelandic_lexicons_fit_their_profiles_and_allow_final_geminates():
    for name in ("Old Norse", "Icelandic"):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate < 0.05, name
    icelandic = next(p for p in REFERENCE_LANGUAGES if p.name == "Icelandic")
    assert icelandic.final_geminates and {"iː", "aː", "ɔː"} <= set(icelandic.vowels)
    assert "ŋ" in icelandic.restricted_onset_consonants


def test_mandarin_and_korean_lexicons_fit_their_profiles():
    for name in ("Mandarin", "Korean"):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate < 0.03, name
    mandarin = next(p for p in REFERENCE_LANGUAGES if p.name == "Mandarin")
    assert {"tʰ", "tɕʰ", "tsʰ", "ə", "ɨ", "ɛ", "ɥ"} <= set(mandarin.symbols())
    assert ("ɕ", "j") in mandarin.attested_onset_clusters  # medial glides are onset clusters


def test_cantonese_tibetan_tamil_and_hindi_lexicons_fit_their_profiles():
    for name, limit in (("Cantonese", 0.01), ("Tibetan", 0.01), ("Tamil", 0.03), ("Hindi", 0.02)):
        (audit,) = lexicon_audit.audit_all((name,))
        assert audit.flagged_rate <= limit, (name, audit.flagged_rate)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert {"ɔ", "ø", "œ", "y"} <= set(by_name["Cantonese"].vowels)
    assert "ʔ" in by_name["Tibetan"].consonants and "ʔ" in by_name["Tibetan"].restricted_onset_consonants
    assert "ʈ" not in by_name["Tamil"].restricted_onset_consonants  # medial ʈ needs an onset slot


def test_welsh_georgian_zulu_and_xhosa_lexicons_fit_their_profiles():
    for name, limit in (("Welsh", 0.02), ("Georgian", 0.02), ("Zulu", 0.05), ("Xhosa", 0.05)):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate <= limit, (name, audit.flagged_rate)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert {"ɛ", "ɔ", "ɨ"} <= set(by_name["Welsh"].vowels)
    assert {"tʰ", "tsʼ", "ɣ"} <= set(by_name["Georgian"].consonants)
    assert {"mb", "nd", "ŋg"} <= set(by_name["Zulu"].consonants)  # prenasalized stops are units
    assert ("m", "n", "t") in by_name["Xhosa"].attested_onset_triples  # umntu


def test_word_final_only_profile_restriction_reaches_the_structure():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    spec = GenerationSpec(prompt="p", seed=2, traits=TraitProfile(source_languages=("Ancient Greek",), source_language_strictness=1.0))
    inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(2), spec)
    present = {s for s in ("p", "t", "k", "m", "l") if s in inventory.consonant_symbols()}
    assert present <= set(structure.excluded_final_coda_consonants)
    assert not set(structure.excluded_coda_consonants) & present  # but they may close a syllable inside a word
    rng = random.Random(1)
    for _ in range(100):
        word = word_builder.build_word(rng, inventory, structure, rng.choice((1, 2, 3)))
        assert word[-1] not in structure.excluded_final_coda_consonants, word


def test_nahuatl_hungarian_persian_and_ancient_greek_lexicons_fit_their_profiles():
    for name, limit in (("Nahuatl", 0.02), ("Hungarian", 0.02), ("Persian", 0.03), ("Ancient Greek", 0.03)):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate <= limit, (name, audit.flagged_rate)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert "ɔ" in by_name["Hungarian"].vowels and by_name["Hungarian"].final_geminates
    assert "ɲ" not in by_name["Hungarian"].restricted_onset_consonants  # nyelv, nyár
    assert {"iː", "uː"} <= set(by_name["Persian"].vowels)


def test_spanish_and_arabic_lexicons_fit_their_profiles():
    from conlang_generator.generation.reference_languages.real_lexicon import real_words

    for name, limit in (("Spanish", 0.01), ("Arabic", 0.05)):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate <= limit, (name, audit.flagged_rate)
    # Spanish is written phonemically: /b d g/, not the [β ð ɣ] allophones
    assert not any(c in ipa for _, ipa in real_words("Spanish").values() for c in "βðɣ")
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert by_name["Arabic"].final_geminates
    assert ("s", "j") in by_name["Spanish"].attested_onset_clusters


def test_vietnamese_swahili_bengali_and_mongolian_lexicons_fit_their_profiles():
    # Mongolian's own limit is looser than the other three: roadmap section 9 grew its real
    # corpus from 322 to 1872 entries via the Mongolian Wordnet (a broader lexical resource,
    # with more loanwords and complex derived forms than Korean/Latin's own narrower frequency-
    # list sources), landing at a measured ~9% structure-flagged rate -- an accepted, explained
    # tradeoff (see docs/LIMITATIONS.md), not chased down word by word.
    for name, limit in (("Vietnamese", 0.01), ("Swahili", 0.03), ("Bengali", 0.02), ("Mongolian", 0.10)):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate <= limit, (name, audit.flagged_rate)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert {"c", "ʈ", "ɣ", "ɤ"} <= set(by_name["Vietnamese"].symbols())
    assert ("m", "w") in by_name["Swahili"].attested_onset_clusters  # mwana, mwezi
    assert {"tʃʰ", "ʈ", "ɖ"} <= set(by_name["Bengali"].consonants) and by_name["Bengali"].final_geminates
    assert {"ts", "dz", "ɔː"} <= set(by_name["Mongolian"].symbols())


def test_khmer_nama_sumerian_navajo_and_arawakan_lexicons_fit_their_profiles():
    for name in ("Khmer", "Nama", "Sumerian", "Navajo", "Arawakan"):
        (audit,) = lexicon_audit.audit_all((name,))
        assert audit.flagged == 0, (name, audit.off_symbols, audit.illegal_runs)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert by_name["Sumerian"].coda_profile == "unrestricted"  # gub, sag, diš
    assert "tʃ" not in by_name["Khmer"].restricted_coda_consonants  # final -ch
    assert "g" in by_name["Arawakan"].consonants
    assert "d" not in by_name["Navajo"].consonants  # Navajo d is the unaspirated /t/, written d


def test_quechua_hebrew_pama_nyungan_and_japanese_lexicons_fit_their_profiles():
    for name in ("Quechua", "Hebrew", "Pama-Nyungan", "Japanese"):
        (audit,) = lexicon_audit.audit_all((name,))
        assert audit.flagged == 0, (name, audit.off_symbols, audit.illegal_runs)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert "tʃʼ" in by_name["Quechua"].consonants and set(by_name["Quechua"].vowels) == {"a", "i", "u"}  # e o are allophones
    assert "ts" in by_name["Hebrew"].consonants and "ts" in by_name["Japanese"].consonants
    assert ("k", "j") in by_name["Japanese"].attested_onset_clusters  # kya, kyo


def test_basque_danish_polish_italian_russian_and_old_norse_lexicons_fit_their_profiles():
    for name, limit in (("Basque", 0.03), ("Danish", 0.01), ("Polish", 0.01), ("Italian", 0.0), ("Russian", 0.01), ("Old Norse", 0.02)):
        (audit,) = lexicon_audit.audit_all((name,))
        assert not audit.off_inventory, (name, audit.off_symbols)
        assert audit.flagged_rate <= limit, (name, audit.flagged_rate)
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert "tsː" in by_name["Italian"].restricted_initial_consonants and "ts" in by_name["Italian"].consonants
    assert "z" not in by_name["Italian"].restricted_onset_consonants
    from conlang_generator.generation.reference_languages.real_lexicon import real_words

    assert not any("w" in ipa or "ɪ" in ipa for _, ipa in real_words("Danish").values())


def test_sanskrit_uses_syllabic_r_and_allows_root_final_consonants():
    from conlang_generator.generation.reference_languages.real_lexicon import real_words

    sanskrit = next(p for p in REFERENCE_LANGUAGES if p.name == "Sanskrit")
    assert "r\u0329" in sanskrit.vowels and "ã" in sanskrit.vowels
    assert sanskrit.restricted_coda_consonants == ()  # roots are cited bare: vac, labh, budh
    assert not any("r\u0325" in ipa for _, ipa in real_words("Sanskrit").values())  # ṛ is syllabic, not a voiceless trill
    (audit,) = lexicon_audit.audit_all(("Sanskrit",))
    assert audit.flagged == 0, audit.illegal_runs


def test_the_whole_curated_set_is_within_two_percent_and_loan_clusters_stay_out():
    audits = lexicon_audit.audit_all()
    total = sum(a.words for a in audits)
    assert sum(a.flagged for a in audits) / total < 0.02
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    # loan-only initial clusters were deliberately not admitted
    assert ("k", "r") not in by_name["Turkish"].attested_onset_clusters
    assert ("s", "t") not in by_name["Finnish"].attested_onset_clusters
    assert ("t", "ɾ") not in by_name["Basque"].attested_onset_clusters


def test_loan_tagged_words_are_read_normally_but_skipped_by_the_audit():
    from conlang_generator.generation.reference_languages.real_lexicon import loan_glosses, real_words

    assert {"sad", "cool", "sugar"} <= loan_glosses("Basque")
    assert "king" in loan_glosses("Turkish") and "king" in real_words("Turkish")  # still a usable real word
    assert loan_glosses("Sumerian") == frozenset() and loan_glosses("Not A Language") == frozenset()
    (default,) = lexicon_audit.audit_all(("Basque",))
    (with_loans,) = lexicon_audit.audit_all(("Basque",), include_loans=True)
    assert default.loans == len(loan_glosses("Basque")) and default.words == with_loans.words - default.loans
    assert with_loans.loans == 0
    assert with_loans.flagged > default.flagged  # triste, fruitua, ... only fail the native phonotactics


def test_audit_cli_reports_loans_and_can_include_them():
    result = CliRunner().invoke(app, ["audit-lexicons", "Basque"])
    assert result.exit_code == 0 and "loans" in result.output.splitlines()[0]
    with_loans = CliRunner().invoke(app, ["audit-lexicons", "Basque", "--include-loans"])
    assert with_loans.exit_code == 0


def test_four_consonant_clusters_need_a_listed_quad():
    from conlang_generator.core.phonology import SyllableStructure

    structure = SyllableStructure(
        max_onset=2, max_coda=2, allowed_onset_clusters=(("s", "t"),), allowed_coda_clusters=(("r", "s"),),
        allowed_onset_quads=(("f", "s", "t", "r"),), allowed_coda_quads=(("r", "s", "t", "r"),),
    )
    assert structure.is_valid_syllable(("f", "s", "t", "r"), "e", ())
    assert not structure.is_valid_syllable(("f", "s", "t", "l"), "e", ())
    assert structure.is_valid_syllable((), "y", ("r", "s", "t", "r"))
    assert not structure.is_valid_syllable((), "y", ("r", "s", "t", "r", "s"))
    assert not SyllableStructure(max_onset=2, allowed_onset_clusters=(("s", "t"),)).is_valid_syllable(("f", "s", "t", "r"), "e", ())


def test_word_initial_only_restriction_bars_the_first_syllable_alone():
    from conlang_generator.core.phonology import SyllableStructure

    structure = SyllableStructure(excluded_initial_onset_consonants=("sː",))
    assert not structure.is_valid_syllable(("sː",), "a", (), initial=True)
    assert structure.is_valid_syllable(("sː",), "a", ())  # a later syllable may open with it
    assert structure.is_valid_syllable(("s",), "a", (), initial=True)


def test_finnish_geminates_open_later_syllables_but_never_a_word():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    for name in ("Finnish", "Old Norse", "Russian", "Xhosa"):
        (audit,) = lexicon_audit.audit_all((name,))
        assert audit.flagged_rate < 0.02, (name, audit.flagged_rate)
    finnish = next(p for p in REFERENCE_LANGUAGES if p.name == "Finnish")
    assert set(finnish.restricted_initial_consonants) >= {"kː", "sː"} and "kː" not in finnish.restricted_onset_consonants
    spec = GenerationSpec(prompt="p", seed=3, traits=TraitProfile(source_languages=("Finnish",), source_language_strictness=1.0))
    inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(3), spec)
    geminates = tuple(c.ipa for c in inventory.consonants if c.long)
    rng = random.Random(1)
    words = [word_builder.build_word(rng, inventory, structure, rng.choice((1, 2, 3))) for _ in range(300)]
    assert not any(w.lstrip("ˈ").startswith(geminates) for w in words)
    assert not any(w.endswith(geminates) for w in words)
    assert any(g in w[1:-1] for w in words for g in geminates)


def test_old_norse_and_russian_carry_their_four_consonant_runs():
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert ("r", "s", "t", "r") in by_name["Old Norse"].attested_coda_quads  # þyrstr
    assert ("f", "s", "t", "rʲ") in by_name["Russian"].attested_onset_quads  # vstretit'


def test_every_geminate_profile_bars_word_initial_geminates_only():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    migrated = ("Italian", "Latin", "Arabic", "Hungarian", "Icelandic", "Old Norse", "Ancient Greek", "Japanese", "Turkish", "Welsh")
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    for name in migrated:
        profile = by_name[name]
        assert any(s.endswith("ː") for s in profile.restricted_initial_consonants), name
        assert not any(s.endswith("ː") for s in profile.restricted_onset_consonants), name  # no longer barred everywhere
        spec = GenerationSpec(
            prompt="p", seed=2,
            traits=TraitProfile(
                source_languages=(name,), source_language_strictness=1.0, phoneme_inventory_strictness=1.0
            ),
        )
        inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(2), spec)
        geminates = tuple(c.ipa for c in inventory.consonants if c.long)
        if not geminates:
            continue
        rng = random.Random(1)
        words = [word_builder.build_word(rng, inventory, structure, rng.choice((1, 2, 3))) for _ in range(300)]
        assert not any(w.lstrip("ˈ").startswith(geminates) for w in words), name
        if not profile.final_geminates:
            assert not any(w.endswith(geminates) for w in words), name


def test_french_and_portuguese_lexicons_use_real_nasal_vowels():
    from conlang_generator.generation.reference_languages.real_lexicon import real_words

    def by_spelling(name):
        return {spelling: ipa.replace("ˈ", "") for spelling, ipa in real_words(name).values()}  # stress is tested elsewhere

    french, portuguese = by_spelling("French"), by_spelling("Portuguese")
    assert french["vent"] == "vã" and french["bon"] == "bɔ̃" and french["main"] == "mɛ̃" and french["un"] == "ɛ̃"
    assert french["montagne"] == "mɔ̃taɲ" and french["enfant"] == "ãfã"
    assert portuguese["cinco"] == "sĩku" and portuguese["com"] == "kõ" and portuguese["entender"] == "ẽtẽdeɾ"
    # a consonant n stays before a vowel (comment, manière) and in a final "-ne"/"-nne" (personne, jaune)
    assert french["personne"] == "pɛʁsɔn" and french["jaune"] == "ʒon" and french["comment"] == "kɔmã"
    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    assert {"ã", "ɛ̃", "ɔ̃"} <= set(by_name["French"].vowels)


def test_word_position_restrictions_keep_medial_only_sounds_off_the_edges():
    import random

    from conlang_generator.generation import phonology_gen, word_builder

    def words(name, seed=2, count=300):
        spec = GenerationSpec(
            prompt="p", seed=seed,
            traits=TraitProfile(
                source_languages=(name,), source_language_strictness=1.0, phoneme_inventory_strictness=1.0
            ),
        )
        inventory, structure, _, _ = phonology_gen.generate_phonology(random.Random(seed), spec)
        rng = random.Random(1)
        return inventory, structure, [word_builder.build_word(rng, inventory, structure, rng.choice((1, 2, 3))) for _ in range(count)]

    by_name = {p.name: p for p in REFERENCE_LANGUAGES}
    # Tamil: retroflexes and geminates never open or (geminates) end a word, yet occur inside one
    inventory, structure, tamil = words("Tamil")
    edge = tuple(s for s in ("ʈ", "ɳ", "ɻ", "ɭ") + tuple(c.ipa for c in inventory.consonants if c.long) if s in {c.ipa for c in inventory.consonants})
    assert not any(w.lstrip("ˈ").startswith(edge) for w in tamil)
    assert not any(w.endswith(tuple(c.ipa for c in inventory.consonants if c.long)) for w in tamil)
    assert any(s in w[1:] for w in tamil for s in edge)  # a medial onset now
    # Icelandic: pre-aspirated stops are medial only (the new medial_only_consonants field)
    assert set(by_name["Icelandic"].medial_only_consonants) == {"ʰp", "ʰt", "ʰk"}
    inventory, structure, icelandic = words("Icelandic")
    pre = tuple(s for s in ("ʰp", "ʰt", "ʰk") if s in {c.ipa for c in inventory.consonants})
    assert set(pre) <= set(structure.excluded_initial_onset_consonants) & set(structure.excluded_final_coda_consonants)
    assert not any(w.lstrip("ˈ").startswith(pre) or w.endswith(pre) for w in icelandic)
    # English /ʒ/ is a legal medial onset (vision) but never opens a word
    assert "ʒ" in by_name["English"].restricted_initial_consonants and "ʒ" not in by_name["English"].restricted_onset_consonants
