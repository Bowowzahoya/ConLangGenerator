"""Named, holistic word-internal phonological rules -- the ones a per-symbol,
single-neighbor-conditioned mechanism (``core.romanization.RomanizationRule``'s
own ``preceding``/``following``) genuinely can't express, because they need
to scan a word's *whole* syllable sequence rather than one adjacent symbol.

Data-driven: a profile declares its own real rules as ``core.phonology.
BorderRule`` data (see its own docstring for the two shapes -- cross-
syllable substitution, or nucleus deletion); ``generation.phonology_gen``'s
rule lottery decides, once per generated language, which of the *entire*
curated pool a language ends up with (not just its own matched source(s) --
see that module's own docstring); ``word_builder.build_word`` rolls each of
*that* language's own resolved rules independently per word against
``syllable_border_strictness`` and hands only the winners to ``apply()``
here. ``apply()`` itself stays pure/deterministic (no rng) -- the only
public entry point.

Operates on the same ``(onset, nucleus, coda)`` syllable-tuple list
``word_builder.build_word`` already assembles internally, *not* on a flat
IPA string re-tokenized after the fact: each syllable's own onset/coda
split was already an unambiguous decision made while that syllable was
built, so working at this level sidesteps the maximal-onset resyllabification
ambiguity a flat-string rewrite would have to re-solve from scratch.
"""

from __future__ import annotations

from conlang_generator.core.phonology import BorderRule, SyllableStructure

Syllable = tuple[tuple[str, ...], str, tuple[str, ...]]


def apply(syllables: list[Syllable], rules: tuple[BorderRule, ...], structure: SyllableStructure) -> list[Syllable]:
    """``syllables`` with every rule in ``rules`` applied (unchanged for an
    empty tuple -- the same "abstain rather than crash on nothing to do"
    convention the old string-dispatch version of this function already
    followed). Deletion-type rules (``delete_nucleus`` set) run first, in a
    single combined pass -- they can shorten the word by a whole syllable,
    which a later pass needs to already see -- then substitution-type rules
    (``substitutions`` set) run in a second combined pass over the
    (possibly now-shorter) result."""
    deletion_rules = [r for r in rules if r.delete_nucleus]
    substitution_rules = [r for r in rules if r.substitutions]
    syls = _delete_nuclei(syllables, structure, deletion_rules) if deletion_rules else list(syllables)
    if substitution_rules:
        syls = _apply_substitutions(syls, structure, substitution_rules)
    return syls


def _delete_nuclei(syllables: list[Syllable], structure: SyllableStructure, rules: list[BorderRule]) -> list[Syllable]:
    """The standard computational formulation of Hindi schwa deletion
    (Ohala 1983; Narasimhan, Sproat & Kiraz 2004's own widely-cited
    ``ə -> ∅ / VC_CV`` rule, as implemented in essentially every Hindi
    grapheme-to-phoneme system), generalized to however many deletion-type
    ``BorderRule``s this language's own lottery landed on: a word's own
    *citation*-form spelling gives every consonant an inherent vowel by
    default (the real Devanagari akṣara convention this project's
    syllable-by-syllable generation already mirrors), and deletion then
    removes some of them to reach the real pronounced form.

    Word-final (``delete_if_word_final``): the last syllable's own nucleus
    deletes if it matches ``rule.delete_nucleus`` -- real "nagar" from
    underlying na-ga-ra, never a bare word-final schwa/inherent-vowel in
    real spoken Hindi -- unless this is the word's *only* syllable, since a
    word needs at least one nucleus.

    Medial (``delete_if_previous_closed`` -- Hindi only, see below):
    scanning right-to-left, an internal syllable's own nucleus deletes
    when it matches ``rule.delete_nucleus`` and the syllable immediately to
    its own *left* is itself closed (has a coda) -- the rule's own "VC"
    left context; the "CV" right context is trivially satisfied by any
    internal syllable (it's followed by an ordinary onset+vowel by
    definition), so the left-context check is the one this function
    actually needs to make. This is what real Hindi "dharm"/"mitr"-style
    closed-medial-syllable words come from (an underlying tri-syllabic
    C-schwa-C-schwa-C-schwa collapsing to one syllable once both its own
    inherent vowels delete).

    Bengali's own real facts are far less confidently documented for this
    project's own honesty standard (its inherent vowel /ɔ/ has its own,
    *different* realization/deletion pattern, and there's no citable formal
    medial rule the way Hindi has one) -- so Bengali's own curated
    ``BorderRule`` leaves ``delete_if_previous_closed`` at its default
    ``False``, keeping it to only the one fact this project is confident
    about: real Bengali citation-form nouns of 2+ syllables regularly drop
    a word-final inherent vowel the same way Hindi's own final syllable
    does (see ``bengali.yaml``'s own comment on this).

    Every deletion is checked against ``structure.is_valid_syllable``
    before committing (the resulting merged coda has to actually be a
    legal cluster for this language) and simply skipped, not forced
    through, when it isn't -- the same "abstain rather than fabricate an
    illegal form" discipline ``word_builder._STRESS_REDUCTION_RATE``'s own
    legality check already practices."""
    if len(syllables) <= 1:
        return syllables
    syls = list(syllables)
    by_vowel = {r.delete_nucleus: r for r in rules}  # last rule for a given vowel wins if more than one share it

    def merge_into_previous(index: int) -> bool:
        prev_onset, prev_nucleus, prev_coda = syls[index - 1]
        cur_onset, _, cur_coda = syls[index]
        new_coda = prev_coda + cur_onset + cur_coda
        is_final = index == len(syls) - 1
        is_initial = index - 1 == 0
        if not structure.is_valid_syllable(prev_onset, prev_nucleus, new_coda, is_final, is_initial):
            return False
        syls[index - 1] = (prev_onset, prev_nucleus, new_coda)
        del syls[index]
        return True

    last_rule = by_vowel.get(syls[-1][1])
    if last_rule is not None and last_rule.delete_if_word_final:
        merge_into_previous(len(syls) - 1)

    i = len(syls) - 2
    while i >= 1:  # the word's own first syllable is never a deletion target
        rule = by_vowel.get(syls[i][1])
        if rule is not None and rule.delete_if_previous_closed and syls[i - 1][2]:  # preceding syllable is closed
            merge_into_previous(i)
        i -= 1

    return syls


def _apply_substitutions(syllables: list[Syllable], structure: SyllableStructure, rules: list[BorderRule]) -> list[Syllable]:
    """Cross-syllable consonant substitution at a coda/onset boundary --
    real Korean pronunciation regularly differs from what its own syllable
    blocks would suggest read one at a time. Generalizes the pattern real
    Korean nasalization/tensification/lateralization already instantiate:
    never changes syllable count or which nucleus is where, only ever
    rewrites one coda or onset consonant's own identity, so it's safe to
    scan every adjacent syllable pair once, left to right, independently.

    Every ``BorderRule.substitutions`` list is checked at each boundary;
    the first matching pair across all active rules wins (real Korean's own
    three sub-rules are already mutually exclusive by their own trigger
    conditions -- nasalization keys on the onset being nasal, tensification
    on it being a plain obstruent, lateralization on the pair being exactly
    {n, l} -- so in practice at most one rule's pair ever matches a given
    boundary regardless of order).

    Every rewrite is checked against ``structure.is_valid_syllable`` before
    committing and simply skipped, not forced through, when the result
    wouldn't actually be legal for this language -- the same "abstain
    rather than fabricate" discipline the deletion rules above already
    practice."""
    pair_to_result = {(sub.coda, sub.onset): sub for rule in rules for sub in rule.substitutions}
    syls = list(syllables)
    for i in range(len(syls) - 1):
        onset, nucleus, coda = syls[i]
        next_onset, next_nucleus, next_coda = syls[i + 1]
        if not coda or not next_onset:
            continue
        sub = pair_to_result.get((coda[-1], next_onset[0]))
        if sub is None:
            continue
        new_c1 = sub.new_coda or coda[-1]
        new_c2 = sub.new_onset or next_onset[0]
        if new_c1 == coda[-1] and new_c2 == next_onset[0]:
            continue
        new_coda = coda[:-1] + (new_c1,)
        new_next_onset = (new_c2,) + next_onset[1:]
        if not structure.is_valid_syllable(onset, nucleus, new_coda, False, i == 0) or not structure.is_valid_syllable(
            new_next_onset, next_nucleus, next_coda, i + 1 == len(syls) - 1, False
        ):
            continue
        syls[i] = (onset, nucleus, new_coda)
        syls[i + 1] = (new_next_onset, next_nucleus, next_coda)
    return syls
