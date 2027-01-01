"""Phoneme inventories, tone systems, and syllable-structure (phonotactic) models.

All models are frozen; derive a changed copy with ``model_copy(update=...)``.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel

CLICK_CHARACTERS: frozenset[str] = frozenset("ǀǃǂǁʘ")
"""Clicks are not a first-class ``Manner`` -- a click consonant's own
``manner`` is whatever its accompaniment is (e.g. ``STOP``/``NASAL``),
with the click itself identified only by one of these literal characters
inside ``ipa``. Consulted wherever a caller needs to know "is this a
click" without its own dedicated field (e.g. ``speech.phoneme_
coverage``'s SAPI fidelity rating)."""


class Place(str, Enum):
    BILABIAL = "bilabial"
    LABIODENTAL = "labiodental"
    DENTAL = "dental"
    ALVEOLAR = "alveolar"
    POSTALVEOLAR = "postalveolar"
    RETROFLEX = "retroflex"
    PALATAL = "palatal"
    VELAR = "velar"
    UVULAR = "uvular"
    PHARYNGEAL = "pharyngeal"
    GLOTTAL = "glottal"


class Manner(str, Enum):
    STOP = "stop"
    NASAL = "nasal"
    FRICATIVE = "fricative"
    AFFRICATE = "affricate"
    APPROXIMANT = "approximant"
    TRILL = "trill"
    TAP = "tap"
    LATERAL_APPROXIMANT = "lateral_approximant"
    LATERAL_FRICATIVE = "lateral_fricative"
    LATERAL_AFFRICATE = "lateral_affricate"


class Consonant(BaseModel, frozen=True):
    ipa: str
    place: Place
    manner: Manner
    voiced: bool
    ejective: bool = False
    aspirated: bool = False
    pharyngealized: bool = False
    long: bool = False
    palatalized: bool = False
    breathy: bool = False
    """Murmured/breathy voice (Hindi/Bengali-style, e.g. ``"bʱ"``) --
    phonemically voiced *and* breathy simultaneously, a 4th member
    alongside plain voiceless/voiceless-aspirated/plain-voiced stops,
    not a variant of ``voiced`` or ``aspirated`` alone."""
    click: bool = False
    """A click consonant (Khoisan/Nguni-style, e.g. ``"ǀ"``/``"ŋǂʰ"``) --
    previously identifiable only by literal character membership in
    ``CLICK_CHARACTERS`` below, not a queryable field like
    ``ejective``/``aspirated``/``breathy``. Added so
    ``generation.phonology_gen``'s marked-feature machinery (roadmap
    section 1, level 2: ``TraitProfile.phoneme_character_inventory_
    strictness``) can treat "does this language have clicks at all" the
    same uniform way it treats every other marked feature, without
    special-casing character membership. Every click symbol in
    ``phonology_gen._EXOTIC_POOL`` sets this explicitly; nothing else
    needs to (``CLICK_CHARACTERS``-based character detection, used by
    ``speech/articulation.py``/``speech/phoneme_coverage.py``, is
    unaffected and stays the source of truth there -- this field doesn't
    replace it, just adds a second, tag-queryable way to ask the same
    question for generation-time marked-feature logic)."""
    prevalence: float = 0.5
    """Rough cross-linguistic commonness, ~0-1. Reused two ways: as this
    symbol's inclusion probability when a language's inventory is built
    (generation/phonology_gen.py), and as its sampling weight among
    whichever symbols made it into a given inventory when words are built
    (generation/word_builder.py). Illustrative approximation (informed by
    general typological consensus, e.g. Maddieson's surveys), not a
    precise statistic."""


class VowelHeight(str, Enum):
    CLOSE = "close"
    NEAR_CLOSE = "near_close"
    CLOSE_MID = "close_mid"
    MID = "mid"
    OPEN_MID = "open_mid"
    NEAR_OPEN = "near_open"
    OPEN = "open"


class VowelBackness(str, Enum):
    FRONT = "front"
    CENTRAL = "central"
    BACK = "back"


class Vowel(BaseModel, frozen=True):
    ipa: str
    height: VowelHeight
    backness: VowelBackness
    rounded: bool
    long: bool = False
    diphthong: bool = False
    """Whether this ``ipa`` symbol is a diphthong (e.g. ``"ɛi"``) rather
    than a monophthong -- stored as its own atomic, multi-character
    symbol (same pattern as affricates/long vowels/geminate consonants),
    so ``height``/``backness``/``rounded`` reflect its *onset* quality,
    the standard way a diphthong gets classified when a model needs one
    value per axis. Consulted only where "simple, unmarked" vowels
    matter (``generation/word_builder.py``'s kinship-reduplication
    filter) -- phonotactics and romanization matching don't care whether
    a vowel symbol happens to be one or two characters."""
    nasalized: bool = False
    """Nasalized (e.g. ``"ã"``, combining tilde) -- Portuguese/French/
    Hindi-style. Same "marked, not simple/unmarked" treatment as
    ``diphthong`` in ``generation/word_builder.py``'s kinship-
    reduplication filter."""
    prevalence: float = 0.5
    """See ``Consonant.prevalence`` -- same meaning, same illustrative-
    approximation caveat."""


class PhonemeInventory(BaseModel, frozen=True):
    consonants: tuple[Consonant, ...]
    vowels: tuple[Vowel, ...]

    def consonant_symbols(self) -> tuple[str, ...]:
        return tuple(c.ipa for c in self.consonants)

    def vowel_symbols(self) -> tuple[str, ...]:
        return tuple(v.ipa for v in self.vowels)

    def all_symbols(self) -> tuple[str, ...]:
        return self.consonant_symbols() + self.vowel_symbols()


class ToneLevel(str, Enum):
    """A tone as a diacritic-bearing suffix applied to a vowel's IPA symbol."""

    LOW = "low"
    MID = "mid"
    HIGH = "high"
    RISING = "rising"
    FALLING = "falling"
    DIPPING = "dipping"
    NEUTRAL = "neutral"
    """An unstressed, pitch-underspecified syllable -- real Mandarin's
    neutral tone (轻声). Not a stock member of any randomly drawn tone-level
    set: it enters a language only via a reference profile's
    ``neutral_tone`` flag or a real word carrying it, and is never the tone
    of a word's first syllable (see ``lexicon_gen``)."""
    """A low tone that dips before rising again -- real Cantonese's own
    low-rising tone, and the standard English name for real Vietnamese's
    hỏi (whose own real orthographic diacritic, hook above, this
    project's own ``TONE_DIACRITICS[DIPPING]`` reuses directly). The 6th
    ``ToneLevel`` member, added specifically so a real 6-tone language
    (Cantonese, purely pitch-based; Vietnamese, with 2 of its 6 real
    tones approximated as ordinary pitch here since real glottalization/
    creaky voice isn't modeled) can be assigned its own full, real tone
    count -- see ``generation.phonology_gen``'s own 6-level
    ``_TONE_LEVEL_SETS`` entry."""


TONE_DIACRITICS: dict[ToneLevel, str] = {
    ToneLevel.LOW: "̀",  # combining grave
    ToneLevel.MID: "̄",  # combining macron
    ToneLevel.HIGH: "́",  # combining acute
    ToneLevel.RISING: "̌",  # combining caron
    ToneLevel.FALLING: "̂",  # combining circumflex
    ToneLevel.NEUTRAL: "̇",  # combining dot above -- a syllable with no pitch of its own
    ToneLevel.DIPPING: "̉",  # combining hook above -- real Vietnamese hỏi's own diacritic; distinct from combining tilde (already spoken for by this project's own nasalized vowels), which is why hỏi's mark, not ngã's, is the one reused here
}
"""Public (not just an implementation detail of `ToneSystem.mark`) because
`generation.romanization_gen` also needs these exact mark characters to
build a postposed-tone `core.romanization.OrthographyCategory`'s
`tone_markers` table -- see that module."""


TONE_CONTOURS: dict[ToneLevel, str] = {
    ToneLevel.HIGH: "55",
    ToneLevel.RISING: "35",
    ToneLevel.DIPPING: "214",
    ToneLevel.FALLING: "51",
    ToneLevel.MID: "33",
    ToneLevel.LOW: "21",
    ToneLevel.NEUTRAL: "11",
}
"""Chao (1930) pitch-level numerals -- 5 = highest, 1 = lowest, read as a
sequence of pitch *targets* the voice moves through across the syllable
(real Standard Mandarin's own four lexical tones are exactly 55/35/214/51
in this convention). ``TONE_DIACRITICS`` above is this project's own
*stored*, phonemic representation (one combining mark per ``ToneLevel``,
used everywhere a word's IPA is built, read, or romanized); this is a
separate, phonetically fuller *display*/synthesis representation derived
from it, not a replacement -- the register+contour target data
``speech.tts``'s eSpeak integration already needs to give its Mandarin
voice a real pitch to aim for (these exact digits, verified there by
synthesizing each and comparing lengths/pitch against the pinyin voice),
and what ``chao_letters`` below converts into the real IPA tone-letter
glyphs for human-readable display."""

_CHAO_TONE_LETTERS: dict[str, str] = {
    "1": "˩", "2": "˨", "3": "˧", "4": "˦", "5": "˥",
}
"""The 5 real IPA tone-letter bars (U+02E9..U+02E5, extra-low to
extra-high) -- each ``TONE_CONTOURS`` digit maps onto its own bar,
concatenated in order to build the real Chao tone-letter contour glyph
(e.g. ``"51"`` -> ``"˥˩"``)."""


def chao_letters(tone: ToneLevel) -> str:
    """``tone``'s own real IPA Chao tone-letter contour (e.g. ``˥˩`` for
    ``FALLING``) -- the standard human-readable phonetic notation for
    register+contour, built by converting ``TONE_CONTOURS``'s own pitch
    digits one bar at a time. Falls back to the bare digit string for a
    level this project doesn't have contour data for (never actually
    reached today -- every ``ToneLevel`` member has an entry -- but this
    stays a safe default rather than a ``KeyError`` if that ever
    changes)."""
    digits = TONE_CONTOURS.get(tone)
    if digits is None:
        return ""
    return "".join(_CHAO_TONE_LETTERS.get(d, d) for d in digits)


class ToneSandhiRule(BaseModel, frozen=True):
    """Adjacent-syllable tone change between a syllable whose tone is
    ``before`` and the next syllable's tone, ``after``. ``target`` says
    which of the two actually changes, to ``becomes``:

    - ``"before"`` (the default): the *earlier* syllable changes --
      Mandarin's third-tone sandhi (dipping + dipping -> rising +
      dipping) is ``before=dipping, after=dipping, becomes=rising,
      target="before"``. This is *regressive*/anticipatory conditioning
      -- a syllable's tone shifts because of what comes after it.
    - ``"after"``: the *later* syllable changes instead -- real Bantu
      Meeussen's Rule (a High tone immediately followed by another High
      lowers that second one to Low) is ``before=high, after=high,
      becomes=low, target="after"``. This is *progressive*/perseverative
      conditioning -- a syllable's tone shifts because of what came
      before it, the opposite direction from the default, and a
      genuinely different rule shape a flip of ``before``/``after``
      alone can't produce (that would just describe a *different*
      regressive rule, not turn this one progressive).

    Applied over an utterance's tone-bearing syllables by
    ``generation.tone_sandhi``; citation forms keep their lexical tones."""

    before: ToneLevel
    after: ToneLevel
    becomes: ToneLevel
    target: Literal["before", "after"] = "before"


class LexicalToneSandhiRule(BaseModel, frozen=True):
    """A tone alternation bound to one specific morpheme (by gloss), not a
    general tone-context rule -- real Mandarin 不 "not" (bù, citation
    falling) and 一 "one" (yī, citation high) each change tone before a
    following syllable of a specific tone, but *only* for that one word;
    no other falling- or high-toned syllable in the language alternates
    the same way just because it happens to sit in the same tone
    environment. ``ToneSandhiRule`` can't express this (it fires for
    *any* syllable matching its tone context, language-wide) -- this is
    the "needs a per-word flag or a word-conditioned rule" gap
    `DEFERRED.md` named for exactly this case.

    ``gloss`` identifies the lexicon entry this rule is bound to (this
    project's invented Mandarin-sourced words have no Chinese characters
    to key on, so gloss identity -- "not"/"one", the same real-world
    grammatical words 不/一 themselves are -- is the only stable handle).
    ``before``: the following syllable's own tone (after any *general*
    ``ToneSandhiRule`` has already applied to it -- the real, as-spoken
    tone a listener actually hears next, not its untouched citation one).
    ``becomes``: what this word's own tone surfaces as when that
    condition holds. Multiple rules may share a ``gloss`` (real 一 needs
    three: before falling -> rising, before high/rising/dipping -> falling)
    -- a gloss/context combination with no matching rule keeps that word's
    own already-assigned (citation or general-sandhi'd) tone unchanged,
    the same "real word-final/isolated citation form" default every
    other real Mandarin word already has."""

    gloss: str
    before: ToneLevel
    becomes: ToneLevel


class ToneSystem(BaseModel, frozen=True):
    enabled: bool = False
    levels: tuple[ToneLevel, ...] = ()
    sandhi: tuple[ToneSandhiRule, ...] = ()
    lexical_sandhi: tuple[LexicalToneSandhiRule, ...] = ()

    def mark(self, vowel_ipa: str, tone: ToneLevel) -> str:
        """Apply a tone's combining diacritic to a vowel symbol."""
        if not self.enabled:
            return vowel_ipa
        return vowel_ipa + TONE_DIACRITICS[tone]


class WordAccentCategory(str, Enum):
    """A closed, binary word-accent contrast -- real Danish stød / Swedish
    and Norwegian pitch accent, historically the same Common Scandinavian
    contrast surfacing two different ways (Danish kept only glottalization;
    Swedish/Norwegian kept only the pitch contour). Deliberately *not* an
    extension of ``ToneLevel``/``ToneSystem``: a tone language assigns
    pitch per syllable, independent of stress, while a word-accent
    language has exactly one contrast, tied to the stressed syllable --
    typologically distinct categories that a real language never
    simultaneously belongs to (see ``generation.phonology_gen``'s mutual-
    exclusivity guard). Binary by design, matching what the original two
    curated languages needed -- two later, larger extensions build on top
    of it rather than replacing it: real Serbo-Croatian's genuine 4-way
    tone-and-length contrast reuses this same enum for its *tone* axis
    only, with length as an orthogonal ``bool`` (see
    ``generation.word_accent_gen``'s own ``assign_word_accent_with_length``);
    real Japanese's positional pitch-drop system doesn't use this enum at
    all -- it's a genuinely different shape (which syllable, if any, not
    which of a fixed few categories), handled by its own
    ``assign_positional_pitch_accent``/``mark_positional_pitch_accent``
    pair instead."""

    ACCENT_1 = "accent_1"
    """Historically the ex-monosyllabic-shaped member of the contrast --
    Danish stød, Swedish/Norwegian's "acute" accent."""
    ACCENT_2 = "accent_2"
    """Historically the ex-polysyllabic-shaped member -- Danish's plain
    (no-stød) forms, Swedish/Norwegian's "grave" accent."""


class WordAccentSystem(BaseModel, frozen=True):
    """A per-language systemic property, decided once at generation time
    (mirroring ``ToneSystem.enabled`` -- not a per-word roll). ``realization``
    is ``""`` (not this language), ``"glottalization"`` (Danish-style, marked
    with ``core.romanization.WORD_ACCENT_MARK``), ``"pitch"``
    (Swedish/Norwegian-style, marked with one of two ``TONE_DIACRITICS``
    characters reused directly), ``"pitch_and_length"`` (Serbo-Croatian's
    genuine 4-way tone+length contrast, reusing ``WordAccentCategory`` for
    tone only), or ``"positional_pitch_accent"`` (Japanese's own real
    pitch-drop-position system -- structurally different from the other
    three: it marks potentially every syllable, not one, and has no
    "predict a default from shape" step at all, since real accent-kernel
    placement is genuinely lexically arbitrary) -- see
    ``generation.word_accent_gen`` for all four realizations' own
    assign/mark functions. No ``mark()`` method of its own (unlike
    ``ToneSystem``): the four realizations render too differently (a
    non-combining rime-final mark; a combining nucleus diacritic; a
    combining diacritic plus an independent length bit; a full per-
    syllable melody) to share one call shape."""

    enabled: bool = False
    realization: str = ""


class PhonotacticsForce(BaseModel, frozen=True):
    """Explicit, unconditional overrides for a single symbol's own
    positional behavior -- the same "guaranteed regardless of the prompt
    or the normal roll" channel ``core.romanization.OrthographyForce``/
    ``core.script.ScriptTraitsForce`` already give other generation
    stages (see ``core.spec.GenerationSpec``'s own module docstring for
    that channel's general shape). All-empty (the default) is a pure
    no-op -- every normal reference-profile-driven mechanism in
    ``generation/phonology_gen.py`` (``excluded_onset_consonants``,
    ``coda_symbol_multipliers``, ...) still decides everything on its
    own.

    Exists because a symbol's positional tendencies are normally only
    ever curated as a cross-linguistic *fact* about a real named source
    language (Dutch's real /x/ being onset-rare but coda-common, for
    example) -- there's no way to ask for a one-off, purely creative
    positional preference for a symbol a named source language doesn't
    even have (direct user request: a uvular stop added for its own
    sound, with no real Korean/Mongolian precedent for where it should
    sit in a syllable, wanted coda-only and more frequent there)."""

    exclude_onset: tuple[str, ...] = ()
    """Symbols forced out of onset position entirely, merged into (not
    replacing) the normal roll's own ``SyllableStructure.excluded_
    onset_consonants`` -- stronger than any reference-profile bias,
    which only ever nudges a probability, never guarantees exclusion."""
    coda_frequency_multiplier: tuple[tuple[str, float], ...] = ()
    """Per-symbol in-word sampling-weight override for coda position --
    merged into ``SyllableStructure.coda_symbol_multipliers``, replacing
    any existing entry for the same symbol (every other symbol's own
    normally-resolved multiplier is untouched). See that field's own
    docstring for what the multiplier itself means."""
    exclude_clusters: tuple[tuple[str, ...], ...] = ()
    """Specific multi-symbol clusters (onset or coda, pairs/triples/quads
    alike) forced out of the legal candidate pool entirely -- e.g. a
    doubled consonant like ``("p", "p")``/``("t", "t")`` that the normal
    roll (sonority legality, or a matched/attested-cluster pull) would
    otherwise allow. Stronger than any reference-profile bias and
    stronger than ``TraitProfile.identical_consonant_avoidance`` (a soft,
    word-*coinage*-time downweight that never forbids, and only ever
    covers the identical-consonant case specifically) -- this is an
    outright, structural ban on an exact cluster, in either position,
    regardless of source. Exact-tuple matching only, same as
    ``ReferenceLanguageProfile.attested_onset_clusters``: excluding
    ``("p", "p")`` doesn't exclude a longer cluster that merely contains
    it."""
    exclude_consonants: tuple[str, ...] = ()
    """Symbols forced out of the consonant inventory entirely -- e.g. a
    whole ejective series (``("pʼ", "tʼ")``) the user never wants to hear
    at all, not just kept out of onset position (``exclude_onset``) or a
    specific cluster (``exclude_clusters``). Applied as the very last step
    of consonant-inventory selection in ``generate_phonology``, after the
    normal reference-biased roll and the seed words' own ``must_include``
    floor both run -- stronger than either, so a symbol listed here never
    reaches the inventory even if a seed word's own IPA would otherwise
    force it in. Every downstream onset/coda/cluster computation reads the
    already-filtered inventory, so excluding a symbol here also removes it
    from every cluster, pair-restriction, and frequency table that
    mentions it -- no separate bookkeeping needed."""
    exclude_vowels: tuple[str, ...] = ()
    """The vowel-inventory mirror of ``exclude_consonants`` -- symbols
    forced out of the vowel inventory entirely (e.g. a long vowel the
    user wants gone while its short counterpart stays, ``("ɔː",)``).
    Applied the same way, right after vowel-inventory selection, stronger
    than the seed words' own ``must_include`` floor for the same reason."""
    nucleus_frequency_multiplier: tuple[tuple[str, float], ...] = ()
    """The nucleus-position (vowel) mirror of ``coda_frequency_
    multiplier`` -- a per-symbol in-word sampling-weight override merged
    into ``SyllableStructure.nucleus_symbol_multipliers``, replacing
    (not composing with) any existing entry for the same symbol. Useful
    for a purely creative preference no named source language's own
    curated data could justify -- e.g. wanting one particular vowel to
    show up noticeably more often than the normal reference-biased roll
    would give it on its own."""


class PairSubstitution(BaseModel, frozen=True):
    """One concrete cross-syllable trigger pair and its replacement -- e.g.
    real Korean nasalization's /k/+/m/ -> [ŋ]+[m] (``coda="k", onset="m",
    new_coda="ŋ"``). Checked against every adjacent syllable pair's own
    (coda-final, next-onset-initial) symbols by ``generation/word_phonology.
    py``'s ``apply()``; ``new_coda``/``new_onset`` left ``""`` means that
    position is unchanged (only the other one is rewritten)."""
    coda: str
    onset: str
    new_coda: str = ""
    new_onset: str = ""
    delete_onset: bool = False
    """When true, the next syllable's own onset-initial consonant is
    dropped entirely (not rewritten) once this pair matches -- real
    Swedish/Norwegian /r/+dental retroflexion-with-merger, where the
    dental doesn't survive alongside the merged retroflex coda (real
    "kort" [kɔʈ], one consonant, not two). ``new_onset`` is meaningless
    when this is set."""


class BorderRule(BaseModel, frozen=True):
    """One named, holistic cross-syllable-boundary phenomenon that a
    per-symbol, single-neighbor-conditioned romanization rule can't
    express -- real Korean consonant assimilation, Hindi/Bengali inherent-
    vowel deletion. See ``generation/word_phonology.py`` for the engine
    that reads these and ``generation/reference_languages/__init__.py``'s
    ``border_rules`` field for where a curated profile declares its own.

    Exactly one of the four shapes below is populated per rule (the same
    "one flat model, only some fields meaningful together" convention this
    project already uses throughout, e.g. ``allowed_coda_consonants``/
    ``max_coda`` above):

    - **Substitution** (real Korean assimilation; also Swedish/Norwegian
      /r/+dental retroflexion-with-merger via ``PairSubstitution.
      delete_onset``): ``substitutions``, a small set of concrete trigger
      pairs -> replacements, checked at every adjacent syllable boundary.
    - **Nucleus deletion** (real Hindi/Bengali inherent-vowel deletion):
      ``delete_nucleus`` (the vowel that may delete) plus ``delete_if_
      previous_closed``/``delete_if_word_final`` (the conditions under
      which it actually does).
    - **Voicing assimilation** (real Polish/Russian/Serbo-Croatian/Dutch
      regressive obstruent-voicing assimilation): ``voicing_pairs``, a
      natural-class trigger rather than a literal one -- see its own
      docstring.
    - **Vowel-hiatus elision** (real Yoruba First Vowel Elision):
      ``delete_first_vowel_in_hiatus`` plus ``hiatus_elision_exception`` --
      see their own docstrings."""
    substitutions: tuple[PairSubstitution, ...] = ()
    delete_nucleus: str = ""
    delete_if_previous_closed: bool = False
    delete_if_word_final: bool = False
    voicing_pairs: tuple[tuple[str, str], ...] = ()
    """(voiceless, voiced) symbol pairs for a natural-class regressive
    obstruent-voicing-assimilation rule (real Polish/Russian/Serbo-
    Croatian/Dutch): at a cross-syllable boundary, if the coda's own
    symbol is one member of a pair here and the next onset's own symbol
    is a member of any pair here (same list) with the *other* voicing,
    the coda flips to its own paired counterpart -- e.g. real Polish
    "prośba" /ɕ/ -> [ʑ] before voiced /b/, "wódka" /d/ -> [t] before
    voiceless /k/. Deliberately a natural-class trigger (any onset of a
    given voicing), not ``PairSubstitution``'s one-literal-onset shape --
    the real phenomenon fires on any obstruent of a given voicing, not
    one specific symbol, and enumerating every pair against every
    possible triggering onset would blow up combinatorially. Always
    regressive (only the coda changes, never the onset) -- this project
    doesn't model a progressive-assimilation case."""
    delete_first_vowel_in_hiatus: bool = False
    """Real Yoruba First Vowel Elision (Seidl): at a genuine vowel-hiatus
    boundary (this syllable's own coda is empty AND the next syllable's
    own onset is empty -- true V#V contact, not a consonant-mediated
    boundary), this syllable's own nucleus deletes and its own onset (if
    any) carries forward onto the next syllable's nucleus -- real "de
    oko" -> "d'oko" ("to the farm"), "ra ẹja" -> "r'ẹja" ("buy the
    fish"). ``hiatus_elision_exception`` is the one vowel that blocks it
    when it's the *next* syllable's own nucleus."""
    hiatus_elision_exception: str = ""
    """The next-syllable nucleus value that blocks ``delete_first_vowel_
    in_hiatus`` -- real Yoruba /i/ (Seidl's own documented exception)."""
    default_strictness: float = 1.0
    """How reliably this specific real phenomenon actually fires on a word
    that meets its trigger -- a property of the rule itself (real Hindi
    schwa deletion, Korean assimilation, ... are all close to categorical/
    exceptionless in their own real source language), not of the
    generation it ends up in. ``1.0`` (every curated rule's own value
    today) for a real, citable rule that always applies; a future, less
    robust/more variable real phenomenon could curate a lower value here
    instead. ``TraitProfile.syllable_border_strictness`` -- a generation-
    level override, left unset by default -- reads this per rule rather
    than assuming one flat rate for every rule (see its own docstring)."""

    def output_symbols(self) -> frozenset[str]:
        """Every symbol this rule could *write* into a syllable, as opposed to just match --
        used by ``generation.phonology_gen._select_border_rules`` to keep the cross-profile
        lottery (any curated profile's own rule is a candidate for any generated language, not
        just its own matched source) from landing a rule whose own replacement symbol isn't
        actually among *this* generation's own resulting phoneme inventory (a real caught bug:
        e.g. a non-Swedish/Norwegian-sourced language randomly drawing the retroflex-merger rule
        and writing a bare "ʈ" nowhere else in its own consonant set). Deletion-type and hiatus-
        type rules never write a new symbol (they only delete or carry an *existing* one forward),
        so they return an empty set -- always safe regardless of inventory."""
        symbols: set[str] = set()
        for sub in self.substitutions:
            if sub.new_coda:
                symbols.add(sub.new_coda)
            if sub.new_onset and not sub.delete_onset:
                symbols.add(sub.new_onset)
        for voiceless, voiced in self.voicing_pairs:
            symbols.add(voiceless)
            symbols.add(voiced)
        return frozenset(symbols)


class SyllableStructure(BaseModel, frozen=True):
    """A coarse phonotactic template: (onset) nucleus (coda).

    ``max_onset``/``max_coda`` of 0 forbid consonants in that position; 1 allows a
    single consonant; >=2 allows consonant clusters, but only the pairs listed in
    ``allowed_onset_clusters``/``allowed_coda_clusters`` (checked when
    ``max_onset``/``max_coda`` >= 2). ``allowed_coda_consonants=None`` means
    any consonant is allowed as a single coda; a coda profile that restricts
    codas to sonorants (or forbids them, via ``max_coda=0``) is expressed
    with these same fields -- see ``generation/phonology_gen.py``.
    ``excluded_coda_consonants`` layers a further, independent negative
    constraint on the coda's final segment (e.g. devoicing) on top of
    whichever of those coda profiles is otherwise in effect.
    """

    max_onset: int = 1
    max_coda: int = 1
    allowed_onset_clusters: tuple[tuple[str, str], ...] = ()
    allowed_coda_clusters: tuple[tuple[str, str], ...] = ()
    allowed_onset_triples: tuple[tuple[str, str, str], ...] = ()
    """The only 3-consonant onsets (``str``, ``spr``, ``ʃtʁ``): a triple is
    legal only when listed here, and only a strict reference profile lists
    any -- invented languages stay at two."""
    allowed_coda_triples: tuple[tuple[str, str, str], ...] = ()
    """The 3-consonant codas (``mpf``, ``nts``, ``lst``), same rule."""
    allowed_onset_quads: tuple[tuple[str, str, str, str], ...] = ()
    """The only 4-consonant onsets (Russian *fstrʲ-*, Xhosa *mntw-*), same rule."""
    allowed_coda_quads: tuple[tuple[str, str, str, str], ...] = ()
    """The 4-consonant codas (Old Norse *-rstr*, *-mskr*), same rule."""
    excluded_initial_onset_consonants: tuple[str, ...] = ()
    """Symbols that may not open a *word* (its first onset consonant) but may
    open any later syllable: geminates (Finnish *kanssa* is ``kan`` + ``sː``)
    and Basque ``ɾ``. Unlike ``excluded_onset_consonants`` this is checked only
    on the word-initial syllable (``is_valid_syllable(..., initial=True)``)."""
    allowed_coda_consonants: tuple[str, ...] | None = None  # None = any consonant
    excluded_coda_consonants: tuple[str, ...] = ()
    """Symbols that can never be the *final* segment of a coda (single or
    cluster) -- e.g. voiced obstruents for a language with final-obstruent-
    devoicing phonotactics (real Dutch/German/Russian). Orthogonal to
    ``allowed_coda_consonants``: that's a positive whitelist (``None`` =
    unrestricted, or the sonorant-only coda profile's set); this is a
    negative constraint layered on top, checked independently -- see
    ``generation/phonology_gen.py``."""
    excluded_final_coda_consonants: tuple[str, ...] = ()
    """Symbols barred as the final segment of the *word-final* syllable's
    coda only -- final-obstruent devoicing (real Dutch/German/Russian/Polish
    /d/ is fine in ``Russian`` *sadnik* medially, never at the end of a word).
    ``is_valid_syllable(..., final=True)`` checks this on top of
    ``excluded_coda_consonants``, which applies everywhere."""
    excluded_onset_consonants: tuple[str, ...] = ()
    """Symbols that can never appear in an onset at all (single or as
    part of a cluster) -- e.g. /ŋ/ in real German/English, which is
    coda/medial only. The onset-side mirror of ``excluded_coda_consonants``,
    but checked against every onset position (not just one edge), since a
    genuinely onset-illegal consonant is illegal anywhere in the onset,
    not just word-initially. Only populated when a matched
    ``source_language_strictness`` > 0 -- see ``generation/phonology_gen.py``."""
    allowed_onset_nucleus_pairs: tuple[tuple[str, str], ...] | None = None
    """Whitelist mode for onset+nucleus co-occurrence: ``None`` means
    unrestricted (today's default); when set, a syllable's
    ``(onset[-1], nucleus)`` pair must be in this set -- e.g. a
    Mandarin-style small syllabary. Mirrors ``allowed_coda_consonants``'s
    own ``None``-means-unrestricted convention. See
    ``generation/phonology_gen.py``."""
    excluded_onset_nucleus_pairs: tuple[tuple[str, str], ...] = ()
    """Blacklist mode for onset+nucleus co-occurrence: a syllable's
    ``(onset[-1], nucleus)`` pair may never be one of these -- e.g. real
    English's "dw-"/"tw-"/"kw-" never precede a rounded vowel. Layered
    independently on top of ``allowed_onset_nucleus_pairs`` (checked
    regardless of whether that's set), same relationship
    ``excluded_coda_consonants`` has to ``allowed_coda_consonants``."""
    allowed_nucleus_coda_pairs: tuple[tuple[str, str], ...] | None = None
    """Whitelist mode for nucleus+coda co-occurrence: ``None`` means
    unrestricted (today's default); when set, a syllable's
    ``(nucleus, coda[0])`` pair must be in this set. The coda-side mirror
    of ``allowed_onset_nucleus_pairs``. See ``generation/phonology_gen.py``."""
    excluded_nucleus_coda_pairs: tuple[tuple[str, str], ...] = ()
    """Blacklist mode for nucleus+coda co-occurrence: a syllable's
    ``(nucleus, coda[0])`` pair may never be one of these -- e.g. real
    English /ŋ/ only closes a syllable after a lax/checked vowel (sing,
    sung, hang), never a tense vowel or diphthong. Layered independently
    on top of ``allowed_nucleus_coda_pairs``, same relationship
    ``excluded_onset_nucleus_pairs`` has to ``allowed_onset_nucleus_pairs``."""
    allowed_coda_onset_boundary_pairs: tuple[tuple[str, str], ...] | None = None
    """Whitelist mode for the cross-syllable boundary: ``None`` means
    unrestricted; when set, a word-internal ``(previous syllable's final
    coda consonant, next syllable's first onset consonant)`` pair must be
    in this set. Checked by ``is_valid_boundary``, not
    ``is_valid_syllable`` -- it spans two syllables, so a single
    syllable's own validity can't express it. See
    ``generation/word_builder.py``."""
    excluded_coda_onset_boundary_pairs: tuple[tuple[str, str], ...] = ()
    """Blacklist mode for the cross-syllable boundary: a
    ``(prev coda final, next onset initial)`` pair may never be one of
    these. Layered independently on top of
    ``allowed_coda_onset_boundary_pairs``, same relationship the other
    excluded/allowed pair fields have to each other."""
    onset_symbol_multipliers: tuple[tuple[str, float], ...] = ()
    """In-word sampling-frequency realism: a multiplier on top of each
    onset consonant's own ``Consonant.prevalence`` (not a replacement --
    a symbol absent from this table keeps its plain ``prevalence``
    unchanged, multiplier ``1.0``). Distinct from every restriction field
    above, which governs whether a symbol can appear at all; this
    governs how often it does once it's legal there, which varies by
    language *and*, independently, by position for the very same symbol
    (real Dutch ``/x/`` is a rare onset but one of the most common
    codas -- see ``coda_symbol_multipliers``). See
    ``generation/phonology_gen.py``'s ``_resolve_position_multipliers``
    and ``generation/word_builder.py``'s ``weighted_choice``."""
    nucleus_symbol_multipliers: tuple[tuple[str, float], ...] = ()
    """The nucleus-position mirror of ``onset_symbol_multipliers``."""
    coda_symbol_multipliers: tuple[tuple[str, float], ...] = ()
    """The coda-position mirror of ``onset_symbol_multipliers``."""
    onset_cluster_multipliers: tuple[tuple[tuple[str, ...], float], ...] = ()
    """Roadmap section 2's "Identity" level, the cluster-level mirror of
    ``onset_symbol_multipliers``: a multiplier on top of a candidate
    onset cluster's own weight (itself the product of its members'
    individual prevalence/multipliers -- see ``generation/word_builder.
    py``'s ``_realization_weight``), from how often that *whole cluster* is
    actually used in the matched source language(s)' real vocabulary
    (``generation/reference_languages/cluster_mining.py``, mined data,
    not a hand-curated profile field). A cluster absent from this table
    keeps its existing weight unchanged (multiplier ``1.0``) -- unlike
    ``onset_symbol_multipliers``, this does not replace or compose with
    per-symbol prevalence, it is purely about the pair/triple/quad's own
    identity (real "st" and "sk" get the same weight without this, even
    where real "st" is far commoner, since each symbol's own prevalence
    is all ``_realization_weight`` otherwise has to go on)."""
    coda_cluster_multipliers: tuple[tuple[tuple[str, ...], float], ...] = ()
    """The coda-position mirror of ``onset_cluster_multipliers``."""
    vowel_harmony: bool = False
    """Backness (front/back) vowel harmony -- see
    ``generation/word_builder.py``'s ``build_word``."""
    border_rules: tuple[BorderRule, ...] = ()
    """This language's own resolved set of syllable-border phenomena --
    already decided once, by ``generation/phonology_gen.py``'s own rule
    lottery over the full curated ``reference_languages`` rule pool (not
    just this generation's own matched source(s), see its own docstring
    for why), not re-derived per word. Read directly by ``generation/
    word_builder.py``'s ``build_word``, each rule gated by its own
    independent per-word roll against ``syllable_border_strictness``, then
    handed to ``generation/word_phonology.py``'s ``apply()``."""

    def is_valid_syllable(
        self, onset: tuple[str, ...], nucleus: str, coda: tuple[str, ...], final: bool = False,
        initial: bool = False,
    ) -> bool:
        """``final``: this is the word's last syllable, so the word-final-only
        coda restriction applies too; ``initial``: its first, so the
        word-initial-only onset restriction does."""
        if initial and onset and onset[0] in self.excluded_initial_onset_consonants:
            return False
        if len(onset) > self._longest(self.max_onset, self.allowed_onset_triples, self.allowed_onset_quads):
            return False
        if len(onset) == 2 and onset not in self.allowed_onset_clusters:
            return False
        if len(onset) == 3 and onset not in self.allowed_onset_triples:
            return False
        if len(onset) == 4 and onset not in self.allowed_onset_quads:
            return False
        if len(onset) > 4:
            return False
        if any(c in self.excluded_onset_consonants for c in onset):
            return False
        if onset:
            pair = (onset[-1], nucleus)
            if self.allowed_onset_nucleus_pairs is not None and pair not in self.allowed_onset_nucleus_pairs:
                return False
            if pair in self.excluded_onset_nucleus_pairs:
                return False
        if len(coda) > self._longest(self.max_coda, self.allowed_coda_triples, self.allowed_coda_quads):
            return False
        if len(coda) == 2 and coda not in self.allowed_coda_clusters:
            return False
        if len(coda) == 3 and coda not in self.allowed_coda_triples:
            return False
        if len(coda) == 4 and coda not in self.allowed_coda_quads:
            return False
        if len(coda) > 4:
            return False
        if (
            self.allowed_coda_consonants is not None
            and len(coda) == 1
            and coda[0] not in self.allowed_coda_consonants
        ):
            return False
        if coda and coda[-1] in self.excluded_coda_consonants:
            return False
        if final and coda and coda[-1] in self.excluded_final_coda_consonants:
            return False
        if coda:
            nucleus_coda_pair = (nucleus, coda[0])
            if self.allowed_nucleus_coda_pairs is not None and nucleus_coda_pair not in self.allowed_nucleus_coda_pairs:
                return False
            if nucleus_coda_pair in self.excluded_nucleus_coda_pairs:
                return False
        return True

    @staticmethod
    def _longest(limit: int, triples: tuple, quads: tuple) -> int:
        if limit < 2:
            return limit
        return 4 if quads else 3 if triples else limit

    def is_valid_boundary(self, prev_coda_final: str | None, next_onset_initial: str | None) -> bool:
        """Whether a word-internal syllable boundary is legal: the pair
        formed by the previous syllable's final coda consonant and the
        next syllable's first onset consonant. Always ``True`` when either
        side is absent (word start, or either syllable lacks that
        position) -- this only ever restricts a genuine coda-then-onset
        adjacency, never a vowel-adjacent hiatus."""
        if prev_coda_final is None or next_onset_initial is None:
            return True
        pair = (prev_coda_final, next_onset_initial)
        if self.allowed_coda_onset_boundary_pairs is not None and pair not in self.allowed_coda_onset_boundary_pairs:
            return False
        if pair in self.excluded_coda_onset_boundary_pairs:
            return False
        return True
