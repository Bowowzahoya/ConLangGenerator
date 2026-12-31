"""Roadmap section 5's rule lottery (``phonology_gen._select_border_rules``):
which of the *entire* curated ``reference_languages`` border-rule pool a
generated language ends up with -- not just its own matched source(s), see
the function's own docstring. Tested directly against the function rather
than through a full ``generate_language`` call, the same "the function is
the ground truth" rationale this project's other strictness-dial test
modules already use."""

import random

from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.phonology_gen import _select_border_rules
from conlang_generator.generation.reference_languages import BORDER_RULE_POOL, match_profiles_weighted

_KOREAN_RULES = frozenset(rule for origin, rule in BORDER_RULE_POOL if origin == "Korean")
_NON_KOREAN_RULES = frozenset(rule for origin, rule in BORDER_RULE_POOL if origin != "Korean")
# Every symbol any pool rule could ever write, so these lottery-mechanics tests (which aren't
# about inventory filtering at all) never incidentally lose a candidate to it -- see phonology_
# gen._select_border_rules's own inventory_symbols filter and architecture/OVERVIEW.md's entry
# on the real bug it fixes (a rule writing a symbol never drawn into this run's own inventory).
_ALL_OUTPUT_SYMBOLS = frozenset().union(*(rule.output_symbols() for _, rule in BORDER_RULE_POOL))


def test_pool_has_the_sixteen_rules_ported_so_far():
    # Not a moving target in practice -- guards against silently losing a
    # rule if a future profile edit drops one by accident. 5 from the
    # original Hindi/Bengali/Korean port, 4 more from roadmap section 5's
    # broader survey pass (Japanese, Finnish, Spanish, Nahuatl), 4 more
    # from that survey's own voicing-assimilation follow-up (Polish,
    # Russian, Serbo-Croatian, Dutch), 3 more from a second follow-up
    # (Swedish, Norwegian, Yoruba -- Tamil was researched and dropped,
    # see architecture/OVERVIEW.md's own entry on why).
    assert len(BORDER_RULE_POOL) == 16


def test_sourceless_generation_occasionally_lands_a_rule_at_the_baseline_rate():
    traits = TraitProfile()  # no source_languages at all
    results = [_select_border_rules(random.Random(seed), (), traits, _ALL_OUTPUT_SYMBOLS) for seed in range(300)]
    # "Not just for source languages" -- some fraction of a sourceless
    # generation's own seeds genuinely pick up a real curated rule.
    assert any(rules for rules in results)
    # But it stays comparatively rare per *individual* rule (the whole
    # point of a low baseline rate) even though, with 16 independent
    # candidates now in the pool (up from 5, then 9, then 13), the chance
    # that *some* rule fires climbs well past "most seeds get none":
    # 1-(1-0.08)**16 ≈ 0.74, so roughly three-quarters of all seeds landing
    # at least one is the expected, not a buggy, outcome -- the bound below
    # just guards against a much higher over-triggering rate than that.
    assert sum(1 for rules in results if rules) < len(results) * 0.85


def test_a_fully_weighted_matched_source_dominates_its_own_rules_at_full_strictness():
    traits = TraitProfile(source_languages=("Korean",), syllable_border_selection_strictness=1.0)
    weighted_profiles = match_profiles_weighted(("Korean",))
    selected_counts = [
        len(_select_border_rules(random.Random(seed), weighted_profiles, traits, _ALL_OUTPUT_SYMBOLS))
        for seed in range(100)
    ]
    non_korean_hits = sum(
        1
        for seed in range(100)
        if set(_select_border_rules(random.Random(seed), weighted_profiles, traits, _ALL_OUTPUT_SYMBOLS))
        & _NON_KOREAN_RULES
    )
    korean_hits = sum(
        1
        for seed in range(100)
        if set(_select_border_rules(random.Random(seed), weighted_profiles, traits, _ALL_OUTPUT_SYMBOLS))
        & _KOREAN_RULES
    )
    assert korean_hits > 80  # near-certain at strictness 1.0 with a fully-weighted single source
    assert non_korean_hits < korean_hits  # the baseline-rate-only pool stays visibly rarer
    assert any(selected_counts)  # sanity: the mechanism actually selects something


def test_explicit_rule_count_pins_the_exact_count():
    traits = TraitProfile(syllable_border_rule_count=2)
    for seed in range(20):
        assert len(_select_border_rules(random.Random(seed), (), traits, _ALL_OUTPUT_SYMBOLS)) == 2


def test_requesting_more_than_the_pool_holds_clamps_to_the_pool_size():
    traits = TraitProfile(syllable_border_rule_count=100)
    result = _select_border_rules(random.Random(0), (), traits, _ALL_OUTPUT_SYMBOLS)
    assert len(result) == len(BORDER_RULE_POOL)
    assert set(result) == {rule for _, rule in BORDER_RULE_POOL}


def test_source_language_strictness_alone_does_not_nudge_the_lottery():
    # Confirms the deliberate "don't reuse a dial" split: naming a source
    # and cranking the *unrelated* source_language_strictness dial (which
    # drives plenty of other axes elsewhere in phonology_gen) does nothing
    # here on its own -- only syllable_border_selection_strictness does.
    traits = TraitProfile(source_languages=("Korean",), source_language_strictness=1.0)
    weighted_profiles = match_profiles_weighted(("Korean",))
    korean_hits = sum(
        1
        for seed in range(100)
        if set(_select_border_rules(random.Random(seed), weighted_profiles, traits, _ALL_OUTPUT_SYMBOLS))
        & _KOREAN_RULES
    )
    assert korean_hits < 30  # stays at roughly the sourceless baseline rate, not near-certain


def test_explicit_count_still_favors_a_matched_sources_own_rules():
    traits = TraitProfile(
        source_languages=("Korean",), syllable_border_selection_strictness=1.0, syllable_border_rule_count=1,
    )
    weighted_profiles = match_profiles_weighted(("Korean",))
    picks = [
        _select_border_rules(random.Random(seed), weighted_profiles, traits, _ALL_OUTPUT_SYMBOLS)[0]
        for seed in range(50)
    ]
    # Recomputed (40 -> 30) after the pool grew 13 -> 16 (Swedish/
    # Norwegian/Yoruba): 3 more baseline-weight competitors dilute Korean's
    # own share of the total lottery weight a bit further, measured
    # empirically at ~74% over 2000 seeds (was comfortably above 80% at
    # pool size 13) -- still a clear, non-coincidental "favors the matched
    # source" signal, well above the sibling test above's own <30 baseline
    # bound, just no longer near-certain at only 50 samples.
    assert sum(1 for pick in picks if pick in _KOREAN_RULES) > 30
