# Sound generation roadmap

Forward-looking design proposals for phonology/word generation, written up after
a design discussion (Dec 2026) that started from four concerns: `strictness`
behaves inconsistently because it's one global knob touching unrelated
mechanisms; syllable-boundary effects aren't modelled; a language's overall
sound character is modelled inconsistently across several unrelated
mechanisms; and generated languages drift further from their source
language(s) than intended because cluster *legality* (sonority sequencing +
curated exceptions) is decoupled from cluster *plausibility* (does the source
language actually favor this combination).

Nothing here is scheduled or estimated against `docs/DEFERRED.md`'s backlog --
these are larger proposals that need their own implementation plans before
becoming tracked work. Smaller, already-scoped gaps stay in `DEFERRED.md`;
things deliberately not done belong in `LIMITATIONS.md`; current implemented
state is `architecture/OVERVIEW.md`. Effort tags reuse `DEFERRED.md`'s scale:
**S** = an hour or two, **M** = a session, **L** = a multi-session feature.

**Status (Dec 2026): everything below is explicitly optional/for-the-future,
not queued next.** The active item is the web UI's per-sound/cluster
provenance display (which matched source language, or "own", each sound or
cluster in a word traces to -- see `architecture/OVERVIEW.md`'s own entry),
not anything in this file. Sections 3, 4, and 8 were already their own
"deferred"/"not committed" placeholders; §6's remainder already moved to
`DEFERRED.md`; §9's own remaining ~49-profile tail (every real-word corpus
beyond Korean/Latin/Mongolian) is now explicitly low-priority too. Each
section's own status text below is left as-is -- this is a top-level framing
note, not a rewrite of any one entry.

---

## Design principles (apply to every section below)

- **Coarse dial sets defaults and a range for fine dials, everywhere.** Not
  just for sound character (§4) -- every section that ends up with several
  related dials should get one coarse entry point with sane defaults, with
  the fine-grained dials available as opt-in overrides for power users.
- **Tags are universal axes, computed from fields phonemes already have.**
  Consonant axes: `place`, `manner`, `voiced`, `ejective`, `aspirated`,
  `pharyngealized`, `long`, `palatalized`, `breathy`, and a new `click: bool`
  field (see below). Vowel axes: `height`, `backness`, `rounded`, `long`,
  `diphthong`, `nasalized`. The axis vocabulary never changes per source
  language; only the *measured share* on a given axis is source-specific
  (exactly the way frequency tiers already work: the tier concept is
  universal, which symbols land in which tier is per-profile data).
- **A "group" is one axis value on one categorical dimension -- never an
  intersection of two or more independent flags.** Measured directly against
  the current 192-consonant pool: `place x manner x ejective` buckets are
  *all* size 1, and `place x manner x voiced x aspirated` is almost all size
  1 (max 3). Intersecting a phonation/secondary-articulation flag with
  place+manner collapses to the same granularity individual-sound copying
  (§1 level 3) already covers, so it buys nothing. `place x manner` alone
  (a "series", e.g. the alveolar stop series t/d/tʰ/tʼ/...) stays usefully
  multi-membered (up to 17 in the current pool) because phonation variants
  multiply *within* it, but that's the ceiling, not an invitation to add a
  third axis. The existing hardcoded groups (`_ASPIRATED_GROUP`,
  `_EJECTIVES`, `_UVULAR_GROUP`, `_PHARYNGEALIZED_GROUP`, `_GEMINATE_GROUP`,
  `_PALATALIZED_GROUP`, `_ALVEOLO_PALATAL_GROUP`, `_BREATHY_GROUP`,
  `_PRE_ASPIRATED_GROUP` in `generation/phonology_gen.py`) already follow
  this shape -- each is one axis value spanning across the others. They
  become tag-computed instead of hand-maintained symbol lists; nothing about
  *how* groups are defined needs to change.
- **No separate "named technical group" layer.** Tags/groups stay unnamed
  plumbing. The only user-facing names live at the language-character preset
  level (§4) -- "nasal", "harsh", etc. -- each one a bundle of coarse
  defaults over several underlying dials, not a new naming layer in its own
  right.
- **Sparse source data gets confidence-scaled, not silently trusted or
  silently ignored.** Applies identically whether the source is a curated
  reference profile or a user's own `--examples-file` word list (§6) --
  one mechanism, not a special case per source kind. Two different regimes:
  - *Type-level* (does the source's inventory include tag X at all, and how
    many distinct phonemes carry it): low-noise even from a small profile,
    because a curated inventory is a complete census, not a sample.
  - *Token-level* (how often tag X's phonemes actually occur in real words,
    or how often a specific cluster occurs): genuinely sample-size-sensitive.
    A handful of words can easily have zero instances of something the real
    language allows commonly.
  Proposed handling: an effective confidence `min(1.0, observed_count /
  threshold)` multiplies the user's requested frequency-strictness before it
  feeds the existing `biased_probability`/`_strict_weight`-style
  interpolation curve, so strictness=1.0 against a source with too little
  data for *that specific axis* automatically softens toward the neutral
  baseline instead of claiming false precision. `threshold` scales with how
  rare the thing being measured is (inventory membership needs almost no
  observations; a 3-consonant cluster's frequency needs the most). Backoff
  on an under-confident axis goes to the coarser group average or the
  existing universal floor (`_ensure_floor`/`_MIN_CONSONANTS`), never to a
  bare zero -- an absence in a small sample is a measurement artifact, not a
  linguistic claim. Worth surfacing which axes were trusted vs. auto-softened
  somewhere inspectable (debug output), not just applying it silently --
  still not done anywhere. First concrete instantiation of this sketch:
  `phoneme_character_frequency_strictness` (§1 item 2 below), which pins
  `threshold` to `2` distinct tag-bearing tiered symbols for the type-level-
  axis/token-level-share case specifically, confirmed against real profile
  data rather than left abstract.
- **`click` becomes a first-class field.** Today clicks are identified only
  by literal character membership in `CLICK_CHARACTERS` (`core/phonology.
  py`), not a boolean field like `ejective`/`aspirated`/`breathy`. Needs a
  real `click: bool` on `Consonant` before clicks can be queried the same
  uniform way as every other tag.
- **Every new dial needs its own rng-stream isolation, or tuning it
  reshuffles the whole lexicon instead of nudging it.** Measured directly
  (two 80-word `--llm fake` generations, same seed, source languages and
  vocabulary size): nudging `--strictness` from 0.5 to 0.55 changed 75 of 78
  shared words (96%), because `source_language_strictness` is read by
  `romanization_gen`, `word_class_gen`, and the entire `lexicon_gen` coining
  loop, all of which still share one sequentially-advancing
  `rng = random.Random(spec.seed)` in `generator.py` -- shifting how many
  draws any one of them consumes reshuffles every draw after it, including
  every later word's own candidate pick. By contrast, setting
  `--trait nasality=0.3` on the same seed produced **byte-identical** output
  for all 78 words, because phonology already runs on its own independent
  `random.Random(f"{spec.seed}:phonology")` stream (and `nasality` is in
  `core.traits.PHONOLOGY_ONLY_TRAIT_FIELDS`), so nothing downstream shifts.
  That split -- and the matching one for orthography
  (`":orthography-tweak"`) -- was deliberate, precedented work (`docs/
  DEFERRED.md`'s "Tweaking an existing language" item 1 and item 9); every
  dial this roadmap adds needs the same treatment, or a user changing one
  dial on a saved language like Moorian will see the Dec-2026 experiment's
  96%-reshuffle behavior instead of a controlled, local change. Grammar-
  affecting traits don't have this yet at all (item 8, explicitly deferred) --
  worth lining this roadmap's rollout order up with closing that gap, not
  just with the dial semantics themselves.

  **An independent stream isn't a complete guarantee, though -- §7's own
  implementation found a second, narrower failure mode, then closed it for
  the one path that actually matters.** `inflection_gen.resolve_collisions`/
  `derivation_gen.roll_derivation`/`paradigm_gen.roll_paradigms` all take the
  *current* romanization scheme as a direct input and deliberately re-roll
  an affix whenever its spelled form collides with another one -- a real
  content dependency, not a stream-position artifact, so giving a dial its
  own stream (§7's `romanization_mapping_strictness` did) stops it from
  reshuffling the *shared* stream's draw sequence, but doesn't by itself stop
  it from rippling into grammar through any *content* channel downstream
  code still reads (measured on `moorian-base`'s own 512-word lexicon:
  comparing two *fresh* generations differing only in this field left
  24-32% of IPA different). The fix that actually matters in practice isn't
  closing that content channel in general (a separate, larger change) -- a
  *tweak* function never needs to run those three functions again at all,
  since grammar shouldn't be touched by a spelling-only dial in the first
  place. `generator.regenerate_romanization` was rewritten to re-derive
  only the romanization scheme and respell the existing lexicon directly
  (`regenerate_orthography`'s own pre-existing shape), sidestepping the
  whole issue for the "tweak an *existing* saved language" case -- grammar
  now comes out byte-identical there, confirmed on `moorian-base` itself.
  Every later dial in this roadmap should default to that same "tweak
  functions re-derive directly, never replay the full pipeline" shape
  rather than relying on rng isolation alone.

  **A second, more pervasive version of the same failure mode, found
  implementing §1 level 1 (`phoneme_size_strictness`).** The `nasality`
  measurement above ("byte-identical output for all 78 words") is real for
  that specific seed and nudge, but doesn't generalize the way its own
  wording suggests -- re-measured directly across several seeds, both for
  `phoneme_size_strictness` and, retroactively, for `nasality` itself:
  **whenever a phonology-only trait actually changes which symbols end up
  in the drawn inventory**, grammar's own inflectional-affix forms and the
  lexicon's own coined words differ too, because both are built *from* that
  inventory -- a direct content dependency, not a stream-position artifact,
  exactly the same shape §7's `resolve_collisions` finding above already
  has, just via a more pervasive channel (inventory membership itself,
  touched by nearly every phonology dial, not one orthography-aware
  collision check). Confirmed the converse too: at a seed where the trait
  change happens not to move the inventory at all (e.g. an already-8-
  consonant Hawaiian-sourced draw staying at 8 under `phoneme_size_
  strictness=1.0`), grammar and lexicon come out fully byte-identical. So
  the actual, honest guarantee an independent stream gives is narrower than
  "nothing downstream shifts": no *extra* draws, no shifted stream
  *position*, and a true no-op only when the inventory itself doesn't
  change. Every `PHONOLOGY_ONLY_TRAIT_FIELDS` member that can change
  inventory membership (most of them) should be read with this caveat, not
  just new dials this roadmap adds -- and any future dial's own docstring
  should state this precisely rather than repeating the overclaim.

  **A third version, narrower still, found fixing a stale test for §1
  level 3 (`phoneme_inventory_strictness`).** The "no extra draws, no
  shifted stream position" half of the guarantee above isn't universal
  either -- it holds for `phoneme_size_strictness` (a pure pad/trim that
  takes no `rng` at all) but not for `phoneme_inventory_strictness`,
  whose own mechanism (`_reference_biased_rate`/`_group_reference_bias`/
  `_strict_group_members`) *does* consume `rng.random()` conditionally:
  `_select_consonants`'s stop/affricate-pair loop only rolls a pair's
  voiced member at all if its voiceless member's own roll passed first,
  and strictness can flip that first roll's outcome without changing the
  eventual inventory. Confirmed by direct instrumentation: a seed/profile
  pair whose final inventory came out byte-identical between `strictness
  0.0` and `1.0` still consumed a different number of `":phonology"`-
  stream draws getting there (388 vs. 391) -- so `syllable_structure`,
  built from later draws on that *same* stream, differed anyway, even
  though the inventory itself didn't. So "inventory unchanged" does
  *not* imply "stream position unchanged" for every dial equally -- only
  for the ones that are genuinely rng-free (`phoneme_size_strictness`,
  `phoneme_frequency_strictness`, `phoneme_character_inventory_
  strictness`); `phoneme_inventory_strictness` (and, by the same
  mechanism, `source_language_strictness` itself) can still ripple into
  `syllable_structure`/grammar/lexicon even on a seed where the inventory
  happens to match. `phoneme_inventory_strictness`'s own docstring now
  states this directly rather than the borrowed, inaccurate-for-it
  "guarantees no extra draws" phrasing. The stale test this was found
  while fixing (`tests/test_phoneme_inventory_strictness.py`, which had
  silently been asserting against an unmatched "Tagalog" source language
  the whole time) was rewritten to test the accurate, narrower claim
  instead of the overclaimed one.

- **A saved language's own provenance has to be self-documenting, or a gap
  like `moorian-base`'s own recurs.** Found while verifying §7 live:
  `moorian-base`'s saved `history` field read only `"generated core
  language"`, even though it had actually been regenerated more than once
  with different trait values and had a one-off structural grammar graft
  reapplied each time -- none of that was ever recorded, because none of
  those steps went through a function that appends to `history`. Replaying
  its own saved spec through a plain fresh generation reproduced only 4.5%
  of its own lexicon as a direct result -- expected, once the gap was
  understood (its real history was never a single clean generation to
  begin with), but misleading until then. Fixed prospectively, not just
  diagnosed: every `regenerate_*` tweak function now appends its own
  one-line "tweaked from X: ..." entry to the returned language's
  `history`, the same convention `with_new_words`/`with_new_idiom` already
  use for lexicon-level changes. `moorian-base`'s own saved `history` was
  also corrected by hand to the real sequence of events, as far as it could
  still be reconstructed from this document's own past entries (the very
  first structural graft's own original parameters were never recorded
  anywhere and are not recoverable). Any future one-off script that
  regenerates and overwrites a saved language outside the `regenerate_*`
  functions should append its own `history` entry too, by hand if nothing
  else -- this is exactly how the gap happened the first time.

---

## 1. Single sounds, hierarchical generation (L, levels 1, 2, and 3 all done)

Replace the single global `source_language_strictness` with an explicit,
independent dial at each grain, so "how much is copied from source" stops
silently meaning five different things depending on which code path reads it.

1. **Inventory size -- done.** `phoneme_size_strictness`: at 1.0, the
   generated consonant/vowel inventory size matches the (weighted) source's
   own size exactly; at 0.0, size is drawn from today's existing neutral
   baseline (the richness-trait-driven distribution plus `_MIN_CONSONANTS`'s
   floor). Always a random roll except at exactly 1.0 -- implemented as a
   deterministic pad/trim (`phonology_gen._apply_phoneme_size_strictness`)
   layered on top of the existing organic draw, taking no `rng` of its own so
   it adds no draws and never shifts any other draw's own position (inherits
   the existing `":phonology"` stream's isolation for free -- no new stream
   split was needed, unlike section 7's romanization work). Verified: seed 1,
   Hawaiian (8 consonants, the smallest curated profile) organically draws 11
   at the default, pulled down to exactly 8 at `strictness=1.0`; Arabic (48,
   the largest) organically draws 24, pulled up to exactly 48; 0.5 lands
   strictly between the two extremes. See `architecture/OVERVIEW.md`'s own
   entry for a further, more important finding this surfaced: an independent
   stream does *not* by itself guarantee grammar/lexicon content stays
   unchanged (only that no extra draws happen) -- whenever the dial actually
   changes inventory membership, grammar and lexicon, which are built *from*
   that inventory, can change too, a real content dependency confirmed at
   both a changed-inventory seed and an unchanged-inventory seed (where
   everything downstream does stay byte-identical). This generalizes beyond
   this one dial -- see the Design principles section above's own new bullet.
2. **Group share** (tag-based, per the Design principles above).
   - `phoneme_character_inventory_strictness` -- **type-level half done.**
     Not whether a whole group fires at all (`_group_reference_bias`, still
     `source_language_strictness`'s own territory, unchanged) but whether
     the generated inventory's own presence/absence of each *marked*
     feature matches the matched source('s) own attested presence/absence
     -- "this language has ejectives," not yet "what share of its stops are
     ejective." Scoped to a fixed set of boolean fields, deliberately
     narrower than the full "universal axis" list above (place/manner/
     voiced/height/backness/rounded excluded -- too universal to usefully
     gate, an ordinary `/p/` already matches almost any source on manner
     and voicing alone): `ejective`/`aspirated`/`pharyngealized`/`long`/
     `palatalized`/`breathy`/`click` for consonants
     (`phonology_gen._CONSONANT_MARKED_AXES`), `long`/`diphthong`/
     `nasalized` for vowels (`_VOWEL_MARKED_AXES`). Needed a new
     `Consonant.click: bool` field (clicks were previously identifiable
     only by character membership in `CLICK_CHARACTERS`, not a queryable
     field). Also deliberately out of scope: `place`-based marked values
     (the uvular group, and the alveolo-palatal group, which has no
     dedicated `Place` enum value at all) and the pre-/post-aspiration
     ambiguity (`_PRE_ASPIRATED_GROUP` reuses the same `aspirated` flag
     `_ASPIRATED_GROUP` does) -- known, accepted limitations of the
     boolean-flag approximation. Implemented as a new post-hoc corrective
     pass (`phonology_gen._apply_phoneme_character_inventory_strictness`,
     same shape as level 1's own `_apply_phoneme_size_strictness`) over the
     already-drawn inventory, *not* a refactor of the 9 existing hardcoded
     groups into tag-computed ones -- it compares the drawn inventory's own
     marked-feature presence against the source's, and adds/removes a
     representative member per mismatched field, deterministically, up to
     `round(strictness * mismatch_count)` of them. See
     `architecture/OVERVIEW.md`'s own entry for full verification detail
     (Korean/Spanish/Zulu/Finnish, partial-strictness monotonicity, the
     never-below-floor guardrail).
   - `phoneme_character_frequency_strictness` -- **done.** How closely the
     *share* devoted to each tag bucket matches the source's own measured
     share, confidence-scaled, modelled separately per onset/nucleus/coda
     position. Layered directly on top of the existing per-position
     multiplier machinery: `phonology_gen._apply_phoneme_character_
     frequency_strictness`, called right after each of `generate_
     phonology`'s three `_resolve_position_multipliers` calls, applies one
     shared multiplicative correction factor to every legal, tag-bearing
     symbol's own multiplier so that their combined sampling-weight share
     moves toward the source's own measured share. Confidence-scaled per
     the Design principles above's own sketch, now a concrete, implemented
     formula: `effective_strictness = strictness * min(1.0, tag_bearing_
     tiered_symbol_count / 2)` -- real profiles curate only 16-48 tiered
     symbols per position (surveyed directly), so zero or one tag-bearing
     tiered symbol is exactly the "a handful of words can easily show zero
     instances" case that motivated confidence-scaling in the first place.
     Takes no `rng` at all (a pure lookup/interpolation), so unlike
     `phoneme_inventory_strictness`/`phoneme_character_inventory_
     strictness` it carries `phoneme_size_strictness`'s own stronger "no
     extra draws, no shifted stream position" guarantee. See `architecture/
     OVERVIEW.md`'s own entry for full verification detail (hand-computed
     multiplier values confirmed exactly, confidence-threshold behavior at
     0/1/2+ tag-bearing tiered symbols, multiplicative composition with an
     existing nonzero multiplier, and a live Korean demonstration).
3. **Individual sounds -- done.** Implemented standalone against today's
   architecture (level 2 landed as a pair of separate post-hoc/layered
   passes, not a hierarchical "bucket" constraint level 3 composes with --
   "within whatever a level-2 tag bucket allows" still isn't literal).
   - `phoneme_inventory_strictness`: which individual symbols join the
     inventory. Takes over the existing per-symbol mechanism's own role from
     `source_language_strictness` -- every ungrouped roll
     (`phonology_gen._reference_biased_rate`: stop/affricate pairs, the
     glottal stop, nasals, fricatives, approximants, exotics, vowel extras),
     an already-fired group's own per-*member* grading
     (`_strict_group_members`), `_ensure_floor`'s padding-preference ranking,
     and `_force_include`'s reference-only-symbol gate. Deliberately
     *excludes* whether a whole group fires at all (`_group_reference_bias`
     -- conceptually level 2's own "tag-bucket share" territory, but left on
     `source_language_strictness` by design; neither level-2 dial touches
     it) and everything cluster/tone/vowel-harmony/word-accent-level, both
     of which stay on `source_language_strictness` unchanged.
   - `phoneme_frequency_strictness`: how closely each already-included
     symbol's own in-word frequency tracks the source's measured per-symbol
     frequency, modelled separately per onset/nucleus/coda. Takes over
     `generate_phonology`'s own three `_resolve_position_multipliers` calls,
     switched from `source_language_strictness` to this dedicated field.

   Verified on Korean (seed 1, `source_language_strictness=0.0` held fixed
   to isolate the new field): the organic draw includes "d"/"ʔ" (real Korean
   has neither); `phoneme_inventory_strictness=1.0` excludes them, and grades
   an already-fired aspirated group down to exactly Korean's own curated
   members ("kʰ"/"pʰ"/"tʰ"/"tʃʰ"), dropping non-Korean ones like "tsʰ"/"ʈʰ"
   the loose draw had included. For `phoneme_frequency_strictness`, checked
   with the inventory itself held identical (`phoneme_inventory_strictness=
   1.0` on both runs): an 80-word lexicon's own symbol counts shifted toward
   Korean's own measured tiers at full strictness -- very-common "a"/"i" rose
   (25->42, 22->30), uncommon/rare "e"/"ɛ" fell (11->4, 7->1). Same narrower
   "no extra draws" guarantee level 1 found, not "grammar/lexicon never
   change" -- see the Design principles section above's own bullet on this.
   Retiring part of `source_language_strictness`'s old role broke several
   pre-existing tests (and one production helper,
   `lexicon_audit.profile_structure`) that had baked in the old assumption
   that `source_language_strictness=1.0` alone produced both a tightly
   source-curated inventory and fully source-biased frequency multipliers --
   fixed by adding the appropriate new field(s) to each, the same kind of
   fallout section 7's own romanization rng-stream split had. See
   `architecture/OVERVIEW.md`'s own entry for the full list.

Sonority-sequencing exceptions need no separate dial -- they're already
inherited through level 3's cluster cascade (§2) via the existing
`attested_onset_clusters`/`sonority.with_attested` override mechanism.

Reuse: `_strict_group_members`'s existing two-level roll (the group fires as
a whole, then per-member grading) was the originally-envisioned shape for
how levels 2 and 3 would interact, once tags replaced the hardcoded group
constants. Both level 2 halves landed differently in practice, neither as
that refactor: the type-level half is a separate post-hoc corrective pass
(`_apply_phoneme_character_inventory_strictness`) over the already-drawn
inventory; the token-level half is a layered multiplicative correction
(`_apply_phoneme_character_frequency_strictness`) on top of level 3's own
`_resolve_position_multipliers` result. Both leave the 9 hardcoded groups
and `_group_reference_bias` untouched -- simpler to implement without
resolving the alveolo-palatal/pre-aspiration tag-mapping edge cases, but
means level 2 and level 3 still don't compose as a literal nested "bucket"
constraint. Revisit if a future pass actually needs that composition (e.g.
a `place`-based marked-value extension).

## 2. Onset/nucleus/coda-level generation (L, done)

Parallel cascade for clusters (onset/coda) and vowel glides (nucleus: single
vowel vs. diphthong, and triphthong if that's ever built -- see `docs/CLI.md`
on diphthongs; triphthongs are currently unmodeled entirely), aimed at the
"legal by sonority sequencing but implausible for this source" problem.

- **Generation share -- done, then retired and replaced.** Originally
  shipped as `cluster_generation_share`/`vowel_glide_generation_share`: a
  dial for how often a generated onset/coda/nucleus uses a whole cluster
  or diphthong rather than a single consonant/vowel, wherever one is
  legal. A real demo against this dial (regenerating a saved language at
  `1.0` on both) revealed it didn't match the actual intent behind this
  roadmap item: a single sound was meant to be treated as the size-1 case
  of the *same* distribution a cluster/diphthong competes in, not a
  separate fallback reached only when an independent cluster roll fails.
  Both fields were removed outright; `word_builder._build_onset`/
  `_build_coda`/`_choose_nucleus` now draw every legal realization at a
  position (every single consonant/vowel *and* every legal pair/triple/
  quad or diphthong) from one flat pool, weighted by each candidate's own
  prevalence/frequency, in a single draw. There's no dial left for "how
  often" as its own axis -- it falls directly out of `cluster_inventory_
  strictness`/`cluster_frequency_strictness` below (which candidates are
  legal, and their relative weight), the same machinery that already
  governs *which* cluster shows up. See `docs/CLI.md` for the CLI-level
  write-up and a live before/after demo, `architecture/OVERVIEW.md` for
  the full design writeup including this correction.
- **Size (level 4) and Identity (level 5), cluster side -- done, as a
  collapsed 2-field design, not the originally-sketched 4-field one.**
  Investigation found that most of what these levels describe already
  existed, entangled in the generic `source_language_strictness`: whether
  a cluster onset/coda exists at all (`onset_cluster_probability`'s own
  strictness term), and a strictness-graded pull toward the matched
  source's own curated `attested_{onset,coda}_clusters`/triples/quads
  (`sonority.grade_against_attested`, the triple/quad `_keep` roll) -- "Size"
  and "Identity" are really the same kind of decision ("which cluster
  shapes are even in the candidate set") at different granularities, not
  two independent axes, so they share one dial: `cluster_inventory_
  strictness` (`float | None`, default `None` -> falls back to
  `source_language_strictness` exactly as before this field existed).
  `cluster_frequency_strictness` (`float`, default `0.0`) is the one
  genuinely new piece -- no existing mechanism weighted a *whole cluster's*
  own real usage frequency at all (only the product of its members'
  individual symbol prevalence); now mined directly from each profile's
  own `real_lexicon` corpus (`generation/reference_languages/cluster_
  mining.py`). See `docs/CLI.md` for the CLI flags and a live before/after
  demo, `architecture/OVERVIEW.md` for the full design writeup.
- **Size/Identity, vowel-glide side -- not needed, already covered by §1.**
  A diphthong is just one more `Vowel` in the inventory (`v.diphthong=
  True`), so its own inventory membership and frequency are already fully
  governed by `phoneme_inventory_strictness`/`phoneme_frequency_
  strictness` -- there's no separate "size envelope" concept for a glide
  the way 2-vs-3-vs-4-consonant clusters have one, so no `vowel_glide_
  size_*`/`vowel_glide_inventory_*` fields were built.

**Known limitation, confirmed by a direct survey, not just assumed:** most
curated reference profiles have far too little curated triple/quad data for
`cluster_inventory_strictness` to mean much above pairs, and the mined
`cluster_frequency_strictness` signal is only as good as each profile's own
~400-500-word `real_lexicon` corpus -- see item 9 below, raised by the user
directly while scoping this item, for why that ceiling matters and what to
do about it. Checked directly against all 53 `REFERENCE_LANGUAGES` profiles:
`attested_onset_triples` nonzero for only 22/53 (median ~5-6 entries where
present); `attested_onset_quads` nonzero for 2/53 (max 1 entry); coda
triples 14/53, coda quads 1/53 (max 2). Pairs are much healthier (41/53
onset, 25/53 coda). `cluster_inventory_strictness`/`cluster_frequency_
strictness` correctly soften toward the random/unweighted baseline for
triples/quads (and for any profile with a thin `real_lexicon`) rather than
fabricating precision they don't have -- the honest behavior, not a bug.

## 3. Syllable-level generation (deferred, unscoped placeholder)

Kept on the roadmap as a stated possibility only. Revisit once §1/§2 exist --
worth checking first whether whole-syllable copying would add anything those
two don't already give for free before specifying any dial here.

## 4. Sound character of the language (deferred, unscoped -- M to scope, L to wire up)

**Deferred alongside §3**, for the same reason: no dial should be specified
until its own prerequisite work happens first, and that prerequisite hasn't
been scheduled.

Named, non-linguist-facing presets (nasal, harsh, breathy, ejective-heavy,
click-rich, pharyngealized/emphatic, tonal, ...) that each set coarse
defaults across several of §1/§2's underlying dials at once -- the
coarse-dial design principle, applied to the section it was first proposed
for.

- **First deliverable, before any dial lands:** a concrete survey of which
  real typological bundles are worth modelling as presets, and for each one,
  exactly which underlying tag-share (and, once it exists, cluster-share and
  border-effect) dials it sets, and to what default range. This is its own
  research/design pass, not a detail to fill in while implementing.
- **Explicit scope correction carried over from an earlier discussion:** a
  "nasal" preset must set both vowel-nasalization share *and* (once §5
  exists) nasal harmony/spreading -- not just today's isolated `nasality`
  dial, which only raises vowel-nasalization inclusion rate and has no
  harmony mechanism or nasal-consonant correlation at all.
- `aesthetic_harshness` is the closest existing prior art (one dial already
  reweighting several independent pools together) and should be re-expressed
  as one of these named presets once the preset system exists, rather than
  staying its own bespoke mechanism.

## 5. Syllable border effects (L) -- done

Real cross-syllable alternation (assimilation, deletion), sourceable from a
profile instead of hardcoded per-language dispatch, with a cross-profile
rule lottery deciding which rules any one generated language ends up with.

`generation/word_phonology.py`'s `apply()` used to be a closed if/elif
dispatch on a fixed rule name (`"korean_assimilation"`, `"hindi_schwa_
deletion"`, `"bengali_final_vowel_deletion"`). Now border rules are data:
`core/phonology.py`'s `BorderRule` (`substitutions` for a cross-syllable
coda/onset rewrite, or `delete_nucleus`/`delete_if_previous_closed`/
`delete_if_word_final` for inherent-vowel-style deletion) and
`PairSubstitution`, read by one generic engine. The three original rules
are re-expressed as data (Korean's one bundled `"korean_assimilation"` name
split into three independently citable rules -- nasalization,
lateralization, tensification -- so the new rule-count dial has real
granularity) in `hindi.yaml`/`bengali.yaml`/`korean.yaml`'s own `border_
rules` fields, proving the new engine covers what was already supported.

**This section's own "open question, not yet resolved" is now resolved, as
three separate stages, confirmed with the user across several rounds of
feedback** (the user explicitly rejected reusing an existing dial for a
related-but-distinct concern, more than once, favoring dial independence
over convenience):

1. **Rule selection** -- which rules a generated language has at all.
   `phonology_gen._select_border_rules`, run once per language (not per
   word), treats the *entire* curated `reference_languages` rule pool
   (`BORDER_RULE_POOL`) as one lottery, not just the matched source(s)' own
   rules (confirmed with the user: real typological color regardless of
   whether a source is named). A candidate's weight starts at a low shared
   baseline and is nudged toward certainty by its own origin profile's
   match weight, scaled by the new, dedicated `TraitProfile.syllable_
   border_selection_strictness` (default `0.0` -- no reuse of
   `source_language_strictness`, even though naming a source already drives
   plenty of other axes; the user asked explicitly not to let that happen
   here by default). `TraitProfile.syllable_border_rule_count` (default
   `None` -- each candidate rolls independently, so the count itself is
   random) pins an exact count instead via weighted sampling without
   replacement.
2. **Per-rule firing rate** -- given a rule the language has, how often it
   fires on a word whose structure meets its trigger. Each curated
   `BorderRule` now carries its own `default_strictness` (data on the rule,
   not a generation dial -- `1.0` for every rule ported so far, matching how
   categorical real Hindi/Bengali/Korean border phenomena actually are).
   `TraitProfile.syllable_border_strictness` (default `None`) uses each
   selected rule's own `default_strictness` individually rather than one
   flat rate for every rule; an explicit value overrides every selected
   rule uniformly instead.
3. **Application** -- `word_builder.build_word` rolls each of structure's
   `border_rules` independently against stage 2's resolved rate, and hands
   only the winners to `word_phonology.apply()`, which checks each one's
   trigger at every syllable boundary and applies it when legal (skipping,
   not forcing, an illegal result).

A blended multi-profile source merges rule-by-rule via the lottery (stage
1), not an all-or-nothing pick of one profile's whole rule set.

**Deliberately out of scope this pass** (flagged by the user during
planning, a real near-term follow-up rather than a trivial data addition):
real English nasal place assimilation across a prefix morpheme boundary
("impossible" not "inpossible", from underlying "in-" + a bilabial-initial
root). Substitution-shaped, same as Korean's, but conditioned on a
*morpheme* boundary -- whether this project's citation-form-only
architecture still exposes that boundary at the point `word_phonology.
apply` runs is an open question needing its own investigation, so it's a
separate next plan, not folded into this one. Broadening the pool (English
and any other curated profile with a real, citable border phenomenon) is
the natural immediate follow-up now that the engine itself is in place.

**Broadened once, already:** a follow-up survey across all 53 curated
reference languages (see `architecture/OVERVIEW.md`'s own entry) added
four more real, citable rules -- Japanese moraic-nasal place assimilation,
Finnish /n/+/k/->[ŋk], Spanish coda-nasal place assimilation, and Nahuatl
Nasal Labialization -- bringing the pool to 9. The same survey also
surfaced several more real candidates not yet ported: some (Polish/
Russian/Serbo-Croatian/Dutch voicing assimilation) fit the engine
conceptually but need either a large literal pair list or a class-based
trigger `BorderRule` doesn't support yet; others (Swedish/Norwegian /r/+
dental retroflexion-with-merger, Tamil gemination, Yoruba vowel hiatus)
need a genuinely new rule shape beyond substitution/nucleus-deletion; a
few (Mongolian, Khmer, Nama, Quechua) are real but too contested or
dialect-specific in the literature to cite as settled yet. `docs/
LIMITATIONS.md` lists the current pool's exact membership.

**Broadened a second time:** `BorderRule` gained a third shape,
`voicing_pairs` (a natural-class trigger rather than a literal one --
see `core/phonology.py`'s own docstring and `architecture/OVERVIEW.md`'s
entry for why literal enumeration would have blown up combinatorially),
porting real regressive obstruent-voicing assimilation for Polish,
Russian, Serbo-Croatian, and Dutch -- bringing the pool to 13. Dutch's
own entry is deliberately narrower than the other three (just the
voiced-plosive-triggered pairs, `default_strictness: 0.6`) -- the
literature describes it as more a low-level phonetic process than a
categorical rule, and specifically flags a voiced-fricative trigger as
often showing the *opposite* (progressive) direction, so that case is
left unmodeled rather than asserted. Russian and Serbo-Croatian both
leave /v/ out of their own pairs for the same reason, independently
documented: real /v/ in both languages patterns with sonorants for this
specific rule (it's a target but not a trigger), unlike Polish's /v/,
which participates normally.

**Broadened a third time:** two more of the survey's "needs a genuinely
new rule shape" candidates landed -- Swedish/Norwegian /r/+dental
retroflexion-with-merger (`PairSubstitution` gained `delete_onset`, so a
matched pair can drop the next syllable's own onset entirely rather than
only ever rewriting it) and Yoruba First Vowel Elision (`BorderRule`
gained a fourth shape, `delete_first_vowel_in_hiatus`/`hiatus_elision_
exception`, resolved by a new `word_phonology._resolve_vowel_hiatus`
pass) -- bringing the pool to 16. The third candidate, Tamil gemination,
was researched and dropped: the originally-envisioned phenomenon (coda
/l/ deletion triggering gemination) isn't supported by any source found;
the real, well-documented Tamil gemination fact turned out to be a
different one (compound-noun stop doubling), and the literature itself
describes *that* rule as partly syntax-conditioned, not a clean
phonological one -- the same "too contested to flatten into one random
pick" bar that already excludes Mongolian/Khmer/Nama/Quechua's own
candidates. See `architecture/OVERVIEW.md`'s own entry for the research
trail.

Yoruba's own rule also needed a second wiring point beyond the usual
one: real Yoruba vowel hiatus is primarily a phrase/compound-boundary
phenomenon (Seidl's own examples, "de oko" -> "d'oko", are two words, not
one root), and this project's own single-root `word_builder.build_word`
never produces a bare, onset-less medial syllable to trigger it on in
the first place (`_build_onset` always draws some consonant whenever
`max_onset` is nonzero, for *every* language, not just Yoruba). Wired
into `translation.translator._compound_entry` as a second, narrower
check instead of expanding scope into `_build_onset` itself (a separate,
much bigger decision about every language's own onset-presence odds,
not something to fold into one language's border-rule port) -- see
`architecture/OVERVIEW.md`'s own entry for the verification trail on how
often this actually fires given the compound-pair glosses this project
currently draws from.

## 6. User-supplied words as a source language (phonology slice done; remainder moved out)

**Phonology slice -- done, by enriching an already-existing mechanism
rather than building a new one.** `phonology_gen._seed_structural_profile`
builds a pseudo reference profile from `spec.seed_examples`' resolved IPA
and folds it unconditionally into `generate_phonology`'s own `weighted_
profiles` -- cluster identity (`attested_onset_clusters`/`_triples`/`_quads`
and their coda-side mirrors), per-position word-type frequency tiers
(`onset`/`nucleus`/`coda_frequency_tiers`), `core_vocabulary_average_
syllables`, and a `coda_profile` refinement. `TraitProfile.examples_source_
weight` (default `1.0`) is the explicit per-source weighting control. See
`architecture/OVERVIEW.md`'s own entry for the full history and
verification (a live Hawaiian demo, a caught `Counter.update` counting bug,
the full test list).

**Everything else this section originally scoped** -- wiring the same
pseudo-profile into grammar/romanization/real-word-mixing/word-classes/
sound-change-affinity consumers (today phonology-only), `vowel_harmony`
inference, per-axis (not whole-profile) confidence scaling, and multiple
simultaneously weighted user word lists -- **has been moved to
`docs/DEFERRED.md` section 4.** None of it is close enough to scoped,
actionable work to keep occupying a slot on the immediate roadmap.

## 7. Romanization mapping strictness (S) -- done

Decouple "how much of the spelling convention is copied from source" from
the single global `strictness`.

The mechanism already existed: `romanization_gen._rules_for_symbol`'s
adoption roll, `rng.random() < _strict_weight(_REFERENCE_ORTHOGRAPHY_WEIGHT,
strictness * weight_by_symbol.get(symbol, 1.0))`, decides per symbol whether
to adopt a matched source profile's own curated spelling convention. It just
needed its own parameter (`romanization_mapping_strictness`, now on
`TraitProfile`) threaded through instead of sharing `strictness` with
inventory selection, frequency bias, and cluster grading.

**Implemented, plus the rng-isolation prerequisite the design principle
above demands:** fresh generation's own romanization call now draws from
its own independent `":romanization"` stream instead of the shared `rng`
grammar/lexicon coining also draw from (closing the asymmetry with
phonology's own pre-existing `":phonology"` stream). Verified directly, not
assumed: the shared stream's own draw sequence is byte-identical across two
generations differing only in this field. New `generator.
regenerate_romanization` tweak entry point and `--romanization-strictness`
CLI flag (see `docs/CLI.md` and `architecture/OVERVIEW.md` for the full
writeup and measured numbers).

**Residual limitation, found rather than assumed away, then fixed for the
tweak path specifically.** `inflection_gen.resolve_collisions`/
`derivation_gen.roll_derivation`/`paradigm_gen.roll_paradigms` all
deliberately re-roll an inflectional affix when its *spelled* form collides
with another one -- a pre-existing, intentional design (avoiding two
affixes spelling alike), not a stream-position artifact, but it meant two
*fresh* generations differing only in this dial weren't 100% guaranteed to
keep the same grammar. Negligible at small vocabulary (measured: 0% effect
at 80 words); real at large vocabulary (measured on `moorian-base`'s own
512-word lexicon, with the pre-fix version of `regenerate_romanization`:
68.2% identical romanization / 76.2% identical IPA between two
romanization-only tweaks differing only in this dial). Still true of
`generate_language` itself (comparing two independent fresh generations) --
fully closing that would mean switching those three functions' collision
check from spelled form to something romanization-independent, a separate,
larger change, not scoped into this pass. But `generator.
regenerate_romanization` -- the actual "tweak an *existing* saved language"
entry point, the practical case that matters -- no longer goes through
those three functions at all: it was rewritten to re-derive just the
romanization scheme and respell the existing lexicon directly (the same
shape `regenerate_orthography` already used), the same fix that also
happens to close the `moorian-base` replay-divergence discovery below for
this function specifically. Re-verified on the real `moorian-base`: grammar
and lexicon IPA now 100% identical between two romanization-only tweaks,
only spelling differs.

## 8. Romanization as basis instead of IPA (L, not committed)

**Goal:** let a language copy Latin orthography conventions (letter/cluster
frequency) even when its underlying sounds diverge from the source --
"I just want it to look like it's based on Latin spelling, I don't care if
the sounds differ."

**Status:** the cheaper approximation discussed (bias `RomanizationRule.
weight` toward a target orthography's own letter-frequency statistics,
without touching IPA at all) was explicitly rejected as a final solution,
not merely shelved -- a true inversion of the IPA-first pipeline stays the
actual goal.

**Why deferred rather than scoped now:** a true inversion touches
`phonology_gen`, `word_builder`, `lexicon_gen`, and `syllable_splice` (which
builds on real donor *phonetic* syllables) -- closer to a second parallel
generation pipeline than a feature add. Revisit after §1-§7 land: the new
tag/strictness plumbing they introduce may make the inversion considerably
cheaper to retrofit than scoping it cold today.

## 9. Richer real-word corpora for mining -- done for Korean, Latin, Mongolian; open for the rest

**Goal:** grow each curated reference profile's own `generation.reference_
languages.real_lexicon.real_words(name)` corpus toward roughly 2000 words
per profile where a real source feasibly allows it -- well beyond today's
ceiling of 400-494 words for most of the 53 profiles (down to the low tens,
or a single-digit handful, for a few thin-tail profiles: Nama, Sumerian,
Navajo, ...). Pronunciation only -- a word's spelling plus its IPA (or a
romanization with a known, reliable, exception-free sound mapping) is
enough; a gloss/meaning is **not** required and this corpus does not need
to stay aligned with the existing gloss-keyed core-vocabulary list used
elsewhere (word selection, translation).

**Why this matters now, not just in the abstract:** §2's `cluster_
frequency_strictness` (done, above) is the first mechanism in this project
to mine real per-cluster frequency directly from this corpus, and its own
honesty is bounded by how much real data exists per profile -- a profile
with only a few hundred words, and only a handful of examples of any given
*triple* cluster, can't really distinguish "genuinely rare" from "just not
sampled yet." Raised directly by the user while reviewing §2's own plan:
confirmed that even the healthier 400-494-word profiles are, in the user's
judgment, thinner than wanted for this kind of mining long-term, not just
the obvious thin-tail outliers.

**What landed, first pass -- Korean, Latin, and Mongolian**, at the user's
request, each grown well past the ALL_MEANINGS ceiling by mining a real,
licensed word list and transcribing it with a small deterministic rule-based
converter (not by hand at this scale), every output validated against the
exact `ipa_tokenizer.tokenize` round-trip the test suite uses before being
accepted:

- **Korean**: 1550 new entries (494 -> 2044 total), from Wiktionary's
  "Korean 5800" list (the National Institute of Korean Language's Basic
  Korean Vocabulary List), via a Hangul-decomposition transcriber (standard
  Unicode syllable-block -> onset/nucleus/coda jamo, 7-way coda
  neutralization, post-obstruent tensification, the same tense-consonant
  simplifications the original 494 entries already use).
- **Latin**: 1550 new entries (494 -> 2044 total), from Kyle P. Johnson's
  "10,000 most common Latin words" list (MIT licence), via a classical-
  Latin letter-to-sound transcriber (consonantal u/i -> w/j, qu -> kw,
  doubled consonant -> the matching modeled geminate, etc.) plus the
  classical penultimate-weight stress rule; macron data isn't available at
  this scale, so vowel length (and therefore stress, for an open penult) is
  approximated from syllable structure and a short list of well-known
  long-vowel endings -- a documented, bounded limitation, not a bug.
- **Mongolian**: 1550 new entries (322 -> 1872 total) -- better than this
  section originally expected, since no dedicated frequency list was known
  to exist for Mongolian when this was scoped; the Mongolian Wordnet
  (`num-milab/monwn` on GitHub, CC BY 4.0) turned up during the build and
  gave a real, licensed, large enough word list after all, via a Cyrillic
  letter-to-sound transcriber in the same spirit as the other two.

Each language's new entries are keyed by the word's own real spelling
rather than an ALL_MEANINGS gloss (see `real_lexicon.py`'s module
docstring and `architecture/OVERVIEW.md` for the full method, source, and
licensing detail per language). The remaining 50 profiles are still at
their original ceiling -- this section stays open for them.

## 10. Universal (not per-source) soft phonotactic biases (M) -- done

**Goal:** model cross-linguistic statistical *tendencies* -- real, broad, but
soft and gradient, not one specific citable fact about one specific real
language the way every §5 `BorderRule` is -- as `TraitProfile` dials
consumed directly by `word_builder.build_word`, not as curated per-language
data.

**Prompted by the user asking** whether a syllable ending on a sound is less
likely to be followed by a syllable starting with the same sound, then
sharpening the question: does such an effect's strength vary by language,
and are there other such *statistical* (not categorical) tendencies? Agreed
with the user this is architecturally a dial, not a new `BorderRule`.

**What landed, first pass -- two independent dials in `word_builder._build_
onset`, both soft downweights (never hard filters, both keep a nonzero
floor):**

- `TraitProfile.identical_consonant_avoidance` (default `0.6`): downweights
  an onset consonant identical to the immediately preceding syllable's own
  final coda. Grounded in Cathcart, "Multiple evolutionary pressures shape
  identical consonant avoidance in the world's languages" (PNAS 2024,
  121(27):e2316677121) -- a large-scale phylogenetic study across 8 language
  families finding that new word forms *without* a within-morpheme
  identical-consonant sequence are coined 17x-35x more often than chance
  alone predicts, in every family studied. Crucially, the same paper finds
  this is specifically a word-*coinage* bias, not a live phonological
  alternation (mutation/loss-rate asymmetries don't clear a neutral-model
  baseline in most families) -- the reason this is a `word_builder` dial,
  not a `BorderRule`. The 17x-35x range is real family-level strength
  variation (answering "does it vary by language" -- yes, by family, by
  about 2x, but the paper gives no finer individual-language breakdown, so
  `0.6` is one honest global default, not a value read off the paper).
- `TraitProfile.homorganic_boundary_avoidance` (default `0.3`): the weaker,
  more narrowly-attested companion -- downweights an onset merely sharing
  the preceding coda's place of articulation (`Consonant.place`) without
  being identical to it. Grounded in Coetzee & Pater (2008), which found
  this broader place-based OCP effect is, in some languages, actually *more*
  robust than strict-identity avoidance -- but attested as a per-language
  synchronic pattern in "some languages," not at Cathcart's 8-family scale
  or with comparable effect-size numbers, hence its own lower default and
  independent dial rather than being folded into the same number.

Both default to `0.0` (exact no-op) everywhere except the three call sites
that resolve a real `TraitProfile` (`generator.py`, `lexicon_gen.py`'s own
`build_word` call, `translation/expansion.py`'s `coin_word` path -- the same
three places `syllable_border_strictness` already threads through). Neither
applies at a `translator._compound_entry` compound boundary: a separate
strand of the dissimilation literature (e.g. Rose 2000 on Afar
antigemination) finds this kind of avoidance weaker across morpheme
boundaries than within one, and `_compound_entry` never calls into
`word_builder` at all (it joins already-built components' IPA directly), so
this is already true by construction, not something added defensively.
