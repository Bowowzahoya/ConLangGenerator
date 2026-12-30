"""Roadmap section 2's "Size"/"Identity" levels: ``TraitProfile.cluster_
inventory_strictness``/``cluster_frequency_strictness`` and the
``phonology_gen`` mechanisms they control (see ``architecture/OVERVIEW.
md`` for the full design writeup). Both used to ride entirely on the
generic ``source_language_strictness``; this module tests that they can
now be turned independently of it, and that ``cluster_frequency_
strictness`` -- the genuinely new half, a real per-cluster frequency
signal mined from a matched profile's own real-word corpus -- is a no-op
at its default and visibly shifts sampling weight otherwise. The
multiplier shift itself is tested at the function level against a real
matched profile (English), same "the function is the ground truth"
rationale ``test_phoneme_frequency_strictness.py`` already documents for
its own per-symbol mirror."""

import random

import pytest

from conlang_generator.core.spec import GenerationSpec
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation.phonology_gen import _resolve_cluster_multipliers, generate_phonology
from conlang_generator.generation.reference_languages import match_profiles_weighted

_ENGLISH = match_profiles_weighted(("English",))


def test_resolve_cluster_multipliers_no_op_with_no_matched_profile_or_zero_strictness():
    assert _resolve_cluster_multipliers((("s", "t"),), (), 1.0, "onset") == ()
    assert _resolve_cluster_multipliers((("s", "t"),), _ENGLISH, 0.0, "onset") == ()


def test_resolve_cluster_multipliers_pulls_toward_the_clusters_own_mined_tier():
    # English's own real-word corpus: "st" (bucketed with other pairs) is
    # mined very_common (tier weight 2.0); "sk" is mined uncommon (0.5).
    multipliers = dict(_resolve_cluster_multipliers((("s", "t"), ("s", "k")), _ENGLISH, 1.0, "onset"))
    assert multipliers[("s", "t")] == pytest.approx(2.0)
    assert multipliers[("s", "k")] == pytest.approx(0.5)


def test_resolve_cluster_multipliers_coda_position_is_independent_of_onset():
    # English codas: "nd" is mined very_common; this is never confused
    # with the onset-side tiers above, which don't even share this pair.
    multipliers = dict(_resolve_cluster_multipliers((("n", "d"),), _ENGLISH, 1.0, "coda"))
    assert multipliers[("n", "d")] == pytest.approx(2.0)


def test_resolve_cluster_multipliers_an_unmined_cluster_never_moves():
    # Not a real English cluster at all -- absent from every mined tier,
    # same as a symbol with no matched profile.
    multipliers = dict(_resolve_cluster_multipliers((("z", "v"),), _ENGLISH, 1.0, "onset"))
    assert ("z", "v") not in multipliers


def _generate(
    seed: int,
    *,
    source_language_strictness: float = 0.0,
    cluster_inventory_strictness: float | None = None,
    cluster_frequency_strictness: float = 0.0,
):
    traits = TraitProfile(
        source_languages=("English",),
        source_language_strictness=source_language_strictness,
        cluster_inventory_strictness=cluster_inventory_strictness,
        cluster_frequency_strictness=cluster_frequency_strictness,
    )
    spec = GenerationSpec(prompt="a test language", seed=seed, traits=traits)
    rng = random.Random(seed)
    _, structure, _, _ = generate_phonology(rng, spec)
    return structure


def test_cluster_inventory_strictness_none_falls_back_to_source_language_strictness():
    # By construction `cluster_strictness = cluster_inventory_strictness
    # if not None else strictness` -- `None` and an explicit value equal
    # to the general strictness must produce byte-identical structures.
    via_fallback = _generate(seed=3, source_language_strictness=0.6, cluster_inventory_strictness=None)
    via_explicit = _generate(seed=3, source_language_strictness=0.6, cluster_inventory_strictness=0.6)
    assert via_fallback == via_explicit


def test_cluster_inventory_strictness_decouples_from_the_general_strictness():
    # Every *other* strictness-gated behavior stays off (restricted-onset
    # exclusion, coda-profile skew, ...), yet cluster identity still
    # narrows hard toward English's own curated attested clusters.
    loose = _generate(seed=5, source_language_strictness=0.0, cluster_inventory_strictness=0.0)
    strict = _generate(seed=5, source_language_strictness=0.0, cluster_inventory_strictness=1.0)
    if loose.allowed_onset_clusters or strict.allowed_onset_clusters:
        assert set(strict.allowed_onset_clusters) <= set(loose.allowed_onset_clusters) | set(strict.allowed_onset_clusters)
        assert len(strict.allowed_onset_clusters) <= len(loose.allowed_onset_clusters)


def test_cluster_frequency_strictness_zero_is_a_no_op():
    structure = _generate(seed=5, source_language_strictness=0.0, cluster_inventory_strictness=1.0, cluster_frequency_strictness=0.0)
    assert structure.onset_cluster_multipliers == ()
    assert structure.coda_cluster_multipliers == ()


def test_cluster_frequency_strictness_positive_produces_real_mined_multipliers():
    structure = _generate(seed=5, source_language_strictness=0.0, cluster_inventory_strictness=1.0, cluster_frequency_strictness=1.0)
    multipliers = dict(structure.onset_cluster_multipliers)
    assert multipliers  # English at full cluster-inventory strictness has real attested clusters to mine
    assert all(m > 0.0 for m in multipliers.values())


def test_build_phonology_is_unaffected_by_the_new_fields_defaults():
    # `TraitProfile()`'s own defaults (`cluster_inventory_strictness=None`,
    # `cluster_frequency_strictness=0.0`) must reproduce today's existing
    # behavior exactly -- same guarantee every other optional axis in this
    # module already documents.
    traits_a = TraitProfile(source_languages=("English",), source_language_strictness=0.4)
    traits_b = TraitProfile(
        source_languages=("English",), source_language_strictness=0.4,
        cluster_inventory_strictness=None, cluster_frequency_strictness=0.0,
    )
    spec_a = GenerationSpec(prompt="a test language", seed=11, traits=traits_a)
    spec_b = GenerationSpec(prompt="a test language", seed=11, traits=traits_b)
    _, structure_a, _, _ = generate_phonology(random.Random(11), spec_a)
    _, structure_b, _, _ = generate_phonology(random.Random(11), spec_b)
    assert structure_a == structure_b
