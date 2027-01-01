import random

import pytest

from conlang_generator.core.lexicon import PartOfSpeech
from conlang_generator.core.phonology import (
    TONE_DIACRITICS,
    Consonant,
    Manner,
    Place,
    PhonemeInventory,
    ToneLevel,
    Vowel,
    VowelBackness,
    VowelHeight,
)
from conlang_generator.core.romanization import (
    ExoticSymbolStyle,
    OrthographyForce,
    PunctuationStyle,
    RomanizationRule,
    RomanizationScheme,
    SyllableBoundaryMarker,
    ToneMarkingStrategy,
    VowelLengthStrategy,
)
from conlang_generator.core.spec import SeedExample
from conlang_generator.generation import reference_languages
from conlang_generator.generation.phonology_gen import ALL_CONSONANTS, ALL_VOWELS
from conlang_generator.generation.reference_languages import REFERENCE_LANGUAGES, ReferenceLanguageProfile
from conlang_generator.generation.romanization_gen import (
    _CATEGORIES_BY_NAME,
    _DIACRITIC_TABLE,
    _DIGRAPH_TABLE,
    _MONOLETTER_TABLE,
    _WADE_GILES_TONE_MARKERS,
    _ZHUANG_TONE_MARKERS,
    _apply_orthography_drift,
    _category_from_scheme,
    _generate_doubling_rules,
    _generate_gemination_rules,
    _generate_length_rules,
    _reference_orthography,
    _roll_independent_axes,
    _roll_punctuation_style,
    _scheme_context,
    _seed_orthography_profile,
    evolve_romanization,
    generate_romanization,
)

_SEEDS = range(150)
_DUTCH = next(p for p in REFERENCE_LANGUAGES if p.name == "Dutch")
_MANDARIN = next(p for p in REFERENCE_LANGUAGES if p.name == "Mandarin")
_CONSONANT_BY_IPA = {c.ipa: c for c in ALL_CONSONANTS}
_VOWEL_BY_IPA = {v.ipa: v for v in ALL_VOWELS}


def _dutch_flavored_inventory() -> PhonemeInventory:
    return PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in _DUTCH.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in _DUTCH.vowels),
    )


def _dutch_and_mandarin_flavored_inventory() -> PhonemeInventory:
    symbols = tuple(dict.fromkeys((*_DUTCH.consonants, *_MANDARIN.consonants)))
    vowel_symbols = tuple(dict.fromkeys((*_DUTCH.vowels, *_MANDARIN.vowels)))
    return PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in symbols),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in vowel_symbols),
    )


def test_every_reference_orthography_symbol_is_in_that_profiles_own_pool():
    # generate_romanization/evolve_romanization only ever look a symbol up
    # in the reference table when it's already in the inventory being
    # romanized, but a stray typo mapping a symbol the profile doesn't even
    # model would be silently unreachable -- catch that here.
    for profile in REFERENCE_LANGUAGES:
        pool = profile.symbols()
        for rule in profile.orthography:
            assert rule.ipa in pool, (profile.name, rule.ipa)


def test_every_dutch_vowel_has_an_orthography_rule():
    # Regression guard for the missing "ɔ" gap: Dutch is the one profile
    # whose whole vowel system this project models real conventions for
    # (the open/closed length alternation) -- every vowel it declares
    # should have at least one explicit rule, not fall through to the
    # generic style (which can silently give the wrong letter, e.g. "ö"
    # instead of "o" for /ɔ/).
    covered = {rule.ipa for rule in _DUTCH.orthography}
    assert set(_DUTCH.vowels) <= covered


def test_reference_orthography_keeps_all_of_one_profiles_tied_alternatives():
    # A single profile's own multiple same-condition rules (real French
    # /o/ being "o"/"au"/"eau", no phonological rule to predict which)
    # must all survive -- the dedup that stops a *later*, different
    # profile from overriding an earlier one's coverage must not also
    # fire within one profile's own list.
    reference, _ = _reference_orthography(("French",))
    o_spellings = {rule.latin for rule in reference["o"]}
    assert o_spellings == {"o", "au", "eau"}


def test_reference_orthography_still_lets_the_first_matched_profile_win(monkeypatch):
    # The original intent of the dedup this fix touches: two *different*
    # source languages both curating the same (ipa, condition) still
    # resolve to the first matched profile's own rule, not both.
    first = ReferenceLanguageProfile(
        name="First", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        orthography=(RomanizationRule(ipa="p", latin="FIRST"),),
    )
    second = ReferenceLanguageProfile(
        name="Second", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        orthography=(RomanizationRule(ipa="p", latin="SECOND"),),
    )
    monkeypatch.setattr(reference_languages, "REFERENCE_LANGUAGES", (first, second))
    reference, _ = _reference_orthography(("First", "Second"))
    assert [rule.latin for rule in reference["p"]] == ["FIRST"]


def test_reference_orthography_a_heavier_weighted_later_named_profile_still_wins(monkeypatch):
    # A weight override can flip the tuple-order tiebreak: "Second" named
    # second but weighted heavier than "First" should win the same
    # (ipa, condition) conflict the previous test resolved the other way.
    first = ReferenceLanguageProfile(
        name="First", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        orthography=(RomanizationRule(ipa="p", latin="FIRST"),),
    )
    second = ReferenceLanguageProfile(
        name="Second", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        orthography=(RomanizationRule(ipa="p", latin="SECOND"),),
    )
    monkeypatch.setattr(reference_languages, "REFERENCE_LANGUAGES", (first, second))
    reference, _ = _reference_orthography(("First", "Second"), (0.2, 0.8))
    assert [rule.latin for rule in reference["p"]] == ["SECOND"]


def test_no_source_language_matches_current_behavior():
    inventory = _dutch_flavored_inventory()
    for seed in (1, 2, 3):
        with_empty = generate_romanization(random.Random(seed), inventory, ())
        with_unmatched = generate_romanization(random.Random(seed), inventory, ("Klingon",))
        assert with_empty == with_unmatched


def _dutch_rule_fraction(
    source_languages: tuple[str, ...], strictness: float = 0.0, source_language_weights: tuple[float, ...] = ()
) -> float:
    dutch_by_ipa = {rule.ipa: rule.latin for rule in _DUTCH.orthography}
    inventory = _dutch_flavored_inventory()
    hits = 0
    total = 0
    for seed in _SEEDS:
        scheme = generate_romanization(
            random.Random(seed), inventory, source_languages, allow_all_caps=False, strictness=strictness,
            source_language_weights=source_language_weights,
        )
        by_ipa = {rule.ipa: rule.latin for rule in scheme.rules}
        for ipa, latin in dutch_by_ipa.items():
            total += 1
            hits += by_ipa[ipa] == latin
    return hits / total


def test_dutch_source_language_biases_romanization_toward_dutch_spelling():
    assert _dutch_rule_fraction(()) < _dutch_rule_fraction(("Dutch",))


def test_full_strictness_makes_dutch_rule_adoption_near_certain():
    soft = _dutch_rule_fraction(("Dutch",), strictness=0.0)
    strict = _dutch_rule_fraction(("Dutch",), strictness=1.0)
    assert strict > soft
    assert strict > 0.97


def _first_rule_fraction(weights: tuple[float, ...], monkeypatch, strictness: float = 1.0) -> float:
    # Synthetic profiles, deliberately non-overlapping on symbol "p" (only
    # "First" curates it at all) -- isolates the adoption-*roll-strength*
    # mechanism cleanly, unlike real Dutch+Mandarin, which legitimately
    # also both curate real, non-conflicting (different-condition) rules
    # for some of the same symbols, muddying a same-symbol comparison
    # with real multi-profile rule *coexistence*, not a weighting effect.
    first = ReferenceLanguageProfile(
        name="First", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
        orthography=(RomanizationRule(ipa="p", latin="FIRST"),),
    )
    second = ReferenceLanguageProfile(
        name="Second", consonants=("p",), vowels=("a",), coda_profile="none", max_onset=1, tonal=False,
    )
    monkeypatch.setattr(reference_languages, "REFERENCE_LANGUAGES", (first, second))
    inventory = PhonemeInventory(
        consonants=(Consonant(ipa="p", place=Place.BILABIAL, manner=Manner.STOP, voiced=False),),
        vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),),
    )
    hits = sum(
        any(rule.ipa == "p" and rule.latin == "FIRST" for rule in generate_romanization(
            random.Random(seed), inventory, ("First", "Second"), strictness=strictness, source_language_weights=weights,
        ).rules)
        for seed in _SEEDS
    )
    return hits / len(_SEEDS)


def test_full_strictness_equal_weights_still_gives_a_rule_full_adoption_strength(monkeypatch):
    # Regression guard, mirrored from the category-selection version above:
    # naming a second, equally-weighted language (here, one that simply
    # doesn't curate this particular symbol at all) must not water down
    # the curating language's own rule-adoption strength.
    assert _first_rule_fraction((1.0, 1.0), monkeypatch) > 0.97


def test_source_language_weights_reduce_a_lightly_weighted_languages_own_rule_adoption(monkeypatch):
    heavy = _first_rule_fraction((0.9, 0.1), monkeypatch)
    light = _first_rule_fraction((0.1, 0.9), monkeypatch)
    assert heavy > light
    assert heavy > 0.9
    assert light < 0.85  # meaningfully below the ~1.0 an unweighted/equal-weight match would give


# --- orthography bias derived from the user's own seed words ---------------


_SHA_INVENTORY = PhonemeInventory(
    consonants=(
        Consonant(ipa="ʃ", place=Place.POSTALVEOLAR, manner=Manner.FRICATIVE, voiced=False),
        Consonant(ipa="b", place=Place.BILABIAL, manner=Manner.STOP, voiced=True),
    ),
    vowels=(
        Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),
        Vowel(ipa="o", height=VowelHeight.MID, backness=VowelBackness.BACK, rounded=True),
    ),
)


def test_no_resolved_seed_examples_means_no_orthography_profile():
    assert _seed_orthography_profile((), _SHA_INVENTORY) is None
    unresolved = (SeedExample(gloss="x", form="foo"),)  # ipa=None
    assert _seed_orthography_profile(unresolved, _SHA_INVENTORY) is None


def test_seed_orthography_profile_infers_a_length_matched_word():
    examples = (SeedExample(gloss="x", form="xa", ipa="ʃa"),)
    profile, weight = _seed_orthography_profile(examples, _SHA_INVENTORY)
    rules = {r.ipa: r.latin for r in profile.orthography}
    assert rules == {"ʃ": "x", "a": "a"}
    assert weight == pytest.approx(1 / 5)


def test_seed_orthography_profile_abstains_on_a_length_mismatched_word():
    # "sh" (2 letters) for /ʃ/ (1 symbol) -- a digraph; this project
    # deliberately doesn't guess at digraph boundaries, so this word
    # contributes nothing, but a DIFFERENT, length-matched word still does.
    examples = (SeedExample(gloss="x", form="sha", ipa="ʃa"), SeedExample(gloss="y", form="bo", ipa="bo"))
    profile, weight = _seed_orthography_profile(examples, _SHA_INVENTORY)
    rules = {r.ipa: r.latin for r in profile.orthography}
    assert rules == {"b": "b", "o": "o"}
    assert "ʃ" not in rules
    assert weight == pytest.approx(1 / 5)  # only the length-matched word counts toward confidence


def test_seed_orthography_profile_uses_majority_vote_on_disagreement():
    examples = (
        SeedExample(gloss="x1", form="xa", ipa="ʃa"),
        SeedExample(gloss="x2", form="xo", ipa="ʃo"),
        SeedExample(gloss="x3", form="ya", ipa="ʃa"),
    )
    profile, _ = _seed_orthography_profile(examples, _SHA_INVENTORY)
    rules = {r.ipa: r.latin for r in profile.orthography}
    assert rules["ʃ"] == "x"  # 2 votes for "x" vs. 1 for "y"


def test_seed_orthography_profile_weight_caps_at_one():
    examples = tuple(SeedExample(gloss=f"x{i}", form="ba", ipa="ba") for i in range(8))
    _, weight = _seed_orthography_profile(examples, _SHA_INVENTORY)
    assert weight == 1.0


def _esh_spelling_fraction(seed_examples: tuple[SeedExample, ...], seeds) -> float:
    hits = total = 0
    for seed in seeds:
        profile = _seed_orthography_profile(seed_examples, _SHA_INVENTORY)
        scheme = generate_romanization(
            random.Random(seed), _SHA_INVENTORY,
            extra_weighted_profiles=(profile,) if profile is not None else (),
        )
        rule = next((r for r in scheme.rules if r.ipa == "ʃ"), None)
        total += 1
        hits += rule is not None and rule.latin == "x"
    return hits / total


def test_seed_words_bias_romanization_toward_their_own_spelling_convention():
    examples = (SeedExample(gloss="x1", form="xa", ipa="ʃa"), SeedExample(gloss="x2", form="xo", ipa="ʃo"))
    assert _esh_spelling_fraction(examples, _SEEDS) > _esh_spelling_fraction((), _SEEDS)


def test_extra_weighted_profiles_plumbs_through_generate_romanization():
    # Direct profile, no monkeypatch needed -- a seed-derived profile is
    # never registered by name, so this is the natural way to test it,
    # cleaner than the registry-monkeypatch _first_rule_fraction needs.
    profile = ReferenceLanguageProfile(
        name="seed words", consonants=("ʃ",), vowels=(), coda_profile="none", max_onset=1, tonal=False,
        orthography=(RomanizationRule(ipa="ʃ", latin="X"),),
    )
    hits = sum(
        any(r.ipa == "ʃ" and r.latin == "X" for r in generate_romanization(
            random.Random(seed), _SHA_INVENTORY, extra_weighted_profiles=((profile, 1.0),),
        ).rules)
        for seed in _SEEDS
    )
    assert hits / len(_SEEDS) > 0.5  # same unconditional ~0.7 soft-pull strength as a named profile


def test_evolve_romanization_keeps_old_rules_for_surviving_symbols():
    # exotic_symbol_style set explicitly (DIACRITIC) so evolution's
    # reconstruction (`_category_from_scheme`) has something real to read
    # -- this scheme's own axis fields are the source of truth now, not a
    # guess from which symbol has which letter.
    base_scheme = RomanizationScheme(
        rules=(RomanizationRule(ipa="ʃ", latin="š"), RomanizationRule(ipa="a", latin="a")),
        exotic_symbol_style=ExoticSymbolStyle.DIACRITIC,
    )
    # A new inventory that still has both old symbols plus a genuinely new
    # one ("ə") the old scheme has no rule for.
    new_inventory = PhonemeInventory(
        consonants=(Consonant(ipa="ʃ", place=Place.POSTALVEOLAR, manner=Manner.FRICATIVE, voiced=False),),
        vowels=(
            Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),
            Vowel(ipa="ə", height=VowelHeight.MID, backness=VowelBackness.CENTRAL, rounded=False),
        ),
    )
    evolved, _ = evolve_romanization(base_scheme, new_inventory, random.Random(1))
    by_ipa = {rule.ipa: rule.latin for rule in evolved.rules}

    assert by_ipa["ʃ"] == "š"  # inherited verbatim, not re-rolled
    assert by_ipa["a"] == "a"  # inherited verbatim, not re-rolled
    assert by_ipa["ə"] == "ě"  # freshly generated, in the inherited diacritic style
    assert evolved.exotic_symbol_style == ExoticSymbolStyle.DIACRITIC


def test_evolve_romanization_uses_the_scheme_s_default_exotic_symbol_style_when_unset():
    # exotic_symbol_style left unset -- RomanizationScheme's own default
    # (DIGRAPH) is what evolution reconstructs and uses for a genuinely
    # new symbol, since there's no more diagnostic-symbol guessing.
    base_scheme = RomanizationScheme(rules=(RomanizationRule(ipa="a", latin="a"),))
    new_inventory = PhonemeInventory(
        consonants=(),
        vowels=(
            Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),
            Vowel(ipa="ə", height=VowelHeight.MID, backness=VowelBackness.CENTRAL, rounded=False),
        ),
    )
    evolved, _ = evolve_romanization(base_scheme, new_inventory, random.Random(1))
    by_ipa = {rule.ipa: rule.latin for rule in evolved.rules}
    assert by_ipa["ə"] == "e"  # digraph style, the scheme's own default


def test_evolve_romanization_reform_rate_one_always_regenerates():
    # A deliberately non-style-derivable old rule, so "regenerated fresh"
    # is guaranteed to differ regardless of which style gets inferred/used
    # (unlike a real style value, which regeneration could coincidentally
    # reproduce).
    base_scheme = RomanizationScheme(rules=(RomanizationRule(ipa="ʃ", latin="zzq"),))
    new_inventory = PhonemeInventory(
        consonants=(Consonant(ipa="ʃ", place=Place.POSTALVEOLAR, manner=Manner.FRICATIVE, voiced=False),),
        vowels=(),
    )
    evolved, _ = evolve_romanization(base_scheme, new_inventory, random.Random(1), reform_rate=1.0)
    by_ipa = {rule.ipa: rule.latin for rule in evolved.rules}
    assert by_ipa["ʃ"] != "zzq"  # old rule dropped, regenerated fresh instead of inherited


def _kxt_scheme_and_inventory():
    consonants = (
        Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False),
        Consonant(ipa="x", place=Place.VELAR, manner=Manner.FRICATIVE, voiced=False),
        Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False),
    )
    vowels = (Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),)
    inventory = PhonemeInventory(consonants=consonants, vowels=vowels)
    scheme = RomanizationScheme(
        rules=(
            RomanizationRule(ipa="k", latin="k"),
            RomanizationRule(ipa="x", latin="kh"),
            RomanizationRule(ipa="t", latin="t"),
            RomanizationRule(ipa="a", latin="a"),
        )
    )
    return scheme, inventory


def test_reading_drift_rate_zero_is_byte_identical_to_no_reading_drift_at_all():
    scheme, inventory = _kxt_scheme_and_inventory()
    without_param, without_drifted = evolve_romanization(scheme, inventory, random.Random(5), reform_rate=0.0)
    with_zero, with_zero_drifted = evolve_romanization(
        scheme, inventory, random.Random(5), reform_rate=0.0, reading_drift_rate=0.0
    )
    assert without_param == with_zero
    assert without_drifted == with_zero_drifted == frozenset()


def test_reading_drift_reassigns_an_old_graphemes_own_ipa_key_leaving_its_spelling_untouched():
    # Real spelling-pronunciation drift: the written form "k" survives
    # unchanged, but it now renders a *different* nearby symbol going
    # forward -- and the vacated original symbol (/k/ itself) still gets
    # its own rule, so the scheme stays total.
    scheme, inventory = _kxt_scheme_and_inventory()
    evolved, drifted = evolve_romanization(scheme, inventory, random.Random(5), reform_rate=0.0, reading_drift_rate=1.0)
    by_ipa: dict[str, list[str]] = {}
    for rule in evolved.rules:
        by_ipa.setdefault(rule.ipa, []).append(rule.latin)
    # Every symbol in the inventory is still covered by at least one rule.
    for symbol in inventory.all_symbols():
        assert symbol in by_ipa, (symbol, by_ipa)
    # The grapheme "k" moved to mean a different symbol than it used to.
    assert "k" not in by_ipa["k"]
    assert any("k" in graphemes for ipa, graphemes in by_ipa.items() if ipa != "k")
    # The returned set names exactly which *old* symbols drifted away --
    # this is what lets a caller tell drift apart from a genuine reform.
    # (reading_drift_rate=1.0 rolls every eligible symbol, not just "k".)
    assert "k" in drifted


def test_reading_drift_never_drops_an_inventory_symbol_across_many_seeds():
    scheme, inventory = _kxt_scheme_and_inventory()
    for seed in range(200):
        evolved, drifted = evolve_romanization(scheme, inventory, random.Random(seed), reform_rate=0.0, reading_drift_rate=1.0)
        covered = {rule.ipa for rule in evolved.rules}
        for symbol in inventory.all_symbols():
            assert symbol in covered, (seed, symbol, covered)
        assert drifted <= frozenset(inventory.all_symbols())


def test_reading_drift_only_targets_a_same_class_neighbour():
    scheme, inventory = _kxt_scheme_and_inventory()
    for seed in range(50):
        evolved, _ = evolve_romanization(scheme, inventory, random.Random(seed), reform_rate=0.0, reading_drift_rate=1.0)
        by_ipa: dict[str, list[str]] = {}
        for rule in evolved.rules:
            by_ipa.setdefault(rule.ipa, []).append(rule.latin)
        # "a" is the only vowel -- it has no same-class neighbour to drift
        # onto, so it must always keep its own original spelling.
        assert by_ipa["a"] == ["a"]


def _kx_scheme_and_inventory_with_front_and_back_vowels():
    consonants = (
        Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False),
        Consonant(ipa="x", place=Place.VELAR, manner=Manner.FRICATIVE, voiced=False),
    )
    vowels = (
        Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.BACK, rounded=False),
        Vowel(ipa="i", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False),
    )
    inventory = PhonemeInventory(consonants=consonants, vowels=vowels)
    scheme = RomanizationScheme(
        rules=(
            RomanizationRule(ipa="k", latin="k"),
            RomanizationRule(ipa="x", latin="kh"),
            RomanizationRule(ipa="a", latin="a"),
            RomanizationRule(ipa="i", latin="i"),
        )
    )
    return scheme, inventory


def test_a_vowel_is_never_offered_the_conditioned_split_path():
    # core/romanization.py's own docstring: a vowel can't be conditioned
    # on its own frontness -- its identity already fixes that. No rule
    # this scheme ever produces should have a vowel symbol as its own
    # `ipa` *and* a non-empty `following` -- a conditioned rule is only
    # ever generated for a drifting *consonant's* own `ipa`.
    scheme, inventory = _kx_scheme_and_inventory_with_front_and_back_vowels()
    for seed in range(100):
        evolved, _ = evolve_romanization(scheme, inventory, random.Random(seed), reform_rate=0.0, reading_drift_rate=1.0)
        for rule in evolved.rules:
            if rule.following:
                assert rule.ipa in ("k", "x"), (seed, rule)


def test_a_consonants_drift_can_split_by_front_vs_back_vowel_context():
    # The real Latin "c" shape: the old grapheme keeps meaning the
    # original symbol *and* gains a second, context-conditioned meaning --
    # it doesn't lose its own unconditioned meaning the way a flat
    # reassignment would.
    scheme, inventory = _kx_scheme_and_inventory_with_front_and_back_vowels()
    conditioned_case = None
    for seed in range(500):
        evolved, drifted = evolve_romanization(scheme, inventory, random.Random(seed), reform_rate=0.0, reading_drift_rate=0.5)
        by_ipa: dict[str, list] = {}
        for rule in evolved.rules:
            by_ipa.setdefault(rule.ipa, []).append(rule)
        k_rules, x_rules = by_ipa.get("k", []), by_ipa.get("x", [])
        vowels_unchanged = (
            all(r.latin == "a" for r in by_ipa.get("a", [])) and all(r.latin == "i" for r in by_ipa.get("i", []))
        )
        if (
            vowels_unchanged
            and len(k_rules) == 1 and k_rules[0].latin == "k" and not k_rules[0].following
            and any(r.latin == "k" and r.following == ("front_vowel",) for r in x_rules)
        ):
            conditioned_case = (seed, evolved, drifted)
            break
    assert conditioned_case is not None, "no seed in range produced a conditioned split -- test would be vacuous"
    seed, evolved, drifted = conditioned_case
    # "k" (the consonant) kept its own unconditioned rule -- not vacated.
    assert any(r.ipa == "k" and not r.following for r in evolved.rules)
    # Both sides are still reported as drift-touched, for the caller's own
    # "freeze an unaffected existing word's spelling" check.
    assert {"k", "x"} <= drifted
    # apply() actually renders the split correctly end to end.
    vowel_symbols, _, vowel_backness, _ = _scheme_context(inventory)
    renderable = evolved.model_copy(update={"vowel_symbols": vowel_symbols, "vowel_backness": vowel_backness})
    assert renderable.apply("ki") == "ki"  # /k/ unaffected, any vowel
    assert renderable.apply("xi") == "ki"  # /x/ before a front vowel -- conditioned split fires
    assert renderable.apply("xa") == "kha"  # /x/ before a back vowel -- falls back to its own old spelling


def test_every_pool_symbol_has_a_deliberate_mapping_in_every_style_table():
    # Regression guard: no phoneme should fall through to a raw, non-Latin
    # IPA glyph in any of the three exotic-symbol style tables.
    for symbol in [c.ipa for c in ALL_CONSONANTS] + [v.ipa for v in ALL_VOWELS]:
        if symbol.isascii():
            continue
        assert symbol in _DIGRAPH_TABLE, symbol
        assert _DIGRAPH_TABLE[symbol].isascii(), symbol
        assert symbol in _DIACRITIC_TABLE, symbol
        assert symbol in _MONOLETTER_TABLE, symbol
        assert _MONOLETTER_TABLE[symbol].isascii(), symbol


def test_diphthong_spellings():
    # "ai"/"au"/"ei" need no table entry at all (already plain ASCII, so
    # the identity fallback already spells them correctly) -- the ones
    # with a non-ASCII component do.
    assert "ai" not in _DIGRAPH_TABLE and "ai" not in _DIACRITIC_TABLE and "ai" not in _MONOLETTER_TABLE
    assert _DIGRAPH_TABLE["ɛi"] == "ei"
    assert _DIACRITIC_TABLE["ɛi"] == "ëi"
    assert _MONOLETTER_TABLE["ɛi"] == "ei"
    assert _DIGRAPH_TABLE["œy"] == _DIACRITIC_TABLE["œy"] == _MONOLETTER_TABLE["œy"] == "ui"


def test_new_phoneme_group_spellings():
    # Nasalized vowels.
    assert _DIGRAPH_TABLE["ã"] == "an"
    assert _DIACRITIC_TABLE["ã"] == "ã"
    assert _MONOLETTER_TABLE["ã"] == "a"
    # Breathy voice.
    assert _DIGRAPH_TABLE["bʱ"] == "bh"
    assert _DIACRITIC_TABLE["bʱ"] == "bʱ"
    assert _MONOLETTER_TABLE["bʱ"] == "b"
    # Nahuatl's /tɬ/.
    assert _DIGRAPH_TABLE["tɬ"] == "tl"
    assert _DIACRITIC_TABLE["tɬ"] == "tł"
    assert _MONOLETTER_TABLE["tɬ"] == "l"
    # Pre-aspiration -- h-prefix, distinct from post-aspiration's own
    # capital-H suffix (pH/tH/kH).
    assert _DIGRAPH_TABLE["ʰp"] == "hp"
    assert _DIGRAPH_TABLE["pʰ"] == "pH"
    assert _DIACRITIC_TABLE["ʰp"] == "ʰp"
    assert _MONOLETTER_TABLE["ʰp"] == "p"
    # Turkish's dotless-ı.
    assert _DIGRAPH_TABLE["ɯ"] == "i"
    assert _DIACRITIC_TABLE["ɯ"] == "ı"
    assert _MONOLETTER_TABLE["ɯ"] == "i"


def test_nasalized_and_long_vowel_spellings_build_on_the_already_chosen_base_letter():
    # ɛ/ɔ/ɯ/ɨ already get a real Latin-Extended substitution for their
    # plain form (ë/ö/ı/ï) elsewhere in this table -- their nasalized and
    # long counterparts must compose onto THAT letter, not fall back to
    # raw IPA identity (the exact bug a user reported: a French "bon"
    # romanized with a bare "ɔ" after evolution dropped its own
    # nasalization mark -- see docs/DEFERRED.md).
    assert _DIACRITIC_TABLE["ɛ"] == "ë" and _DIACRITIC_TABLE["ɔ"] == "ö"
    assert _DIACRITIC_TABLE["ɛ̃"] == "ë̃"
    assert _DIACRITIC_TABLE["ɔ̃"] == "ö̃"
    assert _DIACRITIC_TABLE["ɛː"] == "ë̄"
    assert _DIACRITIC_TABLE["ɔː"] == "ȫ"
    assert _DIACRITIC_TABLE["ɯː"] == "ı̄"
    assert _DIACRITIC_TABLE["ɨː"] == "ï̄"
    # ɤ has no established substitution to reuse (a different situation),
    # and ɑ (Unicode "LATIN SMALL LETTER ALPHA") is already a genuine
    # Latin letter in its own right -- both stay unchanged, confirming
    # the fix didn't over-apply to entries that weren't actually buggy.
    assert _DIACRITIC_TABLE["ɤː"] == "ɤ̄"
    assert _DIACRITIC_TABLE["ɑː"] == "ɑ̄"


def test_evolution_cannot_drift_a_nasalized_vowel_rule_down_to_raw_ipa():
    # The actual bug this guards against: _apply_orthography_drift (a
    # real mechanism -- NFD-decompose a grapheme, independently drop each
    # of its combining marks) applied to the DIACRITIC-style ɔ̃ rule used
    # to strip the nasalization tilde off a raw-IPA identity value
    # (ɔ̃ -> ɔ̃) and leave the bare, non-Latin ɔ character behind as the
    # "romanized" spelling. Now the rule's own latin value is built on a
    # real Latin letter (ö), so every possible drift outcome -- neither
    # mark dropped, either one alone, or both -- stays a real letter.
    latin = _DIACRITIC_TABLE["ɔ̃"]
    outcomes = {_apply_orthography_drift(latin, random.Random(seed), rate=rate) for seed in range(20) for rate in (0.5, 1.0)}
    assert outcomes <= {"ö̃", "ö", "õ", "o"}
    assert "ɔ" not in outcomes and "ɔ̃" not in outcomes


def test_orthography_drift_drops_diacritics_and_ejective_marks():
    assert _apply_orthography_drift("ǯëṅk̓", random.Random(1), rate=1.0) == "ʒenk"
    assert _apply_orthography_drift("k'ap'", random.Random(1), rate=1.0) == "kap"
    # rate=0 is a strict no-op, matching every other rule in this module.
    assert _apply_orthography_drift("ǯëṅk̓", random.Random(1), rate=0.0) == "ǯëṅk̓"


def test_generated_scheme_always_logs_axis_metadata():
    # category_name is no longer guaranteed to be one of _CATEGORIES_BY_NAME
    # -- an unforced roll composes its own axes independently and may not
    # match any named anchor -- but it's always set, and tone_markers is
    # populated exactly when tone_strategy actually needs it.
    inventory = _dutch_flavored_inventory()
    for seed in range(20):
        scheme = generate_romanization(random.Random(seed), inventory)
        assert scheme.category_name
        if scheme.tone_strategy in (ToneMarkingStrategy.POSTPOSED_DIGIT, ToneMarkingStrategy.POSTPOSED_LETTER):
            assert scheme.tone_markers
        else:
            assert scheme.tone_markers == ()


def test_every_tone_level_has_a_postposed_marker():
    # Real bug caught from a user's own generated language: DIPPING (a
    # 6-level tone set's own extra member, see ToneLevel's own docstring)
    # had no entry in either postposed table, so a word with that tone
    # under a postposed-digit/letter orthography silently kept its raw
    # inline diacritic instead of converting -- a structural check here
    # (not just a happy-path example) so a future new ToneLevel can't
    # repeat it silently, the same spirit as storage.yaml_backend's own
    # `_FILE_FIELDS` coverage test.
    for table in (_WADE_GILES_TONE_MARKERS, _ZHUANG_TONE_MARKERS):
        covered_diacritics = {diacritic for diacritic, _marker in table}
        assert covered_diacritics == set(TONE_DIACRITICS.values())
    # Markers within one table must also stay distinct from each other --
    # two tones colliding on the same postposed digit/letter would be a
    # silently ambiguous romanization.
    for table in (_WADE_GILES_TONE_MARKERS, _ZHUANG_TONE_MARKERS):
        markers = [marker for _diacritic, marker in table]
        assert len(markers) == len(set(markers))


def test_dipping_tone_converts_to_a_postposed_digit_not_left_as_an_inline_diacritic():
    # The concrete real-world case: a DIPPING-toned vowel under
    # Wade-Giles-style postposed digits must come out as a digit, not as
    # the raw combining-hook-above diacritic ("ả"-style) stranded on the
    # vowel.
    scheme = RomanizationScheme(
        rules=(RomanizationRule(ipa="a", latin="a"), RomanizationRule(ipa="m", latin="m")),
        vowel_symbols=("a",),
        tone_strategy=ToneMarkingStrategy.POSTPOSED_DIGIT,
        tone_markers=_WADE_GILES_TONE_MARKERS,
    )
    dipping_mark = TONE_DIACRITICS[ToneLevel.DIPPING]
    result = scheme.apply("a" + dipping_mark + "m")
    assert dipping_mark not in result
    assert result[-1].isdigit()


def test_generate_length_rules_doubling_produces_the_syllable_conditioned_pair():
    category = _CATEGORIES_BY_NAME["germanic-doubling-style"]
    inventory = PhonemeInventory(
        consonants=(),
        vowels=(
            Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),
            Vowel(ipa="aː", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, long=True),
        ),
    )
    rules = _generate_length_rules(category, inventory)
    by_syllable = {rule.syllable: rule.latin for rule in rules}
    assert by_syllable[("syllable_closed",)] == "aa"
    assert by_syllable[("syllable_open",)] == "a"


def test_generate_length_rules_macron_is_unconditioned():
    category = _CATEGORIES_BY_NAME["scholarly-macron-style"]
    inventory = PhonemeInventory(
        consonants=(),
        vowels=(
            Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),
            Vowel(ipa="aː", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, long=True),
        ),
    )
    rules = _generate_length_rules(category, inventory)
    assert len(rules) == 1
    assert rules[0].syllable == ()
    assert rules[0].latin == "ā"


def test_generate_length_rules_skips_a_long_vowel_with_no_short_counterpart():
    category = _CATEGORIES_BY_NAME["germanic-doubling-style"]
    inventory = PhonemeInventory(
        consonants=(),
        vowels=(Vowel(ipa="aː", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, long=True),),
    )
    assert _generate_length_rules(category, inventory) == []


def test_generate_doubling_rules_double_only_when_intervocalic_not_at_word_end():
    # Real Dutch/German doubling exists to disambiguate an *intervocalic*
    # consonant's syllable affiliation (bakken vs. baken) -- at word-end
    # there's no such ambiguity, so real orthography keeps it single
    # (Dutch "gek", "rekstok", never "gekk"/"rekkstok").
    category = _CATEGORIES_BY_NAME["germanic-doubling-style"]
    inventory = PhonemeInventory(
        consonants=(Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False),),
        vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),),
    )
    rules = (RomanizationRule(ipa="a", latin="a"), *_generate_doubling_rules(category, inventory))
    scheme = RomanizationScheme(rules=rules, vowel_symbols=("a",), vowel_length=(("a", "short"),))
    assert scheme.apply("ata") == "atta"  # short vowel, followed by another vowel -- intervocalic, doubled
    assert scheme.apply("at") == "at"  # short vowel, but word-final -- no ambiguity, stays single
    assert scheme.apply("t") == "t"  # no preceding vowel at all -- unconditioned fallback still applies


def test_generate_doubling_rules_never_doubles_h_or_a_glide():
    # Real German/Dutch doubling never touches "h" (it marks the
    # *preceding* vowel's length, never geminated itself) or a glide --
    # "hh"/"yy"/"ww" aren't real spellings in any style this project models.
    category = _CATEGORIES_BY_NAME["germanic-doubling-style"]
    inventory = PhonemeInventory(
        consonants=(
            Consonant(ipa="h", place=Place.GLOTTAL, manner=Manner.FRICATIVE, voiced=False),
            Consonant(ipa="j", place=Place.PALATAL, manner=Manner.APPROXIMANT, voiced=True),
            Consonant(ipa="w", place=Place.VELAR, manner=Manner.APPROXIMANT, voiced=True),
            Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False),
        ),
        vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),),
    )
    rules = _generate_doubling_rules(category, inventory)
    ipas_with_rules = {rule.ipa for rule in rules}
    assert ipas_with_rules == {"t"}  # h/j/w excluded entirely, t still gets its pair


def test_category_from_scheme_reconstructs_every_axis_exactly():
    inventory = _dutch_flavored_inventory()
    base = generate_romanization(random.Random(3), inventory, ("Dutch",))
    reconstructed = _category_from_scheme(base)
    assert reconstructed.name == base.category_name
    assert reconstructed.tone_strategy == base.tone_strategy
    assert reconstructed.tone_markers == base.tone_markers
    assert reconstructed.vowel_length_strategy == base.vowel_length_strategy
    assert reconstructed.short_vowel_consonant_doubling == base.short_vowel_consonant_doubling
    assert reconstructed.exotic_symbol_style == base.exotic_symbol_style
    assert reconstructed.syllable_boundary_marker == base.syllable_boundary_marker


def test_category_round_trips_through_evolution_with_no_reform():
    inventory = _dutch_flavored_inventory()
    base = generate_romanization(random.Random(7), inventory, ("Dutch",))
    evolved, _ = evolve_romanization(base, inventory, random.Random(9), reform_rate=0.0)
    assert evolved.category_name == base.category_name
    assert evolved.vowel_length_strategy == base.vowel_length_strategy
    assert evolved.short_vowel_consonant_doubling == base.short_vowel_consonant_doubling
    assert evolved.exotic_symbol_style == base.exotic_symbol_style
    assert evolved.syllable_boundary_marker == base.syllable_boundary_marker


def test_generate_length_rules_silent_e_is_unconditioned_and_uses_the_plain_letter():
    category = _CATEGORIES_BY_NAME["silent-e-style"]
    inventory = PhonemeInventory(
        consonants=(),
        vowels=(
            Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),
            Vowel(ipa="aː", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, long=True),
        ),
    )
    rules = _generate_length_rules(category, inventory)
    assert len(rules) == 1
    assert rules[0].ipa == "aː"
    assert rules[0].latin == "a"
    assert rules[0].syllable == ()


def test_generate_gemination_rules_doubles_when_marked_and_empty_otherwise():
    inventory = PhonemeInventory(
        consonants=(
            Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False),
            Consonant(ipa="kː", place=Place.VELAR, manner=Manner.STOP, voiced=False, long=True),
        ),
        vowels=(),
    )
    marked = _CATEGORIES_BY_NAME["gemination-style"]
    rules = _generate_gemination_rules(marked, inventory)
    assert len(rules) == 1
    assert rules[0].ipa == "kː"
    assert rules[0].latin == "kk"
    assert rules[0].syllable == () and rules[0].preceding == ()  # unconditioned

    unmarked = _CATEGORIES_BY_NAME["digraph-style"]
    assert _generate_gemination_rules(unmarked, inventory) == []


def test_gemination_fallback_renders_the_plain_letter_when_unmarked():
    inventory = PhonemeInventory(
        consonants=(
            Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False),
            Consonant(ipa="kː", place=Place.VELAR, manner=Manner.STOP, voiced=False, long=True),
        ),
        vowels=(Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False),),
    )
    unmarked = generate_romanization(random.Random(1), inventory, forced_orthography=OrthographyForce(style="digraph-style"))
    marked = generate_romanization(random.Random(1), inventory, forced_orthography=OrthographyForce(style="gemination-style"))
    assert unmarked.apply("akːa") == "aka"  # length lost, not a raw "ː" leaking through
    assert marked.apply("akːa") == "akka"


def test_generate_gemination_rules_skips_a_long_consonant_with_no_short_counterpart():
    marked = _CATEGORIES_BY_NAME["gemination-style"]
    inventory = PhonemeInventory(
        consonants=(Consonant(ipa="kː", place=Place.VELAR, manner=Manner.STOP, voiced=False, long=True),),
        vowels=(),
    )
    assert _generate_gemination_rules(marked, inventory) == []


def test_gemination_short_counterpart_never_matches_a_palatalized_consonant():
    # Regression guard: real Italian's plain long "lː" (sonno-style
    # gemination) and its own separate palatalized "lʲ" symbol
    # (approximating /ʎ/, spelled "gli") share place/manner/voicing --
    # matching on those three alone let "lː" incorrectly resolve to
    # "lʲ" as its "short counterpart" (whichever sorted first in the
    # inventory), doubling into the literal, un-romanized IPA glyphs
    # "lʲlʲ" instead of the real "ll". Order matters here: "lʲ" is
    # listed before "l" (matching real Italian's own profile order,
    # which is exactly how this bug first surfaced), so a fix that
    # merely got lucky with ordering wouldn't be caught otherwise.
    marked = _CATEGORIES_BY_NAME["gemination-style"]
    inventory = PhonemeInventory(
        consonants=(
            Consonant(ipa="lʲ", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, palatalized=True),
            Consonant(ipa="l", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True),
            Consonant(ipa="lː", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, long=True),
        ),
        vowels=(),
    )
    rules = _generate_gemination_rules(marked, inventory)
    assert len(rules) == 1
    assert rules[0].ipa == "lː"
    assert rules[0].latin == "ll"


def test_new_named_anchors_have_the_expected_axis_values():
    pinyin = _CATEGORIES_BY_NAME["pinyin-style"]
    assert pinyin.tone_strategy == ToneMarkingStrategy.VOWEL_DIACRITIC
    assert pinyin.syllable_boundary_marker == SyllableBoundaryMarker.APOSTROPHE

    silent_e = _CATEGORIES_BY_NAME["silent-e-style"]
    assert silent_e.vowel_length_strategy == VowelLengthStrategy.SILENT_E
    assert silent_e.syllable_boundary_marker == SyllableBoundaryMarker.NONE

    gemination = _CATEGORIES_BY_NAME["gemination-style"]
    assert gemination.consonant_gemination_marked is True


def test_roll_independent_axes_can_reach_silent_e_and_apostrophe():
    found_silent_e = False
    found_apostrophe = False
    found_gemination = False
    for seed in range(500):
        category = _roll_independent_axes(random.Random(seed))
        found_silent_e |= category.vowel_length_strategy == VowelLengthStrategy.SILENT_E
        found_apostrophe |= category.syllable_boundary_marker == SyllableBoundaryMarker.APOSTROPHE
        found_gemination |= category.consonant_gemination_marked is True
    assert found_silent_e
    assert found_apostrophe
    assert found_gemination


def test_forced_syllable_boundary_marker_composes_with_a_forced_style():
    # pinyin-style already has APOSTROPHE -- force germanic-doubling-style
    # (which has NONE) plus an explicit apostrophe override, proving the
    # two axes compose across two different anchors.
    inventory = _dutch_flavored_inventory()
    scheme = generate_romanization(
        random.Random(1), inventory,
        forced_orthography=OrthographyForce(style="germanic-doubling-style", syllable_boundary_marker=SyllableBoundaryMarker.APOSTROPHE),
    )
    assert scheme.vowel_length_strategy == VowelLengthStrategy.DOUBLING
    assert scheme.syllable_boundary_marker == SyllableBoundaryMarker.APOSTROPHE


def test_roll_independent_axes_can_combine_axes_no_named_preset_has():
    # germanic-doubling-style pairs DOUBLING with the default inline tone
    # diacritic; wade-giles-style pairs POSTPOSED_DIGIT with no vowel-
    # length marking. No named anchor combines the two -- prove the
    # independent roll still reaches that combination.
    found = False
    for seed in range(500):
        category = _roll_independent_axes(random.Random(seed))
        if category.vowel_length_strategy == VowelLengthStrategy.DOUBLING and category.tone_strategy == ToneMarkingStrategy.POSTPOSED_DIGIT:
            found = True
            break
    assert found


def test_forced_style_reproduces_exact_axis_values_across_seeds():
    inventory = _dutch_flavored_inventory()
    anchor = _CATEGORIES_BY_NAME["wade-giles-style"]
    for seed in range(10):
        scheme = generate_romanization(
            random.Random(seed), inventory, forced_orthography=OrthographyForce(style="wade-giles-style")
        )
        assert scheme.category_name == anchor.name
        assert scheme.tone_strategy == anchor.tone_strategy
        assert scheme.tone_markers == anchor.tone_markers
        assert scheme.vowel_length_strategy == anchor.vowel_length_strategy
        assert scheme.short_vowel_consonant_doubling == anchor.short_vowel_consonant_doubling
        assert scheme.exotic_symbol_style == anchor.exotic_symbol_style


def test_rtgs_style_marks_neither_tone_nor_vowel_length():
    # The new rtgs-style category composes two axes (UNMARKED/NONE) that
    # already existed but had never been combined into a named anchor
    # before Thai -- confirm the combination actually holds, not just
    # that the category is registered.
    inventory = _dutch_flavored_inventory()
    anchor = _CATEGORIES_BY_NAME["rtgs-style"]
    assert anchor.tone_strategy == ToneMarkingStrategy.UNMARKED
    assert anchor.vowel_length_strategy == VowelLengthStrategy.NONE
    for seed in range(10):
        scheme = generate_romanization(
            random.Random(seed), inventory, forced_orthography=OrthographyForce(style="rtgs-style")
        )
        assert scheme.category_name == anchor.name
        assert scheme.tone_strategy == ToneMarkingStrategy.UNMARKED
        assert scheme.vowel_length_strategy == VowelLengthStrategy.NONE


def test_forced_style_composes_with_a_forced_axis_override():
    # The motivating example: Dutch/German-style doubling forced together
    # with Wade-Giles-style postposed-digit tone marking -- a combination
    # no single named anchor has on its own.
    inventory = _dutch_flavored_inventory()
    scheme = generate_romanization(
        random.Random(1), inventory,
        forced_orthography=OrthographyForce(style="germanic-doubling-style", tone_strategy=ToneMarkingStrategy.POSTPOSED_DIGIT),
    )
    assert scheme.vowel_length_strategy == VowelLengthStrategy.DOUBLING
    assert scheme.short_vowel_consonant_doubling is True
    assert scheme.tone_strategy == ToneMarkingStrategy.POSTPOSED_DIGIT
    assert scheme.tone_markers == _CATEGORIES_BY_NAME["wade-giles-style"].tone_markers


def test_unknown_forced_style_raises_value_error_naming_valid_options():
    inventory = _dutch_flavored_inventory()
    with pytest.raises(ValueError, match="not-a-real-style"):
        generate_romanization(random.Random(1), inventory, forced_orthography=OrthographyForce(style="not-a-real-style"))


def _category_fraction(
    source_languages: tuple[str, ...],
    category_name: str,
    inventory: PhonemeInventory,
    requested_orthography_style: str = "",
    strictness: float = 0.0,
    source_language_weights: tuple[float, ...] = (),
) -> float:
    hits = sum(
        generate_romanization(
            random.Random(seed), inventory, source_languages, requested_orthography_style, strictness=strictness,
            source_language_weights=source_language_weights,
        ).category_name
        == category_name
        for seed in _SEEDS
    )
    return hits / len(_SEEDS)


def test_requested_orthography_style_biases_selection():
    inventory = _dutch_flavored_inventory()
    unbiased = _category_fraction((), "wade-giles-style", inventory)
    biased = _category_fraction((), "wade-giles-style", inventory, requested_orthography_style="wade-giles-style")
    assert biased > unbiased


def test_dutch_source_language_biases_toward_its_declared_category():
    inventory = _dutch_flavored_inventory()
    unbiased = _category_fraction((), "germanic-doubling-style", inventory)
    biased = _category_fraction(("Dutch",), "germanic-doubling-style", inventory)
    assert biased > unbiased


def test_mandarin_source_language_biases_toward_its_declared_category():
    mandarin = next(p for p in REFERENCE_LANGUAGES if p.name == "Mandarin")
    inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in mandarin.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in mandarin.vowels),
    )
    unbiased = _category_fraction((), "wade-giles-style", inventory)
    biased = _category_fraction(("Mandarin",), "wade-giles-style", inventory)
    assert biased > unbiased


def test_full_strictness_makes_dutch_category_selection_near_certain():
    inventory = _dutch_flavored_inventory()
    soft = _category_fraction(("Dutch",), "germanic-doubling-style", inventory, strictness=0.0)
    strict = _category_fraction(("Dutch",), "germanic-doubling-style", inventory, strictness=1.0)
    assert strict > soft
    assert strict > 0.97


def test_full_strictness_equal_weights_reproduces_single_language_adoption_strength():
    # Regression guard: two *equally*-weighted languages (the default,
    # unweighted case) must roll each candidate at the same full strength
    # a single named language gets -- not a weaker one just because a
    # second language is also named. Dutch is listed first, so at
    # strictness=1.0 it should win its own (now unscaled, since both are
    # tied for heaviest) roll almost every time, exactly matching
    # test_full_strictness_makes_dutch_category_selection_near_certain's
    # own >0.97 bar for the single-language case.
    inventory = _dutch_and_mandarin_flavored_inventory()
    strict = _category_fraction(("Dutch", "Mandarin"), "germanic-doubling-style", inventory, strictness=1.0)
    assert strict > 0.97


def test_source_language_weights_bias_category_selection_toward_the_heavier_language():
    inventory = _dutch_and_mandarin_flavored_inventory()
    dutch_heavy = _category_fraction(
        ("Dutch", "Mandarin"), "germanic-doubling-style", inventory, strictness=1.0, source_language_weights=(0.9, 0.1)
    )
    mandarin_heavy = _category_fraction(
        ("Dutch", "Mandarin"), "germanic-doubling-style", inventory, strictness=1.0, source_language_weights=(0.1, 0.9)
    )
    assert dutch_heavy > mandarin_heavy
    assert dutch_heavy > 0.8  # the heavier language should still win outright most of the time
    assert mandarin_heavy < 0.3  # the lighter one should recede, not just tiebreak second


def test_dutch_biased_scheme_spells_the_vuur_alternation_correctly():
    # The "vuur" (closed syllable, doubled uu) vs "vuren" (open syllable,
    # single u) regression case, end to end through generate_romanization.
    inventory = _dutch_flavored_inventory()
    scheme = next(
        s
        for seed in _SEEDS
        if (s := generate_romanization(random.Random(seed), inventory, ("Dutch",)))
        and {rule.latin for rule in s.rules if rule.ipa == "y"} == {"uu", "u"}
        and any(rule.ipa == "ə" and rule.latin == "e" for rule in s.rules)
    )
    assert scheme.apply("vyr") == "vuur"  # closed syllable
    assert scheme.apply("vyrən") == "vuren"  # open syllable ("r" is the next onset)


def test_germanic_doubling_style_uses_digraph_not_diacritic():
    # Real Dutch/German orthography marks its exotic sounds with digraphs
    # (sch, ch, ng, sj), not Slavic-style accented letters -- an uncurated
    # symbol under this anchor should read Germanic, not Slavic.
    germanic = _CATEGORIES_BY_NAME["germanic-doubling-style"]
    assert germanic.exotic_symbol_style == ExoticSymbolStyle.DIGRAPH
    assert germanic.exotic_style == _DIGRAPH_TABLE


def test_every_reference_profile_declares_an_orthography_category():
    # Without one, a source-language-biased language has no "family" for
    # the exotic-symbol fallback (below) to lean on at all.
    for profile in REFERENCE_LANGUAGES:
        assert profile.orthography_category, profile.name


def test_georgian_biased_scheme_spells_ejectives_with_apostrophes():
    # The real Georgian National System convention -- and the first real
    # home anywhere in this project's reference set for ejective_drift's
    # own output (pʼ/tʼ/kʼ).
    georgian = next(p for p in REFERENCE_LANGUAGES if p.name == "Georgian")
    inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in georgian.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in georgian.vowels),
    )
    scheme = next(
        s
        for seed in _SEEDS
        if (s := generate_romanization(random.Random(seed), inventory, ("Georgian",)))
        and {rule.latin for rule in s.rules if rule.ipa == "pʼ"} == {"p'"}
    )
    by_ipa = {rule.ipa: rule.latin for rule in scheme.rules}
    assert by_ipa["pʼ"] == "p'"
    assert by_ipa["tʼ"] == "t'"
    assert by_ipa["kʼ"] == "k'"
    assert by_ipa["tʃ"] == "ch"
    assert by_ipa["dʒ"] == "j"


def test_exclude_spellings_forces_a_korean_biased_scheme_past_its_own_doubled_ejective():
    # Real (simplified) Korean romanization spells its ejective/"tense"
    # series with a doubled letter ("tt") -- see korean.yaml's own curated
    # orthography deviation. Confirm that's really the baseline first,
    # then confirm excluding it falls through to Korean's own *contact*
    # table (its declared orthography_category, "digraph-style") instead
    # of leaving the symbol unmapped -- landing on the cross-linguistic
    # apostrophe convention ("t'") rather than a doubled letter.
    korean = next(p for p in REFERENCE_LANGUAGES if p.name == "Korean")
    inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in korean.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in korean.vowels),
    )
    plain = generate_romanization(random.Random(1), inventory, ("Korean",), strictness=1.0)
    plain_by_ipa = {rule.ipa: rule.latin for rule in plain.rules}
    assert plain_by_ipa["tʼ"] == "tt"
    assert plain_by_ipa["pʼ"] == "pp"
    assert plain_by_ipa["kʼ"] == "kk"

    forced = generate_romanization(
        random.Random(1), inventory, ("Korean",), strictness=1.0,
        forced_orthography=OrthographyForce(exclude_spellings=("tt", "pp", "kk")),
    )
    forced_by_ipa = {rule.ipa: rule.latin for rule in forced.rules}
    assert forced_by_ipa["tʼ"] == "t'"
    assert forced_by_ipa["pʼ"] == "p'"
    assert forced_by_ipa["kʼ"] == "k'"
    # Korean's own real, distinct convention for the unexcluded aspirated
    # series (merged with the plain letter, not a doubled one) is
    # untouched by the exclusion.
    assert forced_by_ipa["tʰ"] == plain_by_ipa["tʰ"]


def test_exclude_spellings_is_a_pure_no_op_when_empty():
    korean = next(p for p in REFERENCE_LANGUAGES if p.name == "Korean")
    inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in korean.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in korean.vowels),
    )
    plain = generate_romanization(random.Random(1), inventory, ("Korean",), strictness=1.0)
    same = generate_romanization(
        random.Random(1), inventory, ("Korean",), strictness=1.0,
        forced_orthography=OrthographyForce(exclude_spellings=()),
    )
    assert plain.rules == same.rules


def test_force_spellings_wins_outright_over_a_korean_biased_schemes_own_curated_rule():
    korean = next(p for p in REFERENCE_LANGUAGES if p.name == "Korean")
    inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in korean.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in korean.vowels),
    )
    plain = generate_romanization(random.Random(1), inventory, ("Korean",), strictness=1.0)
    plain_by_ipa = {rule.ipa: rule.latin for rule in plain.rules}
    assert plain_by_ipa["tʼ"] == "tt"

    forced = generate_romanization(
        random.Random(1), inventory, ("Korean",), strictness=1.0,
        forced_orthography=OrthographyForce(force_spellings=(("tʼ", "th"),)),
    )
    forced_by_ipa = {rule.ipa: rule.latin for rule in forced.rules}
    assert forced_by_ipa["tʼ"] == "th"
    # Every other symbol's own rule is untouched.
    assert {k: v for k, v in forced_by_ipa.items() if k != "tʼ"} == {k: v for k, v in plain_by_ipa.items() if k != "tʼ"}


def test_force_spellings_is_a_pure_no_op_when_empty():
    korean = next(p for p in REFERENCE_LANGUAGES if p.name == "Korean")
    inventory = PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in korean.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in korean.vowels),
    )
    plain = generate_romanization(random.Random(1), inventory, ("Korean",), strictness=1.0)
    same = generate_romanization(
        random.Random(1), inventory, ("Korean",), strictness=1.0,
        forced_orthography=OrthographyForce(force_spellings=()),
    )
    assert plain.rules == same.rules


def test_uncurated_symbol_falls_back_to_the_source_languages_own_style_not_the_schemes():
    # The core of the new fallback tier: force the *whole scheme* onto an
    # unrelated named anchor (wade-giles-style, diacritic-backed -- "ʃ"
    # would spell "š") while Georgian (digraph-backed, "ʃ" -> "sh") is the
    # active contact language. Georgian doesn't curate "ʃ" specifically
    # (only tʃ/dʒ/pʼ/tʼ/kʼ), so it must fall through reference/structural
    # to this new tier -- and should land on Georgian's own digraph table,
    # not the forced scheme's diacritic one.
    inventory = PhonemeInventory(
        consonants=(_CONSONANT_BY_IPA["p"], _CONSONANT_BY_IPA["ʃ"]),
        vowels=(_VOWEL_BY_IPA["a"],),
    )
    scheme = generate_romanization(
        random.Random(1), inventory, ("Georgian",),
        forced_orthography=OrthographyForce(style="wade-giles-style"),
    )
    assert scheme.category_name == "wade-giles-style"  # the forced whole-scheme category really did win
    by_ipa = {rule.ipa: rule.latin for rule in scheme.rules}
    assert by_ipa["ʃ"] == "sh"  # Georgian's own digraph-style table, not wade-giles's diacritic "š"


# --- Grammatical spelling (capitalization / all-caps / mute suffix) ---

_GERMAN = next(p for p in REFERENCE_LANGUAGES if p.name == "German")
_FRENCH = next(p for p in REFERENCE_LANGUAGES if p.name == "French")
_ENGLISH = next(p for p in REFERENCE_LANGUAGES if p.name == "English")


def _german_inventory() -> PhonemeInventory:
    return PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in _GERMAN.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in _GERMAN.vowels),
    )


def _french_inventory() -> PhonemeInventory:
    return PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in _FRENCH.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in _FRENCH.vowels),
    )


def _english_inventory() -> PhonemeInventory:
    return PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in _ENGLISH.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in _ENGLISH.vowels),
    )


def test_capitalization_fires_at_a_nonzero_rate_with_no_source_language():
    inventory = _dutch_flavored_inventory()
    hits = sum(bool(generate_romanization(random.Random(seed), inventory, ()).grammatical_spelling.capitalized_pos) for seed in _SEEDS)
    assert hits > 0


def test_mute_suffix_fires_at_a_nonzero_rate_with_no_source_language():
    inventory = _dutch_flavored_inventory()
    hits = sum(
        bool(generate_romanization(random.Random(seed), inventory, ()).grammatical_spelling.mute_suffix_by_pos)
        for seed in _SEEDS
    )
    assert hits > 0


def test_all_caps_fires_at_a_nonzero_rate_when_allowed():
    inventory = _dutch_flavored_inventory()
    hits = sum(
        bool(generate_romanization(random.Random(seed), inventory, (), allow_all_caps=True).grammatical_spelling.all_caps_pos)
        for seed in _SEEDS
    )
    assert hits > 0


def test_all_caps_never_fires_when_not_allowed():
    inventory = _dutch_flavored_inventory()
    for seed in _SEEDS:
        scheme = generate_romanization(random.Random(seed), inventory, ())  # allow_all_caps defaults False
        assert scheme.grammatical_spelling.all_caps_pos == ()


def test_german_source_language_biases_toward_capitalizing_nouns():
    inventory = _german_inventory()
    unbiased = sum(
        PartOfSpeech.NOUN in generate_romanization(random.Random(seed), inventory, ()).grammatical_spelling.capitalized_pos
        for seed in _SEEDS
    )
    biased = sum(
        PartOfSpeech.NOUN in generate_romanization(random.Random(seed), inventory, ("German",)).grammatical_spelling.capitalized_pos
        for seed in _SEEDS
    )
    assert biased > unbiased


def test_full_strictness_makes_german_noun_capitalization_near_certain():
    inventory = _german_inventory()
    strict = sum(
        PartOfSpeech.NOUN
        in generate_romanization(
            random.Random(seed), inventory, ("German",), strictness=1.0
        ).grammatical_spelling.capitalized_pos
        for seed in _SEEDS
    )
    assert strict > len(_SEEDS) * 0.97


def test_full_strictness_suppresses_capitalization_for_a_non_capitalizing_language():
    # English doesn't declare capitalized_pos -- at strictness=1.0 it
    # should never invent capitalization real English doesn't have,
    # unlike the base rate's usual "some seeds fire" behavior.
    inventory = _english_inventory()
    hits = sum(
        bool(generate_romanization(random.Random(seed), inventory, ("English",), strictness=1.0).grammatical_spelling.capitalized_pos)
        for seed in _SEEDS
    )
    assert hits == 0


def test_full_strictness_suppresses_mute_suffix_for_a_non_mute_suffix_language():
    # German doesn't declare mute_suffix_by_pos -- at strictness=1.0 it
    # should never invent a silent-letter convention real German lacks.
    inventory = _german_inventory()
    hits = sum(
        bool(generate_romanization(random.Random(seed), inventory, ("German",), strictness=1.0).grammatical_spelling.mute_suffix_by_pos)
        for seed in _SEEDS
    )
    assert hits == 0


def test_full_strictness_suppresses_all_caps_even_when_explicitly_allowed():
    # No real language does this -- strictness should suppress it to
    # exactly 0% even when the caller opts into allow_all_caps.
    inventory = _german_inventory()
    hits = sum(
        bool(
            generate_romanization(
                random.Random(seed), inventory, ("German",), allow_all_caps=True, strictness=1.0
            ).grammatical_spelling.all_caps_pos
        )
        for seed in _SEEDS
    )
    assert hits == 0


# French no longer curates mute_suffix_by_pos -- its real verb-infinitive
# endings (-er/-ir/-re) are modeled as genuine phonological word_classes
# instead (see core.grammar.WordClass, generation.word_class_gen, and
# french.yaml's own comment on why this supersedes the old mechanism for
# this profile specifically); the equivalent reference-bias test for that
# now lives in test_generation_and_translation.py, against the module that
# actually consumes word_classes.


def test_evolve_romanization_carries_grammatical_spelling_forward_unchanged():
    inventory = _german_inventory()
    base = next(
        s
        for seed in _SEEDS
        if (s := generate_romanization(random.Random(seed), inventory, ("German",))).grammatical_spelling.capitalized_pos
    )
    evolved, _ = evolve_romanization(base, inventory, random.Random(99), ())
    assert evolved.grammatical_spelling == base.grammatical_spelling


def _profile_inventory(profile) -> PhonemeInventory:
    return PhonemeInventory(
        consonants=tuple(_CONSONANT_BY_IPA[s] for s in profile.consonants),
        vowels=tuple(_VOWEL_BY_IPA[s] for s in profile.vowels),
    )


def test_full_strictness_french_o_produces_more_than_one_real_spelling():
    # Integration-level check for the weighted-alternative mechanism:
    # across many independently-generated schemes, French /o/ ("o"/"au"/
    # "eau") shouldn't collapse to always the same spelling.
    french = next(p for p in REFERENCE_LANGUAGES if p.name == "French")
    inventory = _profile_inventory(french)
    spellings = set()
    for seed in range(40):
        scheme = generate_romanization(random.Random(seed), inventory, ("French",), strictness=1.0)
        suffix = str(seed)
        result = scheme.apply(f"po{suffix}")
        assert result.startswith("p") and result.endswith(suffix)
        spellings.add(result[1 : -len(suffix)])
    assert spellings <= {"o", "au", "eau"}
    assert len(spellings) > 1


def test_full_strictness_english_schwa_produces_more_than_one_real_spelling():
    english = next(p for p in REFERENCE_LANGUAGES if p.name == "English")
    inventory = _profile_inventory(english)
    spellings = set()
    for seed in range(40):
        scheme = generate_romanization(random.Random(seed), inventory, ("English",), strictness=1.0)
        suffix = str(seed)
        result = scheme.apply(f"p{'ə'}{suffix}")
        assert result.startswith("p") and result.endswith(suffix)
        spellings.add(result[1 : -len(suffix)])
    assert spellings <= {"a", "e", "o", "u", "i"}
    assert len(spellings) > 1


def test_full_strictness_french_wa_spells_as_the_real_joint_moi_not_moia():
    # The concrete bug this feature fixes: /w/+/a/ used to spell as
    # "oi"+"a" ("moia") since /w/'s own conditioned rule only overrode
    # its own slot -- real French "moi" is "oi" as one joint unit.
    french = next(p for p in REFERENCE_LANGUAGES if p.name == "French")
    inventory = _profile_inventory(french)
    for seed in range(10):
        scheme = generate_romanization(random.Random(seed), inventory, ("French",), strictness=1.0)
        assert scheme.apply("mwa") == "moi"


def test_evolve_romanization_carries_joint_spellings_forward_when_not_reformed():
    french = next(p for p in REFERENCE_LANGUAGES if p.name == "French")
    inventory = _profile_inventory(french)
    base = generate_romanization(random.Random(1), inventory, ("French",), strictness=1.0)
    assert base.onset_nucleus_spellings  # sanity: the base scheme actually has it
    evolved, _ = evolve_romanization(base, inventory, random.Random(2), ("French",), reform_rate=0.0, strictness=1.0)
    assert evolved.onset_nucleus_spellings == base.onset_nucleus_spellings


# --- punctuation style ----------------------------------------------------


def test_generate_romanization_itself_always_defaults_to_standard_punctuation():
    # punctuation_style is deliberately NOT rolled inside generate_romanization
    # (see _roll_punctuation_style below) -- generator.py rolls it from its
    # own independent stream and overrides it afterward, so this function's
    # own output always has the RomanizationScheme default regardless of rng.
    inventory = _dutch_flavored_inventory()
    styles = {generate_romanization(random.Random(seed), inventory).punctuation_style for seed in _SEEDS}
    assert styles == {PunctuationStyle.STANDARD}


def test_roll_punctuation_style_rolls_both_values_across_a_seed_range():
    styles = {_roll_punctuation_style(random.Random(seed)) for seed in _SEEDS}
    assert styles == {PunctuationStyle.STANDARD, PunctuationStyle.NONE}


def test_roll_punctuation_style_none_is_a_small_minority():
    none_count = sum(_roll_punctuation_style(random.Random(seed)) is PunctuationStyle.NONE for seed in _SEEDS)
    # Illustrative rate (~0.12) -- a loose statistical band, not an exact count.
    assert 0 < none_count < len(_SEEDS) * 0.3
