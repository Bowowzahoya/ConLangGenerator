"""A small, hand-curated set of real languages' rough phonological +
orthographic profiles, used to bias generation toward "sounds like X" /
"mix of X and Y" when ``TraitProfile.source_languages`` names one we
recognize -- see ``TraitProfile.source_language_strictness`` for the dial
that turns that bias into a hard restriction.

Symbol sets are restricted to symbols already in ``phonology_gen.py``'s
pools (so matching against a generated inventory is a plain set
intersection). These are illustrative typological sketches for flavor, not
authoritative phonological descriptions -- real language phonology is far
richer than what our own symbol pool and phonotactic model can represent
(no noun-class morphology; root-and-pattern morphology models word-*shape*
only, not derivational relatedness between words -- see
``generation/root_pattern.py``). ``orthography`` rules are similarly
illustrative -- see ``core/romanization.py``'s module docstring for what
they can and can't express (local adjacency conditions; not stress,
morphology-driven spelling, or word-level algorithmic romanization like
Korean's or Hindi's).

Each profile lives in its own file under ``reference_languages/profiles/``
(one YAML document per language -- adding a language is "add a file," no
code change needed), loaded here into ``ReferenceLanguageProfile`` via the
same ``model_dump()``/``model_validate()`` round-trip
``storage/yaml_backend.py`` already uses for saved languages. A profile's
YAML shape mirrors ``ReferenceLanguageProfile``'s fields directly:

```yaml
name: Dutch
aliases: [nederlands]
consonants: [p, b, t, d, k, f, v, s, z, x, h, m, n, "ŋ", l, r, w, j]
vowels: [i, "ɪ", e, "ɛ", a, "ɑ", "ɔ", o, u, y, "ø", "œ", "ə"]
coda_profile: unrestricted      # "none" | "sonorant" | "unrestricted"
max_onset: 2
max_coda: null                  # optional, defaults null -- only meaningful when coda_profile: unrestricted, e.g. 1
tonal: false
tone_level_count: null          # optional, defaults null -- only meaningful when tonal: true, e.g. 6
vowel_harmony: false            # optional, defaults false
root_and_pattern: false         # optional, defaults false -- see the field's own docstring
coda_devoicing: false           # optional, defaults false -- see the field's own docstring
restricted_final_coda_consonants: []  # optional, defaults empty -- may close a syllable inside a word but not end one
final_geminates: false          # optional, defaults false -- geminates may end a word
coda_devoicing_exempt: []       # optional, defaults empty -- voiced obstruents that keep their voicing finally
orthography_category: ""        # optional, defaults "" -- see the field's own docstring
syllable_boundary_marker: ""    # optional, defaults "" -- e.g. "diaeresis", overrides just this one axis
onset_nucleus_spellings:        # optional, defaults empty -- joint spelling, consumes both letters
  - {first: w, second: a, latin: oi}
nucleus_coda_spellings: []      # optional, defaults empty -- same shape, coda-side mirror
orthography:                    # optional, defaults empty
  - {ipa: a, latin: aa, syllable: [syllable_closed]}    # "kaas"
  - {ipa: a, latin: a, syllable: [syllable_open]}       # "kazen"
  - {ipa: x, latin: ch}                                 # unconditioned ("nacht")
restricted_onset_consonants: []  # optional, defaults empty -- see the field's own docstring
attested_onset_clusters: []      # optional, defaults empty -- e.g. [[s, p], [s, t]]
restricted_coda_consonants: []   # optional, defaults empty -- see the field's own docstring
restricted_onset_nucleus_pairs: []  # optional, defaults empty -- e.g. [[w, u]] (blacklist mode)
attested_onset_nucleus_pairs: []    # optional, defaults empty -- whitelist mode, mutually exclusive with the above
attested_onset_triples: []       # optional, defaults empty -- 3-consonant onsets, e.g. [[s, t, r]]
attested_onset_quads: []         # optional, defaults empty -- 4-consonant onsets
attested_coda_quads: []          # optional, defaults empty -- 4-consonant codas
medial_only_consonants: []       # optional, defaults empty -- neither begin nor end a word
restricted_initial_consonants: []  # optional, defaults empty -- never open a word, may open a later syllable
attested_coda_triples: []        # optional, defaults empty -- 3-consonant codas, e.g. [[l, s, t]]
attested_coda_clusters: []          # optional, defaults empty -- e.g. [[s, t]]
restricted_nucleus_coda_pairs: []   # optional, defaults empty -- e.g. [[i, "ŋ"]] (blacklist mode)
attested_nucleus_coda_pairs: []     # optional, defaults empty -- whitelist mode, mutually exclusive with the above
restricted_coda_onset_pairs: []     # optional, defaults empty -- cross-syllable, blacklist mode
attested_coda_onset_pairs: []       # optional, defaults empty -- cross-syllable, whitelist mode
core_vocabulary_average_syllables: null  # optional, defaults null -- e.g. 1.43, a hand-counted illustrative average
onset_frequency_tiers:              # optional, defaults empty -- in-word frequency by word-type productivity
  very_common: [s, t]
  common: [p, b, d]
  uncommon: [z]
  rare: ["ð"]
nucleus_frequency_tiers: {}         # optional, defaults empty -- same tier shape, for vowels
coda_frequency_tiers: {}            # optional, defaults empty -- same tier shape, for coda consonants
stress_pattern: ""                  # optional, defaults empty -- e.g. "penultimate_or_final_by_coda"
stress_deviation_rate: null         # optional, defaults null -- e.g. 0.15, how often a word deviates from that default
stress_accent_marking: ""           # optional, defaults empty -- e.g. "irregular_only" (real Spanish's á/é/í/ó/ú)
stress_driven_vowel_reduction: false  # optional, defaults false -- true for English/German/Dutch's own real synchronic schwa reduction
border_rules: []                    # optional, defaults empty -- see generation/word_phonology.py and core/phonology.py's BorderRule
  # - {delete_nucleus: "ə", delete_if_previous_closed: true, delete_if_word_final: true}   # Hindi schwa deletion
  # - {substitutions: [{coda: k, onset: m, new_coda: "ŋ"}]}                                 # Korean nasalization (one pair of several)
word_accent_realization: ""         # optional, defaults empty -- "glottalization" | "pitch" | "pitch_and_length", e.g. real Danish stød
word_accent_pattern: ""             # optional, defaults empty -- e.g. "monosyllabic_heavy"
word_accent_deviation_rate: null    # optional, defaults null -- e.g. 0.15
word_accent_length_rate: null       # optional, defaults null -- e.g. 0.5; only meaningful for "pitch_and_length" (real BCMS length is substantially lexical)
word_accent_window: null            # optional, defaults null -- e.g. 3; only meaningful for "positional_pitch_accent" (real Ancient Greek's own trimoric law)
word_accent_marking: ""             # optional, defaults empty -- e.g. "marked", for a language that writes it (none curated do)
word_classes: []                    # optional, defaults empty -- e.g. [{name: "1st declension", pos: noun, suffix: [a], prevalence: 1.0}]
word_class_deviation_rate: null     # optional, defaults null -- e.g. 0.1, real irregular-word rate; only meaningful alongside a multi-member word_classes entry
real_word_order: null               # optional, defaults null -- e.g. "SOV", one of core.grammar.WordOrder's values
real_alignment: null                # optional, defaults null -- "nominative_accusative" | "ergative_absolutive"
real_has_articles: null             # optional, defaults null -- e.g. true
real_has_overt_copula: null         # optional, defaults null -- e.g. false, real zero-copula present tense
real_adjective_after_noun: null     # optional, defaults null -- e.g. true
real_case_count: null               # optional, defaults null -- e.g. 4; 0 means a real, verified lack of case marking
foreign_name_handling: null         # optional, defaults null -- "keep" (names used as written) | "adapt" (re-fitted to the language's own sounds)
```

``orthography`` entries are ``RomanizationRule``s -- see its docstring for
what ``following``/``preceding`` (neighbor tags: exact symbols, or a
computed class -- ``vowel``/``consonant``/``boundary``/``front_vowel``/
``back_vowel``) and ``syllable`` (this symbol's own structural position --
``syllable_open``/``syllable_closed``) mean, and why they're separate.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from conlang_generator.core.grammar import Alignment, WordClass, WordOrder
from conlang_generator.core.lexicon import PartOfSpeech
from conlang_generator.core.phonology import BorderRule
from conlang_generator.core.romanization import JointSpelling, MuteSuffixRule, RomanizationRule
from conlang_generator.core.traits import GRADED_TRAIT_FIELDS, TraitProfile

_PROFILES_DIR = Path(__file__).parent / "profiles"


FREQUENCY_TIER_WEIGHTS: dict[str, float] = {
    "very_common": 2.0, "common": 1.0, "uncommon": 0.5, "rare": 0.15,
}
"""Shared commonness weights for a profile's own ``{onset,nucleus,coda}_
frequency_tiers`` -- centered so ``"common"`` (the tier most symbols in any
position actually fall into) is exactly ``1.0``. Used by
``phonology_gen._resolve_position_multipliers`` (in-word sampling-frequency
bias for a run's own generated phonemes) and ``syllable_splice`` (which real
donor syllable to splice in, and which replacement symbol a deviation picks)
-- one shared scale so "common" means the same thing in both places."""


class ReferenceLanguageProfile(BaseModel, frozen=True):
    name: str
    aliases: tuple[str, ...] = ()
    consonants: tuple[str, ...]
    vowels: tuple[str, ...]
    coda_profile: str  # "none" | "sonorant" | "unrestricted"
    max_onset: int
    max_coda: int | None = None
    """This language's own real max coda size -- 1 (no tautosyllabic coda
    clusters, e.g. real Thai/Vietnamese/Cantonese/Indonesian/Malay) or 2
    (real coda clusters exist, e.g. English "text"). Only meaningful when
    `coda_profile == "unrestricted"` -- `"sonorant"` and `"none"` already
    force `max_coda` to 1/0 unconditionally in `phonology_gen.py`, no
    bias needed there. Biases `generate_phonology`'s own coda-cluster
    roll the exact same shape `max_onset` already biases the onset-
    cluster roll (`0.85`/`0.1` base rate by whether any matched profile
    allows clusters, further pulled by `strictness` via
    `biased_probability`) -- without this, `coda_profile: unrestricted`
    always uses a flat, uncurated 30% roll regardless of whether real
    coda clusters exist in the matched language, which is exactly why
    Thai (and retroactively Vietnamese/Cantonese, an earlier batch's own
    latent gap only surfaced once Thai's own generation was checked)
    could roll a coda cluster like "-np-" that no real Thai syllable
    ever has. `None` (the common case for the many profiles predating
    this field) means not curated -- abstains, same convention as every
    other optional field here."""
    tonal: bool
    tone_level_count: int | None = None
    """Only meaningful when `tonal` is true: this language's own real
    number of distinct tone categories (Mandarin=4, Cantonese=6,
    Vietnamese=6, Tibetan=2). Biases `phonology_gen.generate_phonology`'s
    own choice among `_TONE_LEVEL_SETS` toward whichever entry has this
    many levels, the same reference-bias shape `coda_profile` already
    gets -- without this, a matched language's own real tone count has
    no effect on which tone-level set a generated language actually
    receives, even at full strictness. `None` (the common case) means
    not curated -- abstains, same convention as every other curated
    field here."""
    tone_levels: tuple[str, ...] = ()
    """Only meaningful when ``tonal``: this language's own real tone
    categories, as ``core.phonology.ToneLevel`` values (Mandarin: high,
    rising, dipping, falling). A strict source-language run (strictness
    >= 0.5) uses exactly these instead of a stock ``_TONE_LEVEL_SETS``
    entry. Empty = not curated, abstains."""
    neutral_tone: bool = False
    """Whether the language has a neutral (unstressed, pitch-underspecified)
    tone as a further category beyond ``tone_levels`` -- real Mandarin
    (轻声). Adds ``ToneLevel.NEUTRAL`` to a strict run's tone levels."""
    tone_sandhi: tuple[tuple[str, str, str] | tuple[str, str, str, str], ...] = ()
    """Adjacent-syllable tone rules as ``[before, after, becomes]``
    ``ToneLevel`` values, plus an optional 4th ``target`` (``"before"``
    or ``"after"``, defaulting to ``"before"`` when omitted -- see
    ``core.phonology.ToneSandhiRule``'s own docstring for what it means).
    Mandarin's third-tone sandhi is ``[dipping, dipping, rising]`` (the
    default ``target="before"`` is exactly what it needs); real Bantu
    Meeussen's Rule (Zulu/Xhosa's own profiles) is
    ``[high, high, low, after]``. Attached to a generated language's
    ``ToneSystem.sandhi`` whenever a matched profile carries them and the
    language's tone levels include all three tones."""
    lexical_tone_sandhi: tuple[tuple[str, str, str], ...] = ()
    """Word-specific tone rules as ``[gloss, before, becomes]`` -- a
    *particular* core-vocabulary word's own tone changes before a
    following syllable of a specific tone, unlike ``tone_sandhi`` above
    (which fires for any syllable in that tone context, language-wide).
    Real Mandarin 不 "not" (citation falling) is ``[not, falling, rising]``;
    一 "one" (citation high) needs three: ``[one, falling, rising]``,
    ``[one, high, falling]``, ``[one, rising, falling]``,
    ``[one, dipping, falling]``. See ``core.phonology.LexicalToneSandhiRule``'s
    own docstring for why this needs gloss identity, not just tone
    context. Attached to a generated language's own
    ``ToneSystem.lexical_sandhi`` the same reference-weighted,
    strictness-scaled way ``tone_sandhi`` is, via
    ``generation.phonology_gen.resolve_lexical_tone_sandhi``."""
    tone_shift_to_antepenult: bool = False
    """Real Nguni (Zulu/Xhosa) High-tone shift: a word's own rightmost
    underlying High tone surfaces on its antepenult (3rd-from-last)
    tone-bearing syllable rather than wherever it was originally drawn,
    and every *other* originally-High syllable surfaces Low -- "the
    combination of spreading rules and [a] left deletion rule gives the
    impression of high tone shifting rightwards... all but the last high
    tone are deleted and replaced by low tones" (Downing & Gick 2001,
    among others). A genuinely different *kind* of fact from
    ``tone_sandhi``/``lexical_tone_sandhi`` above -- not an adjacent-
    syllable-conditioned *recoloring* at utterance-speaking time at all,
    but a word-internal *displacement* that's already there in a word's
    own citation form, so it's applied once, directly to a word's own
    freshly-drawn ``tones`` sequence during generation (see
    ``generation.lexicon_gen.shift_high_tone_to_antepenult``), the same
    "any matched profile has this flag" unconditional gate
    ``stress_driven_vowel_reduction`` above already uses (``border_rules``
    just below no longer shares this shape -- its own lottery is nudged by
    strictness, not a flat "any matched profile" gate), not a strictness-
    scaled probabilistic "kept" roll the way a ``tone_sandhi`` *rule* gets.
    A deliberate simplification of a
    genuinely more intricate real system (the literature also documents
    an antepenult-vs-penult conditioning wrinkle and interaction with
    verb tense/aspect morphology this project doesn't model to that
    depth) -- the single most commonly cited surface generalization,
    disclosed as a simplification rather than the full real picture.
    A word with fewer than 3 tone-bearing syllables, or no High tone
    drawn at all, is left unaffected -- there's no antepenult to shift to,
    or nothing to shift."""
    vowel_harmony: bool = False
    root_and_pattern: bool = False
    """Whether this language uses Semitic-style root-and-pattern
    (templatic) derivational morphology -- orthogonal to
    `core.grammar.MorphologicalType` (which measures synthesis: morphemes
    per word, how cleanly they segment), not a value on that same axis.
    Arabic is fusional *and* root-and-pattern simultaneously; this field
    is how `grammar_gen.py` biases toward the latter independently of the
    former. See `generation/root_pattern.py`."""
    coda_devoicing: bool = False
    """Whether this language categorically excludes voiced obstruents
    from coda-final position (real Dutch/German/Russian/Turkish-style
    final-obstruent devoicing as a *static* phonotactic fact, not just
    `sound_change.py`'s diachronic `final_devoicing` rule). Only matters
    when `coda_profile` is `"unrestricted"` -- moot for `"none"`/
    `"sonorant"`, which never allow obstruents in coda position at all.
    See `generation/phonology_gen.py`'s own `generate_phonology()`."""
    coda_devoicing_exempt: tuple[str, ...] = ()
    """Voiced obstruents that keep their voicing word-finally even though
    ``coda_devoicing`` is on (Turkish devoices ``b d g dʒ`` but not
    ``z v ɣ ʒ``: *biz*, *yaz*, *av*). Ignored when ``coda_devoicing`` is off."""
    historical_lenition_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """This lineage's own real *diachronic* tendency toward
    ``sound_change.py``'s ``lenition`` rule (intervocalic voiceless stop ->
    voiced) -- a genuinely different fact from ``coda_devoicing`` above,
    which is *synchronic*. Positive: this lineage's real history leans
    toward lenition firing faster/more (the Western Romance intervocalic
    p/t/k > b/d/g case, `sound_change.py`'s own cited anchor). Negative:
    leans away from it. ``0.0`` (default, the common case): not curated,
    abstains -- same convention as every other optional field here, so
    this needs no changes to profiles that don't set it. Combined
    *additively* with the evolving run's own ``contact_intensity`` trait
    (`sound_change._compute_rates`), never replacing it -- a real lineage
    match nudges the rate, it doesn't override what the prompt already
    says about the evolution period's own circumstances."""
    historical_cluster_simplification_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Same idea as ``historical_lenition_affinity``, for ``sound_change.py``'s
    ``cluster_simplification`` rule (a 2-consonant onset/coda run drops its
    lower-sonority member). Positive: real English's own `/kn-/, /gn-/,
    /wr-/` onset-cluster loss is this field's own cited anchor."""
    historical_final_devoicing_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Same idea, for ``sound_change.py``'s *diachronic* ``final_devoicing``
    rule (unlike the *synchronic* ``coda_devoicing`` above -- a language can
    curate either, both, or neither independently). Positive: real Dutch
    "berg" [bɛrx] (Auslautverhärtung) is this field's own cited anchor."""
    historical_palatalization_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Same idea, for ``sound_change.py``'s ``palatalization`` rule (k/g
    before a front vowel becomes tʃ/dʒ). Positive: the Slavic palatalization
    series (First/Second/Third) is the classic real textbook case."""
    historical_vowel_reduction_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Same idea, for ``sound_change.py``'s ``vowel_reduction`` rule (a
    non-first vowel becomes ə). Positive: real English/Russian/Portuguese
    unstressed-vowel-to-schwa reduction, `sound_change.py`'s own cited
    anchor. Negative: a real lineage documented as resisting vowel
    reduction (e.g. a tonal language, where vowel quality still carries
    real contrastive load alongside tone)."""
    historical_ejective_drift_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Same idea, for ``sound_change.py``'s ``ejective_drift`` rule (a plain
    stop gains ejective release) -- combined additively with the existing
    ``altitude`` trait link (Everett 2013), not a replacement for it.
    Positive: real ejective-bearing lineages (Andean, Caucasian) are this
    field's own cited anchor. Negative: a lineage essentially never
    documented gaining ejectives historically."""
    restricted_final_coda_consonants: tuple[str, ...] = ()
    """Consonants that may close a syllable inside a word but never end one
    (Ancient Greek words end only in ``n r s`` -- ``ks``/``ps`` aside -- yet
    *pt*, *kt*, *mn* are ordinary medially). Word-final only, unlike
    ``restricted_coda_consonants``; applied when the profile's weight times
    the source-language strictness is at least 0.5."""
    final_geminates: bool = False
    """Whether words may end in a geminate (Old Norse/Icelandic *steinn*,
    *hverr*, *fall*). Off, a geminate barred from word-initial position is
    medial-only and cannot end a word either (Italian, Latin, Finnish)."""
    orthography: tuple[RomanizationRule, ...] = ()
    """A handful of that language's own real spelling conventions,
    restricted to symbols this module's own ``consonants``/``vowels``
    cover and to what this project's phonology can represent (no
    diphthongs). Illustrative/approximate, same spirit as the
    phonological fields above -- not a full orthography. Empty for
    languages we haven't curated spelling conventions for yet."""
    orthography_category: str = ""
    """The name of a ``generation.romanization_gen`` ``OrthographyCategory``
    (e.g. ``"germanic-doubling-style"``) this language's own conventions
    lean toward -- a coarse, optional "which family" signal separate from
    (and layered under) the specific per-symbol deviations in
    ``orthography`` above: ``generate_romanization`` probabilistically
    biases the *whole scheme's* category toward this one when this
    profile matches, same spirit as ``orthography`` itself."""
    syllable_boundary_marker: str = ""
    """Overrides just this one axis of whichever category wins for this
    language (a ``core.romanization.SyllableBoundaryMarker`` value, e.g.
    ``"diaeresis"``) -- for a convention specific to this language, not
    shared by its whole ``orthography_category`` family (real French
    tréma -- Noël, naïve -- isn't a trait of every ``"diacritic-style"``
    language; Icelandic/Persian/Portuguese/Quechua/Russian/Spanish/
    Tibetan/Turkish also point at that same category and don't use it).
    Empty (the common case) means no override -- the normal category roll
    decides this axis, same convention as every other curated field."""
    onset_nucleus_spellings: tuple[JointSpelling, ...] = ()
    """Real conventions that jointly spell an onset consonant + the
    nucleus vowel right after it, consuming both letters at once (real
    French ``/w/``+``/a/`` -> "oi" -- see ``core.romanization.JointSpelling``'s
    own docstring for why this needs a different mechanism from
    ``orthography``'s per-symbol conditioning). Empty (the common case)
    means not curated -- abstains, same convention as every other field
    above. Only consulted when ``source_language_strictness`` > 0."""
    nucleus_coda_spellings: tuple[JointSpelling, ...] = ()
    """The coda-side mirror of ``onset_nucleus_spellings`` -- a nucleus
    vowel + the coda consonant right after it spelled jointly. No profile
    currently curates this (see ``JointSpelling``'s own docstring for
    why most nucleus+coda-*looking* conventions turn out not to need
    it), but the mechanism is symmetric and ready for one that does."""
    capitalized_pos: tuple[PartOfSpeech, ...] = ()
    """Part-of-speech categories this language's real orthography always
    capitalizes in citation form (e.g. German's own every-common-noun
    capitalization) -- a hint ``romanization_gen.py``'s grammatical-
    spelling roll leans toward when this profile matches, same spirit as
    ``orthography_category`` above but for ``core.romanization.
    GrammaticalSpelling.capitalized_pos``."""
    mute_suffix_by_pos: tuple[MuteSuffixRule, ...] = ()
    """This language's own real POS-keyed silent-letter spelling
    convention (e.g. French infinitive verbs' silent "-r") -- same
    "hint the roll leans toward when matched" role as
    ``capitalized_pos`` above, for ``core.romanization.
    GrammaticalSpelling.mute_suffix_by_pos``."""
    restricted_onset_consonants: tuple[str, ...] = ()
    """Consonants this language never uses to open a syllable (single or
    as part of a cluster) -- e.g. /ŋ/ in German/English, which is
    coda/medial only. Only consulted when a matched
    ``TraitProfile.source_language_strictness`` > 0 -- see
    ``generation/phonology_gen.py``. Empty means not curated yet for
    this language (most profiles), same "illustrative, not exhaustive"
    spirit as ``orthography``."""
    attested_onset_clusters: tuple[tuple[str, str], ...] = ()
    """A curated, illustrative (not exhaustive) list of this language's
    own real 2-consonant onset clusters, restricted to symbols this
    profile models -- narrows the generic sonority-legal combinatorial
    space (``generation/sonority.py``) down to real attested pairs when
    strictness is active. Empty means no curated list yet -- falls back
    to the generic sonority-only legality check."""
    restricted_coda_consonants: tuple[str, ...] = ()
    """Consonants this language never uses to close a syllable -- the
    coda-side mirror of ``restricted_onset_consonants`` (e.g. English
    /j/,/w/: what looks like a word-final glide in English spelling
    ["cow", "day"] is actually part of a diphthong vowel, not a true
    consonant coda). Verified per-language, not a blanket rule -- French
    genuinely has real word-final /j/ (soleil, travail), so it must NOT
    appear here for French. Only consulted when strictness > 0; empty
    means not curated yet, same spirit as the fields above."""
    restricted_onset_nucleus_pairs: tuple[tuple[str, str], ...] = ()
    """Blacklist mode: ``(last-onset-consonant, nucleus)`` pairs this
    language never combines -- e.g. English ``(w, u)``/``(w, o)``/
    ``(w, "ʊ")``: real "dw-"/"tw-"/"kw-"/"gw-" never precede a rounded
    vowel, keyed on the shared final onset consonant "w" so it covers
    every cluster ending in it, not just one specific cluster. A profile
    populates *at most one* of this and ``attested_onset_nucleus_pairs``,
    never both -- whichever is non-empty determines this language's mode
    (see ``generation/phonology_gen.py``). Empty (the common case) means
    not curated yet -- abstains from the multi-language combination
    entirely, not the same as "verified permissive everywhere". Only
    consulted when ``source_language_strictness`` > 0."""
    attested_onset_nucleus_pairs: tuple[tuple[str, str], ...] = ()
    """Whitelist mode: the ``(last-onset-consonant, nucleus)`` pairs that
    are the *only* ones legal (Mandarin-style small syllabary) -- see
    ``restricted_onset_nucleus_pairs`` above for the mode-inference rule
    and the abstain-when-empty semantics."""
    attested_onset_triples: tuple[tuple[str, str, str], ...] = ()
    """Real 3-consonant onsets (English *str*, *spr*, German *ʃpʁ*) -- legal
    in a strict generation when all three sounds are in the inventory;
    anything not listed stays illegal, so most profiles list none."""
    attested_coda_triples: tuple[tuple[str, str, str], ...] = ()
    """The coda-side mirror of ``attested_onset_triples`` (English *sixths*
    stays out of scope; German *Herbst* /ʁpst/ and Polish clusters are the
    target)."""
    attested_onset_quads: tuple[tuple[str, str, str, str], ...] = ()
    """Real 4-consonant onsets (Russian *fstrʲ-*, Xhosa *mntw-*); see ``attested_onset_triples``."""
    attested_coda_quads: tuple[tuple[str, str, str, str], ...] = ()
    """Real 4-consonant codas (Old Norse *þyrstr*, *heimskr*); see ``attested_onset_triples``."""
    medial_only_consonants: tuple[str, ...] = ()
    """Consonants that neither begin nor end a word but occur inside one
    (Icelandic pre-aspirated ``ʰp ʰt ʰk``: *átta*, *ekki*). Shorthand for listing the
    sound in both ``restricted_initial_consonants`` and
    ``restricted_final_coda_consonants``; like them it only applies when the
    profile's weight times the strictness is at least 0.5, and the sounds stay legal
    onsets, so they belong in ``onset_frequency_tiers``."""
    restricted_initial_consonants: tuple[str, ...] = ()
    """Consonants that never open a *word* but may open a later syllable --
    geminates (Finnish *kanssa*: ``kan.sːa``) and Basque ``ɾ``. Applied when the
    profile's weight times the source-language strictness is at least 0.5.
    Unlike ``restricted_onset_consonants`` (barred from every onset) these stay
    legal onsets, so they belong in ``onset_frequency_tiers``."""
    attested_coda_clusters: tuple[tuple[str, str], ...] = ()
    """A curated, illustrative (not exhaustive) list of this language's
    own real 2-consonant coda clusters, restricted to symbols this
    profile models -- the coda-side mirror of ``attested_onset_clusters``,
    narrowing the generic sonority-legal combinatorial space down to real
    attested pairs when strictness is active. Empty means no curated list
    yet -- falls back to the generic sonority-only legality check. Only
    consulted for the ``"unrestricted"`` ``coda_profile`` branch (a
    ``"none"``/``"sonorant"`` profile never builds coda clusters at all)."""
    restricted_nucleus_coda_pairs: tuple[tuple[str, str], ...] = ()
    """Blacklist mode: ``(nucleus, coda[0])`` pairs this language never
    combines -- e.g. real English /ŋ/ only closes a syllable after a
    lax/checked vowel (sing, sung, hang), never a tense vowel or
    diphthong. The coda-side mirror of ``restricted_onset_nucleus_pairs``;
    same mode-inference/abstain-when-empty rule against
    ``attested_nucleus_coda_pairs``, only consulted when
    ``source_language_strictness`` > 0."""
    attested_nucleus_coda_pairs: tuple[tuple[str, str], ...] = ()
    """Whitelist mode: the ``(nucleus, coda[0])`` pairs that are the only
    ones legal -- see ``restricted_nucleus_coda_pairs`` above for the
    mode-inference rule and the abstain-when-empty semantics."""
    restricted_coda_onset_pairs: tuple[tuple[str, str], ...] = ()
    """Blacklist mode, cross-syllable: ``(previous syllable's final coda
    consonant, next syllable's first onset consonant)`` pairs this
    language never combines at a word-internal syllable boundary. Same
    mode-inference/abstain-when-empty rule against
    ``attested_coda_onset_pairs``; only consulted when
    ``source_language_strictness`` > 0. See
    ``core.phonology.SyllableStructure.is_valid_boundary``."""
    attested_coda_onset_pairs: tuple[tuple[str, str], ...] = ()
    """Whitelist mode, cross-syllable: the ``(prev coda, next onset)``
    pairs that are the only ones legal at a word-internal syllable
    boundary -- see ``restricted_coda_onset_pairs`` above."""
    core_vocabulary_average_syllables: float | None = None
    """A rough, hand-counted average syllable count across this project's
    own core-vocabulary-equivalent word list for this language --
    illustrative, not a rigorous corpus statistic, same honesty standard
    as every other curated field. ``None`` (the common case) means not
    curated -- abstains from the multi-language average entirely, same
    convention as every other field above. Only consulted when
    ``source_language_strictness`` > 0 -- see
    ``generation/lexicon_gen.py``'s ``choose_syllable_count``."""
    onset_frequency_tiers: dict[str, tuple[str, ...]] = {}
    """How often each of this language's own legal onset consonants
    shows up *within* words, once it's in the inventory -- a different
    axis from ``restricted_onset_consonants``/``attested_onset_clusters``
    (which govern whether a symbol/cluster can appear there at all) and
    from ``Consonant.prevalence`` (a single cross-linguistic value used
    for every position alike). Keys are the tier names
    ``"very_common"``/``"common"``/``"uncommon"``/``"rare"``; values are
    the symbols in that tier for this position, judged by **word-type
    productivity** (how many distinct words use this sound here), not
    token/corpus frequency -- those diverge sharply for closed function-
    word classes (real English ``/ð/`` is extremely frequent in running
    text purely via "the/this/that/these/those/then/than/there/they",
    but is one of the *smallest* onset classes by word-type count).
    Covers only symbols actually legal in this position for this
    profile. Empty (the common case) means not curated -- abstains, same
    convention as every other field above. Only consulted when
    ``source_language_strictness`` > 0 -- see
    ``generation/phonology_gen.py``'s ``_resolve_position_multipliers``
    and ``core.phonology.SyllableStructure.onset_symbol_multipliers``."""
    nucleus_frequency_tiers: dict[str, tuple[str, ...]] = {}
    """The nucleus-position mirror of ``onset_frequency_tiers`` -- same
    tier names, same word-type-productivity judgment, covering this
    profile's own vowels."""
    coda_frequency_tiers: dict[str, tuple[str, ...]] = {}
    """The coda-position mirror of ``onset_frequency_tiers``. Frequency
    genuinely differs by position for the same symbol -- e.g. real
    Dutch's ``/x/`` is a rare onset (near loanword-only: chaos, chemie)
    but one of the most productive codas in the language (the
    "-cht"/"-acht" family: nacht, recht, acht) -- which is why this is
    three separate fields rather than one flat per-symbol table."""
    stress_pattern: str = ""
    """How this language predicts a word's stress position from its own
    shape -- ``"final"`` (French: essentially always the last syllable),
    ``"penultimate"`` (a simple, cross-linguistically common default),
    ``"penultimate_or_final_by_coda"`` (real Spanish: penultimate if the
    word ends in a vowel or in ``n``/``s``, final otherwise),
    ``"initial"`` (German/Dutch: usually the root's first syllable), or
    ``"lexical"`` (English, and Italian's own majority-penultimate-but-
    genuinely-lexical pattern) -- consumed by
    ``generation.stress_gen.predict_default_stress``/``assign_stress``.
    Empty (the common case) means not curated -- abstains, same
    convention as every other field above. Only consulted when
    ``source_language_strictness`` > 0."""
    stress_deviation_rate: float | None = None
    """How often a real word's actual stress deviates from this
    language's own predictable default above -- illustrative, not a
    corpus statistic, same honesty standard as every other curated rate
    in this project. ``None`` (the common case) means not curated --
    ``generation.stress_gen.assign_stress`` falls back to a generic
    cross-linguistic baseline rate instead."""
    stress_accent_marking: str = ""
    """Whether/how this language's real orthography writes stress at
    all -- ``""`` (the common case: most languages, including English/
    German/French/Dutch, never write it), ``"irregular_only"`` (real
    Spanish: an accent mark appears only on the vowel of a syllable
    whose stress deviates from this language's own predictable default
    above -- pizza/pero are unmarked because they follow the rule,
    corazón/está are marked because they don't), ``"final_only"`` (real
    Italian: an accent mark appears whenever the *last* syllable is
    stressed -- città/perché -- regardless of whether that's "regular"
    by any other measure). Only consulted when
    ``source_language_strictness`` > 0 -- see
    ``core.romanization.RomanizationScheme.apply()``."""
    stress_driven_vowel_reduction: bool = False
    """Whether unstressed syllables in this language's own words
    genuinely reduce toward schwa *synchronically* -- true for English/
    German/Dutch (real "banana"/"Wasser"/"gegeven"-style reduction is
    already there in the citation form, not just something that develops
    over centuries of drift), false (the common case, including French/
    Spanish/Italian -- real syllable-timed Romance languages that keep
    full vowel quality regardless of stress) for everyone else. Distinct
    from ``sound_change.py``'s own diachronic ``vowel_reduction`` rule
    (which applies a generic drift-over-time tendency to any language
    regardless of this flag) -- this one biases fresh
    ``word_builder.build_word`` output itself, toward "ə" specifically,
    only in a word's own non-stressed syllables, and only when "ə" is
    actually in this run's generated vowel inventory. Only consulted
    when ``source_language_strictness`` > 0."""
    border_rules: tuple[BorderRule, ...] = ()
    """This language's own real, holistic cross-syllable-boundary rules
    (assimilation, inherent-vowel deletion, ...) that a per-symbol
    romanization/adjacency rule can't express -- unlike every other axis
    on this profile, which conditions on at most one immediate neighbor,
    these need to scan a word's own full syllable sequence (e.g. real
    Hindi schwa deletion depends on whether the *preceding* syllable is
    itself closed, not just on this schwa's own immediate neighbor). See
    ``generation/word_phonology.py`` for the engine that executes a rule
    and ``core/phonology.py``'s ``BorderRule`` for the data shape.

    Unlike every other list-type field on this profile, a generated
    language's own ``SyllableStructure.border_rules`` is *not* simply the
    union of its matched source(s)' own entries here: ``generation/
    phonology_gen.py``'s rule lottery treats every curated profile's rules
    (this field, across the *entire* ``REFERENCE_LANGUAGES`` set) as one
    shared candidate pool for every generation, matched or not, nudged
    toward a matched source's own rules by ``source_language_strictness``
    rather than restricted to them outright -- see its own docstring for
    the full mechanism and why (confirmed with the user: not just a
    bias for named sources, real typological color regardless)."""
    word_accent_realization: str = ""
    """Whether/how this language marks the binary word-accent contrast on
    its own stressed syllable -- ``""`` (the common case: most languages,
    including all six perfected profiles, don't have this feature at
    all), ``"glottalization"`` (real Danish stød), or ``"pitch"`` (real
    Swedish/Norwegian pitch accent) -- see
    ``core.phonology.WordAccentCategory``'s own docstring for why these
    are one mechanism, not two. Consumed by
    ``generation.word_accent_gen.resolve_word_accent``; only consulted
    when ``source_language_strictness`` > 0. Empty means not curated --
    abstains, same convention as every other field above (never a
    verified "this language definitely lacks the feature")."""
    word_accent_pattern: str = ""
    """How this language predicts a word's word-accent category from its
    own shape -- ``"monosyllabic_heavy"`` (Danish: accent 1/stød on a
    monosyllable with a long/diphthong nucleus or a sonorant coda),
    ``"underived_monosyllable"`` (Swedish/Norwegian: accent 1 on any
    monosyllable, accent 2 otherwise) -- consumed by
    ``core.romanization.predict_default_word_accent``/
    ``generation.word_accent_gen.assign_word_accent``. Empty (the common
    case) means not curated -- abstains, same convention as
    ``stress_pattern``. Unlike ``stress_pattern``, there's no generic
    fallback for an uncurated language: an empty pattern means this
    language's ``WordAccentSystem`` is never enabled at all (see
    ``generation.phonology_gen``), not "use some default typology"."""
    word_accent_deviation_rate: float | None = None
    """How often a real word's actual word-accent category deviates from
    this language's own predictable default above -- illustrative, not a
    corpus statistic, same honesty standard as ``stress_deviation_rate``.
    ``None`` (the common case) means not curated --
    ``generation.word_accent_gen.assign_word_accent`` falls back to a
    generic cross-linguistic baseline rate instead, same "genuine lexical
    exceptions are real but a minority" role ``stress_deviation_rate``'s
    own fallback plays."""
    word_accent_length_rate: float | None = None
    """Only meaningful for ``word_accent_realization == "pitch_and_length"``
    (real Serbo-Croatian's genuine 4-way tone x length contrast) --
    ``generation.word_accent_gen.assign_word_accent_with_length``'s own
    curated bernoulli rate for whether the accented syllable is long,
    mirroring ``word_accent_deviation_rate``'s exact shape. Modeled as an
    independent rate rather than derived from word shape, since real BCMS
    length on the accented syllable is substantially lexical -- the same
    honest-rate reasoning ``stress_deviation_rate`` already relies on for
    genuinely unpredictable systems. ``None`` (the common case, including
    every binary-realization profile) means not curated --
    ``assign_word_accent_with_length`` falls back to an even 0.5 rate."""
    word_accent_window: int | None = None
    """Only meaningful for ``word_accent_realization ==
    "positional_pitch_accent"`` -- restricts the accent kernel to one of
    the last ``word_accent_window`` syllables (real Ancient Greek's own
    "trimoric law": the kernel can't sit further back than the
    antepenult, so this is curated as ``3``), rather than anywhere in the
    word the way real Japanese's own unrestricted system works. ``None``
    (the common case, including Japanese's own profile) means not
    curated -- ``word_accent_gen.assign_positional_pitch_accent`` falls
    back to its original whole-word candidate range unchanged."""
    word_accent_marking: str = ""
    """Whether/how this language's real orthography writes the word-accent
    contrast itself -- ``""`` (every profile curated so far: real Danish/
    Swedish/Norwegian orthography writes neither stød nor pitch accent),
    or ``"marked"`` (a real or fictional language that does write it --
    the mechanism is ready, no currently curated profile exercises it).
    Same per-profile-override role ``stress_accent_marking`` plays for
    stress; only consulted when ``source_language_strictness`` > 0 -- see
    ``core.romanization.RomanizationScheme.apply()``."""
    word_classes: tuple[WordClass, ...] = ()
    """This language's own real citation-form paradigms (Latin's noun
    declensions, French's verb conjugations, Swahili's noun-class
    prefixes) -- see ``core.grammar.WordClass``'s own docstring. Each
    member's own ``prefix``/``suffix`` must be restricted to symbols this
    profile's own ``consonants``/``vowels`` cover, same restriction
    ``orthography`` already has. Empty (the common case for the many
    profiles not yet curated this way) means not curated --
    ``generation.word_class_gen.generate_word_classes`` falls back to
    inventing classes (or none) for this language's own generated
    inventory instead."""
    word_class_deviation_rate: float | None = None
    """This language's own real citation-form irregularity rate --
    mirrors ``stress_deviation_rate``'s "curated real rate overrides the
    generic illustrative fallback" role, for
    ``core.grammar.GrammarProfile.word_class_deviation_rate``. Only
    meaningful alongside a curated ``word_classes`` with more than one
    member for some POS; ``None`` (the common case) means not curated --
    ``generate_word_classes`` falls back to its own generic rate."""
    real_word_order: WordOrder | None = None
    """This language's own real dominant constituent order (real Latin's
    own famously flexible order is still usually described as
    underlyingly SOV, e.g.) -- biases ``grammar_gen.generate_grammar``'s
    own ``_WORD_ORDER_WEIGHTS`` roll toward this value the same
    "large ceiling weight, dwarfing the rest, scaled by strictness" shape
    already used to bias ``morphological_type`` toward ``FUSIONAL`` for a
    root-and-pattern match. ``None`` (the common case for the many
    profiles not yet curated this way) means not curated -- abstains,
    same convention as every other optional field here."""
    real_alignment: Alignment | None = None
    """This language's own real morphosyntactic alignment -- most real
    languages are nominative-accusative; a smaller, real set (Georgian,
    Basque, many Australian/Mayan languages) is ergative-absolutive, at
    least partially (a language with genuine *split* ergativity -- e.g.
    conditioned by aspect or NP type -- is curated with whichever
    alignment is more pervasive/default for it, an honest simplification,
    not a claim of a clean unconditioned system). ``None`` (the common
    case) means not curated -- abstains, same convention as every other
    field here."""
    real_has_articles: bool | None = None
    """Whether this language has real grammaticalized articles (definite
    and/or indefinite) at all -- e.g. true for English/German/French/
    Arabic, false for Japanese/Mandarin/Russian/Latin/Turkish (none of
    which grammaticalize articles, whatever demonstratives or other
    devices they use instead). ``None`` (the common case) means not
    curated -- abstains, same convention as every other field here."""
    real_has_overt_copula: bool | None = None
    """Whether this language uses an overt linking verb for a real
    predicate-adjective/predicate-nominal sentence in its own default
    (usually present-tense) register -- e.g. true for English/German/
    French/Swahili, false for Russian/Arabic/Turkish's own real zero-
    copula present tense. An honest simplification for a language (like
    Russian) whose real zero-copula pattern is present-tense-only: this
    project's own translator gates the *whole* feature on this one flag
    regardless of tense, not just the present. ``None`` (the common case)
    means not curated -- abstains, same convention as every other field
    here."""
    real_adjective_after_noun: bool | None = None
    """Whether this language's own real unmarked attributive-adjective
    order places the adjective after the noun -- true for French/Arabic/
    Swahili/Thai, false for English/German/Dutch/Russian/Polish/Japanese/
    Mandarin/Turkish/Korean/Georgian. ``None`` (the common case, and
    deliberately including classical Latin here despite its own real
    adjective classes each leaning a real direction -- its genuinely
    free, stylistically-driven order as a whole resists an honest single
    default the way ``real_case_count`` abstains from Finnish's 15 or
    Georgian's contested 7) means not curated -- abstains, same
    convention as every other field here."""
    real_case_count: int | None = None
    """This language's own real number of distinct grammatical cases,
    when it has a real case system simple enough to state as one honest
    number -- ``0`` for a language with no case system at all (English,
    Mandarin, Swahili), a small positive integer for a real, tractable
    system (German 4, Latin 6, Russian 6, Turkish 6). Biases
    ``grammar_gen.generate_grammar``'s own case-count roll toward this
    value via a weighted average, the same shape
    ``phonology_gen._resolve_position_multipliers`` already uses for
    frequency-tier bias. ``None`` means either not curated yet, or --
    same "confident partial coverage, not full accuracy" standard as
    Navajo's 2-of-4 curated classifiers -- a real system genuinely too
    large/contested to honestly reduce to one number (Finnish's 15,
    Georgian's own debated 7-vs-fewer count): abstaining is more honest
    than guessing a number for those."""
    foreign_name_handling: str | None = None
    """How this language treats a foreign proper name: ``"keep"`` (used as
    written -- Dutch, German, English) or ``"adapt"`` (re-fitted to the
    language's own sounds -- Chinese, Japanese, Korean, Thai, Hawaiian).
    Resolved into a generated language's own behavior by
    ``translation.names.resolve_foreign_names`` (an explicit
    ``GenerationSpec.foreign_names`` wins). ``None`` means not curated --
    abstains, same convention as every other optional field here."""

    # -- Typical worldbuilding-trait readings (one per core.traits.
    # GRADED_TRAIT_FIELDS name, prefixed `typical_` rather than `real_`
    # since these are this project's own characterization of a cultural/
    # typological *tendency*, not a hard phonological fact the way
    # `real_word_order` is) -- consumed by `blend_toward_reference`
    # below. `None` means not curated; same "confident partial coverage,
    # not full accuracy" standard as `real_case_count`'s own docstring
    # just above -- most of these 15 x 53 profiles are intentionally
    # left uncurated rather than guessed (ritual_register/taboo_register/
    # spatial_reference in particular have no clean real-world
    # correlate this project is confident enough to assert a number
    # for; tonal_friendliness is deliberately skipped everywhere too,
    # since it would just duplicate this same profile's own existing
    # `tonal: bool` signal).
    typical_isolation: float | None = None
    typical_altitude: float | None = None
    typical_community_scale: float | None = None
    typical_contact_intensity: float | None = None
    typical_social_hierarchy: float | None = None
    typical_orality_literacy: float | None = None
    typical_evidentiality_culture: float | None = None
    typical_spatial_reference: float | None = None
    typical_ritual_register: float | None = None
    typical_aesthetic_harshness: float | None = None
    typical_tonal_friendliness: float | None = None
    typical_taboo_register: float | None = None
    typical_terrain_communication_distance: float | None = None
    typical_phonotactic_restrictiveness: float | None = None
    typical_tone_sandhi: float | None = None
    # Added in a later pass with the 7 new phonology traits themselves
    # (core.traits.GRADED_TRAIT_FIELDS' own last 7) -- required here too,
    # not optional: blend_toward_reference below iterates every name in
    # that constant and does getattr(profile, f"typical_{field}"), so
    # omitting any of these would crash (not just silently abstain) the
    # moment a request names any source_languages at all, for every
    # profile at once, not only ones that would curate them.
    typical_fricative_density: float | None = None
    typical_nasality: float | None = None
    typical_vowel_richness: float | None = None
    typical_consonant_richness: float | None = None
    typical_vowel_length_affinity: float | None = None
    typical_word_length_preference: float | None = None
    typical_vowel_reduction_affinity: float | None = None
    # Added again, same reasoning, for the word-formation pass's own new trait.
    typical_compound_likelihood: float | None = None
    # Added again, same reasoning (real caught crash, not just a hypothetical
    # one): consonant_length_affinity joined core.traits.GRADED_TRAIT_FIELDS
    # as vowel_length_affinity's own consonant-side sibling, and every one of
    # this constant's names needs a matching typical_* field here unconditionally.
    typical_consonant_length_affinity: float | None = None

    def symbols(self) -> frozenset[str]:
        return frozenset(self.consonants) | frozenset(self.vowels)


def _load_profile(path: Path) -> ReferenceLanguageProfile:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return ReferenceLanguageProfile.model_validate(data)


REFERENCE_LANGUAGES: tuple[ReferenceLanguageProfile, ...] = tuple(
    _load_profile(path) for path in sorted(_PROFILES_DIR.glob("*.yaml"))
)

BORDER_RULE_POOL: tuple[tuple[str, BorderRule], ...] = tuple(
    (profile.name, rule) for profile in REFERENCE_LANGUAGES for rule in profile.border_rules
)
"""``generation/phonology_gen.py``'s rule-lottery candidate pool -- every
curated profile's own ``border_rules``, flattened, paired with the
profile name that declared it (so the lottery can nudge toward a matched
source's own entries). Built once at import time; adding a language with
its own real border phenomenon grows this automatically, no other code
change needed -- the same "add a file" promise this module's own docstring
already makes for every other axis."""


def match_profiles(names: tuple[str, ...]) -> tuple[ReferenceLanguageProfile, ...]:
    """Case-insensitive match against name+aliases; unknown names are
    silently ignored (best-effort, same spirit as everything else
    ``source_languages`` touches)."""
    matched = []
    for raw_name in names:
        needle = raw_name.strip().lower()
        for profile in REFERENCE_LANGUAGES:
            if needle == profile.name.lower() or needle in profile.aliases:
                matched.append(profile)
                break
    return tuple(matched)


def match_profiles_weighted(
    names: tuple[str, ...], weights: tuple[float, ...] = ()
) -> tuple[tuple[ReferenceLanguageProfile, float], ...]:
    """Like ``match_profiles``, but pairs each matched profile with its
    own relative weight from ``weights`` (aligned by index to ``names``
    *before* matching, so an unknown/dropped name's own weight drops
    with it rather than silently shifting every later index). ``weights``
    empty, or shorter than ``names``, defaults every missing entry to
    ``1.0`` -- today's unweighted behavior exactly (every matched
    language counted equally). Weights are normalized to sum to ``1.0``
    across the *matched* set only (an unmatched name's own weight is
    simply discarded, not redistributed -- same "unknown names vanish
    without a trace" spirit ``match_profiles`` already has). All-zero or
    otherwise non-positive total weight (a degenerate input, not
    something real callers should produce) falls back to equal weighting
    rather than dividing by zero -- the same "never let a rare edge case
    crash generation" discipline every other illustrative rate in this
    project already follows."""
    matched: list[tuple[ReferenceLanguageProfile, float]] = []
    for i, raw_name in enumerate(names):
        needle = raw_name.strip().lower()
        weight = weights[i] if i < len(weights) else 1.0
        for profile in REFERENCE_LANGUAGES:
            if needle == profile.name.lower() or needle in profile.aliases:
                matched.append((profile, weight))
                break
    if not matched:
        return ()
    total = sum(weight for _, weight in matched)
    if total <= 0.0:
        equal = 1.0 / len(matched)
        return tuple((profile, equal) for profile, _ in matched)
    return tuple((profile, weight / total) for profile, weight in matched)


def resolve_axis_weights(*candidates: tuple[float, ...]) -> tuple[float, ...]:
    """First non-empty tuple in ``candidates`` -- the shared "per-axis
    override, empty means inherit the next-broader scope" fallback chain
    every ``TraitProfile.*_source_language_weights`` field uses (e.g.
    ``resolve_axis_weights(traits.romanization_source_language_weights,
    traits.source_language_weights)``, or a three-deep chain for
    ``phonology_onset_source_language_weights`` ->
    ``phonology_source_language_weights`` -> ``source_language_weights``).
    ``()`` if every candidate is empty -- ``match_profiles_weighted``
    already treats that as "weight every matched language equally."""
    for candidate in candidates:
        if candidate:
            return candidate
    return ()


def resolve_named_weight_overrides(
    source_languages: tuple[str, ...], base_weights: tuple[float, ...], overrides: dict[str, float]
) -> tuple[float, ...]:
    """``overrides`` (name -> weight) layered on top of ``base_weights``:
    a name ``overrides`` doesn't mention keeps its own ``base_weights``
    entry (padded to ``1.0`` past ``base_weights``' own length, the same
    default ``match_profiles_weighted`` itself uses) -- partial per-axis
    reweighting without having to restate every language. Raises
    ``ValueError`` naming any ``overrides`` key not in ``source_languages``:
    an axis override can only reweight an already-named language, never
    introduce a new one (unlike ``--source-language`` itself). The single
    core both the CLI and the web UI's own axis-weight parsing call into,
    each wrapping this same ``ValueError`` in its own error-reporting
    convention."""
    unknown = set(overrides) - set(source_languages)
    if unknown:
        raise ValueError(f"unknown source language name(s): {', '.join(sorted(unknown))}")
    weight_by_name = {
        name: (base_weights[i] if i < len(base_weights) else 1.0) for i, name in enumerate(source_languages)
    }
    weight_by_name.update(overrides)
    return tuple(weight_by_name[name] for name in source_languages)


def blend_toward_reference(
    traits: TraitProfile, weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...], blend_weight: float
) -> TraitProfile:
    """Nudges each of ``traits``' own ``GRADED_TRAIT_FIELDS`` (24, as of
    ``consonant_length_affinity``'s own addition -- this docstring's count
    had already drifted stale once before that, so this one's deliberately
    *not* hardcoded as a fresh number to go stale again) toward
    ``weighted_profiles``' own curated ``typical_<field>`` readings --
    weighted independently of (not instead of) the existing sound/word-
    strictness mechanism, which only ever governs the phonological/
    lexical palette, never these worldbuilding dials. Direct user
    request: generating (or evolving-with-new-contact) a language "like"
    a real one should also be able to pull it toward that language's own
    typical cultural/typological tendencies, not just its sounds.

    For each trait field independently: averages *only* the matched
    profiles that actually curated that specific field (weighted by
    their own ``match_profiles_weighted``-normalized share, re-normalized
    across just the curated subset) -- the same "ignore what hasn't been
    curated, don't let an abstention silently count as a neutral vote"
    pattern ``lexicon_gen._resolve_average_syllables`` already uses for
    ``core_vocabulary_average_syllables``. A field no matched profile has
    curated is left completely untouched, not nudged toward anything.

    The actual nudge is a linear interpolation from the trait's own
    current value toward that reference average, scaled by
    ``blend_weight`` -- ``0.0`` is a true no-op (same "evidence nudges
    toward a target, 0 means no evidence" shape ``trait_bias.
    biased_probability`` already establishes for every other graded
    trait in this project), ``1.0`` snaps fully to the reference average.
    Both endpoints already lie in ``[-1.0, 1.0]``, so the convex
    combination needs no separate clamp.

    Callers apply this *before* any explicit ``trait_overrides`` --
    an explicit override always wins outright over an inferred blend,
    the same precedence every other explicit-vs-inferred channel in
    this project already has (e.g. ``prompt_classifier``'s own reading
    vs. an explicit ``--trait``)."""
    if not weighted_profiles or blend_weight <= 0.0:
        return traits
    updates: dict[str, float] = {}
    for field in GRADED_TRAIT_FIELDS:
        curated_key = f"typical_{field}"
        curated = [
            (getattr(profile, curated_key), weight)
            for profile, weight in weighted_profiles
            if getattr(profile, curated_key) is not None
        ]
        if not curated:
            continue
        total_weight = sum(weight for _, weight in curated)
        if total_weight <= 0.0:
            continue
        reference_average = sum(value * weight for value, weight in curated) / total_weight
        current = getattr(traits, field)
        updates[field] = current + blend_weight * (reference_average - current)
    return traits.model_copy(update=updates) if updates else traits
