"""Seeded phoneme-inventory generation.

One uniform mechanism drives inventory membership: every consonant/vowel in
the candidate pool gets an independent inclusion draw at
``rng.random() < prevalence`` (see ``Consonant.prevalence``/
``Vowel.prevalence``), except symbols with a trait link (ejectives,
the uvular series, harshness-tagged fricatives/affricates/nasal), which use
``biased_probability(prevalence, trait_strength)`` instead -- same helper
used everywhere else trait strength scales a probability. A handful of
real, illustrative typological tendencies ride on top of that:

- an (almost) universal implicational rule: a voiced stop/affricate is only
  drawn once its voiceless counterpart is present -- guaranteed by
  construction, not modeled probabilistically.
- ``traits.altitude`` boosts the odds of the whole ejective series, per
  Everett (2013)'s cross-linguistic correlation between ejectives and
  high-altitude regions.
- ``traits.isolation`` boosts the whole uvular series (rarer places of
  articulation retained by more idiosyncratic/isolated inventories) and,
  modestly, vowel harmony (elaborated morphophonological systems).
- ``traits.aesthetic_harshness`` re-weights harsh- vs. soft-leaning
  fricatives, the affricate pair, and the velar nasal -- a "vibe" knob
  independent of the tendencies above.

Phonotactics (onset/coda cluster legality) are derived from the sonority
sequencing principle (``generation/sonority.py``) rather than hand-listed,
so they generalize automatically as the phoneme pool grows -- no longer
tied to a specific fixed symbol set. Coda typology (none / sonorant-only /
unrestricted) and vowel harmony are picked per generated language.

``spec.force_tonal`` bypasses the matching probability entirely (the
deterministic testing/override channel -- see ``core.spec.
GenerationSpec``). A trait override of ``altitude=1.0``/``isolation=1.0``
reaches the same guaranteed outcome directly (``biased_probability``
hits exactly ``1.0`` at ``strength=1.0``), which is why this module no
longer has its own ``force_high_altitude``/``force_isolated`` fields to
check -- they were pure duplication of that same math.

Not literally exhaustive IPA (diacritics, secondary articulations, and most
non-pulmonic consonants beyond a few illustrative clicks/implosives stay
out of scope). Prevalence values are illustrative approximations informed
by general typological consensus (e.g. Maddieson's cross-linguistic
surveys), not precise statistics.
"""

from __future__ import annotations

import random
from collections import Counter

from conlang_generator.core.phonology import (
    BorderRule,
    Consonant,
    LexicalToneSandhiRule,
    Manner,
    Place,
    PhonemeInventory,
    SyllableStructure,
    TONE_DIACRITICS,
    ToneLevel,
    ToneSandhiRule,
    ToneSystem,
    Vowel,
    VowelBackness,
    VowelHeight,
    WordAccentSystem,
)
from conlang_generator.core.spec import GenerationSpec, SeedExample
from conlang_generator.core.traits import TraitProfile
from conlang_generator.generation import ipa_tokenizer, sonority, word_accent_gen
from conlang_generator.generation.reference_languages import (
    BORDER_RULE_POOL,
    FREQUENCY_TIER_WEIGHTS,
    ReferenceLanguageProfile,
    match_profiles,
    match_profiles_weighted,
    resolve_axis_weights,
)
from conlang_generator.generation.trait_bias import biased_probability

WeightedProfiles = tuple[tuple[ReferenceLanguageProfile, float], ...]

# -- Stops and affricates: voiceless drawn first, voiced only if the
# voiceless counterpart was drawn (the implicational universal). --
_p = Consonant(ipa="p", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, prevalence=0.92)
_b = Consonant(ipa="b", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, prevalence=0.65)
_t = Consonant(ipa="t", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, prevalence=0.92)
_d = Consonant(ipa="d", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=0.65)
_k = Consonant(ipa="k", place=Place.VELAR, manner=Manner.STOP, voiced=False, prevalence=0.90)
_g = Consonant(ipa="g", place=Place.VELAR, manner=Manner.STOP, voiced=True, prevalence=0.55)
_tt = Consonant(ipa="ʈ", place=Place.RETROFLEX, manner=Manner.STOP, voiced=False, prevalence=0.12)
_dd = Consonant(ipa="ɖ", place=Place.RETROFLEX, manner=Manner.STOP, voiced=True, prevalence=0.08)
_c = Consonant(ipa="c", place=Place.PALATAL, manner=Manner.STOP, voiced=False, prevalence=0.15)
_ff = Consonant(ipa="ɟ", place=Place.PALATAL, manner=Manner.STOP, voiced=True, prevalence=0.10)
_tsh = Consonant(ipa="tʃ", place=Place.POSTALVEOLAR, manner=Manner.AFFRICATE, voiced=False, prevalence=0.40)
_dzh = Consonant(ipa="dʒ", place=Place.POSTALVEOLAR, manner=Manner.AFFRICATE, voiced=True, prevalence=0.28)
# Real Hungarian/Polish "c"/"dz" -- a plain alveolar affricate, common
# enough cross-linguistically (also German/Italian "z", Japanese "tsu")
# to sit in the unconditional pairs list alongside tʃ/dʒ rather than a
# gated group, the same "ordinary enough to always be in the draw pool"
# status every other member here already has.
_ts = Consonant(ipa="ts", place=Place.ALVEOLAR, manner=Manner.AFFRICATE, voiced=False, prevalence=0.30)
_dz = Consonant(ipa="dz", place=Place.ALVEOLAR, manner=Manner.AFFRICATE, voiced=True, prevalence=0.18)

_STOP_AND_AFFRICATE_PAIRS: tuple[tuple[Consonant, Consonant], ...] = (
    (_p, _b), (_t, _d), (_k, _g), (_tt, _dd), (_c, _ff), (_tsh, _dzh), (_ts, _dz),
)

_GLOTTAL_STOP = Consonant(ipa="ʔ", place=Place.GLOTTAL, manner=Manner.STOP, voiced=False, prevalence=0.60)

_EJECTIVES = (
    Consonant(ipa="pʼ", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, ejective=True, prevalence=0.40),
    Consonant(ipa="tʼ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, ejective=True, prevalence=0.40),
    Consonant(ipa="kʼ", place=Place.VELAR, manner=Manner.STOP, voiced=False, ejective=True, prevalence=0.40),
)
_EJECTIVE_GROUP_BASE_RATE = 0.08

_UVULAR_GROUP = (
    Consonant(ipa="q", place=Place.UVULAR, manner=Manner.STOP, voiced=False, prevalence=0.15),
    Consonant(ipa="ɢ", place=Place.UVULAR, manner=Manner.STOP, voiced=True, prevalence=0.08),
    Consonant(ipa="χ", place=Place.UVULAR, manner=Manner.FRICATIVE, voiced=False, prevalence=0.14),
    Consonant(ipa="ʁ", place=Place.UVULAR, manner=Manner.FRICATIVE, voiced=True, prevalence=0.10),
)
_UVULAR_GROUP_BASE_RATE = 0.12

# Aspiration (Hindi, Thai, Ancient Greek, Korean's three-way stop contrast)
# and pharyngealization/"emphatics" (Arabic's ط ص ض ظ) -- secondary
# articulations, no existing graded trait obviously links to either, so
# (like the exotic click/implosive pool) these are pure base-rate +
# reference-bias groups.
_ASPIRATED_GROUP = (
    Consonant(ipa="pʰ", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.35),
    Consonant(ipa="tʰ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.35),
    Consonant(ipa="kʰ", place=Place.VELAR, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.35),
    # Real Cantonese's own aspirated affricate (真 zan1 vs. 陳 can4 -- a
    # genuine ts/tsʰ contrast, the same real aspiration feature this
    # group already models for stops, just on the one affricate this
    # pool already has a plain counterpart for).
    Consonant(ipa="tsʰ", place=Place.ALVEOLAR, manner=Manner.AFFRICATE, voiced=False, aspirated=True, prevalence=0.15),
    # Real Thai's own tɕ/tɕʰ contrast -- the same shape as tsʰ just above,
    # on the palatal affricate ("tɕ") this pool already has a plain
    # counterpart for (Polish/Serbo-Croatian's own real ć). RTGS spells
    # both tɕ and tɕʰ identically as "ch" -- a real, citable romanization
    # ambiguity curated directly in thai.yaml's own orthography rules,
    # not papered over here.
    Consonant(ipa="tɕʰ", place=Place.PALATAL, manner=Manner.AFFRICATE, voiced=False, aspirated=True, prevalence=0.15),
    # Real Navajo's own 3-way plain/aspirated/ejective series extends to
    # its postalveolar and lateral affricates too (not just the alveolar
    # tsʰ above) -- completing the real symmetry alongside the ejective
    # tʃʼ/tɬʼ members already in `_EXOTIC_POOL`.
    Consonant(ipa="tʃʰ", place=Place.POSTALVEOLAR, manner=Manner.AFFRICATE, voiced=False, aspirated=True, prevalence=0.12),
    Consonant(ipa="tɬʰ", place=Place.ALVEOLAR, manner=Manner.LATERAL_AFFRICATE, voiced=False, aspirated=True, prevalence=0.08),
    # Real Sanskrit's own 4-way stop series (voiceless / voiceless-
    # aspirated / voiced / voiced-breathy) extends to its retroflex place
    # too, alongside labial/dental/velar/palatal -- the aspirated member
    # completing the ʈ/ɖ pair `_STOP_AND_AFFRICATE_PAIRS` already has.
    Consonant(ipa="ʈʰ", place=Place.RETROFLEX, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.06),
)
_ASPIRATED_GROUP_BASE_RATE = 0.10

_PHARYNGEALIZED_GROUP = (
    Consonant(ipa="tˤ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, pharyngealized=True, prevalence=0.10),
    Consonant(ipa="dˤ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, pharyngealized=True, prevalence=0.08),
    Consonant(ipa="sˤ", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=False, pharyngealized=True, prevalence=0.08),
    Consonant(ipa="ðˤ", place=Place.DENTAL, manner=Manner.FRICATIVE, voiced=True, pharyngealized=True, prevalence=0.05),
)
_PHARYNGEALIZED_GROUP_BASE_RATE = 0.06

# Phonemic consonant length (Italian "sono"/"sonno", Finnish "kukka"/"kuka",
# Japanese sokuon) and palatalization (Russian тʲ/дʲ/etc., spelled with a
# trailing letter -- ь/ъ in Cyrillic, an apostrophe or "y" in Latin
# transliteration) -- same "no existing graded trait obviously links to
# either" reasoning as aspiration/pharyngealization above, so both are
# pure base-rate + reference-bias groups too. Long consonants reuse the
# same "ː" length-mark character `_VOWEL_EXTRAS` already uses for long
# vowels, each paired with a high-prevalence plain counterpart already in
# this pool (k/t/n/s/l/p) so `romanization_gen.py`'s pairing usually
# resolves -- see its own module for that side.
_GEMINATE_GROUP = (
    Consonant(ipa="kː", place=Place.VELAR, manner=Manner.STOP, voiced=False, long=True, prevalence=0.12),
    Consonant(ipa="tː", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, long=True, prevalence=0.12),
    Consonant(ipa="pː", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, long=True, prevalence=0.10),
    Consonant(ipa="sː", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=False, long=True, prevalence=0.10),
    Consonant(ipa="nː", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, long=True, prevalence=0.10),
    Consonant(ipa="lː", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, long=True, prevalence=0.08),
)
_GEMINATE_GROUP_BASE_RATE = 0.10

_PALATALIZED_GROUP = (
    Consonant(ipa="tʲ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, palatalized=True, prevalence=0.10),
    Consonant(ipa="dʲ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, palatalized=True, prevalence=0.08),
    Consonant(ipa="nʲ", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, palatalized=True, prevalence=0.08),
    Consonant(ipa="lʲ", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, palatalized=True, prevalence=0.08),
    # Real Russian contrasts palatalized/plain across nearly its whole
    # consonant inventory, not just the four coronals above -- these
    # extend the same shared group (more members, same mechanism) rather
    # than adding Russian-specific selection code, so any future language
    # with a comparably pervasive palatalization system benefits too.
    Consonant(ipa="pʲ", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, palatalized=True, prevalence=0.06),
    Consonant(ipa="bʲ", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, palatalized=True, prevalence=0.06),
    Consonant(ipa="mʲ", place=Place.BILABIAL, manner=Manner.NASAL, voiced=True, palatalized=True, prevalence=0.06),
    Consonant(ipa="fʲ", place=Place.LABIODENTAL, manner=Manner.FRICATIVE, voiced=False, palatalized=True, prevalence=0.04),
    Consonant(ipa="vʲ", place=Place.LABIODENTAL, manner=Manner.FRICATIVE, voiced=True, palatalized=True, prevalence=0.05),
    Consonant(ipa="sʲ", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=False, palatalized=True, prevalence=0.06),
    Consonant(ipa="zʲ", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=True, palatalized=True, prevalence=0.04),
    Consonant(ipa="kʲ", place=Place.VELAR, manner=Manner.STOP, voiced=False, palatalized=True, prevalence=0.06),
    Consonant(ipa="xʲ", place=Place.VELAR, manner=Manner.FRICATIVE, voiced=False, palatalized=True, prevalence=0.03),
    Consonant(ipa="rʲ", place=Place.ALVEOLAR, manner=Manner.TRILL, voiced=True, palatalized=True, prevalence=0.05),
    # Completes the velar palatalized pair started by kʲ/xʲ above -- real
    # Russian /gʲ/ (позиционный мягкий г, e.g. "ноги" [ˈnogʲɪ]) is the same
    # kind of before-front-vowel/loan palatalization those two already
    # model, just on the voiced stop.
    Consonant(ipa="gʲ", place=Place.VELAR, manner=Manner.STOP, voiced=True, palatalized=True, prevalence=0.04),
)
_PALATALIZED_GROUP_BASE_RATE = 0.08

# Alveolo-palatal affricates (real Polish "ć"/"dź", Mandarin "j"/"q"-ish,
# Japanese's own affricate before /i/) -- typologically rarer than the
# plain alveolar `ts`/`dz` pair above (concentrated in a handful of
# language families rather than broadly common), so this stays a gated
# group, the same "marked enough to need its own base rate" status
# aspiration/pharyngealization/palatalization already have, rather than
# joining the unconditional pairs list.
_ALVEOLO_PALATAL_GROUP = (
    Consonant(ipa="tɕ", place=Place.PALATAL, manner=Manner.AFFRICATE, voiced=False, prevalence=0.10),
    Consonant(ipa="dʑ", place=Place.PALATAL, manner=Manner.AFFRICATE, voiced=True, prevalence=0.07),
)
_ALVEOLO_PALATAL_GROUP_BASE_RATE = 0.08

# Murmured/breathy voice (Hindi/Bengali's 4th stop series alongside plain
# voiceless/voiceless-aspirated/plain-voiced) -- same "no obvious trait
# correlate" reasoning as the groups above.
_BREATHY_GROUP = (
    Consonant(ipa="bʱ", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, breathy=True, prevalence=0.30),
    Consonant(ipa="dʱ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, breathy=True, prevalence=0.30),
    Consonant(ipa="gʱ", place=Place.VELAR, manner=Manner.STOP, voiced=True, breathy=True, prevalence=0.30),
    # Real Sanskrit's own 5-way-per-place stop/affricate series (voiceless
    # / voiceless-aspirated / voiced / voiced-breathy) completes its
    # palatal member here -- bʱ/dʱ/gʱ above already cover labial/dental/
    # velar, and this pool already has plain/aspirated tʃ/tʃʰ for the
    # voiceless side.
    Consonant(ipa="dʒʱ", place=Place.POSTALVEOLAR, manner=Manner.AFFRICATE, voiced=True, breathy=True, prevalence=0.30),
    # The breathy retroflex member completing ʈ/ʈʰ/ɖ/ɖʱ's own real
    # 4-way series (see `_ASPIRATED_GROUP`'s own ʈʰ addition above).
    Consonant(ipa="ɖʱ", place=Place.RETROFLEX, manner=Manner.STOP, voiced=True, breathy=True, prevalence=0.20),
)
_BREATHY_GROUP_BASE_RATE = 0.12

# Pre-aspiration (Icelandic-style /ʰp ʰt ʰk/) -- a genuinely different
# typological choice from post-aspiration (`_ASPIRATED_GROUP` above), not
# a variant of it, so it's gated independently: a language can roll
# post-aspiration, pre-aspiration, both, or neither. Reuses `aspirated`
# rather than a new direction flag -- the only existing consumer of that
# flag (kinship-reduplication's marked-sound exclusion) treats it as
# "has an aspiration-related mark," direction-agnostically, and nothing
# else reads it.
_PRE_ASPIRATED_GROUP = (
    Consonant(ipa="ʰp", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.30),
    Consonant(ipa="ʰt", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.30),
    Consonant(ipa="ʰk", place=Place.VELAR, manner=Manner.STOP, voiced=False, aspirated=True, prevalence=0.30),
)
_PRE_ASPIRATED_GROUP_BASE_RATE = 0.08  # rarer cross-linguistically than post-aspiration

# Reference-only consonants: symbols real source languages need for their
# actual words (see ``reference_languages/lexicons``) that no random draw
# below ever picks -- they enter an inventory only when a seed/real word
# forces them in (``_force_include``), and are never used as padding by
# ``_ensure_floor``. Keeping them out of the draw loops (no ``rng`` call per
# symbol) leaves every existing seeded generation byte-identical. The
# prevalence still weights them once present (invented words in a language
# that carries them use them sparingly).
_REFERENCE_ONLY_CONSONANTS = (
    # Bilabial fricatives: Spanish/Korean-adjacent [β], Japanese [ɸ].
    Consonant(ipa="β", place=Place.BILABIAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.08),
    Consonant(ipa="ɸ", place=Place.BILABIAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.08),
    # Alveolo-palatal fricatives (Polish ś/ź, Russian щ, Mandarin x, Japanese sh) --
    # the fricative members alongside tɕ/dʑ in ``_ALVEOLO_PALATAL_GROUP``.
    Consonant(ipa="ɕ", place=Place.PALATAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.08),
    Consonant(ipa="ʑ", place=Place.PALATAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.05),
    Consonant(ipa="ɦ", place=Place.GLOTTAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.06),
    Consonant(ipa="ʋ", place=Place.LABIODENTAL, manner=Manner.APPROXIMANT, voiced=True, prevalence=0.08),
    Consonant(ipa="ɥ", place=Place.PALATAL, manner=Manner.APPROXIMANT, voiced=True, prevalence=0.04),
    # Velar approximant -- a real, if narrow, allophone/phoneme in several
    # already-curated languages' own broader sound systems (weakened
    # intervocalic Spanish/Danish /g/, a documented realization of
    # Japanese が-row /g/, marginal Korean), not tied to any one profile's
    # own flagship sound the way most of this pool's members are.
    Consonant(ipa="ɰ", place=Place.VELAR, manner=Manner.APPROXIMANT, voiced=True, prevalence=0.04),
    Consonant(ipa="ɴ", place=Place.UVULAR, manner=Manner.NASAL, voiced=True, prevalence=0.04),
    # Labiodental nasal -- cross-linguistically common as a positional
    # allophone of /m/ before /f/ or /v/ (real English "comfort", Spanish
    # "enfermo"), and genuinely phonemic in a smaller set of languages
    # (Teke and other Bantu languages of Central Africa) this project
    # doesn't currently curate a profile for.
    Consonant(ipa="ɱ", place=Place.LABIODENTAL, manner=Manner.NASAL, voiced=True, prevalence=0.04),
    # Retroflex series completion: the lateral (Tamil/Malayalam ḷ), the tap
    # (Hindi/Bengali ṛ), its breathy counterpart, and the retroflex
    # affricates (Mandarin zh/ch) that sit beside ʈ/ɖ/ʂ/ʐ/ɳ/ɻ above.
    Consonant(ipa="ɭ", place=Place.RETROFLEX, manner=Manner.LATERAL_APPROXIMANT, voiced=True, prevalence=0.06),
    Consonant(ipa="ɽ", place=Place.RETROFLEX, manner=Manner.TAP, voiced=True, prevalence=0.06),
    Consonant(ipa="ɽʱ", place=Place.RETROFLEX, manner=Manner.TAP, voiced=True, breathy=True, prevalence=0.03),
    Consonant(ipa="ʈʂ", place=Place.RETROFLEX, manner=Manner.AFFRICATE, voiced=False, prevalence=0.08),
    Consonant(ipa="ʈʂʰ", place=Place.RETROFLEX, manner=Manner.AFFRICATE, voiced=False, aspirated=True, prevalence=0.06),
    Consonant(ipa="ɖʐ", place=Place.RETROFLEX, manner=Manner.AFFRICATE, voiced=True, prevalence=0.04),
    # Pharyngealized (emphatic) counterparts beyond ``_PHARYNGEALIZED_GROUP``:
    # Egyptian/Levantine emphatic z, and the emphatic l of "Allah".
    Consonant(ipa="zˤ", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=True, pharyngealized=True, prevalence=0.03),
    Consonant(ipa="lˤ", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, pharyngealized=True, prevalence=0.03),
    # Velarized ("dark") l -- real Russian's plain, non-palatalized л is
    # phonetically velarized, not a bare alveolar lateral, and contrasts
    # with the already-modeled palatalized "lʲ" (ль) the same way every
    # other Russian hard/soft pair does. No ``velarized`` field exists on
    # ``Consonant`` (this is the only symbol that would need it so far),
    # so this is modeled the same way affricates/clicks are: its own
    # atomic symbol rather than a plain "l" plus a feature flag.
    Consonant(ipa="ɫ", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, prevalence=0.10),
    # Long alveolo-palatal fricative -- real Russian щ is always both
    # palatal-ish *and* long, with no plain short counterpart (unlike the
    # rest of the language's hard/soft pairs); stored as its own atomic
    # symbol on top of the plain "ɕ" above, the same "long" flag the
    # geminate-consonant group already uses.
    Consonant(ipa="ɕː", place=Place.PALATAL, manner=Manner.FRICATIVE, voiced=False, long=True, prevalence=0.05),
)

_m = Consonant(ipa="m", place=Place.BILABIAL, manner=Manner.NASAL, voiced=True, prevalence=0.95)
_n = Consonant(ipa="n", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, prevalence=0.95)
_ng = Consonant(ipa="ŋ", place=Place.VELAR, manner=Manner.NASAL, voiced=True, prevalence=0.55)
_NASAL_POOL = (
    _m, _n, _ng,
    Consonant(ipa="ɳ", place=Place.RETROFLEX, manner=Manner.NASAL, voiced=True, prevalence=0.08),
    Consonant(ipa="ɲ", place=Place.PALATAL, manner=Manner.NASAL, voiced=True, prevalence=0.15),
)

_FRICATIVE_POOL = (
    Consonant(ipa="s", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=False, prevalence=0.80),
    Consonant(ipa="ʃ", place=Place.POSTALVEOLAR, manner=Manner.FRICATIVE, voiced=False, prevalence=0.35),
    Consonant(ipa="x", place=Place.VELAR, manner=Manner.FRICATIVE, voiced=False, prevalence=0.30),
    Consonant(ipa="ɣ", place=Place.VELAR, manner=Manner.FRICATIVE, voiced=True, prevalence=0.18),
    Consonant(ipa="ʒ", place=Place.POSTALVEOLAR, manner=Manner.FRICATIVE, voiced=True, prevalence=0.20),
    Consonant(ipa="ʂ", place=Place.RETROFLEX, manner=Manner.FRICATIVE, voiced=False, prevalence=0.10),
    Consonant(ipa="ʐ", place=Place.RETROFLEX, manner=Manner.FRICATIVE, voiced=True, prevalence=0.06),
    Consonant(ipa="ɬ", place=Place.ALVEOLAR, manner=Manner.LATERAL_FRICATIVE, voiced=False, prevalence=0.08),
    Consonant(ipa="ħ", place=Place.PHARYNGEAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.05),
    Consonant(ipa="ʕ", place=Place.PHARYNGEAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.05),
    Consonant(ipa="f", place=Place.LABIODENTAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.45),
    Consonant(ipa="h", place=Place.GLOTTAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.55),
    Consonant(ipa="z", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=True, prevalence=0.28),
    Consonant(ipa="v", place=Place.LABIODENTAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.22),
    Consonant(ipa="θ", place=Place.DENTAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.10),
    Consonant(ipa="ð", place=Place.DENTAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.10),
    Consonant(ipa="ç", place=Place.PALATAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.08),
    Consonant(ipa="ʝ", place=Place.PALATAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.06),
)
# "Vibe" tagging for aesthetic_harshness -- illustrative sound symbolism, not
# a linguistic universal.
_HARSH_LEANING_FRICATIVES = {"ʃ", "x", "ɣ", "s", "ʒ", "ʂ", "ʐ", "ħ", "ʕ", "ɬ"}
_SOFT_LEANING_FRICATIVES = {"f", "h", "z", "v", "θ", "ð", "ç", "ʝ"}

_APPROXIMANT_POOL = (
    Consonant(ipa="l", place=Place.ALVEOLAR, manner=Manner.LATERAL_APPROXIMANT, voiced=True, prevalence=0.75),
    Consonant(ipa="ɾ", place=Place.ALVEOLAR, manner=Manner.TAP, voiced=True, prevalence=0.50),
    Consonant(ipa="r", place=Place.ALVEOLAR, manner=Manner.TRILL, voiced=True, prevalence=0.35),
    Consonant(ipa="j", place=Place.PALATAL, manner=Manner.APPROXIMANT, voiced=True, prevalence=0.72),
    Consonant(ipa="w", place=Place.BILABIAL, manner=Manner.APPROXIMANT, voiced=True, prevalence=0.70),
    # Real Tamil /ɻ/ (ழ) -- a retroflex approximant genuinely distinct from
    # both the tap /ɾ/ (ர) and trill /r/ (ற) already above, and common
    # enough to be in the language's own name (தமிழ் "tamiḻ" /t̪amiɻ/).
    # Low prevalence since it's typologically rare cross-linguistically
    # (a handful of language families), matching this pool's own "rare
    # but real" rate for other typologically marked segments (e.g. ʐ).
    Consonant(ipa="ɻ", place=Place.RETROFLEX, manner=Manner.APPROXIMANT, voiced=True, prevalence=0.06),
    # Real palatal lateral approximant (Spanish/Basque "ll", Italian
    # "gli", Portuguese "lh", Catalan "ll") -- common enough
    # cross-linguistically to sit in the unconditional pool rather than
    # a gated group, the same "ordinary enough" status /ɻ/ just above
    # already has. Previously unmodeled -- Italian's own already-curated
    # profile approximates it with "lʲ" (palatalized l) for lack of this
    # symbol; that approximation stays as-is, out of scope for this batch.
    Consonant(ipa="ʎ", place=Place.PALATAL, manner=Manner.LATERAL_APPROXIMANT, voiced=True, prevalence=0.10),
)

# Very low-prevalence "exotic" extras -- non-pulmonic consonants, areally
# concentrated (clicks: Khoisan and neighbors; implosives: parts of Africa
# and Southeast Asia) rather than broadly common, but worth having for
# isolated/fantasy-flavored prompts.
_EXOTIC_POOL = (
    Consonant(ipa="ǀ", place=Place.DENTAL, manner=Manner.STOP, voiced=False, click=True, prevalence=0.015),
    Consonant(ipa="ǃ", place=Place.POSTALVEOLAR, manner=Manner.STOP, voiced=False, click=True, prevalence=0.015),
    Consonant(ipa="ǂ", place=Place.PALATAL, manner=Manner.STOP, voiced=False, click=True, prevalence=0.01),
    Consonant(ipa="ǁ", place=Place.ALVEOLAR, manner=Manner.LATERAL_FRICATIVE, voiced=False, click=True, prevalence=0.01),
    # The bilabial click -- the rarest of the real 5 click places
    # (attested in only a handful of languages, e.g. the Taa/!Xóõ
    # cluster), completing the series alongside the 4 already above.
    # Given its own bare accompaniment series (aspirated/breathy/
    # nasalized), the same 3-member baseline the dental/postalveolar/
    # lateral places below already get, rather than leaving it a
    # second-class single bare entry.
    Consonant(ipa="ʘ", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, click=True, prevalence=0.008),
    # Real Zulu's own click-accompaniment series, alongside the 3 bare
    # clicks above (dental ǀ, postalveolar ǃ, lateral ǁ -- the same 3
    # places, spelled c/q/x, that Xhosa's own profile already uses; the
    # palatoalveolar ǂ has no standard Nguni letter and stays unused by
    # either). Real Doke-style descriptions give up to 5 accompaniments
    # per place; this pool models the 4 best-established ones --
    # aspirated, voiced/breathy ("depressor"), and nasalized -- as their
    # own atomic multi-character symbols, the same pattern pʰ/tʰ/kʰ's own
    # _ASPIRATED_GROUP already uses for secondary articulation.
    Consonant(ipa="ǀʰ", place=Place.DENTAL, manner=Manner.STOP, voiced=False, aspirated=True, click=True, prevalence=0.008),
    Consonant(ipa="ǃʰ", place=Place.POSTALVEOLAR, manner=Manner.STOP, voiced=False, aspirated=True, click=True, prevalence=0.008),
    Consonant(ipa="ǁʰ", place=Place.ALVEOLAR, manner=Manner.LATERAL_FRICATIVE, voiced=False, aspirated=True, click=True, prevalence=0.006),
    Consonant(ipa="ʘʰ", place=Place.BILABIAL, manner=Manner.STOP, voiced=False, aspirated=True, click=True, prevalence=0.005),
    # Voiced/breathy "depressor" clicks -- real Zulu's own historically
    # breathy-voiced click series, which lowers the tone of a following
    # vowel (see zulu.yaml's own comment; not modeled mechanically, no
    # onset-conditioned tone logic exists in this project). `breathy`
    # here is the exact same trait Hindi's own bʱ/dʱ/gʱ murmured series
    # already uses -- both are phonetically breathy voice.
    Consonant(ipa="gǀ", place=Place.DENTAL, manner=Manner.STOP, voiced=True, breathy=True, click=True, prevalence=0.008),
    Consonant(ipa="gǃ", place=Place.POSTALVEOLAR, manner=Manner.STOP, voiced=True, breathy=True, click=True, prevalence=0.008),
    Consonant(ipa="gǁ", place=Place.ALVEOLAR, manner=Manner.LATERAL_FRICATIVE, voiced=True, breathy=True, click=True, prevalence=0.006),
    Consonant(ipa="gʘ", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, breathy=True, click=True, prevalence=0.005),
    # Nasalized clicks -- phonetically pattern with nasals (voiced,
    # sonorant-like), unlike the plain/aspirated/breathy series above,
    # which all stay STOP/LATERAL_FRICATIVE like their bare counterparts.
    Consonant(ipa="ŋǀ", place=Place.DENTAL, manner=Manner.NASAL, voiced=True, click=True, prevalence=0.008),
    Consonant(ipa="ŋǃ", place=Place.POSTALVEOLAR, manner=Manner.NASAL, voiced=True, click=True, prevalence=0.008),
    Consonant(ipa="ŋǁ", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, click=True, prevalence=0.006),
    Consonant(ipa="ŋʘ", place=Place.BILABIAL, manner=Manner.NASAL, voiced=True, click=True, prevalence=0.005),
    # Real Nama (Khoekhoegowab)'s own primary click inventory -- the 4th
    # click place (ǂ, already declared bare above but left unused by
    # Zulu/Xhosa) plus a genuinely different accompaniment set from
    # Zulu's own Nguni-internal innovations: aspirated and glottalized
    # ("ejective", the closest existing trait) each independently stack
    # onto the nasal series too, giving real nasalized-aspirated and
    # nasalized-glottalized clicks no Bantu click language has. Nama does
    # NOT get Zulu's own voiced/breathy "depressor" series -- that's a
    # real Nguni-specific innovation from Bantu tone depression, absent
    # from primary Khoisan languages (see nama.yaml).
    Consonant(ipa="ǂʰ", place=Place.PALATAL, manner=Manner.STOP, voiced=False, aspirated=True, click=True, prevalence=0.006),
    Consonant(ipa="ŋǂ", place=Place.PALATAL, manner=Manner.NASAL, voiced=True, click=True, prevalence=0.006),
    Consonant(ipa="ŋǀʰ", place=Place.DENTAL, manner=Manner.NASAL, voiced=True, aspirated=True, click=True, prevalence=0.005),
    Consonant(ipa="ŋǃʰ", place=Place.POSTALVEOLAR, manner=Manner.NASAL, voiced=True, aspirated=True, click=True, prevalence=0.005),
    Consonant(ipa="ŋǁʰ", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, aspirated=True, click=True, prevalence=0.004),
    Consonant(ipa="ŋǂʰ", place=Place.PALATAL, manner=Manner.NASAL, voiced=True, aspirated=True, click=True, prevalence=0.004),
    Consonant(ipa="ŋǀʼ", place=Place.DENTAL, manner=Manner.NASAL, voiced=True, ejective=True, click=True, prevalence=0.005),
    Consonant(ipa="ŋǃʼ", place=Place.POSTALVEOLAR, manner=Manner.NASAL, voiced=True, ejective=True, click=True, prevalence=0.005),
    Consonant(ipa="ŋǁʼ", place=Place.ALVEOLAR, manner=Manner.NASAL, voiced=True, ejective=True, click=True, prevalence=0.004),
    Consonant(ipa="ŋǂʼ", place=Place.PALATAL, manner=Manner.NASAL, voiced=True, ejective=True, click=True, prevalence=0.004),
    Consonant(ipa="ɓ", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, prevalence=0.08),
    Consonant(ipa="ɗ", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=0.08),
    Consonant(ipa="ʄ", place=Place.PALATAL, manner=Manner.STOP, voiced=True, prevalence=0.05),
    Consonant(ipa="ɠ", place=Place.VELAR, manner=Manner.STOP, voiced=True, prevalence=0.05),
    # Completes the real 5-place implosive series (bilabial/alveolar/
    # palatal/velar above, uvular here) -- typologically the rarest of
    # the five (Mam and a handful of other Mayan/African languages),
    # matching this pool's own "rarer place, lower prevalence" pattern.
    Consonant(ipa="ʛ", place=Place.UVULAR, manner=Manner.STOP, voiced=True, prevalence=0.02),
    # Epiglottal fricatives -- attested in only a handful of languages
    # (Agul and other Northeast Caucasian languages, Haida, Somali's own
    # marginal ʢ), areally concentrated the same way clicks/implosives
    # above are, so they join this pool rather than the broadly-common
    # `_FRICATIVE_POOL`. No dedicated `Place.EPIGLOTTAL` exists (a place
    # this fine-grained has no other consumer in this project), so these
    # reuse `PHARYNGEAL`, the closest already-modeled place -- the same
    # "no dedicated category, reuse the closest existing shape" precedent
    # `tɬ`'s own comment just below already states, distinguished from
    # the already-modeled pharyngeal ħ/ʕ purely by their own IPA symbol
    # (sonority-wise indistinguishable fricatives either way, which is
    # phonetically accurate -- both pairs really are fricatives).
    Consonant(ipa="ʜ", place=Place.PHARYNGEAL, manner=Manner.FRICATIVE, voiced=False, prevalence=0.01),
    Consonant(ipa="ʢ", place=Place.PHARYNGEAL, manner=Manner.FRICATIVE, voiced=True, prevalence=0.01),
    # Nahuatl's own /tɬ/ -- deliberately voiceless-only, not a
    # voiced/voiceless pair like _STOP_AND_AFFRICATE_PAIRS: a voiced
    # lateral affricate is real but markedly rarer cross-linguistically.
    Consonant(ipa="tɬ", place=Place.ALVEOLAR, manner=Manner.LATERAL_AFFRICATE, voiced=False, prevalence=0.1),
    # Real Swahili's own prenasalized stops -- genuine unit phonemes
    # (Swahili's own strict open-syllable canon tolerates them precisely
    # because they occupy one onset slot, not two), each its own atomic
    # multi-character symbol like tɬ above. No dedicated "prenasalized"
    # trait exists on Consonant (or is needed) -- same "no dedicated
    # category, reuse the closest existing shape" precedent every other
    # multi-character symbol here already follows. mb/nd/nz are already
    # plain ASCII, so (unlike ŋg) they need no romanization_gen.py
    # fallback-table entries at all.
    Consonant(ipa="mb", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, prevalence=0.10),
    Consonant(ipa="nd", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=0.10),
    Consonant(ipa="ŋg", place=Place.VELAR, manner=Manner.STOP, voiced=True, prevalence=0.08),
    Consonant(ipa="nz", place=Place.ALVEOLAR, manner=Manner.STOP, voiced=True, prevalence=0.08),
    # Real Yoruba's own doubly-articulated labial-velar stop -- no
    # dedicated Place exists for a genuinely labial-velar articulation,
    # so this reuses BILABIAL, the same simplification /w/ (also really
    # labial-velar) already lives with elsewhere in this pool. The real
    # voiceless counterpart /k͡p/ is markedly more marginal/dialectal in
    # standard descriptions, so it isn't modeled here.
    Consonant(ipa="gb", place=Place.BILABIAL, manner=Manner.STOP, voiced=True, prevalence=0.05),
    # Real Navajo's own ejective series extends across all three
    # affricate places this pool already has plain members for (tɬ just
    # above, ts/tʃ in `_STOP_AND_AFFRICATE_PAIRS`), not just the stops
    # `_EJECTIVES` already covers -- these join `_EXOTIC_POOL` as
    # independent draws rather than that group's own all-or-nothing gate,
    # since they're a different manner class entirely.
    Consonant(ipa="tɬʼ", place=Place.ALVEOLAR, manner=Manner.LATERAL_AFFRICATE, voiced=False, ejective=True, prevalence=0.08),
    Consonant(ipa="tsʼ", place=Place.ALVEOLAR, manner=Manner.AFFRICATE, voiced=False, ejective=True, prevalence=0.08),
    Consonant(ipa="tʃʼ", place=Place.POSTALVEOLAR, manner=Manner.AFFRICATE, voiced=False, ejective=True, prevalence=0.08),
    # Real Basque's own apical/laminal sibilant contrast (s̺/s̻, plus their
    # affricate counterparts t̺s̺/t̻s̻) -- opaque multi-character IPA
    # strings like every other exotic symbol here, no new "apical vs.
    # laminal" feature needed.
    Consonant(ipa="s̺", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=False, prevalence=0.05),
    Consonant(ipa="s̻", place=Place.ALVEOLAR, manner=Manner.FRICATIVE, voiced=False, prevalence=0.05),
    Consonant(ipa="t̺s̺", place=Place.ALVEOLAR, manner=Manner.AFFRICATE, voiced=False, prevalence=0.04),
    Consonant(ipa="t̻s̻", place=Place.ALVEOLAR, manner=Manner.AFFRICATE, voiced=False, prevalence=0.04),
    # Real Welsh's own voiceless alveolar trill ("rh") -- a genuine,
    # distinctive phoneme (unlike the voiced trill/tap already in
    # `_APPROXIMANT_POOL`), opaque IPA string like every other exotic
    # symbol here, no new feature needed.
    Consonant(ipa="r̥", place=Place.ALVEOLAR, manner=Manner.TRILL, voiced=False, prevalence=0.05),
)

_MIN_CONSONANTS = 8
_MIN_VOWELS = 3

_VOWEL_ANCHORS = (
    Vowel(ipa="i", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False, prevalence=0.95),
    Vowel(ipa="a", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.97),
    Vowel(ipa="u", height=VowelHeight.CLOSE, backness=VowelBackness.BACK, rounded=True, prevalence=0.90),
)
_VOWEL_EXTRAS = (
    Vowel(ipa="e", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=False, prevalence=0.55),
    Vowel(ipa="o", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=True, prevalence=0.55),
    Vowel(ipa="ɛ", height=VowelHeight.OPEN_MID, backness=VowelBackness.FRONT, rounded=False, prevalence=0.35),
    Vowel(ipa="ɔ", height=VowelHeight.OPEN_MID, backness=VowelBackness.BACK, rounded=True, prevalence=0.35),
    Vowel(ipa="ə", height=VowelHeight.MID, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.45),
    Vowel(ipa="ɨ", height=VowelHeight.CLOSE, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.15),
    Vowel(ipa="ɪ", height=VowelHeight.NEAR_CLOSE, backness=VowelBackness.FRONT, rounded=False, prevalence=0.20),
    Vowel(ipa="ʊ", height=VowelHeight.NEAR_CLOSE, backness=VowelBackness.BACK, rounded=True, prevalence=0.18),
    Vowel(ipa="æ", height=VowelHeight.NEAR_OPEN, backness=VowelBackness.FRONT, rounded=False, prevalence=0.15),
    Vowel(ipa="ɐ", height=VowelHeight.NEAR_OPEN, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.10),
    Vowel(ipa="ɑ", height=VowelHeight.OPEN, backness=VowelBackness.BACK, rounded=False, prevalence=0.15),
    Vowel(ipa="y", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=True, prevalence=0.06),
    Vowel(ipa="ø", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=True, prevalence=0.05),
    Vowel(ipa="œ", height=VowelHeight.OPEN_MID, backness=VowelBackness.FRONT, rounded=True, prevalence=0.04),
    # Genuine same-quality length pairs (Arabic /a/ vs. /aː/, etc.) -- a
    # different real-world strategy from Dutch's quality-shifted length
    # marking (i vs. ɪ), both already representable via distinct symbols;
    # these specifically model languages where length alone is contrastive.
    Vowel(ipa="aː", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, long=True, prevalence=0.10),
    Vowel(ipa="iː", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False, long=True, prevalence=0.09),
    Vowel(ipa="uː", height=VowelHeight.CLOSE, backness=VowelBackness.BACK, rounded=True, long=True, prevalence=0.09),
    Vowel(ipa="eː", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=False, long=True, prevalence=0.05),
    Vowel(ipa="oː", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=True, long=True, prevalence=0.05),
    # Long front-rounded/long-æ counterparts (real Hungarian "ő"/"ű",
    # Finnish's own long "ä"/"ö"/"y") -- same same-quality length-pair
    # strategy as aː/iː/uː/eː/oː above, each sharing its short
    # counterpart's exact height/backness/rounded so
    # romanization_gen._short_counterpart's existing matching pairs them
    # up automatically, no new code needed on that side.
    Vowel(ipa="æː", height=VowelHeight.NEAR_OPEN, backness=VowelBackness.FRONT, rounded=False, long=True, prevalence=0.04),
    Vowel(ipa="øː", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=True, long=True, prevalence=0.03),
    Vowel(ipa="yː", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=True, long=True, prevalence=0.03),
    # Real Thai's own phonemic length applies across its whole 9-quality
    # vowel system (mit vs. miːt), not just the 5 qualities aː/iː/uː/eː/oː
    # above already cover -- these 4 fill in the rest (ɛ/ɔ/ɯ/ɤ, the
    # latter two added specifically for Thai just above), same
    # same-quality length-pair strategy, same automatic
    # `_short_counterpart` pairing.
    Vowel(ipa="ɛː", height=VowelHeight.OPEN_MID, backness=VowelBackness.FRONT, rounded=False, long=True, prevalence=0.04),
    Vowel(ipa="ɔː", height=VowelHeight.OPEN_MID, backness=VowelBackness.BACK, rounded=True, long=True, prevalence=0.04),
    Vowel(ipa="ɯː", height=VowelHeight.CLOSE, backness=VowelBackness.BACK, rounded=False, long=True, prevalence=0.03),
    Vowel(ipa="ɤː", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=False, long=True, prevalence=0.03),
    # Diphthongs -- each its own atomic, multi-character symbol (same
    # pattern as the long vowels just above), classified by its *onset*
    # quality (the standard way to give a diphthong one height/backness/
    # roundedness value). "ai"/"au"/"ei" deliberately reuse component
    # letters that are already plain ASCII in every romanization style,
    # so they need no table entry there -- see romanization_gen.py.
    Vowel(ipa="ai", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.15),
    Vowel(ipa="au", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.12),
    Vowel(ipa="ɔi", height=VowelHeight.OPEN_MID, backness=VowelBackness.BACK, rounded=True, diphthong=True, prevalence=0.08),
    Vowel(ipa="ei", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=False, diphthong=True, prevalence=0.10),
    Vowel(ipa="ɛi", height=VowelHeight.OPEN_MID, backness=VowelBackness.FRONT, rounded=False, diphthong=True, prevalence=0.10),
    Vowel(ipa="œy", height=VowelHeight.OPEN_MID, backness=VowelBackness.FRONT, rounded=True, diphthong=True, prevalence=0.05),
    # Nasalized vowels (Portuguese/French/Hindi-style) -- combining tilde
    # (U+0303), same atomic-multi-character-symbol pattern as the long
    # vowels/diphthongs above, drawn independently per symbol like every
    # other _VOWEL_EXTRAS member (no group gate).
    Vowel(ipa="ã", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, nasalized=True, prevalence=0.15),
    Vowel(ipa="ẽ", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=False, nasalized=True, prevalence=0.13),
    Vowel(ipa="ĩ", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False, nasalized=True, prevalence=0.12),
    Vowel(ipa="õ", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=True, nasalized=True, prevalence=0.13),
    Vowel(ipa="ũ", height=VowelHeight.CLOSE, backness=VowelBackness.BACK, rounded=True, nasalized=True, prevalence=0.12),
    # Real Yoruba's own 5-vowel nasal series neutralizes the oral mid-
    # height contrast (e/ɛ, o/ɔ) under nasalization, using the *open*-mid
    # quality specifically -- ẽ/õ above are close-mid, so they don't
    # cover Yoruba's own real ɛ̃/ɔ̃ (its actual nasal vowels alongside
    # ã/ĩ/ũ, all already in this pool). Same same-quality pairing
    # strategy as every other vowel-pool extension.
    Vowel(ipa="ɛ̃", height=VowelHeight.OPEN_MID, backness=VowelBackness.FRONT, rounded=False, nasalized=True, prevalence=0.10),
    Vowel(ipa="ɔ̃", height=VowelHeight.OPEN_MID, backness=VowelBackness.BACK, rounded=True, nasalized=True, prevalence=0.10),
    # Turkish's own dotless-ı vowel -- the pool's existing close vowels
    # are front unrounded (i), back/front rounded (u/y), and central
    # unrounded (ɨ), but no close *back* unrounded vowel until now.
    Vowel(ipa="ɯ", height=VowelHeight.CLOSE, backness=VowelBackness.BACK, rounded=False, prevalence=0.12),
    # Real Thai's own close-mid back unrounded vowel -- the pool already
    # has close-mid front/back rounded (e/o) and close back unrounded
    # (ɯ, just above) but no close-*mid* back unrounded vowel until now;
    # completes Thai's real 9-quality system (i/e/ɛ/a/ɯ/ɤ/u/o/ɔ).
    Vowel(ipa="ɤ", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=False, prevalence=0.10),
    # Real Serbo-Croatian syllabic /r/ (vrt "garden", trg "square", Krk)
    # -- a whole syllable with no vowel at all, /r/ itself carrying the
    # nucleus. Modeled as one more `Vowel` pool member (U+0329 COMBINING
    # VERTICAL LINE BELOW, the real standard IPA syllabic-consonant
    # diacritic) since `PhonemeInventory` separates consonants/vowels
    # purely by which list an entry sits in, with no deeper structural
    # "is this really a vowel" check anywhere in word_builder.py/
    # sonority.py -- this slots into onset/nucleus/coda selection,
    # frequency tiers, stress and romanization through the exact existing
    # machinery every other vowel uses. height/backness are the closest
    # defensible vocoid classification, not a real claim that syllabic
    # /r/ "is" a close central vowel. Low prevalence, matching this
    # pool's own established "rare exotic member" rate (y/ø/œ).
    Vowel(ipa="r̩", height=VowelHeight.CLOSE, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.04),
    # Rhotacized schwa -- real American English "er" (nurse/bird, often
    # written ɝ in stressed position and ɚ unstressed; this pool doesn't
    # distinguish the two, the same "one symbol per real distinction this
    # project actually tracks" economy r̩ above already practices) and
    # real Mandarin erhua (儿化), the rhotacizing diminutive suffix that
    # colors a preceding syllable's own final vowel. Classified the same
    # MID/CENTRAL as plain "ə" above, its own un-rhotacized starting
    # point, not a claim that rhotacization is itself a height/backness
    # feature. Same low "rare exotic pool member" prevalence as r̩.
    Vowel(ipa="ɚ", height=VowelHeight.MID, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.04),
    # Syllabic retroflex approximant -- real Mandarin's own citation form
    # for 儿/二 (ér/èr), a whole syllable with no separate vowel at all,
    # much the way r̩ above is for Serbo-Croatian -- distinct from ɚ just
    # above (that one colors an *existing* vowel; this one, like r̩, *is*
    # the nucleus on its own). Same syllabic-diacritic-on-a-Vowel-pool-
    # member modeling r̩'s own comment already explains in full.
    Vowel(ipa="ɻ̩", height=VowelHeight.CLOSE, backness=VowelBackness.CENTRAL, rounded=False, prevalence=0.03),
    # Real Navajo's own 4-way vowel contrast (oral/nasal x short/long)
    # needs long counterparts of the already-existing short nasal vowels
    # ã/ẽ/ĩ/õ -- same same-quality length-pair strategy as every other
    # long-vowel addition, `long` and `nasalized` composing freely since
    # they're independent fields. Navajo has no /u/, so no ũː.
    Vowel(ipa="ãː", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, long=True, nasalized=True, prevalence=0.05),
    Vowel(ipa="ẽː", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=False, long=True, nasalized=True, prevalence=0.04),
    Vowel(ipa="ĩː", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False, long=True, nasalized=True, prevalence=0.04),
    Vowel(ipa="õː", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=True, long=True, nasalized=True, prevalence=0.04),
    # Real Khmer's own long counterparts of ɨ/ɑ (both already short
    # vowels in this pool), same same-quality length-pair strategy.
    Vowel(ipa="ɨː", height=VowelHeight.CLOSE, backness=VowelBackness.CENTRAL, rounded=False, long=True, prevalence=0.05),
    Vowel(ipa="ɑː", height=VowelHeight.OPEN, backness=VowelBackness.BACK, rounded=False, long=True, prevalence=0.05),
    # Real Khmer's own rich real diphthong inventory -- classified by
    # onset quality, same pattern as every other diphthong in this pool.
    Vowel(ipa="iə", height=VowelHeight.CLOSE, backness=VowelBackness.FRONT, rounded=False, diphthong=True, prevalence=0.06),
    Vowel(ipa="ɨə", height=VowelHeight.CLOSE, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.05),
    Vowel(ipa="uə", height=VowelHeight.CLOSE, backness=VowelBackness.BACK, rounded=True, diphthong=True, prevalence=0.05),
    Vowel(ipa="eə", height=VowelHeight.CLOSE_MID, backness=VowelBackness.FRONT, rounded=False, diphthong=True, prevalence=0.04),
    Vowel(ipa="oə", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=True, diphthong=True, prevalence=0.04),
    Vowel(ipa="aə", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.04),
    Vowel(ipa="əɨ", height=VowelHeight.MID, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.03),
    Vowel(ipa="aɨ", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.03),
    Vowel(ipa="ao", height=VowelHeight.OPEN, backness=VowelBackness.CENTRAL, rounded=False, diphthong=True, prevalence=0.03),
)

_TONE_LEVEL_SETS = (
    (ToneLevel.LOW, ToneLevel.HIGH),
    (ToneLevel.LOW, ToneLevel.MID, ToneLevel.HIGH),
    (ToneLevel.LOW, ToneLevel.MID, ToneLevel.HIGH, ToneLevel.FALLING),
    # Real Thai's own 5 tones (mid/low/falling/high/rising -- a
    # register+contour system, historically split from an older 3-tone
    # system conditioned by onset-consonant voicing) map cleanly onto
    # all 5 non-DIPPING `ToneLevel` members at once -- no new member
    # needed here, unlike Cantonese/Vietnamese's own 6-tone set below.
    (ToneLevel.LOW, ToneLevel.MID, ToneLevel.HIGH, ToneLevel.RISING, ToneLevel.FALLING),
    # Real Cantonese's own 6 tones (purely pitch-based: register height x
    # contour) map cleanly onto all 6 `ToneLevel` members at once; real
    # Vietnamese's own 6 tones reuse the same set, with its 2 creaky/
    # glottalized tones (ngã, nặng) approximated as ordinary pitch --
    # see `core.phonology.ToneLevel.DIPPING`'s own docstring.
    (ToneLevel.LOW, ToneLevel.MID, ToneLevel.HIGH, ToneLevel.RISING, ToneLevel.FALLING, ToneLevel.DIPPING),
)

_VOWEL_HARMONY_BASE_RATE = 0.22
_CODA_PROFILES = ("none", "sonorant", "unrestricted")
_CODA_PROFILE_WEIGHTS = (15, 35, 50)

# Onset+nucleus co-occurrence, no-source-language roll (see
# _resolve_onset_nucleus_restriction): "probably more likely blacklist"
# per the project's own design call -- most real languages are closer to
# "mostly permissive with a few gaps" than to Mandarin's small, nearly-
# closed syllabary.
_BLACKLIST_MODE_BASE_RATE = 0.7
_RANDOM_BLACKLIST_FRACTION = 0.15  # a modest slice of the full space -- plenty stays legal
_RANDOM_WHITELIST_EXTRA_FRACTION = 0.5  # on top of the coverage floor, for realistic variety

_DRAWN_CONSONANTS: tuple[Consonant, ...] = (
    tuple(x for pair in _STOP_AND_AFFRICATE_PAIRS for x in pair)
    + (_GLOTTAL_STOP,) + _EJECTIVES + _UVULAR_GROUP
    + _ASPIRATED_GROUP + _PHARYNGEALIZED_GROUP + _GEMINATE_GROUP + _PALATALIZED_GROUP
    + _ALVEOLO_PALATAL_GROUP
    + _NASAL_POOL + _FRICATIVE_POOL + _APPROXIMANT_POOL + _EXOTIC_POOL
    + _BREATHY_GROUP + _PRE_ASPIRATED_GROUP
)
# Long (geminate) twins of the common consonants, reference-only: Italian
# *fatto*, Arabic *madda*, Finnish *mukka*, Latin *annus*, Tamil *pukku*.
# Never drawn (the six already in ``_GEMINATE_GROUP`` are the only ones an
# invented language gets), so seeded generations stay byte-identical; a
# strict profile that lists one forces it in like any other reference-only
# symbol.
_GEMINATE_TWIN_BASES = frozenset((
    "b", "d", "g", "m", "ɲ", "ɳ", "ŋ", "r", "ɾ", "f", "v", "z", "ʃ", "x", "ɣ", "j", "w",
    "tʃ", "dʒ", "q", "ʈ", "ɖ", "ɭ", "tˤ", "dˤ", "sˤ", "zˤ", "ts", "dz",
))
_have = {c.ipa for c in _DRAWN_CONSONANTS + _REFERENCE_ONLY_CONSONANTS}
_REFERENCE_ONLY_CONSONANTS = _REFERENCE_ONLY_CONSONANTS + tuple(
    c.model_copy(update={"ipa": c.ipa + "ː", "long": True, "prevalence": 0.05})
    for c in _DRAWN_CONSONANTS + _REFERENCE_ONLY_CONSONANTS
    if c.ipa in _GEMINATE_TWIN_BASES and c.ipa + "ː" not in _have
)
ALL_CONSONANTS: tuple[Consonant, ...] = _DRAWN_CONSONANTS + _REFERENCE_ONLY_CONSONANTS
"""Every consonant this package models, regardless of a given language's
inventory -- shared with ``sound_change.py``, which needs to look up any
symbol evolution might produce."""
_REFERENCE_ONLY_VOWELS = (
    # Mandarin/Hokkien-style falling diphthong (Mandarin ou), never drawn.
    Vowel(ipa="ou", height=VowelHeight.CLOSE_MID, backness=VowelBackness.BACK, rounded=True, diphthong=True, prevalence=0.04),
)
_DRAWN_VOWELS: tuple[Vowel, ...] = _VOWEL_ANCHORS + _VOWEL_EXTRAS
ALL_VOWELS: tuple[Vowel, ...] = _DRAWN_VOWELS + _REFERENCE_ONLY_VOWELS
"""See ``ALL_CONSONANTS``."""


def _fricative_inclusion_probability(fricative: Consonant, harshness: float) -> float:
    if fricative.ipa in _HARSH_LEANING_FRICATIVES:
        return biased_probability(fricative.prevalence, harshness)
    if fricative.ipa in _SOFT_LEANING_FRICATIVES:
        return biased_probability(fricative.prevalence, -harshness)
    return fricative.prevalence


def _reference_biased_rate(
    base_rate: float, symbol: str, reference_weights: dict[str, float], strictness: float = 0.0
) -> float:
    """Milestone 5: when ``TraitProfile.source_languages`` matched one or
    more real-language profiles, soft-bias every inclusion draw toward
    their palette -- boost symbols they use, suppress ones they don't --
    rather than overriding the probabilistic mechanism outright. A no-op
    (returns ``base_rate`` unchanged) when no reference is active.

    ``reference_weights`` maps each symbol used by *any* matched profile
    to the *combined* weight of every profile using it (summed, capped at
    ``1.0`` -- see ``generate_phonology``'s own construction of this
    dict) -- a symbol only the 30%-weighted language uses is real, if
    weaker, evidence, not the same full evidence a symbol every matched
    language agrees on already is.

    ``strictness`` (``TraitProfile.source_language_strictness``) layers an
    extra pull on top of that soft result, scaled by the symbol's own
    weight for the reference branch (unscaled for the "not in reference"
    branch -- absence is absence regardless of weight) -- a no-op at the
    default ``0.0`` (returns the soft result unchanged, byte-identical to
    this function before ``strictness`` existed), exactly ``1.0``/``0.0``
    at ``strictness=1.0`` with a symbol every matched language agrees on
    (hard restriction, the original single-language behavior exactly
    preserved), smoothly graded in between. Reuses ``biased_probability``
    directly: ``strictness`` is already a zero-to-one "positive strength,"
    so this is just its signed, weight-scaled form."""
    if not reference_weights:
        return base_rate
    weight = reference_weights.get(symbol, 0.0)
    in_reference = weight > 0.0
    soft_rate = max(base_rate, 0.85) if in_reference else base_rate * 0.3
    if strictness <= 0.0:
        return soft_rate
    return biased_probability(soft_rate, strictness * weight if in_reference else -strictness)


def _group_reference_bias(
    probability: float,
    group_ipas: tuple[str, ...],
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    strictness: float = 0.0,
) -> float:
    """Same idea as ``_reference_biased_rate`` but for an all-or-nothing
    group gate (ejectives, the uvular series): boost the group's odds
    based on the *combined weight* of matched profiles using *any* member
    of it, suppress otherwise. Computed directly from ``weighted_profiles``
    (each profile's own weight counted once, regardless of how many of the
    group's own members it happens to use) rather than from a symbol-level
    weight dict summed across members -- summing per-symbol weights would
    double-count a single profile that curates more than one member of the
    same small group (real for the ejective/uvular series, both narrow
    enough that one language easily has several members). ``strictness``
    layers the same weight-scaled extra pull -- see
    ``_reference_biased_rate``'s own docstring. Note this only gates
    whether the group fires at all; once it does, ``_strict_group_members``
    separately grades which *individual* members actually get added."""
    if not weighted_profiles:
        return probability
    group_ipa_set = frozenset(group_ipas)
    group_weight = min(
        1.0,
        sum(weight for profile, weight in weighted_profiles if group_ipa_set & profile.symbols()),
    )
    any_member_matched = group_weight > 0.0
    soft_probability = max(probability, 0.75) if any_member_matched else min(probability, 0.05)
    if strictness <= 0.0:
        return soft_probability
    return biased_probability(soft_probability, strictness * group_weight if any_member_matched else -strictness)


def _reference_clamp(
    probability: float,
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    attr: str,
    strictness: float = 0.0,
) -> float:
    """For boolean language-wide properties (tonal, vowel harmony): clamp
    the computed probability toward what the matched reference profile(s)
    say, rather than leaving it purely to the trait-driven base rate --
    weighted now, not a flat union: the *combined weight* of matched
    profiles with ``attr`` true (summed, capped at ``1.0`` -- safe to sum
    directly here, unlike a multi-symbol group gate, since each profile
    contributes at most one ``True``/``False`` value, never several) feeds
    a continuous interpolation instead of a binary "any true" cliff -- a
    language that's 70% a tonal source and 30% a non-tonal one lands
    meaningfully closer to "tonal" than a 50/50 split would, without being
    as certain as an unweighted ``any()`` incorrectly always was
    regardless of how many named languages disagreed. ``strictness``
    layers the same weight-scaled extra pull -- see
    ``_reference_biased_rate``'s own docstring -- becoming fully
    deterministic at ``strictness=1.0`` when every matched profile agrees
    (weight sums to ``1.0``), the original single-language behavior
    exactly preserved.

    When every matched profile *disagrees* (``probability`` already above
    ``0.75`` -- the same "explicit and central" threshold ``prompt_
    classifier.py``'s own calibration bands use), a sufficiently strong,
    explicit trait signal partially resists the clamp instead of being
    discarded outright -- mirroring this function's own ``max(probability,
    0.75)`` escape on the agreeing side, just for the opposite direction.
    Without this, e.g. an explicit "I want tones in the language" request
    combined with two named, confidently non-tonal source languages
    (both matched, both disagreeing) always ended up clamped to ~8% or
    less regardless of how strongly ``tonal_friendliness`` itself was
    scored -- a real user-reported bug, and a contradiction of
    ``GenerationSpec``'s own documented claim that "a confident reading
    behaves close to a guarantee." A separately high, explicit
    ``strictness`` can still meaningfully reduce the escaped value further
    (unchanged below) -- strictness is itself a real, competing signal
    when the prompt asks to closely resemble the named languages, not
    purely a bug to engineer away."""
    if not weighted_profiles:
        return probability
    weighted_true = min(1.0, sum(weight for profile, weight in weighted_profiles if getattr(profile, attr)))
    any_true = weighted_true > 0.0
    if any_true:
        soft_probability = 0.75 + weighted_true * (max(probability, 0.75) - 0.75)
    elif probability <= 0.75:
        soft_probability = min(probability, 0.08)
    else:
        soft_probability = 0.08 + (probability - 0.75) / 0.25 * (0.5 - 0.08)
    if strictness <= 0.0:
        return soft_probability
    return biased_probability(soft_probability, strictness * weighted_true if any_true else -strictness)


def _apply_reference_tone_profile(
    tone_system: ToneSystem,
    weighted_profiles: WeightedProfiles,
    strictness: float,
    keep_levels: bool,
    seed: int,
    tone_sandhi_strength: float,
) -> ToneSystem:
    """A strict source-language run takes the heaviest matched profile's own
    real tone levels (plus its neutral tone) instead of a stock set, and the
    language's tone-sandhi rules are resolved by ``resolve_tone_sandhi``
    (general, tone-context) and ``resolve_lexical_tone_sandhi`` (word-
    specific, real Mandarin 不/一). Draws nothing from the main rng."""
    levels = tone_system.levels
    with_levels = [(p, w) for p, w in weighted_profiles if p.tone_levels]
    if with_levels and strictness >= 0.5 and not keep_levels:
        profile = max(with_levels, key=lambda pw: pw[1])[0]
        wanted = tuple(ToneLevel(name) for name in profile.tone_levels)
        if profile.neutral_tone:
            wanted += (ToneLevel.NEUTRAL,)
        levels = wanted
    rules = resolve_tone_sandhi(levels, weighted_profiles, strictness, tone_sandhi_strength, seed)
    lexical_rules = resolve_lexical_tone_sandhi(levels, weighted_profiles, strictness, seed)
    return ToneSystem(enabled=True, levels=levels, sandhi=rules, lexical_sandhi=lexical_rules)


_SANDHI_INVENTION_BASE_RATE = 0.15
"""Chance an unmatched (or sandhi-less-profile) tonal language invents a
sandhi rule at ``tone_sandhi`` 0."""
_SANDHI_REPLACEMENT_BASE_RATE = 0.35
"""Chance a source-language rule that was *not* kept is replaced by a
different, invented rule -- scaled by ``1 - weighted strictness``."""


def resolve_tone_sandhi(
    levels: tuple[ToneLevel, ...],
    weighted_profiles: WeightedProfiles,
    strictness: float,
    strength: float,
    seed: int,
) -> tuple[ToneSandhiRule, ...]:
    """The tone-sandhi rules a tonal language ends up with, decided by its
    own rng (seeded from ``seed`` -- the main generation draws are
    untouched) as follows:

    - Each rule a matched profile carries (and whose three tones the
      language's levels include) is **kept** with probability equal to that
      profile's weighted strictness -- so ``strictness=1.0`` (single
      source) always keeps it, lower strictness sometimes drops it. The
      ``tone_sandhi`` trait (``strength``, -1..1) shifts that chance up or
      down except at full weighted strictness, which is certain.
    - A rule that is *not* kept may be **replaced** by a different invented
      rule (chance ``0.35 * (1 - weighted strictness)``, shifted by the
      trait) -- "different sandhi" at lower strictness.
    - A language with no rule from any profile may **invent** one
      (chance 0.15, shifted by the trait), and rarely a second.

    Invented rules use the language's own non-neutral levels and never map a
    tone to itself; they're always ``target="before"`` (Mandarin-shaped,
    the earlier syllable changes) -- a *carried* rule can be ``"after"``
    (real Bantu Meeussen's Rule, Zulu/Xhosa's own profiles) since that's a
    real, curated fact, but random invention staying in the one
    well-established shape for now is a deliberate, narrower scope, not
    an oversight: extending it would consume an extra rng draw per
    ``invented()`` call, shifting every fixed-seed test downstream of one
    -- a real cost with no curated-data payoff to justify it yet.
    """
    rng = random.Random(f"{seed}:tone-sandhi")
    available = set(levels)
    usable = [level for level in levels if level is not ToneLevel.NEUTRAL]
    rules: list[ToneSandhiRule] = []

    def invented() -> ToneSandhiRule | None:
        if len(usable) < 2:
            return None
        for _ in range(10):
            before = rng.choice(usable)
            after = before if rng.random() < 0.6 else rng.choice(usable)
            becomes = rng.choice([level for level in usable if level is not before])
            rule = ToneSandhiRule(before=before, after=after, becomes=becomes)
            if rule not in rules:
                return rule
        return None

    carried = False
    for profile, weight in weighted_profiles:
        for entry in profile.tone_sandhi:
            b, a, c = entry[0], entry[1], entry[2]
            target = entry[3] if len(entry) > 3 else "before"
            rule = ToneSandhiRule(before=ToneLevel(b), after=ToneLevel(a), becomes=ToneLevel(c), target=target)
            if not {rule.before, rule.after, rule.becomes} <= available:
                continue
            carried = True
            weighted = min(1.0, strictness * weight)
            keep = 1.0 if weighted >= 1.0 else max(0.0, biased_probability(weighted, strength))
            if rng.random() < keep:
                if rule not in rules:
                    rules.append(rule)
                continue
            replace = biased_probability(_SANDHI_REPLACEMENT_BASE_RATE * (1.0 - weighted), strength)
            if rng.random() < max(0.0, replace):
                extra = invented()
                if extra is not None:
                    rules.append(extra)
    if not carried:
        if rng.random() < biased_probability(_SANDHI_INVENTION_BASE_RATE, strength):
            extra = invented()
            if extra is not None:
                rules.append(extra)
                if rng.random() < 0.3:
                    second = invented()
                    if second is not None:
                        rules.append(second)
    return tuple(rules)


def resolve_lexical_tone_sandhi(
    levels: tuple[ToneLevel, ...],
    weighted_profiles: WeightedProfiles,
    strictness: float,
    seed: int,
) -> tuple[LexicalToneSandhiRule, ...]:
    """The lexically-specific tone-sandhi rules (real Mandarin 不 "not" /
    一 "one") a tonal language ends up with -- much simpler than
    ``resolve_tone_sandhi`` above: each matched profile's own curated
    rule is independently **kept** with probability equal to its own
    weighted strictness (certain at a single full-strictness source,
    less likely the weaker/more diluted the match), the same "kept"
    mechanic ``resolve_tone_sandhi`` uses for its own first bullet. No
    invention or replacement -- unlike a generic tone-context rule,
    there's no meaningful "invented" version of one specific real word's
    own specific real alternation, so an unmatched/low-strictness run
    just doesn't get one, the same honest abstention this project's own
    curated-not-invented word-level-phonology rules (Hindi schwa
    deletion, Korean assimilation) already practice. Its own rng stream
    (seeded independently of the main generation's own ``rng``, the same
    isolation ``resolve_tone_sandhi`` already has) means adding this
    changes no other draw sequence."""
    rng = random.Random(f"{seed}:lexical-tone-sandhi")
    available = set(levels)
    rules: list[LexicalToneSandhiRule] = []
    for profile, weight in weighted_profiles:
        for gloss, before, becomes in profile.lexical_tone_sandhi:
            rule = LexicalToneSandhiRule(gloss=gloss, before=ToneLevel(before), becomes=ToneLevel(becomes))
            if not {rule.before, rule.becomes} <= available:
                continue
            weighted = min(1.0, strictness * weight)
            if rng.random() < weighted and rule not in rules:
                rules.append(rule)
    return tuple(rules)


def _levels_covering(needed: frozenset[ToneLevel]) -> tuple[ToneLevel, ...]:
    """A tone-level tuple containing every tone in ``needed``: exactly those
    tones (in ``ToneLevel`` order -- Mandarin's high/rising/dipping/falling
    is not one of the stock ``_TONE_LEVEL_SETS``) when there are at least
    two, else the smallest stock set that holds them."""
    if len(needed) >= 2:
        return tuple(level for level in ToneLevel if level in needed)
    return next(levels for levels in _TONE_LEVEL_SETS if needed <= set(levels))


def _choose_tone_levels(
    rng: random.Random,
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    strictness: float,
) -> tuple:
    """Which of `_TONE_LEVEL_SETS` this tonal language actually gets --
    reference-biased the same way `coda_profile`'s own selection just
    above in `generate_phonology` already is: a matched profile's own real
    `ReferenceLanguageProfile.tone_level_count` (e.g. Cantonese/
    Vietnamese's own real 6, Mandarin's own real 4, Tibetan's own real 2)
    boosts whichever `_TONE_LEVEL_SETS` entry has that many levels, scaled
    by the *combined weight* of matched profiles curating that count
    (summed, capped at `1.0` -- safe to sum directly, each profile
    contributes at most one count) -- `*4` at full weight (`1.0`,
    unchanged from before this feature existed), proportionally less for
    a lighter-weighted match, so a strongly source-biased run actually
    lands on that language's real tone count more often -- not a uniform
    pick among the sets regardless of which language matched, which is
    what this function replaces. No matched profile (or none with
    `tone_level_count` curated) falls back to a uniform pick, unchanged
    from the prior behavior."""
    tone_level_weights = [1.0] * len(_TONE_LEVEL_SETS)
    weight_by_tone_count: dict[int, float] = {}
    for profile, weight in weighted_profiles:
        if profile.tone_level_count is not None:
            weight_by_tone_count[profile.tone_level_count] = min(
                1.0, weight_by_tone_count.get(profile.tone_level_count, 0.0) + weight
            )
    # Unlike `coda_profile` above (a required field every profile always
    # has a real value for), `tone_level_count` is optional -- reference
    # profiles can be present with *none* of them curating it, which
    # must fall all the way back to a uniform pick rather than pushing
    # every entry's weight toward zero (every entry would otherwise get
    # the "not the matched count" negative pull, with nothing on the
    # positive side to balance it).
    if weight_by_tone_count:
        tone_level_weights = [
            w * (1 + 3 * weight_by_tone_count.get(len(levels), 0.0))
            for levels, w in zip(_TONE_LEVEL_SETS, tone_level_weights)
        ]
        if strictness > 0.0:
            total = sum(tone_level_weights)
            tone_level_weights = [
                total * biased_probability(
                    w / total, strictness * weight_by_tone_count.get(len(levels), 0.0) if len(levels) in weight_by_tone_count else -strictness
                )
                for levels, w in zip(_TONE_LEVEL_SETS, tone_level_weights)
            ]
    return rng.choices(_TONE_LEVEL_SETS, weights=tone_level_weights)[0]


def _strict_group_members(
    rng: random.Random, group: tuple, reference_weights: dict[str, float], strictness: float
) -> tuple:
    """Once a group (or the always-on vowel anchors) has been decided to
    fire, this grades each individual *member's* own presence -- today's
    behavior is "every member joins unconditionally," a no-op here at the
    default ``strictness=0.0`` (``biased_probability(1.0, 0.0) == 1.0``,
    always included). At higher strictness a member not attested in any
    matched reference profile gets strictness-graded out (scaled by that
    member's own combined weight when it is), so a firing group only
    contributes what the reference language(s) actually have, weighted by
    how much of the total named influence actually backs each member --
    e.g. Finnish's only geminate is "kː", not the whole ``_GEMINATE_
    GROUP``; English has no plain "a", Nahuatl no "u", so ``_VOWEL_
    ANCHORS`` (unconditional today regardless of any bias) needs this
    too. Independent per member (no cross-member summing), so no
    double-counting risk the way a group-*level* gate has."""
    if not reference_weights or strictness <= 0.0:
        return group
    kept = []
    for member in group:
        weight = reference_weights.get(member.ipa, 0.0)
        in_reference = weight > 0.0
        if rng.random() < biased_probability(1.0, strictness * weight if in_reference else -strictness):
            kept.append(member)
    return tuple(kept)


def _ensure_floor(
    rng: random.Random,
    selected: list,
    pool: tuple,
    minimum: int,
    reference_symbols: frozenset[str] = frozenset(),
    strictness: float = 0.0,
) -> list:
    if len(selected) >= minimum:
        return selected
    present = {p.ipa for p in selected}
    candidates = [p for p in pool if p.ipa not in present]
    if reference_symbols and strictness > 0.0:
        # Prefer padding from the reference languages' own palette first --
        # only once strictness is actually active, so plain
        # source_languages-only generation (strictness=0.0) stays a
        # byte-identical no-op. Confirmed necessary once it IS active:
        # some profiles sit exactly at `_MIN_CONSONANTS`/`_MIN_VOWELS`
        # (Hawaiian: 8 consonants; Pama-Nyungan/Quechua: 3 vowels) --
        # without this, topping up to the floor could leak an
        # off-reference symbol in even at full strictness.
        candidates.sort(key=lambda p: (p.ipa not in reference_symbols, -p.prevalence))
    else:
        candidates.sort(key=lambda p: -p.prevalence)
    for candidate in candidates:
        if len(selected) >= minimum:
            break
        selected.append(candidate)
    return selected


def _weighted_source_size(weighted_profiles: WeightedProfiles, field: str) -> float:
    """The weighted-average real inventory size (``field`` is ``"consonants"``
    or ``"vowels"``) across every matched reference profile, by combined
    weight -- the target ``_apply_phoneme_size_strictness`` pulls toward.
    ``0.0`` with no matched profile (the caller's own no-op guard already
    checks ``weighted_profiles`` truthiness, but this stays safe either way)."""
    total_weight = sum(weight for _, weight in weighted_profiles)
    if total_weight <= 0.0:
        return 0.0
    return sum(len(getattr(profile, field)) * weight for profile, weight in weighted_profiles) / total_weight


def _apply_phoneme_size_strictness(
    selected: list,
    pool: tuple,
    source_size: float,
    strictness: float,
    minimum: int,
    reference_symbols: frozenset[str],
    must_include: frozenset[str],
) -> list:
    """Roadmap section 1, level 1 (``TraitProfile.phoneme_size_strictness``):
    pulls the *size* of ``selected`` toward ``source_size`` -- the matched
    source('s own weighted-average real inventory size -- rather than
    leaving it to whatever the rest of this run's own probabilistic draws
    happened to produce. A no-op at the default ``strictness<=0`` or with no
    matched profile (``source_size<=0``), same guarantee as every other axis
    in this module, and deterministic -- exactly ``round(source_size)`` --
    only at ``strictness>=1.0``; in between, the realized size is still
    ``len(selected)`` (this run's own random organic draw) pulled only a
    *fraction* of the way toward ``source_size``, so the dial's own effect
    still varies run to run, the same "certainty only at 1.0" spirit
    ``trait_bias.biased_probability`` already has elsewhere. Padding prefers
    the reference palette (the same ranking ``_ensure_floor`` above uses);
    trimming removes the weakest, least-reference-backed members first.
    Never drops below ``minimum`` or removes a ``must_include`` member.
    Takes no ``rng`` at all -- a pure deterministic pad/trim, so this dial
    never consumes an extra draw from (and so never shifts the position of)
    whichever stream ``selected`` was itself drawn from."""
    if source_size <= 0.0 or strictness <= 0.0:
        return selected
    target = (
        round(source_size)
        if strictness >= 1.0
        else round(len(selected) + strictness * (source_size - len(selected)))
    )
    target = max(target, minimum)
    if len(selected) < target:
        present = {p.ipa for p in selected}
        candidates = [p for p in pool if p.ipa not in present]
        candidates.sort(key=lambda p: (p.ipa not in reference_symbols, -p.prevalence))
        for candidate in candidates:
            if len(selected) >= target:
                break
            selected.append(candidate)
    elif len(selected) > target:
        removable = [p for p in selected if p.ipa not in must_include]
        removable.sort(key=lambda p: (p.ipa in reference_symbols, p.prevalence))
        excess = max(0, min(len(selected) - target, len(selected) - minimum))
        to_remove = {p.ipa for p in removable[:excess]}
        selected = [p for p in selected if p.ipa not in to_remove]
    return selected


_CONSONANT_MARKED_AXES: tuple[str, ...] = (
    "ejective", "aspirated", "pharyngealized", "long", "palatalized", "breathy", "click",
)
_VOWEL_MARKED_AXES: tuple[str, ...] = ("long", "diphthong", "nasalized")


def _apply_phoneme_character_inventory_strictness(
    selected: list,
    pool: tuple,
    lookup_pool: tuple,
    weighted_profiles: WeightedProfiles,
    profile_field: str,
    strictness: float,
    minimum: int,
    reference_symbols: frozenset[str],
    must_include: frozenset[str],
    marked_axes: tuple[str, ...],
) -> list:
    """Roadmap section 1, level 2 (``TraitProfile.phoneme_character_
    inventory_strictness``) -- type-level only; see that field's own
    docstring for why the token-level companion and the full "universal
    axis" list aren't here. Over a fixed set of boolean ``marked_axes``
    (``_CONSONANT_MARKED_AXES``/``_VOWEL_MARKED_AXES``), compares whether
    *any* matched source profile's own curated ``profile_field`` list
    attests a symbol with that field ``True`` (looked up against
    ``lookup_pool`` -- ``ALL_CONSONANTS``/``ALL_VOWELS``, so a source's
    reference-only symbols still count) against whether ``selected``
    currently has any member with it. A mismatch either way -- source
    attests it but ``selected`` lacks it, or vice versa -- gets corrected
    in ``marked_axes``'s own fixed order, up to ``round(strictness *
    len(mismatches))`` of them: deterministic, no ``rng``, the same
    "pulled only a fraction of the way" shape ``_apply_phoneme_size_
    strictness`` above already uses for size, and for the same reason
    (never shifts any other draw's own position in the stream ``selected``
    was itself drawn from). A no-op at ``strictness<=0`` or with no
    matched profile, same guarantee as every other dial in this module.
    Adding pads one representative member from ``pool`` (ranked by
    ``(not in reference_symbols, -prevalence)``, ``_ensure_floor``'s own
    ranking); removing drops every non-``must_include`` member with that
    field ``True``, weakest/least-reference-backed first, never below
    ``minimum``."""
    if strictness <= 0.0 or not weighted_profiles:
        return selected
    lookup_by_ipa = {p.ipa: p for p in lookup_pool}

    def _source_attests(axis: str) -> bool:
        for profile, _weight in weighted_profiles:
            for symbol in getattr(profile, profile_field):
                member = lookup_by_ipa.get(symbol)
                if member is not None and getattr(member, axis, False):
                    return True
        return False

    source_attests = {axis: _source_attests(axis) for axis in marked_axes}
    drawn_has = {axis: any(getattr(p, axis, False) for p in selected) for axis in marked_axes}
    mismatches = [axis for axis in marked_axes if source_attests[axis] != drawn_has[axis]]
    if not mismatches:
        return selected

    num_to_correct = round(strictness * len(mismatches))
    present = {p.ipa for p in selected}
    for axis in mismatches[:num_to_correct]:
        if source_attests[axis]:
            candidates = [p for p in pool if getattr(p, axis, False) and p.ipa not in present]
            candidates.sort(key=lambda p: (p.ipa not in reference_symbols, -p.prevalence))
            if candidates:
                chosen = candidates[0]
                selected.append(chosen)
                present.add(chosen.ipa)
        else:
            removable = [p for p in selected if getattr(p, axis, False) and p.ipa not in must_include]
            allowed = max(0, len(selected) - minimum)
            if len(removable) > allowed:
                removable.sort(key=lambda p: (p.ipa in reference_symbols, p.prevalence))
                removable = removable[:allowed]
            to_remove = {p.ipa for p in removable}
            if to_remove:
                selected = [p for p in selected if p.ipa not in to_remove]
                present -= to_remove
    return selected


def _force_include(selected: list, pool: tuple, must_include: frozenset[str]) -> list:
    """Milestone 5: a seed example's phonemes are a hard floor on the
    generated inventory, unconditionally -- not just biased upward like
    ``_reference_biased_rate``. Unrecognized symbols (not anywhere in our
    modeled phoneme set) are silently skipped -- can't force-include
    something we have no ``Consonant``/``Vowel`` object for."""
    if not must_include:
        return selected
    present = {p.ipa for p in selected}
    by_ipa = {p.ipa: p for p in pool}
    for symbol in must_include:
        if symbol not in present and symbol in by_ipa:
            selected.append(by_ipa[symbol])
            present.add(symbol)
    return selected


def _select_consonants(
    rng: random.Random,
    spec: GenerationSpec,
    reference_weights: dict[str, float],
    weighted_profiles: WeightedProfiles,
    strictness: float = 0.0,
    must_include: frozenset[str] = frozenset(),
    phoneme_inventory_strictness: float = 0.0,
    phoneme_character_inventory_strictness: float = 0.0,
) -> list[Consonant]:
    traits = spec.traits
    consonants: list[Consonant] = []

    for voiceless, voiced in _STOP_AND_AFFRICATE_PAIRS:
        voiceless_rate = (
            biased_probability(voiceless.prevalence, traits.aesthetic_harshness)
            if voiceless.ipa == "tʃ"
            else voiceless.prevalence
        )
        voiceless_rate = _reference_biased_rate(voiceless_rate, voiceless.ipa, reference_weights, phoneme_inventory_strictness)
        if rng.random() < voiceless_rate:
            consonants.append(voiceless)
            voiced_rate = _reference_biased_rate(voiced.prevalence, voiced.ipa, reference_weights, phoneme_inventory_strictness)
            if rng.random() < voiced_rate:
                consonants.append(voiced)

    glottal_rate = _reference_biased_rate(_GLOTTAL_STOP.prevalence, _GLOTTAL_STOP.ipa, reference_weights, phoneme_inventory_strictness)
    if rng.random() < glottal_rate:
        consonants.append(_GLOTTAL_STOP)

    ejective_probability = biased_probability(_EJECTIVE_GROUP_BASE_RATE, traits.altitude)
    ejective_probability = _group_reference_bias(
        ejective_probability, tuple(e.ipa for e in _EJECTIVES), weighted_profiles, strictness
    )
    if rng.random() < ejective_probability:
        consonants.extend(_strict_group_members(rng, _EJECTIVES, reference_weights, phoneme_inventory_strictness))

    uvular_probability = biased_probability(_UVULAR_GROUP_BASE_RATE, traits.isolation)
    uvular_probability = _group_reference_bias(
        uvular_probability, tuple(u.ipa for u in _UVULAR_GROUP), weighted_profiles, strictness
    )
    if rng.random() < uvular_probability:
        consonants.extend(_strict_group_members(rng, _UVULAR_GROUP, reference_weights, phoneme_inventory_strictness))

    aspirated_probability = _group_reference_bias(
        _ASPIRATED_GROUP_BASE_RATE, tuple(c.ipa for c in _ASPIRATED_GROUP), weighted_profiles, strictness
    )
    if rng.random() < aspirated_probability:
        consonants.extend(_strict_group_members(rng, _ASPIRATED_GROUP, reference_weights, phoneme_inventory_strictness))

    pharyngealized_probability = _group_reference_bias(
        _PHARYNGEALIZED_GROUP_BASE_RATE, tuple(c.ipa for c in _PHARYNGEALIZED_GROUP), weighted_profiles, strictness
    )
    if rng.random() < pharyngealized_probability:
        consonants.extend(_strict_group_members(rng, _PHARYNGEALIZED_GROUP, reference_weights, phoneme_inventory_strictness))

    geminate_probability = biased_probability(_GEMINATE_GROUP_BASE_RATE, traits.consonant_length_affinity)
    geminate_probability = _group_reference_bias(
        geminate_probability, tuple(c.ipa for c in _GEMINATE_GROUP), weighted_profiles, strictness
    )
    if rng.random() < geminate_probability:
        # The geminate's own stored `prevalence` becomes this already-
        # computed rate too (not just the global-pool default every other
        # drawn member keeps) -- see `consonant_length_affinity`'s own
        # docstring for why: otherwise a kept geminate shows up exactly as
        # often during syllable-building regardless of how strongly this
        # trait (or the reference bias) pushed for or against it.
        consonants.extend(
            member.model_copy(update={"prevalence": geminate_probability})
            for member in _strict_group_members(rng, _GEMINATE_GROUP, reference_weights, phoneme_inventory_strictness)
        )

    palatalized_probability = _group_reference_bias(
        _PALATALIZED_GROUP_BASE_RATE, tuple(c.ipa for c in _PALATALIZED_GROUP), weighted_profiles, strictness
    )
    if rng.random() < palatalized_probability:
        consonants.extend(_strict_group_members(rng, _PALATALIZED_GROUP, reference_weights, phoneme_inventory_strictness))

    alveolo_palatal_probability = _group_reference_bias(
        _ALVEOLO_PALATAL_GROUP_BASE_RATE, tuple(c.ipa for c in _ALVEOLO_PALATAL_GROUP), weighted_profiles, strictness
    )
    if rng.random() < alveolo_palatal_probability:
        consonants.extend(_strict_group_members(rng, _ALVEOLO_PALATAL_GROUP, reference_weights, phoneme_inventory_strictness))

    # consonant_richness is this project's own "how large/elaborate is the
    # whole optional tier" dial -- applied uniformly to all four loops
    # below, composed *before* each loop's own more specific bias (harsh/
    # soft lean, fricative_density), the same general-then-specific
    # layering altitude/isolation already use relative to reference bias.
    # Deliberately excludes the ejective/uvular/aspirated/pharyngealized/
    # breathy/pre-aspirated *group* gates above and the stop/affricate
    # pairs earlier in this function -- those are each already owned by a
    # specific trait (or are the non-optional core), so richness only
    # touches the genuinely generic "extra" tier.
    for nasal in _NASAL_POOL:
        rate = biased_probability(nasal.prevalence, -traits.aesthetic_harshness) if nasal is _ng else nasal.prevalence
        rate = biased_probability(rate, traits.consonant_richness)
        rate = _reference_biased_rate(rate, nasal.ipa, reference_weights, phoneme_inventory_strictness)
        if rng.random() < rate:
            consonants.append(nasal)

    for fricative in _FRICATIVE_POOL:
        rate = _fricative_inclusion_probability(fricative, traits.aesthetic_harshness)
        rate = biased_probability(rate, traits.consonant_richness)
        # fricative_density is the narrower "how many fricatives
        # specifically" dial, layered on top of the broader richness bias
        # just above -- the two compose rather than conflict, the same
        # way aesthetic_harshness's own which-ones bias already coexists
        # with both.
        rate = biased_probability(rate, traits.fricative_density)
        rate = _reference_biased_rate(rate, fricative.ipa, reference_weights, phoneme_inventory_strictness)
        if rng.random() < rate:
            consonants.append(fricative)

    for approximant in _APPROXIMANT_POOL:
        rate = biased_probability(approximant.prevalence, traits.consonant_richness)
        rate = _reference_biased_rate(rate, approximant.ipa, reference_weights, phoneme_inventory_strictness)
        if rng.random() < rate:
            consonants.append(approximant)

    for exotic in _EXOTIC_POOL:
        rate = biased_probability(exotic.prevalence, traits.consonant_richness)
        rate = _reference_biased_rate(rate, exotic.ipa, reference_weights, phoneme_inventory_strictness)
        if rng.random() < rate:
            consonants.append(exotic)

    breathy_probability = _group_reference_bias(
        _BREATHY_GROUP_BASE_RATE, tuple(c.ipa for c in _BREATHY_GROUP), weighted_profiles, strictness
    )
    if rng.random() < breathy_probability:
        consonants.extend(_strict_group_members(rng, _BREATHY_GROUP, reference_weights, phoneme_inventory_strictness))

    pre_aspirated_probability = _group_reference_bias(
        _PRE_ASPIRATED_GROUP_BASE_RATE, tuple(c.ipa for c in _PRE_ASPIRATED_GROUP), weighted_profiles, strictness
    )
    if rng.random() < pre_aspirated_probability:
        consonants.extend(_strict_group_members(rng, _PRE_ASPIRATED_GROUP, reference_weights, phoneme_inventory_strictness))

    # Reference-only symbols (never drawn) join a source-language-strict
    # inventory deterministically -- no rng -- when the matched profiles back
    # them strongly enough.
    reference_only = frozenset(
        c.ipa for c in _REFERENCE_ONLY_CONSONANTS
        if reference_weights.get(c.ipa, 0.0) * phoneme_inventory_strictness >= 0.5
    )
    consonants = _force_include(consonants, ALL_CONSONANTS, must_include | reference_only)
    consonants = _ensure_floor(
        rng, consonants, _DRAWN_CONSONANTS, _MIN_CONSONANTS, frozenset(reference_weights), phoneme_inventory_strictness
    )
    consonants = _apply_phoneme_character_inventory_strictness(
        consonants,
        _DRAWN_CONSONANTS,
        ALL_CONSONANTS,
        weighted_profiles,
        "consonants",
        phoneme_character_inventory_strictness,
        _MIN_CONSONANTS,
        frozenset(reference_weights),
        must_include | reference_only,
        _CONSONANT_MARKED_AXES,
    )
    return _apply_phoneme_size_strictness(
        consonants,
        _DRAWN_CONSONANTS,
        _weighted_source_size(weighted_profiles, "consonants"),
        traits.phoneme_size_strictness,
        _MIN_CONSONANTS,
        frozenset(reference_weights),
        must_include | reference_only,
    )


def _select_vowels(
    rng: random.Random,
    reference_weights: dict[str, float],
    strictness: float = 0.0,
    must_include: frozenset[str] = frozenset(),
    vowel_richness: float = 0.0,
    nasality: float = 0.0,
    vowel_length_affinity: float = 0.0,
    weighted_profiles: WeightedProfiles = (),
    phoneme_size_strictness: float = 0.0,
    phoneme_inventory_strictness: float = 0.0,
    phoneme_character_inventory_strictness: float = 0.0,
) -> list[Vowel]:
    vowels = list(_strict_group_members(rng, _VOWEL_ANCHORS, reference_weights, phoneme_inventory_strictness))
    # vowel_richness is the broad "how large is the optional tier" dial,
    # applied to every _VOWEL_EXTRAS member -- deliberately not to
    # _VOWEL_ANCHORS above (the near-universal baseline every language
    # has regardless; _ensure_floor below already guarantees a sane
    # minimum regardless of how low richness pushes things). nasality/
    # vowel_length_affinity are narrower overlays on the same loop,
    # composing on top of richness the same way fricative_density
    # composes on top of consonant_richness in `_select_consonants`.
    for extra in _VOWEL_EXTRAS:
        rate = biased_probability(extra.prevalence, vowel_richness)
        if extra.nasalized:
            rate = biased_probability(rate, nasality)
        if extra.long:
            rate = biased_probability(rate, vowel_length_affinity)
        rate = _reference_biased_rate(rate, extra.ipa, reference_weights, phoneme_inventory_strictness)
        if rng.random() < rate:
            # For a long vowel specifically, this already-computed rate
            # also becomes its own stored `prevalence` -- see
            # `vowel_length_affinity`'s own docstring for why: otherwise
            # a kept long vowel shows up exactly as often during
            # syllable-building regardless of how strongly this trait
            # (or the reference bias) pushed for or against it. Every
            # other extra (nasal/rich-only) keeps its global-pool
            # default unchanged, since only length is this dial's own
            # concern.
            vowels.append(extra.model_copy(update={"prevalence": rate}) if extra.long else extra)
    reference_only = frozenset(
        v.ipa for v in _REFERENCE_ONLY_VOWELS
        if reference_weights.get(v.ipa, 0.0) * phoneme_inventory_strictness >= 0.5
    )
    vowels = _force_include(vowels, ALL_VOWELS, must_include | reference_only)
    vowels = _ensure_floor(
        rng, vowels, _DRAWN_VOWELS, _MIN_VOWELS, frozenset(reference_weights), phoneme_inventory_strictness
    )
    vowels = _apply_phoneme_character_inventory_strictness(
        vowels,
        _DRAWN_VOWELS,
        ALL_VOWELS,
        weighted_profiles,
        "vowels",
        phoneme_character_inventory_strictness,
        _MIN_VOWELS,
        frozenset(reference_weights),
        must_include | reference_only,
        _VOWEL_MARKED_AXES,
    )
    return _apply_phoneme_size_strictness(
        vowels,
        _DRAWN_VOWELS,
        _weighted_source_size(weighted_profiles, "vowels"),
        phoneme_size_strictness,
        _MIN_VOWELS,
        frozenset(reference_weights),
        must_include | reference_only,
    )


def _sonorant_or_glottal_symbols(consonants: tuple[Consonant, ...]) -> tuple[str, ...]:
    # A geminate counts too: it closes the first of its two syllables
    # (Italian *at.to*), which a sonorant-coda language really has.
    return tuple(c.ipa for c in consonants if c.ipa == "ʔ" or c.long or sonority.sonority(c) >= 3)


def _resolve_pair_restriction(
    rng: random.Random,
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    strictness: float,
    first_symbols: tuple[str, ...],
    second_symbols: tuple[str, ...],
    phonotactic_restrictiveness: float,
    blacklist_field: str,
    whitelist_field: str,
) -> tuple[tuple[tuple[str, str], ...] | None, tuple[tuple[str, str], ...]]:
    """Resolves a local-adjacency co-occurrence restriction between two
    symbol positions (e.g. onset+nucleus, nucleus+coda, or a cross-syllable
    coda+next-onset boundary), returned as ``(allowed_pairs_or_None,
    excluded_pairs)`` for direct use as the corresponding pair of
    ``SyllableStructure`` fields. ``blacklist_field``/``whitelist_field``
    name the ``ReferenceLanguageProfile`` attributes to read for each
    matched profile -- this function is otherwise agnostic to which
    adjacency it's resolving.

    Two structurally different real patterns, chosen per matched reference
    profile by which field it populates (see
    ``ReferenceLanguageProfile.restricted_onset_nucleus_pairs``'s own
    docstring for the mode-inference rule): blacklist mode is a short list
    of *forbidden* combinations (most languages -- English's real "dw-"
    never preceding a rounded vowel); whitelist mode is a small, nearly-
    closed *attested* list against a much larger theoretical space
    (Mandarin-like).

    Blacklist-mode profiles now combine by **weighted majority**, not
    unanimous intersection: a pair stays forbidden only if the *summed
    weight* of blacklist-mode profiles forbidding it strictly exceeds the
    summed weight of blacklist-mode profiles allowing it. This is a
    deliberate generalization, not a bug -- with a single matched profile
    (weight ``1.0``) or two *equally*-weighted profiles that disagree, it
    reduces to exactly the original intersection outcome (a tie resolves
    to "allowed," the same as intersection's own "not every profile
    forbids it -> not forbidden"). But with three or more equally-weighted
    profiles that only *partially* agree, weighted majority and true
    intersection can genuinely differ (intersection demands unanimity;
    weighted majority only demands over half) -- a conscious behavior
    change for that specific case, not an oversight. Whitelist-mode
    profiles still combine by plain union regardless of weight (a
    whitelisted attestation, however lightly weighted, still exempts a
    pair from the blacklist -- weighting a permissive floor down has no
    coherent reading the way weighting a restriction down does); a mix of
    both collapses to blacklist semantics, since there's no whitelist
    representation once something else has already widened the legal set
    -- the combined blacklist is the weighted-majority blacklist minus the
    union of all whitelists as exemptions. Only when *every* matched
    profile is whitelist-mode does the result stay genuine (restrictive)
    whitelist semantics.

    No source language matched at all: this axis doesn't depend on source
    languages -- it rolls its own blacklist-or-whitelist mode from
    ``phonotactic_restrictiveness`` and synthesizes data from this run's
    own rolled inventory (there's nothing curated to draw from). A rolled
    whitelist gets a coverage floor first -- every symbol on each side
    keeps at least one legal partner on the other -- so it can never leave
    a symbol totally unreachable in this position, per "a whitelist should
    generally be large enough to support a language."
    """
    if weighted_profiles:
        blacklist_profiles = [(p, w) for p, w in weighted_profiles if getattr(p, blacklist_field)]
        whitelist_profiles = [(p, w) for p, w in weighted_profiles if getattr(p, whitelist_field)]
        symbol_space = frozenset(first_symbols) | frozenset(second_symbols)

        if blacklist_profiles or not whitelist_profiles:
            all_forbidden_pairs: set[tuple[str, str]] = set()
            forbidding_weight_by_pair: dict[tuple[str, str], float] = {}
            for profile, weight in blacklist_profiles:
                for pair in getattr(profile, blacklist_field):
                    all_forbidden_pairs.add(pair)
                    forbidding_weight_by_pair[pair] = forbidding_weight_by_pair.get(pair, 0.0) + weight
            total_blacklist_weight = sum(weight for _, weight in blacklist_profiles)
            combined_blacklist = frozenset(
                pair
                for pair in all_forbidden_pairs
                if forbidding_weight_by_pair[pair] > total_blacklist_weight - forbidding_weight_by_pair[pair]
            )
            combined_whitelist = (
                frozenset().union(*(getattr(p, whitelist_field) for p, _ in whitelist_profiles)) if whitelist_profiles else frozenset()
            )
            effective_blacklist = frozenset(
                pair for pair in (combined_blacklist - combined_whitelist) if pair[0] in symbol_space and pair[1] in symbol_space
            )
            if strictness <= 0.0:
                return None, tuple(effective_blacklist)
            return None, tuple(pair for pair in effective_blacklist if rng.random() < biased_probability(1.0, strictness))
        else:
            combined_whitelist = frozenset(
                pair
                for pair in frozenset().union(*(getattr(p, whitelist_field) for p, _ in whitelist_profiles))
                if pair[0] in symbol_space and pair[1] in symbol_space
            )
            if strictness <= 0.0:
                return (tuple(combined_whitelist) or None), ()
            kept = tuple(pair for pair in combined_whitelist if rng.random() < biased_probability(1.0, strictness))
            return (kept or None), ()

    # No source language at all -- roll mode, synthesize from this run's own inventory.
    all_pairs = tuple((a, b) for a in first_symbols for b in second_symbols)
    if not all_pairs:
        return None, ()
    blacklist_probability = biased_probability(_BLACKLIST_MODE_BASE_RATE, -phonotactic_restrictiveness)
    if rng.random() < blacklist_probability:
        num_restricted = round(len(all_pairs) * _RANDOM_BLACKLIST_FRACTION)
        return None, tuple(rng.sample(all_pairs, k=min(num_restricted, len(all_pairs))))

    attested: set[tuple[str, str]] = set()
    for a in first_symbols:
        attested.add((a, rng.choice(second_symbols)))
    for b in second_symbols:
        attested.add((rng.choice(first_symbols), b))
    remaining = [pair for pair in all_pairs if pair not in attested]
    rng.shuffle(remaining)
    extra_count = round(len(all_pairs) * _RANDOM_WHITELIST_EXTRA_FRACTION)
    attested.update(remaining[:extra_count])
    return tuple(attested), ()


def _resolve_onset_nucleus_restriction(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    strictness: float,
    consonant_symbols: tuple[str, ...],
    vowel_symbols: tuple[str, ...],
    phonotactic_restrictiveness: float,
) -> tuple[tuple[tuple[str, str], ...] | None, tuple[tuple[str, str], ...]]:
    """Onset+nucleus co-occurrence -- see ``_resolve_pair_restriction``."""
    return _resolve_pair_restriction(
        rng, weighted_profiles, strictness, consonant_symbols, vowel_symbols, phonotactic_restrictiveness,
        "restricted_onset_nucleus_pairs", "attested_onset_nucleus_pairs",
    )


def _resolve_nucleus_coda_restriction(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    strictness: float,
    vowel_symbols: tuple[str, ...],
    consonant_symbols: tuple[str, ...],
    phonotactic_restrictiveness: float,
) -> tuple[tuple[tuple[str, str], ...] | None, tuple[tuple[str, str], ...]]:
    """Nucleus+coda co-occurrence -- see ``_resolve_pair_restriction``."""
    return _resolve_pair_restriction(
        rng, weighted_profiles, strictness, vowel_symbols, consonant_symbols, phonotactic_restrictiveness,
        "restricted_nucleus_coda_pairs", "attested_nucleus_coda_pairs",
    )


def _resolve_coda_onset_boundary_restriction(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    strictness: float,
    consonant_symbols: tuple[str, ...],
    phonotactic_restrictiveness: float,
) -> tuple[tuple[tuple[str, str], ...] | None, tuple[tuple[str, str], ...]]:
    """Cross-syllable coda-then-next-onset co-occurrence -- see
    ``_resolve_pair_restriction``. Both sides draw from the same
    consonant pool."""
    return _resolve_pair_restriction(
        rng, weighted_profiles, strictness, consonant_symbols, consonant_symbols, phonotactic_restrictiveness,
        "restricted_coda_onset_pairs", "attested_coda_onset_pairs",
    )


_FREQUENCY_TIER_WEIGHTS = FREQUENCY_TIER_WEIGHTS
"""Local alias for ``reference_languages.FREQUENCY_TIER_WEIGHTS`` (shared
with ``syllable_splice``, see that constant's own docstring) -- kept so
every existing reference below this point doesn't need renaming."""


def _resolve_position_multipliers(
    symbols: tuple[str, ...],
    reference_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    strictness: float,
    field: str,
) -> tuple[tuple[str, float], ...]:
    """Resolves this run's own in-word sampling-weight multiplier per
    symbol for one position (onset/nucleus/coda), from a matched
    profile's own ``{onset,nucleus,coda}_frequency_tiers`` (``field``
    names which one). A multiplier, not a replacement value: an
    unmatched or uncurated symbol keeps its existing
    ``Consonant.prevalence``/``Vowel.prevalence`` exactly (multiplier
    ``1.0``), only symbols a matched profile actually tiers move at all
    -- see ``core.phonology.SyllableStructure.onset_symbol_multipliers``
    and ``word_builder.py`` for how the result is consumed.

    ``strictness`` linearly interpolates each tiered symbol's multiplier
    from ``1.0`` (no bias) toward its tier's weight (``_FREQUENCY_TIER_WEIGHTS``)
    -- not ``biased_probability``, which models pulling a probability
    toward certainty/impossibility; these are arbitrary positive sampling
    weights, not probabilities of a binary event. A no-op at
    ``strictness<=0`` or with no matched profile, same guarantee as every
    other axis in this feature. Multiple matched profiles disagreeing on
    a symbol's tier take a real *weighted* average now (each profile's own
    tier weighted by its own relative influence), not a plain unweighted
    mean -- a symbol the 70%-weighted language tiers "very_common" and the
    30%-weighted one tiers "rare" lands close to "very_common," not
    exactly halfway between the two."""
    if not reference_profiles or strictness <= 0.0:
        return ()
    result = []
    for symbol in symbols:
        weighted_tier_values = [
            (_FREQUENCY_TIER_WEIGHTS[tier], weight)
            for p, weight in reference_profiles
            for tier, members in getattr(p, field).items()
            if symbol in members
        ]
        if not weighted_tier_values:
            continue
        total_weight = sum(weight for _, weight in weighted_tier_values)
        target = sum(value * weight for value, weight in weighted_tier_values) / total_weight
        result.append((symbol, 1.0 + strictness * (target - 1.0)))
    return tuple(result)


def _resolve_cluster_multipliers(
    clusters: tuple[tuple[str, ...], ...],
    weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...],
    strictness: float,
    position: str,
) -> tuple[tuple[tuple[str, ...], float], ...]:
    """The whole-cluster mirror of ``_resolve_position_multipliers``: this
    run's own in-word sampling-weight multiplier per *whole cluster*
    (pair, triple or quad alike), from each matched profile's own real-
    word cluster-usage frequency -- ``cluster_mining.mined_cluster_tiers``,
    derived data mined from the profile's curated vocabulary rather than a
    hand-curated ``ReferenceLanguageProfile`` field, so looked up by
    profile name (a local import avoids a real import cycle: ``cluster_
    mining`` imports ``lexicon_audit``, which imports this module at its
    own top level) instead of read off the profile object directly.
    ``position`` is ``"onset"`` or ``"coda"``. A no-op (``()``) at
    ``strictness<=0`` or with no matched profile, same guarantee as every
    other axis in this module."""
    from conlang_generator.generation.reference_languages import cluster_mining

    if not weighted_profiles or strictness <= 0.0:
        return ()
    result = []
    for cluster in clusters:
        weighted_tier_values = []
        for profile, weight in weighted_profiles:
            onset_tiers, coda_tiers = cluster_mining.mined_cluster_tiers(profile.name)
            for tier, members in (onset_tiers if position == "onset" else coda_tiers).items():
                if cluster in members:
                    weighted_tier_values.append((_FREQUENCY_TIER_WEIGHTS[tier], weight))
        if not weighted_tier_values:
            continue
        total_weight = sum(weight for _, weight in weighted_tier_values)
        target = sum(value * weight for value, weight in weighted_tier_values) / total_weight
        result.append((cluster, 1.0 + strictness * (target - 1.0)))
    return tuple(result)


_PHONEME_CHARACTER_FREQUENCY_CONFIDENCE_THRESHOLD = 2.0
"""How many distinct tiered symbols bearing a marked axis (pooled across
every matched profile's own ``{position}_frequency_tiers``) it takes for
``_apply_phoneme_character_frequency_strictness`` to trust that axis's own
measured source share at full strength -- real profiles curate only 16-48
tiered onset symbols total (surveyed directly across all real profiles), so
zero or one tag-bearing tiered symbol is exactly the "a handful of words can
easily show zero instances of something the source allows commonly" case
``docs/ROADMAP.md``'s Design principles section calls out."""


def _apply_phoneme_character_frequency_strictness(
    legal_symbols: tuple[str, ...],
    current_multipliers: tuple[tuple[str, float], ...],
    lookup_pool: tuple,
    weighted_profiles: WeightedProfiles,
    tier_field: str,
    strictness: float,
    marked_axes: tuple[str, ...],
    confidence_threshold: float = _PHONEME_CHARACTER_FREQUENCY_CONFIDENCE_THRESHOLD,
) -> tuple[tuple[str, float], ...]:
    """Roadmap section 1, level 2's token-level half (``TraitProfile.
    phoneme_character_frequency_strictness``) -- the companion to
    ``_apply_phoneme_character_inventory_strictness``'s type-level
    correction, operating one position (onset/nucleus/coda) at a time over
    the same fixed ``_CONSONANT_MARKED_AXES``/``_VOWEL_MARKED_AXES`` sets.
    Not whether a tag is present at all, but whether the *sampling-weight
    share* this run's own legal symbols give it matches the matched
    profiles' own measured share, confidence-scaled by how much real tiered
    data actually backs that measurement.

    For each axis: pools every matched profile's own curated ``tier_field``
    (``{onset,nucleus,coda}_frequency_tiers``) symbols (profiles with no
    curated data at this position abstain, not counted as zero), counts how
    many distinct pooled symbols carry the axis (``confidence =
    min(1.0, count / confidence_threshold)``), and computes the axis's own
    *source share* as a weighted average, across only the profiles that do
    curate this position, of each one's own (tagged tiered symbols / all
    tiered symbols) -- the same weighted-average shape
    ``_resolve_position_multipliers`` already uses for disagreeing tiers.
    Compares that against the *current* sampling-weight share this axis's
    own legal, tag-bearing symbols hold (``prevalence`` times whatever
    multiplier ``current_multipliers``/level 3's own dial already gave
    them) among all legal symbols at this position, and applies one shared
    multiplicative factor to every legal tag-bearing symbol's own
    multiplier so that, at ``strictness * confidence = 1.0``, their
    combined share would hit the source's own -- clamped to ``[0.05, 20]``
    to avoid a pathological blowup when the current share is already near
    zero. Composes multiplicatively with whatever multiplier each symbol
    already has (typically level 3's own ``phoneme_frequency_strictness``
    result, or ``1.0``), consistent with ``word_builder.weighted_choice``'s
    own multiplicative semantics.

    A no-op at ``strictness<=0``, with no matched profile, for any axis none
    of the matched profiles curate at this position at all, for any axis
    with zero tag-bearing *tiered* symbols (confidence `0.0`), or for any
    axis with zero legal tag-bearing symbols at this position -- never
    fabricates a symbol that isn't legal here, the same "backoff never
    means inventing data" principle every other §1 dial follows. Returns
    ``current_multipliers`` unchanged in every no-op case."""
    if strictness <= 0.0 or not weighted_profiles:
        return current_multipliers
    lookup_by_ipa = {p.ipa: p for p in lookup_pool}

    def _has_axis(ipa: str, axis: str) -> bool:
        member = lookup_by_ipa.get(ipa)
        return member is not None and getattr(member, axis, False)

    per_profile_tiered: list[tuple[frozenset[str], float]] = []
    pooled_tiered: set[str] = set()
    for profile, weight in weighted_profiles:
        tiers = getattr(profile, tier_field)
        tiered = frozenset().union(*tiers.values()) if tiers else frozenset()
        if not tiered:
            continue
        per_profile_tiered.append((tiered, weight))
        pooled_tiered |= tiered
    if not per_profile_tiered:
        return current_multipliers

    current = dict(current_multipliers)
    for axis in marked_axes:
        tag_count = sum(1 for s in pooled_tiered if _has_axis(s, axis))
        confidence = min(1.0, tag_count / confidence_threshold)
        if confidence <= 0.0:
            continue

        weighted_shares = [
            (sum(1 for s in tiered if _has_axis(s, axis)) / len(tiered), weight)
            for tiered, weight in per_profile_tiered
        ]
        total_profile_weight = sum(weight for _, weight in weighted_shares)
        source_share = sum(share * weight for share, weight in weighted_shares) / total_profile_weight

        tag_members = [s for s in legal_symbols if _has_axis(s, axis)]
        if not tag_members:
            continue
        other_members = [s for s in legal_symbols if s in lookup_by_ipa and not _has_axis(s, axis)]
        tag_weight = sum(lookup_by_ipa[s].prevalence * current.get(s, 1.0) for s in tag_members)
        other_weight = sum(lookup_by_ipa[s].prevalence * current.get(s, 1.0) for s in other_members)
        total_weight = tag_weight + other_weight
        if total_weight <= 0.0 or tag_weight <= 0.0:
            continue

        effective_strictness = confidence * strictness
        desired_tag_weight = source_share * total_weight
        factor = 1.0 + effective_strictness * (desired_tag_weight / tag_weight - 1.0)
        factor = max(0.05, min(20.0, factor))
        for s in tag_members:
            current[s] = current.get(s, 1.0) * factor

    return tuple(current.items())


def _seed_tokenizer_pool(
    consonant_symbol_pool: tuple[str, ...],
    vowel_symbol_pool: tuple[str, ...],
    reference_profiles: tuple[ReferenceLanguageProfile, ...],
) -> tuple[str, ...]:
    """The tokenizer candidate set for ``generate_phonology``'s own
    ``seed_examples`` scan -- same ``ipa_tokenizer`` greedy-longest-match
    ambiguity ``sound_change._tokenizer_pool``/``word_class_gen.
    apply_word_class`` already guard against (a *multi*-character global
    phoneme, e.g. Swahili's prenasalized stop "nz" in ``ALL_CONSONANTS``,
    can wrongly swallow two real, coincidentally-adjacent single-character
    phonemes -- one syllable's coda immediately followed by the next
    syllable's onset -- that a user's own seed-example IPA merely happens
    to spell the same way).

    This call site can't reuse either of those fixes' own restriction
    target directly: there's no already-known inventory yet to restrict
    against here -- computing one from scratch is exactly what this
    function's caller is about to do. So every *single*-character symbol
    stays a candidate unconditionally (same reasoning as the other two
    fixes: nothing shorter to wrongly prefer over it, so it can never
    cause this ambiguity), while *multi*-character candidates are
    restricted to whichever reference profile(s) this run actually
    matched (``traits.source_languages``) -- narrower than the full
    global pool, but still wide enough to recognize a genuine multi-
    character phoneme belonging to a named source language's own
    palette. With no matched profile at all, there's no narrower set to
    prefer, so this falls back to the full global multi-character pool,
    the same behavior as before this fix (a real diphthong like "au" in
    an unguided seed example still tokenizes as two symbols, not
    wrongly forced to split -- the false-positive risk here is strictly
    lower than the mis-parse this exists to prevent, and no narrower
    fallback is available without a matched profile to draw one from)."""
    all_single_char_symbols = frozenset(s for s in (*consonant_symbol_pool, *vowel_symbol_pool) if len(s) == 1)
    if not reference_profiles:
        return consonant_symbol_pool + vowel_symbol_pool
    multi_char_candidates = frozenset(
        symbol
        for profile in reference_profiles
        for symbol in (*profile.consonants, *profile.vowels)
        if len(symbol) > 1
    )
    return tuple(all_single_char_symbols | multi_char_candidates)


def _consonant_runs(tokens: tuple[str, ...], vowel_pool: tuple[str, ...]) -> list[tuple[str, ...]]:
    """Every maximal run of non-vowel tokens in ``tokens``, as symbol
    tuples, in order -- the last entry is the word-final (trailing) run,
    the only unambiguous *coda* signal; every earlier run is a plain
    proxy for "this language tolerates a cluster/onset this large/shaped
    somewhere" (onset vs. the coda of the *previous* syllable is genuinely
    ambiguous without a real syllabifier, which this project doesn't have
    -- a deliberately rough signal, not a claim of correct
    syllabification)."""
    runs: list[tuple[str, ...]] = []
    current: list[str] = []
    for token in tokens:
        if token in vowel_pool:
            runs.append(tuple(current))
            current = []
        else:
            current.append(token)
    runs.append(tuple(current))
    return runs


def _consonant_run_lengths(tokens: tuple[str, ...], vowel_pool: tuple[str, ...]) -> list[int]:
    """Just the lengths of ``_consonant_runs``' own runs -- kept as a
    separate, narrower entry point since most callers only need the size,
    not the symbol identity."""
    return [len(run) for run in _consonant_runs(tokens, vowel_pool)]


def _is_legal_onset_run(run: tuple[str, ...], consonant_by_ipa: dict[str, Consonant]) -> bool:
    """Every adjacent pair within ``run`` satisfies the universal,
    cross-linguistic sonority-sequencing check (``sonority.is_legal_
    onset_cluster``) -- the same rule ``phonology_gen.generate_phonology``
    itself uses to build its onset-cluster candidate pool, applied here to
    a *run*, not just a pair, since ``_split_internal_run`` needs to grade
    3+-symbol suffixes too."""
    for c1_ipa, c2_ipa in zip(run, run[1:]):
        c1 = consonant_by_ipa.get(c1_ipa)
        c2 = consonant_by_ipa.get(c2_ipa)
        if c1 is None or c2 is None or not sonority.is_legal_onset_cluster(c1, c2):
            return False
    return True


def _split_internal_run(
    run: tuple[str, ...], consonant_by_ipa: dict[str, Consonant]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Splits one *internal* (non-final) consonant run from ``_consonant_
    runs`` into ``(coda_part, onset_part)`` via the maximal-onset
    principle, graded against the universal sonority hierarchy rather
    than this run's own (not-yet-built) ``SyllableStructure`` -- the same
    source of truth ``_is_legal_onset_run`` above already uses, and the
    same "longest legal suffix first" search ``syllable_splice.
    seed_donor_syllables`` already does against a real, finished
    ``SyllableStructure`` (that one runs *after* generation, when a
    structure exists to check against; this one runs *during* generation,
    before any structure exists, so it can only lean on the
    content-independent sonority rule).

    Still a deliberately rough signal, not a claim of correct
    syllabification (see ``_consonant_runs``'s own docstring) -- a run
    whose real syllable boundary a human listener would place differently
    than sonority predicts (e.g. a genuinely lexicalized, non-sonority-
    legal onset cluster) still gets misread. But it's a real improvement
    over treating *every* internal run as pure onset signal: a run like
    "mp" (nasal+stop, falling sonority -- not a legal onset anywhere)
    now reads as a previous syllable's coda "m" plus the next syllable's
    plain onset "p", not a spurious 2-consonant onset cluster "mp"."""
    for length in range(min(len(run), 4), 0, -1):
        suffix = run[len(run) - length :]
        if length == 1 or _is_legal_onset_run(suffix, consonant_by_ipa):
            return run[: len(run) - length], suffix
    return run[:-1], run[-1:]


_SONORANT_MANNERS = {
    Manner.NASAL, Manner.TAP, Manner.TRILL, Manner.LATERAL_APPROXIMANT, Manner.APPROXIMANT,
}


def _bucket_frequency_tiers(counts: Counter) -> dict[str, tuple[str, ...]]:
    """Buckets a position's word-type counts (how many distinct seed words
    use this symbol there) into the same ``very_common``/``common``/
    ``uncommon``/``rare`` tier names ``ReferenceLanguageProfile.onset_
    frequency_tiers`` (etc.) already uses, by each symbol's own share of
    that position's max count: ``>=0.6`` very_common, ``>=0.3`` common,
    ``>=0.1`` uncommon, else rare. A stated heuristic threshold, not a
    corpus-calibrated one -- the same "simple scan, not real phonological
    analysis" standard ``seed_structural_profile``'s own docstring
    already sets for this whole mechanism. Empty input returns empty
    (abstains), same convention as every other optional profile field."""
    if not counts:
        return {}
    max_count = max(counts.values())
    tiers: dict[str, list[str]] = {"very_common": [], "common": [], "uncommon": [], "rare": []}
    for symbol, count in counts.items():
        share = count / max_count
        tier = "very_common" if share >= 0.6 else "common" if share >= 0.3 else "uncommon" if share >= 0.1 else "rare"
        tiers[tier].append(symbol)
    return {tier: tuple(sorted(symbols)) for tier, symbols in tiers.items() if symbols}


def seed_structural_profile(
    seed_examples: tuple[SeedExample, ...],
    consonant_pool: tuple[str, ...],
    vowel_pool: tuple[str, ...],
    reference_profiles: tuple[ReferenceLanguageProfile, ...],
) -> tuple[ReferenceLanguageProfile, float] | None:
    """A pseudo reference profile inferred from the user's own seed words'
    syllable shapes -- ``None`` when there are no seed words with resolved
    IPA. Folded into ``generate_phonology``'s own ``weighted_profiles`` so
    the *existing* reference-bias machinery (``_reference_biased_rate``/
    ``_group_reference_bias``/``_reference_clamp``, and the ``onset_
    cluster_probability``/``coda_weights`` code below -- all of which pull
    unconditionally the moment a profile is present, ``strictness`` only
    adding an *extra* pull on top) nudges the rest of the language toward
    the same *shape* the seed words have, not just the same sounds (which
    ``must_include_consonants``/``must_include_vowels`` below already force
    regardless of this function). A deliberately rough, per-word linear
    scan -- not real phonological analysis -- consistent with this
    project's own tolerance for a simple, documented heuristic over a
    precise one (see ``docs/LIMITATIONS.md``).

    Beyond the original onset/coda *size* + tonality signal, also reads
    cluster *identity* (``attested_onset_clusters``/``_triples``/``_quads``
    and their coda-side mirrors -- every non-final run is onset-like
    signal, the trailing run alone is coda-like, same split
    ``_consonant_runs`` already documents), per-position frequency tiers
    (``onset``/``nucleus``/``coda_frequency_tiers``, word-type counts
    bucketed via ``_bucket_frequency_tiers``), ``core_vocabulary_average_
    syllables`` (mean vowel-token count per word), and refines
    ``coda_profile`` to ``"sonorant"`` (instead of ``"unrestricted"``)
    when every word's own trailing run is a single nasal/liquid/
    approximant consonant. Everything else on the profile (tone detail
    beyond the plain bool, stress, word order, historical affinities,
    orthography, ``typical_*``) stays at the field default -- still
    abstains, a handful of seed words carries no honest signal for any of
    that."""
    # Same restricted tokenizer candidate set `generate_phonology` itself
    # uses for the exact same seed IPA (see `_seed_tokenizer_pool`'s own
    # docstring) -- without this, an unrelated global multi-character
    # phoneme (e.g. "nz") can greedily swallow two adjacent single-
    # character ones, the same mis-tokenization bug that function already
    # guards against for `must_include_consonants`/`must_include_vowels`.
    pool = _seed_tokenizer_pool(consonant_pool, vowel_pool, reference_profiles)
    consonant_by_ipa = {c.ipa: c for c in ALL_CONSONANTS}
    max_onset = 1
    max_coda = 0
    has_coda = False
    all_codas_sonorant = True
    tonal = False
    consonants: set[str] = set()
    vowels: set[str] = set()
    onset_clusters: set[tuple[str, ...]] = set()
    coda_clusters: set[tuple[str, ...]] = set()
    onset_counts: Counter = Counter()
    coda_counts: Counter = Counter()
    nucleus_counts: Counter = Counter()
    syllable_counts: list[int] = []
    resolved_count = 0
    for example in seed_examples:
        if example.ipa is None:
            continue
        resolved_count += 1
        tokens = ipa_tokenizer.symbols_only(example.ipa, pool)
        consonants.update(t for t in tokens if t in consonant_pool)
        vowels.update(t for t in tokens if t in vowel_pool)
        if any(mark in example.ipa for mark in TONE_DIACRITICS.values()):
            tonal = True
        word_vowels = tuple(t for t in tokens if t in vowel_pool)
        if not word_vowels:
            continue  # no nucleus at all -- nothing reliable to read a shape from
        runs = _consonant_runs(tokens, vowel_pool)
        onset_runs, coda_run = runs[:-1], runs[-1]
        # Each *internal* run (not the word-initial one -- nothing
        # precedes it, so there's no previous syllable for a split-off
        # prefix to be a coda of) is split, via the maximal-onset
        # principle against the universal sonority hierarchy (`_split_
        # internal_run`), into the part that's genuine onset-like signal
        # and the part that's genuine coda-like signal (e.g. "mp" -> coda
        # "m" + onset "p") -- replaces the old "every non-final run is
        # pure onset signal" reading, which misattributed sonority-
        # illegal runs like "mp"/"lkm" as 2-/3-consonant onset clusters.
        # The word-initial run still gets the same onset/coda split (so a
        # sonority-illegal word-initial run like "mb" doesn't get read as
        # a legal 2-consonant onset cluster either), it just never
        # contributes its own split-off prefix as coda evidence.
        split_runs = [_split_internal_run(run, consonant_by_ipa) for run in onset_runs]
        onset_parts = [onset_part for _, onset_part in split_runs if onset_part]
        if onset_parts:
            max_onset = max(max_onset, min(2, max(len(part) for part in onset_parts)))
        # `Counter.update` on a *set* counts each distinct symbol once per
        # word (word-type productivity), not once per occurrence -- a
        # symbol appearing in two separate runs of the same word (or twice
        # within one run) must still only add 1 to its own word-type count.
        onset_counts.update({symbol for part in onset_parts for symbol in part})
        for part in onset_parts:
            if len(part) >= 2:
                onset_clusters.add(part)
        for run_index, (coda_part, _) in enumerate(split_runs):
            if not coda_part or run_index == 0:
                continue
            has_coda = True
            max_coda = max(max_coda, min(2, len(coda_part)))
            coda_counts.update(set(coda_part))
            if len(coda_part) >= 2:
                coda_clusters.add(coda_part)
            internal_coda_consonant = consonant_by_ipa.get(coda_part[0]) if len(coda_part) == 1 else None
            if internal_coda_consonant is None or internal_coda_consonant.manner not in _SONORANT_MANNERS:
                all_codas_sonorant = False
        if coda_run:
            has_coda = True
            max_coda = max(max_coda, min(2, len(coda_run)))
            coda_counts.update(set(coda_run))
            if len(coda_run) >= 2:
                coda_clusters.add(coda_run)
            coda_consonant = consonant_by_ipa.get(coda_run[0]) if len(coda_run) == 1 else None
            if coda_consonant is None or coda_consonant.manner not in _SONORANT_MANNERS:
                all_codas_sonorant = False
        nucleus_counts.update(set(word_vowels))
        syllable_counts.append(len(word_vowels))
    if resolved_count == 0:
        return None
    coda_profile = "sonorant" if has_coda and all_codas_sonorant else "unrestricted" if has_coda else "none"
    profile = ReferenceLanguageProfile(
        name="seed words",
        consonants=tuple(sorted(consonants)),
        vowels=tuple(sorted(vowels)),
        coda_profile=coda_profile,
        max_onset=max_onset,
        max_coda=max_coda if has_coda else None,
        tonal=tonal,
        attested_onset_clusters=tuple(sorted(c for c in onset_clusters if len(c) == 2)),
        attested_onset_triples=tuple(sorted(c for c in onset_clusters if len(c) == 3)),
        attested_onset_quads=tuple(sorted(c for c in onset_clusters if len(c) == 4)),
        attested_coda_clusters=tuple(sorted(c for c in coda_clusters if len(c) == 2)),
        attested_coda_triples=tuple(sorted(c for c in coda_clusters if len(c) == 3)),
        attested_coda_quads=tuple(sorted(c for c in coda_clusters if len(c) == 4)),
        onset_frequency_tiers=_bucket_frequency_tiers(onset_counts),
        coda_frequency_tiers=_bucket_frequency_tiers(coda_counts),
        nucleus_frequency_tiers=_bucket_frequency_tiers(nucleus_counts),
        core_vocabulary_average_syllables=(
            sum(syllable_counts) / len(syllable_counts) if syllable_counts else None
        ),
    )
    weight = min(1.0, resolved_count / 5)
    return profile, weight


_BORDER_RULE_BASELINE_RATE = 0.08
"""Illustrative, not a corpus statistic (same honesty standard as every
other curated rate in this project) -- a sourceless, or unrelated-source,
generation still has roughly a 1-in-12 shot at any *one* candidate rule
from the full curated pool, so most such generations end up with 0,
occasionally 1 -- matching how rare a whole holistic word-level border
phenomenon actually is cross-linguistically, while still honoring "not
just for source languages" literally (see ``TraitProfile.syllable_border_
rule_count``'s own docstring -- confirmed with the user)."""


def _select_border_rules(
    rng: random.Random, weighted_profiles: WeightedProfiles, traits: TraitProfile, inventory_symbols: frozenset[str]
) -> tuple[BorderRule, ...]:
    """Roadmap section 5's rule lottery -- stage 1 of 3 (see ``word_
    builder.build_word``/``word_phonology.apply`` for stages 2/3), run
    once per generated language (not re-rolled per word -- see
    ``SyllableStructure.border_rules``'s own docstring): every curated
    ``reference_languages`` profile's own ``border_rules``, flattened into
    ``BORDER_RULE_POOL``, is a candidate for *any* generation -- not
    restricted to this run's own matched source(s), unlike every other
    list-type profile field (confirmed with the user: real typological
    color regardless of whether a source is named). A candidate's
    selection weight starts at the shared baseline above and is nudged
    toward certainty by ``traits.syllable_border_selection_strictness``
    when its own origin profile is among this run's matched, weighted
    source(s) -- its own dedicated dial, deliberately *not* a reuse of
    ``source_language_strictness`` (confirmed with the user: don't reuse a
    dial for a related-but-distinct concern) or of ``syllable_border_
    strictness`` (a different layer entirely, stage 2 -- see its own
    docstring).

    A candidate whose own ``BorderRule.output_symbols()`` isn't a subset of
    ``inventory_symbols`` (this run's own already-finalized ``consonants``/
    ``vowels``) is dropped before the lottery even runs -- a real caught
    bug otherwise: the cross-profile lottery above means e.g. a non-
    Swedish/Norwegian-sourced language can land the retroflex-merger rule
    and write a bare "ʈ" into a word despite that symbol never having been
    drawn into this specific generation's own consonant set. Deletion-type
    and hiatus-type rules never write a new symbol, so they're never
    filtered out this way.

    ``traits.syllable_border_rule_count`` left ``None`` (the default) --
    each candidate rolls independently; the resulting count is itself the
    "random... dial for the number of rules" the user asked for, no count
    parameter needed at all. Set explicitly -- a weighted sample *without*
    replacement over the same pool (clamped to the pool's own actual size
    when asked for more than exists); the pool is tiny, so a plain
    shrinking-list loop is simplest and plenty fast, no need for a fancier
    reservoir algorithm."""
    origin_weight = {profile.name: weight for profile, weight in weighted_profiles}
    eligible_pool = tuple(
        (origin, rule) for origin, rule in BORDER_RULE_POOL if rule.output_symbols() <= inventory_symbols
    )

    def lottery_weight(origin: str) -> float:
        return biased_probability(
            _BORDER_RULE_BASELINE_RATE,
            traits.syllable_border_selection_strictness * origin_weight.get(origin, 0.0),
        )

    if traits.syllable_border_rule_count is not None:
        pool = list(eligible_pool)
        count = min(traits.syllable_border_rule_count, len(pool))
        selected: list[BorderRule] = []
        for _ in range(count):
            weights = [lottery_weight(origin) for origin, _ in pool]
            if not any(weights):
                break
            index = rng.choices(range(len(pool)), weights=weights)[0]
            selected.append(pool.pop(index)[1])
        return tuple(selected)
    return tuple(rule for origin, rule in eligible_pool if rng.random() < lottery_weight(origin))


def generate_phonology(
    rng: random.Random, spec: GenerationSpec
) -> tuple[PhonemeInventory, SyllableStructure, ToneSystem, WordAccentSystem]:
    traits = spec.traits
    reference_profiles = match_profiles(traits.source_languages)
    phonology_weights = resolve_axis_weights(traits.phonology_source_language_weights, traits.source_language_weights)
    weighted_profiles = match_profiles_weighted(traits.source_languages, phonology_weights)
    onset_weighted_profiles = match_profiles_weighted(
        traits.source_languages,
        resolve_axis_weights(traits.phonology_onset_source_language_weights, phonology_weights),
    )
    nucleus_weighted_profiles = match_profiles_weighted(
        traits.source_languages,
        resolve_axis_weights(traits.phonology_nucleus_source_language_weights, phonology_weights),
    )
    coda_weighted_profiles = match_profiles_weighted(
        traits.source_languages,
        resolve_axis_weights(traits.phonology_coda_source_language_weights, phonology_weights),
    )
    consonant_symbol_pool = tuple(c.ipa for c in ALL_CONSONANTS)
    vowel_symbol_pool = tuple(v.ipa for v in ALL_VOWELS)
    # A pseudo reference profile inferred from the user's own seed words'
    # syllable shapes (see its own docstring) -- folded in alongside any
    # *named* source-language profile(s) so the existing reference-bias
    # machinery below nudges the rest of the language toward the same
    # shape the seed words have, not just the same sounds (which `must_
    # include_consonants`/`must_include_vowels` below already force
    # regardless).
    seed_structural = seed_structural_profile(
        spec.seed_examples, consonant_symbol_pool, vowel_symbol_pool, reference_profiles
    )
    # `examples_source_weight` is a multiplier on the profile's own
    # automatic word-count-based weight, not a replacement for it --
    # default 1.0 reproduces today's unconditional fold-in exactly; 0.0
    # drops it entirely (seed words given only for irregular forms, not
    # meant to bias phonology); values between scale the pull down.
    if seed_structural is not None and traits.examples_source_weight > 0.0:
        seed_profile, seed_weight = seed_structural
        seed_entry = (seed_profile, seed_weight * traits.examples_source_weight)
        weighted_profiles = weighted_profiles + (seed_entry,)
        onset_weighted_profiles = onset_weighted_profiles + (seed_entry,)
        nucleus_weighted_profiles = nucleus_weighted_profiles + (seed_entry,)
        coda_weighted_profiles = coda_weighted_profiles + (seed_entry,)
    # Per-symbol combined weight across every contributing profile, summed
    # and capped at 1.0 -- the weighted stand-in for what used to be a flat
    # `reference_symbols: frozenset[str]` membership test. `_reference_
    # biased_rate`/`_strict_group_members` read this to scale their own
    # strictness pull by how much of the total named influence actually
    # backs each symbol, instead of treating "curated by a 10%-weighted
    # language" and "curated by every matched language" identically.
    reference_weights: dict[str, float] = {}
    for profile, weight in weighted_profiles:
        for symbol in profile.symbols():
            reference_weights[symbol] = min(1.0, reference_weights.get(symbol, 0.0) + weight)
    # Whether *any* profile -- named or the seed-word pseudo-profile folded
    # in above -- is backing this run at all. Every strictness dial below
    # gates on this, not on `reference_profiles` (named languages only): a
    # sourceless run seeded only with the user's own words gets the exact
    # same confident pull toward its own seed-derived palette a named-
    # language run gets toward its curated one. All four weighted-profile
    # tuples become non-empty together and empty together (the seed entry,
    # when present, is appended to all of them identically above), so this
    # single check is sufficient for every dial, even the position-scoped
    # ones reused across the onset/nucleus/coda call sites below.
    has_matched_profile = bool(weighted_profiles)
    strictness = traits.source_language_strictness if has_matched_profile else 0.0
    phoneme_inventory_strictness = traits.phoneme_inventory_strictness if has_matched_profile else 0.0
    phoneme_frequency_strictness = traits.phoneme_frequency_strictness if has_matched_profile else 0.0
    phoneme_character_inventory_strictness = (
        traits.phoneme_character_inventory_strictness if has_matched_profile else 0.0
    )
    phoneme_character_frequency_strictness = (
        traits.phoneme_character_frequency_strictness if has_matched_profile else 0.0
    )
    # Roadmap section 2's "Size"/"Identity" levels: every cluster/triple/quad
    # set-membership decision below used to ride on the single generic
    # `strictness`, with no way to turn it up/down independently of every
    # *other* thing `strictness` controls (restricted-onset exclusion,
    # coda-profile category, ...). `None` (the default) preserves that
    # exactly; an explicit value decouples cluster identity from the rest.
    cluster_strictness = (
        traits.cluster_inventory_strictness if traits.cluster_inventory_strictness is not None else strictness
    )
    cluster_frequency_strictness = traits.cluster_frequency_strictness if has_matched_profile else 0.0

    seed_ipa_text = "".join(example.ipa or "" for example in spec.seed_examples)
    seed_tokenizer_pool = _seed_tokenizer_pool(consonant_symbol_pool, vowel_symbol_pool, reference_profiles)
    seed_tokens = ipa_tokenizer.symbols_only(seed_ipa_text, seed_tokenizer_pool)
    must_include_consonants = frozenset(t for t in seed_tokens if t in consonant_symbol_pool)
    must_include_vowels = frozenset(t for t in seed_tokens if t in vowel_symbol_pool)

    consonants = tuple(
        _select_consonants(
            rng, spec, reference_weights, weighted_profiles, strictness, must_include_consonants,
            phoneme_inventory_strictness=phoneme_inventory_strictness,
            phoneme_character_inventory_strictness=phoneme_character_inventory_strictness,
        )
    )
    if spec.forced_phonotactics.exclude_consonants:
        excluded_consonant_symbols = frozenset(spec.forced_phonotactics.exclude_consonants)
        consonants = tuple(c for c in consonants if c.ipa not in excluded_consonant_symbols)
    vowels = tuple(
        _select_vowels(
            rng, reference_weights, strictness, must_include_vowels,
            vowel_richness=traits.vowel_richness, nasality=traits.nasality,
            vowel_length_affinity=traits.vowel_length_affinity,
            weighted_profiles=weighted_profiles, phoneme_size_strictness=traits.phoneme_size_strictness,
            phoneme_inventory_strictness=phoneme_inventory_strictness,
            phoneme_character_inventory_strictness=phoneme_character_inventory_strictness,
        )
    )
    if spec.forced_phonotactics.exclude_vowels:
        excluded_vowel_symbols = frozenset(spec.forced_phonotactics.exclude_vowels)
        vowels = tuple(v for v in vowels if v.ipa not in excluded_vowel_symbols)
    inventory = PhonemeInventory(consonants=consonants, vowels=vowels)
    consonant_symbols = inventory.consonant_symbols()
    vowel_symbols_for_pairs = inventory.vowel_symbols()
    allowed_onset_nucleus_pairs, excluded_onset_nucleus_pairs = _resolve_onset_nucleus_restriction(
        rng, weighted_profiles, strictness, consonant_symbols, vowel_symbols_for_pairs, traits.phonotactic_restrictiveness
    )
    allowed_nucleus_coda_pairs, excluded_nucleus_coda_pairs = _resolve_nucleus_coda_restriction(
        rng, weighted_profiles, strictness, vowel_symbols_for_pairs, consonant_symbols, traits.phonotactic_restrictiveness
    )
    allowed_coda_onset_boundary_pairs, excluded_coda_onset_boundary_pairs = _resolve_coda_onset_boundary_restriction(
        rng, weighted_profiles, strictness, consonant_symbols, traits.phonotactic_restrictiveness
    )
    # A boundary whose two consonants would concatenate into a different
    # symbol sequence (n + dʒ read as nd + ʒ) can't survive the lexicon's own
    # IPA string -- never offer it (no rng involved).
    excluded_coda_onset_boundary_pairs = tuple(
        dict.fromkeys(excluded_coda_onset_boundary_pairs + sonority.unreadable_boundary_pairs(consonants))
    )

    # Onset-position restriction (e.g. /ŋ/ never opens a syllable in real
    # German/English) -- the onset-side mirror of the coda-devoicing
    # exclusion below. Each restricted symbol's own exclusion roll is now
    # scaled by the *combined weight* of whichever matched profiles flag it
    # restricted (summed, capped at 1.0) -- a symbol only a 10%-weighted
    # profile restricts is far less likely to actually get excluded than
    # one every matched profile agrees on; at a single matched profile
    # (weight 1.0) this reproduces the old flat `strictness` roll exactly.
    excluded_onset_consonants: tuple[str, ...] = ()
    if onset_weighted_profiles and strictness > 0.0:
        restricted_onset_weight: dict[str, float] = {}
        for profile, weight in onset_weighted_profiles:
            for symbol in profile.restricted_onset_consonants:
                if symbol in consonant_symbols:
                    restricted_onset_weight[symbol] = min(1.0, restricted_onset_weight.get(symbol, 0.0) + weight)
        excluded_onset_consonants = tuple(
            symbol for symbol, weight in restricted_onset_weight.items() if rng.random() < strictness * weight
        )

    onset_pairs = sonority.legal_onset_pairs(consonants)
    if excluded_onset_consonants:
        onset_pairs = tuple(p for p in onset_pairs if p[0] not in excluded_onset_consonants and p[1] not in excluded_onset_consonants)
    if onset_weighted_profiles and cluster_strictness > 0.0:
        # Attested-cluster whitelisting: a plain union across every
        # *onset*-weighted profile with nonzero weight -- a language whose
        # onset weight excludes a matched profile entirely (e.g. 0.0) never
        # admits that profile's own attested onset clusters, so `phonology_
        # onset_source_language_weights` actually has teeth on cluster
        # *identity*, not just sampling frequency. Among profiles that do
        # have nonzero weight, a permissive floor still doesn't weight
        # down further -- same rule `_resolve_pair_restriction`'s own
        # whitelist branch documents.
        attested_onset_clusters = frozenset().union(
            *(p.attested_onset_clusters for p, w in onset_weighted_profiles if w > 0.0)
        )
        onset_pairs = sonority.with_attested(onset_pairs, tuple(sorted(attested_onset_clusters)), consonants)
        if excluded_onset_consonants:
            onset_pairs = tuple(p for p in onset_pairs if p[0] not in excluded_onset_consonants and p[1] not in excluded_onset_consonants)
        onset_pairs = sonority.grade_against_attested(rng, onset_pairs, tuple(attested_onset_clusters), cluster_strictness)
    onset_cluster_probability = 0.5
    if onset_weighted_profiles:
        weighted_allows_onset_cluster = min(
            1.0, sum(weight for profile, weight in onset_weighted_profiles if profile.max_onset >= 2)
        )
        onset_cluster_probability = 0.1 + weighted_allows_onset_cluster * (0.85 - 0.1)
        if cluster_strictness > 0.0:
            onset_cluster_probability = biased_probability(
                onset_cluster_probability,
                cluster_strictness * weighted_allows_onset_cluster if weighted_allows_onset_cluster > 0.0 else -cluster_strictness,
            )
    max_onset = 2 if onset_pairs and rng.random() < onset_cluster_probability else 1
    allowed_onset_clusters = (
        sonority.thin_cluster_pairs(rng, onset_pairs, traits.contact_intensity) if max_onset >= 2 else ()
    )

    coda_weights = list(_CODA_PROFILE_WEIGHTS)
    if coda_weighted_profiles:
        coda_profile_weight: dict[str, float] = {}
        for profile, weight in coda_weighted_profiles:
            coda_profile_weight[profile.coda_profile] = min(1.0, coda_profile_weight.get(profile.coda_profile, 0.0) + weight)
        coda_weights = [
            w * (1 + 3 * coda_profile_weight.get(category, 0.0)) for category, w in zip(_CODA_PROFILES, coda_weights)
        ]
        if strictness > 0.0:
            total = sum(coda_weights)
            coda_weights = [
                total * biased_probability(
                    w / total,
                    strictness * coda_profile_weight.get(category, 0.0)
                    if coda_profile_weight.get(category, 0.0) > 0.0
                    else -strictness,
                )
                for category, w in zip(_CODA_PROFILES, coda_weights)
            ]
    coda_profile = rng.choices(_CODA_PROFILES, weights=coda_weights)[0]

    # Coda-position restriction (e.g. /j//w/ never close a syllable in
    # real English -- what looks like a word-final glide in English
    # spelling is actually part of a diphthong vowel) -- the coda-side
    # mirror of the onset restriction above, same weighted grading.
    # Computed once, ahead of the coda_profile branches below, since a
    # curated-restricted sonorant would otherwise still slip through the
    # "sonorant" branch's own `_sonorant_or_glottal_symbols` whitelist.
    restricted_coda: frozenset[str] = frozenset()
    if coda_weighted_profiles and strictness > 0.0:
        restricted_coda_weight: dict[str, float] = {}
        for profile, weight in coda_weighted_profiles:
            for symbol in profile.restricted_coda_consonants:
                if symbol in consonant_symbols:
                    restricted_coda_weight[symbol] = min(1.0, restricted_coda_weight.get(symbol, 0.0) + weight)
        restricted_coda = frozenset(
            symbol for symbol, weight in restricted_coda_weight.items() if rng.random() < strictness * weight
        )

    excluded_coda_consonants: tuple[str, ...] = ()
    excluded_final_coda_consonants: tuple[str, ...] = ()
    devoiced: tuple[str, ...] = ()
    if coda_profile == "none":
        max_coda, allowed_coda_consonants, allowed_coda_clusters = 0, None, ()
    elif coda_profile == "sonorant":
        sonorants = tuple(s for s in _sonorant_or_glottal_symbols(consonants) if s not in restricted_coda)
        if sonorants:
            max_coda, allowed_coda_consonants, allowed_coda_clusters = 1, sonorants, ()
        else:
            max_coda, allowed_coda_consonants, allowed_coda_clusters = 0, None, ()
    else:  # unrestricted
        # `coda_devoicing` has no trait dial of its own -- same
        # reference-profile-only gating `word_accent_realization` below
        # uses, starting `_reference_clamp` from a base probability of 0.0
        # so it never fires unmatched. Boolean-any replaced with a real
        # weighted fraction: `weighted_profiles and ...` short-circuits so
        # an unmatched run never spends an rng draw here, matching the old
        # deterministic-false behavior exactly for that (by far the most
        # common) case.
        devoicing_exempt = {
            s for profile, _ in coda_weighted_profiles if profile.coda_devoicing for s in profile.coda_devoicing_exempt
        }
        if coda_weighted_profiles and rng.random() < _reference_clamp(
            0.0, coda_weighted_profiles, "coda_devoicing", strictness
        ):
            devoiced = tuple(
                c.ipa
                for c in consonants
                # /ʁ/ is exempt: in German/French/Danish it is a rhotic that
                # closes syllables (Ohr, mer) and is never devoiced to a
                # fricative like the true voiced obstruents are
                if c.voiced and c.ipa != "ʁ" and c.ipa not in devoicing_exempt and c.manner in (
                    Manner.STOP, Manner.AFFRICATE, Manner.LATERAL_AFFRICATE, Manner.FRICATIVE, Manner.LATERAL_FRICATIVE,
                )
            )
        excluded_final_coda_consonants = devoiced
        excluded_coda_consonants = tuple(frozenset(excluded_coda_consonants) | restricted_coda)
        if devoiced:
            # Devoicing only bars these at the end of a word; inside one, a
            # voiced obstruent closing a syllable assimilates to a voiceless
            # obstruent starting the next (Russian /dn/ is fine, /dk/ is /tk/)
            voiceless_obstruents = tuple(
                c.ipa for c in consonants
                if not c.voiced and c.manner in (Manner.STOP, Manner.AFFRICATE, Manner.FRICATIVE)
            )
            excluded_coda_onset_boundary_pairs = tuple(
                dict.fromkeys(excluded_coda_onset_boundary_pairs + tuple((d, v) for d in devoiced for v in voiceless_obstruents))
            )
        coda_pairs = sonority.exclude_final(sonority.legal_coda_pairs(consonants), excluded_coda_consonants)
        if coda_weighted_profiles and cluster_strictness > 0.0:
            # Same weight>0 filter as the onset attestation union above --
            # see its own comment for why.
            attested_coda_clusters = frozenset().union(
                *(p.attested_coda_clusters for p, w in coda_weighted_profiles if w > 0.0)
            )
            coda_pairs = sonority.exclude_final(
                sonority.with_attested(coda_pairs, tuple(sorted(attested_coda_clusters)), consonants),
                excluded_coda_consonants,
            )
            coda_pairs = sonority.grade_against_attested(rng, coda_pairs, tuple(attested_coda_clusters), cluster_strictness)
        # Reference-biased the same shape onset_cluster_probability above
        # already is, keyed on max_coda instead of max_onset -- without
        # this, the roll below stays a flat, uncurated 0.3 regardless of
        # whether any matched profile's own max_coda says real coda
        # clusters exist at all (see ReferenceLanguageProfile.max_coda's
        # own docstring for the real Thai bug this fixes).
        coda_cluster_probability = 0.3
        curated_max_coda_weighted = [
            (p.max_coda, weight) for p, weight in coda_weighted_profiles if p.max_coda is not None
        ]
        if curated_max_coda_weighted:
            weighted_allows_coda_cluster = min(
                1.0, sum(weight for max_coda_value, weight in curated_max_coda_weighted if max_coda_value >= 2)
            )
            coda_cluster_probability = 0.1 + weighted_allows_coda_cluster * (0.85 - 0.1)
            if cluster_strictness > 0.0:
                coda_cluster_probability = biased_probability(
                    coda_cluster_probability,
                    cluster_strictness * weighted_allows_coda_cluster if weighted_allows_coda_cluster > 0.0 else -cluster_strictness,
                )
        if coda_pairs and rng.random() < coda_cluster_probability:
            max_coda, allowed_coda_consonants, allowed_coda_clusters = (
                2, None, sonority.thin_cluster_pairs(rng, coda_pairs, traits.contact_intensity),
            )
        else:
            max_coda, allowed_coda_consonants, allowed_coda_clusters = 1, None, ()

    vowel_harmony_probability = biased_probability(_VOWEL_HARMONY_BASE_RATE, traits.isolation)
    vowel_harmony_probability = _reference_clamp(vowel_harmony_probability, weighted_profiles, "vowel_harmony", strictness)
    vowel_harmony = rng.random() < vowel_harmony_probability

    # In-word sampling-frequency realism (distinct from every restriction
    # above, which governs whether a symbol/cluster can appear at all):
    # once a symbol is legal in a position, how often it actually shows
    # up there varies a lot by language and, independently, by position
    # for the very same symbol (real Dutch /x/ is onset-rare but one of
    # the most common codas) -- see `_resolve_position_multipliers`.
    onset_legal_symbols = tuple(c for c in consonant_symbols if c not in excluded_onset_consonants)
    coda_legal_symbols = (
        tuple(allowed_coda_consonants)
        if allowed_coda_consonants is not None
        else tuple(c for c in consonant_symbols if c not in excluded_coda_consonants)
    )
    onset_symbol_multipliers = _resolve_position_multipliers(
        onset_legal_symbols, onset_weighted_profiles, phoneme_frequency_strictness, "onset_frequency_tiers"
    )
    onset_symbol_multipliers = _apply_phoneme_character_frequency_strictness(
        onset_legal_symbols, onset_symbol_multipliers, ALL_CONSONANTS, onset_weighted_profiles,
        "onset_frequency_tiers", phoneme_character_frequency_strictness, _CONSONANT_MARKED_AXES,
    )
    nucleus_symbol_multipliers = _resolve_position_multipliers(
        vowel_symbols_for_pairs, nucleus_weighted_profiles, phoneme_frequency_strictness, "nucleus_frequency_tiers"
    )
    nucleus_symbol_multipliers = _apply_phoneme_character_frequency_strictness(
        vowel_symbols_for_pairs, nucleus_symbol_multipliers, ALL_VOWELS, nucleus_weighted_profiles,
        "nucleus_frequency_tiers", phoneme_character_frequency_strictness, _VOWEL_MARKED_AXES,
    )
    coda_symbol_multipliers = _resolve_position_multipliers(
        coda_legal_symbols, coda_weighted_profiles, phoneme_frequency_strictness, "coda_frequency_tiers"
    )
    coda_symbol_multipliers = _apply_phoneme_character_frequency_strictness(
        coda_legal_symbols, coda_symbol_multipliers, ALL_CONSONANTS, coda_weighted_profiles,
        "coda_frequency_tiers", phoneme_character_frequency_strictness, _CONSONANT_MARKED_AXES,
    )

    final_only = tuple(
        s for profile, weight in coda_weighted_profiles if weight * strictness >= 0.5
        for s in profile.restricted_final_coda_consonants if s in consonant_symbols
    )
    if final_only:
        excluded_final_coda_consonants = tuple(dict.fromkeys(excluded_final_coda_consonants + final_only))

    # A geminate barred from word-initial position is medial-only, so it can't
    # end a word either (real Italian/Latin/Finnish have no final geminates)
    medial_only = tuple(dict.fromkeys(
        s for profile, weight in weighted_profiles if weight * strictness >= 0.5
        for s in profile.medial_only_consonants if s in consonant_symbols
    ))
    excluded_initial_onset_consonants = tuple(dict.fromkeys(
        medial_only + tuple(
            s for profile, weight in weighted_profiles if weight * strictness >= 0.5
            for s in profile.restricted_initial_consonants if s in consonant_symbols
        )
    ))
    if medial_only:
        excluded_final_coda_consonants = tuple(dict.fromkeys(excluded_final_coda_consonants + medial_only))
    long_symbols = {c.ipa for c in consonants if c.long}
    medial_geminates = tuple(
        s for s in excluded_onset_consonants + excluded_initial_onset_consonants
        if s in long_symbols and not any(p.final_geminates for p, _ in weighted_profiles)
    )
    if medial_geminates:
        excluded_final_coda_consonants = tuple(dict.fromkeys(excluded_final_coda_consonants + medial_geminates))

    onset_triples: tuple[tuple[str, str, str], ...] = ()
    coda_triples: tuple[tuple[str, str, str], ...] = ()
    onset_quads: tuple[tuple[str, str, str, str], ...] = ()
    coda_quads: tuple[tuple[str, str, str, str], ...] = ()
    if weighted_profiles and cluster_strictness > 0.0:
        # Own rng, so a language with no curated triples spends no draws at
        # all and every seeded generation stays byte-identical.
        triple_rng = random.Random(f"{spec.seed}:triples")
        symbols = set(consonant_symbols)

        def _keep(clusters, allowed_first):
            usable = tuple(sorted(
                t for t in frozenset().union(*clusters)
                if all(s in symbols for s in t) and allowed_first(t)
            ))
            return tuple(t for t in usable if triple_rng.random() < cluster_strictness)

        onset_ok = lambda t: not any(s in excluded_onset_consonants for s in t)
        coda_ok = lambda t: t[-1] not in excluded_coda_consonants and t[-1] not in restricted_coda
        if max_onset >= 2:
            onset_triples = _keep([p.attested_onset_triples for p, w in onset_weighted_profiles if w > 0.0], onset_ok)
            onset_quads = _keep([p.attested_onset_quads for p, w in onset_weighted_profiles if w > 0.0], onset_ok)
        if max_coda >= 2:
            coda_triples = _keep([p.attested_coda_triples for p, w in coda_weighted_profiles if w > 0.0], coda_ok)
            coda_quads = _keep([p.attested_coda_quads for p, w in coda_weighted_profiles if w > 0.0], coda_ok)

    # Roadmap section 2's "Identity" level, the genuinely new piece:
    # `cluster_frequency_strictness` biases each legal cluster's own
    # in-word *sampling weight* (not just whether it's in the candidate set
    # at all) toward how often real words in the matched source(s) actually
    # use it, mined from their own curated vocabulary (`cluster_mining`) --
    # the per-cluster mirror of `onset_symbol_multipliers`/`coda_symbol_
    # multipliers` above, which only ever weight a cluster by the *product*
    # of its members' own individual prevalence, blind to the cluster's own
    # identity (real "st" and "sk" get the same weight today if "s"/"t"/"k"
    # happen to share a prevalence, even though real "st" is far commoner).
    onset_cluster_multipliers = _resolve_cluster_multipliers(
        allowed_onset_clusters + onset_triples + onset_quads, onset_weighted_profiles, cluster_frequency_strictness, "onset",
    )
    coda_cluster_multipliers = _resolve_cluster_multipliers(
        allowed_coda_clusters + coda_triples + coda_quads, coda_weighted_profiles, cluster_frequency_strictness, "coda",
    )

    # Explicit per-symbol overrides, applied last so they win outright over
    # whatever the normal reference-profile-driven roll above decided --
    # see `PhonotacticsForce`'s own docstring for why this exists (a
    # purely creative positional preference no named source language's
    # own curated data could ever justify on its own).
    force = spec.forced_phonotactics
    if force.exclude_onset:
        excluded_onset_consonants = tuple(dict.fromkeys(excluded_onset_consonants + force.exclude_onset))
        excluded = frozenset(force.exclude_onset)
        # A single-consonant onset is already covered by `excluded_onset_
        # consonants` itself (checked directly in `is_valid_syllable`) --
        # but a *cluster* onset is chosen from these separate whitelists,
        # which `is_valid_syllable` never cross-checks against the
        # excluded-symbols list at all, so a forced exclusion must also
        # scrub any cluster/triple/quad that contains the symbol, or
        # `word_builder` can still hand out e.g. ('q', 'j') as a legal
        # onset -- a real caught bug, not a hypothetical one.
        allowed_onset_clusters = tuple(c for c in allowed_onset_clusters if not excluded & set(c))
        onset_triples = tuple(c for c in onset_triples if not excluded & set(c))
        onset_quads = tuple(c for c in onset_quads if not excluded & set(c))
        onset_symbol_multipliers = tuple((s, m) for s, m in onset_symbol_multipliers if s not in excluded)
    if force.coda_frequency_multiplier:
        merged_coda_multipliers = dict(coda_symbol_multipliers)
        merged_coda_multipliers.update(force.coda_frequency_multiplier)
        coda_symbol_multipliers = tuple(merged_coda_multipliers.items())
    if force.nucleus_frequency_multiplier:
        merged_nucleus_multipliers = dict(nucleus_symbol_multipliers)
        merged_nucleus_multipliers.update(force.nucleus_frequency_multiplier)
        nucleus_symbol_multipliers = tuple(merged_nucleus_multipliers.items())
    if force.exclude_clusters:
        excluded_clusters = frozenset(force.exclude_clusters)
        allowed_onset_clusters = tuple(c for c in allowed_onset_clusters if c not in excluded_clusters)
        allowed_coda_clusters = tuple(c for c in allowed_coda_clusters if c not in excluded_clusters)
        onset_triples = tuple(c for c in onset_triples if c not in excluded_clusters)
        coda_triples = tuple(c for c in coda_triples if c not in excluded_clusters)
        onset_quads = tuple(c for c in onset_quads if c not in excluded_clusters)
        coda_quads = tuple(c for c in coda_quads if c not in excluded_clusters)
        # A within-syllable cluster exclusion alone wouldn't stop the same
        # two symbols showing up split across a syllable boundary instead
        # (coda-final + next-onset-initial) -- e.g. excluding the onset/
        # coda cluster ("p", "p") but leaving a word free to still put a
        # "p" coda right before a "p" onset. Only pairs (length 2) have a
        # boundary-pair equivalent at all; a triple/quad exclusion has no
        # such counterpart in this model.
        excluded_coda_onset_boundary_pairs = tuple(dict.fromkeys(
            excluded_coda_onset_boundary_pairs + tuple(c for c in force.exclude_clusters if len(c) == 2)
        ))

    syllable_structure = SyllableStructure(
        max_onset=max_onset,
        max_coda=max_coda,
        allowed_onset_clusters=allowed_onset_clusters,
        allowed_coda_clusters=allowed_coda_clusters,
        allowed_onset_triples=onset_triples,
        allowed_coda_triples=coda_triples,
        allowed_onset_quads=onset_quads,
        allowed_coda_quads=coda_quads,
        excluded_initial_onset_consonants=excluded_initial_onset_consonants,
        allowed_coda_consonants=allowed_coda_consonants,
        excluded_coda_consonants=excluded_coda_consonants,
        excluded_final_coda_consonants=excluded_final_coda_consonants,
        excluded_onset_consonants=excluded_onset_consonants,
        allowed_onset_nucleus_pairs=allowed_onset_nucleus_pairs,
        excluded_onset_nucleus_pairs=excluded_onset_nucleus_pairs,
        allowed_nucleus_coda_pairs=allowed_nucleus_coda_pairs,
        excluded_nucleus_coda_pairs=excluded_nucleus_coda_pairs,
        allowed_coda_onset_boundary_pairs=allowed_coda_onset_boundary_pairs,
        excluded_coda_onset_boundary_pairs=excluded_coda_onset_boundary_pairs,
        onset_symbol_multipliers=onset_symbol_multipliers,
        nucleus_symbol_multipliers=nucleus_symbol_multipliers,
        coda_symbol_multipliers=coda_symbol_multipliers,
        onset_cluster_multipliers=onset_cluster_multipliers,
        coda_cluster_multipliers=coda_cluster_multipliers,
        vowel_harmony=vowel_harmony,
        border_rules=_select_border_rules(rng, weighted_profiles, traits, frozenset(inventory.all_symbols())),
    )

    tonal_probability = (
        1.0 if spec.force_tonal else biased_probability(0.35, traits.tonal_friendliness)
    )
    if not spec.force_tonal:
        tonal_probability = _reference_clamp(tonal_probability, weighted_profiles, "tonal", strictness)
    if rng.random() < tonal_probability:
        levels = _choose_tone_levels(rng, weighted_profiles, strictness)
        tone_system = ToneSystem(enabled=True, levels=levels)
    else:
        tone_system = ToneSystem(enabled=False)
    # Tone marks in seed/real words (a Mandarin word with a falling tone)
    # make the language tonal, whatever the roll above said (the roll itself
    # still ran, so every other draw is unchanged).
    seed_tones = frozenset(ipa_tokenizer.tone_sequence(seed_ipa_text, seed_tokenizer_pool))
    if seed_tones and not (tone_system.enabled and seed_tones <= set(tone_system.levels)):
        tone_system = ToneSystem(enabled=True, levels=_levels_covering(seed_tones))
    if tone_system.enabled:
        tone_system = _apply_reference_tone_profile(
            tone_system, weighted_profiles, strictness, bool(seed_tones), spec.seed, traits.tone_sandhi
        )

    # Word accent (real Danish stød / Swedish-Norwegian pitch accent) has
    # no trait dial of its own -- unlike `tonal_friendliness`, a
    # world-building "flavor" knob, this is a narrow, specific
    # typological feature that should only ever appear via an explicit
    # matched reference profile, the same reference-profile-only gating
    # `coda_devoicing`/`root_and_pattern`/`vowel_harmony` already use for
    # features with no trait backing them (starting the clamp from a base
    # probability of 0.0, rather than a trait-derived rate, guarantees
    # this never fires for an unmatched or unrelated-language run).
    # Mutually exclusive with tone (a real language is never both a tone
    # language and a pitch-accent language) -- skip the roll entirely
    # once `tonal` has already won.
    word_accent_realization, _, _, _, _ = word_accent_gen.resolve_word_accent(reference_profiles)
    if tone_system.enabled or not word_accent_realization:
        word_accent_system = WordAccentSystem(enabled=False)
    else:
        word_accent_probability = _reference_clamp(0.0, weighted_profiles, "word_accent_realization", strictness)
        word_accent_system = (
            WordAccentSystem(enabled=True, realization=word_accent_realization)
            if rng.random() < word_accent_probability
            else WordAccentSystem(enabled=False)
        )

    return inventory, syllable_structure, tone_system, word_accent_system
