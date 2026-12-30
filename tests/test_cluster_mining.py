"""``cluster_mining.mined_cluster_tiers``: roadmap section 2's "Identity"
level's missing piece, real cluster-usage frequency mined from a
profile's own curated ``real_lexicon`` corpus (see ``architecture/
OVERVIEW.md`` for the full design writeup). Uses a real profile name
throughout (``lexicon_audit._known_symbols`` looks one up directly) with
``real_words`` monkeypatched to a small, hand-built fixture instead of the
real corpus, so exact counts/tiers are fully controlled and the test
doesn't drift if the real curated lexicon changes. ``mined_cluster_tiers``
is itself ``lru_cache``d, so every test clears that cache before and
after to avoid leaking a monkeypatched result into another test (or a
real one) that happens to ask for the same profile name."""

import pytest

from conlang_generator.generation.reference_languages import cluster_mining

# An arbitrary real profile name (`_known_symbols` requires one); every
# fixture word below uses only single-character IPA symbols, which are
# tokenizable regardless of which real profile's own curated symbol set
# we pick (see `lexicon_audit._SINGLE`, the project-wide single-character
# pool every profile's own `_known_symbols` includes unconditionally).
_PROFILE = "Quechua"


@pytest.fixture(autouse=True)
def _clear_mining_cache():
    cluster_mining.mined_cluster_tiers.cache_clear()
    yield
    cluster_mining.mined_cluster_tiers.cache_clear()


def _mine(monkeypatch, words: dict[str, tuple[str, str]]):
    monkeypatch.setattr(cluster_mining, "real_words", lambda name: words if name == _PROFILE else {})
    return cluster_mining.mined_cluster_tiers(_PROFILE)


def test_empty_corpus_returns_empty_tiers_not_a_crash(monkeypatch):
    onset_tiers, coda_tiers = _mine(monkeypatch, {})
    assert onset_tiers == {}
    assert coda_tiers == {}


def test_a_word_with_no_tokens_is_skipped_not_a_crash(monkeypatch):
    onset_tiers, coda_tiers = _mine(monkeypatch, {"w": ("", "")})
    assert onset_tiers == {}
    assert coda_tiers == {}


def test_word_type_not_token_counting_a_repeated_onset_cluster_counts_once():
    # "astastaa": a,s,t,a,s,t,a,a -- the consonant run "st" occurs *twice*
    # between vowels within this one word (onset-side, not word-final).
    runs = cluster_mining._runs([
        ("a", True), ("s", False), ("t", False), ("a", True),
        ("s", False), ("t", False), ("a", True), ("a", True),
    ])
    assert runs == [(), ("s", "t"), ("s", "t"), (), ()]


def test_mined_tiers_word_type_dedup_and_separate_size_bucketing(monkeypatch):
    words = {
        # ("s", "t") occurs twice in this one word's onset runs -- word-
        # type counting must count it once, not twice.
        "dup": ("x1", "astastaa"),
        # A second, separate word also using ("s", "t") once: total raw
        # word-type count across the corpus is 2, not 3.
        "again": ("x2", "astaa"),
        # A less common onset pair, used by only one word: count 1.
        "rare_pair": ("x3", "akpa"),
        # The only onset *triple* in this corpus, used by one word. If
        # triples were bucketed together with pairs, its count (1) would
        # be judged against the pairs' own max (2) and land in "common";
        # bucketed separately (this module's own contract), it is the max
        # of its own size and lands in "very_common" instead.
        "triple": ("x4", "astraa"),
        # Two words share one coda cluster; a second coda cluster is used
        # by only one word.
        "coda_common_a": ("x5", "ast"),
        "coda_common_b": ("x6", "ast"),
        "coda_rare": ("x7", "akt"),
    }
    onset_tiers, coda_tiers = _mine(monkeypatch, words)
    assert onset_tiers == {
        "very_common": (("s", "t"), ("s", "t", "r")),
        "common": (("k", "p"),),
    }
    assert coda_tiers == {
        "very_common": (("s", "t"),),
        "common": (("k", "t"),),
    }


def test_single_consonant_runs_never_counted_as_a_cluster(monkeypatch):
    # "apa": a single consonant between/after vowels -- never a run of
    # length >= 2, so neither onset nor coda tiers should ever mention it.
    onset_tiers, coda_tiers = _mine(monkeypatch, {"w": ("x", "apa")})
    assert onset_tiers == {}
    assert coda_tiers == {}


def test_result_is_cached_per_profile_name(monkeypatch):
    monkeypatch.setattr(cluster_mining, "real_words", lambda name: {"w": ("x", "astaa")} if name == _PROFILE else {})
    first = cluster_mining.mined_cluster_tiers(_PROFILE)
    monkeypatch.setattr(cluster_mining, "real_words", lambda name: {})
    second = cluster_mining.mined_cluster_tiers(_PROFILE)
    assert first == second
