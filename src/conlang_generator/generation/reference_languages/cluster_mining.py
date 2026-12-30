"""Real cluster-usage frequency, mined from each profile's own curated
``real_lexicon`` word list -- roadmap section 2's "Identity" level's
missing piece. ``ReferenceLanguageProfile.attested_{onset,coda}_clusters``
is a hand-curated *set* (a cluster is in it or it isn't, no frequency
information at all); this module counts how many distinct real words
actually use each one, so a genuinely common cluster ("st") can be weighted
above a merely-legal, rarely-used one ("sk") -- something no existing
mechanism does (``word_builder._cluster_weight`` only ever multiplies the
cluster's two members' own *individual* symbol prevalence together).

Deliberately not a ``ReferenceLanguageProfile`` field: this is derived data
computed from the real word list, not something a human curates by hand,
so it stays a separate, cached, computed-on-demand lookup -- the same shape
``lexicon_audit.profile_structure``/``_known_symbols`` already use for
other derived-not-curated data.
"""

from __future__ import annotations

import functools
from collections import Counter

from conlang_generator.generation.reference_languages import lexicon_audit
from conlang_generator.generation.reference_languages.real_lexicon import real_words

_ClusterTiers = dict[str, tuple[tuple[str, ...], ...]]


def _runs(tokens: list[tuple[str, bool]]) -> list[tuple[str, ...]]:
    """Every maximal run of non-vowel symbols in ``tokens`` (``(symbol,
    is_vowel)`` pairs, as ``lexicon_audit._tokens`` returns), in order --
    the coda-side mirror of ``phonology_gen._consonant_runs``, operating on
    already-tokenized real words instead of a raw IPA string. The last
    entry is the word-final (unambiguous coda) run; every earlier one is a
    plain onset-like signal (genuinely ambiguous vs. the previous
    syllable's own coda without a real syllabifier -- the same deliberately
    rough convention ``_consonant_runs`` already documents)."""
    runs: list[tuple[str, ...]] = []
    current: list[str] = []
    for symbol, is_vowel in tokens:
        if is_vowel:
            runs.append(tuple(current))
            current = []
        else:
            current.append(symbol)
    runs.append(tuple(current))
    return runs


def _bucket(counts: Counter) -> _ClusterTiers:
    """Buckets one cluster *size*'s own word-type counts into the same
    ``very_common``/``common``/``uncommon``/``rare`` tier names a profile's
    ``{onset,nucleus,coda}_frequency_tiers`` already use, by each cluster's
    own share of that size's max count -- mirrors ``phonology_gen._bucket_
    frequency_tiers`` exactly (not imported: a private, ~10-line helper,
    cheaper to duplicate once than to couple these two modules over)."""
    if not counts:
        return {}
    max_count = max(counts.values())
    tiers: dict[str, list[tuple[str, ...]]] = {"very_common": [], "common": [], "uncommon": [], "rare": []}
    for cluster, count in counts.items():
        share = count / max_count
        tier = "very_common" if share >= 0.6 else "common" if share >= 0.3 else "uncommon" if share >= 0.1 else "rare"
        tiers[tier].append(cluster)
    return {tier: tuple(sorted(clusters)) for tier, clusters in tiers.items() if clusters}


def _merge(tier_dicts: list[_ClusterTiers]) -> _ClusterTiers:
    merged: dict[str, list[tuple[str, ...]]] = {}
    for tiers in tier_dicts:
        for tier, clusters in tiers.items():
            merged.setdefault(tier, []).extend(clusters)
    return {tier: tuple(sorted(clusters)) for tier, clusters in merged.items()}


@functools.lru_cache(maxsize=None)
def mined_cluster_tiers(name: str) -> tuple[_ClusterTiers, _ClusterTiers]:
    """``(onset_tiers, coda_tiers)``: each a tier name -> cluster tuples
    mapping, same shape as ``ReferenceLanguageProfile.onset_frequency_
    tiers`` but keyed by whole clusters (length >= 2) instead of single
    symbols, mined from ``real_words(name)``. Bucketed *separately per
    cluster size* (pairs vs. triples vs. quads), so a triple's own rarity
    is judged against other triples, not swamped by every pair's much
    higher raw count, then merged back into one dict per position. Counts
    are word-*type*, not token -- a cluster recurring within one word (two
    separate runs, or twice in the same run) only adds 1 to its own count,
    same discipline ``phonology_gen._seed_structural_profile``'s own
    mining already established (and the same bug to avoid: never
    ``Counter.update(dict.fromkeys(...))``, which silently turns every
    count into ``None``). Empty or thin real-word corpora degrade to
    ``{}`` for a position -- an honest abstain, not a fabricated signal,
    the same convention every other optional profile field already uses."""
    onset_counts: dict[int, Counter] = {}
    coda_counts: dict[int, Counter] = {}
    for _, ipa in real_words(name).values():
        tokens = lexicon_audit._tokens(ipa, name)
        if not tokens:
            continue
        runs = _runs(tokens)
        onset_runs, coda_run = runs[:-1], runs[-1]
        onset_sizes: dict[int, set[tuple[str, ...]]] = {}
        for run in onset_runs:
            if len(run) >= 2:
                onset_sizes.setdefault(len(run), set()).add(run)
        for size, clusters in onset_sizes.items():
            onset_counts.setdefault(size, Counter()).update(clusters)
        if len(coda_run) >= 2:
            coda_counts.setdefault(len(coda_run), Counter())[coda_run] += 1
    onset_tiers = _merge([_bucket(counts) for counts in onset_counts.values()])
    coda_tiers = _merge([_bucket(counts) for counts in coda_counts.values()])
    return onset_tiers, coda_tiers
