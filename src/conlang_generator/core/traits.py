"""The graded reading of a free-text prompt against a broad set of factors
known to shape real languages (terrain, community structure, contact
history, culture, aesthetics -- see ``generation/prompt_classifier.py`` for
where this gets filled in).

Every float field is ``0.0`` by default, meaning "no textual evidence
either way" -- generation consumers treat that as "use the world-typical
base rate," not as a separate randomization step. Fields are bipolar,
``[-1.0, 1.0]``: a positive value is evidence *for* the named pole (scaling
up toward certainty at ``1.0``), a negative value is evidence for its
*opposite* (scaling down toward impossibility at ``-1.0``) -- see
``generation/trait_bias.py`` for the interpolation. The classifier is
calibrated to rarely report values near +-1.0 -- that calibration is the
safety valve, not a mathematical ceiling. A user who wants a guaranteed
outcome regardless of the prompt's wording should use the CLI's separate
``force_*`` fields on ``GenerationSpec`` instead.

Fields are grouped by whether current generation code actually consumes
them yet -- see the module docstring in ``generation/prompt_classifier.py``
and ``architecture/OVERVIEW.md`` for which is which. Unconsumed fields are
still extracted and stored so nothing the classifier notices is thrown away.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

GRADED_TRAIT_FIELDS: tuple[str, ...] = (
    "isolation",
    "altitude",
    "community_scale",
    "contact_intensity",
    "social_hierarchy",
    "orality_literacy",
    "evidentiality_culture",
    "spatial_reference",
    "ritual_register",
    "aesthetic_harshness",
    "tonal_friendliness",
    "taboo_register",
    "terrain_communication_distance",
    "phonotactic_restrictiveness",
    "tone_sandhi",
    "fricative_density",
    "nasality",
    "vowel_richness",
    "consonant_richness",
    "vowel_length_affinity",
    "consonant_length_affinity",
    "word_length_preference",
    "vowel_reduction_affinity",
    "compound_likelihood",
)
"""7 of these (``fricative_density`` through ``vowel_reduction_affinity``)
were added in one pass, direct user request after a brainstorm
("I wonder if there can be more phonology traits in generation... help
me come up with some more possible traits" -> "I like all of them.
Implement all."). All 7 are phonology-generation-only, confirmed by the
same grepping discipline `PHONOLOGY_ONLY_TRAIT_FIELDS`'s own docstring
already uses -- see that constant below for exactly where each one
plugs in.

``consonant_length_affinity`` was added in a later, separate pass -- direct
user feedback on a generated language ("much less frequent doubling of
consonants, more frequent doubling on vowels"): `vowel_length_affinity`
already existed but had no consonant-side counterpart, and neither trait
actually affected *usage* frequency once a long phoneme was already in the
inventory (only whether it joined at all) -- see `PHONOLOGY_ONLY_TRAIT_
FIELDS`'s own docstring for both fixes. Phonology-generation-only, same as
its vowel-side sibling.

``compound_likelihood`` (the 23rd before `consonant_length_affinity`, now
the 24th overall) was added in a later, separate pass --
a word-formation feature (compounding/derivation/ablaut-style relatedness
instead of always coining a fresh root), *not* phonology-only (it touches
the lexicon/grammar coinage path, see `generation.derivation_gen`) and not
in `EVOLUTION_TRAIT_FIELDS` either (not read anywhere in `sound_change.py`'s
own evolution path -- see docs/DEFERRED.md's own "frequency-resistant
sound change"/"compound ossification" entries for why that's a separate,
later follow-up, not this one)."""

PHONOLOGY_ONLY_TRAIT_FIELDS: tuple[str, ...] = (
    "altitude",
    "aesthetic_harshness",
    "phonotactic_restrictiveness",
    "tonal_friendliness",
    "tone_sandhi",
    "fricative_density",
    "nasality",
    "vowel_richness",
    "consonant_richness",
    "vowel_length_affinity",
    "consonant_length_affinity",
    "word_length_preference",
    "vowel_reduction_affinity",
)
"""The subset of `GRADED_TRAIT_FIELDS` read *only* by `generation.
phonology_gen` in the fresh-generation path (confirmed by grepping every
module under `generation/` for each of the 15 field names, not assumed
from the docstrings above) -- the allowlist `generation.generator.
regenerate_phonology` accepts, since editing any other trait could also
shift `generation.grammar_gen`'s own typological choices, breaking that
function's own "grammar comes out identical" guarantee (see docs/
DEFERRED.md's "Tweaking an existing language" item 2). `tonal_
friendliness`/`tone_sandhi` were added to this constant in a second
audit (direct user request: "include all the other phonology traits in
tweak") -- both gate tone-system generation in `phonology_gen.py` alone
(whether the language is tonal at all, and its sandhi-rule richness),
never touching `grammar_gen.py` or any other grammar-adjacent module
(`pronoun_gen.py`/`inflection_gen.py`/`np_followups_gen.py`/`word_class_
gen.generate_word_classes`).

Several more near-misses worth recording here, not just in that item's
own history: `isolation`/`community_scale`/`contact_intensity`/`social_
hierarchy`/`evidentiality_culture`/`spatial_reference` all *look*
phonology-adjacent but are each read by a grammar-adjacent module too
(`grammar_gen.py` for the first three, `pronoun_gen.py`/`inflection_
gen.py`/`np_followups_gen.py` respectively for the last three), so all
six stay excluded -- deliberately not wired into Tweak yet (grammar
would need its own "regenerate but keep identical" guarantee extended to
cover them first, not attempted here). `terrain_communication_distance`/
`orality_literacy` are read only by `generation.sound_change`
(evolution), never by a fresh `phonology_gen` roll, so including either
here would be a silent no-op outside evolution -- both excluded.
`ritual_register`/`taboo_register` aren't consumed by *anything* in
either path yet (see docs/DEFERRED.md) -- also excluded, for the same
"would be a silent no-op" reason.

The 7 newest fields (`fricative_density` through `vowel_reduction_
affinity`) are each confirmed phonology_gen.py/lexicon_gen.py-only too:
`fricative_density`/`nasality`/`vowel_richness`/`consonant_richness`/
`vowel_length_affinity` only ever bias a `_select_consonants`/`_select_
vowels` inclusion roll; `word_length_preference` only ever biases
`lexicon_gen.choose_syllable_count`'s own weighted choice;
`vowel_reduction_affinity` only ever biases `lexicon_gen.py`'s own
`reduce_unstressed_vowels` boolean for a language with no matched
source language. None of the seven are read by `grammar_gen.py` or any
other grammar-adjacent module.

`consonant_length_affinity` (the 13th member of this constant, added in
a later pass alongside the sibling fix below) is confirmed
phonology_gen.py-only too: it only ever biases `_select_consonants`'s
own geminate-group inclusion roll, the exact consonant-side counterpart
`vowel_length_affinity` never had. Both were also extended, in the same
pass, to actually shift *usage* frequency once a long phoneme already
exists in the inventory, not just whether it exists at all: a long
vowel/geminate consonant's own stored `prevalence` -- the weight
`word_builder.weighted_choice` draws on during syllable-building -- used
to stay at its fixed global-pool default regardless of how strongly
either trait pushed for or against it, so a language whose long vowels
happened to already be included (common even at the neutral default)
saw literally no behavioral difference from this trait at any value.
Both selectors now store each kept long phoneme's own already-computed,
trait-and-reference-biased acceptance rate as its `prevalence` instead
of leaving the pool default untouched -- the same "reuse the rate you
already rolled" fix in both places."""

EVOLUTION_TRAIT_FIELDS: tuple[str, ...] = (
    "altitude",
    "contact_intensity",
    "orality_literacy",
    "aesthetic_harshness",
    "tonal_friendliness",
    "terrain_communication_distance",
)
"""The subset of `GRADED_TRAIT_FIELDS` actually read anywhere in
`generation.sound_change`'s own evolution call path (confirmed by
grepping `sound_change.py` for every field name and tracing each helper
it calls, not assumed) -- found answering a direct user question after
the web UI's own Evolve tab showed all 15 fields, the same as Generate:
`altitude`/`aesthetic_harshness` bias ejective drift; `contact_intensity`
biases consonant-cluster simplification, lexical-replacement rate,
orthography drift/reform, *and* tonal-language detonalization (the real
Swahili case); `orality_literacy` anchors both pronunciation and spelling
against drift; `tonal_friendliness`/`terrain_communication_distance` both
resist vowel reduction, for two independent real reasons (tone and loud/
long-distance speech both need distinct vowel quality) -- neither one
has any effect on whether the tone *system* itself changes (see
`_evolve_tone_system`, which reads only `contact_intensity`).

The other 9 of the 15 `GRADED_TRAIT_FIELDS` are real, documented, and
still consumed -- just never by anything `evolve_language` calls:
`isolation`/`community_scale`/`social_hierarchy`/`evidentiality_culture`/
`spatial_reference`/`phonotactic_restrictiveness`/`tone_sandhi` are read
only by fresh-generation modules (`grammar_gen.py`, `phonology_gen.py`,
`pronoun_gen.py`, `inflection_gen.py`, `np_followups_gen.py`); `ritual_
register`/`taboo_register` aren't consumed by *anything* yet, generation
or evolution alike (see `docs/DEFERRED.md`). The web UI's Evolve tab uses
this allowlist to show only these 6 as trait-override rows, rather than
all 15 -- unlike `PHONOLOGY_ONLY_TRAIT_FIELDS`, this is a display-only
restriction (`generation.webui.app.EvolveRequest.trait_overrides` still
accepts any of the 15 through the API/CLI, since setting one of the other
9 during evolution is a harmless no-op, not a correctness risk the way a
Tweak-phonology trait touching grammar would be)."""


class TraitProfile(BaseModel, frozen=True):
    # -- Consumed by generation today (see phonology_gen.py / grammar_gen.py) --
    isolation: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: geographic/social isolation -- nudges uvular presence,
    ergative alignment, and morphology toward polysynthetic/agglutinative.
    Negative: well-connected/cosmopolitan -- suppresses the same."""
    altitude: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: high-altitude terrain -- nudges ejective consonants
    (Everett 2013). Negative: lowland/coastal -- suppresses them."""
    community_scale: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: small, tight-knit community -- nudges morphology toward
    polysynthetic/agglutinative (Trudgill). Negative: large, diffuse
    community -- suppresses that nudge."""
    contact_intensity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: heavy contact/trade/creolization history -- nudges
    morphology toward isolating/analytic, opposing ``isolation``/
    ``community_scale``. Negative: little outside contact."""
    aesthetic_harshness: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: harsh/guttural. Negative: soft/melodic. Re-weights
    consonant pool selection either way."""
    tonal_friendliness: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: cultural/practical affinity for lexical tone -- nudges the
    tone system on. Negative: evidence the language explicitly is not
    tonal -- suppresses it below the world-typical base rate."""
    phonotactic_restrictiveness: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a tight, rigid canonical syllable shape where only a
    small, fixed set of onset+nucleus combinations actually occur
    (Japanese/Mandarin-like). Negative: loose, permissive combinations
    with only a handful of gaps (most Indo-European languages). Only
    matters when no source_languages are active -- see
    generation/phonology_gen.py's blacklist/whitelist mode roll."""

    tone_sandhi: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: pervasive tone change between neighbouring syllables in
    connected speech (Mandarin's third-tone rule and beyond) -- raises the
    chance a tonal language keeps its source language's sandhi rules and
    invents new ones. Negative: evidence the language has none. Only
    matters for tonal languages. A source-language strictness of ``1.0``
    keeps the matched profiles' real rules regardless (see
    ``generation.phonology_gen.resolve_tone_sandhi``)."""
    evidentiality_culture: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a culture that marks evidentiality richly -- lowers the
    chance a language rolls "no evidentiality" at all, redistributing that
    weight proportionally across the three richer ``EVIDENTIAL_SYSTEMS``
    (see ``generation.inflection_gen.roll_aspect_followups``). Negative:
    today's flat rate, same as ``0.0``."""
    spatial_reference: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a culture for which precise spatial reference matters --
    raises the roll rate specifically for the locative/ablative/allative
    cases (not instrumental/comitative, which are about means/
    accompaniment rather than location; see
    ``generation.np_followups_gen.roll_round_three``). Negative: today's
    flat rate, same as ``0.0``."""
    social_hierarchy: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a hierarchical culture -- raises the chance a language
    rolls ``honorific_you``/``referent_honorifics`` at all (see
    ``generation.pronoun_gen.roll_pronoun_system``). Negative: today's
    flat rate, same as ``0.0``."""
    fricative_density: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: many fricatives/sibilants -- raises the acceptance rate
    for every member of ``generation.phonology_gen._FRICATIVE_POOL``,
    independent of ``aesthetic_harshness``'s own *which* ones get picked
    (this is *how many*). Negative: very few or none at all -- several
    real Australian Aboriginal languages genuinely have no fricatives."""
    nasality: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: heavy vowel nasalization (French/Portuguese-like) --
    raises the acceptance rate for every nasalized member of
    ``generation.phonology_gen._VOWEL_EXTRAS``. Negative: no nasalized
    vowels at all."""
    vowel_richness: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a large, elaborate vowel inventory (Danish/English-
    like) -- raises the acceptance rate for every optional member of
    ``generation.phonology_gen._VOWEL_EXTRAS`` (the near-universal
    anchor vowels every language has regardless are untouched).
    Negative: a small, minimal inventory (Arabic/Quechua-like)."""
    consonant_richness: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a large, elaborate consonant inventory -- raises the
    acceptance rate for the optional nasal/fricative/approximant/exotic
    tiers in ``generation.phonology_gen._select_consonants`` (the
    ejective/uvular/aspirated/pharyngealized groups stay ``altitude``/
    ``isolation``'s own territory, to avoid two traits fighting over the
    same roll). Negative: a small, minimal inventory."""
    vowel_length_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: phonemic vowel-length contrasts -- raises the
    acceptance rate for every long-vowel member of ``generation.
    phonology_gen._VOWEL_EXTRAS``, and that same acceptance rate also
    becomes the long vowel's own stored ``prevalence`` (how often
    ``word_builder.weighted_choice`` actually picks it once it's in the
    inventory), so a strongly negative value also makes an already-
    included long vowel show up more rarely in real words, not just
    make inclusion less likely in the first place. Negative: no length
    distinction at all, or (short of that) rarer use of what length
    distinction the language does have."""
    consonant_length_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """The consonant-side counterpart to ``vowel_length_affinity``, same
    shape: positive raises the acceptance rate for
    ``generation.phonology_gen._GEMINATE_GROUP`` as a whole (real
    Italian/Finnish/Japanese-style geminate consonants) and becomes each
    kept geminate's own stored ``prevalence``; negative suppresses both
    inclusion and, for a geminate that's in the inventory regardless
    (e.g. from a matched source language), how often it actually gets
    used."""
    word_length_preference: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: long, elaborate words -- tilts ``generation.lexicon_
    gen.choose_syllable_count``'s own weighted choice toward more
    syllables, composed with (not replacing) a matched source
    language's own curated average and the per-gloss basicness tilt.
    Negative: short, economical words."""
    vowel_reduction_affinity: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: stress-timed rhythm -- unstressed vowels reduce toward
    a central quality (English/German/Portuguese-like), the real
    phenomenon behind a "musical"/"flowing" vs. "staccato" speech
    impression. Negative: syllable-timed rhythm -- every vowel keeps its
    full quality regardless of stress (French/Spanish/Turkish/Finnish-
    like). Only applies when no matched source language already settles
    this one way or the other (see ``generation.lexicon_gen``'s own
    ``reduce_unstressed_vowels``) -- a real curated profile always wins
    outright."""
    compound_likelihood: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Positive: a language that favors building new words out of existing
    ones (compounding, or an affixal/ablaut derivation) over coining a
    fresh, unrelated root -- the real mechanism behind Mandarin's own heavy
    compounding (电脑 "electric-brain" = computer) at one extreme. Negative:
    a language that prefers a fresh root even where a real, flagged
    relatedness exists (Monday/understand-style English, which rarely
    recomposes). Composed with -- not a substitute for -- a per-part-of-
    speech multiplier (nouns compound far more than verbs cross-
    linguistically, function words essentially never) and a hard
    suppression for ``lexicon_gen._CORE_MEANING_GLOSSES`` (frequent/basic
    words are definitionally the ones nothing else has been built from
    yet). See ``generation.derivation_gen``'s own word-formation-strategy
    docstring for the full mechanism."""

    # -- Extracted and stored, not yet consumed by generation --
    orality_literacy: float = Field(default=0.0, ge=-1.0, le=1.0)
    ritual_register: float = Field(default=0.0, ge=-1.0, le=1.0)
    taboo_register: float = Field(default=0.0, ge=-1.0, le=1.0)
    terrain_communication_distance: float = Field(default=0.0, ge=-1.0, le=1.0)

    source_languages: tuple[str, ...] = ()
    """Named real languages this conlang is meant to evoke or mix -- matched
    against ``generation.reference_languages`` and used throughout
    generation (phonology/orthography/grammar) as a soft, non-exclusive
    bias, however many are named. See ``source_language_strictness`` for
    the dial that turns that bias into a hard restriction."""
    source_language_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """How closely generation hews to ``source_languages``' own declared
    phonology/orthography/grammar. ``0.0`` (the default) reproduces
    today's existing soft, non-exclusive influence exactly. ``1.0``
    hard-restricts every reference-bias mechanism in the pipeline to (the
    union of) their own declared values -- drawing freely across multiple
    named languages, but never from outside all of them. Gradeable in
    between. See ``generation.trait_bias.biased_probability``, the shared
    interpolation this reuses throughout."""
    phoneme_size_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """Level 1 of roadmap section 1's hierarchical strictness (``docs/
    ROADMAP.md``) -- the first dial carved out of what the single
    ``source_language_strictness`` used to conflate. How closely the
    generated consonant/vowel inventory's own *size* (count of phonemes,
    not which ones) matches the weighted combination of ``source_
    languages``' own real inventory size. ``0.0`` (the default): size is
    whatever today's existing trait-driven probabilistic draw (richness
    traits, the ``_MIN_CONSONANTS``/``_MIN_VOWELS`` floor) happens to
    produce -- a no-op, byte-identical to this field not existing at all.
    ``1.0``: the realized size, after padding/trimming, is the source's
    own weighted-average size exactly (rounded). In between, the realized
    size is still this run's own organic draw pulled only a *fraction* of
    the way toward the source's size -- never an independent re-roll, so
    the dial's own effect still varies seed to seed, only its *pull* is
    fixed by this field ("a random roll except at exactly 1.0," per the
    roadmap's own framing). Padding prefers the source's own curated
    palette (the same ranking ``phonology_gen._ensure_floor`` already
    uses); trimming removes the weakest, least-reference-backed members
    first, never below the existing ``_MIN_CONSONANTS``/``_MIN_VOWELS``
    floor and never a seed-example-forced or reference-only-forced
    symbol. Draws nothing from ``rng`` -- a pure deterministic pad/trim
    over the already-drawn inventory (see ``phonology_gen._apply_
    phoneme_size_strictness``), so this dial never shifts any other
    draw's own *position* in the ``":phonology"`` rng stream, or the
    shared ``rng`` grammar/lexicon-coining read from. That is **not**
    the same as leaving grammar/lexicon unchanged, though -- confirmed
    directly, and a real, generalizable finding, not specific to this
    field: grammar's own inflectional-affix forms and the lexicon's own
    coined words are built *from* the phonology's own inventory, so
    whenever tuning this dial actually changes which symbols end up in
    the inventory, grammar and lexicon content can change too, through
    that direct *content* dependency -- the same "an independent stream
    isn't a complete guarantee" failure mode the design principles above
    describe for romanization (section 7), just via a different, more
    pervasive channel (inventory membership itself, not an orthography-
    aware collision check). Measured: two fresh generations differing
    only in this field, where the inventory ends up genuinely different
    in size, differ in grammar and lexicon ``ipa`` too; the same two
    generations at a seed where the organic draw already happens to sit
    at the target size (so the inventory comes out identical either way)
    leave grammar and lexicon ``ipa`` byte-identical as well. So the only
    unconditional guarantee is: no extra draws, no shifted stream
    position, and a true no-op whenever the inventory itself doesn't
    change -- not "grammar/lexicon never change." Not in
    ``GRADED_TRAIT_FIELDS`` -- same precedent as ``source_language_
    strictness``/``romanization_mapping_strictness``/``source_word_
    strictness``, each with its own dedicated CLI flag (``--phoneme-
    size-strictness``) instead of going through generic ``--trait``.
    Like ``source_language_strictness`` itself, only meaningful for
    *fresh* generation today -- no ``regenerate_*`` tweak entry point
    exists for it yet (mirroring that same gap for ``source_language_
    strictness``)."""
    phoneme_inventory_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """Level 3 of roadmap section 1's hierarchical strictness ("individual
    sounds," ``docs/ROADMAP.md``) -- within the inventory, what fraction of
    *individual* symbols are the matched ``source_languages``' own specific
    curated symbol vs. random/other. ``0.0`` (the default): a no-op, same
    behavior as today. ``1.0``: every ungrouped symbol roll
    (``phonology_gen._reference_biased_rate`` -- stop/affricate pairs, the
    glottal stop, nasals, fricatives, approximants, exotics, vowel extras)
    and every already-fired group's own per-*member* grading
    (``_strict_group_members``) hard-restricts to the source's own palette;
    ``_ensure_floor``'s padding-to-the-floor preference and
    ``_force_include``'s reference-only-symbol gate follow the same pull.
    Gradeable in between, same ``biased_probability`` interpolation every
    other strictness dial here reuses. Deliberately narrower than
    ``source_language_strictness``'s own current role in fresh generation:
    whether a whole *group* fires at all (``_group_reference_bias`` -- the
    ejective/uvular/aspirated/etc. series) is level 2's own "tag-bucket
    share" territory, not yet built, and stays on `source_language_
    strictness` for now; cluster legality, coda-profile biasing, tone, and
    vowel-harmony/word-accent clamps are language-wide or cluster-level
    facts, out of §1 entirely, and also stay on `source_language_
    strictness` unchanged.

    **Narrower rng guarantee than `phoneme_size_strictness`'s own,
    confirmed directly, not just by analogy.** This field draws from the
    same already-isolated ``":phonology"`` stream every other phonology-
    only trait does, so it never touches the *shared* `rng` grammar/
    lexicon read from directly. But unlike `phoneme_size_strictness`
    (a pure pad/trim that takes no ``rng`` at all), this field's own
    mechanism (`phonology_gen._reference_biased_rate`/`_group_reference_
    bias`/`_strict_group_members`) *does* consume `rng.random()`
    conditionally -- e.g. the stop/affricate-pair loop only rolls a
    pair's voiced member at all if its voiceless member's own roll
    passed first, and this field's bias can flip that first roll's
    outcome without changing the eventual inventory. Confirmed by direct
    instrumentation: one seed/profile pair whose final inventory came out
    byte-identical between `0.0` and `1.0` still consumed a different
    number of ``":phonology"``-stream draws (388 vs. 391) getting there,
    so `syllable_structure` -- built from later draws on that *same*
    stream -- differed anyway. So an unchanged inventory does **not**
    guarantee unchanged `syllable_structure`, let alone grammar/lexicon,
    for *this* field -- a strictly narrower guarantee than `phoneme_
    size_strictness`'s own "no extra draws, no shifted stream position."
    Whenever this dial actually changes which symbols end up in the
    inventory, grammar and lexicon, built *from* that inventory, can
    change too, same as always -- but even when it doesn't, this stream-
    position channel can still ripple downstream. Not in
    ``GRADED_TRAIT_FIELDS``; its own dedicated CLI flag
    (``--phoneme-inventory-strictness``); fresh-generation only, same gap
    as `source_language_strictness`/`phoneme_size_strictness`."""
    phoneme_frequency_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """The companion to ``phoneme_inventory_strictness`` -- not whether a
    symbol is *in* the inventory, but how closely its own in-word sampling
    *frequency*, once it's in, tracks the matched ``source_languages``' own
    measured per-symbol frequency (separately for onset/nucleus/coda
    position). Feeds ``phonology_gen._resolve_position_multipliers``
    directly -- see that function's own docstring for the exact mechanics
    (a sampling-weight multiplier, linearly interpolated from ``1.0`` at
    ``0.0`` toward the matched profile's own tiered weight at ``1.0``, not
    a probability). ``0.0`` (the default): a no-op, every symbol keeps its
    plain global-pool ``prevalence``, same as today. Unlike `phoneme_
    inventory_strictness`'s own narrowed guarantee above, this field's own
    mechanism (`_resolve_position_multipliers`) takes no ``rng`` at all --
    a pure lookup/interpolation that sets static multiplier values, never
    calls `rng.random()` -- so it genuinely has `phoneme_size_strictness`'s
    own stronger "no extra draws, no shifted stream position" guarantee,
    not the weaker one. Still not "grammar/lexicon never change," though:
    it never changes the inventory itself, but still biases which symbols
    the shared `rng`'s own word-building draws favor, so lexicon content
    can differ even with a byte-identical inventory and an unshifted
    stream position. Not in ``GRADED_TRAIT_FIELDS``; its own dedicated
    ``--phoneme-frequency-strictness`` flag; fresh-generation only, same
    gap as every other §1 dial."""
    phoneme_character_inventory_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """Level 2 of roadmap section 1's hierarchical strictness ("group
    share," ``docs/ROADMAP.md``) -- the type-level half; the token-level
    companion, ``phoneme_character_frequency_strictness`` below, grades how
    closely the *share* devoted to a tag bucket matches the source's own
    measured share instead. Does the generated inventory's own presence/absence of
    each *marked* phonological feature match the matched ``source_
    languages``' own attested presence/absence -- e.g. "this language has
    ejectives" or "this language has clicks," not yet "25% of its stops
    are ejective." Checked over a fixed set of boolean marked-feature
    fields, deliberately narrower than the roadmap's own full "universal
    axis" list (place, manner, voiced, height, backness, rounded
    included): those "boring" axes are too universal to usefully gate --
    an ordinary ``/p/`` already matches most sources on manner=stop and
    voiced=false alone, so almost nothing would ever count as unmatched.
    Consonants: ``ejective``, ``aspirated``, ``pharyngealized``, ``long``
    (geminate), ``palatalized``, ``breathy``, ``click``. Vowels: ``long``,
    ``diphthong``, ``nasalized``. Also deliberately out of scope: `place`-
    based marked values (the uvular group, and the alveolo-palatal group,
    which has no dedicated ``Place`` enum value at all) and the pre-/post-
    aspiration ambiguity (``phonology_gen._PRE_ASPIRATED_GROUP`` reuses
    the same ``aspirated`` flag ``_ASPIRATED_GROUP`` does, so this
    mechanism can't tell them apart) -- known, accepted limitations of the
    boolean-flag approximation, not silently papered over.

    ``0.0`` (the default): a no-op, same behavior as today. ``1.0``: for
    each marked field where the matched source(s) attest it (any curated
    symbol in their own ``consonants``/``vowels`` list has that field
    `True`) but the drawn inventory currently has no member with it, a
    representative member is added (ranked by ``(not in reference_
    symbols, -prevalence)``, the same ranking ``_ensure_floor`` uses); for
    each field the drawn inventory has but no matched source attests,
    every non-``must_include`` member with it is removed (never below the
    existing ``_MIN_CONSONANTS``/``_MIN_VOWELS`` floor). In between,
    mismatched fields are corrected in a fixed, stable order up to
    ``round(strictness * number_of_mismatches)`` of them -- deterministic,
    no independent re-roll, the same "pulled only a fraction of the way"
    shape ``phoneme_size_strictness`` already uses for size, and for the
    same reason: draws nothing from ``rng``, so this dial never shifts any
    other draw's own position in the ``":phonology"`` stream (see
    ``phonology_gen._apply_phoneme_character_inventory_strictness``). Runs
    as a post-hoc corrective pass after the organic draw (including
    ``phoneme_inventory_strictness``'s own per-symbol grading) and before
    ``phoneme_size_strictness``'s final count pad/trim -- it does **not**
    touch ``_group_reference_bias`` (whether a whole hardcoded group fires
    at all stays on `source_language_strictness`, unchanged). Same
    byte-identity caveat as every other §1 dial: no extra draws is
    guaranteed, "grammar/lexicon content stays unchanged" is not --
    whenever this dial actually changes inventory membership, grammar and
    lexicon, built *from* that inventory, can change too. Not in
    ``GRADED_TRAIT_FIELDS``; its own dedicated CLI flag (``--phoneme-
    character-inventory-strictness``); fresh-generation only, same gap as
    every other §1 dial."""
    phoneme_character_frequency_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """The token-level half of roadmap section 1's level 2 -- the companion
    to ``phoneme_character_inventory_strictness`` above, not whether a
    marked feature is *in* the inventory at all but how closely the *share*
    of in-word sampling weight it commands, once it's in, tracks the
    matched ``source_languages``' own measured share. Operates over the
    same fixed marked-axis sets ``phoneme_character_inventory_strictness``
    uses (consonants: ``ejective``, ``aspirated``, ``pharyngealized``,
    ``long``, ``palatalized``, ``breathy``, ``click``; vowels: ``long``,
    ``diphthong``, ``nasalized``), one position (onset/nucleus/coda) at a
    time, since the same marked feature can be common in one position and
    rare in another for the same language.

    The matched profiles' own ``{onset,nucleus,coda}_frequency_tiers`` --
    curated by word-type productivity, not raw token counts; see
    ``ReferenceLanguageProfile``'s own docstring -- is the only real sample
    this project has of in-word usage, and real profiles curate only 16-48
    tiered symbols per position (surveyed directly), so a marked axis can
    easily show zero or one tagged example purely by how small that sample
    is, not because the source actually avoids it. Confidence-scaled for
    exactly that reason, per ``docs/ROADMAP.md``'s own Design principles
    section: ``effective_strictness = strictness * min(1.0, tag_bearing_
    tiered_symbol_count / 2)`` -- zero confidence at zero or one tag-
    bearing tiered symbol, full confidence at two or more. See
    ``phonology_gen._apply_phoneme_character_frequency_strictness``'s own
    docstring for the exact mechanics (a shared multiplicative correction
    factor applied to every legal, tag-bearing symbol's existing sampling
    multiplier, composing with ``phoneme_frequency_strictness``'s own
    per-symbol result rather than overriding it).

    ``0.0`` (the default): a no-op, same behavior as today, same ``_resolve_
    position_multipliers`` result as without this field. Never fabricates
    a symbol that isn't legal at that position -- abstains entirely for any
    axis with zero legal tag-bearing symbols there, or that no matched
    profile curates tiered data for at that position. Takes no ``rng`` at
    all (a pure lookup/interpolation over the already-resolved multiplier
    tuple), so it carries `phoneme_frequency_strictness`'s own stronger
    guarantee, not `phoneme_character_inventory_strictness`'s or
    `phoneme_inventory_strictness`'s weaker one: no extra draws, no shifted
    stream position. Still not "lexicon never changes," though -- it
    biases which symbols the shared `rng`'s own word-building draws favor,
    so lexicon content can differ even with an unshifted stream position
    and a byte-identical inventory. Not in ``GRADED_TRAIT_FIELDS``; its own
    dedicated ``--phoneme-character-frequency-strictness`` flag; fresh-
    generation only, same gap as every other §1 dial."""
    romanization_mapping_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """The separate dial for *spelling* (``source_language_strictness`` above
    only governs which sounds/phonology/grammar are allowed, not how they get
    written down). How often a symbol with no inherited rule adopts a matched
    ``source_languages`` profile's own curated romanization convention
    outright, instead of falling through to a structurally-generated or
    generic fallback rule -- see ``generation.romanization_gen._rules_for_
    symbol``/``_strict_weight``, which this feeds instead of
    ``source_language_strictness``. ``0.0`` (the default) reproduces today's
    existing soft bias exactly (``_strict_weight`` is a no-op at ``0.0``).
    ``1.0`` pulls that adoption roll toward certainty. Fresh generation draws
    romanization from its own independent rng stream
    (``f"{spec.seed}:romanization"``), so tuning this dial alone never
    reshuffles the shared ``rng`` grammar/lexicon-coining draw from (verified:
    that stream's own draw sequence is byte-identical regardless of this
    field). It also leaves the core lexicon's own chosen words and their
    ``ipa`` untouched in every case measured so far. Comparing two *fresh*
    generations that differ only in this field can still very occasionally
    turn up a different exponent for an *inflectional affix*, though:
    ``inflection_gen.resolve_collisions``/``derivation_gen.roll_derivation``/
    ``paradigm_gen.roll_paradigms`` deliberately re-roll an affix whenever its
    *spelled* form collides with another one, so a changed romanization
    scheme can occasionally change which affixes count as colliding -- a
    pre-existing, intentional avoidance of two different affixes spelling
    identically, not a stream-position artifact. ``generator.
    regenerate_romanization`` (tweaking an *already-saved* language) sidesteps
    that entirely -- it never re-runs those three functions at all, so its
    own guarantee is unconditional: grammar always comes out byte-identical,
    confirmed at real vocabulary scale too, not just in a small test."""
    source_word_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """The separate dial for real *words* (``source_language_strictness``
    above only governs which sounds are allowed). It decides both how many
    pregenerated meanings follow a real ``source_languages`` word and how
    closely they follow it -- ``0.0`` (default) uses none, ``1.0`` makes
    every word an exact copy of the real one; in between, words are looser
    variants restricted to the allowed sounds. See ``generation/
    real_words.py``. A high value with a much lower sound strictness is
    allowed but warned about (a split vocabulary)."""
    syllable_splice_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    """A third, independent dial for ``source_languages``-derived vocabulary,
    alongside ``source_language_strictness`` (sounds) and
    ``source_word_strictness`` (whole real words): the per-word chance that a
    freshly coined word is built by splicing together syllables lifted from
    ``source_languages``' own curated real vocabulary, instead of generating
    one from this run's own rolled inventory the normal way. ``0.0`` (the
    default) never splices, reproducing today's behavior exactly; ``1.0``
    splices every coined word. Unlike ``source_word_strictness``, which
    copies/deviates one real word *whole* per gloss, this recombines
    syllable-sized fragments from (potentially many) different real words
    into a word with no real-world counterpart at all -- see
    ``generation/syllable_splice.py``. A no-op without a matched
    ``source_languages`` entry that has curated real vocabulary."""
    syllable_splice_deviation_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    """What fraction of spliced syllables get a replacement: one roll per
    syllable (not three independent ones), and on success exactly one of
    its onset/nucleus/coda (chosen uniformly) is swapped for a *different*
    symbol in that same position instead of kept as the donor syllable's
    literal sound -- ``0.0`` (default) never deviates. The replacement is
    drawn from the donor language's own ``{onset,nucleus,coda}_frequency_
    tiers`` (see ``ReferenceLanguageProfile``), weighted so a commonly-
    tiered symbol is picked more often than a rare one -- the same tier
    weighting ``phonology_gen._resolve_position_multipliers`` already uses
    elsewhere. Only meaningful alongside ``syllable_splice_rate`` > 0."""
    source_language_weights: tuple[float, ...] = ()
    """Relative influence of each same-index entry in ``source_languages``
    -- empty (the default) means every named language is weighted
    equally, reproducing today's behavior exactly. Not required to sum to
    1.0 -- normalized at the point of use (see
    ``generation.reference_languages.match_profiles_weighted``).
    Meaningless with fewer than 2 ``source_languages``. Orthogonal to
    ``source_language_strictness``: strictness is "how hard to pull
    toward the named language(s), as a group"; this is "how much of that
    pull comes from which one," e.g. a mostly-French, somewhat-German
    conlang is ``source_languages=("French", "German")``,
    ``source_language_weights=(0.7, 0.3)``, at whatever strictness the
    text separately supports."""
    phonology_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to whole-
    language phonology: overall consonant/vowel inventory membership and
    size, tone, stress, the cross-position (onset+nucleus/nucleus+coda/
    coda+next-onset) co-occurrence restrictions, syllable-border rule
    selection, and vowel-harmony/word-accent clamps. Empty (the default)
    inherits ``source_language_weights`` exactly -- a no-op. Lets a mostly-
    Korean-sounding language still spell itself mostly like Mongolian
    (``romanization_source_language_weights`` below) without the two
    axes fighting over one shared tuple. See ``phonology_onset_source_
    language_weights``/``_nucleus_``/``_coda_`` for finer, position-scoped
    control within phonology itself; those fall back to *this* field
    before falling back to ``source_language_weights``."""
    phonology_onset_source_language_weights: tuple[float, ...] = ()
    """Per-axis override scoped to onset-only phonology mechanisms:
    restricted-onset consonants, onset cluster legality/attestation/
    probability, and onset position- and cluster-frequency sampling
    multipliers. Empty (the default) inherits ``phonology_source_language_
    weights``, then ``source_language_weights``. E.g. ``source_languages=
    ("Korean", "Mandarin")`` with this set to ``(1.0, 0.0)`` makes onsets
    draw only from Korean's own attested onset clusters/consonants, leaving
    coda free to lean elsewhere via ``phonology_coda_source_language_
    weights``. See ``generation.phonology_gen.generate_phonology``'s own
    onset block for exactly which mechanisms this reaches -- cross-position
    restrictions (onset+nucleus, coda+next-onset) are **not** included,
    since they inherently span two positions; those stay on ``phonology_
    source_language_weights``."""
    phonology_nucleus_source_language_weights: tuple[float, ...] = ()
    """Per-axis override scoped to nucleus (vowel)-only phonology
    mechanisms: nucleus position-frequency sampling multipliers, and any
    other single-position vowel mechanism. Empty (the default) inherits
    ``phonology_source_language_weights``, then ``source_language_
    weights``. Vowel inventory membership/size itself stays on ``phonology_
    source_language_weights`` (a whole-language fact, not nucleus-scoped
    in the code today), as do the onset+nucleus/nucleus+coda cross-position
    restrictions."""
    phonology_coda_source_language_weights: tuple[float, ...] = ()
    """Per-axis override scoped to coda-only phonology mechanisms: the
    ``coda_profile`` (none/sonorant/unrestricted) roll, restricted-coda
    consonants, coda cluster legality/attestation/probability, and coda
    position- and cluster-frequency sampling multipliers. Empty (the
    default) inherits ``phonology_source_language_weights``, then
    ``source_language_weights``. The coda-side mirror of ``phonology_
    onset_source_language_weights`` -- see that field's own docstring for
    the shared fallback shape and the e.g. Korean-onset/Mandarin-coda
    example."""
    romanization_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``generation.romanization_gen`` (spelling only -- see ``romanization_
    mapping_strictness`` for the companion *pull-strength* dial this is
    orthogonal to, same relationship ``source_language_weights`` itself
    has to ``source_language_strictness``). Empty (the default) inherits
    ``source_language_weights`` exactly. Lets a word's own sounds lean one
    named language while its spelling convention leans another."""
    grammar_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``generation.grammar_gen`` (word order, morphology type, articles,
    overt copula, adjective order, and the other grammar-typology rolls
    that read ``source_language_strictness``). Empty (the default)
    inherits ``source_language_weights`` exactly."""
    word_class_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``generation.word_class_gen`` (per-part-of-speech case/gender/noun-
    class systems). Empty (the default) inherits ``source_language_
    weights`` exactly."""
    real_word_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``generation.real_words`` (which matched profile's own real word gets
    borrowed for a given gloss, under ``source_word_strictness``). Empty
    (the default) inherits ``source_language_weights`` exactly."""
    syllable_splice_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``generation.syllable_splice`` (which matched profile's own curated
    real vocabulary donates syllables, under ``syllable_splice_rate``).
    Empty (the default) inherits ``source_language_weights`` exactly."""
    typological_trait_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``blend_toward_reference``'s own nudge of the 24 ``GRADED_TRAIT_
    FIELDS`` worldbuilding traits toward matched profiles' own curated
    ``typical_*`` readings (under ``source_language_strictness``, reused
    there as the blend weight). Empty (the default) inherits ``source_
    language_weights`` exactly."""
    foreign_name_source_language_weights: tuple[float, ...] = ()
    """Per-axis override of ``source_language_weights``, scoped to
    ``translation.names.resolve_foreign_names``'s flat weighted vote over
    matched profiles' own curated ``foreign_name_handling`` ("keep" vs
    "adapt"). Empty (the default) inherits ``source_language_weights``
    exactly. Unlike every other axis here, this one has no dedicated
    strictness dial at all to be orthogonal to -- it's a flat vote,
    weight is the only lever."""
    examples_source_weight: float = Field(default=1.0, ge=0.0, le=1.0)
    """Roadmap section 6's phonology slice: a multiplier on the *existing*
    automatic weight ``phonology_gen._seed_structural_profile`` already
    gives the user's own seed words (``--example``/``--examples-file``,
    resolved IPA only) when it folds their syllable shape, cluster
    identity, and per-position frequency tiers into ``generate_phonology``'s
    own ``weighted_profiles`` -- not a replacement for that automatic,
    word-count-based weight (``min(1.0, resolved_count / 5)``), which keeps
    operating underneath this multiplier exactly as before. ``1.0`` (the
    default) reproduces every existing generation's behavior exactly,
    including before this field existed. ``0.0`` drops the seed words' own
    phonological influence entirely -- useful when they were given only to
    fix irregular forms (``SeedForm``), not meant to bias the rest of the
    phonology. A value in between scales the pull down without turning it
    off. See ``phonology_gen._seed_structural_profile``'s own docstring for
    exactly what is (and, per ``docs/LIMITATIONS.md``'s "Seed words"
    section, still isn't) read from the word list -- phonology only; grammar/
    romanization/historical-affinity/``typical_*`` consumers don't read this
    pseudo-profile at all, since it's local to ``generate_phonology``."""
    cluster_inventory_strictness: float | None = Field(default=None, ge=0.0, le=1.0)
    """Roadmap section 2's "Size" and "Identity" levels together: how hard
    a legal onset/coda cluster set (pairs, triples, and quads alike) pulls
    toward the matched source language(s)' own curated ``attested_
    {onset,coda}_clusters``/``_triples``/``_quads``, and toward whether a
    cluster onset/coda exists at all (``max_onset``/``max_coda`` beyond 1).
    This mechanism already existed, entangled in the generic
    ``source_language_strictness`` -- a user couldn't turn up "match the
    source's own cluster inventory" without also turning up every *other*
    thing that strictness controls (restricted-onset exclusion, coda-
    profile category, ...). ``None`` (the default) falls back to
    ``source_language_strictness`` exactly as before this field existed;
    an explicit value decouples cluster-identity grading from the rest of
    strictness. "Size" and "Identity" aren't split into their own fields:
    both are fundamentally "which cluster shapes are even in the candidate
    set," just at different granularities (whole-size vs. specific-shape),
    so one dial covers both, the same way ``phoneme_inventory_strictness``
    already covers many grouped phoneme-inventory decisions. See
    ``generation/phonology_gen.generate_phonology``."""
    cluster_frequency_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """Roadmap section 2's "Identity" level, the genuinely new half: once
    a cluster is legal, how hard its own in-word *sampling weight* (not
    just set membership) pulls toward how often real words in the matched
    source(s) actually use that specific cluster, mined from their own
    curated vocabulary (``generation/reference_languages/cluster_mining.
    py``). Unlike ``cluster_inventory_strictness`` above, there was no
    existing mechanism for this at all: a candidate cluster's weight was,
    and without this still is by default, only the *product* of its own
    members' individual prevalence (``word_builder._realization_weight``),
    blind to the cluster's own identity -- real "st" and "sk" get the same
    weight if "s"/"t"/"k" happen to share a prevalence, even where real
    "st" is far commoner. Default ``0.0`` is an exact no-op (today's
    existing behavior); thin or empty mined data for the matched source(s)
    (a profile's real-word corpus is often only ~400-500 words today --
    see ``docs/ROADMAP.md``) honestly degrades toward "no clusters have a
    mined signal," not a fabricated one.

    Note there is deliberately no separate "generation share" dial
    controlling the overall cluster-vs-single-sound rate (a previous
    ``cluster_generation_share``/``vowel_glide_generation_share`` pair of
    fields did this and was retired): ``word_builder._build_onset``/
    ``_build_coda``/``_choose_nucleus`` draw a single consonant/vowel and
    a 2/3/4-cluster or diphthong from one flat weighted pool in one shot,
    so that balance falls directly out of this field (and ``cluster_
    inventory_strictness``, which controls the candidate *set*), not a
    separate corrective parameter."""
    syllable_border_selection_strictness: float = Field(default=0.0, ge=0.0, le=1.0)
    """Roadmap section 5, stage 1: how hard the syllable-border rule
    *lottery* (``generation/phonology_gen._select_border_rules``, run once
    per generated language, deciding which rules this language has at all
    -- see ``syllable_border_rule_count`` below for how many) pulls toward
    a matched source language's own curated rules, instead of treating the
    *entire* curated pool as one flat, unweighted lottery. Its own
    dedicated dial, deliberately **not** a reuse of ``source_language_
    strictness`` (confirmed with the user: don't reuse a dial for a
    related-but-distinct concern just because one already exists) --
    ``0.0`` (the default) means a named source gets no extra pull at all,
    the whole pool stays one flat baseline-rate lottery for everyone,
    sourced or not."""
    syllable_border_strictness: float | None = Field(default=None, ge=0.0, le=1.0)
    """Roadmap section 5, stage 2: once this language's own rule set is
    decided (stage 1 above), how often *each* of those rules actually
    fires on a word whose structure meets its trigger (stage 3 -- see
    ``word_builder.build_word``/``word_phonology.apply``). ``None`` (the
    default) uses each selected rule's own curated ``BorderRule.default_
    strictness`` individually, rather than one flat rate for every rule --
    most curated rules default to ``1.0`` (real, citable phonology that
    always applies to a word meeting its environment, not a generic
    tendency to lean into more at higher strictness), so most selected
    rules simply always fire by default, matching how categorical these
    real phenomena actually are. An explicit value overrides *every*
    selected rule uniformly to that one rate instead, the deliberate
    escape hatch for a user who wants less-than-categorical application
    regardless of what each rule's own real-world reliability actually is."""
    syllable_border_rule_count: int | None = Field(default=None, ge=0)
    """Roadmap section 5, stage 1: how many syllable-border rules this
    language ends up with. ``None`` (the default) -- every rule in the
    *entire* curated ``reference_languages`` pool (not just this
    generation's own matched source(s) -- confirmed with the user: real
    typological color regardless of whether a source is named) rolls
    independently for inclusion, nudged toward a matched source's own
    rules by ``syllable_border_selection_strictness`` above, so the
    resulting count is itself random. An explicit value pins the count
    instead (weighted sample without replacement over the same pool,
    clamped to the pool's actual size when asked for more than exists)."""
    identical_consonant_avoidance: float = Field(default=0.6, ge=0.0, le=1.0)
    """A universal (not per-source) word-*coinage* bias, deliberately not a
    curated ``BorderRule`` (see ``core/phonology.py``) -- it isn't a live
    phonological alternation, it's a soft skew in which brand-new word forms
    get coined at all. Consulted by ``generation/word_builder.py``'s
    ``_build_onset`` (via ``build_word``) to downweight -- never forbid -- an
    onset consonant identical to the immediately preceding syllable's own
    final coda consonant, every time a word's syllables are built from
    scratch (ordinary lexicon generation *and* ``translation/expansion.py``'s
    ``coin_word``, the real new-word-birth event this models). Real
    cross-linguistic grounding: Cathcart, "Multiple evolutionary pressures
    shape identical consonant avoidance in the world's languages" (PNAS
    2024, 121(27):e2316677121) -- a large-scale phylogenetic study across 8
    language families (Austronesian, Semitic, Uralic, Dravidian, Indo-
    European, Sino-Tibetan, Turkic, Uto-Aztecan) found that, in every family,
    new word forms *without* a within-morpheme sequence of identical
    consonants separated by one vowel are coined 17x-35x more often than
    chance (segment-inventory size) alone would predict -- and found this is
    specifically a *coinage* effect, not a live sound-change process (the
    paper's own mutation-rate and loss-rate comparisons don't exceed chance
    in most of the families studied, which is why this isn't a ``BorderRule``
    instead). The 17x-35x range is real evidence that strength varies
    somewhat by language family, but the paper gives no finer (individual-
    language) breakdown, so ``0.6`` is one honest global default, not a
    number read directly off the paper (its own ratios are a whole-word,
    whole-lineage aggregate, not a single onset draw's probability) --
    ``0.0`` is an exact no-op, today's existing unweighted behavior. Applies
    only within single-root word generation, never at
    ``translator._compound_entry``'s cross-morpheme compound boundary: a
    separate strand of the dissimilation literature (e.g. Rose 2000 on Afar
    antigemination) finds this kind of avoidance is weaker across morpheme
    boundaries than within one, so extending it there would overstate the
    effect. See ``homorganic_boundary_avoidance`` below for the related but
    separately-sourced same-place-of-articulation effect."""
    homorganic_boundary_avoidance: float = Field(default=0.3, ge=0.0, le=1.0)
    """The weaker, more narrowly-attested companion to
    ``identical_consonant_avoidance`` above: a downweight on an onset
    consonant that merely shares the preceding syllable's final coda
    consonant's own ``Consonant.place`` (see ``core/phonology.py``) without
    being identical to it (e.g. a bilabial coda into a different bilabial
    onset -- /p/ then /b/, not just /p/ then /p/). Grounded in Coetzee &
    Pater (2008)'s finding that, in some languages, this broader place-based
    OCP effect is actually *more* robust than strict-identity avoidance --
    but it's attested as a per-language synchronic pattern in "some
    languages," not shown at ``identical_consonant_avoidance``'s 8-family
    phylogenetic scale or with comparable effect-size numbers, hence its own
    lower default and its own independent dial rather than being folded into
    that one value -- a user who only trusts the identity result can set
    this one to ``0.0`` on its own. Same wiring, same compound-boundary
    exclusion, and the same ``0.0``-is-a-no-op convention as
    ``identical_consonant_avoidance`` above."""
    salient_vocabulary_domains: tuple[str, ...] = ()
    """Subsistence/culture-driven vocabulary domains (e.g. "seafaring",
    "herding"). Folded into word-coining prompts via ``coining_context``
    below (not yet used to expand the core lexicon's own meaning list)."""
    time_depth_years: int | None = None
    """"How would this sound in N years" -- recorded only; diachronic sound
    change is future work."""
    requested_orthography_style: str = ""
    """A named ``generation.romanization_gen`` orthography style
    (``"wade-giles-style"``, etc.) the text explicitly asks for, e.g.
    "mark tone with a number after each syllable, Wade-Giles style" --
    empty when nothing that specific was requested. Consumed by
    ``generate_romanization`` as one more *soft*, probabilistic bias
    toward that category (same weight as a matched reference profile's
    own declared ``orthography_category``), never a guarantee -- a user
    who wants a guaranteed style should use ``GenerationSpec``'s
    ``forced_orthography`` instead, same rule as every other field here."""

    requested_foreign_names: str = ""
    """``"keep"`` or ``"adapt"`` when the text explicitly asks how foreign/
    borrowed proper names should be handled (kept as written, Dutch-style,
    vs. re-fitted to the language's own sounds, Chinese-style); ``""``
    (the common case) otherwise. Consulted by ``translation.names.
    resolve_foreign_names`` as a middle tier, between an explicit
    ``GenerationSpec.foreign_names`` override (which always wins outright)
    and the fallback weighted vote of matched ``source_languages``
    profiles -- the same "explicit flag beats inferred reading" precedence
    every other field here already follows."""

    requested_own_script: str = ""
    """``"yes"`` when the text explicitly asks for an invented writing
    system/alphabet/script (e.g. "written in its own ancient runic
    script", "has a unique alphabet unlike anything on Earth"), ``"no"``
    when it explicitly asks to stick with an ordinary Latin-style
    rendering, ``""`` (the common case -- most prompts never address
    this) otherwise. Consulted by ``generation.script_gen.should_
    generate_script`` as the middle tier, between an explicit
    ``GenerationSpec.force_own_script`` override (which always wins
    outright, either direction) and the default of not generating one --
    the same "explicit flag beats inferred reading beats default"
    precedence ``requested_foreign_names`` above already follows, except
    the *default* here is "no" (generating a script is a heavier,
    optional artifact, not a free restyling of output that already
    exists) rather than falling through to some further inference."""

    salient_context: str = ""
    """Free-text catch-all for anything notable that doesn't map to a field
    above -- the "unknown unknowns" channel. Consumed as extra flavor
    context in word-coinage LLM prompts; never parsed further."""


def coining_context(traits: TraitProfile) -> str:
    """The flavor text actually passed as word-coining's own ``context``
    parameter: ``salient_context`` with ``salient_vocabulary_domains``
    folded in (e.g. "... (seafaring, herding culture)"). A language saved
    before ``salient_vocabulary_domains`` was consumed, or one where it's
    simply empty, gets back exactly its old ``salient_context`` string."""
    domains = ", ".join(traits.salient_vocabulary_domains)
    if not domains:
        return traits.salient_context
    domain_text = f"{domains} culture"
    if not traits.salient_context:
        return domain_text
    return f"{traits.salient_context} ({domain_text})"
