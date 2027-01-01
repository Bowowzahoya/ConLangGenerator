"""Deterministic romanization-rule generation.

Every generated scheme is built from five *independent* axes -- how an
exotic sound gets spelled (``ExoticSymbolStyle``: digraph, diacritic, or
monoletter), how vowel length is marked (``VowelLengthStrategy``: none,
doubling, macron, colon, or English-style trailing silent-e), whether a
short vowel doubles the following onset consonant (a bool), how tone
surfaces (``ToneMarkingStrategy``: inline diacritic, postposed
digit/letter, or unmarked), and whether/how two adjacent syllables get a
separator when the first ends in a vowel and the second begins with one
(``SyllableBoundaryMarker``: none, apostrophe, or hyphen -- Pinyin's own
real "Xi'an" vs. "Xian" rule) -- see ``core.romanization.OrthographyCategory``.
``_CATEGORIES`` holds a handful of named *anchor* instances for real,
attested combinations (``germanic-doubling-style``, ``wade-giles-style``,
``pinyin-style``, ``silent-e-style``, etc.), but nothing restricts a
generated language to one of those bundles: absent a force or a
reference-profile/prompt match, ``_roll_independent_axes`` picks each axis
on its own, so combinations no single anchor has (Dutch/German-style
doubling *with* Wade-Giles-style tone digits, say) are freely reachable.
The winning category is applied consistently across the whole phoneme
inventory, so the result reads as one coherent "vibe" rather than a random
mix, and every one of its axes is logged onto the built scheme (
``category_name``/``tone_strategy``/``tone_markers``/
``vowel_length_strategy``/``short_vowel_consonant_doubling``/
``exotic_symbol_style``/``syllable_boundary_marker``) so it's fully
visible in a saved language's ``romanization.yaml``.

Three things can steer *which* category a language lands on, in
increasing order of certainty:

- When ``source_languages`` matches a profile in ``reference_languages``,
  its own hand-curated ``orthography`` rules blend in probabilistically
  per symbol (e.g. a language biased toward Dutch is likely, not certain,
  to spell /u/ as "oe"), and, if the profile declares one, its
  ``orthography_category`` gets one probabilistic shot at winning the
  whole-scheme category roll (Dutch's own profile leans toward
  "germanic-doubling-style"). ``TraitProfile.source_language_strictness``
  pulls every one of those probabilistic shots toward certainty (see
  ``_strict_weight``) -- a no-op at its default ``0.0``, full hard
  restriction at ``1.0``.
- ``requested_orthography_style`` -- a name the prompt classifier
  extracted directly from the user's wording (e.g. "mark tone with
  numbers, Wade-Giles style") -- gets the same kind of probabilistic shot,
  after any reference-profile match.
- ``forced_orthography`` (an ``OrthographyForce``) is the unconditional
  channel: ``style`` picks a named anchor outright, no ``rng`` involved;
  any other field on it overrides *just that one axis* on top of whatever
  ``style``/the roll/the bias produced, so forced axes compose freely
  (``OrthographyForce(style="germanic-doubling-style",
  tone_strategy=POSTPOSED_DIGIT)`` combines two different anchors' axes on
  purpose). This is the "for testing, or when you want a specific style"
  channel -- same spirit as ``core.spec.GenerationSpec.force_tonal``, a
  guarantee rather than a lean.

For a symbol *not* covered by any matched profile's curated rules, the
fallback still tries to stay in the family: ``_rules_for_symbol`` prefers
a matched reference profile's own *named-anchor* exotic-symbol table
(e.g. a Dutch-biased language still leans digraph -- "sch", "ch" -- for an
uncurated exotic sound, not whatever the independently-resolved whole-
scheme category happens to use) over the scheme's own flat fallback,
which only applies when no active contact language has any convention for
that symbol at all -- see ``_rules_for_symbol``'s own docstring for the
full priority order.

A reference profile's orthography can define more than one rule for the
same symbol, conditioned via ``core.romanization.RomanizationRule``'s
``following``/``preceding`` tags (e.g. Dutch spells a long vowel with a
doubled letter in a closed syllable but a single letter in an open one --
"vuur" vs. "vuren"; Mandarin pinyin spells /y/ as "u" instead of "ü"
specifically after j/q/x/y); when the reference roll succeeds, *every*
variant for that symbol is carried over, not just one, so the context
distinction survives into the built scheme. A category's own
``vowel_length_strategy``/``short_vowel_consonant_doubling`` axes are
realized the same way, but *generated* against the actual inventory
rather than hand-curated -- see ``_generate_length_rules``/
``_generate_doubling_rules``. ``PhonemeInventory``-derived
``vowel_symbols``/``legal_onset_clusters``/``vowel_backness``/
``vowel_length`` are attached to every scheme this module builds so
``RomanizationScheme.apply()`` can actually resolve that context -- see
its own docstring.

``evolve_romanization()`` is the equivalent for an already-generated
language undergoing sound change (``generation/sound_change.py``): spelling
inertia plus rare, discrete reform and gradual orthography-only drift,
decided per *symbol* so every word sharing a symbol stays consistent --
see its own docstring. It reconstructs and carries forward the base
scheme's own category exactly (``_category_from_scheme``, reading the
axis fields the scheme already stores directly -- never an approximation)
rather than rolling a fresh one or re-consulting reference-language bias,
so a language's orthographic "family" doesn't randomly flip mid-evolution.
``forced_orthography`` is still honored, though -- a deliberate,
user-triggered whole-scheme reform (unlike the *automatic* probabilistic
reform noted as unmodeled in ``architecture/OVERVIEW.md``'s known
limitations).
"""

from __future__ import annotations

import random
import unicodedata
from collections.abc import Callable

from conlang_generator.core.lexicon import PartOfSpeech
from conlang_generator.core.phonology import TONE_DIACRITICS, Consonant, PhonemeInventory, ToneLevel, Vowel
from conlang_generator.core.romanization import (
    ExoticSymbolStyle,
    GrammaticalSpelling,
    JointSpelling,
    MuteSuffixRule,
    OrthographyCategory,
    OrthographyForce,
    PunctuationStyle,
    RomanizationRule,
    RomanizationScheme,
    SyllableBoundaryMarker,
    ToneMarkingStrategy,
    VowelLengthStrategy,
)
from conlang_generator.core.spec import SeedExample
from conlang_generator.generation import ipa_tokenizer, phoneme_fit, sonority
from conlang_generator.generation.reference_languages import ReferenceLanguageProfile, match_profiles_weighted
from conlang_generator.generation.trait_bias import biased_probability

_EJECTIVE_SPELLING_MARKS = ("'", "’")  # ascii apostrophe, right single quote

_DIGRAPH_TABLE: dict[str, str] = {
    "ʃ": "sh", "ʒ": "zh", "tʃ": "ch", "dʒ": "j", "ŋ": "ng",
    "x": "kh", "χ": "kh", "ʔ": "'", "ɾ": "r", "j": "y",
    "pʼ": "p'", "tʼ": "t'", "kʼ": "k'",
    "ɛ": "e", "ɔ": "o", "ə": "e", "ɨ": "y",
    # Retroflex, uvular, palatal, pharyngeal, dental, click, and implosive
    # series, plus the near-close/open vowels -- no symbol in
    # phonology_gen.py's shared pool should fall through to a raw IPA
    # glyph. ASCII-only, per this style's own promise.
    "ʈ": "tr", "ɖ": "dr", "ɟ": "gy", "ɢ": "gg", "ʁ": "rh",
    "ɳ": "nr", "ɲ": "ny", "ʂ": "sr", "ʐ": "zr", "ɬ": "lh",
    # Real Tamil /ɻ/'s own popular informal transliteration (Tamizh).
    "ɻ": "zh",
    "ħ": "hh", "ʕ": "3", "θ": "th", "ð": "dh", "ç": "hy", "ʝ": "jh",
    # Epiglottal fricatives -- "further back" than the pharyngeals just
    # above, so this extends each of their own digraphs with a trailing
    # "q" marker rather than inventing an unrelated spelling.
    "ʜ": "hq", "ʢ": "3q",
    "ǀ": "c", "ǃ": "q", "ǂ": "tc", "ǁ": "xh",
    # The bilabial click -- no real click-language romanization exists
    # for this, the rarest of the 5 places (see phonology_gen.py's own
    # comment), so this picks a free 2-letter code in the same style as
    # the 4 real ones just above/below.
    "ʘ": "pc",
    # Real Zulu's own click-accompaniment series -- aspirated follows
    # this table's own base-click letter + capital-H aspiration suffix
    # (the same pʰ/tʰ/kʰ -> pH/tH/kH convention just below); voiced/
    # breathy and nasalized follow the real Nguni gc/gq/gx and nc/nq/nx
    # conventions curated directly in zulu.yaml, generalized here as a
    # g-/n- prefix on this table's own base-click letter.
    "ǀʰ": "cH", "ǃʰ": "qH", "ǁʰ": "xhH", "ʘʰ": "pcH",
    "gǀ": "gc", "gǃ": "gq", "gǁ": "gxh", "gʘ": "gpc",
    "ŋǀ": "nc", "ŋǃ": "nq", "ŋǁ": "nxh", "ŋʘ": "npc",
    # Real Nama's own 4th click place (ǂ, "tc" -- see the bare-click
    # entry above) plus its own independent aspirated/nasalized/
    # glottalized accompaniment stacking (unlike Zulu's own separate
    # voiced/breathy "depressor" series, absent from Nama -- see
    # phonology_gen.py's own comment on this series). Glottalized
    # ("ejective", the closest existing trait) follows the same trailing
    # apostrophe convention pʼ/tʼ/kʼ already use.
    "ǂʰ": "tcH", "ŋǂ": "ntc",
    "ŋǀʰ": "ncH", "ŋǃʰ": "nqH", "ŋǁʰ": "nxhH", "ŋǂʰ": "ntcH",
    "ŋǀʼ": "nc'", "ŋǃʼ": "nq'", "ŋǁʼ": "nxh'", "ŋǂʼ": "ntc'",
    # Real Swahili's own prenasalized velar stop and real Yoruba's own
    # labial-velar stop -- both already spell exactly this way in their
    # real native orthographies (see swahili.yaml/yoruba.yaml).
    "ŋg": "ng", "gb": "gb",
    "ɓ": "bh", "ɗ": "d'", "ʄ": "j'", "ɠ": "gh",
    # Completes the real 5-place implosive series -- "q" already denotes
    # uvular elsewhere in this table, so this reuses the ɗ/ʄ apostrophe
    # convention on that same base letter.
    "ʛ": "q'",
    "ɪ": "i", "ʊ": "u", "æ": "ae", "ɐ": "uh", "ɑ": "aa", "ø": "eu", "œ": "ue",
    # Secondary articulations (aspiration, pharyngealization/"emphatics")
    # and phonemic vowel length. "ph"/"th"/"kh" (the standard aspiration
    # digraph) and doubled letters (the standard length digraph) are
    # already spoken for by θ/x-χ and ɑ respectively in this table, so
    # aspiration uses a capital-H marker instead, length a literal colon
    # (a common ASCII stand-in for IPA's own "ː"), and emphatics the real
    # Arabizi (informal Arabic chat) numeral convention -- ط=6, ص=9,
    # ض=9', ظ=6'.
    "ɣ": "gh", "pʰ": "pH", "tʰ": "tH", "kʰ": "kH", "tsʰ": "tsH",
    "tˤ": "6", "dˤ": "9'", "sˤ": "9", "ðˤ": "6'",
    # Velar approximant -- "gh" is already spoken for twice over (ɣ and
    # ɠ above), so this gets its own free digraph instead of a third
    # collision.
    "ɰ": "wh",
    # Labiodental nasal -- a labiodental mnemonic on the existing
    # labiodental-fricative-style "f" letter.
    "ɱ": "mf",
    # Reference-only series (real-word support): bilabial/alveolo-palatal/
    # glottal fricatives, retroflex completion, emphatic z/l.
    "β": "bh", "ɸ": "fh", "ɕ": "sy", "ʑ": "zy", "ɦ": "hj", "ʋ": "vh", "ɥ": "wy", "ɴ": "nq",
    "ɭ": "lr", "ɽ": "rd", "ɽʱ": "rdH", "ʈʂ": "tsr", "ʈʂʰ": "tsrH", "ɖʐ": "dzr",
    "zˤ": "9z", "lˤ": "6l",
    "aː": "a:", "iː": "i:", "uː": "u:", "eː": "e:", "oː": "o:",
    # Palatalization: a trailing "y" (Hungarian's own real ny/ty digraphs
    # use exactly this convention). Gemination: no marking convention in
    # this style by default -- these are the *flat fallback* spellings
    # (plain letter, length lost) a `consonant_gemination_marked=False`
    # category actually renders; `_generate_gemination_rules` overrides
    # them with the doubled letter when that axis is on.
    "tʲ": "ty", "dʲ": "dy", "nʲ": "ny", "lʲ": "ly",
    # Real Russian's much broader palatalization series (see
    # phonology_gen.py's own extended `_PALATALIZED_GROUP`) -- same
    # trailing-"y" convention as the original four above.
    "pʲ": "py", "bʲ": "by", "mʲ": "my", "fʲ": "fy", "vʲ": "vy",
    "sʲ": "sy", "zʲ": "zy", "kʲ": "ky", "xʲ": "xy", "rʲ": "ry", "gʲ": "gy",
    # Velarized ("dark") l -- no real Russian romanization scheme marks
    # this distinctly from plain л, so it spells the same as the already-
    # unmarked plain "l" this style falls back to by default.
    "ɫ": "l",
    # Long alveolo-palatal fricative (щ) -- the real, common BGN/PCGN-style
    # digraph.
    "ɕː": "shch",
    # Real Serbo-Croatian syllabic /r/ (vrt, trg, Krk) -- spelled
    # identically to consonantal /r/ in every real orthography, no
    # special marking in any style.
    "r̩": "r",
    # Rhotacized schwa: this style's own existing "ə" -> "e" spelling plus
    # a trailing "r", the same additive-suffix idiom vowel length/nasal-
    # ization already use elsewhere in this table. Real Mandarin syllabic
    # /ɻ̩/ (儿/二) deliberately reuses the exact same "er" spelling --
    # real Hanyu Pinyin already spells 儿/二 "er" itself, and the two
    # sounds really are the same "er" quality one way or another, the
    # same "shallow styles accept some collisions" precedent ʃ/ʂ/ɕ's own
    # merge in the monoletter style below already has.
    "ɚ": "er", "ɻ̩": "er",
    "kː": "k", "tː": "t", "pː": "p", "sː": "s", "nː": "n", "lː": "l",
    # Diphthongs -- "ai"/"au"/"ei" need no entry at all (already plain
    # ASCII, so the identity fallback already spells them correctly); the
    # rest reuse this style's own existing rendering of their non-ASCII
    # component, for consistency, except "œy" (Dutch "ui"), hand-picked
    # as the real, unambiguous spelling rather than composed from œ/y's
    # own separate mappings (which would give an unrecognizable result).
    "ɔi": "oi", "ɛi": "ei", "œy": "ui",
    # Nasalized vowels (Portuguese/French/Hindi-style): trailing "n",
    # the common ASCII stand-in for a nasalization mark.
    "ã": "an", "ẽ": "en", "ĩ": "in", "õ": "on", "ũ": "un",
    # Real Yoruba's own open-mid nasal vowels -- distinct spellings from
    # ẽ/õ above (already taken), reusing this table's own "ae"/"ao"-style
    # open-mid vowel spelling plus the same trailing-n convention.
    "ɛ̃": "aen", "ɔ̃": "aon",
    # Breathy/murmured voice (Hindi's own 4th stop series): "bh"/"gh"
    # already denote the implosives ɓ/ɠ above in this style -- a
    # deliberate, documented merge (same "shallow styles accept some
    # collisions" precedent ʃ/ʂ/ɕ already uses in monoletter style below),
    # not an oversight, and also the *authentic* Hindi spelling.
    "bʱ": "bh", "dʱ": "dh", "gʱ": "gh",
    # Nahuatl's own /tɬ/ -- "tl" is its real, common ASCII rendering
    # (literally how "Nahuatl" itself is spelled).
    "tɬ": "tl",
    # Pre-aspiration (Icelandic-style): h-*prefix*, contrasting post-
    # aspiration's own capital-H *suffix* just above.
    "ʰp": "hp", "ʰt": "ht", "ʰk": "hk",
    # Turkish's own dotless-ı vowel -- merges with plain /i/ in this
    # ASCII-only style (diacritic style below uses the real letter).
    "ɯ": "i",
    # Plain alveolar affricate (real Hungarian/Polish "c"/"dz") -- both
    # letters spelled plain, no digraph tradition needed since they're
    # already unambiguous.
    "ts": "ts", "dz": "dz",
    # Alveolo-palatal affricate (real Polish "ć"/"dź") -- trailing "y"
    # palatalization, the same convention this table already uses for
    # tʲ/dʲ above.
    "tɕ": "tsy", "dʑ": "dzy",
    # Real Thai's own aspirated palatal affricate -- tɕ's own digraph
    # ("tsy") plus the same capital-H aspiration suffix pʰ/tʰ/kʰ/tsʰ
    # already use above.
    "tɕʰ": "tsyH",
    # Long front-rounded/long-æ vowels -- each existing short symbol's
    # own digraph value (see above: "ae", "eu") plus the same trailing
    # colon aː/iː/etc. already use for length.
    "æː": "ae:", "øː": "eu:", "yː": "y:",
    # Real Thai's own close-mid back unrounded vowel -- "oe" happens to
    # also be the real RTGS spelling, though this table's own entry is
    # just the generic ASCII fallback (Thai's own profile curates this
    # directly rather than relying on it).
    "ɤ": "oe",
    # Thai's own remaining long-vowel qualities -- deliberately distinct
    # combinations rather than each short counterpart's own digraph value
    # plus colon (which would collide with the existing eː/oː/iː entries
    # above), unlike the plain formula the other long vowels in this
    # table use.
    "ɛː": "ea:", "ɔː": "au:", "ɯː": "ii:", "ɤː": "oe:",
    # Real Navajo's own ejective affricate series (see phonology_gen.py) --
    # same trailing-apostrophe ejective convention pʼ/tʼ/kʼ already use,
    # on this table's own existing plain-affricate bases (tl/ch/ts).
    "tɬʼ": "tl'", "tsʼ": "ts'", "tʃʼ": "ch'",
    # Real Basque's own apical/laminal sibilant contrast -- this table's
    # generic fallback leans on the real Basque orthographic convention
    # itself (s -> apical, z -> laminal, ts/tz for the affricates), which
    # basque.yaml's own curated orthography also uses directly.
    "s̺": "s", "s̻": "z", "t̺s̺": "ts", "t̻s̻": "tz",
    # Real Sanskrit's own breathy palatal affricate, completing bʱ/dʱ/gʱ's
    # own capital-H aspiration-adjacent marker above -- "jh" happens to
    # also be the real Devanagari-derived romanization, and collides with
    # ʝ's own "jh" above the same deliberate way bʱ/dʱ/gʱ already collide
    # with the implosives.
    "dʒʱ": "jh",
    # Real Khmer's own long vowels and diphthongs not already covered
    # above (see phonology_gen.py) -- ɨː/ɑː follow the same trailing-
    # colon length convention as every other long vowel in this table;
    # the diphthongs compose from each component vowel's own existing
    # digraph value in this table (ə -> e, ɨ -> y), hand-adjusted only
    # where that composition would collide with an existing entry (oə,
    # aə). "ao" needs no entry -- already plain ASCII, like ai/au/ei.
    "ɨː": "y:", "ɑː": "aa:",
    "iə": "ie", "ɨə": "ye", "uə": "ue", "eə": "ee", "oə": "ou",
    "aə": "ea", "əɨ": "ey", "aɨ": "ay",
    # Real Navajo's own long nasal vowels -- nasalization's trailing "n"
    # (ã -> an above) plus length's trailing colon, composed the same
    # additive way tɕʰ stacks palatalization and aspiration above.
    "ãː": "an:", "ẽː": "en:", "ĩː": "in:", "õː": "on:",
    # Real Navajo's own aspirated postalveolar/lateral affricates --
    # tʃ/tɬ's own base digraph plus the same capital-H aspiration suffix
    # pʰ/tʰ/kʰ/tsʰ already use.
    "tʃʰ": "chH", "tɬʰ": "tlH",
    # Real Sanskrit's own aspirated/breathy retroflex stops, completing
    # ʈ/ɖ's own tr/dr digraph base with the same capital-H aspiration
    # suffix and bh/dh/gh-style breathy digraph this table already uses.
    "ʈʰ": "trH", "ɖʱ": "drh",
    # Real Welsh's own voiceless trill -- its own real spelling.
    "r̥": "rh",
    # Real palatal lateral approximant -- the real Spanish/Basque "ll"
    # digraph (also Portuguese "lh", but "ll" is the more cross-
    # linguistically recognizable choice for this style's own generic
    # fallback).
    "ʎ": "ll",
}
_DIACRITIC_TABLE: dict[str, str] = {
    "ʃ": "š", "ʒ": "ž", "tʃ": "č", "dʒ": "ǯ", "ŋ": "ṅ",
    "x": "ḥ", "χ": "ḥ", "ʔ": "’", "ɾ": "r", "j": "y",
    "pʼ": "p̓", "tʼ": "t̓", "kʼ": "k̓",
    "ɛ": "ë", "ɔ": "ö", "ə": "ě", "ɨ": "ï",
    # Same coverage as the digraph style above, using Latin-Extended
    # letters and real transliteration conventions where one exists (ɲ->ň,
    # ʕ->ʿ). Clicks have no diacritic tradition in any real orthography, so
    # they reuse the same plain-letter convention as the digraph style.
    "ʈ": "ṭ", "ɖ": "ḍ", "ɟ": "ď", "ɢ": "ġ", "ʁ": "ř",
    "ɳ": "ṇ", "ɲ": "ň", "ʂ": "ṣ", "ʐ": "ẓ", "ɬ": "ł",
    # Real ISO 15919/scholarly Tamil transliteration for /ɻ/ (ழ) -- the
    # same retroflex dot-under convention ʈ/ɖ/ɳ above already use.
    "ɻ": "ḻ",
    "ħ": "ḫ", "ʕ": "ʿ", "θ": "ŧ", "ð": "đ", "ç": "ç", "ʝ": "ĵ",
    # Epiglottal fricatives -- the pharyngeals' own ḫ/ʿ plus a combining
    # dot below, the same "already-Latin-Extended base plus one more
    # combining mark" composition the long-Khmer-vowel entries below
    # already use.
    "ʜ": "ḫ̣", "ʢ": "ʿ̣",
    "ǀ": "c", "ǃ": "q", "ǂ": "tc", "ǁ": "xh",
    # The bilabial click -- same free 2-letter code as the digraph style
    # above (clicks share one plain-letter convention across both
    # styles, per this table's own header comment).
    "ʘ": "pc",
    # Same real Zulu click-accompaniment conventions as the digraph
    # table above, using this table's own aspiration-modifier-letter (ʰ)
    # treatment instead of a capital H.
    "ǀʰ": "cʰ", "ǃʰ": "qʰ", "ǁʰ": "xhʰ", "ʘʰ": "pcʰ",
    "gǀ": "gc", "gǃ": "gq", "gǁ": "gxh", "gʘ": "gpc",
    "ŋǀ": "nc", "ŋǃ": "nq", "ŋǁ": "nxh", "ŋʘ": "npc",
    # Real Nama's own 4th click place and independent aspirated/
    # nasalized/glottalized accompaniment stacking -- same reasoning as
    # the digraph table's own equivalent comment above. Glottalized
    # ("ejective") reuses this table's own combining-ejective-mark
    # convention (pʼ -> p̓ above).
    "ǂʰ": "tcʰ", "ŋǂ": "ntc",
    "ŋǀʰ": "ncʰ", "ŋǃʰ": "nqʰ", "ŋǁʰ": "nxhʰ", "ŋǂʰ": "ntcʰ",
    "ŋǀʼ": "nc̓", "ŋǃʼ": "nq̓", "ŋǁʼ": "nxh̓", "ŋǂʼ": "ntc̓",
    "ŋg": "ṅg", "gb": "gb",
    "ɓ": "bh", "ɗ": "dh", "ʄ": "jh", "ɠ": "gh",
    # Completes the real 5-place implosive series, this table's own
    # h-suffix convention on "q" (already this table's own uvular letter,
    # see ɢ/ʁ above).
    "ʛ": "qh",
    "ɪ": "i", "ʊ": "u", "æ": "æ", "ɐ": "ă", "ɑ": "ȧ", "ø": "ø", "œ": "œ",
    # ɣ reuses Turkish "ğ" (a historically velar-fricative-derived sound in
    # that language) -- ɢ already has "ġ" above, so this stays distinct.
    # Aspiration and pharyngealization keep their own IPA modifier letters
    # (ʰ, ˤ) as their diacritic-style spelling -- both are already
    # legitimate Latin-adjacent modifier letters, not exotic additions, and
    # this avoids colliding with the retroflex series' ṭ/ḍ/ṣ/ẓ above. Long
    # vowels use the standard scholarly macron convention (ā ī ū ē ō --
    # Latin, Japanese romaji, Hawaiian, Arabic transliteration all use this).
    "ɣ": "ğ", "pʰ": "pʰ", "tʰ": "tʰ", "kʰ": "kʰ", "tsʰ": "tsʰ",
    "tˤ": "tˤ", "dˤ": "dˤ", "sˤ": "sˤ", "ðˤ": "ðˤ",
    # Velar approximant -- "ğ" (ɣ) and "ġ" (ɢ, see above) are both
    # already taken, so this gets its own real, distinct Latin-Extended
    # letter (g with stroke, U+01E5) instead of a third g-diacritic.
    "ɰ": "ǥ",
    # Labiodental nasal -- the retroflex series' own dot-under convention
    # (ɳ -> ṇ above), on "m" instead.
    "ɱ": "ṃ",
    "β": "ƀ", "ɸ": "ḟ", "ɕ": "ś", "ʑ": "ź", "ɦ": "ḩ", "ʋ": "ṽ", "ɥ": "ẅ", "ɴ": "ṅ",
    "ɭ": "ḷ", "ɽ": "ṛ", "ɽʱ": "ṛʰ", "ʈʂ": "ṭṣ", "ʈʂʰ": "ṭṣʰ", "ɖʐ": "ḍẓ",
    "zˤ": "zˤ", "lˤ": "lˤ",
    "aː": "ā", "iː": "ī", "uː": "ū", "eː": "ē", "oː": "ō",
    # Palatalization keeps its own IPA modifier letter (ʲ) as-is, same
    # treatment aspiration/pharyngealization's modifier letters already
    # got. Gemination fallback (see the digraph table's own comment).
    "tʲ": "tʲ", "dʲ": "dʲ", "nʲ": "nʲ", "lʲ": "lʲ",
    # Real Russian's much broader palatalization series -- same identity
    # IPA-modifier-letter treatment as the original four above.
    "pʲ": "pʲ", "bʲ": "bʲ", "mʲ": "mʲ", "fʲ": "fʲ", "vʲ": "vʲ",
    "sʲ": "sʲ", "zʲ": "zʲ", "kʲ": "kʲ", "xʲ": "xʲ", "rʲ": "rʲ", "gʲ": "gʲ",
    # Velarized ("dark") l -- no real Russian romanization scheme marks
    # this distinctly from plain л, same unmarked-"l" treatment as the
    # digraph style above.
    "ɫ": "l",
    # Long alveolo-palatal fricative (щ) -- the real ISO 9 scholarly
    # single-letter transliteration, distinct from plain ɕ's own "ś"
    # above.
    "ɕː": "ŝ",
    # Real Serbo-Croatian syllabic /r/ -- no special marking in any style
    # (see the digraph table's own comment).
    "r̩": "r",
    # Rhotacized schwa and Mandarin syllabic /ɻ̩/ -- same "ě" + "r" and
    # deliberate real-Pinyin-spelling collision as the digraph table's
    # own comment on this pair already explains in full.
    "ɚ": "ěr", "ɻ̩": "er",
    "kː": "k", "tː": "t", "pː": "p", "sː": "s", "nː": "n", "lː": "l",
    # Diphthongs (see the digraph table's own comment for "ai"/"au"/"ei").
    # "ɛi" stays distinct from the plain "ei" diphthong here (unlike
    # digraph style, which conflates them) -- diacritic style generally
    # keeps such distinctions where digraph/monoletter don't.
    "ɔi": "öi", "ɛi": "ëi", "œy": "ui",
    # Nasalized vowels keep the real IPA nasalization mark (identity --
    # already legitimate Latin-Extended letters, same treatment aspiration/
    # pharyngealization/palatalization's own modifier letters got above).
    "ã": "ã", "ẽ": "ẽ", "ĩ": "ĩ", "õ": "õ", "ũ": "ũ",
    # Real Yoruba's own open-mid nasal vowels -- UNLIKE a/e/i/o/u above,
    # bare ɛ/ɔ are not themselves real Latin letters (this table's own
    # plain ɛ -> ë / ɔ -> ö above already says so), so identity here would
    # leave raw IPA in the spelling. Composes the nasalization tilde onto
    # this table's own already-chosen base-letter substitution instead --
    # the same "build on the already-decided plain-vowel letter" pattern
    # the diphthong entries (ɛi -> ëi, ɔi -> öi) above already use.
    "ɛ̃": "ë̃", "ɔ̃": "ö̃",
    # Breathy/murmured voice keeps its own real IPA modifier letter (ʱ),
    # identity, same treatment as aspiration's ʰ -- no collision here,
    # unlike the digraph style's bh/dh/gh (see its own comment).
    "bʱ": "bʱ", "dʱ": "dʱ", "gʱ": "gʱ",
    "tɬ": "tł",
    # Pre-aspiration keeps its own real IPA modifier letter (ʰ) as-is,
    # identity, same treatment as post-aspiration.
    "ʰp": "ʰp", "ʰt": "ʰt", "ʰk": "ʰk",
    # Turkish's own real dotless-ı letter.
    "ɯ": "ı",
    # Real, historically-attested single-character IPA ligatures for
    # exactly these four affricates (U+02A6/02A3/02A8/02A5) -- a genuine
    # precedent for "one Latin-Extended letter, no digraph" this style's
    # own promise wants, not an invented stand-in.
    "ts": "ʦ", "dz": "ʣ", "tɕ": "ʨ", "dʑ": "ʥ",
    # Real Thai's own aspirated palatal affricate -- tɕ's own ligature
    # plus the aspiration modifier letter, identity treatment matching
    # pʰ/tʰ/kʰ/tsʰ above.
    "tɕʰ": "ʨʰ",
    # Macron-marked long counterparts of æ/ø/y. "ǣ" is a real Old
    # English/Old Norse scholarly transliteration letter (U+01E3); "ȳ" is
    # a real Latin-transliteration macron-y (U+0233); "ø" has no
    # precomposed macron letter in Unicode, so this one combines the
    # plain letter with a combining macron instead (renders as one
    # visual grapheme, same as every other precomposed entry here).
    "æː": "ǣ", "øː": "ø̄", "yː": "ȳ",
    # Real Thai's own close-mid back unrounded vowel -- no real
    # transliteration convention borrows a specific letter for this one,
    # so this stays identity (already a legitimate single Latin-Extended
    # character), same treatment æ/ø/œ get above.
    "ɤ": "ɤ",
    # Thai's own remaining long-vowel qualities, built on each base
    # vowel's own already-chosen letter above rather than raw IPA -- ɤ has
    # no such substitution (see its own entry just above), so ɤː alone
    # stays identity + macron; ɛ/ɔ/ɯ already have one (ë/ö/ı), so their
    # long counterparts compose onto THAT letter instead (the same
    # "build on the already-decided plain-vowel letter" fix the nasalized
    # ɛ̃/ɔ̃ entries above also needed).
    "ɛː": "ë̄", "ɔː": "ȫ", "ɯː": "ı̄", "ɤː": "ɤ̄",
    # Real Navajo's own ejective affricate series -- this table's own
    # combining-ejective-mark convention (pʼ -> p̓ above) on its own
    # existing plain-affricate bases (tł/ʦ/č).
    "tɬʼ": "tł̓", "tsʼ": "ʦ̓", "tʃʼ": "č̓",
    # Real Basque's own apical/laminal sibilant contrast -- already
    # legitimate IPA multi-character strings (base letter + a real
    # sub-apical/laminal diacritic), so identity, the same treatment
    # every other already-Latin-Extended modifier gets in this table.
    "s̺": "s̺", "s̻": "s̻", "t̺s̺": "t̺s̺", "t̻s̻": "t̻s̻",
    # Real Sanskrit's own breathy palatal affricate -- dʒ's own "ǯ" plus
    # the same real IPA breathy-voice modifier letter (ʱ) bʱ/dʱ/gʱ
    # already carry identity above.
    "dʒʱ": "ǯʱ",
    # Real Khmer's own long vowels and diphthongs -- ɨː composes onto this
    # table's own ɨ -> ï substitution (the same fix ɛː/ɔː/ɯː's own entries
    # above needed); ɑ (Unicode "LATIN SMALL LETTER ALPHA") is already a
    # genuine Latin letter in its own right, unlike ɨ, so ɑː keeps its
    # identity-plus-macron treatment unchanged. The diphthongs compose
    # from each component vowel's own existing diacritic value (ə -> ě,
    # ɨ -> ï).
    "ɨː": "ï̄", "ɑː": "ɑ̄",
    "iə": "iě", "ɨə": "ïě", "uə": "uě", "eə": "eě", "oə": "oě",
    "aə": "aě", "əɨ": "ěï", "aɨ": "aï",
    # Real Navajo's own long nasal vowels -- the real IPA nasalization
    # tilde (ã above) plus a combining macron for length, the same
    # additive stacking tɕʰ uses for palatalization+aspiration above.
    "ãː": "ã̄", "ẽː": "ẽ̄", "ĩː": "ĩ̄", "õː": "ȭ",
    # Real Welsh's own voiceless trill -- already a legitimate IPA
    # string (base letter + the real combining ring-below diacritic),
    # identity, same treatment every other already-Latin-Extended
    # modifier gets in this table.
    # Real Navajo's own aspirated postalveolar/lateral affricates -- their
    # own IPA modifier letter (ʰ) identity, same treatment tsʰ gets above.
    "tʃʰ": "čʰ", "tɬʰ": "tłʰ",
    # Real Sanskrit's own aspirated/breathy retroflex stops -- ʈ/ɖ's own
    # retroflex dot-under letter plus the same modifier-letter identity
    # treatment pʰ/bʱ already get.
    "ʈʰ": "ṭʰ", "ɖʱ": "ḍʱ",
    "r̥": "r̥",
    # Real palatal lateral approximant -- the real Italian "gli"-derived
    # scholarly convention of palatalized l, matching this table's own
    # existing lʲ/dʲ/nʲ identity treatment.
    "ʎ": "lʲ",
}
# A "shallow"/phonemic system in the spirit of Finnish, Swahili, or
# informal Georgian transliteration -- one ASCII letter per sound, even at
# the cost of merging some distinctions the other two tables keep separate
# (e.g. the whole retroflex/postalveolar fricative cluster folds toward
# plain "s"/"z"; ejective/aspiration/pharyngealization marks are dropped
# entirely rather than spelled). Same key coverage as the tables above.
_MONOLETTER_TABLE: dict[str, str] = {
    "ʃ": "x", "ʒ": "j", "tʃ": "c", "dʒ": "q", "ŋ": "n",
    "x": "h", "χ": "h", "ʔ": "'", "ɾ": "r", "j": "y",
    "pʼ": "p", "tʼ": "t", "kʼ": "k",
    "ɛ": "e", "ɔ": "o", "ə": "a", "ɨ": "i",
    "ʈ": "t", "ɖ": "d", "ɟ": "j", "ɢ": "g", "ʁ": "r",
    "ɳ": "n", "ɲ": "n", "ʂ": "s", "ʐ": "z", "ɬ": "l",
    # Merges with plain "r", same "shallow style accepts some merging"
    # precedent every other marked feature above already has.
    "ɻ": "r",
    # Epiglottal fricatives merge with the already-modeled pharyngeals'
    # own monoletter values -- both pairs are the same "further back"
    # fricative distinction this shallow style doesn't keep.
    "ʜ": "h", "ʢ": "a",
    "ħ": "h", "ʕ": "a", "θ": "t", "ð": "d", "ç": "h", "ʝ": "y",
    "ǀ": "c", "ǃ": "q", "ǂ": "x", "ǁ": "z", "ʘ": "v",
    # Aspirated/voiced/nasalized click accompaniments all merge into
    # their own bare click's own monoletter value, same "shallow style
    # drops secondary features" precedent every other marked feature in
    # this table already follows.
    "ǀʰ": "c", "ǃʰ": "q", "ǁʰ": "z", "ʘʰ": "v",
    "gǀ": "c", "gǃ": "q", "gǁ": "z", "gʘ": "v",
    "ŋǀ": "c", "ŋǃ": "q", "ŋǁ": "z", "ŋʘ": "v",
    # Real Nama's own 4th click place and independent aspirated/
    # nasalized/glottalized accompaniments -- all merge into their own
    # bare click's own monoletter value, same "shallow style drops
    # secondary features" precedent every other marked click above uses.
    "ǂʰ": "x", "ŋǂ": "x",
    "ŋǀʰ": "c", "ŋǃʰ": "q", "ŋǁʰ": "z", "ŋǂʰ": "x",
    "ŋǀʼ": "c", "ŋǃʼ": "q", "ŋǁʼ": "z", "ŋǂʼ": "x",
    # Real Swahili/Yoruba unit phonemes merge toward their own primary
    # place of articulation, same shallow-merging treatment.
    "ŋg": "g", "gb": "b",
    "ɓ": "b", "ɗ": "d", "ʄ": "j", "ɠ": "g", "ʛ": "g",
    "ɪ": "i", "ʊ": "u", "æ": "e", "ɐ": "a", "ɑ": "a", "ø": "o", "œ": "o",
    "ɣ": "g", "pʰ": "p", "tʰ": "t", "kʰ": "k", "tsʰ": "c",
    "tˤ": "t", "dˤ": "d", "sˤ": "s", "ðˤ": "d",
    # Velar approximant merges with the same plain "g" its own fricative
    # cousin ɣ already merges to.
    "ɰ": "g",
    # Labiodental nasal merges with plain "m", same shallow "drop the
    # secondary place" treatment ɳ/ɲ already get above.
    "ɱ": "m",
    "β": "b", "ɸ": "f", "ɕ": "s", "ʑ": "z", "ɦ": "h", "ʋ": "v", "ɥ": "w", "ɴ": "n",
    "ɭ": "l", "ɽ": "r", "ɽʱ": "r", "ʈʂ": "c", "ʈʂʰ": "c", "ɖʐ": "j",
    "zˤ": "z", "lˤ": "l",
    "aː": "a", "iː": "i", "uː": "u", "eː": "e", "oː": "o",
    # Palatalization dropped entirely (merged with the plain consonant),
    # same "shallow system accepts some merging" precedent ejectives
    # already use above. Gemination fallback (see digraph table comment).
    "tʲ": "t", "dʲ": "d", "nʲ": "n", "lʲ": "l",
    # Real Russian's much broader palatalization series -- same
    # merge-with-plain-consonant treatment as the original four above.
    "pʲ": "p", "bʲ": "b", "mʲ": "m", "fʲ": "f", "vʲ": "v",
    "sʲ": "s", "zʲ": "z", "kʲ": "k", "xʲ": "x", "rʲ": "r", "gʲ": "g",
    # Velarized ("dark") l merges with plain "l", same shallow-merging
    # treatment every other marked feature in this table gets.
    "ɫ": "l",
    # Long alveolo-palatal fricative (щ) merges with plain ɕ's own
    # monoletter value.
    "ɕː": "s",
    # Real Serbo-Croatian syllabic /r/ -- no special marking in any style.
    "r̩": "r",
    # Rhotacized schwa and Mandarin syllabic /ɻ̩/ -- another inherently
    # two-part sound, the same diphthong exception to this style's own
    # one-letter philosophy noted just below, spelled identically to the
    # other two styles' own real-Pinyin-matching choice.
    "ɚ": "er", "ɻ̩": "er",
    "kː": "k", "tː": "t", "pː": "p", "sː": "s", "nː": "n", "lː": "l",
    # Diphthongs are the one deliberate exception to this style's own
    # one-letter philosophy -- they're inherently two-part sounds, and no
    # real "shallow" orthography actually collapses one to a single
    # letter, so these stay two-letter like the other styles' renderings
    # (see the digraph table's own comment for "ai"/"au"/"ei").
    "ɔi": "oi", "ɛi": "ei", "œy": "ui",
    # Nasalization dropped entirely, same "shallow, merges some
    # distinctions" precedent every other marked feature above uses.
    "ã": "a", "ẽ": "e", "ĩ": "i", "õ": "o", "ũ": "u",
    "ɛ̃": "e", "ɔ̃": "o",
    # Breathy voice dropped, merges with the plain voiced stop.
    "bʱ": "b", "dʱ": "d", "gʱ": "g",
    "tɬ": "l",
    # Pre-aspiration dropped, merges with the plain voiceless stop.
    "ʰp": "p", "ʰt": "t", "ʰk": "k",
    "ɯ": "i",
    # Both affricate pairs merge down to the same plain letter, same
    # aggressive-merging philosophy as every other marked feature above
    # (real Polish/Hungarian precedent for "c" as the ts/tɕ merge point).
    "ts": "c", "dz": "z", "tɕ": "c", "dʑ": "z",
    # Real Thai's own aspirated palatal affricate merges with its plain
    # counterpart, same aggressive-merging treatment as ts/tɕ above.
    "tɕʰ": "c",
    # Long front-rounded/long-æ vowels merge into their own short
    # counterparts' existing monoletter values, same "aː" -> "a" pattern
    # every other long vowel already uses here.
    "æː": "e", "øː": "o", "yː": "y",
    # Real Thai's own close-mid back unrounded vowel -- merges with the
    # closest already-used back-ish vowel letter, same "shallow style
    # accepts merging" precedent every other marked feature here uses.
    "ɤ": "o",
    # Thai's own remaining long-vowel qualities merge into their own
    # short counterparts' existing monoletter values, same pattern as
    # aː/iː/uː/eː/oː above.
    "ɛː": "e", "ɔː": "o", "ɯː": "i", "ɤː": "o",
    # Real Navajo's own ejective affricate series -- ejective dropped,
    # merges with its own plain-affricate counterpart, same treatment
    # every other marked feature in this table gets.
    "tɬʼ": "l", "tsʼ": "c", "tʃʼ": "c",
    # Real Basque's own apical/laminal sibilant contrast -- merges
    # toward plain "s"/"c", same aggressive-merging philosophy as every
    # other marked feature in this shallow style.
    "s̺": "s", "s̻": "s", "t̺s̺": "c", "t̻s̻": "c",
    # Real Sanskrit's own breathy palatal affricate -- breathy dropped,
    # merges with plain dʒ's own monoletter value.
    "dʒʱ": "q",
    # Real Khmer's own long vowels and diphthongs -- ɨː/ɑː merge into
    # their own short counterparts' existing monoletter values, same
    # pattern as aː/iː/uː/eː/oː above; the diphthongs compose from each
    # component vowel's own monoletter value (ə -> a, ɨ -> i).
    "ɨː": "i", "ɑː": "a",
    "iə": "ia", "ɨə": "ia", "uə": "ua", "eə": "ea", "oə": "oa",
    "aə": "aa", "əɨ": "oi", "aɨ": "ai",
    # Real Navajo's own long nasal vowels -- both nasalization and
    # length dropped, merge with the plain oral short vowel.
    "ãː": "a", "ẽː": "e", "ĩː": "i", "õː": "o",
    # Real Welsh's own voiceless trill -- voicelessness dropped, merges
    # with plain "r", same treatment every other marked feature gets.
    # Real Navajo's own aspirated postalveolar/lateral affricates --
    # aspiration dropped, merge with their own plain counterparts.
    "tʃʰ": "c", "tɬʰ": "l",
    # Real Sanskrit's own aspirated/breathy retroflex stops -- merge with
    # plain ʈ/ɖ's own monoletter values.
    "ʈʰ": "t", "ɖʱ": "d",
    "r̥": "r",
    # Real palatal lateral approximant -- merges with plain "l", same
    # aggressive-merging philosophy as every other marked feature here.
    "ʎ": "l",
}

# Reference-only geminate twins (``phonology_gen._GEMINATE_TWIN_BASES``) spell
# like their short base in every style; length is marked separately by
# ``consonant_gemination_marked``.
from conlang_generator.generation import phonology_gen as _phonology_gen  # noqa: E402

for _table in (_DIGRAPH_TABLE, _DIACRITIC_TABLE, _MONOLETTER_TABLE):
    for _c in _phonology_gen.ALL_CONSONANTS:
        if _c.long and _c.ipa not in _table and not _c.ipa.isascii():
            _table[_c.ipa] = _table.get(_c.ipa[:-1], _c.ipa[:-1])

# Digit/letter markers a postposed-tone category maps every `core.
# phonology.ToneLevel`'s own diacritic onto. Arbitrary assignments (this
# project's `ToneSystem` isn't tied to any one real language's actual
# tone inventory) but fixed, named, and -- unlike an early version of
# this table -- covering every `ToneLevel` member, not just the five a
# freshly rolled `_TONE_LEVEL_SETS` entry draws from: a 6-level set
# (Cantonese/Vietnamese-style, see `ToneLevel.DIPPING`'s own docstring)
# or a reference profile's `neutral_tone` flag can put either of the
# other two into a real language's own tone system, and a postposed
# category missing either one used to leave that one tone's own inline
# diacritic (e.g. DIPPING's hook-above, "ả") stranded on the vowel
# instead of converting it like every other tone -- a real bug, caught
# from a user's own generated language, fixed by covering all 7 members
# here, matching `TONE_DIACRITICS`'s own full set exactly -- see
# `tests/test_romanization_gen.py`'s own
# `test_every_tone_level_has_a_postposed_marker` for the structural
# check that keeps this in sync with any future `ToneLevel` addition,
# the same "assert, don't assume" discipline `storage.yaml_backend`'s
# own `_FILE_FIELDS` coverage test already practices.
_WADE_GILES_TONE_MARKERS = tuple(
    (TONE_DIACRITICS[level], digit)
    for level, digit in zip(
        (
            ToneLevel.LOW, ToneLevel.MID, ToneLevel.HIGH, ToneLevel.RISING, ToneLevel.FALLING,
            ToneLevel.DIPPING, ToneLevel.NEUTRAL,
        ),
        "1234560",
    )
)
_ZHUANG_TONE_MARKERS = tuple(
    (TONE_DIACRITICS[level], letter)
    for level, letter in zip(
        (
            ToneLevel.LOW, ToneLevel.MID, ToneLevel.HIGH, ToneLevel.RISING, ToneLevel.FALLING,
            ToneLevel.DIPPING, ToneLevel.NEUTRAL,
        ),
        ("z", "j", "x", "q", "h", "p", "w"),
    )
)

_DIGRAPH_CATEGORY = OrthographyCategory(
    name="digraph-style",
    description="Exotic sounds spelled with two-letter ASCII digraphs (ʃ -> sh); no vowel-length or tone-marking convention beyond the default inline diacritic.",
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
)
_DIACRITIC_CATEGORY = OrthographyCategory(
    name="diacritic-style",
    description="Exotic sounds spelled with a single Latin-Extended letter (ʃ -> š); no vowel-length or tone-marking convention beyond the default inline diacritic.",
    exotic_style=_DIACRITIC_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIACRITIC,
)
_MONOLETTER_CATEGORY = OrthographyCategory(
    name="monoletter-style",
    description="A shallow, near-phonemic system: one ASCII letter per sound wherever possible, in the spirit of Finnish, Swahili, or informal Georgian transliteration.",
    exotic_style=_MONOLETTER_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.MONOLETTER,
)
_GERMANIC_DOUBLING_CATEGORY = OrthographyCategory(
    name="germanic-doubling-style",
    description="Dutch/German-like: a long vowel doubles its letter in a closed syllable (a/aa), and a short vowel doubles the *following* onset consonant instead (zitten vs. zaten).",
    # Digraph, not diacritic -- real Dutch/German orthography marks its
    # exotic sounds with two-letter combinations (sch, ch, ng, sj, tj),
    # not accented letters; a Slavic-style š/ě/č fallback doesn't read as
    # Germanic at all.
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
    vowel_length_strategy=VowelLengthStrategy.DOUBLING,
    short_vowel_consonant_doubling=True,
)
_SCHOLARLY_MACRON_CATEGORY = OrthographyCategory(
    name="scholarly-macron-style",
    description="Latin/Hawaiian/Japanese-romaji-like: a long vowel always takes a macron (ā), regardless of syllable shape.",
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
    vowel_length_strategy=VowelLengthStrategy.MACRON,
)
_WADE_GILES_CATEGORY = OrthographyCategory(
    name="wade-giles-style",
    description="Wade-Giles-like: tone is written as a digit after the syllable rather than a diacritic on the vowel.",
    exotic_style=_DIACRITIC_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIACRITIC,
    tone_strategy=ToneMarkingStrategy.POSTPOSED_DIGIT,
    tone_markers=_WADE_GILES_TONE_MARKERS,
)
_ZHUANG_CATEGORY = OrthographyCategory(
    name="zhuang-style",
    description="Inspired by (not a literal reproduction of) Zhuang's real tone-letter convention: tone is written as a letter after the syllable rather than a diacritic on the vowel.",
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
    tone_strategy=ToneMarkingStrategy.POSTPOSED_LETTER,
    tone_markers=_ZHUANG_TONE_MARKERS,
)
_PINYIN_CATEGORY = OrthographyCategory(
    name="pinyin-style",
    description="Pinyin-like: tone stays an inline diacritic on the vowel (the same default every other non-postposed category uses), but a vowel-initial syllable following a vowel-final one gets an apostrophe separator (\"Xi'an\" vs. \"Xian\") -- a real, well-known second romanization of the same language Wade-Giles-style names, differing specifically on tone marking.",
    exotic_style=_DIACRITIC_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIACRITIC,
    syllable_boundary_marker=SyllableBoundaryMarker.APOSTROPHE,
)
_SILENT_E_CATEGORY = OrthographyCategory(
    name="silent-e-style",
    description="English-like: a long vowel keeps its plain short-vowel letter, but a mute \"e\" is appended after the syllable's own coda when it would otherwise read short (\"mat\" vs. \"mate\").",
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
    vowel_length_strategy=VowelLengthStrategy.SILENT_E,
)
_GEMINATION_CATEGORY = OrthographyCategory(
    name="gemination-style",
    description="Finnish/Italian/Japanese-like: a phonemically long/geminate consonant doubles its own letter (kukka vs. kuka), independent of any neighboring vowel.",
    exotic_style=_DIACRITIC_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIACRITIC,
    consonant_gemination_marked=True,
    # Real Finnish/Japanese also double a long *vowel*'s own letter
    # (maa/pää), but unconditionally -- unlike `VowelLengthStrategy.DOUBLING`,
    # which is syllable-conditioned (Dutch's own real "vuur"/"vuren"
    # convention: single letter when the syllable is open, doubled only
    # when closed). Real Finnish doubles "maa" even though it's a single
    # open monosyllable -- setting DOUBLING here would silently apply
    # the wrong (Dutch) convention. No unconditioned-doubling strategy
    # exists yet, so this stays NONE at the category level; Finnish's own
    # profile hand-curates each long vowel's real doubled spelling
    # directly instead (see finnish.yaml).
)
_SCHOLARLY_MACRON_GEMINATION_CATEGORY = OrthographyCategory(
    name="scholarly-macron-gemination-style",
    description="Arabic-scholarly-transliteration-like: a long vowel takes a macron (ā), and a geminate consonant (shadda) doubles its own letter -- both real, standard conventions in the same transliteration system, unlike scholarly-macron-style's own Hindi/Bengali/Tamil-style languages, which have vowel length but no productive gemination.",
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
    vowel_length_strategy=VowelLengthStrategy.MACRON,
    consonant_gemination_marked=True,
)
_RTGS_CATEGORY = OrthographyCategory(
    name="rtgs-style",
    description="Royal Thai General System-like: tone isn't written at all, and vowel length isn't marked either -- both axes this project already has (UNMARKED/NONE) but no other named category has ever actually combined until now.",
    exotic_style=_DIGRAPH_TABLE,
    exotic_symbol_style=ExoticSymbolStyle.DIGRAPH,
    tone_strategy=ToneMarkingStrategy.UNMARKED,
    vowel_length_strategy=VowelLengthStrategy.NONE,
)
_CATEGORIES = (
    _DIGRAPH_CATEGORY,
    _DIACRITIC_CATEGORY,
    _MONOLETTER_CATEGORY,
    _GERMANIC_DOUBLING_CATEGORY,
    _SCHOLARLY_MACRON_CATEGORY,
    _SCHOLARLY_MACRON_GEMINATION_CATEGORY,
    _WADE_GILES_CATEGORY,
    _ZHUANG_CATEGORY,
    _PINYIN_CATEGORY,
    _SILENT_E_CATEGORY,
    _GEMINATION_CATEGORY,
    _RTGS_CATEGORY,
)
_CATEGORIES_BY_NAME = {category.name: category for category in _CATEGORIES}
ORTHOGRAPHY_STYLE_NAMES: tuple[str, ...] = tuple(_CATEGORIES_BY_NAME)
"""Public -- the valid `OrthographyForce.style`/`--orthography-style`
names, for CLI help text and validation."""

ORTHOGRAPHY_STYLE_DESCRIPTIONS: dict[str, str] = {name: category.description for name, category in _CATEGORIES_BY_NAME.items()}
"""Public -- each name's own real ``OrthographyCategory.description``,
for the web UI's own info popover (``webui/glossary.py``). Reads the
categories' own descriptions directly rather than a second, hand-copied
set of explanations that could drift from what each style actually
does."""

# How often a symbol covered by a matched reference language's own spelling
# convention actually uses it, vs. falling through to the generic style --
# organic/free rather than a literal copy (see module docstring). Also
# reused as the weight for preferring a matched reference profile's own
# declared `orthography_category`, or the prompt-requested one, over an
# independently-rolled/inherited category.
_REFERENCE_ORTHOGRAPHY_WEIGHT = 0.7


def _strict_weight(base_weight: float, strictness: float) -> float:
    """`TraitProfile.source_language_strictness`'s pull on a reference-
    adoption roll -- the same `biased_probability`-based interpolation
    `phonology_gen.py` uses throughout (strength=0 -> unchanged, strength=1
    -> certainty). A no-op at the default `strictness=0.0`, so plain
    source-language bias (today's existing behavior) is untouched."""
    return biased_probability(base_weight, strictness) if strictness > 0.0 else base_weight


WeightedProfiles = tuple[tuple[ReferenceLanguageProfile, float], ...]
"""A ``reference_languages.match_profiles_weighted`` result -- each
matched profile paired with its own relative weight (already normalized
to sum to 1.0 across the matched set). Every reference-combination
function in this module takes this shape now, not a bare profile tuple,
so per-language weight is available wherever profiles get combined."""


def _by_descending_weight(weighted_profiles: WeightedProfiles) -> list[tuple[ReferenceLanguageProfile, float]]:
    """Stable sort by weight, heaviest first *and* rescaled relative to
    that heaviest weight (so the top profile's own value is always
    exactly ``1.0``) -- the shared ordering/scaling every first-match-
    wins-with-its-own-independent-roll function below now uses instead of
    plain ``source_languages`` tuple order at an unscaled ``strictness``.

    Deliberately *not* the raw ``match_profiles_weighted`` weights (which
    sum to ``1.0`` across the whole matched set): those shrink toward
    zero as more *equally*-weighted languages are named, which is right
    for a union/pooling function (Stage 3's boolean-any -> weighted-
    fraction family, `_resolve_joint_spellings`'s combined weight) but
    wrong here -- an independent per-profile roll's own strength should
    depend on how it compares to its *strongest competitor*, not on how
    many languages happen to be named. Rescaling to the max preserves the
    exact backward-compatible case this feature must not break: two (or
    more) equally-weighted languages each still get a full, unscaled
    roll, byte-identical to before this feature existed -- only a
    genuinely *lighter*-weighted language (relative to the heaviest
    matched one) gets a reduced one. Stable, so equal-weight profiles
    keep their original relative order too."""
    if not weighted_profiles:
        return []
    heaviest = max(weight for _, weight in weighted_profiles)
    rescaled = [(profile, weight / heaviest) for profile, weight in weighted_profiles]
    return sorted(rescaled, key=lambda pw: pw[1], reverse=True)


def _resolve_syllable_boundary_marker(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    default: SyllableBoundaryMarker,
    strictness: float,
) -> SyllableBoundaryMarker:
    """A matched profile's own `syllable_boundary_marker` override (e.g.
    French's real tréma) gets the same probabilistic shot as every other
    reference-adoption roll in this module, scaled by that profile's own
    relative weight -- `default` (whatever the resolved whole-scheme
    `category` already has) wins otherwise. Profiles are tried heaviest-
    first (`_by_descending_weight`), so a lower-weighted language's own
    convention is both less likely to be checked first *and* less likely
    to win its own roll when it is. Only consulted by
    `generate_romanization`: `evolve_romanization` deliberately doesn't
    re-consult reference bias for any category axis (see its own
    docstring) -- it reconstructs the *already-resolved* value from the
    base scheme via `_category_from_scheme` instead, so a language's
    orthographic family doesn't randomly drift mid-evolution."""
    for profile, weight in _by_descending_weight(weighted_profiles):
        if profile.syllable_boundary_marker and rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, strictness * weight):
            return SyllableBoundaryMarker(profile.syllable_boundary_marker)
    return default


def _resolve_stress_accent_marking(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    default: str,
    strictness: float,
) -> str:
    """A matched profile's own ``stress_accent_marking`` override (e.g.
    real Spanish's irregular-only á/é/í/ó/ú) gets the same weight-scaled
    probabilistic shot as ``syllable_boundary_marker`` above, and the
    same "only consulted by ``generate_romanization``" carve-out --
    ``evolve_romanization`` reconstructs the already-resolved value from
    the base scheme instead (via ``_category_from_scheme``), so a
    language's stress-marking convention doesn't randomly drift
    mid-evolution."""
    for profile, weight in _by_descending_weight(weighted_profiles):
        if profile.stress_accent_marking and rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, strictness * weight):
            return profile.stress_accent_marking
    return default


def _resolve_stress_pattern(weighted_profiles: WeightedProfiles) -> str:
    """The matched profile's own ``stress_pattern``, for
    ``RomanizationScheme.stress_pattern`` -- unlike ``stress_accent_marking``
    (a category-family-level axis with its own probabilistic-adoption
    roll), this is always just "whichever matched profile's own value,
    if any" outright, tried heaviest-weighted first
    (``_by_descending_weight``) -- the same first-match-wins rule
    ``generation.stress_gen.resolve_stress_pattern`` already uses for
    stress *assignment* -- ``apply()``'s own "irregular_only" marking
    needs to compare against the exact same pattern assignment actually
    used, not an independently-rolled one."""
    for profile, _ in _by_descending_weight(weighted_profiles):
        if profile.stress_pattern:
            return profile.stress_pattern
    return ""


def _resolve_word_accent_marking(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    default: str,
    strictness: float,
) -> str:
    """The word-accent-marking mirror of ``_resolve_stress_accent_marking``
    above -- same weight-scaled probabilistic-adoption shot, same "only
    consulted by ``generate_romanization``, ``evolve_romanization``
    reconstructs from the base scheme instead" carve-out. No currently
    curated profile sets ``word_accent_marking`` (real Danish/Swedish/
    Norwegian orthography writes neither stød nor pitch accent), so this
    always returns ``default`` today -- wired for a future profile that
    does, the same "designed for, not yet exercised" spirit as the field
    itself."""
    for profile, weight in _by_descending_weight(weighted_profiles):
        if profile.word_accent_marking and rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, strictness * weight):
            return profile.word_accent_marking
    return default


def _resolve_word_accent_realization(weighted_profiles: WeightedProfiles) -> str:
    """The matched profile's own ``word_accent_realization``, for
    ``RomanizationScheme.word_accent_realization`` -- always first-match-
    wins outright, tried heaviest-weighted first, the same reasoning
    ``_resolve_stress_pattern`` gives: ``apply()``'s pitch-vs-tone
    ``deco``-stripping needs to know the exact realization
    ``generation.phonology_gen``/``word_accent_gen`` actually used for
    this run, not an independently-rolled one."""
    for profile, _ in _by_descending_weight(weighted_profiles):
        if profile.word_accent_realization:
            return profile.word_accent_realization
    return ""


_PUNCTUATION_NONE_RATE = 0.12
"""No curated profile distinguishes real languages by this (every real
language with a writing system does mark sentence type somehow) -- a
flat, illustrative roll, not reference-biased, the same honesty standard
``word_accent_marking``'s own "not yet exercised" fields already have."""


def _roll_punctuation_style(rng: random.Random) -> PunctuationStyle:
    """Called from `generator.py` with its own independent rng stream, not
    from `generate_romanization` -- see that function's own docstring note
    on why."""
    return PunctuationStyle.NONE if rng.random() < _PUNCTUATION_NONE_RATE else PunctuationStyle.STANDARD


def _resolve_joint_spellings(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    strictness: float,
    inventory_symbols: frozenset[str],
    field: str,
) -> tuple[JointSpelling, ...]:
    """`field` names which of `ReferenceLanguageProfile`'s two joint-
    spelling fields to resolve (`"onset_nucleus_spellings"` or
    `"nucleus_coda_spellings"` -- same resolution logic either way).
    Entries whose `first`/`second` symbol isn't actually in this run's
    own inventory are dropped (meaningless otherwise). Grouped by `first`
    and adopted per group with one shared `_strict_weight` roll scaled by
    the *combined* weight of every profile contributing an entry to that
    group (summed, capped at 1.0) -- a spelling convention backed only by
    a 30%-weighted language is correspondingly less likely to survive
    than one backed by a 70%-weighted language, or by both together.
    `by_first`/`weight_by_first` are built by iterating `weighted_profiles`
    (a tuple) and each profile's own field (also a tuple), so insertion
    order -- and this function's own rng-consumption order -- stays fully
    deterministic, never a raw hash-ordered `set`."""
    by_first: dict[str, list[JointSpelling]] = {}
    # Which distinct profiles (by identity, not weight value -- two
    # profiles can coincidentally share a weight) contributed at least
    # one entry to each `first` symbol's own group, so a profile
    # offering several entries for the same symbol (e.g. two different
    # `second` spellings) counts its own weight once per group, not once
    # per entry.
    contributors_by_first: dict[str, list[int]] = {}
    for profile, weight in weighted_profiles:
        first_symbols_here: set[str] = set()
        for entry in getattr(profile, field):
            if entry.first not in inventory_symbols or entry.second not in inventory_symbols:
                continue
            by_first.setdefault(entry.first, []).append(entry)
            first_symbols_here.add(entry.first)
        for first in first_symbols_here:
            contributors_by_first.setdefault(first, []).append(id(profile))
    weight_by_profile_id = {id(profile): weight for profile, weight in weighted_profiles}
    resolved: list[JointSpelling] = []
    for first, entries in by_first.items():
        combined_weight = min(1.0, sum(weight_by_profile_id[pid] for pid in set(contributors_by_first[first])))
        if rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, strictness * combined_weight):
            resolved.extend(entries)
    return tuple(resolved)


# Materializes a bare axis choice (from a force, or an independent roll)
# into the concrete data an OrthographyCategory needs.
_EXOTIC_STYLE_TABLES: dict[ExoticSymbolStyle, dict[str, str]] = {
    ExoticSymbolStyle.MONOLETTER: _MONOLETTER_TABLE,
    ExoticSymbolStyle.DIGRAPH: _DIGRAPH_TABLE,
    ExoticSymbolStyle.DIACRITIC: _DIACRITIC_TABLE,
}
_TONE_MARKERS_BY_STRATEGY: dict[ToneMarkingStrategy, tuple[tuple[str, str], ...]] = {
    ToneMarkingStrategy.POSTPOSED_DIGIT: _WADE_GILES_TONE_MARKERS,
    ToneMarkingStrategy.POSTPOSED_LETTER: _ZHUANG_TONE_MARKERS,
}

# Illustrative, not exhaustive, relative weights for the *unforced*,
# no-reference-match independent roll (`_roll_independent_axes`) -- most
# real languages don't mark phonemic vowel length distinctly at all, and
# among languages that do mark tone in writing, an inline diacritic is the
# more common convention, but every option stays reachable.
_EXOTIC_SYMBOL_STYLE_WEIGHTS: dict[ExoticSymbolStyle, float] = {
    ExoticSymbolStyle.DIGRAPH: 1.0,
    ExoticSymbolStyle.DIACRITIC: 1.0,
    ExoticSymbolStyle.MONOLETTER: 1.0,
}
_VOWEL_LENGTH_STRATEGY_WEIGHTS: dict[VowelLengthStrategy, float] = {
    VowelLengthStrategy.NONE: 4.0,
    VowelLengthStrategy.DOUBLING: 1.0,
    VowelLengthStrategy.MACRON: 1.0,
    VowelLengthStrategy.COLON: 1.0,
    VowelLengthStrategy.SILENT_E: 1.0,
}
_SYLLABLE_BOUNDARY_MARKER_WEIGHTS: dict[SyllableBoundaryMarker, float] = {
    SyllableBoundaryMarker.NONE: 6.0,
    SyllableBoundaryMarker.APOSTROPHE: 1.0,
    SyllableBoundaryMarker.HYPHEN: 1.0,
}
_TONE_STRATEGY_WEIGHTS: dict[ToneMarkingStrategy, float] = {
    ToneMarkingStrategy.VOWEL_DIACRITIC: 3.0,
    ToneMarkingStrategy.POSTPOSED_DIGIT: 1.0,
    ToneMarkingStrategy.POSTPOSED_LETTER: 1.0,
    ToneMarkingStrategy.UNMARKED: 1.0,
}
# Independent of the vowel-length axis -- English doubles a consonant
# after a short vowel ("running" vs. "runing") without ever doubling a
# vowel letter for length, so this doesn't need `vowel_length_strategy ==
# DOUBLING` to make sense on its own.
_SHORT_VOWEL_DOUBLING_RATE = 0.25
# Independent of short_vowel_consonant_doubling above too -- this marks a
# phonemic length distinction the consonant already has on its own
# (Italian/Finnish/Japanese), not one derived from a neighboring vowel.
_CONSONANT_GEMINATION_RATE = 0.2

# Grammatical-spelling axes (core.romanization.GrammaticalSpelling) -- see
# _roll_grammatical_spelling's own docstring for the shape of each roll.
_CAPITALIZATION_BASE_RATE = 0.05
_CAPITALIZATION_REFERENCE_BOOST_RATE = 0.75  # same jump every other reference-biased axis uses
_ALL_CAPS_BASE_RATE = 0.04
_MUTE_SUFFIX_BASE_RATE = 0.12
_SECOND_POS_RATE = 0.2  # chance a firing capitalization/all-caps roll adds a second POS
_MUTE_SUFFIX_LETTERS = ("e", "t", "s", "h")  # real cross-linguistically common silent-letter candidates
_ALL_PARTS_OF_SPEECH = tuple(PartOfSpeech)


def _weighted_choice(rng: random.Random, weights: dict) -> object:
    options = list(weights)
    return rng.choices(options, weights=[weights[option] for option in options])[0]


def _synthesize_name(
    exotic_symbol_style: ExoticSymbolStyle,
    vowel_length_strategy: VowelLengthStrategy,
    short_vowel_consonant_doubling: bool,
    tone_strategy: ToneMarkingStrategy,
    syllable_boundary_marker: SyllableBoundaryMarker,
    consonant_gemination_marked: bool,
) -> str:
    """A human-readable label built from axis values directly, used
    whenever the actual combination doesn't (or no longer, after a force
    override) exactly match one of `_CATEGORIES`' named anchors -- so it
    never falsely claims to *be* a real system it only resembles."""
    parts = [exotic_symbol_style.value]
    if vowel_length_strategy != VowelLengthStrategy.NONE:
        parts.append(vowel_length_strategy.value)
    if short_vowel_consonant_doubling:
        parts.append("short-vowel-doubling")
    if tone_strategy != ToneMarkingStrategy.VOWEL_DIACRITIC:
        parts.append(tone_strategy.value)
    if syllable_boundary_marker != SyllableBoundaryMarker.NONE:
        parts.append(f"boundary={syllable_boundary_marker.name.lower()}")
    if consonant_gemination_marked:
        parts.append("gemination-marked")
    return " + ".join(parts)


def _roll_independent_axes(rng: random.Random) -> OrthographyCategory:
    """The unforced, no-reference/prompt-match fallback: each axis rolled
    on its own rather than picking one of `_CATEGORIES`' fixed bundles --
    see the module docstring for why."""
    exotic_symbol_style = _weighted_choice(rng, _EXOTIC_SYMBOL_STYLE_WEIGHTS)
    vowel_length_strategy = _weighted_choice(rng, _VOWEL_LENGTH_STRATEGY_WEIGHTS)
    short_vowel_consonant_doubling = rng.random() < _SHORT_VOWEL_DOUBLING_RATE
    tone_strategy = _weighted_choice(rng, _TONE_STRATEGY_WEIGHTS)
    syllable_boundary_marker = _weighted_choice(rng, _SYLLABLE_BOUNDARY_MARKER_WEIGHTS)
    consonant_gemination_marked = rng.random() < _CONSONANT_GEMINATION_RATE
    return OrthographyCategory(
        name=_synthesize_name(
            exotic_symbol_style,
            vowel_length_strategy,
            short_vowel_consonant_doubling,
            tone_strategy,
            syllable_boundary_marker,
            consonant_gemination_marked,
        ),
        description="Independently rolled per axis -- not necessarily matching any named anchor preset.",
        exotic_style=_EXOTIC_STYLE_TABLES[exotic_symbol_style],
        exotic_symbol_style=exotic_symbol_style,
        vowel_length_strategy=vowel_length_strategy,
        short_vowel_consonant_doubling=short_vowel_consonant_doubling,
        tone_strategy=tone_strategy,
        tone_markers=_TONE_MARKERS_BY_STRATEGY.get(tone_strategy, ()),
        syllable_boundary_marker=syllable_boundary_marker,
        consonant_gemination_marked=consonant_gemination_marked,
    )


def _apply_axis_overrides(category: OrthographyCategory, force: OrthographyForce) -> OrthographyCategory:
    """Overrides just the axes `force` actually sets (other than `style`,
    already resolved by the caller) on top of `category`, composing freely
    with whichever named anchor/roll/bias produced it."""
    updates: dict[str, object] = {}
    if force.exotic_symbol_style is not None and force.exotic_symbol_style != category.exotic_symbol_style:
        updates["exotic_symbol_style"] = force.exotic_symbol_style
        updates["exotic_style"] = _EXOTIC_STYLE_TABLES[force.exotic_symbol_style]
    if force.vowel_length_strategy is not None and force.vowel_length_strategy != category.vowel_length_strategy:
        updates["vowel_length_strategy"] = force.vowel_length_strategy
    if (
        force.short_vowel_consonant_doubling is not None
        and force.short_vowel_consonant_doubling != category.short_vowel_consonant_doubling
    ):
        updates["short_vowel_consonant_doubling"] = force.short_vowel_consonant_doubling
    if force.tone_strategy is not None and force.tone_strategy != category.tone_strategy:
        updates["tone_strategy"] = force.tone_strategy
        updates["tone_markers"] = _TONE_MARKERS_BY_STRATEGY.get(force.tone_strategy, ())
    if force.syllable_boundary_marker is not None and force.syllable_boundary_marker != category.syllable_boundary_marker:
        updates["syllable_boundary_marker"] = force.syllable_boundary_marker
    if (
        force.consonant_gemination_marked is not None
        and force.consonant_gemination_marked != category.consonant_gemination_marked
    ):
        updates["consonant_gemination_marked"] = force.consonant_gemination_marked
    if not updates:
        return category
    merged = category.model_copy(update=updates)
    name = _synthesize_name(
        merged.exotic_symbol_style,
        merged.vowel_length_strategy,
        merged.short_vowel_consonant_doubling,
        merged.tone_strategy,
        merged.syllable_boundary_marker,
        merged.consonant_gemination_marked,
    )
    description = f"Composed from '{category.name}' with a forced override on: {', '.join(sorted(updates))}."
    return merged.model_copy(update={"name": name, "description": description})


def _category_from_scheme(scheme: RomanizationScheme) -> OrthographyCategory:
    """Reconstructs the exact `OrthographyCategory` that built `scheme`,
    directly from the axis fields it stores -- never an approximation,
    since a scheme already carries every axis (`tone_strategy`/
    `tone_markers`/`vowel_length_strategy`/`short_vowel_consonant_doubling`/
    `exotic_symbol_style`/`syllable_boundary_marker`/
    `consonant_gemination_marked`) rather than just a name to look up."""
    return OrthographyCategory(
        name=scheme.category_name,
        description="Reconstructed from a RomanizationScheme's own stored axes.",
        exotic_style=_EXOTIC_STYLE_TABLES[scheme.exotic_symbol_style],
        exotic_symbol_style=scheme.exotic_symbol_style,
        vowel_length_strategy=scheme.vowel_length_strategy,
        short_vowel_consonant_doubling=scheme.short_vowel_consonant_doubling,
        tone_strategy=scheme.tone_strategy,
        tone_markers=scheme.tone_markers,
        syllable_boundary_marker=scheme.syllable_boundary_marker,
        stress_accent_marking=scheme.stress_accent_marking,
        consonant_gemination_marked=scheme.consonant_gemination_marked,
    )


def _reference_orthography(
    source_languages: tuple[str, ...],
    source_language_weights: tuple[float, ...] = (),
    extra_weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...] = (),
) -> tuple[dict[str, list[RomanizationRule]], dict[str, float]]:
    """``({ipa_symbol: [rule, ...]}, {ipa_symbol: weight})`` -- a symbol
    may have more than one variant rule, for two different reasons: a
    genuine context split (Dutch's open/closed vowel-length pair,
    Mandarin's ü/u after j/q/x/y), or genuine *weighted alternatives*
    sharing the very same condition (real French ``/o/`` being
    "o"/"au"/"eau" -- see ``core.romanization.RomanizationRule.weight``).
    The heaviest-weighted matched profile (``_by_descending_weight``)
    wins for a given (ipa, following, preceding, syllable) combination if
    more than one *different* source language defines it -- but that
    dedup must not fire *within* a single profile's own rule list, or a
    profile's second/third weighted alternative for the same condition
    would be silently dropped as "already covered". So this tracks
    coverage per already-*fully processed* profile, not globally: a
    profile can freely contribute several same-condition rules, and only
    a later (lighter-weighted), different profile is blocked from adding
    more for a condition a heavier one already claimed.

    The second returned dict records, per symbol, the weight of the
    *first* (heaviest) profile to contribute any rule for it -- needed so
    `_rules_for_symbol`'s own adoption roll can scale by that weight too;
    without it, a symbol's own reference rule would win its adoption roll
    at full, unscaled strength regardless of whether the language backing
    it was weighted 90% or 10%, since a plain rule list carries no memory
    of which profile (or how heavily weighted) contributed it."""
    by_symbol: dict[str, list[RomanizationRule]] = {}
    weight_by_symbol: dict[str, float] = {}
    covered: dict[str, set[tuple]] = {}
    weighted_profiles = match_profiles_weighted(source_languages, source_language_weights) + extra_weighted_profiles
    for profile, weight in _by_descending_weight(weighted_profiles):
        newly_covered: dict[str, set[tuple]] = {}
        for rule in profile.orthography:
            condition = (rule.following, rule.preceding, rule.syllable)
            if condition in covered.get(rule.ipa, ()):
                continue  # an earlier-matched, different profile already claimed this
            by_symbol.setdefault(rule.ipa, []).append(rule)
            weight_by_symbol.setdefault(rule.ipa, weight)  # first (heaviest) contributor only
            newly_covered.setdefault(rule.ipa, set()).add(condition)
        for ipa, conditions in newly_covered.items():
            covered.setdefault(ipa, set()).update(conditions)
    return by_symbol, weight_by_symbol


def _short_counterpart(vowel: Vowel, inventory: PhonemeInventory) -> Vowel | None:
    """The vowel in `inventory` sharing `vowel`'s height/backness/rounding
    but not its length -- the phoneme a length-marking rule for `vowel`
    needs to know the "base" spelling of."""
    for other in inventory.vowels:
        if not other.long and other.height == vowel.height and other.backness == vowel.backness and other.rounded == vowel.rounded:
            return other
    return None


def _vowel_length_tags(inventory: PhonemeInventory) -> tuple[tuple[str, str], ...]:
    """``(symbol, "long"|"short")`` pairs for ``RomanizationScheme.vowel_length``
    -- but *only* for a vowel genuinely paired with a same-quality long/
    short counterpart in this inventory (``Vowel.long`` true on one side,
    false on the other, same height/backness/rounding), not every vowel's
    own bare ``.long`` flag. This matters: several reference languages
    (Dutch's own hand-curated "y" for its /y:/, for instance) mark length
    entirely through spelling convention -- a syllable-conditioned
    ``RomanizationRule`` pair, not the ``.long`` feature at all -- so a
    plain "tag every vowel by its own `.long` value" would mislabel every
    one of their vowels as "short" and spuriously trigger
    ``short_vowel_consonant_doubling`` after all of them, not just the
    ones a category's own generic length contrast actually applies to."""
    tags: list[tuple[str, str]] = []
    for vowel in inventory.vowels:
        if not vowel.long:
            continue
        short = _short_counterpart(vowel, inventory)
        if short is None:
            continue
        tags.append((vowel.ipa, "long"))
        tags.append((short.ipa, "short"))
    return tuple(tags)


def _scheme_context(
    inventory: PhonemeInventory,
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...], tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    vowel_backness = tuple((v.ipa, v.backness.value) for v in inventory.vowels)
    return (
        inventory.vowel_symbols(),
        sonority.legal_onset_pairs(inventory.consonants),
        vowel_backness,
        _vowel_length_tags(inventory),
    )


_MACRON_LETTERS = {"a": "ā", "e": "ē", "i": "ī", "o": "ō", "u": "ū"}


def _generate_length_rules(category: OrthographyCategory, inventory: PhonemeInventory) -> list[RomanizationRule]:
    """Vowel-length rules for every long vowel in `inventory` that has a
    matching short counterpart -- generalizes the exact syllable-
    conditioned doubling pattern Dutch's own hand-curated `vuur`/`vuren`
    rules already use (real macron/colon conventions mark length
    everywhere, not just in a closed syllable, unlike doubling, which
    only reads sensibly there) to any category/inventory pair. A long
    vowel with no short counterpart in this particular inventory falls
    through untouched -- the caller's flat `exotic_style` fallback (which
    already has an unconditioned entry for every long-vowel symbol) covers
    it."""
    if category.vowel_length_strategy == VowelLengthStrategy.NONE:
        return []
    rules: list[RomanizationRule] = []
    for vowel in inventory.vowels:
        if not vowel.long:
            continue
        short = _short_counterpart(vowel, inventory)
        if short is None:
            continue
        base_letter = category.exotic_style.get(short.ipa, short.ipa)
        if category.vowel_length_strategy == VowelLengthStrategy.DOUBLING:
            rules.append(RomanizationRule(ipa=vowel.ipa, latin=base_letter * 2, syllable=("syllable_closed",)))
            rules.append(RomanizationRule(ipa=vowel.ipa, latin=base_letter, syllable=("syllable_open",)))
        elif category.vowel_length_strategy == VowelLengthStrategy.MACRON:
            rules.append(RomanizationRule(ipa=vowel.ipa, latin=_MACRON_LETTERS.get(base_letter, base_letter + "̄")))
        elif category.vowel_length_strategy == VowelLengthStrategy.COLON:
            rules.append(RomanizationRule(ipa=vowel.ipa, latin=base_letter + ":"))
        elif category.vowel_length_strategy == VowelLengthStrategy.SILENT_E:
            # Unconditioned: the same plain letter in both syllable types --
            # the trailing "e" itself comes from RomanizationScheme.apply()'s
            # own deferred-marker buffering (see its docstring), not from a
            # generated rule, since it lands after the coda, not on this
            # vowel's own token.
            rules.append(RomanizationRule(ipa=vowel.ipa, latin=base_letter))
    return rules


_DOUBLING_EXCLUDED_IPA = frozenset({"h", "j", "w"})


def _generate_doubling_rules(category: OrthographyCategory, inventory: PhonemeInventory) -> list[RomanizationRule]:
    """A ``preceding=("short_vowel",), following=("vowel",)``-conditioned
    doubled-letter rule per consonant, when the category marks a short
    vowel by doubling the *following* onset consonant instead (Dutch
    "zitten" vs "zaten", German "Bett") -- paired with the plain
    unconditioned rule for every other position, the same "conditioned
    variant + unconditioned fallback" pair ``_generate_length_rules``'s
    ``DOUBLING`` branch returns, so a consonant not preceded by a short
    vowel still has a rule to match instead of falling through to a raw,
    unmapped symbol. The ``following=("vowel",)`` condition matters: real
    doubling exists to disambiguate an *intervocalic* consonant's syllable
    affiliation (Dutch "bakken" vs "baken") -- at word-end (or before
    another consonant) there's no such ambiguity, so real orthography
    keeps it single (Dutch "gek", "rekstok", not "gekk"/"rekkstok"); the
    plain rule below already covers that case, since ``apply()``'s
    ``_neighbor_tags`` tags word-end as ``"boundary"``, never ``"vowel"``.
    Skipped for a consonant whose own rendering isn't a single ASCII
    letter -- doubling a digraph ("ch" -> "chch") reads as a typo, not a
    spelling convention, so this only fires for the plain, single-letter
    consonants the doubling convention is actually attested for. Also
    skipped for /h/ (real German/Dutch "h" marks the *preceding* vowel's
    length -- it's never itself geminated, "hh" isn't a real spelling)
    and the glides /j//w/ (doubling a glide letter isn't a real
    convention in any of this project's modeled styles either)."""
    if not category.short_vowel_consonant_doubling:
        return []
    rules: list[RomanizationRule] = []
    for consonant in inventory.consonants:
        if consonant.ipa in _DOUBLING_EXCLUDED_IPA:
            continue
        base_letter = category.exotic_style.get(consonant.ipa, consonant.ipa)
        if len(base_letter) != 1:
            continue
        rules.append(
            RomanizationRule(
                ipa=consonant.ipa, latin=base_letter * 2, preceding=("short_vowel",), following=("vowel",)
            )
        )
        rules.append(RomanizationRule(ipa=consonant.ipa, latin=base_letter))
    return rules


def _consonant_short_counterpart(consonant: Consonant, inventory: PhonemeInventory) -> Consonant | None:
    """The consonant in `inventory` sharing every one of `consonant`'s
    own articulation features except its length -- the same role
    `_short_counterpart` plays for vowels. Matches place/manner/voiced
    *and* the secondary-articulation flags (ejective/aspirated/
    pharyngealized/palatalized/breathy): omitting any of these risks
    matching a *different* phoneme that merely happens to share place/
    manner/voicing -- concretely, real Italian's long plain "lː" (sonno-
    style gemination) and its own separate palatalized "lʲ" symbol
    (approximating /ʎ/, spelled "gli") share place/manner/voicing but
    are not the same consonant at all; matching on those three alone
    let a geminate "lː" incorrectly resolve to "lʲ" as its "short
    counterpart" whenever "lʲ" happened to sort earlier in the
    inventory, doubling into the literal, un-romanized IPA glyphs
    "lʲlʲ" instead of the real "ll"."""
    for other in inventory.consonants:
        if (
            not other.long
            and other.place == consonant.place
            and other.manner == consonant.manner
            and other.voiced == consonant.voiced
            and other.ejective == consonant.ejective
            and other.aspirated == consonant.aspirated
            and other.pharyngealized == consonant.pharyngealized
            and other.palatalized == consonant.palatalized
            and other.breathy == consonant.breathy
        ):
            return other
    return None


def _generate_gemination_rules(category: OrthographyCategory, inventory: PhonemeInventory) -> list[RomanizationRule]:
    """One unconditioned doubled-letter rule per phonemically long/
    geminate consonant with a resolved short counterpart, when the
    category marks gemination (Italian "sono" vs. "sonno"). Unlike
    `_generate_doubling_rules` above (which derives doubling from a
    *neighboring* short vowel), this doubling is unconditioned -- the
    geminate is its own distinct `ipa` symbol, so no `preceding`/
    `syllable` condition is needed, and unlike vowel length there's no
    syllable-position dependency either (a geminate is long everywhere,
    not just in a closed syllable). A long consonant with no short
    counterpart in this inventory falls through untouched -- the
    caller's flat `exotic_style` fallback (which already has an
    unconditioned single-letter entry for every geminate symbol) covers
    it, same as an unpaired long vowel does."""
    if not category.consonant_gemination_marked:
        return []
    rules: list[RomanizationRule] = []
    for consonant in inventory.consonants:
        if not consonant.long:
            continue
        short = _consonant_short_counterpart(consonant, inventory)
        if short is None:
            continue
        base_letter = category.exotic_style.get(short.ipa, short.ipa)
        rules.append(RomanizationRule(ipa=consonant.ipa, latin=base_letter * 2))
    return rules


def _structural_rules(category: OrthographyCategory, inventory: PhonemeInventory) -> dict[str, list[RomanizationRule]]:
    """`{ipa_symbol: [rule, ...]}` for this category's generated
    length/doubling rules against this specific inventory -- the middle
    tier of `_rules_for_symbol`'s priority, between a matched reference
    profile's own deviation and the category's flat fallback letter."""
    by_symbol: dict[str, list[RomanizationRule]] = {}
    for rule in (
        *_generate_length_rules(category, inventory),
        *_generate_doubling_rules(category, inventory),
        *_generate_gemination_rules(category, inventory),
    ):
        by_symbol.setdefault(rule.ipa, []).append(rule)
    return by_symbol


def _rules_for_symbol(
    symbol: str,
    reference: dict[str, list[RomanizationRule]],
    weight_by_symbol: dict[str, float],
    structural: dict[str, list[RomanizationRule]],
    category: OrthographyCategory,
    weighted_profiles: WeightedProfiles,
    rng: random.Random,
    strictness: float = 0.0,
    excluded_spellings: frozenset[str] = frozenset(),
    forced_spellings: dict[str, str] | None = None,
) -> list[RomanizationRule]:
    """The rule(s) a symbol with no old rule to inherit gets, in priority
    order: a matched reference-language deviation (probabilistic, existing
    behavior -- e.g. Dutch's own `vuur`/`vuren` pair) > a category-
    generated structural rule (length/doubling, also new but data-driven,
    so a matched reference profile's own curated rules always still win)
    > a matched reference profile's own *named-anchor* exotic-symbol table
    (e.g. a Dutch-biased language still leans digraph, not Slavic-diacritic,
    for a symbol Dutch's own profile doesn't curate a specific rule for --
    see romanization_gen.py's module docstring) > the scheme's own flat
    fallback letter, for a symbol no active source language has any real
    convention for at all. `strictness` pulls the first roll toward
    certainty (see `_strict_weight`), scaled by `weight_by_symbol`'s own
    entry for this symbol (the heaviest-weighted profile that actually
    curates it, from `_reference_orthography`) -- a matched language's own
    curated rule wins near-outright at strictness=1.0 only when that
    language is also the heaviest (or only) one named; a symbol backed
    only by a lightly-weighted matched language recedes accordingly. The
    contact-table fallback, when more than one matched profile has one,
    picks among them by weighted random choice rather than uniformly -- a
    heavier-weighted language's own table is correspondingly more likely
    to be the one that fills the gap.

    `excluded_spellings` (from `OrthographyForce.exclude_spellings`, empty
    by default and a pure no-op when so -- every `if excluded_spellings`
    guard below short-circuits before touching `rng`, so an unset force
    doesn't shift a single existing seed's own rng draws) makes a tier
    act as if it had no candidate for this symbol when that candidate's
    `latin` is banned, falling through to the next tier -- same "ban the
    rendering, not the sound" shape as phonology's own `PhonotacticsForce.
    exclude_clusters`/`exclude_consonants`. The contact-table tier doesn't
    retry a *different* table when its own weighted pick is excluded --
    same "fall through one level, don't get clever" choice every other
    tier makes here -- it just proceeds to the flat category fallback.

    `forced_spellings` (from `OrthographyForce.force_spellings`) is
    checked first, before any tier above and before touching `rng` --
    a direct answer, not a ban that falls through to something else."""
    if forced_spellings and symbol in forced_spellings:
        return [RomanizationRule(ipa=symbol, latin=forced_spellings[symbol])]
    variants = reference.get(symbol)
    if excluded_spellings and variants:
        variants = [r for r in variants if r.latin not in excluded_spellings] or None
    if variants and rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, strictness * weight_by_symbol.get(symbol, 1.0)):
        return list(variants)
    generated = structural.get(symbol)
    if excluded_spellings and generated:
        generated = [r for r in generated if r.latin not in excluded_spellings] or None
    if generated:
        return list(generated)
    contact_tables: list[dict[str, str]] = []
    contact_weights: list[float] = []
    for profile, weight in weighted_profiles:
        if profile.orthography_category and profile.orthography_category in _CATEGORIES_BY_NAME:
            contact_tables.append(_CATEGORIES_BY_NAME[profile.orthography_category].exotic_style)
            contact_weights.append(weight)
    if contact_tables:
        table = contact_tables[0] if len(contact_tables) == 1 else rng.choices(contact_tables, weights=contact_weights)[0]
        candidate = table.get(symbol, symbol)
        if not (excluded_spellings and candidate in excluded_spellings):
            return [RomanizationRule(ipa=symbol, latin=candidate)]
    fallback = category.exotic_style.get(symbol, symbol)
    if excluded_spellings and fallback in excluded_spellings:
        fallback = symbol
    return [RomanizationRule(ipa=symbol, latin=fallback)]


def _resolve_category(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    requested_style_name: str,
    force: OrthographyForce,
    fallback_factory: Callable[[], OrthographyCategory],
    strictness: float = 0.0,
) -> OrthographyCategory:
    """The shared category-resolution logic both `generate_romanization`
    and `evolve_romanization` use. `force.style` wins outright when set --
    an exact named anchor, no `rng` consumed at all, `ValueError` if the
    name isn't real (forcing is the "guarantee, fail loudly if misspelled"
    channel, unlike `source_languages`' silent best-effort matching).
    Otherwise, each of a matched reference profile's own declared
    `orthography_category` (heaviest-weighted first, `_by_descending_
    weight`) and then `requested_style_name` (the prompt-classifier hint,
    tried last, at unscaled weight -- it isn't tied to any one named
    language) gets one probabilistic shot at winning, scaled by that
    profile's own relative weight -- `strictness` pulls each of those
    shots toward certainty (see `_strict_weight`), so the heaviest-
    weighted matched language's own category wins outright at
    strictness=1.0; nothing winning calls `fallback_factory()` -- a
    *callable*, not a precomputed value, so a caller that doesn't need it
    (a force or a bias already won) never burns its `rng` draws, keeping
    this project's RNG-consumption order stable regardless of which path
    wins. Any other field set on `force` then overrides just that one
    axis on top of whatever was resolved, always."""
    if force.style is not None:
        if force.style not in _CATEGORIES_BY_NAME:
            raise ValueError(f"Unknown orthography style {force.style!r}; valid names: {sorted(_CATEGORIES_BY_NAME)}")
        base = _CATEGORIES_BY_NAME[force.style]
    else:
        candidates: list[tuple[str, float]] = [
            (profile.orthography_category, weight)
            for profile, weight in _by_descending_weight(weighted_profiles)
            if profile.orthography_category
        ]
        if requested_style_name:
            candidates.append((requested_style_name, 1.0))
        base = None
        for candidate_name, weight in candidates:
            if rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, strictness * weight):
                candidate = _CATEGORIES_BY_NAME.get(candidate_name)
                if candidate is not None:
                    base = candidate
                    break
        if base is None:
            base = fallback_factory()
    return _apply_axis_overrides(base, force)


def _first_matched_with(
    weighted_profiles: WeightedProfiles, field_name: str
) -> tuple[ReferenceLanguageProfile | None, float, tuple]:
    """The heaviest-weighted matched reference profile declaring a
    non-empty value for `field_name` (`_by_descending_weight` order), that
    profile's own weight, and the value -- `(None, 0.0, ())` if none does.
    Generic over `capitalized_pos`/`mute_suffix_by_pos` so a future
    profile beyond German/French picks up the same boost automatically."""
    for profile, weight in _by_descending_weight(weighted_profiles):
        value = getattr(profile, field_name)
        if value:
            return profile, weight, value
    return None, 0.0, ()


def _roll_pos_group(rng: random.Random, rate: float, candidates: tuple[PartOfSpeech, ...]) -> tuple[PartOfSpeech, ...]:
    """Fires with probability `rate`; when it does, picks one POS from
    `candidates` (or, if empty, any `PartOfSpeech`), with a further
    `_SECOND_POS_RATE` chance of adding a second, distinct one from the
    same pool -- shared shape for the capitalization and all-caps rolls."""
    if rng.random() >= rate:
        return ()
    pool = list(candidates) if candidates else list(_ALL_PARTS_OF_SPEECH)
    chosen = [rng.choice(pool)]
    remaining = [p for p in pool if p not in chosen]
    if remaining and rng.random() < _SECOND_POS_RATE:
        chosen.append(rng.choice(remaining))
    return tuple(chosen)


def _roll_grammatical_spelling(
    rng: random.Random,
    weighted_profiles: WeightedProfiles,
    allow_all_caps: bool,
    strictness: float = 0.0,
) -> GrammaticalSpelling:
    """Three independent rolls building `core.romanization.GrammaticalSpelling`:

    - Capitalization (`_CAPITALIZATION_BASE_RATE`, low): boosted to
      `_CAPITALIZATION_REFERENCE_BOOST_RATE` only when a matched reference
      profile declares its own `capitalized_pos` (German, today) -- stays
      at the low base rate, and draws from every `PartOfSpeech` rather
      than a specific profile's list, for every other prompt, so this
      doesn't misrepresent a real language (e.g. Dutch) that doesn't
      actually capitalize nouns just for being Germanic-family. `strictness`
      pulls this *symmetrically*: toward certainty when matched, toward
      impossibility (exactly 0% at strictness=1.0) when not -- a strict
      English-source language should never invent capitalization real
      English doesn't have, the same "adhere to everything in the real
      language, not just its sounds" principle `_reference_biased_rate`
      already applies to phonology.
    - All-caps (`_ALL_CAPS_BASE_RATE`, rarer): only ever rolls at all when
      `allow_all_caps` is true (the explicit opt-in gate on
      `core.spec.GenerationSpec`), and even then `strictness` only ever
      suppresses it (never boosts -- no real language does this, so
      there's no "matched" case to pull toward), reaching exactly 0% at
      strictness=1.0 regardless of `allow_all_caps`.
    - Mute suffix (`_MUTE_SUFFIX_BASE_RATE`, same symmetric strictness pull
      as capitalization): when it fires, reuses a matched reference
      profile's own `mute_suffix_by_pos` verbatim if one declares it
      (French, today); otherwise invents one from a random POS paired
      with a random illustrative silent letter -- but at strictness=1.0
      with a matched, non-mute-suffix language (German, English, Dutch),
      it never fires at all.
    """
    _, capitalized_weight, capitalized_candidates = _first_matched_with(weighted_profiles, "capitalized_pos")
    capitalization_rate = _CAPITALIZATION_REFERENCE_BOOST_RATE if capitalized_candidates else _CAPITALIZATION_BASE_RATE
    if strictness > 0.0:
        capitalization_rate = biased_probability(
            capitalization_rate, strictness * capitalized_weight if capitalized_candidates else -strictness
        )
    capitalized_pos = _roll_pos_group(rng, capitalization_rate, capitalized_candidates)

    all_caps_pos = ()
    if allow_all_caps:
        all_caps_rate = _ALL_CAPS_BASE_RATE
        if strictness > 0.0:
            all_caps_rate = biased_probability(all_caps_rate, -strictness)  # no real language does this -- strictness only ever suppresses
        all_caps_pos = _roll_pos_group(rng, all_caps_rate, ())

    _, mute_weight, reference_mute_rules = _first_matched_with(weighted_profiles, "mute_suffix_by_pos")
    mute_suffix_rate = _MUTE_SUFFIX_BASE_RATE
    if strictness > 0.0:
        mute_suffix_rate = biased_probability(
            mute_suffix_rate, strictness * mute_weight if reference_mute_rules else -strictness
        )
    mute_suffix_by_pos: tuple[MuteSuffixRule, ...] = ()
    if rng.random() < mute_suffix_rate:
        if reference_mute_rules:
            mute_suffix_by_pos = reference_mute_rules
        else:
            mute_suffix_by_pos = (
                MuteSuffixRule(pos=rng.choice(_ALL_PARTS_OF_SPEECH), suffix=rng.choice(_MUTE_SUFFIX_LETTERS)),
            )

    return GrammaticalSpelling(
        capitalized_pos=capitalized_pos,
        all_caps_pos=all_caps_pos,
        mute_suffix_by_pos=mute_suffix_by_pos,
    )


def _seed_orthography_profile(
    seed_examples: tuple[SeedExample, ...], inventory: PhonemeInventory
) -> tuple[ReferenceLanguageProfile, float] | None:
    """A pseudo reference profile inferred from the user's own seed words'
    spelling, for the symbols where it's unambiguous -- a word whose own
    letter count doesn't exactly match its own IPA symbol count abstains
    entirely (no partial/digraph guessing: a greedy length-balancing
    scheme could silently misread an intentional digraph, e.g. "aqua" for
    /akwa/, as two independent single-letter rules -- q->k, u->w -- instead
    of one two-letter one, which is worse than contributing nothing; this
    project's own "abstain rather than guess wrong" instinct, already used
    by ``seed_examples.parse_bulk_seed_examples``'s malformed-row handling).
    When multiple words disagree on the same symbol's spelling, majority
    vote wins (ties go to whichever was seen first -- arbitrary but
    deterministic). Folded into ``generate_romanization``'s own
    ``extra_weighted_profiles`` so the *existing* reference-bias machinery
    (``_strict_weight``'s own unconditional 70% soft pull) nudges the rest
    of the spelling scheme toward the same convention -- no new mechanism,
    the same shape the seed-word structural-bias pass already used for
    syllable shape (``phonology_gen.seed_structural_profile``)."""
    symbols = inventory.all_symbols()
    votes: dict[str, dict[str, int]] = {}
    resolved_count = 0
    for example in seed_examples:
        if example.ipa is None:
            continue
        tokens = ipa_tokenizer.symbols_only(example.ipa, symbols)
        spelling = unicodedata.normalize("NFC", example.form).lower()
        if not tokens or len(spelling) != len(tokens):
            continue  # not a transparent one-letter-per-sound spelling -- abstain
        resolved_count += 1
        for symbol, letter in zip(tokens, spelling):
            votes.setdefault(symbol, {}).setdefault(letter, 0)
            votes[symbol][letter] += 1
    if resolved_count == 0:
        return None
    orthography = tuple(
        RomanizationRule(ipa=symbol, latin=max(letters, key=letters.get)) for symbol, letters in votes.items()
    )
    profile = ReferenceLanguageProfile(
        name="seed words", consonants=(), vowels=(), coda_profile="none", max_onset=1, tonal=False,
        orthography=orthography,
    )
    return profile, min(1.0, resolved_count / 5)


def generate_romanization(
    rng: random.Random,
    inventory: PhonemeInventory,
    source_languages: tuple[str, ...] = (),
    requested_orthography_style: str = "",
    forced_orthography: OrthographyForce = OrthographyForce(),
    allow_all_caps: bool = False,
    strictness: float = 0.0,
    source_language_weights: tuple[float, ...] = (),
    extra_weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...] = (),
) -> RomanizationScheme:
    reference, reference_weight_by_symbol = _reference_orthography(
        source_languages, source_language_weights, extra_weighted_profiles
    )
    weighted_profiles = match_profiles_weighted(source_languages, source_language_weights) + extra_weighted_profiles
    effective_strictness = strictness if weighted_profiles else 0.0
    category = _resolve_category(
        rng, weighted_profiles, requested_orthography_style, forced_orthography,
        fallback_factory=lambda: _roll_independent_axes(rng),
        strictness=effective_strictness,
    )
    syllable_boundary_marker = _resolve_syllable_boundary_marker(
        rng, weighted_profiles, category.syllable_boundary_marker, effective_strictness
    )
    stress_accent_marking = _resolve_stress_accent_marking(
        rng, weighted_profiles, category.stress_accent_marking, effective_strictness
    )
    stress_pattern = _resolve_stress_pattern(weighted_profiles)
    word_accent_marking = _resolve_word_accent_marking(rng, weighted_profiles, "", effective_strictness)
    word_accent_realization = _resolve_word_accent_realization(weighted_profiles)
    structural = _structural_rules(category, inventory)
    excluded_spellings = frozenset(forced_orthography.exclude_spellings)
    forced_spellings = dict(forced_orthography.force_spellings)
    rules: list[RomanizationRule] = []
    for symbol in inventory.all_symbols():
        rules.extend(
            _rules_for_symbol(
                symbol, reference, reference_weight_by_symbol, structural, category, weighted_profiles, rng,
                effective_strictness, excluded_spellings, forced_spellings,
            )
        )
    inventory_symbols = frozenset(inventory.all_symbols())
    onset_nucleus_spellings = _resolve_joint_spellings(
        rng, weighted_profiles, effective_strictness, inventory_symbols, "onset_nucleus_spellings"
    )
    nucleus_coda_spellings = _resolve_joint_spellings(
        rng, weighted_profiles, effective_strictness, inventory_symbols, "nucleus_coda_spellings"
    )
    vowel_symbols, legal_onset_clusters, vowel_backness, vowel_length = _scheme_context(inventory)
    grammatical_spelling = _roll_grammatical_spelling(rng, weighted_profiles, allow_all_caps, effective_strictness)
    # punctuation_style is deliberately NOT rolled from this function's own
    # shared `rng` -- generator.py rolls it from its own independent stream
    # and overrides it on the returned scheme afterward (the same "own
    # independent stream" pattern every other follow-up pass in this
    # project already uses), so adding this feature doesn't shift a single
    # existing seed's own inventory/lexicon/grammar output downstream.
    return RomanizationScheme(
        rules=tuple(rules),
        vowel_symbols=vowel_symbols,
        legal_onset_clusters=legal_onset_clusters,
        vowel_backness=vowel_backness,
        vowel_length=vowel_length,
        onset_nucleus_spellings=onset_nucleus_spellings,
        nucleus_coda_spellings=nucleus_coda_spellings,
        category_name=category.name,
        tone_strategy=category.tone_strategy,
        tone_markers=category.tone_markers,
        vowel_length_strategy=category.vowel_length_strategy,
        short_vowel_consonant_doubling=category.short_vowel_consonant_doubling,
        exotic_symbol_style=category.exotic_symbol_style,
        syllable_boundary_marker=syllable_boundary_marker,
        stress_accent_marking=stress_accent_marking,
        stress_pattern=stress_pattern,
        word_accent_marking=word_accent_marking,
        word_accent_realization=word_accent_realization,
        consonant_gemination_marked=category.consonant_gemination_marked,
        grammatical_spelling=grammatical_spelling,
    )


def _apply_orthography_drift(text: str, rng: random.Random, rate: float) -> str:
    """Orthography-only drift: spelling simplification independent of
    pronunciation. Two illustrative, not exhaustive, moves: diacritics
    dropping from writing over time (like "café" -> "cafe" in casual
    English spelling) and the ejective apostrophe mark being dropped from
    spelling even though the sound itself stays ejective. Each mark rolls
    independently."""
    if rate <= 0:
        return text
    decomposed = unicodedata.normalize("NFD", text)
    kept = [ch for ch in decomposed if not (unicodedata.combining(ch) and rng.random() < rate)]
    text = unicodedata.normalize("NFC", "".join(kept))
    return "".join(ch for ch in text if not (ch in _EJECTIVE_SPELLING_MARKS and rng.random() < rate))


_CONTEXT_CONDITIONED_DRIFT_PROBABILITY = 0.4
"""When a consonant's reading drifts, the chance it's a *conditioned*
split (real Latin "c" -- still /k/ before a back vowel, drifted to /s/
before a front one) rather than a flat, unconditional reassignment --
illustrative, not trait-linked."""


def evolve_romanization(
    base_scheme: RomanizationScheme,
    new_inventory: PhonemeInventory,
    rng: random.Random,
    source_languages: tuple[str, ...] = (),
    reform_rate: float = 0.0,
    drift_rate: float = 0.0,
    reading_drift_rate: float = 0.0,
    forced_orthography: OrthographyForce = OrthographyForce(),
    strictness: float = 0.0,
    source_language_weights: tuple[float, ...] = (),
) -> tuple[RomanizationScheme, frozenset[str]]:
    """Orthographic inertia for sound-changed languages, decided per
    *symbol* rather than per word -- so every word sharing a symbol gets
    the exact same spelling for it, the way a real spelling convention
    (or a real spelling reform) applies uniformly across the vocabulary,
    not as an independent per-word coin flip.

    For each symbol still present in both the old scheme and the new
    inventory: with probability ``reform_rate`` it's *reformed* (the old
    rule(s) are dropped and fresh one(s) generated, same as for a genuinely
    new symbol -- a symbol with multiple old context-conditioned rules is
    reformed or kept as a whole group, never split); otherwise it's
    *frozen* (the inherited rule(s) are kept verbatim, even if the
    underlying sound changed -- why real orthographies end up with
    "silent" letters). ``reform_rate`` should be low by default so freeze
    dominates at short time depths -- real spelling reforms are rare,
    discrete events (Dutch's own history: 1804, 1863, 1946/47, 1996, 2005),
    not a continuous process.

    A symbol that would otherwise freeze gets one further, independent
    roll at ``reading_drift_rate``: real *spelling-pronunciation drift*
    (unlike ``reform``, no new grapheme is invented, and unlike freeze,
    the rule's own `ipa` key -- not its `latin` spelling -- is what
    moves: the written form "k" stays exactly "k", but it now renders a
    *different*, nearby symbol going forward -- English "gh" drifting
    from a real consonant to silence, with no spelling reform at all).
    A *consonant* drifting (never a vowel -- its own identity already
    fixes its frontness, so there's nothing to condition on) gets a
    further, independent roll at ``_CONTEXT_CONDITIONED_DRIFT_PROBABILITY``
    for whether this is a flat, unconditional move (the vacated original
    symbol gets its own fresh rule the same way a reformed symbol would)
    or a *conditioned split*: the old grapheme keeps meaning the original
    symbol everywhere, but *also* means the new target specifically
    before a front vowel (real Latin "c" -- still /k/ before a back
    vowel, drifted to /s/ before a front one -- via the already-existing
    ``following=("front_vowel",)`` class tag, no new conditioning
    machinery needed). Either way, an *existing* word whose own sound
    didn't move keeps its own old spelling rather than being swept into
    the new convention (``sound_change.evolve_language``'s own "pre-drift"
    freeze, driven by this function's returned ``reading_drifted`` set) --
    only a newly-coined word, or one whose own sound genuinely moved,
    follows it.

    ``drift_rate`` then independently rolls, per *rule* in the resulting
    scheme, whether ``_apply_orthography_drift`` simplifies its grapheme --
    again decided once per symbol, not per word. Reform, reading drift,
    and (cosmetic) drift run as separate passes (not interleaved per
    symbol) specifically so that varying one rate alone, at a fixed seed,
    doesn't perturb the rng draws the other passes consume -- each stays
    independently comparable, same reasoning as ``sound_change.py``'s
    same-seed-monotonicity tests.

    ``forced_orthography`` behaves exactly as it does in
    ``generate_romanization``, except reference-profile/prompt bias is
    deliberately *not* consulted here (only ``forced_orthography.style``
    can move the category away from what it already was): this keeps a
    language's orthographic family from randomly drifting on every
    evolution run just because ``source_languages`` happens to be set,
    matching the "carried forward, not re-rolled" behavior described
    above -- a force is still honored, as a deliberate, user-triggered
    reform.

    Returns ``(scheme, reading_drifted)`` -- the second element is every
    symbol touched by reading drift this call, from *either* side of a
    reassignment: the *source* (its own old grapheme now spells something
    else) and the *target* (it just inherited an extra, donated spelling
    alternative it didn't have before) -- empty whenever
    ``reading_drift_rate`` never fires. The caller
    (``sound_change.evolve_language``) uses it to tell a genuine *reform*
    (which legitimately re-spells every existing word using the affected
    symbol, the same way a real deliberate reform would) apart from mere
    *reading drift* (which should not retroactively re-spell an existing
    word whose own sound never moved -- only a word's own old grapheme's
    newly-reassigned meaning should affect *future* coinages, not force
    already-written words into the new convention).
    """
    old_by_ipa: dict[str, list[RomanizationRule]] = {}
    for rule in base_scheme.rules:
        old_by_ipa.setdefault(rule.ipa, []).append(rule)
    category = _resolve_category(
        rng, (), "", forced_orthography,
        fallback_factory=lambda: _category_from_scheme(base_scheme),
    )
    reference, reference_weight_by_symbol = _reference_orthography(source_languages, source_language_weights)
    # Only the per-symbol exotic-table fallback consults source_languages
    # here, not the whole-scheme category (see the docstring above) -- a
    # newly-reformed symbol with no curated rule of its own still leans on
    # its lineage's own conventions rather than a fully generic table.
    weighted_profiles = match_profiles_weighted(source_languages, source_language_weights)
    effective_strictness = strictness if weighted_profiles else 0.0
    structural = _structural_rules(category, new_inventory)
    excluded_spellings = frozenset(forced_orthography.exclude_spellings)
    forced_spellings = dict(forced_orthography.force_spellings)

    def fresh_rules_for(symbol: str) -> list[RomanizationRule]:
        return _rules_for_symbol(
            symbol, reference, reference_weight_by_symbol, structural, category, weighted_profiles, rng,
            effective_strictness, excluded_spellings, forced_spellings,
        )

    consonant_symbols = frozenset(c.ipa for c in new_inventory.consonants)

    rules: list[RomanizationRule] = []
    drifted_away: set[str] = set()
    drift_targets: set[str] = set()
    for symbol in new_inventory.all_symbols():
        if symbol in drifted_away:
            continue  # this symbol's own rule(s) already moved to serve another symbol below
        keep_old = symbol in old_by_ipa and rng.random() >= reform_rate
        if keep_old and rng.random() < reading_drift_rate:
            targets = phoneme_fit.neighbours(symbol, new_inventory)
            if targets:
                target = rng.choice(targets)
                # A consonant's own reading can split by context (real
                # Latin "c" -- still /k/ before a back vowel, drifted to
                # /s/ before a front one) rather than always moving
                # wholesale -- a vowel can't condition on its own
                # frontness (its identity already fixes that, see
                # RomanizationRule's own docstring), so this is
                # consonant-only.
                if symbol in consonant_symbols and rng.random() < _CONTEXT_CONDITIONED_DRIFT_PROBABILITY:
                    rules.extend(
                        rule.model_copy(update={"ipa": target, "following": ("front_vowel",)})
                        for rule in old_by_ipa[symbol]
                    )
                    rules.extend(old_by_ipa[symbol])  # unconditioned fallback -- "elsewhere" keeps the old reading
                    drift_targets.add(target)
                    drift_targets.add(symbol)  # not vacated, but still touched -- see reading_drifted below
                    continue
                rules.extend(rule.model_copy(update={"ipa": target}) for rule in old_by_ipa[symbol])
                drifted_away.add(symbol)
                drift_targets.add(target)
                continue
            keep_old = True  # no same-class neighbour to drift onto (e.g. a lone vowel) -- freeze instead
        if keep_old:
            rules.extend(old_by_ipa[symbol])
        else:
            rules.extend(fresh_rules_for(symbol))

    # A symbol whose own rule(s) drifted away needs a fresh one of its own
    # -- unless it already inherited coverage from a *different* symbol's
    # own drift targeting it (checked by `ipa`, not by identity: a short
    # reassignment chain, one symbol's old grapheme now serving another,
    # is a real, acceptable outcome, not a bug to prevent).
    covered = {rule.ipa for rule in rules}
    for symbol in drifted_away:
        if symbol not in covered:
            rules.extend(fresh_rules_for(symbol))

    # Both sides of a drift touch an existing word's own likely spelling:
    # the *source* symbol (its own old grapheme now spells something
    # else, so an existing word using it needs a freshly-generated
    # replacement grapheme) and the *target* symbol (it just inherited an
    # extra, donated spelling alternative it didn't have before, which
    # could just as easily outweigh/replace whatever it already had). The
    # caller freezes an unaffected existing word's own spelling for either.
    reading_drifted = frozenset(drifted_away | drift_targets)

    rules = [
        rule.model_copy(update={"latin": _apply_orthography_drift(rule.latin, rng, drift_rate)})
        for rule in rules
    ]

    new_symbols = frozenset(new_inventory.all_symbols())

    def _evolve_joint_field(old_entries: tuple[JointSpelling, ...], field: str) -> tuple[JointSpelling, ...]:
        # Same "keep verbatim unless reformed, else fall back to a fresh
        # reference-adoption roll" treatment `rules` above already gets,
        # keyed on `first` instead of a single `ipa`, iterating
        # `new_inventory.all_symbols()` (already the stable, deterministic
        # order the loop above uses) rather than a raw `set` of symbols,
        # which would have hash-randomized -- non-reproducible -- order.
        old_by_first: dict[str, list[JointSpelling]] = {}
        for entry in old_entries:
            old_by_first.setdefault(entry.first, []).append(entry)
        resolved: list[JointSpelling] = []
        for symbol in new_inventory.all_symbols():
            keep_old_joint = symbol in old_by_first and rng.random() >= reform_rate
            if keep_old_joint:
                resolved.extend(old_by_first[symbol])
                continue
            candidates: list[JointSpelling] = []
            contributing_weights: list[float] = []
            for profile, weight in weighted_profiles:
                contributed = False
                for entry in getattr(profile, field):
                    if entry.first == symbol and entry.first in new_symbols and entry.second in new_symbols:
                        candidates.append(entry)
                        contributed = True
                if contributed:
                    contributing_weights.append(weight)  # once per profile, not once per entry
            combined_weight = min(1.0, sum(contributing_weights))
            if candidates and rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT, effective_strictness * combined_weight):
                resolved.extend(candidates)
        return tuple(resolved)

    onset_nucleus_spellings = _evolve_joint_field(base_scheme.onset_nucleus_spellings, "onset_nucleus_spellings")
    nucleus_coda_spellings = _evolve_joint_field(base_scheme.nucleus_coda_spellings, "nucleus_coda_spellings")

    vowel_symbols, legal_onset_clusters, vowel_backness, vowel_length = _scheme_context(new_inventory)
    scheme = RomanizationScheme(
        rules=tuple(rules),
        vowel_symbols=vowel_symbols,
        legal_onset_clusters=legal_onset_clusters,
        vowel_backness=vowel_backness,
        vowel_length=vowel_length,
        onset_nucleus_spellings=onset_nucleus_spellings,
        nucleus_coda_spellings=nucleus_coda_spellings,
        category_name=category.name,
        tone_strategy=category.tone_strategy,
        tone_markers=category.tone_markers,
        vowel_length_strategy=category.vowel_length_strategy,
        short_vowel_consonant_doubling=category.short_vowel_consonant_doubling,
        exotic_symbol_style=category.exotic_symbol_style,
        syllable_boundary_marker=category.syllable_boundary_marker,
        stress_accent_marking=category.stress_accent_marking,
        stress_pattern=base_scheme.stress_pattern,
        word_accent_marking=base_scheme.word_accent_marking,
        word_accent_realization=base_scheme.word_accent_realization,
        consonant_gemination_marked=category.consonant_gemination_marked,
        grammatical_spelling=base_scheme.grammatical_spelling,
    )
    return scheme, reading_drifted
