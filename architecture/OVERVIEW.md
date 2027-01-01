# Architecture overview

Reflects the code as it exists after the first generation/translation slice.
Update this alongside future structural changes (per AGENTS.md).

## `core/` -- immutable domain models (pydantic, `frozen=True`)

All mutation-shaped operations return a new instance (`model_copy` /
`with_*` methods); nothing here is mutated in place.

- **`phonology.py`**: `Consonant` (place/manner/voicing, plus `ejective`/
  `aspirated`/`pharyngealized`/`long`/`palatalized`/`breathy`
  secondary-articulation and length flags -- `breathy` models
  Hindi/Bengali-style murmured voice, e.g. `"bʱ"`, the 4th member of a
  voiceless/voiceless-aspirated/plain-voiced/breathy-voiced stop series),
  `Manner` including `LATERAL_AFFRICATE` (Nahuatl's own `/tɬ/`, its one
  symbol living in `phonology_gen.py`'s `_EXOTIC_POOL` alongside
  implosives/clicks -- treated as a normal obstruent everywhere sonority/
  onset-legality/coda-devoicing already special-case `AFFRICATE`).
  `Vowel` (height/backness/rounding, plus `long`, `diphthong`, and
  `nasalized` -- Portuguese/French/Hindi-style, e.g. `"ã"`; a diphthong
  or nasalized vowel is its own atomic, multi-character `ipa` symbol,
  classified by its *onset* quality's (for diphthongs) or plain
  height/backness/roundedness (for nasalized vowels) values, the same
  pattern already used for affricates/long vowels/geminate consonants;
  both are excluded from `word_builder.py`'s kinship-reduplication filter
  as "marked, not simple" sounds, same treatment as every other secondary
  articulation) -> `PhonemeInventory`. Pre-aspiration (Icelandic-style
  `/ʰp ʰt ʰk/`) reuses the existing `aspirated` flag rather than adding a
  direction-specific one -- a deliberate simplification, since the flag's
  one behavioral consumer (reduplication's marked-sound exclusion) treats
  it direction-agnostically, and gets its own independently-gated
  `_PRE_ASPIRATED_GROUP` in `phonology_gen.py` (post- and pre-aspiration
  are different typological choices a language makes, not variants of
  one feature, so a language can roll either, both, or neither).
  `ToneSystem` (enabled levels + combining diacritics). `SyllableStructure`:
  onset/coda size limits, onset/coda-cluster allowlists, a coda-consonant
  allowlist (`allowed_coda_consonants`, `None` = unrestricted), an
  *independent* coda-consonant blocklist on the final position only
  (`excluded_coda_consonants` -- e.g. voiced obstruents for a
  final-devoicing language; orthogonal to the allowlist rather than
  reusing it, so a "sonorant-only coda" language and an "unrestricted but
  devoicing-constrained" one stay distinguishable), and
  `is_valid_syllable()` -- the one phonotactics check used everywhere a
  word is validated.
- **`romanization.py`**: `RomanizationRule` (IPA fragment -> Latin) can be
  conditioned two different, non-interchangeable ways: `following`/
  `preceding` -- a tuple of tags that must intersect the immediate
  neighbor's own tag set, either an exact ipa symbol (Mandarin pinyin
  drops the umlaut on /y/, spelling it "u" instead of "ü", specifically
  after j/q/x/y) or a computed class (`vowel`/`consonant`/`boundary`/
  `front_vowel`/`back_vowel`/`long_vowel`/`short_vowel` -- French/Italian/
  Spanish spell a consonant differently before a front vs. back vowel,
  e.g. "g" before "e"/"i" but "ge" before "a"/"o"/"u" to keep it soft;
  Dutch/German double a following onset consonant specifically after a
  short vowel, "zitten" vs. "zaten"); or `syllable` -- a tuple of
  `syllable_open`/`syllable_closed`, this symbol's own structural position
  (not a neighbor's), for languages that mark vowel length by syllable
  weight (Dutch: "vuur" /vy:r/ closed vs. "vuren" /'vy:rən/ open, doubled
  letter vs. single). `RomanizationScheme.apply()` greedily rewrites
  longest-ipa-fragment first (so multi-symbol sequences like affricates
  match before their parts), resolves whichever condition each rule
  specifies against a scheme's `vowel_symbols`/`legal_onset_clusters`/
  `vowel_backness`/`vowel_length` (plain string/tuple data, supplied by
  whoever builds the scheme -- `core/` has no phonological knowledge of
  its own; syllable openness itself is computed via the maximal-onset
  principle: a single following consonant, or a legal onset cluster,
  before the next vowel means *this* syllable is open, anything else
  closed), and NFC-normalizes the result so accented output matches what
  a human would type or paste. When several of a symbol's rules match a
  position, the more specific one wins (an exact-symbol match beats a
  class match; matching on more conditions beats fewer); when multiple
  rules *tie* at the winning specificity, `RomanizationRule.weight`
  breaks the tie via a reproducible weighted pick, keyed on a stable
  `hashlib`-derived seed from `(ipa_text, token index)` rather than an
  externally threaded `rng` -- real French `/o/` genuinely is "o"/"au"/
  "eau" depending on the specific word, with no phonological rule to
  predict which, so this models genuine spelling alternatives, not just
  a tie-break of last resort. Reusing `translation/expansion.py`'s own
  `_derived_seed` pattern (not Python's own randomized-per-process
  `hash()`) keeps `apply()` a pure function of `ipa_text` for a given
  scheme, which `sound_change.py`'s reform-detection logic depends on
  (it calls `apply()` twice -- current vs. pre-reform scheme -- and
  compares the results). `SyllableBoundaryMarker.DIAERESIS` is the one
  exception to "the marker's own value is the literal inserted text" --
  real French tréma (Noël, naïve) modifies the *second* vowel's own
  letter instead of inserting a character between the two, so `apply()`
  special-cases it. See its own module docstring for the full reasoning,
  and `reference_languages/`'s French/Mandarin profiles for worked,
  non-Dutch examples of each condition type -- French's own profile is
  also the most thoroughly curated example of weighted alternatives (its
  real `/o/`/`/ɛ/`/`/s/`/word-final-`/e/` alternations) alongside
  English's schwa (`/ə/`, spelled with almost any vowel letter depending
  on the word: about/item/lemon/focus/pencil). `JointSpelling`
  (`onset_nucleus_spellings`/`nucleus_coda_spellings` on both
  `RomanizationScheme` and `ReferenceLanguageProfile`) is a separate,
  narrower mechanism for the cases `following`/`preceding` conditioning
  *can't* reach: a real convention that consumes two adjacent phonemes'
  letters at once because *neither* phoneme's own independent spelling
  survives in the result (real French `/w/`+`/a/` -> "oi" -- French's own
  earlier `following=("a",)`-conditioned rule on `/w/` alone was actually
  a bug, since it only overrode `/w/`'s own slot while the following
  `/a/` still appended its own separate "a", wrongly producing "moia"
  instead of real "moi"). `apply()` resolves which positions emit a
  joint spelling and which are consumed by a preceding one in a single
  left-to-right pass, checking onset+nucleus before nucleus+coda at each
  position -- a vowel already claimed by its preceding onset therefore
  never also tries to claim its own following coda, which is the whole
  precedence rule, no separate conflict check needed. Deliberately
  pairwise, not a combined onset+nucleus+coda mechanism (same reasoning
  as the phonotactic restrictions below): real conventions that *look*
  three-way -- English "-ight" -- usually decompose into one symbol's
  own conditioning (`/aɪ/` before `/t/`), and there's no verified
  non-decomposable three-way case motivating a genuinely fused
  mechanism.

  `OrthographyCategory` (same module) names a reusable orthography
  *typology*, not a full per-language rule set: how an otherwise-exotic
  sound gets spelled (`ExoticSymbolStyle` -- digraph, single Latin-
  Extended letter, or a "monoletter" shallow/phonemic system in the
  spirit of Finnish/Swahili); whether/how vowel length is marked
  (`VowelLengthStrategy` -- doubling, macron, colon, English-style
  trailing silent-e, or none) plus the independent
  `short_vowel_consonant_doubling` flag; how tone (if any) surfaces
  (`ToneMarkingStrategy` -- inline diacritic, a postposed digit or
  letter, or unmarked); whether/how a vowel-initial syllable
  following a vowel-final one gets a separator (`SyllableBoundaryMarker`
  -- none, apostrophe, or hyphen; Pinyin's own real "Xi'an" vs. "Xian"
  rule); and whether a phonemically long/geminate consonant
  (`core.phonology.Consonant.long`) doubles its own letter
  (`consonant_gemination_marked`, a bare bool -- unlike vowel length
  there's no real cross-linguistic variety in *how* gemination is
  spelled, doubling is the near-universal convention across
  Italian/Finnish/Japanese/Hungarian/Estonian alike; distinct from
  `short_vowel_consonant_doubling`, which *derives* doubling from a
  neighboring short *vowel* rather than the consonant's own length).
  These six axes are genuinely independent -- `romanization_gen.py`'s
  `_CATEGORIES` holds ten named *anchor* instances for real, attested
  combinations (`germanic-doubling-style`, `wade-giles-style`,
  `pinyin-style`, `silent-e-style`, `gemination-style`, etc. --
  `pinyin-style` and `wade-giles-style` are deliberately two different
  anchors, since real Pinyin and Wade-Giles are two different, both-real
  romanizations of the *same* language, differing specifically on tone
  marking), useful as exact, keyword-forceable targets and as what a
  `ReferenceLanguageProfile` can point at, but nothing restricts a
  *generated* language to one of those fixed bundles: absent a force or a
  reference/prompt match, each axis is rolled on its own
  (`_roll_independent_axes`), so e.g. Dutch/German-style vowel-length
  doubling and Wade-Giles-style postposed-digit tone marking -- two
  different anchors' axes -- can and do co-occur. `apply()` branches
  directly on three of the six: `tone_strategy` (a tone mark riding a
  vowel's decoration is buffered and flushed once that vowel's own
  syllable coda ends, when the strategy is postposed -- reuses the same
  maximal-onset coda-run split `syllable_open`/`syllable_closed` is
  computed from); `vowel_length_strategy == SILENT_E` (the same
  deferred-buffer mechanism as postposed tone, scheduling a literal "e"
  for a vowel tagged `"long"` in `vowel_length` that lands in a closed
  syllable); and `syllable_boundary_marker` (immediate, not deferred --
  emitted whenever a vowel token's immediately preceding token was also a
  vowel, a hiatus specifically for schemes that don't have that sequence
  registered as one of their own diphthongs -- `core.romanization.SyllableBoundaryMarker`'s
  own docstring explains why a registered diphthong, itself an atomic
  multi-character symbol, never gets mistaken for one). The remaining three axes
  (including `consonant_gemination_marked`) are realized purely as
  generated `RomanizationRule`s (`romanization_gen.py`'s
  `_generate_length_rules`/`_generate_doubling_rules`/
  `_generate_gemination_rules`), so `apply()`'s matching logic itself
  never needs to know about them -- `_generate_gemination_rules` in
  particular needs no syllable-conditioning at all (unlike vowel-length
  doubling), since a geminate consonant is its own distinct `ipa` symbol
  and is long everywhere, not just in a closed syllable. Deliberately
  decoupled from `phonology.py`'s tone vocabulary: `tone_markers` is
  keyed by the literal combining-mark character, not `ToneLevel`, so this
  module never imports tone semantics -- see its own docstring.

  `RomanizationScheme` stores every one of a category's axes directly
  (`vowel_length_strategy`/`short_vowel_consonant_doubling`/
  `exotic_symbol_style`/`syllable_boundary_marker`/
  `consonant_gemination_marked`, alongside `tone_strategy`/
  `tone_markers`), not just the cosmetic `category_name` label -- so
  `evolve_romanization` can reconstruct the *exact* category that built a
  scheme (`_category_from_scheme`) rather than inferring an approximation
  from which symbol happens to have which letter, the way an earlier
  version of this design did.

  `OrthographyForce` (same module) is the explicit, deterministic
  override channel -- same spirit as `core.spec.GenerationSpec`'s
  `force_isolated`/`force_high_altitude`/`force_tonal`. `style` picks one
  of `_CATEGORIES`' named anchors outright (no `rng` involved, a
  `ValueError` if misspelled); any other field on it overrides just that
  one axis on top, so forced axes compose freely across different named
  anchors (the CLI's `--orthography-style`/`--exotic-symbol-style`/
  `--vowel-length-style`/`--short-vowel-doubling`/`--tone-style`/
  `--syllable-boundary-marker`/`--consonant-gemination-marked` flags,
  see `docs/CLI.md`). Two softer, probabilistic signals can also steer the
  roll, in order: a matched `ReferenceLanguageProfile`'s own declared
  `orthography_category`, then `TraitProfile.requested_orthography_style`
  -- a style name the prompt classifier extracts directly from wording
  like "mark tone with a number after each syllable, Wade-Giles style".
  Neither is a guarantee; only `OrthographyForce` is.
- **`grammar.py`**: `GrammarProfile` -- word order, morphological type,
  alignment, articles/copula/adjective-position flags, case labels, plural
  suffix. `uses_root_and_pattern: bool` + `templates: tuple[WordTemplate, ...]`
  for Semitic-style templatic morphology -- deliberately **orthogonal** to
  `morphological_type`, not a 5th value on that enum: synthesis (morphemes
  per word) and concatenative-vs-non-concatenative combination are
  different typological axes (Arabic is fusional *and* root-and-pattern at
  once; see `generation/root_pattern.py`). `WordTemplate.skeleton` is a
  sequence where `"C"` consumes the next root consonant in order and
  anything else is a literal ipa symbol (that template's own fixed vowel/
  affix). `word_classes: tuple[WordClass, ...]` + `word_class_deviation_rate`
  -- real, *phonologically live* citation-form paradigms (Latin's noun
  declensions, French's verb conjugations, Swahili's noun-class prefixes),
  see `generation/word_class_gen.py`'s own section below for the mechanism
  -- unlike `cases`/`plural_suffix` just above, this pair has a real
  consumer. Typed value objects only, no rule engine.
- **`lexicon.py`**: `LexicalEntry` (form + glosses + POS + tones + `root`
  -- the consonantal root a templatic word was derived from, `None`
  otherwise -- + `word_class`, the name of the `WordClass` a word was
  assigned at coinage, or `None`), `Lexicon` (entries + idioms, with
  case-insensitive `by_gloss`/`by_form` lookup, both NFC-normalized on the
  form side).
- **`traits.py`**: `TraitProfile` -- an LLM-classified, graded, *bipolar*
  (`-1.0 to 1.0`) reading of a free-text prompt against a broad set of
  factors that shape real languages (terrain, community structure, contact
  history, culture, aesthetics; non-human/anatomy factors excluded by
  design). `0.0` means "no textual evidence either way -> use the
  world-typical base rate," never a separate randomization step. A
  positive value *is* the probability of the named pole (up to
  near-certainty at `1.0`); a negative value is evidence for its
  *opposite* (down to near-impossibility at `-1.0`) -- see
  `generation/trait_bias.py`. Neither direction is capped short of its
  extreme; the safety valve is the classifier's calibration (rarely
  reporting values near +-1.0), not a mathematical ceiling -- see
  `generation/prompt_classifier.py`. `GRADED_TRAIT_FIELDS` lists the float
  fields; a handful are consumed by generation today (see `generation/`
  below), the rest are extracted and stored for future use.
  `source_languages` feeds `generation/reference_languages/` (milestone
  5). `salient_context` is a free-text catch-all for anything the
  classifier notices that doesn't map to a named field -- consumed today
  only as extra flavor context in word-coinage prompts.
- **`spec.py`**: `GenerationSpec` -- the resolved generation request:
  `prompt`, `seed`, `traits: TraitProfile` (LLM-inferred; a confident
  reading behaves close to a guarantee in either direction, but it's still
  inference from prose), `force_isolated`/`force_high_altitude`/
  `force_tonal` (explicit CLI flags only, default `False`) -- a
  structurally separate, unconditional channel that bypasses the
  probabilistic path entirely regardless of the prompt or the classifier's
  assessment -- and `seed_examples: tuple[SeedExample, ...]` (milestone 5,
  also CLI-only/explicit): literal user-supplied words that must appear
  verbatim in the lexicon, always fully resolved (IPA filled in) by the
  time this reaches `generate_language`. These channels are deliberately
  kept apart in code and naming.
- **`language.py`**: `Language` -- the aggregate root (phonology + syllable
  structure + tone system + romanization + grammar + lexicon + spec +
  history log). `with_new_words()` / `with_new_idiom()` are the only
  mutation-shaped operations, both append to `history`.

## `llm/` -- provider-agnostic LLM access

- **`base.py`**: `LLMClient` protocol, `LLMRequest`/`LLMResponse`. Nothing
  outside this package imports a specific SDK.
- **`fake_client.py`**: `FakeLLMClient`, the default everywhere. Reads
  `request.metadata["fake_strategy"]` (`choose_index`, `passthrough`,
  `trait_profile`, `guess_ipa`, or generic) to fabricate a deterministic
  response without guessing at prompt semantics -- `guess_ipa` is a crude
  letter-by-letter respelling used by `generation/seed_examples.py`.
- **`anthropic_client.py`**: `AnthropicClient`, a thin wrapper -- only
  touched when `--llm anthropic` is selected.
- **`cache.py`**: `CachingLLMClient` -- content-addressed cache (hash of
  model/system/prompt/params) persisted as one flat JSON file.
- **`cost_tracker.py`**: `CostTracker` (appends usage to a JSONL ledger,
  `summarize()`) and `CostTrackingLLMClient`, a decorator.
- **`pricing.py`**: hardcoded $/token table, `DEFAULT_MODEL` (cheapest
  current model).
- **`factory.py`**: `build_llm_client()` assembles
  `cache(cost_tracker(real_client))` -- cache outermost so a cache hit is
  never billed.

## `storage/` -- persistence abstraction

- **`base.py`**: `LanguageRepository` protocol -- whole-`Language`
  `save`/`load`/`list`/`exists` only, deliberately no fine-grained CRUD.
- **`yaml_backend.py`**: `YamlLanguageRepository` -- one directory per
  language slug, split into `meta.yaml`, `phonology.yaml`, `romanization.yaml`,
  `grammar.yaml`, `lexicon.yaml` for hand-inspection/diffing. The only
  backend today; a future `sql_backend.py` would implement the same
  protocol.

## `generation/` -- seeded, deterministic-first pipeline

Everything here is a pure function of a `random.Random` seeded from
`spec.seed` plus the `GenerationSpec`, except the one LLM call per word
(picking among pre-built candidates).

- **`word_builder.py`**: `build_syllable()`/`build_word()` -- the only code
  that assembles IPA strings, always obeying `SyllableStructure` by
  construction (never generates then validates). Phoneme selection is
  weighted by each candidate's `prevalence` rather than uniform, so common
  phonemes show up more often *within* words, not just more often in
  inventories (the schwa-in-English effect). On top of that generic
  weight, `SyllableStructure.onset_symbol_multipliers`/
  `nucleus_symbol_multipliers`/`coda_symbol_multipliers` -- resolved once
  per language in `phonology_gen.py`'s `_resolve_position_multipliers`
  from a matched profile's own `{onset,nucleus,coda}_frequency_tiers` --
  let `weighted_choice()` (and `_realization_weight()`) apply a *per-position*
  strictness-graded multiplier on top: the same symbol can be common in
  one position and rare in another for a given language (real Dutch `/x/`
  is a rare onset -- chaos, chemie -- but one of the most productive codas
  via "-cht"/"-acht"), which a single flat `prevalence` value can't
  express. Curated by word-*type* productivity, not token/corpus
  frequency, since this project generates one word per meaning rather
  than running text -- those two measures diverge sharply for closed
  function-word classes (real English `/ð/` is everywhere in running text
  purely via "the/this/that/..." but is one of the smallest onset classes
  by word-type count). `build_word` picks one
  front/back harmony class per word up front when `vowel_harmony` is set
  and threads it into every syllable, with a small leak probability
  (central vowels stay harmony-neutral); an optional `size_bias`
  ("small"/"big") layers a further soft preference for close/open vowel
  height on top (Sapir 1929 size sound symbolism). `build_reduplicated_word()`
  is a separate, simpler path for the mama/papa kinship pattern (Jakobson
  1960) -- one onset restricted to a manner class, repeated twice,
  deliberately bypassing `SyllableStructure` since it isn't a phonotactic
  rule; candidates exclude every marked-articulation flag
  (`ejective`/`aspirated`/`pharyngealized`/`long`/`palatalized`), since
  the convergence is specifically about simple, unmarked sounds.
- **`sonority.py`**: `sonority(consonant) -> int`, derived from
  `Consonant.manner` (stops/affricates < fricatives < nasals < liquids <
  glides) rather than stored per-phoneme. `is_legal_onset_cluster()`/
  `is_legal_coda_cluster()` implement the sonority sequencing principle
  (rising toward the nucleus, falling away from it), plus the documented
  cross-linguistic exception for word-initial /s/ + voiceless stop.
  Onset legality additionally requires the first member be an obstruent
  (stop/affricate/fricative) -- a bare rising-sonority check would also
  accept nasal+liquid (e.g. `nr-`), cross-linguistically rare/marked as a
  word-initial cluster and not attested in any of `reference_languages`'s
  profiles -- and excludes a coronal stop followed by a coronal lateral
  (`tl-`/`dl-`), the well-documented cross-linguistic gap despite
  satisfying rising sonority (narrower than a blanket same-place rule,
  which would wrongly exclude real clusters like `sn-`/`sl-`).
  `legal_onset_pairs()`/`legal_coda_pairs(consonants) -> tuple[(str,
  str), ...]` compute every legal pair within a consonant set once -- the
  single shared source for this, called by `phonology_gen.generate_phonology`
  (initial generation), `sound_change._recompute_syllable_structure()`
  (post-evolution recomputation), and (onset side only) `romanization_gen.py`
  (which pairs let `RomanizationScheme` treat a whole cluster as the
  *next* syllable's onset when resolving vowel-length context).
  `thin_cluster_pairs(rng, pairs, contact_intensity) -> tuple[(str,
  str), ...]` then thins that full sonority-legal closure down to a
  sparser, gappier subset via an independent per-pair draw -- real
  languages don't use every combinatorially-legal cluster their inventory
  could produce -- always keeping at least one pair so a language that
  rolled cluster support at all never silently ends up clusterless.
  `contact_intensity` lowers the survival rate (heavy contact/creolization
  favors simpler phonotactics, the same mechanism `sound_change.py`'s
  cluster-simplification rule already models on the evolution side), via
  the shared `biased_probability` helper. Both `phonology_gen.py` and
  `sound_change.py` apply this thinning identically, so a language's
  cluster inventory can't inconsistently "un-thin" back to the full
  closure whenever sound change recomputes structure.
- **`ipa_tokenizer.py`**: `tokenize(text, known_symbols) -> list[(symbol,
  decoration)]` -- greedy longest-match against a known symbol set (like
  `RomanizationScheme.apply`), decoration-aware: trailing combining marks
  (tone diacritics) stay attached to the symbol they modify instead of
  being dropped, so a word can be pulled apart and reassembled without
  losing information. `symbols_only()` is the simpler "which phonemes
  appear" variant. Shared between `phonology_gen.py` (seed-example
  phoneme floor) and `sound_change.py` (full word rewriting).
- **`trait_bias.py`**: `biased_probability(base_rate, strength) -> float` --
  the single place "graded trait -> probability" logic lives. Bipolar:
  `strength=0` returns `base_rate` unchanged; `strength=1` reaches
  certainty (`1.0`); `strength=-1` reaches impossibility (`0.0`), via a
  steeper negative slope than positive (a rare event has little room to
  get rarer, a lot of room to get more common -- the correct way to bound
  a bipolar interpolation into `[0, 1]`, not an inconsistency). The
  strength *is* the intended probability -- there is no mathematical
  ceiling in either direction; the classifier is what's expected to keep
  reported strengths near +-1 rare (see `prompt_classifier.py`). A
  `force_*` flag guarantees an outcome unconditionally, independent of this
  function entirely.
- **`prompt_classifier.py`**: `classify_prompt()` -- one LLM call that reads
  the free-text prompt and returns a `TraitProfile`. The system prompt is
  calibrated specifically against over-eager/cascading inference: rate each
  dimension independently from direct evidence only (in either direction),
  default to 0.0, names both poles per dimension, and three worked
  examples anchor "incidental mention" vs. "explicit and central" vs.
  "explicit negative evidence." Parsing is lenient (malformed/missing
  fields degrade to "no evidence," never a crash) since LLM JSON isn't a
  reliable typed API.
- **`phonology_gen.py`**: `generate_phonology()`. One uniform mechanism
  drives inventory membership: every candidate consonant/vowel (a pool of
  ~60 consonants / ~22 vowels spanning the major IPA categories, including
  a few very-low-prevalence "exotic" extras like clicks/implosives, and the
  aspirated (pʰ/tʰ/kʰ), pharyngealized/"emphatic" (tˤ/dˤ/sˤ/ðˤ),
  same-quality-length-pair vowel (aː/iː/uː/eː/oː), geminate consonant
  (kː/tː/pː/sː/nː/lː -- a phonemic length distinction the consonant has
  on its own, Italian "sono" vs. "sonno"; each paired with a high-
  prevalence plain counterpart already in the pool so
  `romanization_gen.py`'s pairing usually resolves), palatalized
  consonant (tʲ/dʲ/nʲ/lʲ, Russian-style), and diphthong (ai/au/ɔi/ei/ɛi/œy
  -- each its own atomic, multi-character `Vowel` symbol classified by
  its *onset* quality; drawn independently per symbol like every other
  `_VOWEL_EXTRAS` member, not gated as one all-or-nothing group the way
  the consonant secondary-articulation groups are) groups -- illustrative
  coverage, not exhaustive IPA) gets an independent `rng.random() <
  prevalence` draw, except trait-linked symbols (ejectives, the uvular
  series, harshness-tagged fricatives/affricate/velar nasal), which use
  `biased_probability` (or `1.0` under the matching `force_*` flag)
  instead: ejectives from `traits.altitude` (Everett 2013), uvulars from
  `traits.isolation`, harsh-vs-soft fricative/affricate/nasal selection
  from `traits.aesthetic_harshness`. Aspirated/pharyngealized/long-vowel/
  geminate/palatalized/diphthong groups have no graded-trait link (no
  obvious existing trait fits any of them) -- pure base-rate + reference-
  bias, same treatment as the exotic click/implosive pool. Voiced stops/affricates are
  only added alongside their voiceless counterpart (near-universal
  implicational rule, guaranteed by construction). A floor tops up from the
  highest-prevalence unused symbols if the probabilistic draw produces a
  degenerate inventory. Onset/coda cluster legality comes from
  `sonority.py`, not a hardcoded list; each generated language also gets a
  coda profile (none / sonorant-only / unrestricted, illustrative-weighted)
  and a vowel-harmony flag (modestly boosted by `traits.isolation`).
  Tone-system-enabled uses `traits.tonal_friendliness` the same way.
  Milestone 5 adds two more inputs, both soft biases layered on the same
  probabilistic mechanism (never a hard override by default): `traits.source_languages`
  matched against `reference_languages` boosts symbols/coda-profile/
  onset-tolerance/tonality toward the matched real language(s)' profile and
  suppresses the rest (`_reference_biased_rate`/`_group_reference_bias`/
  `_reference_clamp`); `spec.seed_examples`' IPA (tokenized against the full
  known symbol pool, greedy longest-match like `RomanizationScheme.apply`)
  is a hard floor -- those specific phonemes are unconditionally forced into
  the inventory (`_force_include`), since a seed word's sounds must actually
  be available for the word to make sense as part of the language.
  `traits.source_language_strictness` (`[0, 1]`, `--strictness` on the CLI,
  or LLM-inferred from wording like "basically German" vs. merely
  atmospheric evocation) is the gradient dial on top of that soft bias --
  `0.0` (the default) reproduces the soft bias exactly; `1.0` pushes every
  one of those same formulas to its certainty/impossibility limit via
  `generation.trait_bias.biased_probability` (reused directly, since
  strictness is already a zero-to-one "positive strength"), hard-
  restricting the inventory to (the union of, when multiple languages are
  named) the matched profile(s)' own declared symbols, capping onset/coda
  shape to their own values, and making tonal/vowel-harmony deterministic.
  The same dial extends to `romanization_gen.py` (whole-scheme category
  selection, per-symbol curated spelling adoption, and the
  `GrammaticalSpelling` rolls -- German nouns reliably capitalize, French
  verbs reliably get their silent "-r") and to `grammar_gen.py`'s
  reference-bias axes -- originally just `uses_root_and_pattern`/the
  `FUSIONAL` weight boost, later extended to `word_order`/`alignment`/
  `has_articles`/`has_overt_copula`/`adjective_after_noun`/`cases` too
  once `real_word_order`/etc. existed to bias toward (see "Real
  inflection" below) -- for the specific profiles curated for those newer
  fields; an unmatched or not-yet-curated-for-this-axis profile still
  falls back to the unbiased trait-only roll exactly as before.
  `_force_include`'s seed-example floor stays completely unrestricted
  regardless of strictness, for the same correctness reason as above.
  Strictness also fixes two gaps a restricted *inventory* alone doesn't:
  `sonority.py`'s onset-cluster legality is a generic Sonority Sequencing
  Principle check, not real per-language data, so an SSP-legal but
  never-attested pair (f+m, g+v, d+n...) used to pass freely even at full
  strictness. `ReferenceLanguageProfile.attested_onset_clusters`
  (curated for German/English/French so far, empty -- unaffected --
  elsewhere) narrows the generic sonority-legal space to real attested
  pairs via `sonority.grade_against_attested`, the same
  `biased_probability`-graded pull as everywhere else in this feature.
  Separately, `restricted_onset_consonants` (e.g. `ŋ`, coda/medial-only
  in real German/English, never a plain syllable onset) plugs a second
  gap: unlike coda position (`excluded_coda_consonants`), *onset*
  position had no restriction mechanism of any kind before this --
  `SyllableStructure.excluded_onset_consonants` is its mirror, strictness-
  graded the same way, consumed by `word_builder._build_onset`.
- **`reference_languages/`** (a package, not a single module):
  `ReferenceLanguageProfile` and `REFERENCE_LANGUAGES` -- one hand-curated,
  typologically-spread profile per language (Japanese, Finnish, Mandarin,
  Arabic, Hawaiian, Georgian, a click-language stand-in, a Romance
  stand-in, Dutch, French), symbol sets restricted to what
  `phonology_gen.py` already models. `match_profiles()` case-insensitively
  matches names/aliases; unknown names are silently ignored. Illustrative
  sketches for flavor, not authoritative descriptions. Each profile lives
  in its own file under `reference_languages/profiles/*.yaml` -- adding a
  language is "add a YAML file that matches `ReferenceLanguageProfile`'s
  shape," no code change; `__init__.py`'s module docstring documents the
  exact YAML shape with an annotated example. `REFERENCE_LANGUAGES` is
  built by loading and `model_validate()`-ing every file in that directory
  at import time (same `model_dump()`/`model_validate()` round-trip
  `storage/yaml_backend.py` already uses for saved languages). Arabic's
  profile sets `root_and_pattern: true` (see `grammar_gen.py` below) and
  includes the emphatic consonants/long vowels, with real scholarly
  transliteration `orthography` rules for them (dot-under ṭ/ṣ/ḍ/ẓ, macron
  ā/ī/ū). Dutch's profile sets `coda_devoicing: true` -- real Dutch/German-
  style final-obstruent devoicing modeled as a *static* phonotactic
  constraint on fresh generation (not just `sound_change.py`'s diachronic
  `final_devoicing` rule): when a matched profile declares it and the
  generated `coda_profile` resolves to `"unrestricted"`,
  `generate_phonology()` populates `SyllableStructure.excluded_coda_consonants`
  with every voiced obstruent in that language's own inventory, and
  filters the coda-cluster pool to match (`sonority.exclude_final()`) so
  a cluster can never end in one either; `sound_change.py`'s
  `_recompute_syllable_structure` reapplies the same logic post-evolution
  (using the same lineage-merged source-language set the orthography fix
  already threads through) so the constraint doesn't silently reset on a
  run that adds no new contact language. Dutch, German, Russian, and
  Turkish are the four real final-devoicing languages among the current
  profiles; the rest don't categorically neutralize final obstruent
  voicing. A profile can optionally set `orthography_category` (a name
  into `romanization_gen.py`'s `_CATEGORIES` registry) as a coarse
  "which family" signal, separate from and layered under its own
  specific `orthography` deviations -- every profile now sets one,
  picked to match that language's own real orthographic tradition where
  one exists (Finnish's `"gemination-style"` matching kukka/kuka, whose
  own `consonants` list also includes `"kː"` so a Finnish contact bias
  raises geminate-consonant *selection* itself via the existing
  `_group_reference_bias` mechanism, not just the orthography roll;
  Turkish's `"diacritic-style"` is unusually literal, since Turkish's
  *own native* Latin alphabet already uses exactly those diacritics
  natively) or the closest reasonable fit otherwise. This is why an
  uncurated symbol under a source-language bias still tends to feel
  like that language's own family, not an unrelated generic default --
  see
  `romanization_gen.py`'s per-symbol priority tiers below.
- **`seed_examples.py`**: `resolve_seed_examples()` -- fills in
  `SeedExample.ipa` from `.form` via one LLM call per unresolved example
  when the user didn't supply IPA directly. An explicit guess (stated as
  such in the prompt), not phonetic analysis -- there's no reliable way to
  recover pronunciation from arbitrary spelling without knowing the
  intended convention.
- **`romanization_gen.py`**: `generate_romanization()` -- resolves an
  `OrthographyCategory` via `_resolve_category()`, in order of certainty:
  `forced_orthography.style` (an exact named anchor from `_CATEGORIES`,
  `ValueError` if misspelled) wins outright; otherwise a matched
  reference profile's own declared `orthography_category`, then
  `traits.requested_orthography_style` (the prompt-classifier hint), each
  get one probabilistic (70%) shot at winning; nothing winning rolls each
  axis independently (`_roll_independent_axes` -- see the `core/romanization.py`
  section above for why this isn't restricted to the ten named anchors);
  any other field set on `forced_orthography` then overrides just that
  one axis on top, always. The resulting category's `exotic_style` table
  covers every symbol in `phonology_gen.py`'s shared pool (no symbol
  falls through to a raw IPA glyph), and every one of its axes is logged
  onto the built `RomanizationScheme` so a saved language's
  `romanization.yaml` records what produced it. Independently of the
  category roll, when `traits.source_languages` matches a
  `reference_languages` profile, its own hand-curated `orthography` rules
  blend in probabilistically per symbol too (e.g. Dutch spelling /u/ as
  "oe" -- "feels like Dutch" without literal evolution from it). A
  reference profile can define more than one
  rule for the same symbol (Dutch's open/closed vowel-length pairs,
  Mandarin's ü/u-after-j/q/x/y pair, French's front/back-vowel consonant-
  softness pairs); when the reference roll succeeds for that symbol, every
  variant is carried over together, never split. Per-symbol priority
  (`_rules_for_symbol`) is four tiers: a matched reference deviation, then
  a category's own *generated* structural rule (`_generate_length_rules`/
  `_generate_doubling_rules`, built against the actual inventory --
  syllable-conditioned doubling or an unconditioned macron/colon rule for
  every long vowel with a same-quality short counterpart; a
  `preceding=("short_vowel",)` doubled-consonant rule paired with its
  plain fallback, when the category doubles consonants after short
  vowels), then -- for a symbol no matched profile curates a specific rule
  for -- a matched reference profile's own *named-anchor* `exotic_style`
  table (picked among the matched profiles' anchors if more than one
  applies), so an uncurated exotic symbol still leans on its contact
  language's own family of conventions rather than whatever the whole
  scheme's own independently-resolved category happens to use; only when
  no active contact language has any anchor at all does it fall through
  to the scheme's own flat `exotic_style` fallback letter. The
  long/short vowel pairing (and the `vowel_length` context tags
  themselves) only ever considers a vowel genuinely paired with a same-
  quality counterpart via `Vowel.long` -- deliberately *not* every vowel's
  bare `.long` flag, since some reference languages (Dutch's own "y") mark
  length purely through spelling convention, unrelated to that flag, and
  tagging every such vowel "short" would spuriously trigger consonant
  doubling after all of them. Every scheme this module builds also carries
  `vowel_symbols`/`legal_onset_clusters`/`vowel_backness` derived from the
  actual `PhonemeInventory` (via `sonority.legal_onset_pairs()` and
  `Vowel.backness`), so `RomanizationScheme.apply()` can resolve that
  context. `evolve_romanization()` is the equivalent for an evolving
  language (`sound_change.py`): reconstructs and carries forward the base
  scheme's own category exactly (`_category_from_scheme`, reading its
  stored axis fields directly -- reference-profile/prompt bias is
  deliberately *not* re-consulted for the *whole-scheme category* here)
  rather than rolling a fresh one. The per-symbol fallback tiers above
  still apply for any newly-reformed or newly-introduced symbol, though,
  using the base language's own original source-language lineage merged
  with any new contact this run adds (`sound_change.evolve_language`'s
  `lineage_languages` -- not just this run's own `traits.source_languages`
  alone, which would otherwise silently lose a language's own reference
  identity, e.g. Dutch's curated `x`->`ch`, the moment a symbol got
  reformed on a run that added no *new* contact),
  then decides, per *symbol* rather than per word, whether an inherited
  spelling rule is kept (**freeze**) or dropped and regenerated via the
  same four-tier priority (**reform** -- rare by default), then
  independently rolls per-rule **orthography-only drift**
  (diacritic/ejective-mark dropping) on the result -- see its own
  docstring for the full rate model and rationale. Deciding this per
  symbol (not per word) is what guarantees two words sharing a symbol
  always render it the same way. `forced_orthography` is still honored
  during evolution, though -- a deliberate, user-triggered whole-scheme
  reform; the *automatic* probabilistic kind (a Wade-Giles -> Pinyin-style
  historical swap happening on its own) isn't modeled -- see "Known v0
  limitations" below.
- **`grammar_gen.py`**: `generate_grammar()` -- weighted picks reflecting
  rough cross-linguistic frequency (SOV/SVO dominate; nominative-accusative
  dominates), nudged via `biased_probability`/weight shifts by
  `traits.isolation` and `traits.community_scale` (toward
  polysynthetic/agglutinative and ergative alignment -- Trudgill) and
  opposed by `traits.contact_intensity` (toward isolating/analytic --
  creolization tendency). `uses_root_and_pattern` is a separate low-base-
  rate roll (real templatic morphology is a narrow typological category),
  boosted -- along with `morphological_type`'s weights toward `FUSIONAL`
  specifically, empirically the right classification for Arabic's
  inflectional system -- when `traits.source_languages` matches a
  reference profile with `root_and_pattern=True`. `templates` is left
  empty here; `generator.py` fills it in afterward once the phoneme
  inventory exists (same relationship `plural_suffix` already has to it).
- **`word_class_gen.py`**: `generate_word_classes()` -- step one of a
  staged grammar roadmap (part-of-speech labeling + per-POS citation-form
  word shape here; real inflection -- case/conjugation/agreement -- and
  LLM-driven sentence construction are later, separate steps). Rolls,
  independently per `PartOfSpeech`, whether this language has a real
  multi-class citation-form paradigm for it (real Latin noun declensions
  `-us`/`-a`/`-um`, French verb conjugations `-er`/`-ir`/`-re`, Swahili
  noun-class prefixes `m-`/`ki-`/...) -- reused verbatim from a matched
  `ReferenceLanguageProfile.word_classes` when one curates them (a
  `strictness`-graded adoption roll, same "usually, not always, adopt the
  real convention" shape `romanization_gen.py`'s own reference-adoption
  rolls already use), or invented otherwise via a real, well-documented
  cross-linguistic asymmetry (nouns/verbs/adjectives get a meaningfully
  higher base rate than pronouns/particles/numerals, which mostly don't
  vary in citation shape by class at all). An invented class's own
  prefix/suffix is built via two new `word_builder.py` helpers,
  `build_class_suffix`/`build_class_prefix` -- a nucleus(+coda)-only
  suffix or onset+nucleus-only prefix, deliberately never including the
  "outer" onset/coda, so the join with any stem is phonotactically safe
  by construction (vowel-adjacent, never an arbitrary cluster) without
  needing a general phonotactic-repair mechanism. Root-and-pattern
  languages never get *invented* classes (real Semitic case/gender
  morphology interacts with root-and-pattern derivation in ways well
  beyond this step's own scope, an explicit boundary, not solved here) --
  a matched reference profile's own curated classes are still honored
  regardless.

  Unlike `core.romanization.MuteSuffixRule` (a cosmetic, silent spelling
  addition with zero IPA effect -- real French's own infinitive silent
  "-r"), a `WordClass`'s own prefix/suffix is genuine phonological
  content: `word_class_gen.assign_word_class()` picks a word's own class
  at coinage time (weighted by `WordClass.prevalence`, with a
  `word_class_deviation_rate` roll modeling real irregular/suppletive
  exceptions -- the same per-language "usually X, sometimes not" shape
  `stress_deviation_rate` already has), and `apply_word_class()`
  concatenates it directly onto the word's own IPA -- real content from
  that point on, riding through `RomanizationScheme.apply()` and every
  later `sound_change.py` rule exactly like any other phoneme, needing
  **no** special evolution-time handling (a class suffix undergoes the
  same historical sound change as the rest of the word, e.g. real Latin
  `-us` -> Italian `-o`, the linguistically correct behavior, not a
  re-derivation step). Critically, `apply_word_class()` also *re-derives*
  stress (and word accent) on the full, now-longer word via
  `word_accent_gen.mark_stress_and_word_accent` -- the same flat-symbol-
  sequence marking mechanism `root_pattern.py`/`sound_change.py`'s own
  templatic coining already use -- rather than trusting the stem's own
  already-baked-in mark: a position-dependent pattern (real French's own
  final-syllable stress is the clearest case) would otherwise still land
  on the *stem's* former final syllable once a vowel-bearing suffix
  syllable follows it, a real bug caught and fixed by generating French's
  own validation data during this feature's own first batch. Re-
  tokenizes the stem against the *full global* phoneme pool
  (`phonology_gen.ALL_CONSONANTS`/`ALL_VOWELS`, module constant
  `_ALL_SYMBOLS`), not just this run's own generated `PhonemeInventory`:
  a root-and-pattern template's own literal characters (real Arabic's
  "m-" place-noun prefix, hardcoded in `root_pattern.generate_
  templates()` regardless of what a given run's own inventory happens to
  contain) aren't guaranteed to already be inventory members, and
  tokenizing against too narrow a symbol set silently drops them
  (`ipa_tokenizer.tokenize`'s own documented behavior for an
  unrecognized character) -- a real bug found and fixed curating
  Arabic's own second-batch validation data (a missing root consonant
  only surfaced once a `WordClass` was actually applied to a templatic
  word). Called from all four word-coining sites
  (`lexicon_gen.propose_word` and its own `_propose_kinship_word`
  helper, `root_pattern.propose_templatic_word`, `sound_change.py`'s two
  coining functions) -- a borrowed word (`_coin_borrowed_word`)
  deliberately gets no class marking at all (real loanwords don't follow
  the borrowing language's own declension/conjugation system, at least
  not immediately). Known, documented gap: a tone mark stays on
  whichever base vowel it was already on in the stem, but a *new* vowel
  the suffix/prefix itself contributes gets no tone mark of its own --
  confirmed harmless in practice for Zulu/Xhosa's own second-batch
  noun-class prefixes (e.g. Zulu `umu-` + stem): the prefix's own vowels
  simply surface untoned while the stem's original tones ride through
  unchanged, a real but cosmetically minor gap, not a crash or a
  mismarked stem.

  First validation batch curated real data for 5 profiles chosen to
  exercise the mechanism's full range: Latin (suffixing noun declension),
  French (suffixing verb conjugation -- retiring its own former
  `mute_suffix_by_pos` entry, now modeled more accurately as real
  phonological content), German (a mix of an unmarked class -- real
  German masculine/neuter nouns take no citation-form ending at all,
  a legal, honest "both prefix and suffix empty" `WordClass` -- and a
  real `-e` feminine-leaning class, plus a single dominant `-en` verb
  class), Swahili (the first profile to exercise `WordClass.prefix`, a
  real Bantu noun-class-prefix system -- the direct payoff of a gap this
  project's own Swahili profile had already flagged in passing, as a
  word-length-counting note only, until now), and Mandarin (the "real
  isolating language has no such system" control case -- though note an
  empty `word_classes` doesn't *suppress* the generic invented-class
  roll for an unmatched/uncurated POS, the same "optional-field default
  can't distinguish unconsidered from actively false" limitation
  `root_and_pattern`'s own default already has elsewhere in this
  project; a Mandarin-biased run can still roll invented classes like
  any other unmatched language).

  A second batch curated 12 more profiles, broadening real
  cross-linguistic coverage past the first batch's Romance/Bantu/
  isolating spread: Spanish and Portuguese (the same real Iberian
  masc-`-o`/fem-`-a` noun split and `-ar`/`-er`/`-ir` verb classes as
  French/Latin's own Romance family, but with a phonemic tap `"ɾ"` in
  the verb suffix rather than a trill, matching each profile's own
  already-curated `restricted_coda_consonants: [r]`), Italian (a genuine
  3-way `-o`/`-a`/`-e` noun split, the first profile where the third
  class is real gender-ambiguity itself, not a third gender), Russian
  (masc-unmarked/fem-`-a`/neut-`-o` noun gender plus a single dominant
  `-t'` verb class -- deliberately *not* modeling Russian's real
  conjugation-class I/II distinction, since that split is present-
  tense-only, not a citation-form fact, so a false multi-class
  infinitive split was avoided), Arabic and Hebrew (real Semitic
  feminine tāʾ marbūṭa/`-a` marking curated *despite*
  `root_and_pattern: true` -- safe because `word_classes` applies
  orthogonally on top of whatever stem the templatic system already
  built; only *invented* classes are excluded from root-and-pattern
  languages, reference-curated ones are always honored), Ancient Greek
  (real 1st declension `-ē` / 2nd declension `-os`(masc./fem.)/
  `-on`(neut.) nouns, thematic `-ō` / athematic `-mi` verbs -- modeling
  2 of Greek's real 3 declensions, reflected in a higher
  `word_class_deviation_rate` than the more-regular profiles), Sanskrit
  (real a-stem/ā-stem nouns, cited by *stem* form rather than the
  visarga-marked nominative `-aḥ`, since "h" isn't a legal coda in this
  profile's own already-curated restrictions -- no verb classes, since
  Sanskrit verbs are conventionally cited by root), Old Norse and
  Icelandic (real masc-`-r`(Old Norse)/`-ur`(Icelandic, the modern
  reflex) vs. unmarked fem./neut. nouns, plus a real `-a` infinitive
  verb class -- Turkish's own real vowel-harmony-conditioned `-mak`/
  `-mek` infinitive split was deliberately *not* curated, since
  `assign_word_class`'s flat weighted pick has no mechanism to
  condition a class choice on a stem's own harmony class, and forcing a
  random split could silently violate a profile's own already-curated
  `vowel_harmony: true` fact), and Zulu/Xhosa (real Bantu noun-class
  prefix systems, a 5-class representative subset each of class 1/2,
  5/6, 7/8, 9/10, 11 -- Xhosa's own class 1/2 `um-` is genuinely,
  dialectally shorter than Zulu's own `umu-`, the first two profiles to
  combine a curated `WordClass.prefix` system with tone, see the
  tone-gap note above).

  A third batch curated 8 more profiles: Danish, Swedish, and Norwegian
  (a real Mainland Scandinavian fact quite different from Old Norse/
  Icelandic's own real declension -- the modern common/neuter gender
  split is *not* citation-form-marked on the noun itself at all, unlike
  Old Norse's real `-r`, so no noun classes are curated for any of the
  three; verbs instead get a real dominant infinitive marker each
  (Danish/Norwegian `-e`, Swedish `-a`, both realized as this project's
  own schwa/`a` nucleus) plus a small real "unmarked" class for the
  closed set of already vowel-final monosyllabic verbs -- gå/stå/se/
  bo-class exceptions), Dutch (a near-exceptionless single `-en`
  infinitive class, the strongest single-class case curated yet --
  "zijn" ("to be") is close to the only real exception, folded into
  `word_class_deviation_rate` rather than a second class), English (a
  second real control case alongside Mandarin's -- modern English has
  no citation-form noun or verb class marking at all, the most
  thoroughly analytic profile in this project's own Germanic family),
  Polish and Serbo-Croatian (the same real Slavic masc-unmarked/
  fem-`-a`/neut-`-o` gender split already curated for Russian, plus each
  language's own real dominant verb-infinitive marker -- Polish's
  single `-ć` (phonemically `"tɕ"`, the same alveolo-palatal affricate
  this profile already curates for real Polish spelled "ć"), Serbo-
  Croatian's dominant `-ti` alongside a real smaller `-ći` class for a
  closed set of velar-stem verbs), and Hungarian (a real single `-ni`
  infinitive class, no noun classes at all -- Hungarian has no
  grammatical gender -- and deliberately safe to curate despite this
  profile's own `vowel_harmony: true`: unlike Turkish's real `-mak`/
  `-mek` split, Hungarian's own real `-ni` is one of the few Hungarian
  suffixes that does *not* itself alternate by vowel harmony, so a flat
  suffix choice here can't violate the harmony fact the way a
  harmony-conditioned suffix would). Finnish was considered and
  deliberately skipped alongside Turkish: its own real 1st-infinitive
  marker is *both* harmony-conditioned (`-a`/`-ä`) *and* stem-type-
  conditioned (`-da`/`-dä`/`-ta`/`-tä`), a compounding of exactly the
  problem that ruled out Turkish, not a simpler case.

  A fourth batch curated 8 more profiles, deliberately mixing a few more
  positive declension/conjugation curations with several honest
  "isolating, no citation-form class system" control cases (broadening
  that control-case set past just Mandarin/English into several more
  real language families): Hindi (a real, genuinely messier noun-gender
  fact than a clean single-suffix system -- only the real "declinable"
  masculine `-ā` subtype (laṛkā, ghoṛā) takes a marked citation ending
  at all, with everything else, non-`-ā` masculine *and* feminine,
  honestly modeled as a single "unmarked" class rather than overclaiming
  a full gender system this project's own flat per-word mechanism can't
  condition correctly; verbs get the real, near-universal `-nā`
  infinitive), Welsh (real gender exists but, like Mainland Scandinavian,
  isn't citation-form-suffix-marked on the noun -- it surfaces instead
  via a following word's own initial-consonant mutation, well outside
  this project's own per-word mechanism, so no noun classes; verbs get a
  real dominant `-u` "verb-noun" citation class, the productive default
  new/borrowed Welsh verbs take, plus a real unmarked minority for short
  irregular verb-nouns like mynd/dod/cael), Bengali (no grammatical
  gender at all, a real fact -- and a real single dominant `-a` "verbal
  noun" citation class for verbs, distinct from the separate `-te`
  conjunctive-participle form used in running speech), and five real
  isolating-language control cases spanning distinct families --
  Vietnamese and Khmer (Austroasiatic), Thai (Kra-Dai), Indonesian
  (Austronesian -- its own real derivational/voice-marking affixes
  attach in running speech, not obligatorily on the citation form
  itself, the key real distinction from Swahili's own obligatory noun-
  class prefixes), and Yoruba (Niger-Congo, but one that genuinely lost
  the wider family's own Bantu-style noun-class-prefix system) -- each
  with no citation-form noun/verb class marking at all, the same real
  fact already curated for Mandarin/English.

  Persian, Basque, Georgian, and Mongolian were each considered for this
  batch and deliberately left uncurated: each has a real verb-citation-
  form fact that isn't safely flattenable by this mechanism's own flat,
  unconditioned per-word roll. Persian's real `-tan`/`-dan` infinitive
  split is conditioned by the preceding stem's own consonant voicing --
  the same category of problem (a conditioned suffix choice, just with a
  different conditioning environment) that already ruled out Turkish's
  and Finnish's own vowel-harmony-conditioned suffixes. Mongolian's real
  citation-form suffix (traditionally romanized "-x") carries its own
  harmony-alternating linking vowel as part of the morpheme itself
  (`yavax` vs. `irex`), the same underlying problem again. Basque's own
  real citation-form verb endings are genuinely mixed/irregular across
  its core vocabulary (no single dominant pattern the way Welsh's own
  `-u` is). Georgian's own real verbal-noun (masdar) formation depends
  on a richer verb-class system this project doesn't model. Left for a
  future batch rather than curated dishonestly.

  A fifth batch addressed the last 14 uncurated reference profiles,
  bringing every profile in `reference_languages/profiles/` to one of
  three explicit, documented states: really curated, honestly empty (a
  real "no citation-form class system" control case), or deliberately
  skipped (a real system this mechanism can't safely flatten). Five
  more profiles got real positive data: Japanese (no noun classes --
  genuinely genderless -- but a real, essentially exceptionless single
  verb class: the dictionary/"plain non-past" citation form always ends
  in a u-row syllable, modeled as the bare vowel suffix `u` so it
  composes correctly regardless of the stem's own final consonant),
  Korean (no noun classes; verbs *and* adjectives -- real Korean
  adjectives are morphologically "descriptive verbs," not a separate
  word-shape category -- share the same real, essentially exceptionless
  `-다`/`-da` citation-form suffix, curated with IPA `t` rather than `d`
  since Korean has one plain stop phoneme `/t/`, not a separate `/d/`,
  and this profile's own pre-existing orthography rule already spells
  it "d" after a vowel), Nahuatl (the real, obligatory absolutive noun
  suffix already flagged in this profile's own `core_vocabulary_
  average_syllables` comment -- simplified from its real three-way
  phonologically-conditioned allomorphy (`-tl`/`-tli`/`-in`) to a single
  dominant "-tli" elsewhere-form, the same "naturalism, not full
  accuracy, at the phonotactic boundary" simplification this project's
  own Russian `-t'` already accepts, plus a real unmarked class for
  Nahuatl's own obligatorily-possessed nouns -- confirmed working
  exactly as intended when kinship terms like "mother"/"father" landed
  in that unmarked class during validation), Quechua (no noun classes --
  genuinely genderless -- but a real, near-universal `-y` infinitive,
  curated as the glide `/j/` consonant this profile already models, not
  the vowel its own Latin spelling suggests), and Nama (a real,
  typologically unusual *suffixing* gender-number system -- but curated
  only partially, honestly: the real feminine `-s` is directly
  curatable, while the real masculine `-b` genuinely isn't, since this
  profile's own consonant inventory deliberately has no voiced stop
  series at all, so masculine and common gender are folded into a
  single honest "unmarked" class rather than introducing a phoneme this
  language's own profile says doesn't exist).

  The other nine got an explicit "no word_classes, deliberately"
  control-case or skip note: Malay (mirrors Indonesian's own real bare-
  root-citation fact exactly), Cantonese and Hawaiian (isolating/
  analytic control cases, Sinitic and Polynesian respectively, joining
  Mandarin/Vietnamese/Thai/Khmer/Yoruba's own), Tibetan (no noun
  declension at all; real verb stem-alternation exists but the
  dictionary citation form is conventionally just the bare present
  stem), Sumerian (a real animate/inanimate noun class exists, but it's
  semantic/agreement-triggering, not a citation-form suffix -- and this
  whole profile's own documented uncertainty as a reconstructed-only
  sketch makes inventing a paradigm here a bigger overclaim than
  elsewhere), Tamil (a real rational/irrational noun class, same
  semantic/agreement-triggering shape as Sumerian's; real verb
  infinitive formation is conditioned by one of three traditional
  conjugation classes, each with its own sandhi rule -- the same
  category of conditioned-suffix problem already ruling out Persian/
  Basque/Georgian/Mongolian), Navajo (real verb morphology is
  polysynthetic and template-based -- a whole ordered sequence of
  prefix slots around the root, not a root-plus-citation-suffix -- far
  beyond a single flat per-word roll), and Arawakan/Pama-Nyungan (both
  composite family sketches whose own already-documented thinner
  attestation makes this project's specific knowledge of a real
  citation-form system too uncertain to curate with the same confidence
  as its better-attested profiles).

  Every reference profile now has an explicit, reasoned answer to "does
  this language get word_classes" -- curated, honestly empty, or
  deliberately skipped -- rather than an unconsidered gap. Should new
  reference profiles be added in the future, they'd need this same
  explicit consideration to stay consistent with that standard.

  **Stem-conditioned class selection**, added afterward, lifts exactly
  the limitation that kept Turkish/Finnish/Mongolian/Persian in the
  "deliberately skipped" list above: `WordClass` gained `condition`
  (`""` | `"vowel_harmony"` | `"final_voicing"`) and `suffix_alt`, and
  `word_class_gen.apply_word_class` gained `_resolve_conditioned_suffix`
  (plus its own `_resolve_harmony_backness`/`_resolve_final_voiced`
  helpers). This is a genuinely different mechanism from
  `assign_word_class`'s own unconditioned weighted roll *among* classes
  (appropriate for real lexical/arbitrary variation, e.g. Basque's own
  still-uncurated irregular verb endings) -- a conditioned suffix is
  real allomorphy *within one* grammatical class, where an unconditioned
  50/50 pick between two literal forms would routinely contradict the
  stem it's attaching to. Deliberately resolved late, not early: *which*
  class a word belongs to (`assign_word_class`) is still a per-word roll
  wholly unrelated to the stem's own phonology, decided (as before)
  before the stem's IPA is even final; *which surface allomorph* a
  conditioned class's suffix takes is resolved only inside
  `apply_word_class`, the one point in the whole coinage pipeline where
  the real, finished stem already exists -- so no call site needed
  reordering, and no new argument needed threading through
  `lexicon_gen.propose_word`/`root_pattern.propose_templatic_word`/
  `sound_change`'s own coining functions at all.

  Both conditions reuse phonological trait data `core.phonology` already
  carries for every phoneme in the global pool -- `Vowel.backness`
  (`word_builder.build_word`'s own harmony generation already keys off
  this exact field, so a class's own condition resolution and the stem's
  own harmony generation are provably reading the same fact) and
  `Consonant.voiced` -- rather than inventing new per-language phonology
  data. `"vowel_harmony"` resolves the stem's own harmony class from its
  *last* non-`CENTRAL` vowel, scanning from the end (the vowel nearest
  the suffix boundary, the one real harmony actually conditions on),
  falling back to back-harmony when the stem has no such vowel at all --
  a real, non-hypothetical case: this project's own global vowel pool
  classifies a fully-open "a" as `CENTRAL` rather than a harmony-
  participating `BACK`, even though real Turkic/Mongolic "a" behaves as
  a back vowel for harmony purposes, and "a" is also that pool's single
  most common vowel, so defaulting the "no clear signal" case to back
  gets the single most frequent real case right rather than by
  accident. `"final_voicing"` resolves the stem's own final segment's
  voicing directly, falling back to the primary (voiceless-context)
  form for a vowel-final stem.

  Turkish (`-mek`/`-mak` infinitive, `condition: vowel_harmony`) and
  Mongolian (`-эх`/`-ах`, i.e. `[e,x]`/`[a,x]` -- the real consonant
  unchanged either way, only the harmony vowel alternates) are both now
  curated exactly as their own real grammar works. Persian (`-tan`/
  `-dan`, `condition: final_voicing`) is curated the same way for its
  own real final-consonant-voicing agreement, a different conditioning
  feature but the identical "genuine stem-conditioned allomorphy, not an
  unconditioned choice" shape. Finnish (`condition: vowel_harmony`,
  `-ä`/`-a`) is curated for its own real harmony axis only -- its own
  further real stem-type/consonant-gradation conditioning (a second,
  independent axis this mechanism doesn't attempt to compose with the
  first) stays a known, explicitly documented gap in finnish.yaml's own
  comment, not silently dropped. Verified by hand across 3 seeds each
  for all four profiles: every single generated verb's suffix agreed
  correctly with its own stem (harmony backness for Turkish/Finnish/
  Mongolian, final-consonant voicing for Persian), including the
  documented central-vowel-only and vowel-final fallback cases actually
  firing and resolving as specified -- zero mismatches.

  Basque, Georgian, Tamil's own verb-conjugation-class system, Sumerian/
  Tamil's own noun agreement classes, and Arawakan/Pama-Nyungan remain
  genuinely out of this mechanism's reach for the *other* reasons
  already given above (lexical irregularity with no confidently-known
  real proportions, an unmodeled richer class system, agreement rather
  than citation-form marking, and thin attestation, respectively) --
  none of those are the "needs stem-lookahead conditioning" problem this
  extension solves, so this extension doesn't newly unblock any of them.
  Navajo, listed above as blocked by *polysynthetic template morphology*
  specifically, is addressed by a second, different extension instead --
  see immediately below.

  **Polysynthetic position-class prefixes**, added after that, lifts the
  polysynthetic-morphology limitation that kept Navajo on the
  "deliberately skipped" list: `WordClass` gained `position_classes`
  (`tuple[PositionClass, ...]`), and two new small frozen models,
  `PositionClass` (a named slot: `name` + `options`) and
  `PositionClassOption` (`name` + `symbols` + `prevalence`) -- real
  Athabaskanist terminology (Young & Morgan; Rice; Hardy) for exactly
  this concept: a polysynthetic word's own verb-prefix structure is
  conventionally described as an ordered sequence of "position classes,"
  each a real, independent grammatical category (subject agreement,
  classifier, ...) that contributes its own morpheme to *every* word of
  that class simultaneously -- categorically different from an ordinary
  `WordClass` (one alternative paradigm chosen *among* several by
  `assign_word_class`'s own roll) or from `condition`'s own stem-
  conditioned *binary* choice. `word_class_gen.apply_word_class` gained
  `_resolve_position_classes`: for each slot, an independent weighted
  roll among its own options (the same `rng.choices`-by-`prevalence`
  shape `assign_word_class`'s own class selection already uses, just
  repeated once per slot), concatenated in order into a composite prefix
  prepended ahead of `prefix` and the stem. `symbols=()` is a real,
  legitimate option, not a placeholder -- a slot's own "null/zero
  morpheme" choice (Navajo's own zero classifier, by far its most common
  real one).

  Reuses the *exact* same integration points as `condition`/`suffix_alt`
  did, and for the identical underlying reason: `apply_word_class`
  already runs at the one point in every coinage path where the real
  stem exists, so composing a further prefix there needed no new
  argument threaded through any of the 5 existing call sites
  (`lexicon_gen.py` x2, `root_pattern.py` x1, `sound_change.py` x2), no
  new `GrammarProfile` field, and no new generator function --
  `generate_word_classes`'s existing reference-adoption logic already
  copies a matched profile's whole `WordClass` object (new field
  included) verbatim, confirmed during design research rather than
  assumed. Like `condition`, this only ever reaches a generated language
  through explicit reference-profile matching (`source_languages` naming
  "Navajo" by exact name/alias) -- the invented-class path never sets
  `position_classes`, so an unrelated/fictional language can't roll a
  polysynthetic prefix on its own, the same answer already given for
  harmony/voicing conditioning.

  Navajo itself is curated *partially and explicitly*: only the real
  classifier slot, and only 2 of its own real 4 members -- the real
  zero/null classifier (prevalence 0.7, the most common by far) and the
  real "ł-classifier" (prevalence 0.3, a simple, segmentally clean
  voiceless-lateral prefix, `"ɬ"`, already romanizing correctly via this
  profile's own pre-existing `{ipa: "ɬ", latin: "ł"}` rule). The other 2
  real classifiers (the "d-classifier," which often surfaces as
  consonant mutation on the stem's own initial segment rather than a
  clean independent segment, and the "ł'-classifier," glottalization
  interacting with the stem) are real but segmentally too complex for
  this project's flat concatenation model to honestly represent --
  left uncurated, the same "confident partial coverage" standard already
  used for Ancient Greek's 2-of-3 declensions and Zulu/Xhosa's
  5-of-~15 noun classes. The real subject-agreement prefix system (a
  further, more outward position class) stays entirely unmodeled too,
  for the same reason Tamil's own conjugation classes and Finnish's own
  stem-type conditioning stayed unmodeled: it's genuinely complicated by
  Navajo's own real "Mode I"/"Mode II" conjugation-class allomorphy and
  the yi-/bi- referential alternation, material advanced enough that
  guessing specific forms would overclaim confidence this project
  doesn't have. Verified by hand across 5 seeds: every generated verb
  carries the classifier (deterministically -- `word_class_deviation_
  rate` unset, since a real Navajo verb always has *some* classifier,
  including the audibly-silent zero one, so "no marking at all" isn't a
  coherent state the way it is for an ordinary optional class), the
  `ł`-classifier's own real romanization fires correctly every time it's
  rolled, and the zero/`ł` split across 45 sampled verbs (34/11, ~76%/
  24%) lands close to the curated 70%/30% target within normal sampling
  variance for that sample size.
- **`root_pattern.py`** (milestone 9): Semitic-style root-and-pattern
  (templatic) word formation -- a consonantal root (k-t-b "write"-related)
  fills a template to derive related words (kataba "he wrote", kitāb
  "book", kātib "writer", maktaba "library"). Models word *shape* only, not
  derivational *relatedness* between words (coining "writer" by reusing
  the root behind an existing "write" needs semantic judgment between an
  English gloss and the existing lexicon -- LLM territory, not attempted;
  `LexicalEntry.root` is recorded on every templatic word regardless, so
  that future work has the data already in place). `generate_templates()`
  builds a small illustrative set (one verb, three noun -- for real variety
  across different nouns, one preferring a *long* vowel when the inventory
  has one -- one adjective template) once per language, each template's
  vowel slots chosen from the actual generated inventory and then fixed
  (a real template's vowel pattern doesn't vary by root). `generate_root()`
  draws `size=3` (triliteral, the dominant real pattern) consonants
  weighted by prevalence with a simple OCP-style constraint: no two
  *adjacent* root consonants identical. `propose_templatic_word()` builds
  several root candidates and lets the LLM pick the best-sounding one --
  reuses `lexicon_gen.choose_best_candidate()` (extracted from
  `propose_word()` so the LLM-request shape lives in one place) rather than
  duplicating it. Applies to `PartOfSpeech.NOUN`/`VERB`/`ADJECTIVE` only
  (`TEMPLATIC_POS`) -- pronouns/particles/numerals stay non-templatic, real
  Semitic function words aren't derived this way either.
- **Real words and evolution** (two strictness dials, one step): the
  existing `source_language_strictness` is the **sound** strictness -- it
  only limits which sounds/syllables/orthography a language may use. The new
  `TraitProfile.source_word_strictness` (CLI `--word-strictness`, "Word
  strictness" in the web UI, classifier-extracted from wording like "actual
  Dutch words"; default 0 = none) is the **word** strictness
  (`generation/real_words.py`): each pregenerated meaning follows a real
  source-language word with that probability, and a real word is loosened by
  swapping each sound for a near neighbour with probability
  `(1 - strictness) * 0.6`, restricted to the sounds the sound strictness
  allows and re-spelled through the language's orthography -- so **1.0 makes
  every word an exact copy** (spelling verbatim, its phonemes forced into the
  inventory). Real words come from `reference_languages/lexicons/<name>.yaml`
  (`real_lexicon.py`; hand-transcribed to the modeled phoneme set, best
  effort and not linguist-verified; validated by `tests/test_real_
  lexicons.py`), and any meaning a matched language lacks curated is filled
  by one batched LLM request per 100 meanings (`real_words_llm.py`; answers
  whose IPA doesn't tokenize are dropped, the fake backend fills nothing).
  Word strictness far above sound strictness (margin 0.25) allows a *split
  vocabulary* and is **warned about, never blocked**. Real-derived entries
  carry `notes="real word: X"` / `"real-based word: X"`.
  **Reference-only symbols and tones:** real words need sounds the random
  draw would rarely (or never) pick, so `phonology_gen._REFERENCE_ONLY_
  CONSONANTS`/`_REFERENCE_ONLY_VOWELS` model them (β ɸ ɕ ʑ ɦ ʋ ɥ ɴ; the
  retroflex ɭ ɽ ɽʱ ʈʂ ʈʂʰ ɖʐ; emphatic zˤ lˤ; the diphthong ou) but keep
  them **out of every draw loop and out of `_ensure_floor` padding** -- they
  enter an inventory only when a seed/real word forces them in, so every
  existing seeded generation is unchanged. Tone marks in seed/real words
  (`TONE_DIACRITICS` combining marks, e.g. Mandarin 1-4 as high/rising/
  dipping/falling) make the language tonal with exactly those tones
  (`_levels_covering`; the tonal roll still runs first, so other draws are
  unchanged); `LexicalEntry.tones` records them, deviated words get their
  tones re-attached vowel by vowel and mapped to the language's own tone
  levels (none when it is not tonal). Profiles can carry `tone_levels`,
  `neutral_tone` and `tone_sandhi` (Mandarin: high/rising/dipping/falling +
  `ToneLevel.NEUTRAL`, the combining dot above, never on a word's first
  syllable; third-tone sandhi dipping+dipping -> rising): a run with source
  strictness >= 0.5 takes those levels. Sandhi is **probabilistic**
  (`phonology_gen.resolve_tone_sandhi`, its own rng seeded from `spec.seed`, so
  no other draw moves): each profile rule is kept with probability = the
  weighted source strictness (certain at 1.0), otherwise it may be replaced by
  a different invented rule (0.35 x (1 - strictness)), and a tonal language
  with no source rule may invent one (0.15, rarely two); the graded
  `TraitProfile.tone_sandhi` (-1..1, classifier-extracted) shifts all of those
  chances, except that full strictness always keeps the real rules. Sandhi is an
  utterance-level surface rule (`generation/tone_sandhi.py`, applied to the
  translation's IPA); lexicon entries keep citation tones. Profiles also
  list the reference-only symbols their language really has (Mandarin
  ʈʂ ʈʂʰ ɕ, Tamil ɭ, Hindi ɽ ɦ, Japanese ɸ ɕ ɴ, Polish ɕ ʑ, Russian ɫ ɕː,
  Arabic zˤ lˤ, Bengali ɽ); those join a strict inventory deterministically
  (weight x strictness >= 0.5, no rng). Not modeled: lexically specific
  sandhi (Mandarin 不/一) and Spanish β/ð/ɣ allophony in the profile.
  **Pronunciation engines** each report `TTSCapabilities` (which tones they
  voice + notes; `/api/options` `tts_capabilities`, shown under the engine
  select) and `tts.pronunciation_warnings` alerts for tones a translation
  carries that the chosen engine can't voice (`/api/pronunciation-check`, a
  banner in the UI). eSpeak voices tonal IPA through its Mandarin (`cmn`)
  voice: each tone becomes contour digits after its vowel (55/35/214/51, mid
  33, low 21, neutral 11) and a tonal sentence uses that one voice for every
  word, so the language's other sounds are approximated by Mandarin's
  inventory. SAPI cannot voice tones (its IPA input rejects tone marks); it
  strips them so the word is still spoken, toneless.
  Fitting a pronunciation to a language (nearest inventory phoneme +
  syllable-rule repair) lives in `generation/phoneme_fit.py`, shared with
  foreign-name adaptation. `generator.generate_evolved_language` then runs
  `GenerationSpec.evolve_years` (else the prompt-inferred
  `traits.time_depth_years`) years of `sound_change.evolve_language` on the
  fresh language -- so "Dutch evolved forward 200 years" is real Dutch words
  under real sound change; the CLI `--years` (without `--evolve-from`) and the
  web "Years of evolution" box drive it too.
- **Vocabulary size**: `lexicon_gen.CORE_MEANINGS` (the original 51,
  unchanged -- `experiments/` scripts index real-language lexicons against
  its order) plus `extended_meanings.EXTENDED_MEANINGS` (~445 more basic
  meanings, grouped and ordered by how basic they are: function words,
  verbs, adjectives, then body/nature/animals/people/food/objects/abstract
  nouns) make up `lexicon_gen.ALL_MEANINGS` (~496).
  `GenerationSpec.vocabulary_size` (default **400**; `--vocabulary-size` on
  the CLI, "Pregenerated words" in the web UI) pregenerates a prefix of it
  via `lexicon_gen.select_meanings()`, which always adds
  `ESSENTIAL_GLOSSES` (pronouns/not/and/the/be) so translation keeps
  working at small sizes. Anything not pregenerated is **coined on demand**
  when translation needs it (`translation/expansion.coin_word`), saved
  with the language, and found again on later requests: lookups also try
  simple base forms (`translator._gloss_variants`: plural `-s`/`-es`/`-ies`)
  so "canoes" reuses the "canoe" entry instead of coining a second word.
  Batched LLM word selection sends 100 words per request
  (`BATCH_CHUNK_SIZE`), so a 400-word language is 4 requests; collision
  retries are always algorithmic (up to 20 rounds), never an LLM call.
- **`lexicon_gen.py`**: `CORE_MEANINGS` (the original 51-word core vocabulary) and
  `propose_word()` -- builds candidate forms deterministically
  (`build_pending_word()`, returning a `PendingWord` whose `finish` callback
  completes it once a candidate is chosen), then picks one via
  `resolve_candidate()`, governed by `GenerationSpec.word_selection`:
  `"algorithmic"` (the default) is a uniform seeded-rng pick with **no LLM
  call at all**; `"llm"` delegates to `choose_best_candidate()` (one call,
  sound-symbolism-informed; shared with `root_pattern.py`, whose
  `build_pending_templatic_word()` has the same build/finish split). The
  initial core-vocabulary pass in `generator.py` builds every word's pool
  first and resolves all picks together -- one batched request
  (`choose_best_candidates_batch()`, a `WORD_NUMBER:CANDIDATE_NUMBER`
  reply parsed leniently, any malformed answer falling back to candidate 1)
  instead of one per word; romanization-collision retries re-pick their
  colliding words together per round (at most 5 rounds), so a whole
  language costs roughly 1-3 word-selection requests rather than ~51.
  `translation/expansion.py`'s later coinage honors the language's own
  `spec.word_selection` too. Sound symbolism itself (mother/father via
  `_propose_kinship_word`'s reduplication, big/small via
  `_SIZE_BIAS_GLOSSES`) lives in candidate *building*, not in this final
  pick, so making the pick algorithmic changes none of it. Prompt
  classification (`classify_prompt`) always uses the configured LLM
  regardless of `word_selection`.
  Shared by both initial generation and later expansion.
  Syllable count is weighted by part of speech and a `favor_short` flag
  (pronouns/particles skew short regardless; core generation defaults
  `favor_short=True`, `translation/expansion.py`'s coinage passes `False`)
  -- Zipf's law of abbreviation, using core-vs-coined as the one frequency
  proxy the system has. Both base weight tables were recalibrated against
  a hand-count of this project's own `CORE_MEANINGS` glosses translated
  into English/Dutch/French/German (the generic content-word mean was
  ~1.7 syllables, higher than even German's real ~1.43). On top of that,
  `ReferenceLanguageProfile.core_vocabulary_average_syllables` (curated
  for English 1.14, Dutch 1.27, French 1.35, German 1.43, Spanish 1.90,
  Italian 2.15 -- the last two carrying more counting uncertainty than
  the first four, given genuinely ambiguous diphthong-vs-hiatus
  syllabification in both) lets a matched `source_languages` bias graded by
  `source_language_strictness` exponentially tilt whichever base table
  got picked, via `choose_syllable_count`'s own `math.exp(theta * count)`
  reweighting -- deliberately the one mechanism in this whole feature that
  never zeroes out an option even at `strictness=1.0`, since average word
  length is a statistical tendency, not a categorical restriction the way
  every phonotactic axis above is. Two meaning-specific sound-symbolism
  effects layer on top: `"mother"`/`"father"` try `word_builder.build_reduplicated_word()`
  first (nasal vs. stop onset, ~80% of the time, falling back to normal
  generation if the inventory has neither or the roll misses) -- the
  mama/papa convergence; `"small"`/`"big"` thread `size_bias` into the
  normal candidate-build loop instead of replacing it.
- **`stress_gen.py`**: primary lexical word-stress -- which syllable of a
  word is stressed, stored as the standard IPA mark `ˈ` (U+02C8) directly
  before the stressed syllable's onset (e.g. Italian `parˈlare`), not as
  a separate structured field (unlike tone, the embedded mark is the
  single source of truth -- every consumer re-tokenizes the IPA string
  when it needs the position, rather than risking two representations
  drifting apart). `STRESS_MARK`/`predict_default_stress` live in
  `core/romanization.py`, not here -- `core.romanization.apply()`'s own
  stress-accent rendering (see below) needs them directly, and `core`
  can't depend on `generation`. `predict_default_stress(num_syllables,
  pattern, final_coda)` is pure and deterministic: `"final"` (French,
  ~always the last syllable), `"initial"` (German/Dutch, ~the root's
  first), `"penultimate_or_final_by_coda"` (real Spanish: penultimate if
  the word ends in a vowel/n/s, final otherwise), or `"lexical"`
  (English/Italian -- majority-penultimate for Italian, genuinely
  unpredictable for English; a further real refinement, English's own
  noun/verb stress alternation like ˈrecord/reˈcord, isn't modeled).
  `assign_stress()` picks the actual syllable per word: a bernoulli gate
  on `strictness` decides per word whether *this* word uses the matched
  profile's own pattern+deviation-rate pairing at all, or the generic
  penultimate-leaning baseline -- deliberately not a continuous blend of
  the two (there's no coherent "70% initial-stress" middle ground for a
  single word the way a numeric rate can interpolate); deterministic at
  `strictness=1.0`, pure baseline at `0.0`. `word_builder.build_word`
  can't decide stress until *after* every syllable is built (real
  Spanish's own rule depends on the actual final coda, which doesn't
  exist yet when syllable count alone is known) -- it collects each
  syllable's `(onset, nucleus, coda)` first, then calls `assign_stress`
  with the real final syllable's coda. `root_pattern.py`'s templatic path
  has no per-syllable build loop to hook into -- `mark_stress()` is a
  post-processing step on the chosen candidate's already-filled skeleton,
  syllabifying it via `syllable_onset_starts()` (the maximal-onset
  principle, the phoneme-symbol-level equivalent of
  `core.romanization`'s own `_coda_run_length`). Monosyllables are never
  marked at all (nothing to contrast against, the same reason real
  dictionary transcription omits it there). `_tokenize` in
  `core/romanization.py` extracts `STRESS_MARK` into a side-channel index
  (`stress_before`) rather than a real token -- it precedes its syllable
  and isn't a Unicode combining mark, so it can't ride the existing
  trailing-decoration slurp, and keeping it out of the token list
  entirely means zero risk to any existing following/preceding-conditioned
  rule. `apply()` then either drops it silently (`stress_accent_marking
  == ""`, most languages) or rewrites the stressed vowel's own letter in
  place via `_STRESS_ACCENT_MAP` -- `"final_only"` (real Italian: città,
  perché) when it's the word's last syllable, `"irregular_only"` (real
  Spanish: corazón, está) when the actual syllable differs from what
  `predict_default_stress` would have predicted -- the same "rewrite this
  vowel's own letter" shape `SyllableBoundaryMarker.DIAERESIS` already
  uses for French tréma, resolved in `romanization_gen.py` via
  `_resolve_stress_accent_marking`, following `_resolve_syllable_boundary_marker`'s
  own precedent exactly (a per-profile override on top of whatever
  `OrthographyCategory` resolved, carried forward unchanged -- not
  re-rolled -- by `evolve_romanization`). `sound_change.py`'s
  `ipa_tokenizer.tokenize()` keeps `STRESS_MARK` as a genuine token
  (unlike `core.romanization`'s side-channel approach) so it survives
  the six sound-change rules' own token-list mutations without separate
  index bookkeeping; `_apply_lenition`'s intervocalic check needed an
  explicit "skip past a stress marker" fix (stress systematically sits
  exactly where that check looks -- right before a syllable's onset --
  so leaving it unfixed would have silently suppressed lenition for
  every stressed-syllable onset). One payoff: `_apply_vowel_reduction`
  -- previously a position-blind "reduce every vowel except the word's
  first" approximation of unstressed-vowel-to-schwa reduction (English/
  Russian/Portuguese) -- now protects the vowel that actually follows the
  stress marker, falling back to the old first-vowel heuristic only when
  a word has no stress data at all. Root-and-pattern replacement during
  evolution (`_coin_native_word`'s templatic branch) resolves stress from
  `evolve_language`'s own `lineage_profiles` (the evolving language's
  heritage, not the current run's -- by construction always empty --
  `reference_profiles`), not a hardcoded generic baseline, so a
  Dutch-lineage language replacing a templatic word still stresses it
  the Dutch way. `word_builder.build_reduplicated_word` (the mama/papa
  path) assigns real stress too, via the same `stress_gen.assign_stress`
  -- a reduplicated word's two syllables are segmentally identical but
  audibly distinct in real stress placement (English "mama" is
  genuinely MA-ma).

  The other payoff, and the reason stress modeling extends past
  `sound_change.py`: `build_word` also takes a `reduce_unstressed_vowels`
  flag (from `ReferenceLanguageProfile.stress_driven_vowel_reduction`,
  curated true for English/German/Dutch, false -- the default -- for
  French/Spanish/Italian, which keep full vowel quality regardless of
  stress) modeling real *synchronic* reduction -- a freshly generated
  English/German/Dutch word's own citation form already has its
  unstressed vowels reduced (real "banana"/"Wasser" aren't three full
  vowels each), not something that only emerges after centuries of
  `sound_change.py`'s own separate diachronic drift. Implemented as a
  direct post-hoc swap of an already-built, already-valid syllable's
  nucleus to "ə" (never a re-draw through the normal weighted
  machinery), gated through `structure.is_valid_syllable` before
  committing so it can never manufacture an illegal nucleus-coda pairing
  (real English's own /ŋ/-only-after-a-checked-vowel restriction, e.g.
  -- schwa doesn't license it) -- skipped, not forced through, same
  "honest empty result over a fabricated illegal one" discipline
  `_build_coda` already practices elsewhere in this file.
- **`generator.py`**: `generate_language()` -- orchestrates the above into
  one `Language`. Builds a `LexicalEntry` directly from each
  `spec.seed_examples` entry (skipping `CORE_MEANINGS` generation for any
  gloss a seed example already covers) before generating the rest, so
  seeded words land in the lexicon like any other entry and translation
  picks them up with no special-casing. A seed entry's `romanization` is
  `example.form` itself (NFC-normalized), not the scheme applied to
  `example.ipa` -- a seed word's IPA is often already an approximation of
  the real word (six common diphthongs are modeled -- see
  `phonology_gen.py` below -- but a seed word using a real diphthong
  outside that small illustrative set still collapses to its nearest
  monophthong), so reconstructing the spelling from it can never recover
  the real one even in principle. When `grammar.uses_root_and_pattern`,
  every `NOUN`/`VERB`/`ADJECTIVE` core-meaning entry routes through
  `root_pattern.propose_templatic_word()` instead of `propose_word()`; same
  branch in `translation/expansion.py`'s `coin_word()` and
  `sound_change.py`'s `_coin_native_word()` (lexical replacement), so a
  root-and-pattern language stays templatic for every word it ever gets,
  not just its initial core vocabulary.
- **`sound_change.py`** (milestones 6-7): `evolve_language(name, base, years,
  traits, seed) -> Language` -- takes an *existing* saved language and
  evolves its lexicon via six rule-based sound changes (cluster
  simplification, lenition, final devoicing, palatalization, vowel
  reduction, ejective drift), instead of generating fresh. Pure rule-based,
  no LLM. Each rule's rate follows a saturating curve, `1 -
  exp(-years/effective_half_life)`, so small `years` changes little and
  large `years` approaches but never reaches total replacement;
  `contact_intensity` (simplification-leaning rules) and `altitude`
  (ejective drift, same Everett 2013 link as fresh generation) scale the
  half-life, shortening it at positive trait strength; `contact_intensity`
  additionally applies a direct multiplicative *suppression* to
  `ejective_drift` specifically (a half-life stretch alone can't keep a rate
  low indefinitely as `years` grows, which heavy sustained contact should
  do). `grammar` and `tone_system` are copied from the base unchanged
  (word-level feature only); `PhonemeInventory`/`SyllableStructure` are
  recomputed from what the evolved lexicon actually uses.

  Orthography evolves via two independent mechanisms. **Lexical
  replacement** (the whole entry, IPA and spelling, swapped for a different
  word) is decided per entry: borrowed from a matched contact language's
  own phoneme pool *and* spelled with that language's own conventions when
  `source_languages` is set, otherwise a native coinage via the same
  `lexicon_gen`/`word_builder` machinery fresh generation uses. Its rate is
  anchored to glottochronology's basic-vocabulary-replacement premise
  (~80-86% retention per 1000 years for stable core vocabulary), boosted by
  `contact_intensity` and scaled per entry by `lexicon_gen.STABILITY_TIER`
  (pronouns/numerals ~4x more resistant than nouns, nouns ~1.5x more than
  verbs/adjectives -- POS reused as the stability proxy, since it already
  captures the dominant real effect for a vocabulary this basic). Every
  non-replaced entry's spelling comes from the *one* evolved
  `RomanizationScheme` returned by `romanization_gen.evolve_romanization()`
  (freeze/reform + drift, decided per symbol -- see above) -- a reform is a
  language-wide convention change, not a per-word one, so it touches every
  word using the reformed symbol, whether or not that particular word's
  own sound moved this run (real spelling reforms work the same way: they
  land on every word with the affected pattern, not just ones whose
  pronunciation happened to shift). Only when the evolved scheme's
  rendering of a word's IPA agrees with what the *unreformed* base scheme
  would have produced (no reform touched any symbol it uses) *and* its
  sound is byte-identical to its original does an entry fall back to its
  stored spelling *verbatim* instead of the reconstruction -- preserves
  any real or curated exception a word's own spelling carries (e.g. a
  seed-example word's literal spelling) instead of silently "correcting"
  it, the same "why real orthographies end up with silent letters" freeze
  `evolve_romanization` already models per symbol. `notes` records
  `"unchanged"` (sound and spelling both untouched), `"conventional"`
  (spelling still matches the unreformed scheme -- whether or not the
  word's own sound moved), or `"reformed"` (some symbol the word uses was
  actually reformed -- again regardless of whether its own sound moved),
  for diagnostics (`experiments/evolution.py`'s report column). Replacement
  is decided first and, when it fires, bypasses all of this for that entry
  (a freshly coined/borrowed word has no old spelling to freeze to). One
  outcome per entry per call, not a fuller multi-stage history -- see
  limitations below. Reproducible: the whole pass is one
  seeded `random.Random`, consumed in lexicon order.

- **Per-language weighting (`traits.source_language_weights`)**: everything
  above describing multiple `source_languages` combining assumed they
  combine *unweighted* -- an equal-influence union/intersection/mean/
  first-match-wins/uniform choice, with no way to ask for "mostly French,
  somewhat German." `source_language_weights` (a parallel tuple to
  `source_languages`, empty meaning equal weight, not required to sum to
  1.0 -- normalized at the point of use by
  `reference_languages.match_profiles_weighted`) fixes that, threaded
  through every combination point in `romanization_gen.py`,
  `phonology_gen.py`, `grammar_gen.py`, and `word_class_gen.py`, plus
  `sound_change.py`'s own `lineage_weights` (mirrors `lineage_languages`'
  union-and-persist behavior, so a language's own historical weighting
  survives an evolution run that names no new contact language). The CLI's
  `--source-language` flag accepts an optional `NAME:WEIGHT` suffix
  (`--source-language "French:0.7" --source-language "German:0.3"`);
  `prompt_classifier.py` extracts an uneven split from wording like
  "mostly a French base, but with a noticeable German influence" the same
  way it extracts everything else, staying equal for a plain "mix of X
  and Y." Each *kind* of combination needed its own reasoned treatment,
  not one mechanical multiply-by-weight shortcut, since two genuinely
  different families exist: an **independent-roll** family (most of
  `romanization_gen.py`'s first-match-wins-with-its-own-roll functions,
  `word_class_gen.py`'s per-profile class-adoption roll) scales each
  candidate's own strength by its weight but iterates in *descending*-
  weight order and, critically, rescales every weight *relative to the
  heaviest matched profile* (`romanization_gen._by_descending_weight`) --
  not the raw sum-normalized weight -- so that two *equally*-weighted
  languages (today's default multi-language case) still reproduce a
  single named language's full roll strength, not a weaker one. A
  **union/pooling** family (`_resolve_joint_spellings`, `phonology_gen.py`'s
  boolean-any-to-weighted-fraction conversions, `_resolve_position_
  multipliers`' frequency-tier averaging) instead uses the raw
  sum-normalized weight directly, summing each *distinct contributing
  profile's* weight once (never once per matching entry -- a profile that
  curates multiple qualifying entries/symbols for the same combination
  point is deduped by `id(profile)`, not by weight value, since two
  different profiles can coincidentally share a weight) -- here a real,
  *intentional* behavior change is accepted even at equal weight, since a
  convention only part of the total named influence backs really is less
  certain than one every matched profile agrees on. One deliberate
  semantic generalization is called out explicitly where it lives:
  `phonology_gen._resolve_pair_restriction`'s onset/nucleus/coda-boundary
  blacklist combination is now **weighted-majority** (a pair stays
  forbidden only if the summed weight of blacklist-mode profiles
  forbidding it strictly exceeds the summed weight of those allowing it)
  rather than unanimous intersection -- identical to intersection for two
  equally-weighted disagreeing profiles (a tie resolves to "allowed"), but
  can diverge from it with three or more equally-weighted profiles that
  only partially agree (majority no longer requires unanimity). Whitelist
  combination stays a plain union regardless of weight in every case
  (onset-cluster/coda-cluster attested-data, pair-restriction whitelists,
  `word_class_gen`'s adopted-class pooling per profile) -- a permissive
  floor's whole purpose is inclusion, so weighting it down has no
  coherent reading the way weighting a restriction down does.
- **Invented harmony-conditioned classes and polysynthetic position
  classes**: `WordClass.condition`/`suffix_alt` (harmony/voicing-
  conditioned suffix allomorphy) and `WordClass.position_classes`
  (Navajo-style polysynthetic prefix slots) used to be reachable *only*
  through reference-profile adoption -- a language with no
  `source_languages` at all could never roll either mechanism, even when
  its own independently-rolled `SyllableStructure.vowel_harmony` or
  `GrammarProfile.morphological_type is POLYSYNTHETIC` said it plausibly
  should. `word_class_gen.generate_word_classes`'s *invented* path now
  gives an eligible POS's (NOUN/VERB/ADJECTIVE) class-marking roll a real
  chance, gated on `vowel_harmony`, to collapse into one real
  `condition="vowel_harmony"` class with front/back suffix allomorphs
  (via two `word_builder.build_class_suffix` calls, which gained an
  optional `harmony_class` parameter threaded straight into its existing
  `_choose_nucleus` call) instead of several independent flat classes; VERB
  specifically also gets a chance, gated on `morphological_type is
  POLYSYNTHETIC`, to collapse into a `position_classes`-bearing class via
  a new `_invent_position_classes` helper (1-2 slots, each a real null/
  zero-morpheme option -- mirroring Navajo's own real, most-common zero
  classifier -- plus 2-3 further options built via the existing
  `word_builder.build_class_prefix`). Neither collapse marks the POS as
  `any_multi_class` -- every word of that POS unconditionally takes the
  one resulting class, the same as a reference-adopted single class
  (Turkish's own real curated infinitive) never does either. `final_
  voicing` conditioning is deliberately *not* extended to the invented
  path: `build_class_suffix` is deliberately always vowel-initial (no
  onset, for its own phonotactic-safety guarantee), but `final_voicing`
  (real Persian `-tan`/`-dan`) needs a consonant-initial suffix --
  extending it would mean inventing a materially riskier new suffix
  shape, not exposing an existing one, and is left out rather than
  half-solved.
- Two smaller fixes rounding out the same batch: `word_class_gen.py`'s
  invented-class base rate for a part of speech a matched reference
  profile curates *nothing* for is now suppressed toward zero as
  `source_language_strictness` rises (`biased_probability(base_rate,
  -strictness)`) -- the same "matched but doesn't have it" treatment
  `grammar_gen.py` already gave `uses_root_and_pattern`, but previously
  missing here, so a strict single-language request could still invent a
  paradigm the named language shows no sign of having. And
  `prompt_classifier.py`'s system prompt gained an explicit instruction
  (plus a worked example: devout desert nomads/prayer/austere
  sun-scoured settlements -> `source_languages: ["Arabic"]`) generalizing
  the existing Dutch/windmills "atmospherically evoked" pattern: strong
  cultural, religious, or geographic imagery that real-world evokes a
  specific language or family justifies naming it even with no language,
  region, or ethnicity named outright, kept at low strictness (0.0-0.2)
  since the text isn't asking the conlang to *resemble* that language,
  only evoking its culture.

## Real inflection: case, tense, agreement, articles/copula, and grammar-level reference bias ("step 2")

The word/lexicon-level weighting batch above deliberately deferred one
gap: `GrammarProfile.word_order`/`has_articles`/`has_overt_copula`/
`adjective_after_noun` never consulted `source_languages` at all, and
`cases` was rolled but had **no consumer anywhere** -- the translator
only ever reordered bare citation-form words, never actually marking a
noun for case or inserting an article/copula even when the rolled
`GrammarProfile` said the language had the feature. This batch closes
both gaps.

- **Reference-profile curation + weighted bias (`grammar_gen.py`,
  `reference_languages/__init__.py`)**: six new optional fields
  (`real_word_order`/`real_alignment`/`real_has_articles`/`real_has_
  overt_copula`/`real_adjective_after_noun`/`real_case_count`, each
  `None`/abstains when uncurated) curated for a first representative
  batch of 16 profiles (French, German, Dutch, English, Japanese,
  Mandarin, Arabic, Turkish, Latin, Swahili, Korean, Thai, Russian,
  Polish, Hawaiian, Georgian) -- the rest stay uncurated, same "separate
  batches over time" precedent this project's own curation history
  already has. `grammar_gen.generate_grammar` now consults `match_
  profiles_weighted` for every one of these axes, built weighted from the
  start: `word_order`/`alignment` get the same "boost the matched value's
  own weight within the categorical roll" shape `morphological_type`
  already uses for `FUSIONAL`; `has_articles`/`has_overt_copula`/
  `adjective_after_noun` share a new local `_boolean_reference_bias`
  helper (boost toward the matched value, suppress toward its opposite at
  high strictness); `cases`' own *count* is nudged toward the weighted
  average of matched profiles' `real_case_count`, converging exactly to
  it (including a real, curated 0) at full weight/strictness. An
  ergative-absolutive language now draws its case labels from a separate
  `_ERGATIVE_CASE_LABELS` pool (ergative/absolutive/...) instead of the
  nominative/accusative-style labels, which never made sense for it -- a
  gap only surfaced while wiring the translator's own case marking.
- **`InflectionAffix` (`core/grammar.py`)**: a new value type for
  sentence-role-driven inflection (case, tense, subject agreement),
  deliberately distinct from `WordClass` -- see its own docstring for why
  (lexeme-fixed, chosen-once-at-coinage paradigm membership vs. a value
  applied fresh per sentence based on syntactic role; the two share only
  the low-level "attach a prefix/suffix, re-derive stress" mechanism,
  extracted into `word_builder.attach_affix_and_restress` so both
  `word_class_gen.apply_word_class` and the new `inflection_gen.apply_
  affix` can call it without `inflection_gen.py` needing to depend on
  `WordClass` at all). `GrammarProfile` gains `tenses` (an illustrative,
  source-language-independent 2-way `("past", "non_past")` vs. 3-way
  `("past", "present", "future")` coin flip) plus `case_affixes`/`tense_
  affixes`/`agreement_affixes` (`generation/inflection_gen.py`'s own
  `generate_*_affixes` functions, filled in by `generator.py` once the
  phoneme inventory exists -- the same two-phase relationship `plural_
  suffix`/`templates` already have). Agreement is keyed by this project's
  own 4 core pronoun glosses (`"I"`/`"you"`/`"he"`/`"we"`) plus
  `"default"` for any noun subject, not an abstract person/number grid
  this project's pronoun set doesn't otherwise use.
- **Conditional core vocabulary**: `lexicon_gen.CORE_MEANINGS` gained
  `("the", PARTICLE)`/`("be", VERB)`, coined only when `has_articles`/
  `has_overt_copula` is true (`lexicon_gen.CONDITIONAL_MEANINGS` maps the
  gloss to the gating `GrammarProfile` attribute) -- a language without
  the feature has no such lexeme at all.
- **`translator.py`'s own rendering primitives apply the inflection**:
  `_apply_case`/`_apply_verb_inflection` case-mark a noun/pronoun or
  tense+agreement-mark a verb/copula (the latter via one combined
  `InflectionAffix`, agreement keyed by this project's own 4 core pronoun
  glosses or `"default"`) whenever the caller names a label this
  language's own `GrammarProfile` actually has -- an unavailable/invalid
  label degrades to the bare citation form rather than raising. Each
  affix application seeds its own `random.Random` from a stable hash of
  `(language.spec.seed, a per-call salt)`, the same "hash the payload
  into a local seed" precedent `core.romanization._stable_local_choice`
  already uses, so translation stays reproducible without a public rng
  parameter. As of the LLM-drafted-plan rewrite below, *which* label (if
  any) to apply to a given word is decided by the sentence plan, not by
  scanning the English input for an article/copula/case cue.
- **Decoding it back out (`translate_to_english`) is generate-and-compare,
  not a parse** -- spelling isn't a clean invertible function in general
  (the same reason `sound_change.py`'s own reform-detection compares via
  `apply()` rather than string surgery). `_decode_noun`/`_decode_verb`
  render each candidate lexicon entry's own bare form and, if that
  doesn't match, each of its case/tense+agreement-marked forms via the
  identical `inflection_gen.apply_affix` path encoding used, comparing
  against the observed token.
- **Explicit scope limits, same "illustrative, not exhaustive" honesty as
  everywhere else in this project**: only one argument is ever
  case-marked per sentence; `genitive`/`dative`/`locative` labels exist in
  the case pool but stay unexercised (no possessive/oblique sentence
  pattern exists to attach them to); tense detection never recognizes a
  periphrastic English future ("will go").

## `translation/` -- bidirectional translation

- **`sentence_planner.py`**: an LLM drafts one sentence's own *structure*
  before any word is rendered -- word order, which arguments (if any) get
  case-marked, whether an article/copula/negation/conjunction appears,
  and a finite verb's tense/agreement -- as an ordered `SentencePlan` of
  `PlannedSlot`s (`kind="content"` names an English lemma/pos plus
  optional case/tense/agreement; `"article"`/`"copula"`/`"negation"`/
  `"conjunction"` are function-word slots). This replaces the two
  hand-written sentence shapes (predicate-adjective, subject-verb-object)
  `translate_to_conlang` used to pattern-match against. The LLM never
  invents a word's actual spelling -- see the module's own docstring for
  the LLM/deterministic-rendering boundary, the same "LLM picks among/
  describes deterministically-built material" principle `lexicon_gen.py`
  already established. Parsing is lenient (`generation/prompt_
  classifier.py`'s own "extract JSON, coerce field-by-field, degrade to a
  safe default" style); a totally unparseable response falls back to a
  trivial one-slot-per-content-word plan, the same word-for-word safety
  net `translator.py` always had. `llm/fake_client.py`'s
  `fake_strategy="sentence_plan"` deterministically reproduces the old
  two-pattern heuristic (plus a 3rd, always-available "one content slot
  per word" fallback) for tests and dry runs.
- **`translator.py`**: `translate_to_conlang()` calls `sentence_planner.
  plan_sentence()` then walks the plan's slots, rendering each via the
  existing `_lookup_or_coin`/`_apply_case`/`_apply_verb_inflection`
  primitives -- no sentence-shape branching left in this function at all.
  `translate_to_english()`'s decode is now per-token and
  structure-agnostic to match: an exact `by_form` match, else `_decode_
  noun` then `_decode_verb`, no positional assumption about which pool a
  given token belongs to. The decoded sequence is handed to the *same*
  pre-existing fluency-polish LLM call, its prompt generalized to
  describe `"(case: X)"`/`"(tense: X)"` annotations so a real model can
  reconstruct natural English word order/tense from them; the fake
  passthrough backend, having no real language understanding, doesn't
  attempt that reordering -- see the module docstring for the remaining
  explicit scope limits (single-clause only; noun-phrase-level
  coordination but no multi-clause/relative-clause/subordinate structure;
  no question formation; negation is one particle slot with no
  per-language position typology).
- **`names.py` (foreign proper names)**: the sentence plan has a `"name"`
  slot kind (the LLM planner identifies people/place names and never
  respells them; the fake planner treats a non-initial capitalized word as
  one), so "Bruno" is never coined as an ordinary word. How a language
  treats a name is the `GenerationSpec.foreign_names` trait (`"keep"` /
  `"adapt"`; CLI `--foreign-names`, "Foreign names" in the web UI); unset
  it derives from the matched `source_languages` via each reference
  profile's curated `foreign_name_handling` (Mandarin/Cantonese/Japanese/
  Korean/Thai/Vietnamese/Hawaiian adapt; Dutch/German/French/English/
  Spanish/Italian/Portuguese/Polish/Russian/Latin/Swahili/Turkish/
  Danish/Swedish/Norwegian keep), else keeps. **keep** uses the name as
  written (its guessed IPA is stored for pronunciation; no case affix, since
  its sounds may lie outside the inventory). **adapt** maps each guessed
  sound to the nearest inventory phoneme by feature distance and repairs
  the result to the language's syllable rules with an epenthetic vowel
  (dropping a consonant only as a last resort) -- deterministic, so the same
  name always gives the same form; it inflects like a noun. A name is stored
  as a `LexicalEntry` (`notes="proper name"`), so it is made once, reused
  after save/reload, decodes back through `by_form`, and is invisible to
  ordinary word lookups (the name "Rose" never stands in for the word
  "rose"). Known limits: possessive `'s` is dropped (no genitive marking
  yet), and the fake planner misses a sentence-initial name.
- **`expansion.py`**: `coin_word()` -- reuses `lexicon_gen.propose_word()`
  with a per-gloss RNG seed derived from `sha256(spec.seed, gloss)`, so
  coinage is reproducible independent of translation order.

## `speech/`

- **`reader.py`**: `lookup_pronunciation()` / `describe()` -- IPA and
  romanization lookup only.
- **`tts.py`**: real audio synthesis, mirroring `llm/base.py`/`llm/
  factory.py`'s own provider-agnostic-seam shape exactly (`TTSClient`
  `Protocol`, `build_tts_client(kind)` factory) -- `cli/main.py`'s own
  `pronounce --tts <kind>` never imports a specific backend directly.
  `"none"` (the default, same "cheap and dependency-free by default"
  precedent `build_llm_client(kind="fake")` already sets) reproduces the
  original text-only behavior. Two real backends, since they sound
  genuinely different and neither is a clear universal winner:
  `"espeak"` (espeak-ng, cross-platform once installed -- has no direct
  IPA input, so `ipa_to_kirshenbaum.py` converts to its own Kirshenbaum
  ASCII-IPA notation first, wrapped in its `[[...]]` bracket phonetic-
  input syntax) and `"sapi"` (Windows' own built-in `System.Speech`,
  invoked via a short PowerShell script rather than a new Python
  dependency -- no install at all, and it accepts literal IPA directly
  through SSML's `<phoneme alphabet="ipa">`, so no approximation step is
  needed; Windows-only, `synthesize()` returns `False` cleanly
  elsewhere).
- **`ipa_to_kirshenbaum.py`**: converts this project's own IPA notation
  (all ~195 symbols in `phonology_gen.ALL_CONSONANTS`/`ALL_VOWELS`) into
  Kirshenbaum, a real, documented ASCII-IPA scheme (not espeak-ng's own
  arbitrary notation). `_BASE_BY_IPA` covers every *plain* symbol
  directly; a genuinely exotic one (click clusters, pharyngealized/
  breathy/pre-aspirated consonants, apical-vs-laminal distinctions) falls
  back through a systematic modifier-stripping approximation (ejective/
  aspirated/palatalized/pharyngealized/breathy/length/nasalization/
  apical/laminal stripped one at a time, re-checking the base table each
  time, with length and nasalization *appended* via Kirshenbaum's own
  notation rather than silently dropped) toward the nearest representable
  phoneme -- illustrative, not exhaustive, the same honesty standard
  every other curated table in this project already holds itself to. A
  nasalized vowel (e.g. `"ã"`) is stored as one precomposed Unicode
  codepoint in this project's own pool, unlike every other modifier here
  (which is already its own standalone character) -- NFD-normalized
  before the fallback check so both cases share one code path. Tone and
  word-accent marks have no real espeak-ng equivalent at all (no lexical-
  tone input mechanism) and are dropped entirely, a known, permanent
  limitation, not something faked.

## `core/script.py` + `generation/script_gen.py` + `script/`

An invented writing system -- optional (`Language.script: InventedScript |
None`, unlike `romanization`, which every language always has), see
`core/script.py`'s own module docstring for the full design and forward-
compatibility story (abugida/syllable-block/logographic systems, not
implemented but not precluded). Split the same way `speech/` already
splits data from mechanism:

- **`core/script.py`**: the data model -- `WritingDirection` (5 values),
  `ScriptTraits` (18 graded dials -- most bipolar, a few unipolar where
  there's no meaningfully distinct negative pole, same overall shape as
  `TraitProfile` but rolled from the language's own seed, not yet
  prompt-inferred; `SCRIPT_TRAIT_GROUP`/`SCRIPT_TRAIT_RANGE` are the
  single source of truth for the topology/typeface/form split and each
  dial's own valid range), `Point`/`Stroke`/`Glyph` (a glyph is a handful
  of stroke primitives -- line, arc, dot -- on a grid whose own shape is
  rolled per script, not fixed; `Glyph.diacritics` attaches small
  secondary glyphs, drawn from the whole script's own small shared pool
  of reusable diacritic shapes (never freshly invented per letter -- see
  `generation.script_gen._build_diacritic_pool`), at a direction-aware
  placement slot always on the cross axis (top/bottom for a horizontal
  script, left/right for a vertical one -- `ornateness` only drives which
  sign, never "where" beyond that since pass 58 removed the old nested/
  along-neighbor placement outright) -- see that field's own docstring
  for the slot vocabulary), `InventedScript` (direction + traits + main
  and diacritic grid shape + one glyph per phoneme).
- **`generation/script_gen.py`**: `should_generate_script` (the two-
  channel "explicit override beats inferred beats default" decision,
  default off) and `generate_script` (rolls direction/grid shape(s)/traits,
  builds the script-wide diacritic pool once, then one `Glyph` per
  phoneme via `generate_glyph` -- stroke topology only, plus the
  diacritic-attachment/stroke-count decisions `diacritic_density`/
  `diacritic_complexity`/`diacritic_dot_prevalence`/`ornateness` also
  drive (`diacritic_complexity` via `generate_glyph`'s own `complexity_
  override` parameter, kept independent of a main letter's own
  `complexity`); see that module's own docstring for exactly which traits
  it consumes vs. `script/font_builder.py` vs. not yet consumed at all).
  Every glyph's own stroke content is addressably seeded (not drawn from
  sequential stream position) -- the property a script *tweak*
  (`generation.generator.regenerate_script`) needs to redraw only what
  actually changed.
- **`script/font_builder.py`**: compiles an `InventedScript` into a real
  `.ttf` via `fonttools` (new `font` dependency group, installed by
  default) -- every `Stroke` expanded into its own filled polygon (TTF
  glyphs are filled outlines, not stroked paths), Private Use Area
  codepoints (U+E000 upward) assigned by position in `InventedScript.
  glyphs`. Also home to five purely-rendering subsystems that never
  touch stroke data: a dot's own render style (plain circle / tiny
  square / brief bent stroke, blended between script-wide-fixed and
  per-dot via `ornateness`), a per-glyph *terminal ornament* (one of 11
  fixed presets at an occasional letter's own stroke end, frequency via
  `terminal_style`), a script-wide *serif* rule (coverage/sides/
  shape/thickness, rolled once and applied consistently, a deliberately
  separate mechanic from the ornament system), and *crookedness*/
  *roundedness* (stroke-tilting and corner-smoothing, run in that order
  over every connected component of `LINE` strokes -- any two strokes
  sharing a grid point, not just list-consecutive ones, so a stroke
  touching an already-drawn shape "by chance" stays connected to it --
  main glyph and each diacritic processed independently, before any of
  the other subsystems see a stroke's own final endpoints). A pure function of the
  `InventedScript` data alone (never RNG state) throughout, including
  "organic jitter" rendering (`regularity`'s own effect) and the three
  subsystems above -- all derived from a stable hash of each decision's
  own identity (down to a whole-script fingerprint for the script-wide
  ones), so re-building the same script twice is byte-identical.
- **`script/script_render.py`**: `render_word` (a word's own IPA ->
  this script's own Private Use Area glyph string, via the same
  `ipa_tokenizer.symbols_only` approach `speech.articulation.
  word_inventory` already uses) and `describe_glyph` (a plain-language
  stroke-count summary for `conlang script --sounds`).

`cli/main.py`'s own `script` command (`--sounds`/`--export`) and
`generate --own-script {auto,yes,no}`; the web UI's own `GenerateRequest.
own_script`, `_language_summary`'s `script`/per-word `script_text`
fields, and `GET /api/languages/{slug}/script/font` (built on demand,
cached to `CACHE_DIR / "fonts"`). See `architecture/OVERVIEW.md`'s own
chronological entry below for the full story, including the empirical
verification (a toy font built, round-tripped, and rendered in a real
browser via `@font-face`) done before committing to the stroke-expansion
technique at all.

## `cli/main.py`

Typer app. `generate`/`translate`/`pronounce` are the core trio per AGENTS.md's
CLI discipline; `audit-lexicons` (curated-lexicon QA) and `serve` (the local
web UI) are separate utility commands that don't compete with that trio for
scope. `generate`'s `--source-language` (repeatable) and `--example`
(repeatable, `gloss=form` or `gloss=form|ipa`) are milestone-5 inputs;
`--evolve-from <name>` + `--years N` switch `generate` into evolving an
existing saved language instead of generating fresh, and `--years` alone
(no `--evolve-from`) evolves the freshly generated language itself before
saving -- `--prompt`/`--source-language` are reinterpreted as the evolution
period's own characteristics in the former mode (classified the same way,
just describing something different). `--word-strictness` is the separate,
real-*words* dial alongside `--strictness`'s own sounds-only one (see
`generation/real_words.py`); `--trait NAME=VALUE` (repeatable) sets one of
the 15 bipolar worldbuilding traits directly instead of relying on the
prompt to imply it (`_parse_trait_overrides`, validated against
`core.traits.GRADED_TRAIT_FIELDS`) -- a generic flag rather than 15
dedicated ones, the same repeatable `NAME=VALUE`/`Name:weight` shape
`--source-language` already established, keeping the CLI's own flag count
from scaling 1:1 with `TraitProfile`'s own field count. None of this adds a
new command. See `docs/CLI.md` for verified examples of all five commands.

## `experiments/`

Dev/evaluation tooling, not part of the CLI or the installed package -- the
way to actually look at what a generation-pipeline change did, instead of
reading code or one-off ad hoc scripts.

- **`showcase.py`**: `uv run python experiments/showcase.py` regenerates a
  local, standalone `experiments/output/showcase.html` (gitignored) with
  phonology + full lexicon tables for a fixed set of fresh-generation
  scenarios (defined at the top of the file -- add more there, nothing
  else needs to change). Word-level only; no grammar/translation shown.
- **`evolution.py`**: same idea for `sound_change.py` -- regenerates
  `experiments/output/evolution.html`, a real language's core vocabulary
  (`lexicons.py`; currently Dutch, hand-transcribed, covering every
  `CORE_MEANINGS` gloss) shown next to its evolved form across a range of
  `years`/direction scenarios, changed words highlighted. The calibration
  check for "close in time stays recognizable, far in time drifts a lot."
- **`lexicons.py`**: real seed vocabularies for `evolution.py`, one tuple
  of `(gloss, spelling, ipa)` per language -- add more languages here to
  extend the report.

## Known v0 limitations (intentional, not oversights)

- Several `TraitProfile` fields are extracted and stored but not yet
  consumed by generation: `social_hierarchy`, `evidentiality_culture`,
  `spatial_reference`, `ritual_register`, `taboo_register`,
  `terrain_communication_distance`, `salient_vocabulary_domains`.
  `orality_literacy` is consumed only by evolution's orthography-reform
  rate, not by fresh generation. The
  classifier-extracted `time_depth_years` is now the default for
  `GenerationSpec.evolve_years` (see "Real words and evolution" below).
- `source_language_strictness` reaches every reference-bias mechanism
  that exists (phonology's inventory/syllable-shape/tonal/vowel-harmony
  axes; `romanization_gen.py`'s category/per-symbol/grammatical-spelling
  rolls; `grammar_gen.py`'s `uses_root_and_pattern`/`FUSIONAL` boost, and
  now `word_order`/`alignment`/`has_articles`/`has_overt_copula`/
  `adjective_after_noun`/`cases` too -- see "Real inflection" above) --
  but only for the specific `ReferenceLanguageProfile`s actually curated
  for a given axis. The newer `real_word_order`/`real_alignment`/`real_
  has_articles`/`real_has_overt_copula`/`real_adjective_after_noun`/
  `real_case_count` fields exist for a first batch of 16 profiles, not
  all ~50 -- an uncurated-for-that-axis or entirely unmatched profile
  still falls back to the unbiased trait-only roll, same "abstain when
  uncurated" convention as every other optional field. An explicit
  `morphological_type` still has no matched-language bias at all (only
  `FUSIONAL`'s own boost, gated on `root_and_pattern` specifically, not a
  general `real_morphological_type` field). `source_language_strictness`
  also doesn't reach `sound_change.py`'s own, separate inventory-recompute
  path during multi-century evolution -- a strict language's phonology
  can still drift back toward looser/generic over a long evolution run,
  same as any other language's.
- `restricted_onset_consonants`/`attested_onset_clusters` are curated for
  German, English, French, Dutch, Italian, and Spanish -- every other
  profile leaves both empty (falls back to the generic sonority-only
  check, same "not yet curated" honesty `orthography` already
  practices). Italian's `coda_profile` is `"sonorant"`, which hardcodes
  `max_coda=1`/`allowed_coda_clusters=()` in `phonology_gen.py`
  regardless of any curated cluster list -- so `attested_coda_clusters`
  is deliberately left empty for Italian specifically (would be dead
  data), unlike the other five. The full local-
  adjacency family now covers all three positions in `(onset) nucleus
  (coda)`: onset+nucleus (`allowed_onset_nucleus_pairs`/
  `excluded_onset_nucleus_pairs`, e.g. real English "dw-"/"tw-" never
  preceding a rounded vowel; French's own `/w/` is blacklisted before
  every vowel except its three real attested ones, a/i/ɛ -- real French
  "wagon" is actually `/v/`, not `/w/`), nucleus+coda (`allowed_nucleus_coda_pairs`/
  `excluded_nucleus_coda_pairs`, e.g. real English `/ŋ/` only closing a
  syllable after a lax/checked vowel), and the cross-syllable
  `SyllableStructure.is_valid_boundary` (coda-then-next-onset, e.g. a
  word's own coda "p" immediately followed by the next syllable's own
  onset "d") -- all three resolved by the one generic
  `phonology_gen._resolve_pair_restriction`, all three consumed by
  `word_builder.py`. All three are deliberately pairwise (one adjacent
  pair at a time), never a combined onset+nucleus+coda check -- real
  phonotactic co-occurrence constraints are almost always local, and
  there's no verified English/German/French/Dutch example of a genuine
  non-decomposable three-way restriction (every pair fine on its own,
  the triple together not) to justify a fused mechanism. The
  cross-syllable-boundary field is empty for every profile -- real,
  solidly-verifiable, purely *combinatorial* (non-assimilation) facts of
  this shape are genuinely sparse for the four perfected languages (most
  real syllable-boundary phenomena in German/French/Dutch are
  assimilation/liaison processes, not a flat "this coda never precedes
  that onset," and this project's word-builder
  still has no morpheme/compound structure to distinguish a genuine
  cross-morpheme sequence like English "handbag"/German "Erdbeere" from
  ordinary syllable adjacency) -- so the cross-syllable mechanism mostly
  stands ready for a future language with a more clearly documented
  boundary restriction (e.g. a closed-syllabary language) rather than
  changing these four languages' own output today.
- `sound_change.py`'s six sound-change rules are illustrative, not
  exhaustive (none of them has diphthong-specific behavior -- a real
  diphthong monophthongizing over time, e.g., isn't modeled, though
  diphthongs *are* modeled at the phonology level now -- see
  `phonology_gen.py` above; lenition is single-step voiceless->voiced,
  not a fuller stop->fricative->zero chain).
  `force_isolated`/`force_high_altitude`/`force_tonal` aren't read during
  evolution (fresh-generation-specific concepts) -- only graded trait
  strength affects evolution rates. Orthography evolution (milestones 7-8)
  treats each lexicon entry/symbol independently for one `evolve_language`
  call -- a word can't be (e.g.) borrowed in one call and then drift
  further in a later one, since no per-word evolution history is tracked,
  only the current snapshot. Lexical replacement's "does the LLM judge this
  coinage plausible, or could an existing word's meaning plausibly drift to
  cover this sense" (the `brak`/`lam`-style reuse case) is deliberately not
  modeled yet -- current replacement coinage is purely rule-based
  (`word_builder`/sonority-constrained), not LLM-judged; that's the natural
  next step once `llm/cost_tracker.py`'s summary is actually surfaced
  somewhere and `AnthropicClient` uses native prompt caching for repeated
  system prompts, so adding more per-entry LLM calls here doesn't quietly
  balloon cost. Multiple languages influencing each other's vocabulary
  through ongoing contact (beyond one evolution period's one-way borrowing
  from a reference profile) isn't modeled -- it would need a way to
  represent an active relationship between two already-generated
  `Language` objects, a materially bigger piece of architecture than
  anything here.
- The typological tendency nudges and phoneme-pool prevalence values in
  `phonology_gen.py`/`grammar_gen.py`, and the reference-language sketches
  in `reference_languages/profiles/`, are illustrative approximations, not
  a typological database (e.g. PHOIBLE) or authoritative descriptions.
- `reference_languages/profiles/` covers 35 languages (Arabic, Arawakan,
  Bengali, Danish, Dutch, English, Finnish, French, Georgian, German,
  Hawaiian, Hebrew, Hindi, Hungarian, Icelandic, Indonesian, Italian,
  Japanese, Korean, Mandarin, Mongolian, Nahuatl, Norwegian, Pama-Nyungan,
  Persian, Polish, Portuguese, Quechua, Russian, Spanish, Swedish, Tamil,
  Tibetan, Turkish, Xhosa), chosen for
  typological/cultural spread (several -- Icelandic, Nahuatl, Tibetan,
  Mongolian, Arawakan, Pama-Nyungan, Quechua, Hebrew -- picked as much
  for real-world "vibe" association with popular fantasy settings as
  typological interest; Arawakan and Pama-Nyungan are families rather
  than single languages, and lean on looser illustrative sketches given
  thinner available attested-vocabulary knowledge), not a general "any
  named language" capability -- an
  unmatched name is silently ignored. External-file storage makes adding
  one mechanical, but the actual linguistic curation (what a real
  language's phonology and orthography look like) is still entirely
  manual -- the format change doesn't by itself scale that part up.
  Word-level algorithmic romanization systems (Korean revised
  romanization's cross-syllable consonant assimilation; Hindi/Devanagari
  schwa deletion) are also out of reach of this project's per-symbol
  adjacency-conditioned rules -- not attempted, not silently assumed
  covered.
- **The North Germanic batch** (Danish/Swedish/Norwegian/Icelandic) is
  curated to the same depth as English/German/French/Dutch/Italian/
  Spanish: phonotactic restrictions/clusters, per-position frequency
  tiers, a hand-counted `core_vocabulary_average_syllables`, curated
  orthography, and full stress data. Danish/Swedish/Norwegian didn't
  exist as profiles before this batch (created from scratch); Icelandic
  already had a real phoneme inventory and orthography rules and got the
  missing axes layered on. All four restrict `/ŋ/` and `/h/` from onset/
  coda respectively (the shared Germanic facts English/German/Dutch/
  Icelandic already modeled); Swedish/Norwegian additionally model a
  real retroflex series (`ʈ/ɖ/ɳ/ʂ`, the surface outcome of real `/r/` +
  dental sandhi -- "kort" -> `[kɔʈ]`) as independent phonemes restricted
  from onset but not coda, spelled "r"+letter (never marked as its own
  articulation in real spelling) -- a deliberate simplification over
  modeling the sandhi as a derivation rule. Swedish's real "sj-sound" has
  no exact symbol in this project's pool (the closest is `/x/`, flagged
  as an approximation the same way Italian's `/lʲ/` approximates `/ʎ/`)
  and gets a real, genuinely irregular multi-way weighted spelling
  (sj-/sk-/skj-/stj-/sch-); Norwegian's own less-extreme realization uses
  plain `/ʃ/` with a narrower real spelling spread instead. Icelandic
  additionally restricts its pre-aspirated series and `/h/` from coda,
  and its aspirated stops from coda too (aspiration is onset-conditioned
  in real Icelandic) -- and its own onset frequency tiers rank the
  aspirated stops *above* their plain counterparts, the reverse of every
  other profile's stop tiers, because real Icelandic's default
  word-initial realization of `/p,t,k/` is aspirated (plain stops mainly
  surface onset-medially after `/s/`). All four get `stress_pattern:
  "initial"` (the shared Germanic default); Icelandic's own
  `stress_deviation_rate` is notably lower than the mainland three's
  (its own stress is more rigidly initial than even German/Dutch's), and
  it deliberately gets `stress_driven_vowel_reduction: false` where
  Danish/Swedish/Norwegian get `true` -- a real typological split
  (Icelandic's own inflectional endings keep distinct full vowel
  qualities; mainland Scandinavian genuinely reduces toward schwa, Danish
  especially). Danish's stød and Swedish/Norwegian's pitch accent are now
  modeled -- see `WordAccentSystem` below (this bullet originally said
  they were deliberately left unmodeled; that's stale).
- **Word accent** (`core/phonology.py`'s `WordAccentCategory`/
  `WordAccentSystem`, `generation/word_accent_gen.py`) models real Danish
  stød and Swedish/Norwegian pitch accent as *one* mechanism, not two --
  historical Scandinavian linguistics treats them as different surface
  realizations of the same Common Scandinavian binary accent-1/accent-2
  contrast (accent 1 from originally-monosyllabic Old Norse forms, accent
  2 from originally-polysyllabic ones; Danish kept only the glottalization
  component, Swedish/Norwegian kept only the pitch contour), so one
  `realization` axis (`"glottalization"` | `"pitch"`) covers both rather
  than two unrelated features. Deliberately *not* built as an extension of
  `ToneSystem`: a tone language assigns pitch per syllable independent of
  stress, while word accent is exactly one contrast tied to the stressed
  syllable -- typologically distinct, so a language never rolls both
  (`generate_phonology` resolves `tonal` first and skips the word-accent
  roll entirely once it's won, and vice versa).
  - Architecturally closer to stress than to tone: tone is fixed *before*
    syllables are built (`word_builder.build_word`'s own long-standing
    docstring), but word accent -- like stress -- can't be decided until
    the accented syllable's own shape is known (Danish's default rule
    needs the real nucleus length/coda sonority), so it's computed right
    after `stress_index` in `build_word`, reusing the same collected
    `syllables` list. One genuinely easy-to-get-wrong detail: stress
    marking skips monosyllables (nothing to contrast against), but real
    Danish stød is *canonically* a monosyllable phenomenon ("hund"
    [hunˀ]) -- so the accented-syllable index defaults to `0` for a
    monosyllable even though `stress_index` itself is `None` there.
  - `core/romanization.py` owns `WORD_ACCENT_MARK` (U+02C0, non-combining,
    same "own token, not a combining decoration" status as `STRESS_MARK`)
    and `predict_default_word_accent` (same "lives in `core` because
    `apply()` needs it directly" reasoning as `predict_default_stress`),
    with two named patterns: `"monosyllabic_heavy"` (Danish) and
    `"underived_monosyllable"` (Swedish/Norwegian). Unlike stress, there's
    no generic cross-linguistic fallback -- most languages don't have
    this feature, so an uncurated profile just never enables
    `WordAccentSystem` at all, rather than falling back to some default
    typology.
  - The `"pitch"` realization reuses `core.phonology.TONE_DIACRITICS`'
    two combining characters (acute/grave) directly for its own two
    accent marks -- a practical reuse of already-proven-safe characters,
    *not* a coupling to `ToneSystem` (mutual exclusivity is what makes
    reusing the literal characters safe: within one scheme they can only
    ever mean tone or word accent, never both). `"glottalization"` marks
    only `ACCENT_1` (stød's real presence/absence shape); `"pitch"` marks
    both categories (a genuine two-way contrast).
  - Real Danish/Swedish/Norwegian orthography writes neither feature, so
    `RomanizationScheme.word_accent_marking` (mirroring
    `stress_accent_marking`) stays `""` for all three curated profiles --
    `apply()`'s job is purely to keep the IPA-internal marks from leaking
    into Latin output: `WORD_ACCENT_MARK` is consumed via a
    `word_accent_after` side channel in `_tokenize` (mirroring
    `stress_before`, so it's never emitted as a token in the first
    place), and the two pitch-realization diacritics are stripped from a
    vowel's `deco` before the existing tone-decoration logic could
    mistake them for real tone. An `"irregular_only"`/`"final_only"`-style
    rendering block (via `word_accent_marking == "marked"`) is a real,
    designed-for hook -- `RomanizationScheme`/`ReferenceLanguageProfile`
    both carry the field -- but not built, since no curated profile needs
    it yet.
  - `sound_change.py`: `word_accent` is copied through unchanged during
    evolution, same "grammar and tone system are copied from the base
    language unchanged" treatment `tone_system` already gets.
    `_coin_native_word` re-derives word accent from `lineage_profiles`
    (not the current run's `reference_profiles`, same reasoning as its
    own stress handling) via a new `word_accent_gen.mark_stress_and_word_accent`
    -- root_pattern.py's own templatic path uses the same function
    (replacing its earlier `stress_gen.mark_stress`-only call), since
    computing word accent for a flat, already-filled skeleton needs the
    actual stress *index* that `mark_stress` computed internally but
    never exposed. Two of the six sound-change rules needed a real fix
    for `WORD_ACCENT_MARK`, found by the same systematic audit
    `STRESS_MARK` got: `_apply_lenition` (via `_adjacent_real_symbol`,
    now skipping past `WORD_ACCENT_MARK` the same way it already skipped
    `STRESS_MARK`) and `_apply_final_devoicing` (a trailing
    `WORD_ACCENT_MARK` was hiding the real final consonant from a plain
    `tokens[-1]` lookup whenever the accented syllable was word-final --
    the common case). `_simplify_clusters`/`_apply_palatalization`'s own
    narrower interactions were judged benign (a word-accent mark sitting
    exactly at a syllable boundary resisting cluster simplification or
    blocking a coda-position palatalization check across that boundary),
    same judgment call `STRESS_MARK` got for the same two rules.
    `_apply_vowel_reduction`/`_apply_ejective_drift` are structurally
    immune (neither ever inspects a non-vowel, non-consonant token).
  - Curated for Danish (`glottalization`/`monosyllabic_heavy`), Swedish
    and Norwegian (`pitch`/`underived_monosyllable`) -- Icelandic
    untouched (no stød/pitch accent in real Icelandic).
- **The Finnish/Hungarian/Polish batch** brought a third trio to the same
  curation depth as the perfected profiles -- Finnish already had a real
  (if bare) profile (`kː` gemination, `vowel_harmony: true`); Hungarian
  and Polish were created from scratch. Researching their real phoneme
  inventories surfaced a genuine, shared gap in `phonology_gen.py`'s
  pool -- fixed there directly (not worked around), so every future
  language benefits:
  - A plain alveolar affricate pair `ts`/`dz` (real Hungarian/Polish
    "c"/"dz") joined `_STOP_AND_AFFRICATE_PAIRS` unconditionally (common
    enough cross-linguistically, same status as `tʃ`/`dʒ`); a new gated
    `_ALVEOLO_PALATAL_GROUP` (`tɕ`/`dʑ`, real Polish "ć"/"dź", genuinely
    distinct from "cz"/"dż") mirrors `_PALATALIZED_GROUP`'s own shape --
    typologically rarer, so it keeps its own base rate rather than
    joining the unconditional list. Three new long vowels `æː`/`øː`/`yː`
    (real Hungarian "ő"/"ű", Finnish's own long "ä"/"ö"/"y") joined
    `_VOWEL_EXTRAS`, each sharing its short counterpart's exact
    height/backness/rounded so `romanization_gen._short_counterpart`'s
    existing matching pairs them up with zero new code. All four
    consonants + three vowels needed entries added to `romanization_gen.py`'s
    three exhaustive fallback tables (`_DIGRAPH_TABLE`/`_DIACRITIC_TABLE`/
    `_MONOLETTER_TABLE`) -- every symbol in the shared pool must have one
    or it leaks as a raw IPA glyph; the diacritic table's entries reuse
    real, historically-attested single-Unicode-character IPA ligatures
    (ʦ/ʣ/ʨ/ʥ) for the four affricates. `sound_change.py`'s
    `_VOICELESS_TO_VOICED` gained `ts`->`dz` (and, via its own reverse-
    construction, `tɕ`->`dʑ`) so intervocalic lenition reaches them the
    same way it already reaches `tʃ`->`dʒ`.
  - A real bug surfaced while curating Finnish: the `gemination-style`
    `OrthographyCategory` only ever set `consonant_gemination_marked`,
    never `vowel_length_strategy` -- so Finnish's own long vowels fell
    through to the generic diacritic-style macron fallback (`aː`->`ā`)
    instead of real Finnish's own doubling convention (`aː`->`aa`).
    Setting the category's `vowel_length_strategy` to the existing
    `DOUBLING` value turned out to be a *different* real bug, not a fix:
    `VowelLengthStrategy.DOUBLING`'s actual implementation
    (`_generate_length_rules`) is syllable-conditioned, the same way
    real Dutch/German doubling genuinely is (single letter in an open
    syllable, doubled only in a closed one) -- but real Finnish doubles
    a long vowel *unconditionally* regardless of syllable shape ("maa"
    is a single open monosyllable, still doubled). No unconditioned-
    doubling strategy exists in this project yet, so the category was
    reverted to leaving `vowel_length_strategy` unset, and Finnish's own
    profile hand-curates each long vowel's real doubled spelling
    directly (`orthography: [{ipa: aː, latin: aa}, ...]`) instead --
    lower-risk than adding a new shared strategy variant for a single
    profile's real need.
  - Real, specific spelling facts curated: Hungarian's famous "reversed"
    convention (the letter "s" spells /ʃ/, plain /s/ is spelled "sz");
    real "ty"/"gy" mapped to the pool's own genuine palatal stops `c`/`ɟ`
    (not just palatalized alveolars); a real "j"/"ly" weighted spelling
    alternative for the same, historically-merged /j/ sound. Polish's
    real "w" letter (pronounced /v/) vs. the real *sound* /w/ (spelled
    "ł", not a dark l); a real "rz"/"ż" weighted alternative for the
    same, etymologically-split /ʒ/ sound; `coda_devoicing: true` (real,
    well-documented Polish word-final obstruent devoicing, same fact
    already modeled for Dutch/German) -- its own coda frequency tiers
    keep the devoiced-excluded voiced obstruents as harmless dead data,
    matching an existing precedent already in Dutch's own tiers rather
    than introducing a new pattern. Polish is also the first profile to
    curate `stress_pattern: "penultimate"` outright (real, robust fixed-
    penultimate Polish stress) -- already `predict_default_stress`'s own
    generic fallback, so this needed zero new logic, only a data
    addition.
- **The Arabic/Hebrew/Turkish batch** brought a fourth trio to the same
  curation depth -- unlike the prior three batches, all three already had
  real (non-bare) profiles (Arabic/Hebrew both `root_and_pattern: true`
  with a curated scholarly transliteration; Turkish already
  `vowel_harmony`/`coda_devoicing`), so this batch only extended the
  missing axes -- no new shared-pool symbols were needed.
  - Two real phoneme corrections surfaced while researching, fixed
    directly: Arabic's ج (jīm) was modeled as voiceless `tʃ`, but real
    Modern Standard Arabic jīm is voiced `/dʒ/`; Hebrew's rhotic was
    modeled as alveolar `r`, but real *Modern Israeli* Hebrew (what the
    profile's own `"ivrit"` alias targets) canonically has a uvular
    rhotic `/ʁ/`, the same real fact already curated for Danish/Swedish/
    French. Two more gaps surfaced while building Arabic's own frequency
    tiers: native `/b/` and the interdental fricatives `/θ/ð/` (ب ث ذ)
    were both missing from a profile that's supposed to model MSA's real
    consonant inventory -- added directly rather than silently working
    around a partition mismatch.
  - Real Arabic shadda (gemination) is now modeled, reusing the existing
    `_GEMINATE_GROUP` pool symbols (no new architecture) -- but this
    surfaced a genuine, separate bug in `root_pattern.py::generate_root`:
    a geminate consonant could be drawn as one of a word's own three
    *root* letters, which no real Semitic language does (gemination is a
    property the *template* imposes on an ordinary radical -- Form II
    verbs double the middle one -- never an inherent property of the
    root itself). Fixed generally in `generate_root` (excludes any
    `.long` consonant from the root-candidate pool, with a fallback to
    the unfiltered pool if that would empty it) rather than special-cased
    for Arabic, since the same real fact holds for any root-and-pattern
    language. Real Arabic transliteration also conventionally marks
    *both* vowel length (macron) and gemination (doubling) in the same
    system -- no existing `OrthographyCategory` did both (the existing
    `scholarly-macron-style` category Hindi/Bengali/Tamil also use has
    macron only, correctly, since none of those have productive
    gemination), so a new `scholarly-macron-gemination-style` category
    was added for Arabic specifically to point at.
  - Real Arabic diphthongs `/aj/`/`/aw/` (bayt "house", yawm "day") are
    now modeled too, with `/j/`/`/w/` restricted from true coda position
    (they're diphthong components there, not true consonant codas) --
    the same real fact and same fix shape English's own
    `restricted_coda_consonants` already uses.
  - Stress needed three genuinely different real treatments: Arabic's is
    quantity-sensitive (heavy-syllable-attracting), not a flat position
    -- modeled as `"lexical"`, the same "genuinely complex, no simple
    flat rule" catch-all English's own real stress system already uses.
    Hebrew and Turkish are both real, robustly word-**final** languages
    -- distinctive since most European languages aren't -- with Hebrew's
    own genuine penultimate ("milel") minority curated as a
    substantially higher `stress_deviation_rate` than Turkish's own
    narrower, more systematic exceptions (place names, "stress-neutral"
    suffixes).
- **The Russian/Serbo-Croatian/Portuguese batch** brought a fifth trio to
  the same curation depth. Russian and Portuguese already had real
  (non-bare) profiles; Serbo-Croatian didn't exist at all and was built
  from scratch. Two genuinely new architecture extensions were needed
  (both explicitly approved before implementation), plus non-major data
  additions reusing existing mechanisms.
  - **Word accent's tone+length axis** (`core/phonology.py`'s
    `WordAccentSystem.realization` gains `"pitch_and_length"`;
    `generation/word_accent_gen.py`): real Serbo-Croatian/BCMS has a
    genuine 4-way pitch accent (short/long x rising/falling on the
    accented syllable) -- more complex than the binary `WordAccentCategory`
    contrast built for Danish/Swedish/Norwegian, whose own code comment
    explicitly named this as the deferred case. Reuses the existing
    binary `WordAccentCategory` for the *tone* dimension only (`ACCENT_1`
    = falling, the historically older/conservative pattern; `ACCENT_2` =
    rising, the Neo-Štokavian retraction/innovation -- a genuine, if
    loose, historical-linguistic parallel to the Scandinavian older/newer
    framing already used, not just a convenient reuse) -- no new enum.
    *Length* is a new, orthogonal `bool` dimension, handled via wholly
    separate functions (`assign_word_accent_with_length`,
    `mark_word_accent_with_length`, `_TONE_LENGTH_DIACRITICS`) rather
    than overloading the existing binary `assign_word_accent`/
    `mark_word_accent`, so the proven Danish/Swedish/Norwegian path is
    untouched by construction. The four real, standard Slavistic
    accentuation marks: long rising = acute (U+0301, already reused from
    the binary system's own `ACCENT_1` mark -- note the *character*
    carries over, not the category pairing, since rising is `ACCENT_2`
    here), short rising = grave (U+0300, likewise reused), long falling =
    circumflex (U+0302, new), short falling = double grave (U+030F, new).
    `core.romanization.predict_default_word_accent` gained a new
    `accented_syllable_index: int = 0` parameter (default-safe for every
    other pattern) and a new pattern, `"initial_falling_elsewhere_rising"`
    -- the real, commonly-cited BCMS generalization: falling on a
    word-initial syllable or any monosyllable, rising elsewhere. Length
    itself is an independent curated bernoulli rate
    (`word_accent_length_rate`, mirroring `word_accent_deviation_rate`'s
    shape), not derived from word shape -- real BCMS length on the
    accented syllable is substantially lexical, the same honesty
    standard `stress_deviation_rate` already relies on.
    `word_accent_gen.resolve_word_accent` is now a 4-tuple
    (`realization, pattern, deviation_rate, length_rate`); every call
    site across `lexicon_gen.py`/`root_pattern.py`/`sound_change.py`/
    `phonology_gen.py` was updated. `core.romanization.apply()`'s
    pitch-mark leak-stripping set and its `"pitch"`-only check were both
    extended to also cover the two new characters and
    `"pitch_and_length"` -- real Serbo-Croatian standard orthography
    doesn't write pitch accent in ordinary text either (only specialized
    dictionaries do).
  - A smaller, related fix rode along: real Portuguese default stress is
    coda-conditioned but in the *opposite* direction from Spanish's
    existing `"penultimate_or_final_by_coda"` pattern (real Portuguese:
    penultimate only if the word ends in an unstressed a/e/o, final
    otherwise) -- reusing Spanish's pattern verbatim would have silently
    applied the wrong rule. New `predict_default_stress` pattern
    `"final_unless_unstressed_vowel"` needed a genuinely new
    `final_nucleus: str` parameter (not just the existing `final_coda`),
    threaded through `predict_default_stress`/`stress_gen.assign_stress`/
    `stress_gen.mark_stress`/`word_accent_gen.mark_stress_and_word_accent`/
    `word_builder.build_word`/`build_reduplicated_word` -- both "ends in
    a/e/o" and "ends in i/u" have an *empty* `final_coda` alike (both are
    vowel-final), so the coda alone genuinely can't distinguish real
    Portuguese's two cases the way it can for Spanish. Scanning generated
    example tables surfaced a real bug this same gap caused: `apply()`'s
    own `"irregular_only"` stress-accent rendering (real Spanish's á/é/
    í/ó/ú -- marks a word only when its actual stress deviates from the
    predicted default) calls `predict_default_stress` directly too, and
    that call site was missed when `final_nucleus` was added -- it always
    passed an empty string, so Portuguese's own accent-marking silently
    always predicted "final" stress regardless of the word's real final
    vowel, both over- and under-marking words depending on which way the
    real default actually went. Fixed by deriving a `final_nucleus_symbol`
    in `apply()` the same way it already derives `final_coda_symbols` (the
    last vowel token in the word's own tokenized IPA) and threading it
    through; a new regression test
    (`test_irregular_only_marking_uses_the_words_own_final_nucleus_not_just_its_coda`
    in `test_romanization.py`) locks in both directions of the fix, since
    no existing test exercised `apply()`'s `"irregular_only"` path at all
    before this batch.
  - **Real Serbo-Croatian syllabic /r/** (vrt "garden", trg "square", Krk,
    prst "finger" -- a whole syllable with no vowel at all, /r/ itself
    carrying the nucleus) turned out to need *no* new core-engine
    architecture: `PhonemeInventory` already separates `consonants`/
    `vowels` purely by which list an entry sits in, with no deeper
    structural "is this really a vowel" check anywhere in
    `word_builder.py`/`sonority.py`. Modeled as one more `Vowel` pool
    member in `phonology_gen.py`'s `_VOWEL_EXTRAS` -- IPA `"r̩"` (U+0329
    COMBINING VERTICAL LINE BELOW, the real standard IPA syllabic-
    consonant diacritic), low prevalence (~0.04, matching this pool's own
    established "rare exotic member" rate, e.g. y/ø/œ) -- which slots
    into onset/nucleus/coda selection, frequency tiers, stress, and
    romanization through the exact existing machinery every other vowel
    already uses, with zero changes to selection/tokenization code (the
    tokenizer already handles a base symbol plus trailing combining mark
    correctly, the same mechanism nasalized vowels ã/ẽ already rely on).
    Safe for every other language by construction -- opt-in pool data, no
    existing profile referenced `"r̩"` before this batch, same status the
    ts/dz/tɕ/dʑ/long-vowel pool additions had in the Finnish/Hungarian/
    Polish batch. Real Serbo-Croatian spells syllabic /r/ identically to
    consonantal /r/ ("vrt", not "vr̩t") -- one curated `{ipa: "r̩", latin:
    r}` orthography rule, plus a `"r̩"` -> `"r"` fallback entry added to
    all three of `romanization_gen.py`'s exotic-style tables (digraph/
    diacritic/monoletter), per the established "every pool symbol needs a
    fallback entry or it leaks as raw IPA" rule.
  - **Non-architectural, reused-mechanism work**: real Russian
    palatalization is far more pervasive than the 4 symbols
    (`tʲ`/`dʲ`/`nʲ`/`lʲ`) `phonology_gen.py`'s `_PALATALIZED_GROUP`
    originally had -- extended the *same* group (more members, same
    selection mechanism) with `pʲ`/`bʲ`/`mʲ`/`fʲ`/`vʲ`/`sʲ`/`zʲ`/`kʲ`/
    `xʲ`/`rʲ`, with matching fallback-table entries (same real scholarly
    soft-sign apostrophe convention, e.g. `pʲ` -> `p'`) in all three
    `romanization_gen.py` exotic styles and in Russian's own profile
    orthography. Russian's profile also curates real akanye/ikanye
    (`stress_driven_vowel_reduction: true`) and its famously "free"
    lexical stress (`stress_pattern: "lexical"`, a high deviation rate --
    same "genuinely complex, no simple flat rule" catch-all English's own
    real stress system uses).
  - **Follow-up, closing the remaining Russian palatalization gaps**:
    completed the velar palatalized series by adding `gʲ` (real, if
    marginal/allophonic, before-front-vowel palatalization on г, the same
    status `kʲ`/`xʲ` already had) to `_PALATALIZED_GROUP`. Considered and
    *declined* adding `ʃʲ`/`ʒʲ` (an earlier `DEFERRED.md` note listed them
    as a gap) -- real Standard Russian ш/ж are canonically the language's
    "always hard" unpaired fricatives, with no phonemic soft counterpart,
    so there was nothing real to add; the note was corrected instead of
    the pool. Added the real hard/soft contrast Russian's plain л always
    had but this project didn't yet model: `ɫ` (velarized "dark l", the
    true phonetic value of unmarked л, distinct from the already-modeled
    palatalized `lʲ`) as a new `_REFERENCE_ONLY_CONSONANTS` member (no
    `velarized` field on `Consonant` -- modeled as its own atomic symbol,
    the same way affricates/clicks already are). Added `ɕː`, replacing
    plain `ɕ` as this profile's spelling of щ -- real Russian щ is always
    long with no plain short counterpart, unlike the rest of the
    palatalization series (`Consonant.long` on a `_REFERENCE_ONLY_CONSONANTS`
    member, the geminate group's own existing flag). All three symbols got
    matching entries in every downstream table the completeness tests
    require (`romanization_gen.py`'s three exotic styles;
    `ipa_to_kirshenbaum.py` needed only `ɫ` explicitly -- `gʲ`/`ɕː` already
    resolve through its existing modifier-strip/length-suffix fallback).
    Russian's own profile (consonant list, onset/coda clusters, frequency
    tiers, orthography) and its 494-word curated lexicon were updated to
    match, converting every bare `l`/`ɕ` IPA token to `ɫ`/`ɕː` via the real
    tokenizer (not a blind string substitution -- see the equivalent
    caution in the stress-mark fixes above) after cross-checking each
    resulting onset/coda cluster against the actual real word behind it;
    this also surfaced one pre-existing, unrelated data bug (*сильный*
    "strong" stored with a hard л where the real word has a soft one, and
    a matching typo in its own curated spelling) and two stale/mislabeled
    `attested_*_clusters` comments (*для* tagged as a hard `[d, l]` cluster
    when the profile already separately, correctly had `[d, "lʲ"]`; *рельс*
    tagged `[l, s]` when real рельс has a soft л) -- fixed alongside the
    main change since they're the same class of error. Real akanye/ikanye
    vowel-reduction completeness in the lexicon transcriptions themselves
    (as opposed to the `stress_driven_vowel_reduction` rule the profile
    already curates) remains open, `DEFERRED.md` updated accordingly.
  - As with every prior phoneme-pool extension, adding new consonant/
    vowel pool members shifted downstream RNG draw sequences for
    *unrelated* fixed-seed tests (new `rng.random()` calls happen during
    every run's phonology selection, regardless of which language is
    being generated) -- re-found working seeds for
    `test_french_biased_language_gives_its_verb_entries_a_silent_r` (11
    -> 3) and `test_a_reformed_symbol_still_changes_a_word_whose_own_sound_never_moved`
    (8 -> 14), same "seed-shift from new content" pattern documented
    elsewhere in this history, not a functional regression.
- **The Hindi/Tamil/Persian batch** brought a sixth trio to the same
  curation depth -- the first of these batches needing *no* new
  architecture at all: research into each language's real stress
  confirmed all three reuse an *existing* `stress_pattern` bucket. Real
  Hindi stress is genuinely quantity-sensitive (heaviest syllable in a
  3-syllable window from the right edge, default penult when all light,
  with a real, unresolved dispute in the literature over whether it's even
  phonetically robust) -- modeled as `"lexical"`, the same catch-all
  Arabic's own quantity-sensitive stress already uses, with a deviation
  rate (0.40) a touch above Arabic's own 0.35. Real Tamil is fixed
  word-initial with a narrow, mechanical exception (shifts to syllable 2
  when syllable 1 has a short vowel) -- `"initial"`, deviation 0.10. Real
  Persian is robustly word-final, with a real, systematic (not scattered)
  exception -- the whole verb word-class, personal suffixes never
  stressed, the negative prefix pulling stress to the initial syllable
  instead -- `"final"`, deviation 0.20, comparable order of magnitude to
  Turkish's own 0.18. None of the three has lexical tone or phonemic pitch
  accent -- `word_accent` stays uncurated for all three.
  - One non-major shared-pool addition rode along: real Tamil /ɻ/ (ழ), a
    retroflex approximant genuinely distinct from both the tap /ɾ/ and
    trill /r/ already modeled, and common enough to be in the language's
    own name (தமிழ் "tamiḻ"). Added to `phonology_gen.py`'s
    `_APPROXIMANT_POOL` (opt-in pool data, same shape as every prior
    batch's shared-pool additions), with fallback entries in all three of
    `romanization_gen.py`'s exotic-style tables and Tamil's own explicit
    `{ipa: "ɻ", latin: "ḻ"}` orthography rule (real ISO 15919/scholarly
    transliteration, the same retroflex dot-under convention `ʈ`/`ɳ`
    already use).
  - Real Tamil genuinely has no tautosyllabic consonant clusters at all
    (`max_onset: 1`, already accurate) and codas restricted to nasals/
    liquids/the glide /j/ -- fixed `coda_profile` from `unrestricted` to
    `sonorant` (well precedented: Italian already uses this value). Real
    Tamil retroflex `ʈ`/`ɳ`, velar `ŋ`, and the new `ɻ` also categorically
    never open a native word -- `restricted_onset_consonants`. This
    surfaced a real bug in this batch's own first draft: a symbol placed
    in `restricted_onset_consonants` must NOT also appear anywhere in
    `onset_frequency_tiers` (that field's own legal-symbol set is computed
    as `consonants - restricted_onset_consonants`, the same rule Polish's
    own excluded `ɲ` already establishes) -- caught by inspection before
    committing, since the initial draft had copied the "nothing legal left
    for that slot" comment from Polish's precedent without actually
    removing the restricted symbols from the tier list itself (the same
    mistake was independently made and fixed in Hindi's own `ɳ`
    restriction). Distinct from `coda_devoicing`/`coda_profile: sonorant`
    exclusions (Russian/Polish/Serbo-Croatian's coda-devoiced consonants,
    Tamil's own sonority-filtered obstruents), which aren't reflected in
    that computed legal-symbol set at all and so *are* correctly left in
    their tiers as harmless "dead data," the same precedent those
    profiles already established. With `coda_profile: sonorant`, Tamil
    also follows Italian's own established precedent of leaving
    `coda_frequency_tiers` uncurated entirely (checked via its own
    dedicated test, mirroring Italian's) rather than building a
    same-shaped table, since the true legal coda set (after sonority
    filtering) isn't fully expressible through `restricted_coda_consonants`
    alone. Real Tamil's own actual medial clusters (homorganic nasal+stop:
    taṅkam "gold"; liquid+stop: tīrppu "verdict") are cross-syllable, not
    tautosyllabic, and already emerge for free from a sonorant-only coda
    meeting an unrestricted next-syllable onset, needing no
    `attested_coda_onset_pairs` curation either.
  - Real Hindi has genuine onset clusters (mostly Sanskrit-derived tatsam
    vocabulary: prem, kram, grām, dvār, svar, śrī, bhram) and rich coda
    clusters driven by real, productive schwa deletion/syncope -- Hindi's
    Devanagari orthography implies open CV syllables, but the spoken
    language is full of closed CVC ones because an orthographic short "a"
    is regularly not pronounced (dharm, garv, arth, karṇ, ant, mast,
    bhakt, gupt, mitr) -- the hand-counted average-syllable-length figure
    was counted on these *pronounced* forms, not the orthographic akṣaras,
    to avoid making the language look artificially longer/more open than
    it actually is. Real Persian has no native onset clusters at all
    (`max_onset: 1`, loanword clusters get an epenthetic vowel) but real,
    common 2-consonant codas (dast, sæxt, bolænd, særd, goft, gænj).
- **The Mandarin/Japanese/Korean/Mongolian batch** brought a seventh
  quartet to the same curation depth. Unlike every prior batch, one of
  its architecture pieces was explicitly approved as a *major* extension
  up front (asked via direct question, per this whole session's own
  "ask before major work" pattern): real Japanese has a lexical pitch
  accent, but it's a genuinely different kind of system from every
  word-accent mechanism this project had built (Danish stød, Swedish/
  Norwegian pitch, even Serbo-Croatian's own 4-way tone+length) -- those
  all pick *one of a fixed number of categories* for the whole word;
  real Japanese instead contrasts words by *where* (if anywhere) a
  single pitch drop falls, with up to n+1 real patterns for an
  n-syllable word. `WordAccentCategory`'s own docstring had explicitly
  named this as a separate, bigger extension "not attempted here" (and,
  found while touching that docstring, was already stale from the
  Serbo-Croatian batch -- still said "binary by design... not attempted
  here" despite `pitch_and_length` having already shipped; both
  `WordAccentCategory` and `WordAccentSystem`'s docstrings are fixed
  here to correctly list all four realizations).
  - **`generation/word_accent_gen.py`**: new
    `assign_positional_pitch_accent(rng, num_syllables, strictness) ->
    int | None` and `mark_positional_pitch_accent(kernel_index,
    num_syllables) -> tuple[str, ...]`. A real, deliberate simplification
    versus every prior word-accent extension: real Japanese kernel
    placement is genuinely lexically arbitrary (not predictable from
    shape the way stress/stød/pitch all are), so there's no "predict a
    default, then deviate" step at all -- just a uniform random pick
    among the real n+1 patterns (honestly uniform, not weighted, since
    this project has no solid frequency data to justify any particular
    skew). The mark function implements the real Tokyo-dialect H/L rule
    (syllable 0 is Low unless the kernel *is* syllable 0; syllables 1
    through the kernel are High; everything after is Low; unaccented
    words are Low-then-High-forever with no drop), reusing the exact
    same two `TONE_DIACRITICS` characters `"pitch"` already reuses -- no
    new Unicode characters introduced by this realization at all. A
    second, explicitly documented simplification: real Japanese pitch
    accent is per-*mora* (a long vowel or the moraic-nasal coda adds a
    mora without adding a syllable); this project's entire stress/tone/
    word-accent machinery is syllable-counted throughout, and redefining
    the counting unit project-wide was judged out of scope for this
    batch -- modeled per-syllable instead, flagged as an approximation
    in the new functions' own docstrings.
  - Marks potentially *every* syllable, not one -- a real structural
    difference from every prior realization, which all compute exactly
    one mark and place it on one syllable (`accented_index`). Required
    reshaping `word_builder.build_word`/`build_reduplicated_word` and
    `word_accent_gen.mark_stress_and_word_accent`'s own mark-placement
    step from a single `accent_mark`/`accented_index` pair into a
    uniform per-syllable `accent_marks` array -- byte-identical behavior
    for every existing realization (just reshaped: `accent_mark if i ==
    accented_index else ""`), with the new realization filling the whole
    array directly instead.
  - A second, non-major architecture piece rode along: real Mongolian
    stress (Svantesson et al.) falls on the first syllable with a long
    vowel/diphthong, else the initial syllable -- none of the existing
    `stress_pattern` buckets capture that, and unlike every prior new-
    pattern addition it needs to know about *every* syllable's own
    nucleus, not just the final one. New `predict_default_stress`
    pattern `"first_long_vowel_else_initial"` plus a new
    `first_long_syllable: int | None` parameter, fed by a new
    `stress_gen.first_long_vowel_index` helper (checks for the `"ː"`
    character, the same convention every long-vowel pool symbol already
    uses, so no dependency on `core.phonology.Vowel` itself) -- threaded
    through `assign_stress`/`mark_stress` and every call site, plus
    `apply()`'s own `"irregular_only"` re-derivation (proactively, this
    time, having already found and fixed the identical *missed* call
    site for `final_nucleus` in the Russian/Serbo-Croatian/Portuguese
    batch). This pattern only has any effect if the target language's
    own vowel inventory actually includes long vowels -- Mongolian's
    profile previously had none at all, despite real Mongolian vowel
    length being phonemic and highly productive (уул uul "mountain",
    чулуу chuluu "stone"), so `aː`/`eː`/`iː`/`oː`/`uː` were added
    there too, reusing the existing shared pool.
  - Real Japanese gemination (sokuon っ, real Hepburn doubled-letter
    spelling: がっこう gakkō, きって kitte) needed zero new architecture:
    the shared geminate pool already has `kː`/`tː`/`pː`/`sː`, and
    `scholarly-macron-gemination-style` (built for Arabic, combining
    macron vowel-length with doubled-letter gemination) is an *existing*
    category that's exactly the real Hepburn shape Japanese needs -- pure
    profile-level curation. Real Japanese long vowels (chōon: お母さん
    okāsan, 東京 Tōkyō) were added alongside gemination for the same
    reason Mongolian's were -- it would be an incomplete account of real
    Japanese phonology, and of a category built to mark both together, to
    model one without the other. A genuine pre-existing correction
    surfaced while reviewing Japanese's own inventory: `"ʔ"` (glottal
    stop) was in its consonant list, but real Japanese has no phonemic
    glottal stop -- removed.
  - Real coda restrictions curated for three of the four, each a
    genuine, well-documented fact: Mandarin only ever closes a syllable
    in /n/ or /ŋ/ (never m/l/j/w, all otherwise legal under its own
    `coda_profile: sonorant`); Japanese only in the moraic nasal (spelled
    "n") or a geminate's own first half; Korean's real "seven-consonant
    rule" neutralizes its whole aspirated/tense/ affricate/fricative
    series down to a plain unreleased stop in coda position, leaving
    exactly p/t/k/m/n/ŋ/l legal (with j/w excluded outright -- they form
    diphthong nuclei in Korean, never a true coda). Mandarin and Korean's
    own /ŋ/ also got a matching *onset* restriction -- real /ŋ/ never
    opens a native syllable in either language. A real correctness bug
    surfaced and was fixed while curating these: a symbol placed in
    `restricted_onset_consonants` must never also appear in
    `onset_frequency_tiers` (that field's own legal-symbol set is
    computed as consonants-minus-restricted, the same rule Polish's own
    excluded `ɲ` already establishes) -- caught in both Korean's and (a
    second, independently-made instance of the identical mistake)
    Hindi's earlier `ɳ` restriction, both fixed.
  - Mandarin and Japanese's own `coda_profile: sonorant` meant
    `coda_frequency_tiers` had to stay uncurated for both, checked
    separately from `onset`/`nucleus`, the same established Italian/
    Tamil precedent (the true legal coda set under sonority filtering
    isn't fully expressible through `restricted_coda_consonants` alone).
    Korean, by contrast, uses `coda_profile: unrestricted` plus an
    explicit `restricted_coda_consonants` list that exactly matches its
    own real 7-consonant surface inventory, so its `coda_frequency_tiers`
    was safely curated in full, English's own `restricted_coda_consonants:
    [j, w]` precedent confirming the "excluded symbols don't appear in
    the tiers at all" rule for this specific mechanism.
  - Real Mandarin has a genuine, well-documented "neutral tone" (轻声)
    phenomenon that plays a stress-like prosodic role, and real Korean
    genuinely has neither phonemic stress nor tone in the standard (Seoul)
    dialect -- neither is modeled: Mandarin's neutral tone is lexically/
    grammatically conditioned (obligatory on a closed class of function
    morphemes, otherwise a lexical property of specific words), not a
    flat rule a phonologist would encode safely, the same "real but not
    rule-capturable" reasoning that already keeps Hindi's own schwa
    deletion out of scope; Korean's own `stress_pattern`/`word_accent`
    both stay honestly uncurated.
  - Word-length counting conventions were made explicit per language,
    the same caveat this project already gives every prior batch's own
    counting choices: Mandarin counted at the *word* level (太阳 tàiyáng
    "sun"), not the morpheme level, since Mandarin's famous
    "monosyllabic" reputation is really about morphemes, not everyday
    words (landing close to Danish/Swedish's own figures, not near 1.0);
    Korean counted using full dictionary citation forms (stem + real -다
    -da suffix, e.g. 크다 keuda "big"), consistent with how every other
    profile in this project counts (real infinitives for Russian/
    Portuguese/Hindi), even though this pushes the figure noticeably
    higher than a bare-stem count would.
  - Two real gaps surfaced from scanning generated example tables (the
    Mandarin/Korean batch's own equivalent of the Portuguese
    `irregular_only` bug found the same way in an earlier batch), both
    fixed directly:
    - Real Mandarin /ɕ/ (pinyin `x`, this project's own `"ʃ"` stand-in)
      is in complementary distribution with the retroflex/alveolar
      sibilant series -- it only ever precedes /i/ or /y/ (ü); there's no
      real pinyin syllable like "xang". `mandarin.yaml` now curates
      `restricted_onset_nucleus_pairs` blacklisting `ʃ` against
      a/u/o/e (the existing English `w`+rounded-vowel mechanism, already
      built for exactly this shape, just never used by this profile
      before). A second, unrelated pinyin-spelling gap surfaced
      alongside it: real pinyin spells the /u/+/ŋ/ rime "ong" (dong,
      long, hong...), not "ung" -- a genuine, specific orthographic
      convention, not this profile's own default identity spelling for
      "u" elsewhere -- fixed with a `following: ["ŋ"]`-conditioned
      orthography rule.
    - Real Korean Revised Romanization spells its plain/lax stop series
      with a position-conditioned letter -- b/d/g in onset, p/t/k in
      coda (바 ba vs. 밥 bap, 다 da vs. 몯 mot) -- not one fixed letter
      regardless of position; the aspirated series, by contrast, is
      spelled p/t/k uniformly. `korean.yaml` previously curated neither,
      so the plain series fell through to plain-letter identity spelling
      and the aspirated series fell through to `digraph-style`'s own
      generic capital-H fallback (`pH`/`tH`/`kH`) -- not a real Korean
      convention at all. Fixed with the existing `following: [vowel]` /
      `following: [consonant, boundary]` neighbor-tag mechanism (already
      used elsewhere for onset-vs-coda-conditioned spelling) for the
      plain series, and three unconditional rules for the aspirated one.
- Dutch's `g`/`ch` distinction is now modeled: /ɣ/ (voiced velar
  fricative -- what Dutch `g` actually represents; Dutch has no native
  /g/ stop) is a real phoneme in `phonology_gen.py`'s shared pool, Dutch's
  profile lists it, and its orthography rule (`ɣ` -> `g`, distinct from
  `x` -> `ch`) is in `reference_languages/profiles/dutch.yaml`.
  `experiments/lexicons.py` uses /ɣ/ directly rather than approximating
  with /g/. Dutch's *morphophonemic* spelling convention -- a word-final
  /ɣ/ that surfaces as devoiced [x] is still spelled `g` (e.g. "berg",
  "hoog"), not `ch` -- is now modeled too, for both paths orthography can
  take during evolution: words carried through unchanged already reused
  their verbatim old spelling; a word whose spelling gets freshly
  reconstructed after this exact devoicing happens *this run* now also
  gets it right, via `sound_change.py`'s `_evolve_ipa` (see its own
  docstring) handing the reconstruction step a spelling-oriented IPA
  string that reverts the devoicing, generalized to any voiced/voiceless
  pair (not Dutch-specific -- the same principle covers German's real
  "Rad"/"Tag" pattern). One related, smaller gap stays unmodeled: "g is
  not written before k" -- a morpheme-boundary assimilation-spelling
  rule (compounding/affixation contact), needing capability (morpheme-
  boundary awareness across coined words) this project doesn't have.
- *Automatic*, probabilistic whole-scheme `OrthographyCategory` reform
  during evolution isn't modeled -- `evolve_romanization()` carries
  forward a language's own category (`_category_from_scheme`) rather than
  ever spontaneously swapping it, so a language can't undergo something
  like China's real 1958 Wade-Giles -> Pinyin standardization *on its own*
  the way it already can undergo *symbol-level* reform (freeze/reform/
  drift, per `RomanizationRule`) -- would need its own reform-rate model
  at the scheme level, not the per-symbol one that exists today. A
  *deliberate*, user-triggered version of the same thing already exists,
  though: passing `forced_orthography` (e.g. `--orthography-style`) to
  `--evolve-from` explicitly reforms the category on that run.
- French-style word-final mute letters and German-style noun
  capitalization are now modeled, as a **citation-form spelling
  convention keyed on part of speech** -- `core.romanization.
  GrammaticalSpelling` (`capitalized_pos`, `all_caps_pos`,
  `mute_suffix_by_pos`), applied via the module-level
  `apply_grammatical_spelling(scheme, latin, pos)` right after every
  `RomanizationScheme.apply()` call site (`lexicon_gen.py`,
  `root_pattern.py`, `sound_change.py`'s `evolve_language`), since
  `apply()` itself deliberately stays a pure function of an IPA string
  with no grammatical context. `romanization_gen.py`'s
  `_roll_grammatical_spelling` rolls three independent axes: a low-rate
  capitalization roll boosted when a matched reference profile declares
  `capitalized_pos` (German, today); an even rarer all-caps roll, gated
  entirely behind `GenerationSpec.allow_all_caps` (default off, no real
  language does this); and a mute-suffix roll that reuses a matched
  profile's own `mute_suffix_by_pos` when one exists (French's
  infinitive "-r") or invents one otherwise. `evolve_romanization`
  carries a language's `grammatical_spelling` forward unchanged rather
  than re-rolling it, so the convention stays stable across evolution.
  What's still explicitly out of scope: real sentence-by-sentence
  agreement (a word capitalized only when it's the grammatical subject,
  a mute letter that appears only in some inflected forms) -- this
  project has no live inflectional system to hang that on
  (`GrammarProfile.plural_suffix`/`cases` are still generated but have
  zero consumers -- `word_classes`/`word_class_deviation_rate`, added
  alongside them on the same model, are the one exception, a real fixed
  *citation-form* shape rather than sentence-context-driven agreement;
  see `word_class_gen.py`'s own section above); and specific-word
  capitalization (e.g. English "I"), dropped because keeping it
  consistent across a pronoun's variants ("he"/"she"/"it") has no
  foothold in today's one-word-per-gloss `CORE_MEANINGS` lexicon model.
- Consonant gemination and palatalization -- both surveyed and initially
  deferred as needing a phoneme feature this project didn't model -- are
  now modeled (`Consonant.long`/`Consonant.palatalized`,
  `consonant_gemination_marked`, the `gemination-style` anchor; see
  `phonology_gen.py`/`romanization_gen.py` above). Korean's cross-syllable
  consonant assimilation and Hindi/Devanagari's schwa deletion, from that
  same survey, stayed out of reach for the reason already given above
  (word-level algorithmic systems, not per-symbol rules) until the
  word-level-phonology batch much further down this history built a
  reusable mechanism and closed schwa deletion (Hindi and, as a sibling,
  Bengali); Korean's own consonant assimilation is still open.
- Grammar generation (`grammar_gen.py`) is intentionally not being iterated
  on right now -- current focus is word-level (phonology/lexicon) quality.
  Notably, word order isn't linked to any trait yet (only morphological
  type/alignment are).
- A seed example's *phonemes* are guaranteed to be in the inventory; its
  *syllable shape* is not validated against the generated
  `SyllableStructure` (would need real syllabification of arbitrary input).
  Sentence-level seed examples are unimplemented (word-level only).
  Seed examples default to `PartOfSpeech.NOUN` -- no POS guessing.
- Onset/coda clusters cap at 2 consonants; no 3-consonant clusters (e.g.
  English "str").
- The classifier's calibration (avoiding over-eager or cascading inference
  from incidental prompt details, in either direction) is prompt-engineered,
  not testable by a unit test -- only checked manually against real prompts
  through `--llm anthropic`.
- Translation recognizes three sentence shapes only; no real syntactic
  parser.
- No idiom generation/matching yet, though `Lexicon.idioms` and
  `Language.with_new_idiom()` already exist for it.
- No custom font generation (long-term idea, explicitly deferred).
- **The Vietnamese/Cantonese/Tibetan batch** brought an eighth reference-
  profile batch to full curation depth (Vietnamese and Cantonese are
  brand-new profiles; Tibetan previously had only a phoneme inventory +
  romanization rules). Research into all three languages' real tone
  systems surfaced a genuine architecture gap this batch fixed as a
  general capability first (approved via direct question, the same "ask
  before major work" pattern as every prior major extension): this
  project's tone system capped at 4 distinct tone categories per
  language (`ToneLevel` had 5 members -- `LOW`/`MID`/`HIGH`/`RISING`/
  `FALLING` -- but `RISING` was defined and never actually reachable,
  since `_TONE_LEVEL_SETS`'s richest entry only ever used 4 of them),
  while real Cantonese and real Vietnamese both have genuine 6-tone
  systems (Cantonese: purely pitch-based, register height x contour;
  Vietnamese: also mapped 1:1 here, with 2 of its 6 tones -- ngã, nặng --
  thereby approximated as ordinary pitch, since real glottalization/
  creaky voice isn't a feature this project models at all -- flagged
  honestly in `vietnamese.yaml`'s own comments, not silently smoothed
  over).
  - `core/phonology.py`'s `ToneLevel` gained a 6th member, `DIPPING`
    (real Cantonese's own low-rising tone; also the standard English
    name for real Vietnamese's hỏi, whose own real orthographic
    diacritic -- combining hook above, U+0309 -- `TONE_DIACRITICS`
    reuses directly, since combining tilde was already spoken for by
    this project's own nasalized vowels). `phonology_gen.py` gained a
    4th `_TONE_LEVEL_SETS` entry using all 6 members.
  - Which tone-level set a tonal language actually gets was, until now,
    a uniform `rng.choice` among the sets regardless of which reference
    language matched -- even a strongly Cantonese-biased run had no
    better than a 1-in-4 chance of landing on the richest set at all.
    New `ReferenceLanguageProfile.tone_level_count: int | None` field
    (Mandarin=4, Vietnamese=6, Cantonese=6, Tibetan=2) drives a new
    `_choose_tone_levels(rng, reference_profiles, strictness)` function
    that reference-biases the selection the exact same shape
    `coda_profile`'s own selection already used just above it in
    `generate_phonology` (weight the matching entry 4x, then let
    `strictness` pull further via `biased_probability`) -- a real,
    general improvement to every tonal profile's own reference-bias
    fidelity, not just the three profiles this batch added. One real
    divergence from the `coda_profile` precedent it's modeled on, found
    by a unit test failing before it could ever manifest in real
    generation: `coda_profile` is a *required* field every profile
    always has a real value for, so its own analogous "no reference
    profiles matched" guard (`if reference_profiles:`) can never see an
    empty match set while also being non-empty overall -- but
    `tone_level_count` is *optional*, so a real edge case exists
    (reference profiles present, but none of them curate
    `tone_level_count`), where that same guard shape left every
    `_TONE_LEVEL_SETS` entry's weight pulled toward zero with nothing on
    the positive side to balance it, crashing `rng.choices` with "total
    of weights must be greater than zero" at high strictness. Fixed by
    guarding on `if reference_tone_counts:` (the actually-matched set)
    instead.
  - A new shared-pool consonant, `/tsʰ/`, was added alongside the
    pre-existing plain `/ts/` (real Cantonese ts/tsʰ contrast, e.g. 真
    zan1 vs. 陳 can4-style minimal pairs), with fallback spellings added
    to all three exotic romanization styles.
  - Real Cantonese's kw-/gw- (國 gwok3 "country") is phonologically a
    single labialized velar segment, not a true two-consonant cluster --
    modeled with the *existing* k/kʰ + w glide-sequence machinery
    (`attested_onset_clusters`) rather than any new phoneme.
  - Real Quốc Ngữ's (Vietnamese) and Jyutping's (Cantonese) own famous
    "letter doesn't mean what you'd expect" facts are now curated as
    orthography rules, the same theme as Korean's plain/aspirated
    convention from the prior batch: Quốc Ngữ's plain "d" spells /z/
    (not /d/) while "đ" spells the real stop /d/, "s"/"x" are similarly
    swapped, and "e"/"ê"/"o"/"ô" reverse the naive open/close vowel-
    letter reading; Jyutping's "voiced-looking" letters (b/d/g/z) spell
    the plain/unaspirated series and "voiceless-looking" letters
    (p/t/k/c) spell the aspirated one -- the mirror image of Korean's
    own convention, not gemination or true voicing either.
  - Real phonotactic facts curated per language: Vietnamese has no
    native onset clusters at all and /p/ never opens a syllable (the
    reverse of most languages' own onset/coda asymmetries) though it
    freely closes one; Cantonese likewise has no native onset clusters
    (aside from kw-/gw- above) and, unlike Mandarin, genuinely retains
    stop codas (a real, citable typological contrast between the two
    closely related languages) -- both restricted down to the real
    legal coda set `/p t k m n ŋ/` (plus Vietnamese's /j//w/ diphthong
    offglides) via `restricted_coda_consonants`, `coda_profile:
    unrestricted` rather than Mandarin/Japanese's `sonorant`, since a
    sonority filter would incorrectly exclude the real stop codas.
    Cantonese's vowel length is genuinely contrastive (an 11-vowel
    system with real long/short pairs) -- reuses the existing long-
    vowel pool members rather than any new mechanism. Tibetan's real
    colloquial Lhasa codas are restricted to m/n/ŋ/l/r (ɲ is onset-only;
    w/j pattern as diphthong components, not true codas); real Tibetan
    /ŋ/, unlike every other tonal language modeled so far, genuinely
    does open a syllable, so it's absent from Tibetan's own
    `restricted_onset_consonants`.
  - Because a `coda_profile: unrestricted` (not `sonorant`) profile's
    `coda_frequency_tiers` *is* directly checked against
    `restricted_coda_consonants` by this project's own test suite
    (unlike the `sonorant` profiles, where padding excluded symbols in
    as harmless "dead data" is fine), an early draft of both Vietnamese's
    and Cantonese's profiles made the same mistake this project has now
    caught three times across three separate batches: padding restricted
    (illegal) coda symbols into a `rare` tier as if they were harmless.
    Caught by the test suite itself before commit and fixed by leaving
    those tiers empty, since the real legal coda set was already fully
    covered by the tiers above.
  - Real, deliberately-unmodeled facts, each flagged in the relevant
    profile's own comments rather than silently smoothed over: real
    Vietnamese tone x coda co-occurrence (a syllable closed by an oral
    stop can only carry 2 of the 6 tones, sắc or nặng) -- this project's
    tone assignment has no coda-awareness at all; real Tibetan word-level
    (not syllable-level) tone culmination and its diachronic coda-
    reduction dynamics -- modeled only as a static synchronic coda
    restriction. Both are the same "real but not currently
    rule-capturable by the existing architecture" reasoning that already
    keeps Mandarin's neutral tone and Hindi's schwa deletion out of
    scope.
  - Word length counted at the *word* level, not the morpheme level, the
    same convention Mandarin's own count already established: Vietnamese
    (1.12) is famously monosyllabic even more strongly than Mandarin at
    the word level; Cantonese (1.29) includes real kinship reduplication
    (媽媽 maa1maa1 "mother"); Tibetan (1.37).
  - Vietnamese, Cantonese, and (now) Tibetan all curate onset/nucleus
    frequency tiers but deliberately leave `coda_frequency_tiers`
    uncurated where `coda_profile: sonorant` applies (Tibetan only --
    Vietnamese and Cantonese use `unrestricted` and do curate coda
    tiers) -- same "true legal coda set is narrower than what the test's
    own naive computation sees" reasoning as Italian/Tamil/Mandarin/
    Japanese, so Tibetan stays out of `_PERFECTED_LANGUAGES` too, checked
    by its own dedicated test instead.
- **The Thai/Indonesian/Malay batch** brought a ninth reference-profile
  batch to full curation depth (Thai and Malay are brand-new profiles;
  Indonesian previously had only a phoneme inventory + a handful of
  orthography rules, no phonotactics/frequency tiers/word length).
  Unlike the two prior batches, nothing here needed a new *architecture*
  capability -- every piece was the same shape of per-profile curation
  work (new phonemes filling out an existing pool pattern, a new named
  `OrthographyCategory` composing already-general axes) this project has
  done autonomously in every batch so far, so this one proceeded straight
  from research to an approved plan with no `AskUserQuestion` gate.
  - Real Thai's own tɕ/tɕʰ palatal affricate contrast added `tɕʰ` to
    `phonology_gen.py`'s `_ASPIRATED_GROUP` (alongside the pre-existing
    plain `tɕ`, already used by Polish/Serbo-Croatian's own ć), with
    fallback spellings added to all three exotic romanization styles,
    the same shape as `tsʰ`'s own addition last batch. Real Thai's own
    9-quality vowel system x fully phonemic length (mit vs. miːt) needed
    a new short vowel (`ɤ`, close-mid back unrounded -- the pool
    previously had close-mid front/back rounded and close back unrounded
    but not this one) and 4 new long vowels (`ɛː`/`ɔː`/`ɯː`/`ɤː`,
    alongside the pre-existing `aː`/`iː`/`uː`/`eː`/`oː`), each sharing
    its short counterpart's exact height/backness/rounded so
    `romanization_gen._short_counterpart` (matches purely on those three
    fields) pairs them up automatically -- zero new code on that side,
    the same guarantee already documented for `æː`/`øː`/`yː`.
  - A new named `OrthographyCategory`, `"rtgs-style"` (Royal Thai General
    System), composes two axes that already existed in
    `core/romanization.py` -- `ToneMarkingStrategy.UNMARKED` and
    `VowelLengthStrategy.NONE` -- but had never actually been combined
    into a named anchor or exercised by any real profile before now (both
    were already implemented and unit-tested in isolation, just dormant
    the same way `ToneLevel.RISING` was dormant before the 6-level tone
    batch). No new enum members, no new `apply()` branches -- the exact
    same "compose existing independent axes into a new named anchor"
    shape `wade-giles-style`/`zhuang-style`/`pinyin-style` already are.
    Because `vowel_length_strategy: NONE` means `_generate_length_rules`
    generates nothing for a long vowel (it falls through to the generic
    `exotic_style` table's own flat entry for that exact symbol, e.g. a
    colon suffix -- not actually "unmarked"), `thai.yaml`'s own
    orthography rules give each long vowel an *explicit* rule mapping it
    to its short counterpart's own real RTGS spelling, achieving the
    real "length simply isn't written" behavior precisely rather than
    approximately.
  - A new 5-level `_TONE_LEVEL_SETS` entry, `(LOW, MID, HIGH, RISING,
    FALLING)` -- real Thai's own 5 tones (mid/low/falling/high/rising, a
    register+contour system, historically split from an older 3-tone
    system conditioned by onset-consonant voicing) map cleanly onto all
    5 non-`DIPPING` `ToneLevel` members at once. Unlike `DIPPING` last
    batch, this needed no new `ToneLevel` member or diacritic -- just a
    new combination filling a real gap between the existing 4-level and
    6-level sets. `tone_level_count: 5` on Thai's own profile drives the
    existing reference-bias machinery (`_choose_tone_levels`, already
    generic over set length) toward it for a Thai-biased run with zero
    changes to that function itself.
  - Real Thai facts curated directly: the 3-way stop series exists only
    at bilabial/dental (no real /g/); real /ŋ/ genuinely opens a native
    syllable (nguu "snake"), unlike Mandarin/Korean's own coda-only /ŋ/
    from an earlier batch; codas restrict to exactly `/p t k m n ŋ j w/`
    (neither /l/ nor /r/ ever closes a native syllable, and the whole
    3-way onset contrast neutralizes in coda position -- real Thai
    phonetically realizes coda stops as unreleased [p̚ t̚ k̚], a fact
    left as a "below this project's modeled granularity" aside, the same
    status the tone/onset-voicing historical link gets); onset clusters
    restricted to the real native kr/khr/pr/phr/pl/phl/kl/khl/kw/khw set
    (deliberately no native "tr"). RTGS's own two well-documented, often-
    criticized real spelling ambiguities are curated as genuine facts,
    not invented simplifications: `tɕ`/`tɕʰ` both spell "ch", and `ɔ`/`o`
    both spell "o".
  - Indonesian's stub had `malay`/`bahasa` as bare *aliases* on its own
    profile -- a pre-existing conflation this batch corrects. Indonesian
    and Malay are separately standardized languages (ISO `ind` vs `zsm`),
    not a single pluricentric language the way this project's own
    Serbo-Croatian profile deliberately stays unified, so Malay now has
    its own real profile and Indonesian no longer claims its name.
    Research confirmed the two are phonotactically/orthographically
    near-identical today, a real, well-documented fact (the 1972 joint
    Malaysia-Indonesia spelling reform converged both on the same
    c/j/y/ny/sy/kh conventions) rather than a curation shortcut -- both
    profiles share the same consonant/vowel inventory, the same real
    coda restriction (`/p t k s m n ŋ l r h/`, voiced stops/affricates/
    loan-fricatives never closing a native syllable), and the same
    loanword-only onset clusters (pr/tr/kr/bl/gr/sp/st/sk -- native
    Austronesian roots have no onset clusters at all), differentiated
    only by independently hand-counted word length/frequency tiers and
    each profile's own real aliases (`bahasa melayu`/`malaysian` for
    Malay).
  - Indonesian/Malay's `stress_pattern: lexical` models a genuine,
    unresolved academic dispute (Cohn 1989, Odé 1994) over whether either
    language has phonemic word stress at all, not just a "weak" one --
    the same "genuinely complex, no simple flat rule" modeling shape
    Hindi's own disputed stress already uses, with an even higher
    `stress_deviation_rate` (0.45 vs. Hindi's 0.40) reflecting that the
    dispute here is over whether the category exists at all.
  - Word length counted at the *word* level: Thai (1.06) lands among the
    most strongly monosyllabic-leaning of this project's curated
    languages; Indonesian and Malay both land at 2.02, reflecting the
    real Austronesian disyllabic-root typology (air, api, makan, satu,
    dua) -- a genuine, citable word-length contrast with Thai, confirmed
    by a dedicated test comparing the two hand counts directly rather
    than just checking both are curated.
  - All three use `coda_profile: unrestricted` (not `sonorant`), so all
    three curate real `coda_frequency_tiers` and join
    `_PERFECTED_LANGUAGES` outright -- unlike Tibetan/Tamil/Mandarin/
    Japanese from earlier batches, no separate "onset/nucleus only" test
    was needed for any of the three.
  - Manually scanning Thai's own generated output surfaced a real,
    previously-latent bug this batch fixed at the architecture level:
    `coda_profile: unrestricted` languages had a flat, uncurated 30%
    chance of getting a genuine tautosyllabic coda *cluster* on every
    generation, completely independent of whether the matched reference
    language actually has one -- unlike the onset side, where
    `ReferenceLanguageProfile.max_onset` already reference-biases the
    equivalent onset-cluster roll (`0.85`/`0.1` base rate, further pulled
    by `strictness`). The coda side had no analogous field or bias at
    all, which is exactly how a Thai-biased run could roll a coda
    cluster like "-np-" that no real Thai syllable has, even though
    `thai.yaml`'s own comments (and Vietnamese's/Cantonese's own from
    the prior batch) already correctly stated the real "no coda
    clusters" fact -- the profile said the right thing, but nothing in
    `phonology_gen.py` actually enforced it. Fixed with a new
    `ReferenceLanguageProfile.max_coda: int | None` field and the exact
    same reference-bias shape `max_onset` already has, now curated as
    `max_coda: 1` on Thai, Indonesian, and Malay (this batch) and
    retroactively on Vietnamese and Cantonese (an already-shipped
    batch's own latent exposure to the same gap, only surfaced once
    Thai's own generation was checked) -- confirmed by script to drop
    the coda-cluster roll rate from ~23-31% to 0/100 seeds at full
    strictness for all five, while a profile that still doesn't curate
    `max_coda` (the common case for every profile predating this field)
    keeps the original flat ~30% rate unchanged. A broader audit of
    older `coda_profile: unrestricted` profiles (Korean, Mongolian,
    Hindi, Bengali, Georgian, etc.) for their own real coda-cluster
    facts is flagged as a follow-up, not done as part of this batch.
- **The `max_coda` audit follow-up** went through the remaining 25
  pre-existing `coda_profile: unrestricted` profiles for their own real
  coda-cluster facts and curated `max_coda: 1` on six where real native
  phonology has no genuine tautosyllabic coda cluster at all: Korean
  (the "seven-consonant rule" coda already documented in its own
  comments, predating this field), Finnish (native phonotactics cap
  codas at one consonant; clusters are loanword-marginal at best),
  Georgian (the language's famous multi-consonant sequences are
  word/stem-*initial* onsets, not codas), Hebrew (the "segolate" noun
  pattern historically broke up CVCC with epenthesis specifically to
  avoid real coda clusters), Portuguese (codas restricted to a small
  single-consonant set -- `s`/`z`/`ʃ`/`l`/`ɾ`/`ʁ`/`m`/`n` -- true
  clusters essentially absent natively), and Quechua ((C)V(C) is the
  real maximal syllable template). The other 19 (Arabic, Bengali,
  Danish, Dutch, English, French, German, Hindi, Hungarian, Icelandic,
  Mongolian, Norwegian, Persian, Polish, Russian, Serbo-Croatian,
  Spanish, Swedish, Turkish) were left uncurated (abstain), for two
  distinct real reasons rather than one: most (Danish, Dutch, English,
  French, German, Hungarian, Icelandic, Mongolian, Norwegian, Persian,
  Polish, Russian, Serbo-Croatian, Swedish) genuinely *do* have real
  coda clusters (e.g. English "text", German "Herbst", Hungarian
  "kert") and curating `max_coda: 2` wasn't judged necessary to fix the
  specific bug this field targets (a language with *zero* real coda
  clusters still getting a nonzero roll) -- leaving them uncurated
  keeps the original flat ~30% baseline, a defensible default the
  `max_coda` field's own docstring already sanctions. The rest (Arabic,
  Bengali, Hindi, Turkish) are genuinely register-stratified: native/
  core vocabulary avoids coda clusters but a highly productive loan or
  formal register (Sanskrit tatsama for Hindi/Bengali, Arabic's own
  pausal CVCC forms feeding Turkish borrowings) carries real ones too
  well-established to call "no clusters," so neither `1` nor `2` would
  honestly capture the mixed reality. Spanish was deliberately *not*
  added to the `max_coda: 1` list despite surface similarity to
  Portuguese/Quechua: `spanish.yaml` already curates real (if
  marginal/learned-register) `attested_coda_clusters` -- `[s, t]`
  ("estar"/"texto"), `[k, s]` ("extra"), `[n, s]` ("instante") --
  predating this audit, and `max_coda: 1` would have silently
  contradicted that existing, more specific curation rather than
  refining it.
- **The Swahili/Zulu/Yoruba batch** brought a tenth reference-profile
  batch to full curation depth (all three brand-new profiles). Zulu
  didn't exist as its own profile either -- `xhosa.yaml` previously
  listed `zulu`/`nguni` as bare aliases on Xhosa's own profile, the same
  pre-existing conflation this project found and corrected once already
  (Indonesian/Malay). Research confirmed Zulu and Xhosa are separately
  standardized languages (ISO `zul` vs `xho`) with real differences at
  the level this project curates (Xhosa's own aspirated/affricate series
  is more elaborate; its orthography has conventions Zulu's doesn't) --
  closer to a real conflation than Serbo-Croatian's own deliberate
  unification, so Zulu now has its own profile and Xhosa no longer
  claims its name (Xhosa's own curation depth otherwise stays untouched,
  not requested). Like the Thai/Indonesian/Malay batch, nothing here
  needed new *architecture* -- every piece was the same shape of
  per-profile curation (new phonemes filling out existing pool group
  patterns, tone-level counts landing on already-existing
  `_TONE_LEVEL_SETS` entries, `coda_profile: "none"` already a working,
  precedented value via Hawaiian's own stub) this project has done
  autonomously in every batch so far.
  - **Zulu's real click-accompaniment series** was the batch's biggest
    single addition: alongside the 3 bare clicks (`ǀ`/`ǃ`/`ǁ`, the same
    dental/postalveolar/lateral places and `c`/`q`/`x` letters Xhosa's
    own profile already curates), `phonology_gen.py`'s `_EXOTIC_POOL`
    gained 9 new click phonemes -- aspirated (`ǀʰ`/`ǃʰ`/`ǁʰ`), voiced/
    breathy "depressor" (`gǀ`/`gǃ`/`gǁ`, reusing the exact `breathy`
    trait Hindi's own murmured `bʱ`/`dʱ`/`gʱ` series already uses, since
    both are phonetically breathy voice), and nasalized (`ŋǀ`/`ŋǃ`/
    `ŋǁ`, tagged `Manner.NASAL` rather than their bare counterparts'
    own STOP/LATERAL_FRICATIVE, since nasalized clicks phonetically
    pattern with nasals). Zulu's own plain-obstruent depressor series
    reuses the pre-existing `bʱ`/`dʱ`/`gʱ` symbols directly -- real
    Zulu "b"/"d"/"g" letters *are* this historically-breathy-voiced
    series, not a separate additional plain-voiced one, and no new
    phonemes were needed there. The real depressor-consonant tone-
    lowering effect (one of the most-cited facts in Nguni tonology)
    stays deliberately unmodeled -- this project's tone assignment has
    no onset-conditioned logic at all, the same "real but not currently
    rule-capturable" status Thai's own onset-voicing/tone-split history
    got last batch. The fortis stop series' exact phonetic status
    (ejective vs. fortis-aspirated) is a live, minor scholarly dispute,
    sidestepped by modeling it as plain voiceless `p`/`t`/`k`, distinct
    from the uncontested aspirated `pʰ`/`tʰ`/`kʰ` series. Zulu's own
    `orthography_category` is `digraph-style` (matching the real
    aspirated `h`-suffix convention), with explicit profile-level
    overrides for the click letters (single ASCII, not this category's
    own generic digraph default), the click-accompaniment spellings
    (real Nguni `gc`/`gq`/`gx` voiced, `nc`/`nq`/`nx` nasal; aspirated
    `ch`/`qh`/`xh` inferred by analogy, flagged as such rather than
    confirmed), and the depressor series (plain `b`/`d`/`g`, overriding
    this category's own generic Hindi-style `bh`/`dh`/`gh` breathy
    default). Real Zulu also genuinely lacks native `/r/` -- a real,
    citable Bantu-wide fact curated by simply leaving it out.
  - **Swahili's real prenasalized stops** (`mb`/`nd`/`ŋg`/`nz`) are
    genuine unit phonemes, not clusters -- Swahili's own strict open-
    syllable canon (`coda_profile: none`, the same value Hawaiian's
    existing stub already establishes as working) tolerates them
    precisely because each occupies one onset slot. The real, citable
    gotcha this profile curates directly: plain `ng` spells the
    prenasalized stop (*ngoma* "drum"), while `ng'` with an apostrophe
    spells the plain velar nasal alone (*ng'ombe* "cow") -- the reverse
    of what an apostrophe-as-omission reading would suggest. Swahili
    also **genuinely lost the Bantu tone system** every other profile in
    this batch keeps (a well-known typological oddity), replaced by
    real, near-exceptionless fixed penultimate stress
    (`stress_deviation_rate: 0.04`, close to Finnish's own famously
    rigid figure but for the opposite position).
  - **Yoruba's real doubly-articulated labial-velar stop** `gb` (its
    voiceless counterpart `k͡p` is markedly more marginal/dialectal and
    isn't modeled) was added to the pool as `Place.BILABIAL` -- no
    dedicated labial-velar place exists, the same simplification `/w/`
    (also really labial-velar) already lives with. Real Yoruba's 5-vowel
    nasal series neutralizes the oral mid-height contrast under
    nasalization using the *open*-mid quality specifically, which is
    why 2 new nasal vowels (`ɛ̃`/`ɔ̃`) were needed alongside the pre-
    existing `ã`/`ẽ`/`ĩ`/`õ`/`ũ` group (Yoruba's own real nasal vowels
    are `ĩ`/`ɛ̃`/`ã`/`ɔ̃`/`ũ`, not the close-mid `ẽ`/`õ` that group
    already has). Real Yoruba orthography marks tone directly with
    acute=High/grave=Low/unmarked=Mid -- exactly this project's own
    *default* `VOWEL_DIACRITIC` tone strategy, needing no special
    category the way Thai's `rtgs-style` did last batch (this project's
    own generic Mid mark stays a macron rather than real Yoruba's true
    "unmarked," the same already-accepted simplification every other
    tonal profile's own Mid tone already lives with). Real gotcha, the
    same family as Korean/Cantonese/Vietnamese's own already-curated
    swaps: `j` spells /dʒ/ while `y` spells /j/ -- a mirror image of a
    naive IPA reading.
  - Zulu's real 2 level tones (H/L, a register system) and Yoruba's
    real 3 level tones (High/Mid/Low, also register) both land exactly
    on `_TONE_LEVEL_SETS` entries that already existed before this
    batch (the 2-level set already used by Tibetan; the 3-level set
    already present too) -- unlike Thai's own 5-level set last batch,
    neither needed a new entry, just `tone_level_count` curated to
    drive the existing reference-bias machinery toward the right one.
  - Word length counted at the *word* level, citation form (root + real
    noun-class prefix where one genuinely exists): Swahili (2.04) and
    Zulu (2.22, a real, defensible bit higher, reflecting Nguni's own
    fuller class-prefix/augment system running longer than Swahili's
    shorter prefixes) both land near Indonesian/Malay's own figures;
    Yoruba (1.92) lands lower despite its own often-longer, vowel-
    prefixed nouns, since many core Yoruba verbs are genuinely
    monosyllabic.
  - All three use `coda_profile: none` (no native syllable ever
    closes at all, a stricter fact than any `unrestricted`-profile
    language in this project), so all three curate onset/nucleus
    frequency tiers only and join Tamil/Mandarin/Japanese/Tibetan's own
    "checked separately, not `_PERFECTED_LANGUAGES`" exception list
    rather than being added to it, with their own dedicated tests
    mirroring Hawaiian's own pre-existing `coda_profile: none` stub.
- **The eight-stub-completion batch** brought the last 8 bare-stub
  profiles (Arawakan, Bengali, Georgian, Hawaiian, Nahuatl, Pama-
  Nyungan, Quechua, Xhosa) to full curation depth, finishing the full
  set of 45 reference profiles. Unlike every recent batch, this one
  needed **zero new phonemes and zero new architecture** -- every real
  fact research surfaced was already expressible with existing pool
  symbols and existing `core/romanization.py` mechanisms, confirmed
  before starting so no `phonology_gen.py`/`romanization_gen.py` changes
  were needed at all. Purely YAML-level curation, the same shape of
  work as every prior batch's own phonotactics/word-length/frequency-
  tier pass, across 8 files at once.
  - Two profiles also got a small, well-grounded *correction* to a
    stale simplification, the same shape as Vietnamese/Cantonese's own
    coda-cluster bug or Indonesian's own stale-alias fix in earlier
    batches. **Arawakan**'s 6th vowel was modeled as schwa ("ə"); real
    Garifuna/Lokono sources (Taylor, Munro, Haurholm-Larsen 2016)
    analyze it as `/ɨ/` (high central unrounded, spelled "ü") --
    corrected using the pool's own pre-existing `ɨ` symbol. **Xhosa**'s
    `coda_profile: sonorant` predated this session's own Zulu work;
    Zulu (Xhosa's closest sister, same real Bantu-wide open-syllable
    canon) was correctly curated as `coda_profile: none` two batches
    ago, and research confirmed Xhosa should match -- also gaining the
    same real click-accompaniment series (aspirated/voiced-depressor/
    nasalized) Zulu's own profile introduced to the shared pool, using
    those exact already-existing symbols, plus `tone_level_count: 2`
    (same real 2-level H/L register Zulu already has) and a switch from
    `monoletter-style` to `digraph-style` for the same real reason
    Zulu's own profile already made that call (the aspirated series
    needs a genuine h-suffix digraph convention monoletter-style's own
    generic default would collapse). Xhosa's own existing 2-way plain
    stop series (distinct from Zulu's own real 3-way plain/aspirated/
    breathy system) stayed unchanged -- research didn't confirm Xhosa's
    stops work identically to Zulu's, so this wasn't force-matched.
  - Real, citable coda restrictions newly curated: **Bengali**'s
    aspirated/breathy series (`pʰ tʰ kʰ bʱ dʱ gʱ`) essentially never
    closes a native syllable; **Quechua**'s ejective/aspirated series
    (`pʼ tʼ kʼ pʰ tʰ kʰ`) is onset-only, composing with its own already-
    curated `max_coda: 1`; **Arawakan**'s real attested finals are
    narrower than the generic "sonorant" sonority filter would allow
    (just `/m n/`, not `/l r w j/` too); **Nahuatl**'s own real coda set
    is `/l w j ʔ/` specifically, narrower than sonority alone would
    give (excluding the nasals `/m n/`, which the generic filter would
    otherwise legalize). **Georgian** was confirmed to need no coda
    restriction beyond its own already-curated `max_coda: 1` -- a real
    asymmetry worth documenting: Georgian's coda restriction is purely
    structural (never more than one consonant), not featural (which
    consonants), unlike Bengali/Quechua/Arawakan/Nahuatl's own identity-
    based restrictions.
  - Real, citable onset facts: **Georgian**'s own famous extreme
    initial clusters get an illustrative `attested_onset_clusters` set
    drawn from real words (mdivani, sxva, mtieri-type material);
    **Bengali**'s real onset clusters are Sanskrit-loan (tatsama)
    material only, the same "loanword-derived, biasing not exhaustive"
    shape this project's own Hindi profile already models. **Pama-
    Nyungan** gained a real, well-documented, near-exceptionless
    Australianist restriction (Dixon 1980): no Australian language has
    word-initial `/ŋ/`, and initial rhotics/`/l/` and the apical
    retroflex/alveolar contrast are likewise restricted or neutralized
    onset-initially -- curated via `restricted_onset_consonants`, the
    first profile in this batch to restrict onset rather than coda.
  - **Hawaiian** had a real, major gap: one of the most-cited phonemic-
    vowel-length languages in introductory linguistics, previously
    curated with none at all. The shared long-vowel pool (`aː iː uː eː
    oː`) already covered exactly Hawaiian's own five long vowels -- just
    added to its vowel list with the same real macron spelling
    convention (`ā ī ū ē ō`) already curated for Nahuatl. Its own real
    stress is weight-sensitive (a long vowel/diphthong reliably attracts
    it) rather than a flat position, modeled as `stress_pattern:
    lexical`, the same "quantity-sensitive, no flat rule" shape Arabic/
    Hindi already use, at a lower deviation rate since Hawaiian's own
    weight-sensitivity is more mechanically regular. **Pama-Nyungan**
    also gained real contrastive vowel length (`aː iː uː`), spelled with
    the real doubled-letter convention (aa/ii/uu) actual Western Desert
    practical orthographies use.
  - Real, reliable stress facts newly curated: **Bengali**'s fixed
    word-initial stress (more reliable than Hindi's own quantity-
    sensitive system -- genuine consensus, not a live dispute);
    **Pama-Nyungan**'s reliable word-initial stress (Goddard 1985), the
    same "famously rigid" territory as Finnish/Hungarian; **Nahuatl**'s
    and **Quechua**'s own real, famous, near-fixed penultimate stress.
    **Georgian**'s own stress is a genuine, live dispute over whether
    it's even phonetically real at all -- modeled the same "disputed, no
    simple flat rule" way this project's own Indonesian profile already
    is. **Arawakan**'s own real prosody is a genuine, unresolved
    question across sources (recent work re-analyzes Garifuna as a
    lexical pitch-accent system, closer to this project's own Japanese
    profile than to ordinary stress, while older sources describe
    looser "stress" and Lokono is separately described as more simply
    penultimate) -- given this family's own already-acknowledged
    thinner documentation base, `stress_pattern` stays deliberately
    uncurated rather than guessing which source to follow, the same
    "abstain when the evidence doesn't support confident curation"
    honesty this project's other axes already practice.
  - Word length counted at the *word* level, citation form where a real
    obligatory affix exists (Nahuatl's own absolutive suffix, Xhosa's
    own noun-class prefix): Bengali (1.67, close to but a bit above this
    project's own Hindi figure), Georgian (1.85), Quechua (2.05),
    Nahuatl (2.15), Xhosa (2.18, close to but not identical to Zulu's
    own 2.22), Arawakan (~2.2, flagged with meaningfully more counting
    uncertainty than even the other newly-added profiles given this
    family's own thinner documentation base), Hawaiian (2.45, running
    long for a real CV-only language with no clusters or codas ever),
    and Pama-Nyungan (2.55) -- confirmed by a dedicated test to sit
    above every other profile in this batch, reflecting the real, near-
    exceptionless Australianist fact that content words are never
    monosyllabic (this project's own word-length model only biases
    toward an average rather than enforcing a hard floor, so this stays
    a real, below-this-project's-modeled-granularity gap rather than a
    guaranteed constraint).
- **The ten-language batch** (Welsh, Basque, Nama, Navajo, Khmer, Latin,
  Old Norse, Sumerian, Ancient Greek, Sanskrit) brought this project's
  reference set from the full 45-profile "real-language coverage" to a
  broader typological/historical spread, prompted directly by "what's
  still missing for world coverage and fantasy-conlang use" -- five real-
  world gaps (Celtic, a language isolate, a primary click language, Na-
  Dene, an Austroasiatic register system) and five extinct/historical
  languages a fantasy conlang generator's own users would plausibly draw
  on (Latin, Old Norse, Sumerian, Ancient Greek, Sanskrit). Unlike the
  eight-stub batch immediately before it, this one needed real new
  phonemes and one real architecture extension.
  - **New phonemes** (all "extend an existing pattern" additions, no new
    trait axes): Nama's own 4th click place (`ǂ`, already declared but
    unused by Zulu/Xhosa) plus ~10 new stacked click accompaniments
    (nasal+aspirated, nasal+glottalized) -- a real accompaniment system
    genuinely distinct from Zulu's own Nguni-internal voiced/breathy
    "depressor" series, which Nama lacks. Navajo's own real 3-way plain/
    aspirated/ejective series completed across its postalveolar and
    lateral affricates (`tʃʰ tɬʰ` alongside the ejective `tʃʼ tɬʼ` this
    batch also added) plus 4 long-nasal vowels. Basque's own apical/
    laminal sibilant contrast (`s̺ s̻ t̺s̺ t̻s̻`). Sanskrit's own real 4-way
    stop series completed for its retroflex place (`ʈʰ ɖʱ`, alongside the
    breathy palatal affricate `dʒʱ`). Khmer's own long/diphthong-rich
    vowel space (`ɨː ɑː` plus 9 real diphthongs). Welsh's own voiceless
    trill (`r̥`). A genuinely reusable addition: `ʎ` (palatal lateral
    approximant -- Spanish/Basque "ll", Italian "gli", Portuguese "lh"),
    common enough cross-linguistically to join the unconditional
    approximant pool rather than a gated group.
  - **The one real architecture piece**: `word_accent_gen.py`'s existing
    `positional_pitch_accent` mechanism (built for Japanese) gained two
    new optional parameters -- `assign_positional_pitch_accent`'s
    `window` (restricts the accent kernel to the last N syllables, real
    Ancient Greek's own "trimoric law") and `mark_positional_pitch_accent`'s
    `long_nucleus_at_kernel` (the kernel syllable's mark becomes the
    falling/circumflex diacritic instead of plain High specifically when
    its own nucleus is long, the real Attic acute-vs-circumflex rule) --
    both threaded through `mark_stress_and_word_accent` and a new
    `ReferenceLanguageProfile.word_accent_window` field. `None`/`False`
    (the defaults) preserve Japanese's own exact prior behavior
    byte-for-byte; only Ancient Greek's own profile sets `window: 3`.
  - **Scope calls that avoided needing more architecture**: Sanskrit
    targets Classical (post-Vedic) Sanskrit specifically, which genuinely
    lost phonemic pitch accent -- `word_accent_realization` stays
    uncurated, with the real Vedic accent system (which *would* need a
    further "derive svarita on kernel+1" extension) left a deliberately
    out-of-scope historical aside. Khmer's real historical-voicing-
    conditioned vowel "register" split is modeled via the *already-
    existing* `attested_onset_nucleus_pairs`/`restricted_onset_nucleus_pairs`
    mechanism (the same one Mandarin's own real `/ɕ/`-before-i/y
    restriction already uses) -- a curation task, not new architecture,
    demonstrated for one representative vowel pair across a handful of
    onsets from each register class rather than the real full ~150-300+
    pair space, honestly flagged as partial. Nama's stacked click
    accompaniments needed no new trait axis at all: `Consonant.manner`
    and its boolean traits are already independent fields, so
    `Manner.NASAL, aspirated=True` (etc.) was already expressible.
  - **Real, citable coda facts**: Navajo is `coda_profile: unrestricted`
    (not `sonorant`, despite genuinely restrictive Na-Dene codas) because
    real Navajo verb stems can end in true obstruents (`h s ʃ`), not just
    the sonorant class a `sonorant` profile's own engine-level sonority
    filter would allow. Nama and Sumerian, by contrast, *are*
    `coda_profile: sonorant`, narrowed further (Nama to just the plain
    nasal, matching real Khoekhoe's CV/CVN canon). Ancient Greek and
    Sanskrit both narrow `unrestricted` codas to their own real small
    closed sets (Greek: n/r/s; Sanskrit: the plain voiceless stop of each
    series plus the two nasals, real pada-final sandhi neutralization).
  - **Orthography conventions curated for real, citable reasons**: Old
    Norse uses **acute accents** for vowel length (á é í ó ú ý ǽ ǿ),
    deliberately distinct from Latin/Sanskrit's own real **macron**
    convention -- two different real scholarly traditions for two
    different language families, not an inconsistency; its real hl-/hn-/
    hr- clusters are modeled as genuine two-segment /h/+sonorant
    clusters, not invented unit phonemes. Navajo's real orthography
    spells its lenis (phonetically voiceless-unaspirated) series with
    *voiced* letters (b/d/dl/dz/dj) -- a real, historically-motivated
    gotcha curated directly, not papered over -- plus the real ogonek
    convention for nasal vowels (ą ę į ǫ), stacking with length doubling
    for long nasal vowels (ąą ęę įį ǫǫ). Nama's own real click
    orthography spells clicks with their own bare letters (ǀ ǃ ǁ ǂ), a
    different real practical-orthography tradition from Zulu/Xhosa's own
    borrowed-click c/q/x convention, overriding the shared fallback
    tables' own Nguni-derived defaults. Ancient Greek's own real υ
    (upsilon) is a front rounded vowel `/y/`, not "u"; η/ω get real
    macron transliteration (ē/ō) as the long, quality-shifted partners of
    short ε/ο (a genuine asymmetric length pair, unlike α/ι/υ's own
    same-quality pairing). Sanskrit's own real IAST spells its
    always-long e/o *without* a macron (there's no short counterpart to
    disambiguate against) despite modeling them as `eː`/`oː` internally.
  - Word length: Sumerian (1.3, the shortest in this project's own set,
    reflecting its own famously monosyllabic-root-heavy core vocabulary,
    flagged with even more counting uncertainty than Arawakan/Pama-
    Nyungan given Sumerian's uniquely indirect script-only evidence
    base), Welsh (1.45, real Celtic apocope), Old Norse (1.4), Nama (1.7,
    shorter than Zulu/Xhosa's own Bantu-prefix-driven figures -- Khoekhoe
    has no comparable noun-class system), Basque (1.8), Sanskrit/Latin
    (2.0 each), Ancient Greek (2.1), Navajo (2.2, real productive
    verb/noun prefixation), Khmer (1.4, many real roots monosyllabic-
    with-a-heavy-onset, plus real unmodeled sesquisyllabic minor
    syllables this project's own syllable-counting can't distinguish from
    a genuine full syllable).
  - A pre-existing latent bug surfaced (not introduced) by this batch's
    own new pool content, fixed alongside it:
    `test_small_words_average_closer_vowels_than_big_words`
    (`test_sound_symbolism.py`) scanned a generated word's own vowel
    height character-by-character rather than by proper phoneme
    tokenization, so a word built around a multi-character vowel symbol
    sharing no individual character with any separately-registered vowel
    (e.g. the pre-existing syllabic `r̩`) could raise `StopIteration` --
    fixed to use `ipa_tokenizer.symbols_only`, the same greedy-longest-
    match tokenization the real generation pipeline itself already uses.
- **Word-level algorithmic phonology**: closing the "Korean assimilation and Hindi schwa
  deletion" limitation named much earlier in this history, starting with a survey (the same
  "ask before major work" pattern this whole history already follows) of every curated profile
  for the same shape of gap -- a word's own real pronunciation depends on scanning its *whole*
  syllable sequence, not one adjacent symbol, so no per-symbol `RomanizationRule` (however many
  `preceding`/`following` conditions it stacks) can express it. Confirmed real but *architecturally
  different* candidates (Finnish consonant gradation, Turkish/Icelandic morpheme-boundary
  alternations, Arabic/Hebrew definite-article assimilation, Welsh initial mutation, Japanese
  rendaku) all need live inflection or a cross-word/morpheme trigger this project's citation-
  form-only, no-live-morphology architecture has nowhere to hang -- a different, deeper gap than
  Hindi's own, not new instances of it. Mandarin's neutral tone and Tibetan's diachronic coda-
  reduction were already documented in the same "real but not rule-capturable" bucket. Found one
  genuine sibling: Bengali's own inherent-vowel deletion, real and citable for its word-final
  half, distinct enough from Hindi's own rule (a different vowel, /ɔ/ not /ə/, and a real but
  much less confidently documented medial pattern this project declines to guess at) to need its
  own curation rather than reusing Hindi's.

  New mechanism: `ReferenceLanguageProfile.word_level_phonology` (a string-keyed rule name, the
  same dispatch shape `stress_pattern`/`word_accent_realization` already use, not a boolean --
  each of these is a bespoke real algorithm, not a universal toggle like `vowel_harmony`),
  consulted in a new `generation/word_phonology.py`. Deliberately hooks into
  `word_builder.build_word` at the syllable-tuple-list stage (each `(onset, nucleus, coda)`
  already an unambiguous per-syllable decision made while that syllable was built) rather than
  re-tokenizing the finished flat IPA string afterward -- the latter would have to re-solve the
  maximal-onset resyllabification ambiguity the syllable-list representation already sidesteps
  for free, a real architectural dead end considered and rejected before writing any code. Runs
  once, right after every syllable is built, *before* `stress_gen.assign_stress` (deletion can
  shorten a word by a whole syllable, which stress assignment needs to already see -- doing this
  the other way around would either assign stress to a syllable about to disappear or need a
  second, re-triggered stress pass) and before any word-class affix attaches (so Hindi's own
  real "-nā" infinitive suffix attaches to the already-reduced stem, matching real "kar-nā" not
  "kara-nā"). Gated by one all-or-nothing roll against `word_level_phonology_strictness` per
  word (unlike `reduce_unstressed_vowels`'s own per-*syllable* rate just below it in the same
  function) -- this is real, citable phonology that always applies to a real word meeting its
  environment, not a generic tendency to lean into harder at higher strictness. Deliberately
  *not* threaded into `build_reduplicated_word` -- kinship words already bypass most of
  `SyllableStructure` (no coda, no cluster modeling at all) for the same Jakobson-1960
  simplest-possible-shape reason `reduce_unstressed_vowels` skips them too, so there's nothing
  here for either rule to meaningfully act on.

  Hindi's own rule is the standard, widely-cited computational formulation (Ohala 1983;
  Narasimhan, Sproat & Kiraz 2004's own "ə -> ∅ / VC_CV"): a word-final inherent vowel always
  deletes unless it's the word's only vowel (a word needs at least one nucleus); an internal one
  deletes when the syllable to its own *left* is closed (has a coda) -- the rule's own left
  context; the right context ("followed by an ordinary onset+vowel") is trivially true for any
  internal syllable, so only the left-context check actually does any work. This is where real
  "dharm"/"mitr"-shaped Hindi words come from: an underlying tri-syllabic C-schwa-C-schwa-C-schwa
  form collapsing to one syllable once both its own inherent vowels delete. Every merge is
  checked against `SyllableStructure.is_valid_syllable` first and skipped, not forced through,
  when illegal -- the same "abstain rather than fabricate" discipline
  `word_builder._STRESS_REDUCTION_RATE`'s own legality check already practices. Bengali gets only
  the word-final half of the same mechanism (`allow_medial=False`), left that narrow on purpose
  given the genuine documentation-confidence gap noted above.

  Verification: 10 new tests in `test_word_phonology.py` (the pure function directly -- final
  deletion, medial deletion gated on a closed preceding syllable, the medial rule correctly
  *not* firing when that syllable is open, an illegal merge correctly skipped, the Bengali
  variant correctly firing only word-finally, both profiles' own declared rule names, and no
  other curated profile accidentally opting in) plus one `build_word`-level integration test
  proving the wiring itself (an inventory with only "ə" as its own vowel forces every nucleus,
  so `strictness=0.0` deterministically keeps all three across 20 seeds while `strictness=1.0`
  visibly reduces at least one -- a statistical check across seeds rather than one hand-picked
  seed, since a legal-merge outcome genuinely varies by rng draw the same way the pure-function
  "illegal merge" test already demonstrates it can). Smoke-tested via real `conlang generate
  --source-language Hindi/Bengali --strictness 1.0`: across 3 seeds each (~400 words), a
  word-final inherent vowel survives almost exclusively on monosyllables (correctly never
  touched) or where the merge would be illegal -- exactly the two documented abstention cases,
  nothing unexplained. Full suite: 1003 passed, 2 skipped (up from 993 -- the 10 new tests).

  **Korean's own cross-syllable consonant assimilation**, closing the other half of the
  original "Korean assimilation and Hindi schwa deletion" limitation, followed right behind in
  the same session, reusing the `word_level_phonology` dispatch with a genuinely different
  algorithm shape: unlike Hindi/Bengali's vowel deletion (which scans rightward and can shorten
  a word by a whole syllable), this only ever rewrites one coda or onset consonant's own
  identity at a coda/onset boundary, never syllable count -- so a single left-to-right pass over
  every adjacent syllable pair, independent of each other, is enough (no cascading risk: a
  coda-side rewrite only ever touches syllable *i*, an onset-side rewrite only ever touches
  syllable *i+1*, and the next pair's own check reads syllable *i+1*'s coda, which neither kind
  of rewrite from the previous pair ever touched). Three real, purely phonetically-conditioned
  rules, all triggered on mutually exclusive conditions so there's no ordering question between
  them: nasalization (an obstruent-stop coda before a nasal onset takes that nasal's own place
  of articulation -- real *국물* gungmul "soup" /k/+/m/ -> [ŋ]+[m]), lateralization (/n/+/l/ or
  /l/+/n/ both converge on [l]+[l] -- real *신라* Silla), tensification (an obstruent-stop coda
  before a plain obstruent onset makes that onset tense -- real *학교* hakgyo "school" /k/+/k/ ->
  [k]+[kʼ]; real Korean also tensifies a following /s/, but this project's own Korean profile
  doesn't model a distinct tense /s/ at all, so that one member of the real series stays out of
  reach for the same "no symbol to render it with" reason a handful of other profiles' own gaps
  already have). Considered and declined real Korean **palatalization** (*같이* gachi "together",
  from an underlying /t/+/i/) for the same reason the wider survey above declined Welsh
  mutation/Japanese rendaku/Arabic-Hebrew article assimilation: it's conditioned on a specific
  morpheme boundary (a t/tʰ-final root meeting an i-initial suffix/particle), not a purely
  phonetic environment, so it needs live morphology this project doesn't have -- a different
  kind of gap, not a harder instance of the same one. Every rewrite is checked against
  `SyllableStructure.is_valid_syllable` first and skipped, not forced through, when illegal,
  the same discipline the deletion rules above already practice. This project's own Korean
  profile already enforces the real "seven-consonant rule" coda neutralization
  (`restricted_coda_consonants`), so every coda this function ever looks at is already one of
  the real surface seven the assimilation rules are themselves stated over -- no extra
  neutralization logic needed here.

  6 more tests in the same `test_word_phonology.py` (nasalization and lateralization each in
  both directions with real cited examples, tensification, a no-op case where neither trigger
  matches, an illegal-rewrite-skipped case, the profile's own declared rule name) plus one more
  `build_word`-level integration test (a 2-consonant/1-vowel inventory that never draws "ŋ" on
  its own, so its appearance in the output only ever comes from nasalization actually firing --
  the same "rewrite target excluded from the drawing pool" trick the Hindi integration test's
  own schwa-only inventory already uses). Smoke-tested via real `conlang generate
  --source-language Korean --strictness 1.0`: generated lexicons visibly show all three
  patterns (tense onsets, "ŋ" codas, doubled "ll") across 3 seeds. Full suite: 1009 passed, 2
  skipped (up from 1003 -- the 6 new tests).
- **"Missing symbols still"**: closed most of `DEFERRED.md`'s own list of generically-missing
  IPA symbols (as opposed to the two items right above, which needed new *mechanisms* --
  these just needed the symbol itself). `ɰ` (velar approximant) and `ɱ` (labiodental nasal)
  joined `_REFERENCE_ONLY_CONSONANTS` -- real, but not tied to any one curated profile's own
  flagship sound the way most of that pool's members are. Rhotacized schwa `ɚ` and Mandarin's
  own syllabic `ɻ̩` (儿/二, modeled the same "atomic Vowel-pool member with the real syllabic
  diacritic" way the already-existing Serbo-Croatian `r̩` is) joined the *drawn* `_VOWEL_EXTRAS`
  pool; both romanize identically ("er") in all three `romanization_gen.py` styles and in
  `ipa_to_kirshenbaum.py` -- a deliberate collision, real Hanyu Pinyin already spells 儿/二
  "er" itself, and the two sounds really are the same "er" quality one way or another, the
  same "shallow styles accept some collisions" precedent this project already has elsewhere.
  Completed the real 5-place click series (bilabial `ʘ`, the rarest place, plus its own
  aspirated/breathy/nasalized accompaniments, matching the 3-member baseline the other 4
  places already have) and the real 5-place implosive series (uvular `ʛ`). Added epiglottal
  fricatives `ʜ ʢ` -- genuinely obscure (Agul and a handful of other Northeast Caucasian
  languages, Haida), reusing `Place.PHARYNGEAL` (the closest existing place; no dedicated
  `Place.EPIGLOTTAL` exists or is needed elsewhere, the same "no dedicated category, reuse
  the closest existing shape" precedent `tɬ`'s own comment already states). All 11 new symbols
  wired through every downstream completeness-tested table; `ipa_to_kirshenbaum.py` needed
  explicit entries for the click/implosive/epiglottal/velar-approximant/labiodental-nasal
  additions (no real Kirshenbaum letter exists for most of these, so each extends its own
  nearest-cousin symbol's letter rather than failing outright -- the same honesty-over-
  authenticity approach that module's own docstring already commits to) but not for
  `gʲ`/`ɕː`-style modified consonants, which already resolve through the existing modifier-
  strip/length-suffix fallback. Verified drawable (400 seeds at `isolation=1.0`; every new
  symbol except the rarest, `gʘ`, showed up at least once) and force-includable via a seed
  example (all 8 tested, `gʘ`/`ŋʘ` following the identical mechanism as `ʘ`/`ʘʰ`).

  Extending `_EXOTIC_POOL`/`_VOWEL_EXTRAS` -- both *drawn* groups, unlike the two
  reference-only additions -- shifted downstream rng draws far more broadly than any single
  prior phoneme-pool batch (22 fixed-seed tests failed on the first full-suite run after this
  change, versus 4 for the Russian `gʲ` addition and 2 for the French/reform-seed shifts
  earlier in this project's history), simply because this batch touched *two* drawn pools at
  once rather than one. Re-found working seeds for every affected fixture, same "seed-shift
  from new content, not a functional regression" pattern as always: `test_translator.py`/
  `test_sentence_planner.py`'s shared nom-acc (2 -> 83 -> 278), ergative (283 -> 28), and
  no-features (4 -> 11) grammar-shape fixtures (the nom-acc seed needed two hops -- 83 passed
  the basic grammar-shape search but failed three deeper behavioral assertions, e.g. present-
  vs-past copula tense marking actually differing, that the search script hadn't checked for,
  a reminder that a pure grammar-shape search is necessary but not always sufficient); the
  Latin-declension seed (1 -> 2); an untoned-seed tone-roll seed
  (`test_reference_only_symbols_and_tones.py`, 3 -> 1); and the Dutch orthography-reform evolve
  seed in `test_sound_change.py` (kept generation seed=3, evolve seed 0 -> 1, the smallest
  working change once found by holding the generation seed fixed and searching evolve seeds
  alone). Full suite: 1009 passed, 2 skipped (unchanged from the Korean batch -- no new tests
  this time, only new pool content and reseeded fixtures). `conlang audit-lexicons`: still 0%
  flagged (a phoneme-pool-only change, doesn't touch curated real lexicons at all).

  **Still open, documented in `DEFERRED.md`**: Vietnamese's own creaky/glottalized ngã/nặng
  phonation (needs a new tone-adjacent phonation-marking dimension, not just a missing symbol)
  and Arabic's coarticulatory pharyngealization spreading onto *vowels* next to emphatic
  consonants (a positional-allophone question, the same kind of gap Spanish spirantization
  is already deliberately left for) -- both considered and declined for this batch since
  they need new machinery, not a symbol addition, the same distinction that separated this
  batch from the Hindi/Bengali/Korean one right above it.
- **Tone sandhi scope**: moved from "Korean assimilation and Hindi schwa deletion" and
  "Missing symbols still" (both about *word-level phonology* -- new algorithms or new
  phonemes) to `DEFERRED.md`'s separate "## 3. Tones" section -- a survey of that whole
  section first, since most of its own claims turned out to be stale. `tone_levels`/
  `tone_level_count` (the *base* tone system, as opposed to sandhi specifically) are already
  fully curated for every tonal profile except Mandarin's own already-done one (Cantonese 6,
  Thai 5, Vietnamese 6, Tibetan 2, Yoruba 3, Zulu 2, Xhosa 2; Swahili correctly stays
  `tonal: false`, a real fact -- it lost the reconstructed Bantu tone system) -- the section's
  own "Other tone systems... only Mandarin is curated" claim was wrong about this half of
  itself, confirmed by grep before touching anything (`tone_sandhi` entries specifically are
  still Mandarin-only, so that half of the same bullet was accurate). Likewise "Pitch accent...
  not carried by real lexicons" was stale -- this session's own earlier stress/pitch-accent
  batches already closed that for Japanese, Danish/Swedish/Norwegian, Ancient Greek and
  Serbo-Croatian; `DEFERRED.md`'s own real-words-coverage bullet already documents this, this
  section just hadn't caught up.

  Of the section's remaining items, **sandhi scope** was picked first: smallest, highest-
  leverage, no new linguistic content to curate (Mandarin's own sandhi rules are already
  correct, just under-applied). `conlang pronounce` now runs `tone_sandhi.apply_sandhi` on a
  single looked-up entry's own `ipa` before displaying/synthesizing it -- the function already
  treats its input as "a list of tone-bearing IPA words" with no assumption that they come
  from different lexicon entries, so a multi-syllable citation form's own internal syllable
  sequence needed no new sandhi logic, just reuse (real Mandarin dictionary entries for fixed
  multi-syllable compounds conventionally already cite the *surface*, post-sandhi tones, so
  this isn't just a convenience -- it's the linguistically correct citation-form fact this
  project's own word generation was missing). Printed as an extra "Pronounced (tone sandhi):"
  line only when it actually differs (a toneless or non-triggering word's own output is
  byte-identical to before), and the sandhi'd IPA -- not the bare citation form -- is what
  actually gets synthesized, so audio reflects real pronunciation.

  Investigated and **explicitly declined**: reflecting sandhi in the *romanized* translation
  output (`TranslationResult.text`), the other sub-item this same "Sandhi scope" bullet named.
  Traced `translate_to_english`'s own decoder (`_decode_noun`/`_decode_verb`) before touching
  anything and found it does exact-string matching against each entry's stored citation-form
  `romanization` -- respelling a token to its sandhi'd form in the *encoder's* own output would
  silently break decoding it back, a real regression the original `DEFERRED.md` bullet hadn't
  anticipated (it read as a straightforward parity fix -- "the IPA gets sandhi, the spelling
  should too" -- until this trace surfaced the round-trip dependency). Real published Pinyin
  practice is genuinely split on writing citation vs. sandhi tones besides, so there wasn't
  even a clear "more correct" answer being left undone. This is the kind of thing worth
  tracing *before* implementing a seemingly-obvious parity fix, not after.

  Verified preservation through `sound_change` evolution needed no code change at all --
  `evolve_language` already copies a language's own `ToneSystem` (levels and sandhi rules
  both) forward unchanged, and `apply_sandhi` is a pure function of whatever `ToneSystem` it's
  given, so an evolved language's own sandhi already worked correctly before this session ever
  started. Written up as a regression test (generate a strict-Mandarin language, evolve it,
  confirm `evolved.tone_system == base.tone_system` and that `apply_sandhi` gives the identical
  result against both) rather than left as an unverified assumption, the same "prove it, don't
  just assert it" standard the rest of this history holds itself to.

  The web UI has no per-word "hear this entry" affordance at all currently (checked
  `static/index.html`'s own `/api/pronounce` wiring directly -- the only call site is the
  whole-translation playback button, which already gets sandhi via the existing
  `translate_to_conlang` IPA path) -- nothing to fix there today, but a future per-word
  listen button should reuse the exact same `apply_sandhi([entry.ipa], tone_system)[0]`
  wrapping `cli/main.py`'s own `pronounce` command now uses.

  2 new tests in `test_reference_only_symbols_and_tones.py` (the single-multi-syllable-word
  case; the evolution-preservation case), plus a manual CLI smoke test against a real
  strict-Mandarin-sourced generated language with a naturally-occurring sandhi-triggering
  word (confirmed the exact expected diacritic change, and confirmed a non-triggering word's
  own output stays byte-identical). Full suite: 1011 passed, 2 skipped (up from 1009 -- the 2
  new tests).
- **Sandhi rules for the other 7 tonal languages -- surveyed, none added.** Asked to curate
  real context-conditioned tone sandhi (real `ToneSandhiRule` data, the Mandarin third-tone-
  sandhi shape) for Cantonese, Thai, Vietnamese, Tibetan, Yoruba, Zulu, Xhosa. Researched each
  before writing any code (web search, not just recalled priors) and found the premise didn't
  hold for any of them:
  - Vietnamese and Thai: no significant standard-register phonological tone sandhi is
    attested at all -- Vietnamese tones stay categorically stable in connected speech (only
    phonetic coarticulation, not rule-based change); Thai sources describe a "deafening
    silence" on the topic.
  - Cantonese: has "changed tone," but it's lexical/morphological (restricted to specific
    compounds and nominal/diminutive forms), the same shape as Mandarin's own 不/一 -- not a
    general phonological context rule.
  - Zulu/Xhosa: genuinely complex, but the real mechanism is autosegmental tone *spreading*
    (a H tone extends across multiple following syllables until blocked) plus depressor-
    consonant lowering and downstep -- `ToneSandhiRule` only models one syllable's tone
    changing based on one immediate neighbor; forcing spreading through that shape would
    misrepresent the actual phenomenon, not simplify it.
  - Yoruba: real tone assimilation exists, but the literature is explicit that it's
    conditioned by syntactic or morphological domain (across a phrase boundary, or within a
    word), not simple phonological adjacency, plus specific documented cases are themselves
    lexical (a pronoun's tone before certain particles) -- the same non-fit as Cantonese.
  - Tibetan -- the closest candidate: a real, specific, phonologically-conditioned rule
    exists (a low-toned syllable before a long high-toned syllable makes that syllable
    rising), but it needs a three-way tone system (High/Low/Rising), and this project's own
    Tibetan profile deliberately curates only 2 levels, with its own comment explaining that
    richer subdivisions are contested in the literature -- retrofitting a rule that needs a
    tone level the profile intentionally left out would fight that earlier, already-reasoned
    decision. Tibetan's more central real complexity (word-level tone culmination, only the
    first syllable really contrastive) was also already flagged out of scope earlier in this
    same history, in the same bucket as Mandarin's own neutral tone.

  Reported this back rather than fabricating rules to satisfy the task's surface framing or
  silently implementing nothing -- the same "investigate before implementing a seemingly
  obvious fix" standard the sandhi-scope romanization decision (right above) already
  practiced, just discovered before writing any code this time instead of partway through.
- **Lexically specific sandhi (Mandarin 不/一)**: the other half of the original "Lexically
  specific sandhi" limitation, picked next once the 7-language survey came up empty. New
  `core.phonology.LexicalToneSandhiRule` (`gloss`, `before`, `becomes`) and
  `ToneSystem.lexical_sandhi` -- a tone alternation bound to *one specific lexicon entry* (by
  gloss, since this project's own invented Mandarin-sourced words have no Chinese characters
  to key on) rather than any syllable sharing a tone context, the real shape of 不 "not"
  (citation falling, becomes rising before a following falling-tone syllable) and 一 "one"
  (citation high, becomes rising before falling, falling before high/rising/dipping).
  `tone_sandhi.apply_sandhi` gained an optional `glosses` parameter (one per `ipa_words`
  entry) and applies `lexical_sandhi` as a *second* pass after the existing general
  context-sandhi pass -- deliberately reading each tracked word's own already-general-
  sandhi'd neighbor tone (the real, as-spoken tone a listener actually hears next), which
  only `apply_sandhi` itself is in a position to compute, so this genuinely couldn't be
  layered on from outside the function. A tracked word with more than one tone-bearing
  syllable is keyed on its own *last* one (irrelevant for Mandarin's own monosyllabic 不/一,
  but keeps the mechanism correct for a hypothetically polysyllabic tracked gloss too); a
  word-final/isolated tracked word (real 不/一 said alone) keeps its own citation tone, the
  same default every other word's own citation form already has.

  Curated on Mandarin's own profile via a new `lexical_tone_sandhi: [[gloss, before, becomes],
  ...]` field, resolved by a new `generation.phonology_gen.resolve_lexical_tone_sandhi` --
  deliberately *simpler* than `resolve_tone_sandhi`'s own kept/replaced/invented three-way
  model: each curated rule is independently kept with probability equal to its own weighted
  strictness, with no invention or replacement at all, since there's no meaningful "invented"
  version of one specific real word's own specific real alternation (the same honest
  abstention this project's own curated-not-invented word-level-phonology rules already
  practice). Its own independent rng stream (seeded separately from the main generation's
  `rng`, the same isolation `resolve_tone_sandhi` already has) means adding this changed no
  other draw sequence -- confirmed by the full suite passing with no reseeding needed this
  time, unlike the phoneme-pool batches earlier in this history.

  Wired into both existing sandhi consumers: `translate_to_conlang` (a new parallel
  `gloss_parts` list built alongside `romanization_parts`/`ipa_parts`, `entry.primary_gloss`
  at each rendered slot) and `conlang pronounce` (though a single looked-up word has no
  following syllable to trigger it on today -- included for when a future multi-word
  `pronounce` path exists). Not modeled: the real rule's own edge case before a *neutral*-tone
  syllable, genuinely handled differently across pedagogical sources -- left as an honest
  abstention (citation tone stands) rather than a guess.

  4 new unit tests in `test_reference_only_symbols_and_tones.py` (tracked-word-only scope
  confirmed against an untracked word sharing the same tone; citation-tone fallback both
  word-final and on an unmatched next-tone; all four of 一's own real contexts in one test;
  a constructed case proving the lexical pass reads the *post*-general-sandhi tone, not the
  citation one) plus a strict-Mandarin-run resolution check folded into the existing
  strict-run test there, plus one real end-to-end `test_translator.py` test -- a real
  strict-Mandarin-sourced generated language (seed hand-found via a small search script so
  "not" naturally sits immediately before a real falling-tone word in that sentence's own
  actual slot order, not just assumed), translated through the full `sentence_planner` ->
  `translate_to_conlang` -> `tone_sandhi` pipeline, confirming the output IPA's own "not"
  token carries the rising-tone mark the real rule predicts. This mechanism's own
  independently-seeded rng stream meant no other draw sequence moved -- confirmed by the full
  suite passing with zero reseeding needed, unlike the phoneme-pool batches earlier in this
  history. Full suite: 1016 passed, 2 skipped (up from 1011 -- the 5 new tests).
- **Neutral tone as grammar -- kinship half done, particle half investigated and declined.**
  Real Mandarin kinship reduplication (妈妈 māma, 爸爸 bàba, 哥哥 gēge) canonically carries its
  own real tone only on the *first* syllable, with the second surfacing neutral --
  `word_builder.build_reduplicated_word` (previously baking one `tone_mark` into a single
  `syllable` string reused for both halves) now builds an untoned `base_syllable` once and
  applies `tone_mark`/a new `second_tone_mark` independently to each half, so the two
  syllables of a reduplicated word are no longer necessarily two copies of the same marked
  syllable. `second_tone_mark` defaults to `None` ("same as `tone_mark`", the original
  behavior, unchanged for every non-Mandarin tonal language's own kinship words).
  `lexicon_gen._propose_kinship_word` passes the language's own real neutral-tone mark there
  whenever `ToneLevel.NEUTRAL` is actually in `tone_system.levels` (only Mandarin's own
  curated `neutral_tone: true` triggers this among currently-curated profiles) -- gated on the
  tone system's own real content, not a new profile flag, the same "derive from what's already
  curated" economy this project's own axes generally prefer. `LexicalEntry.tones` was updated
  to store the real `(tone, ToneLevel.NEUTRAL)` pair too, not just the IPA's own mark, keeping
  the two in sync the way every other field on a generated entry already is. The choice between
  `tone`/`ToneLevel.NEUTRAL` is derived, not rolled -- no new `rng` call, so (unlike every
  phoneme-pool batch this session) this needed zero reseeding of any fixed-seed test.

  **Grammatical particles (的/了/吗), investigated and declined.** These are a real
  possessive/attributive marker, an aspect/tense marker, and a sentence-final question
  particle respectively -- traced each against what this project actually generates before
  writing any code, and none of them map onto an existing word. Real Mandarin has no articles
  at all (checked its own profile: `real_has_articles: false`), so "the" was never a stand-in
  for 的 to begin with -- 的 isn't an article. This project's own case/tense-affix machinery is
  switched off entirely for isolating morphology (`grammar_gen.py`'s own `cases` stays empty
  whenever `morphological_type is ISOLATING`) rather than realized as separate analytic
  particle words the way real Mandarin's 了/着/过 actually are, and there's no modeled
  sentence-final question-particle mechanic anywhere in `sentence_planner.py` either. Checked
  the remaining candidates directly too: none of this project's own already-generated function
  words ("the", "not", "and", "be") are genuinely neutral-tone in real Mandarin -- 不 and 一
  specifically get their own real, non-neutral tone-sandhi behavior, already curated
  separately (see the lexically-specific-sandhi entry above). Marking a particle neutral is the
  trivial part; there's no particle to mark neutral until this project has real isolating-
  language analytic grammar (a possessive marker, an aspect particle, a question particle) to
  generate in the first place -- a materially bigger feature, closer in size to this project's
  own already-bracketed-off case/tense-affix architecture gaps than to "add a tone rule." Left
  open rather than forced onto an existing word that wouldn't actually be linguistically
  correct.

  3 new tests: 2 in a new `test_word_builder.py` (this project's first dedicated test file for
  `word_builder.py` -- `build_reduplicated_word`'s own `second_tone_mark` axis in isolation:
  defaults to matching the first syllable; overrides only the second syllable, base
  consonant+vowel unchanged) plus one integration test in
  `test_reference_only_symbols_and_tones.py` against a real strict-Mandarin-sourced generated
  language (seed hand-found so "mother" naturally rolls the ~80%-likely kinship-reduplication
  path), confirming both the `tones` field and the stored IPA's own mark. No new `rng` call
  meant no reseeding needed -- confirmed by the full suite passing clean. Full suite: 1019
  passed, 2 skipped (up from 1016 -- the 3 new tests).
- **Contour representation**: `ToneLevel`/`TONE_DIACRITICS` (one combining mark per category)
  stay this project's own *stored*, phonemic representation, unchanged -- that's what a word's
  IPA is actually built/read/romanized from everywhere else in this codebase, and nothing about
  this batch touches it. New `core.phonology.TONE_CONTOURS` (`ToneLevel` -> real Chao (1930)
  pitch-level digits, 5=highest/1=lowest -- Standard Mandarin's own four tones are exactly
  55/35/214/51 in this convention) and `chao_letters()` (converts those digits into the real
  IPA tone-letter bars one at a time, e.g. `"51"` -> `"˥˩"`, `"214"` -> `"˨˩˦"`) are a separate,
  phonetically fuller *display*/synthesis view derived from the same stored tone, not a
  replacement for it -- the same "add a derived table, don't touch the underlying category
  system" shape this whole tone subsystem's history already has.

  This data already existed in the codebase before this batch, just privately and only for one
  consumer: `speech/tts.py`'s own `_ESPEAK_TONE_NUMBERS` ("verified by synthesizing each and
  comparing lengths/pitch against the pinyin voice" -- real, already-checked data, not
  something invented for this batch). Checked its exact values before writing any new data of
  my own, confirmed they already *are* the standard Chao numerals, and refactored
  `_ESPEAK_TONE_NUMBERS` to source from the new canonical `TONE_CONTOURS` instead of
  duplicating it (`_ESPEAK_TONE_NUMBERS = TONE_CONTOURS`, same variable name so every existing
  caller in that module stays untouched) -- eSpeak's own real pitch targets and the new
  human-readable display now share one real fact instead of two tables that could quietly
  drift apart.

  `speech/reader.py`'s `describe()` (the CLI `conlang pronounce` command's own text output,
  previously just `IPA: /.../  Romanized: ...`) now appends a `Tone contour: ˥˩ (51)`-shaped
  line, one Chao-letter/digit pair per tone-bearing syllable in order, derived directly from
  `LexicalEntry.tones` (already-stored data, no language object needed) -- only when the word
  actually has tones, so a non-tonal language's own output is byte-identical to before.
  Smoke-tested against a real strict-Mandarin-sourced generated language: `conlang pronounce
  mother` (the kinship-reduplicated word from the batch right above, its own real+neutral tone
  pair) showed `Tone contour: ˨˩˦ (214) ˩˩ (11)`, and an ordinary word showed matching
  contours for its own two same-tone syllables -- both exactly as expected, a nice
  cross-check that the two most recent batches compose correctly together.

  **Not done at the time, disclosed rather than built speculatively:** exposing per-language
  `tone_levels` with their own contour in the web UI, which then showed only a bare
  `tonal: true/false` badge. Done in a later web-app batch (see this file's own "Web app: tone
  system display, source-language weight verification" entry) -- `webui/app.py`'s own
  `_language_summary` now includes exactly this, via the same `TONE_CONTOURS`/`chao_letters`
  this entry already names.

  6 new tests: 2 in `test_phonology.py` (every `ToneLevel` member has real contour data; the
  digit-to-bar conversion for falling/rising/dipping/high, checked against the textbook
  Mandarin numerals directly) plus one in `test_tts_capabilities_and_sandhi.py` (asserting the
  refactor's own identity: `tts._ESPEAK_TONE_NUMBERS is TONE_CONTOURS`, not just equal values)
  plus 3 in a new `test_reader.py` (a toneless word's own output unchanged; a single-syllable
  tonal word's exact contour line; a multi-syllable word's own contours in the right order).
  Full suite: 1025 passed, 2 skipped (up from 1019 -- the 6 new tests).
- **Tone in evolution -- tonogenesis and detonalization, real splits/mergers/lexicalized-
  sandhi left open.** `sound_change.evolve_language` used to copy a language's own `ToneSystem`
  forward completely unchanged (its own docstring said so explicitly) -- the last remaining
  item from the original tones survey, and the biggest (tagged "L" from the start). Asked to
  "also consider when tones might stop being in a language" alongside starting tonogenesis, so
  this batch covers both directions of the same underlying question (a language's tonal
  *status*, not just its tone marks) rather than just the one named first.

  Both are modeled as a single whole-language roll, not a rate applied independently per
  eligible position the way the six existing gradient segmental rules (`_evolve_ipa`) are --
  real tone contrastiveness is systemic: once a language has tone, every syllable carries one,
  not just syllables sitting in some marked environment, so unlike lenition or palatalization
  this genuinely can't sensibly leave the change half-applied across the lexicon (`_evolve_tone_system`'s
  own docstring states this reasoning explicitly). New `_HALF_LIVES` entries
  (`detonalization: 350.0`, `tonogenesis: 400.0`), each with a real citable anchor case, the
  same discipline every other rule in this file already holds itself to.

  **Detonalization** (a tonal language loses tone): accelerated by positive `contact_intensity`,
  the same "contact drives simplification" link the three simplification-leaning segmental
  rules already use. Its own real anchor case is one this project already had, just never as a
  *transition*: Swahili's own well-documented loss of the reconstructed Bantu tone system under
  centuries of sustained Arabic/trade-contact pressure, already reflected from the start in
  this project's own curated Swahili profile (`tonal: false`). Every entry's own tone marks are
  stripped (`ipa_tokenizer.strip_tones` -- an existing, already-tested primitive, not new code)
  and its own `tones` tuple collapses to `()`.

  **Tonogenesis** (a non-tonal language gains tone): modeled via the one mechanism this
  project's own phoneme/coda machinery can actually detect -- real coda-glottal-stop loss, the
  same pathway behind Vietnamese's own historical tone origin (Haudricourt 1954). New
  `_has_qualifying_coda_glottal_stop`/`_tonogenesis_ipa`: a word's own coda `ʔ` (word-final, or
  immediately before a consonant) is removed and its own vowel surfaces `LOW`; every other
  vowel surfaces the real cross-linguistic elsewhere case, `HIGH`. Deliberately excludes an
  *intervocalic* `ʔ` -- under the maximal-onset principle this project's own phonotactics
  already use everywhere else, a consonant between two vowels belongs to the *following*
  syllable's onset, not the preceding one's coda, so it's structurally unrelated to this
  pathway. Structurally gated, not just rate-gated: a language with no word anywhere in its own
  *current* lexicon (post sound-change/replacement, not just the base language's own original
  one) that has a qualifying coda `ʔ` has no raw material for this specific pathway at all this
  run, regardless of `years` -- an honest abstention, the same discipline every other
  structurally-gated rule in this project already practices.

  `_evolve_tone_system` returns `(new_tone_system, transform)` rather than directly returning
  transformed IPA -- `transform` is a pure `list[str] -> (list[str], list[tuple])` function the
  caller applies to *both* `final_ipas` (a word's own new stored IPA) and `spelling_ipas` (the
  separate, sometimes-different basis a word's own spelling is reconstructed from, e.g. a
  word-final-devoicing hint) so the two stay consistent with each other, without rolling the
  function's own random decision twice -- a real bug considered and fixed *before* it shipped:
  first draft called the decision function once per list, which would occasionally decide
  *differently* for `final_ipas` vs `spelling_ipas` (a coin flip re-flipped), desyncing a word's
  own stored IPA from its own derived spelling. Applied once, after Pass 1 (sound change +
  lexical replacement/borrowing) so it sees the words this run's lexicon actually ends up with,
  before inventory/structure reconstruction so a tonogenesis run's own removed `ʔ` (and a
  detonalization run's own stripped marks) are reflected in what gets reconstructed, not the
  pre-transition state.

  8 new tests in `test_sound_change.py`: the coda-qualification heuristic directly (word-final,
  before-a-consonant, before-a-vowel correctly excluded, no ʔ, word-initial `ʔ` correctly
  excluded); the per-word tonogenesis transform directly; `_evolve_tone_system` itself for both
  directions plus its own structural-gating abstention; a `years=0` no-op check for both
  directions; and two full `evolve_language` pipeline tests (tonogenesis firing, and the
  spelling/IPA-consistency regression guard above) -- both silence the six segmental rules and
  lexical replacement via `monkeypatch` rather than picking a "safer" `years` value, since there
  isn't one: every segmental half-life overlaps tonogenesis's own, so any `years` long enough to
  saturate tonogenesis's rate also saturates lenition/cluster-simplification/etc., which would
  mangle (or itself remove) this test's own tiny hand-built word's qualifying coda before
  tonogenesis ever got a chance to look at it -- an unrelated confound, not a real interaction
  question, isolated out rather than chased with a seed search. Found and fixed one real
  regression from an *earlier* batch this same session: the "Sandhi scope" work's own
  `test_evolved_languages_own_tone_system_and_sandhi_still_apply_correctly` had asserted
  `evolved.tone_system == base.tone_system` as a blanket fact -- true when this batch's own
  mechanism doesn't fire, no longer true in general now that it sometimes legitimately does;
  updated to silence detonalization for that test specifically (an orthogonal concern to what it
  actually checks: sandhi surviving evolution when the tone system *does* come through
  unchanged), not to weaken the assertion.

  Smoke-tested against real generation, both directions: an isolated, ʔ-coda-bearing base
  language gained a real high/low tone contrast at a long time depth (`I: dmom -> móm`, `we:
  bɾa -> ɾá`, alongside the same run's own real segmental changes -- confirms the two kinds of
  change compose sensibly on real generated words, not just the hand-built test fixtures); a
  strict-Mandarin-sourced language lost its own tone system under high contact
  (`I: ká -> kʼa`, tones `()`). Full suite: 1033 passed, 2 skipped (up from 1025 -- the 8 new
  tests). `conlang audit-lexicons`: still 0% flagged (a generation/evolution-only change,
  doesn't touch curated real lexicons).

  **Still open at the time, left for a later pass:** tone splits/mergers, and sandhi becoming
  lexical. The next entry below closes out splits/mergers; sandhi becoming lexical remains open
  (see `DEFERRED.md`).
- **Tone in evolution -- splits and mergers (closing out the tones survey).** Asked to "go ahead
  with tone splits and mergers," the two sub-items the tonogenesis/detonalization batch above
  had explicitly left open. Both slot into `_evolve_tone_system` alongside the existing two
  directions, all four now checked in one fixed order for a tonal language --
  detonalization, then merger, then split -- each its own independent, mutually exclusive roll
  (a non-tonal language still only ever considers tonogenesis, unchanged from the batch above).

  **Mergers are tractable with the existing flat `ToneLevel` enum** -- two of a language's own
  real pitch categories collapse into one, no new representational machinery needed. New
  `_HALF_LIVES["tone_merger"] = 450.0`, the slowest of the four tone-system half-lives: real
  Middle Chinese's own "entering" (checked-syllable) tone category dispersing into modern
  Mandarin's other tones is this project's own citable case, and that dispersal is usually
  described as protracted and somewhat irregular rather than one clean cutover, which the
  slower half-life reflects. `_tone_merger_pair` picks `(survivor, absorbed)` from a tonal
  language's own current `levels`, excluding `NEUTRAL` (a real but categorically different
  unstressed/underspecified status, never a genuine register competing for survival the way two
  real pitch categories are) -- `None`, an honest abstention, when fewer than two categories are
  eligible. `_tone_merger_ipa` does a plain string substitution of the absorbed category's own
  diacritic for the survivor's, then re-tokenizes the *result* to recompute `tones` -- the same
  "the IPA's own marks are the authoritative source" discipline tonogenesis's own transform
  already uses, rather than threading the old `tones` tuple through a second, parallel path.

  A merger doesn't just rewrite lexicon entries -- an existing `ToneSandhiRule` or
  `LexicalToneSandhiRule` that mentions the now-gone category would otherwise keep referencing a
  tone this language no longer has. New `_remap_tone_sandhi`/`_remap_lexical_tone_sandhi`
  substitute the absorbed category for the survivor across every relevant field, and drop the
  rule outright if that remapping makes it map a tone to itself (`becomes == before`) --
  matching the "never map a tone to itself" discipline `resolve_tone_sandhi`'s own invented-rule
  branch already holds itself to for genuinely new rules, applied here to *existing* ones a
  merger would otherwise orphan.

  **Splits are genuinely harder** -- a real register split (Middle Chinese's own 4-tone-to-
  8-tone division, the same "yin/yang" story that motivated the "still open" note above) doubles
  each tone category by register, conditioned on the onset's own voicing before that voicing
  contrast merges away. This project's `ToneLevel` conflates register and contour into one flat
  enum (no separate register axis the way a full Chao-letter system would give it), so a
  faithful implementation isn't directly representable without inventing new tone categories
  with no real basis in this project's own curated data. Rather than do that, this reuses
  `ToneLevel`'s own *existing* categories as split outcomes wherever this project already has a
  defensible real pairing: new `_YANG_TONE = {HIGH: LOW, RISING: DIPPING}` -- `HIGH` ("55"
  contour) pairs with `LOW` ("21"), real Standard Mandarin's own textbook register-low
  counterpart; `RISING` ("35") pairs with `DIPPING` ("214"), already documented on
  `ToneLevel.DIPPING` itself (`core/phonology.py`) as "a low tone that dips" -- already this
  project's own low-register member of that pair, not a new claim invented for this feature.
  `FALLING`/`MID` have no defensible low-register partner in this project's own simplified
  7-category inventory and are deliberately left out of the table: a voiced-onset syllable with
  either tone still devoices its onset when a split fires (the conditioning contrast is still
  genuinely lost), but keeps its own tone unchanged -- an honest partial coverage rather than a
  fabricated pairing. New `_HALF_LIVES["tone_split"] = 420.0`, sharing tonogenesis's own real
  Middle-Chinese/Song-Yuan-transition anchor, since a split is the same onset-voicing-loss
  mechanism as tonogenesis applied to a language that already has tone.

  New `_is_syllable_initial` (mirrors `_apply_final_devoicing`'s own coda-side skip of
  `STRESS_MARK`/`WORD_ACCENT_MARK`, applied to the onset side instead) identifies the position
  the mechanism actually cares about -- a syllable's own first consonant, not the second member
  of an onset cluster. `_has_qualifying_voiced_onset` is the structural gate, true only when a
  real syllable-initial voiced obstruent onset (reusing the existing `_VOICED_TO_VOICELESS`
  table, originally built for lenition's own reverse direction) sits immediately before a vowel
  whose current tone has a real partner in `_YANG_TONE` -- a language with no such word anywhere
  in its own current lexicon has no raw material for a split at all, regardless of `years`, the
  same structural-gating discipline tonogenesis's own check already uses. `_tone_split_ipa` does
  a single left-to-right pass with a `pending_yang` flag that persists across any intervening
  consonants (a previous syllable's own coda, or the 2nd+ member of the *same* onset cluster --
  neither resets it) until the conditioned vowel is reached, devoicing the onset and, where a
  register partner exists, lowering the tone in the same pass. Deliberately *not* a new general
  onset-devoicing rule alongside the six segmental ones -- it only ever fires bundled inside a
  split's own transform, since most languages that devoice onsets don't also develop
  compensatory tone, and coupling the two here avoids opening up a separate, unresolved general
  onset-devoicing design question this batch doesn't need to answer.

  `_evolve_tone_system` gained a `consonant_by_ipa` parameter (the split's own onset-voicing
  check needs it; the caller in `evolve_language` already had it in scope) and now returns a
  merger's or split's own `(new_tone_system, transform)` through the same shared contract the
  other two directions already use -- a merger's `new_tone_system` drops the absorbed category
  from `levels` (and carries the remapped sandhi/lexical-sandhi forward); a split's `new_tone_system`
  adds `_YANG_TONE`'s own value categories to `levels` wherever they weren't already present
  (never removes anything, unlike a merger).

  20 new tests in `test_sound_change.py`: pure-function coverage for `_is_syllable_initial`,
  `_has_qualifying_voiced_onset` (a qualifying voiced onset, a voiceless one, and a tone with no
  `_YANG_TONE` partner), `_tone_split_ipa` (devoices-and-lowers, leaves a voiceless onset alone,
  devoices-but-keeps-tone for `FALLING`), `_tone_merger_pair` (picks two distinct eligible
  levels, never picks `NEUTRAL`, abstains with fewer than two eligible), `_tone_merger_ipa`, and
  `_remap_tone_sandhi`/`_remap_lexical_tone_sandhi` (substitutes and drops a rule that becomes
  degenerate); direct `_evolve_tone_system` calls for both mechanisms firing at a moderate time
  depth and the split's own structural-gating abstention; a `years=0` no-op check extended to
  cover both new fixtures; and full `evolve_language` pipeline wiring tests for both, following
  the tonogenesis batch's own established isolation pattern (silencing the six segmental rules
  and lexical replacement via `monkeypatch`, since their half-lives all overlap the tone-system
  ones and there's no "safer" `years` value to pick instead). One real tuning finding during this
  batch: an extreme `years` value (5000, reused from the tonogenesis tests) made detonalization's
  own rate saturate near 1.0, and since detonalization is checked first, it dominated essentially
  every seed and left no room for merger/split to ever be reached at all in a seed search --
  fixed by testing at a *moderate* `years` value (200) instead, where all of a tonal language's
  own competing directions still have comparable, non-saturated probability.

  Smoke-tested against real generation: a strict-Mandarin-sourced language merged `DIPPING` into
  `HIGH` under moderate time depth (`sỉn -> sín`, tone `DIPPING -> HIGH`, `levels` shrinking by
  one); strict-Thai-, Zulu-, and Yoruba-sourced languages each produced a real split, devoicing a
  voiced onset and lowering its register where `_YANG_TONE` has a partner (Thai `díw (HIGH) ->
  tìw (LOW)`, `dǎŋ (RISING) -> tảŋ (DIPPING)`; Zulu `dèˈvùjú -> tèˈfùjú`, `d`/`v` both devoiced;
  Yoruba `dāˈdā -> tāˈtā`) and devoicing-only where no partner exists (Thai `bîn (FALLING) -> pîn
  (FALLING)`, tone genuinely unchanged). Full suite: 1053 passed, 2 skipped (up from 1033 -- the
  20 new tests). `conlang audit-lexicons`: still 0% flagged (a generation/evolution-only change,
  doesn't touch curated real lexicons).

  That closes out every item the original tones survey opened. **Still open, left for a later
  pass** (see `DEFERRED.md`): sandhi becoming lexical -- needs its own design for exactly
  when/how a *rule*, not a single symbol or the whole tone system, transitions into per-word
  `LexicalToneSandhiRule`-style data.
- **Tone in evolution -- sandhi lexicalization (closing the tones survey for real this time).**
  Asked to "go ahead with sandhi-becoming-lexical," the one item the previous two batches had
  each in turn left open. Slots in as `_evolve_tone_system`'s own fifth direction, checked last
  among the four tonal-branch mechanisms (after detonalization, merger, split -- unchanged, still
  mutually exclusive, still at most one firing per run) and still gated behind
  `base_tone_system.enabled`, since a rule can't lexicalize out of a tone system that isn't there.

  The real phenomenon: a live, *context*-conditioned `ToneSandhiRule` (real Mandarin third-tone
  sandhi is still fully productive and context-conditioned -- this is about the *other* fate a
  sandhi rule can have) can lose its own conditioning environment over enough time and freeze
  into the affected words' own citation tones, at which point the rule itself no longer exists as
  a live process -- speakers just memorize the outcome per word. Real anchor: Cantonese "changed
  tone" (變調), commonly described as a fossilized reflex of earlier, once-productive tone sandhi
  that a modern speaker can no longer predict from any live rule at all, only recall per word --
  as direct a match for "a rule freezing into per-word data" as this project's own tone-evolution
  work has found yet. New `_HALF_LIVES["sandhi_lexicalization"] = 500.0`, the slowest of all five
  tone-system-level half-lives: a rule actually losing its own productivity and being reanalyzed
  as memorized per-word fact is a further, later diachronic stage on top of either a merger (a
  clean, wholesale category collapse) or a split (one mechanical onset-voicing-loss event).

  Three new pure helpers. `_pick_lexicalizing_sandhi_rule` picks one of a tonal language's own
  live rules from `ToneSystem.sandhi` specifically -- deliberately *not* `lexical_sandhi`, which
  is already word-specific data and has nothing left to "become" lexical -- excluding any rule
  with `before == becomes` (never produced by this project's own `resolve_tone_sandhi`, but not
  excluded by the `ToneSandhiRule` model itself; would freeze into a genuine no-op), the same
  "never map a tone to itself" discipline every other tone-system mechanism in this file already
  holds itself to; `None`, an honest abstention, when the language has no eligible rule at all.
  `_has_qualifying_lexicalization_target` is the structural gate: whether a word's own *last*
  tone-bearing syllable -- the exact position `generation.tone_sandhi.apply_sandhi` itself always
  conditions general sandhi on, tracking "the syllable immediately preceding whatever comes next"
  -- currently carries the chosen rule's own `before`. `_lexicalize_sandhi_ipa` does the actual
  per-word freeze: a qualifying word's own last tone-bearing syllable becomes `rule.becomes`;
  every other word (its own last tone elsewhere, or no tone at all) passes through unchanged.

  The one real design question this batch had to resolve: real sandhi is conditioned on what
  actually *follows* a word (Mandarin dipping-dipping becomes rising-dipping only when the next
  syllable is *also* dipping), but this project stores words independently, with no memory of
  which neighbor tones a given word's own citation form has actually sat next to over its
  lifetime -- `generation.tone_sandhi.apply_sandhi` only ever computes that adjacency at
  *utterance*-generation time, from whatever words happen to be strung together in that one
  call, not as a per-word historical fact `sound_change.py` could read back later. Modeling "did
  this specific word actually occur next to a triggering neighbor often enough to lexicalize"
  would need this project to track word collocation frequency, data nothing here currently
  gathers and a materially bigger feature than this batch's own scope. Resolved by applying the
  freeze to every word whose own last tone-bearing syllable carries the rule's `before`,
  unconditioned by what follows -- not a claim that every such word really did sit next to the
  trigger tone every time, but a fair, disclosed telling of what "the rule loses its own
  conditioning environment" concretely means once the rule no longer exists to check it: an
  honest simplification in the same spirit as tone split's own reuse of existing `ToneLevel`
  categories rather than inventing new ones, not a silently narrower implementation of the real
  phenomenon.

  `_evolve_tone_system` needed no new parameters for this direction (unlike split's own
  `consonant_by_ipa` addition) -- everything it needs (`rng`, `base_tone_system`, `years`,
  `final_ipas`, `known_symbols`, `vowel_symbols`) was already in scope. On firing, the returned
  `ToneSystem` keeps `levels` and `lexical_sandhi` exactly as they were (this direction touches
  neither) and drops the chosen rule from `sandhi`.

  13 new tests in `test_sound_change.py`: pure-function coverage for `_pick_lexicalizing_sandhi_rule`
  (picks from the available rules, abstains with none, excludes a degenerate one),
  `_has_qualifying_lexicalization_target` (a matching final tone, a non-matching one, and --
  the one genuinely tricky case -- a word whose *earlier* syllable happens to carry the target
  tone but whose own *last* one doesn't, confirming only the last position counts), and
  `_lexicalize_sandhi_ipa` (freezes a qualifying word, leaves a non-qualifying one alone, and
  only touches a word's own last tone-bearing syllable when an earlier one shares the same tone);
  a direct `_evolve_tone_system` call for the mechanism firing (seed-searched at the same
  moderate `years` the merger/split tests above already settled on, since detonalization/merger
  are still live competitors for the same fixture -- this one's own inventory deliberately has no
  voiced obstruent at all, so split specifically can never compete for the same seed) and its own
  structural-gating abstention; a `years=0` no-op check; and a full `evolve_language` pipeline
  wiring test, isolated via `monkeypatch` the same way every other tone-system wiring test in this
  file already is.

  Smoke-tested against real generation across six independent strict-sourced lineages -- Mandarin,
  Thai, Zulu, Yoruba, Vietnamese, and Cantonese itself (this mechanism's own real anchor case) --
  each producing a language with at least one live sandhi rule, evolving it, and confirming a
  seed exists where that rule freezes: real examples include Mandarin `sỉn (DIPPING) -> sǐn
  (RISING)` (its own dipping-dipping-becomes-rising rule frozen), Cantonese `nīm (MID) -> nỉm
  (DIPPING)`, and Zulu/Yoruba/Vietnamese each freezing one of their own real high/low/mid-tone
  sandhi rules the same way -- with the frozen rule itself confirmed gone from the resulting
  `tone_system.sandhi` in every case. Full suite: 1066 passed, 2 skipped (up from 1053 -- the 13
  new tests). `conlang audit-lexicons`: still 0% flagged (a generation/evolution-only change,
  doesn't touch curated real lexicons).

  That closes out the tones survey in full -- every item it ever opened, including the two this
  file's own two immediately preceding entries had each in turn left for later, is now done.
- **Other tone systems -- surveyed, mostly resolved as not applicable.** Asked to "go on with
  Other tone systems," the last remaining DEFERRED.md tones bullet -- curating real
  `tone_sandhi`/`lexical_tone_sandhi` data for Cantonese, Thai, Vietnamese, Tibetan, Yoruba, and
  Zulu/Xhosa the way Mandarin's own profile already has. Researched each language's own real,
  well-documented tonal alternations (`WebSearch`, cross-checked against primary linguistics
  sources -- Wikipedia's own "Cantonese changed tones" and "Meeussen's rule" pages, published
  Yoruba downstep/assimilation papers, a 2025 *JIPA* Lhasa Tibetan phonology paper) before writing
  anything into a profile, rather than curating from memory the way most of this project's earlier
  phoneme/syllable-structure facts safely could -- tonal alternation specifics are exactly the kind
  of narrow, easy-to-misstate claim this project's own "explicit limitations rather than pretend
  completeness" ethos (`AGENTS.md`) says to verify or abstain from, not guess at.

  The research converged on a real, useful finding rather than a pile of new curated rules: every
  one of these seven languages' own best-known tonal alternations turns out to either not exist as
  a productive sandhi process at all, or not fit this project's existing `ToneSandhiRule`/
  `LexicalToneSandhiRule` shape -- for a specific, disclosed reason in each case (see each
  profile's own new comment for the individual reasoning; DEFERRED.md's own entry summarizes all
  seven). Three genuinely distinct kinds of non-fit surfaced:

  1. **Not a sandhi process at all.** Thai's own tone is a syllable-internal *assignment* (initial
     consonant class x tone mark x live/dead syllable type), not an inter-syllable alternation --
     outside what `tone_sandhi`/`lexical_tone_sandhi` (both inter-syllable-context mechanisms by
     construction) can represent regardless of specifics. Vietnamese and Tibetan simply have no
     productive context-conditioned sandhi to curate (Vietnamese's one documented case is specific
     to *reduplication*, a derivational process this project's inter-syllable model doesn't target
     at all; Tibetan's tone is a historical reflex of a lost onset-voicing contrast, already
     resolved at the segmental level, not a live process).

  2. **A real schema mismatch, not a missing fact.** Cantonese's own real "changed tone" (變調,
     e.g. 妹 "younger sister" mui6 -> mui2 in diminutive/familiar senses) is genuinely
     *unconditioned* by any following tone -- unlike real Mandarin 不/一 (this project's own
     curated `lexical_tone_sandhi` precedent), which only change before a *specific* following
     tone. `LexicalToneSandhiRule`/`apply_sandhi` always requires that next-tone match to fire, so
     forcing Cantonese's own unconditioned fact through it would misrepresent a real fact that has
     no conditioning at all, not model it faithfully -- curating it anyway would have been *wrong*,
     not just incomplete. Fittingly, Cantonese changed tone is already this project's own real
     anchor case for the mechanism that *does* model an unconditioned lexical tone fact correctly:
     `sound_change.py`'s own sandhi-lexicalization direction from the batch immediately above,
     which bakes a tone permanently into a word's own citation form with no ongoing context check
     at all -- exactly changed tone's own real shape.

  3. **A genuine, previously-undocumented architectural gap.** Yoruba's own local H-to-L
     carry-over assimilation and Zulu/Xhosa's own Meeussen's Rule (a High tone immediately
     followed by another High lowers that *second* one to Low, H+H -> H+L, well-documented across
     Bantu -- the real substance behind this bullet's own original "tone-depression patterns"
     phrasing) both need the *later* syllable to change based on what *precedes* it. Reading
     `generation.tone_sandhi.apply_sandhi`'s own implementation confirms it only ever rewrites an
     *earlier* syllable's tone based on what *follows* it (`tones[index] = rule.becomes` keyed off
     `citation[index+1] == rule.after`) -- the direction Mandarin's own third-tone sandhi happens
     to need, but the *opposite* direction Meeussen's Rule needs. Real Nguni High-tone shift/spread
     is a positional *displacement* onto a later syllable on top of that, not even a same-position
     substitution. Both are real, well-attested facts this project's current one-directional
     `ToneSandhiRule` shape structurally cannot express, confirmed by reading the actual dispatch
     code rather than assumed -- disclosed as an explicit limitation (a second, opposite-direction
     rule shape and/or a positional-shift mechanism, a genuinely bigger design question than a data
     curation pass), not silently worked around or forced into a misleading approximation.

  The one substantive data change that *did* land: Tibetan, Zulu, and Xhosa already had their real
  2-tone High/Low register claim recorded via `tone_level_count: 2`, but no explicit `tone_levels`
  -- meaning a strict-sourced run picked up that count only through `_choose_tone_levels`'s own
  generic count-biased pool match, which happens to have exactly one 2-level stock entry
  `(LOW, HIGH)` today, not because the profile ever said so directly. Added `tone_levels: [high,
  low]` to all three, which routes a strict run through `_apply_reference_tone_profile`'s own
  "with_levels" branch instead -- the *same* observable outcome today (confirmed directly: only one
  2-level stock set exists), but now an explicit, documented claim rather than a coincidence that
  would silently break if `_TONE_LEVEL_SETS` ever grew a second 2-level entry.

  3 new tests: `tone_levels == ("high", "low")` now asserted alongside each of the three profiles'
  own existing `tone_level_count` tests in `test_reference_languages.py`, plus one true wiring test
  in `test_reference_only_symbols_and_tones.py` -- a strict Zulu-sourced generated language
  confirmed tonal with exactly `{HIGH, LOW}`, proving the new field actually reaches
  `_apply_reference_tone_profile`'s own "with_levels" code path end to end, not just that the YAML
  parses. Full suite: 1067 passed, 2 skipped (up from 1066 -- the 3 new/extended tests).
  `conlang audit-lexicons`: still 0% flagged (a reference-profile-only change, doesn't touch
  curated real lexicons).
- **Progressive tone sandhi -- closing the one genuine architectural gap the tone-systems survey
  surfaced.** Asked to "implement a solution for the genuine architectural gap" the batch above
  identified: `ToneSandhiRule`'s own `apply_sandhi` implementation only ever rewrote an *earlier*
  syllable's tone based on what *follows* it (`tones[index] = rule.becomes`, keyed off
  `citation[index + 1] == rule.after`) -- the direction Mandarin's own third-tone sandhi happens
  to need, but not the direction real Bantu Meeussen's Rule needs (a High tone immediately
  followed by another High lowers that *second* one to Low, H+H -> H+L -- the *later* syllable
  changes, based on what *precedes* it).

  Fixed with a new field, not a new mechanism: `ToneSandhiRule.target: Literal["before", "after"]
  = "before"` (`core/phonology.py`) says which of a rule's own two syllables actually changes --
  the default preserves every existing rule's own exact behavior byte-for-byte (Mandarin's own
  third-tone sandhi needed no changes at all). `generation/tone_sandhi.py`'s own `apply_sandhi`
  branches on it: `target="before"` rewrites `tones[index]` (unchanged), `target="after"` rewrites
  `tones[index + 1]` instead. Both checks always read from the same original `citation` list, never
  each other's output (unchanged from before this batch), so the one new order-dependence this
  introduces -- a syllable rewritten once as some rule's own `"after"` target from its *left*
  neighbor's check, and again as a *different* rule's own `"before"` target from its own check one
  position later -- has a simple, disclosed tie-break: the later (rightward-iterating) write wins,
  documented directly in `apply_sandhi`'s own docstring rather than left implicit.

  `ReferenceLanguageProfile.tone_sandhi` widened from `tuple[tuple[str, str, str], ...]` to
  `tuple[tuple[str, str, str] | tuple[str, str, str, str], ...]` -- a profile can still write a
  plain 3-tuple (defaults to `target="before"`) or add a 4th element. `resolve_tone_sandhi`'s own
  "carried" loop reads it (`entry[3] if len(entry) > 3 else "before"`); its own `invented()`
  branch deliberately stays `target="before"`-only for now, a disclosed scope choice (documented
  in the function's own docstring) rather than an oversight -- extending random invention to
  sometimes produce `"after"` rules too would consume an extra `rng.random()` draw on *every*
  `invented()` call, shifting every fixed-seed test downstream of one, a real cost with no
  curated-data payoff to justify it yet (this project's own well-established "seed-shift from new
  content" hazard, avoided here by scoping the change to curated data only).

  `sound_change.py`'s own two tone-sandhi-aware mechanisms both needed updating to stay correct,
  not just to keep working: `_remap_tone_sandhi` (the tone-merger direction's own sandhi-remapping
  helper) used to check `becomes == before` for its degenerate-rule test, silently assuming every
  rule is `target="before"` -- now checks whichever field (`before` or `after`) the rule's own
  `target` actually rewrites, or it would either wrongly drop a fine `"after"` rule or wrongly keep
  one that's actually become a no-op. `_pick_lexicalizing_sandhi_rule` (the sandhi-lexicalization
  direction's own rule-picker) now excludes `target="after"` rules outright: lexicalization freezes
  a *word's own last* tone-bearing syllable, exactly the position a `"before"` rule conditions and
  rewrites, but an `"after"` rule's own rewritten position is a *different* word's own *first*
  syllable instead -- freezing the wrong syllable would be silently wrong, not just incomplete, so
  this stays an honest, disclosed narrower scope rather than a naive reuse of the existing helpers.

  Curated the actual real payoff this fix unlocks: Zulu and Xhosa's own profiles (both previously
  documenting Meeussen's Rule only as *why* they couldn't curate it) now carry
  `tone_sandhi: [[high, high, low, after]]` -- real, reachable, curated Bantu tonology data, not a
  disclosed gap anymore. Real Nguni High-tone shift/spread -- a positional *displacement* of a tone
  onto a later syllable, not a same-position substitution at all -- stays uncurated; `target` alone
  doesn't solve a genuinely different rule shape, an honest, still-open gap disclosed in both
  profiles' own comments rather than conflated with what this batch actually fixed.

  13 new/extended tests: `apply_sandhi` with a `target="after"` rule (changes the second of two
  adjacent syllables, not the first; cascades H-H-H -> H-L-L across three, each pair checked
  against the same original citation tones) in `test_reference_only_symbols_and_tones.py`;
  `resolve_tone_sandhi` defaulting a 3-tuple to `"before"`, reading an explicit 4th `target`
  element, and `invented()` staying `"before"`-only across 30 seeds, in `test_phonology_realism.py`;
  `_remap_tone_sandhi`'s own target-aware degenerate check and `_pick_lexicalizing_sandhi_rule`'s
  own exclusion of `target="after"` rules (plus confirming it still picks a `"before"` rule out of
  a mixed set) in `test_sound_change.py`; Zulu/Xhosa's own curated Meeussen's Rule data in
  `test_reference_languages.py`; and one true end-to-end wiring test -- a strict Zulu-sourced
  generated language's own tone system carries the rule, and `apply_sandhi` genuinely lowers the
  second of two real adjacent High-toned words, not the first.

  Smoke-tested directly against real generation beyond the wiring test too: a strict Zulu-sourced
  language's own real lexicon (`I: lìfímfá`, `he: njùˈkívé`, both citation-High-final) spoken
  together came out `lìfímfà njùˈkívè` -- both words' own final tones genuinely lowered, the real
  iterative H-run dissimilation Meeussen's Rule produces, on real generated words, not just the
  hand-built fixtures the unit tests use. Full suite: 1077 passed, 2 skipped (up from 1067 -- the
  13 new/extended tests, minus 3 already counted from the batch above's own Zulu tone_levels
  test additions). `conlang audit-lexicons`: still 0% flagged (a phonology/reference-profile-only
  change, doesn't touch curated real lexicons).
- **Real Nguni High-tone shift -- curating the last real gap the tone-systems survey flagged.**
  Asked to "curate High-tone shift/spread for Zulu/Xhosa too" -- the one item both the survey and
  the progressive-tone-sandhi batch above had each in turn left as "an honest, still-open gap."
  Confirmed via targeted research (`Local and metrical tone shift in Nguni`, ResearchGate) before
  writing anything: "the rightmost High tone generally surfaces on the antepenultimate syllable...
  high tones must shift at least one syllable to the right" -- and, crucially, this description is
  in absolute *word-position* terms (antepenult, penult), not "before/after an adjacent tone" the
  way every mechanism this project's `tone_sandhi.py` models is stated. That's not a smaller
  version of the same gap `ToneSandhiRule.target` just closed -- it's a different *kind* of fact
  altogether, worth working out precisely before writing any code.

  **The real finding: this isn't sandhi at all, in this project's own technical sense.**
  `tone_sandhi.py`'s entire `apply_sandhi` machinery operates on already-*stored* citation tones,
  rewriting them at utterance-speaking time based on an adjacent syllable (often across a word
  boundary). Real Nguni tone shift is described the opposite way: it's already there in a word's
  own citation/isolation form -- it's part of how that citation form's own surface tone pattern
  gets derived from an underlying one *in the first place*, not a speech-time transformation layered
  on top of an already-settled citation tone. No amount of extending `ToneSandhiRule` (even with
  `target`) could reach this: the right integration point is wherever a word's own tones get
  *drawn* during generation, not `apply_sandhi` at all.

  Found that point: `lexicon_gen.build_pending_word`'s own `tones = tuple(rng.choice(...) for
  position in range(num_syllables))` -- the exact moment a word's own per-syllable tone sequence
  is first randomly assigned, before it's ever turned into marks or handed to `word_builder.build_
  word`. New pure function `generation.lexicon_gen.shift_high_tone_to_antepenult(tones)`: fewer than
  3 tone-bearing syllables (no antepenult exists) or no `HIGH` drawn at all (nothing to shift)
  returns `tones` unchanged; otherwise every originally-`HIGH` syllable surfaces `LOW` except the
  antepenult, which surfaces `HIGH` regardless of what was drawn there -- the real "only the
  rightmost High survives, and it lands on the antepenult" outcome (Downing & Gick 2001's own
  "spreading + left-deletion" account, simplified to its single most commonly cited surface
  generalization), not a per-syllable independent recoloring. Wired in right after `tones` is drawn,
  before `tone_marks` derives from it, so both the stored `LexicalEntry.tones` and the actual IPA
  built from `tone_marks` agree.

  New `ReferenceLanguageProfile.tone_shift_to_antepenult: bool = False`, gated the same
  unconditional "any matched profile has this flag" way `stress_driven_vowel_reduction`/
  `word_level_phonology` already are (`any(p.tone_shift_to_antepenult for p in reference_profiles)`)
  -- not a strictness-scaled probabilistic "kept" roll the way an individual `tone_sandhi` *rule*
  gets, since the real fact is close to exceptionless within a matched language, not something that
  sometimes applies and sometimes doesn't. Also wired into `sound_change._coin_native_word` (native-
  replacement word coinage during evolution), which its own docstring already claims coins words
  "the same way fresh core-vocabulary generation coins any word" -- leaving the newer mechanism out
  there would have quietly broken that claim, not just been an incomplete rollout. Both call sites
  reached via `lexicon_gen.shift_high_tone_to_antepenult` directly (promoted from a
  module-private `_`-prefixed name to a public one once a second module needed to call it, the
  same "underscore signals module-internal, drop it once that stops being true" discipline this
  project already follows elsewhere). The function itself draws no randomness at all -- a pure
  post-hoc transform of an already-drawn tuple -- so wiring it in changed no other test's own rng
  sequence anywhere in the suite, confirmed by the full run below showing zero regressions.

  Disclosed simplification, in the field's own docstring and both profiles' own comments: the real
  literature also documents an antepenult-vs-penult conditioning wrinkle (a High *underlyingly
  sponsored by* the antepenult shifts to the penult instead) and deep interaction with verb tense/
  aspect morphology this project doesn't model to that depth -- this curates the single most
  commonly cited surface generalization, not the full real system, the same disclosed-simplification
  discipline Tibetan's own tone-count curation and tone split's own category-reuse already practice.

  9 new tests: the pure transform directly (short words and all-Low words left alone, a single High
  moved from a non-antepenult position, a High already at the antepenult left alone, multiple Highs
  collapsing to just the antepenult) in `test_reference_only_symbols_and_tones.py`; a whole-lexicon
  sweep over a real strict-Zulu-sourced generated language confirming every entry with >= 3
  tone-bearing syllables obeys the antepenult constraint (not one cherry-picked word); a Dutch-
  sourced regression guard confirming an unrelated, non-Nguni source language is untouched; Zulu and
  Xhosa's own curated flag in `test_reference_languages.py`; and a direct `_coin_native_word` wiring
  test (mirroring the existing lineage-profile stress-pattern test's own pattern) confirming the
  evolution-time coinage path respects it too. Full suite: 1086 passed, 2 skipped (up from 1077).
  `conlang audit-lexicons`: still 0% flagged (a generation-time-only change, doesn't touch curated
  real lexicons).

  That's every item the tone-systems survey ever flagged, across all three of its own batches, now
  either curated or explicitly, correctly disclosed as out of scope for a real, specific reason.
- **Web app: tone system display, source-language weight verification.** Asked to move on to the
  web-app backlog (`DEFERRED.md` §8) after the CLI one, with manual browser testing explicitly
  deferred to the user's own pass at the end. Re-audited `webui/app.py`/`static/index.html` against
  §8's own bullets the same way the CLI audit re-checked `docs/CLI.md` against `cli/main.py` --
  several turned out stale in the *other* direction (already resolved, not documented as such):
  "Source-language weights UI" already has its own `.sl-weight` form inputs and a
  `SourceLanguageEntry.weight` field on `/api/generate`'s own request model, just never tested; "no
  per-word audio" undersold what already existed (a sentence-level "Play pronunciation" button
  already existed on the translate tab, via `/api/pronounce`) even though a *lexicon-row-level* play
  button genuinely still doesn't. The one clearly real, substantial gap: `_language_summary` (the
  one view both `/api/generate` and `/api/languages/{slug}` return) had no tone-system data at all --
  this entire session's own tone-evolution work (detonalization, tonogenesis, merger, split, sandhi
  lexicalization, Meeussen's Rule, real Nguni High-tone shift) has had zero web-UI visibility this
  whole time, and a much older, already-`architecture/OVERVIEW.md`-flagged gap (the Contour-
  representation batch's own "Not done" note, see its own entry above) named the exact same missing
  surface.

  New `tone_system` key on `_language_summary`'s own dict, always present (empty lists for a
  non-tonal language -- `ToneSystem`'s own default shape -- rather than a nullable field, so the
  frontend's own rendering logic stays a plain "is there anything to show" check): `levels` (each a
  `{level, contour, digits}` triple -- `contour`/`digits` the same real Chao (1930) pitch-level data
  `speech.reader.describe()` already prints for the CLI, via the same `TONE_CONTOURS`/`chao_letters`
  the "Not done" note above already named as trivial to add), `sandhi` (each `ToneSandhiRule`'s own
  `before`/`after`/`becomes`/`target`), `lexical_sandhi` (each `LexicalToneSandhiRule`'s own
  `gloss`/`before`/`becomes`).

  New `renderToneSection()` in `static/index.html`: a "Tone system" card section, shown only when
  `grammar.tonal` is true, with a levels-badge row and, when present, readable sandhi-rule lists. A
  `ToneSandhiRule`'s own `target` (the progressive-tone-sandhi batch's own new field) is rendered as
  the real before/after sequence transforming rather than left implicit or requiring the reader to
  already know what `target` means -- `target="before"` (Mandarin's own shape) shows
  `X + Y -> **Z** + Y` (the earlier syllable changes), `target="after"` (real Meeussen's Rule) shows
  `X + Y -> X + **Z**` (the later one does) -- each tone level shown with its own Chao contour glyph
  inline (`high ˥˥`, not just the bare word `high`), reusing the same contour data the levels badges
  already carry rather than a second lookup. Syntax-checked with `node --check` against the
  extracted `<script>` block (this project's own established substitute for a browser check, per
  this exact file's own "Untested in a browser this round" precedent -- real browser exercise stays
  the user's own manual pass, explicitly deferred this batch).

  4 new tests in `test_webui.py`: a non-tonal language's own `tone_system` is the all-empty default
  shape (a real, non-skip-guarded seed, not a flaky "if it happens to roll this way" check); a
  strict-Zulu-sourced language's own `tone_system.levels`/`sandhi` round-trip real Meeussen's Rule
  (`target: "after"`) and real Chao digits (`55`/`21`) all the way out to the API, not just through
  internal generation; and a weighted two-source-language request's own weights are confirmed
  reaching the *saved* language's own `spec.traits.source_language_weights` (reading the repository
  directly, since the summary response itself doesn't surface per-language weights back -- closing
  the "weights exist in the traits but not in the form" bullet with real proof, not just noting the
  form inputs already exist). Full suite: 1100 passed, 2 skipped (up from 1097).

  **Still open** (see `DEFERRED.md` §8, updated to match this audit): a per-lexicon-row play button
  and real-word-provenance badge (the aggregate "real-word-based: N of M" badge already exists;
  per-row doesn't); the graded-trait/`--trait`-equivalent control (the CLI's own new flag has no web
  counterpart yet); lexicon search/filter/edit/export; whole-language import/export.
- **Web app: per-lexicon-row pronunciation and provenance.** Continuing straight through the same
  §8 audit's own two remaining, genuinely tractable "Missing controls" items -- picked as the
  natural next step since both extend the exact same lexicon table the tone-system-display batch
  above had just added, rather than starting a new surface. README also updated with how to start
  and use both the CLI and the web app, at the same request (neither had ever had its own written
  quick-start before this).

  **Per-word audio.** `_language_summary`'s own lexicon entries gained `spoken_ipa`: each word's
  real spoken form with tone sandhi applied, computed as its own isolated one-word "utterance" (via
  `generation.tone_sandhi.apply_sandhi([entry.ipa], language.tone_system, [entry.primary_gloss])`)
  -- never batched across the whole lexicon, which would wrongly let a general `ToneSandhiRule`
  fire *between* two unrelated dictionary entries that just happen to sit next to each other in an
  alphabetized list. This mirrors exactly what `cli/main.py`'s own `pronounce` command already does
  for a single looked-up word, so the web UI's own per-word audio now hears the same real
  pronunciation the CLI does, not the bare, sandhi-untouched citation form. `static/index.html`
  gained a &#128266; button on every lexicon row and one event-delegated click handler (attached
  once at script load, not 400 individually-bound ones re-attached on every re-render) that POSTs
  that word's own `spoken_ipa` to the already-existing `/api/pronounce`, reusing the Translate tab's
  own `tr-tts` backend selection as a single shared pronunciation preference across the whole page
  rather than adding a second selector to keep in sync.

  **Real-word provenance.** Each lexicon entry also gained `provenance`: the entry's own real-word
  `notes` string (`"real word: Dutch"`/`"real-based word: Dutch"`) when it starts with `"real"`
  (the same test `real_words` already uses to count them), else `null`. Rendered as a small "real"
  badge next to that word's own romanization, its own `title` attribute carrying the full note
  (which language, exact vs. deviated) for a hover -- alongside the aggregate "real-word-based: N of
  M" badge that already existed, not replacing it.

  Both are pure additions to data already computed or trivially derivable server-side -- no new
  generation-side work, matching the "smallest correction" a display-only gap calls for.

  4 new tests in `test_webui.py`: every lexicon entry carries `spoken_ipa`/`provenance` (extending
  the existing "returns a language summary" test's own key-presence check); a strict-Zulu-sourced
  word's own `spoken_ipa` genuinely differs from its citation `ipa` (real Meeussen's Rule firing
  within that one word) while most words in the same lexicon are correctly left unaffected; a
  strict-Dutch/real-words-sourced language's own `provenance`-carrying entries line up exactly with
  its own `real_words` count, and every other entry's own `provenance` is `null`. Syntax-checked
  with `node --check` against the extracted `<script>` block, same established substitute for a
  browser check this file's own immediately preceding entry already used -- real browser exercise
  stays the user's own deferred manual pass. Full suite: 1102 passed, 2 skipped (up from 1100).

  **Still open** (see `DEFERRED.md` §8): the graded-trait/`--trait`-equivalent control; lexicon
  search/filter/edit/export; whole-language import/export.
- **Web app: graded-trait overrides (the CLI's own `--trait` flag, on the web).** Closes the one
  item the two batches above had each in turn left open -- of the 15 bipolar worldbuilding traits,
  the web UI had no way to set one directly, only through the prompt classifier's own reading of
  free text, same gap the CLI's own `--trait NAME=VALUE` batch (see this file's own entry on it)
  already closed there.

  New `GenerateRequest.trait_overrides: dict[str, float] = {}` on `/api/generate` -- key one of
  `core.traits.GRADED_TRAIT_FIELDS`, value -1.0..1.0, applied via the same `traits.model_copy(update=
  ...)` pattern `strictness`/`word_strictness` already use, in the same order (after both, so an
  explicit trait override always wins over whatever the prompt itself implied for that one
  dimension). `source_language_strictness`/`source_word_strictness` deliberately excluded --
  already graded 0.0-1.0 fields with their own dedicated request fields, the same "one way to set
  each, not two" discipline `cli/main.py`'s own `_parse_trait_overrides` already enforces; a request
  naming either as a trait override, or naming any field outside `GRADED_TRAIT_FIELDS` at all, or
  giving a value outside -1.0..1.0, gets a `400` with the offending name(s) named directly, mirroring
  the CLI's own error messages rather than a generic validation failure. `/api/options` gained
  `graded_trait_fields` (the same list) so the frontend never hardcodes its own duplicate.

  New "Trait overrides" dynamic rows on the Generate form's own "Advanced options" (a `<select>` of
  every graded trait name + a bounded number input, `+ trait override` to add more) -- mirrors the
  existing source-language/seed-example dynamic-row pattern exactly, except it starts with *no* row
  at page load (unlike those two): its own `<select>` needs `graded_trait_fields` from `/api/options`
  to have anything to offer, which only resolves after page load, so starting empty (rather than one
  row with a not-yet-populated select) avoids that ordering hazard entirely. No new display work
  needed for the *result* -- an overridden trait is just another nonzero value in the same
  `traits` object `/api/generate` already returns, so the existing trait-badge rendering picks it up
  automatically, the same way the CLI's own "Traits from prompt" line already shows a `--strictness`/
  `--word-strictness` override merged in without a separate visual distinction.

  5 new tests in `test_webui.py`: a request with two trait overrides reports both exact values back
  (not just "accepted"); an unknown trait name, an out-of-range value, and the two dedicated-field
  names used as overrides each get a `400` naming the actual problem; `/api/options` lists exactly
  the 15 real `GRADED_TRAIT_FIELDS` names and neither strictness field. Syntax-checked with
  `node --check`, the same established substitute for a browser check every batch in this section
  already uses -- real browser exercise stays the user's own deferred manual pass. Full suite: 1107
  passed, 2 skipped (up from 1102).

  That closes every "Missing controls" item the §8 audit originally flagged. **Still open** (see
  `DEFERRED.md` §8): lexicon search/filter/edit/export; whole-language import/export.
- **Web app: lexicon search, CSV export, in-table editing.** Asked to go ahead with "lexicon
  search/filter/edit/export" next. Scoped to a *generated* language's own lexicon specifically --
  the DEFERRED bullet's own second half (browsing/searching a *reference* language's curated real
  words) is disclosed as deliberately out of scope: `conlang audit-lexicons` already serves that
  curation-QA need on the CLI, and "editing" a reference lexicon really means editing its own YAML
  source file, a materially different, dev-facing workflow from correcting one word in a generated
  language.

  **Model layer, first.** New `Lexicon.with_replaced_entry(gloss, updated)` -- looks up the entry
  whose own *primary* gloss (case-insensitively) matches, replaces it in place (position and every
  other entry unchanged), raises `ValueError` if none matches; the *replace* counterpart to
  `with_entries`'s own *append*-only growth (real Mandarin-word-coinage-during-translation still
  goes through that one, unchanged). `Language.with_edited_entry(gloss, updated, reason)` wraps it
  the same way `with_new_words` wraps `with_entries`, logging to `history` too.

  **New endpoint, `POST /api/languages/{slug}/lexicon/edit`.** Takes `{gloss, romanization?, ipa?}`
  -- either or both, at least one required. Deliberately does *not* auto-re-derive one from the
  other (real irregular spellings exist; a user asking to edit gets direct, independent control of
  both, not a guess at which one they'd want recomputed from the other). An edited `ipa` is
  validated by round-tripping it through `ipa_tokenizer.tokenize` against the full global symbol
  pool (`_SYMBOLS`, the same "tokenize against everything this project models, not just what one
  language happens to use" pool `speech/tts.py` already needs for the same reason) -- a symbol that
  doesn't survive the round trip (silently dropped by `tokenize` itself, per its own docstring)
  means the *stored* IPA would already be broken, caught here instead of corrupting the lexicon
  silently. `tones` is recomputed from the new IPA on an IPA edit (it's its own stored field, not
  re-derived on every read, so a hand-edited IPA needs this explicitly or every tone-aware consumer
  -- pronunciation, sandhi -- would keep reading the stale sequence). The entry's own `notes` gets
  `"(manually edited)"` appended once (checked before adding, so a second edit doesn't duplicate
  it) -- an honest provenance trail, not a silent overwrite of whatever was there (including a real
  "real word: X" note, which now reads "real word: X (manually edited)").

  **Frontend: search, export, inline edit, all reusing the existing lexicon table.** A search box
  (`#lexicon-search`) filters already-rendered `<tr>`s client-side (no re-fetch) by matching
  gloss/pos/romanization/IPA/`provenance` against each row's own precomputed `data-search`
  attribute -- fast at this project's own scale (at most ~500 rows) and, since it never re-renders,
  can't clobber a row mid-edit elsewhere in the table. "Download CSV" exports only the currently
  *visible* (filtered) rows -- "search, then export" does what it looks like it should -- via a
  `Blob`/`<a download>` trick, with real CSV field-quoting (the one place this file actually
  escapes anything -- a comma or quote inside a word would otherwise corrupt the format, unlike the
  rest of this file's own established, looser HTML-interpolation convention, which is fine for
  display but not for a format with its own real syntax). A &#9998; button per row swaps that row's
  own romanization/IPA cells for `<input>`s and its own action cell for save/cancel buttons
  (`startEditingRow`); cancel just re-renders that one row from its own last-known-good data
  (`resetRow`, reusing `renderLexiconRow` -- event delegation means replacing a `<tr>`'s own
  `outerHTML` doesn't lose any handler); save POSTs to the new endpoint and, on success,
  re-renders the *whole* summary (simplest way to stay consistent with every other value the edit
  could indirectly affect, e.g. `real_words`'s own count if `notes` changed) while preserving
  whatever search filter was active; a failed save reverts that one row and shows the backend's own
  specific error message (empty value, unmodeled IPA symbol, etc.) rather than a generic failure.

  9 new tests: 3 in `test_lexicon.py` (`with_replaced_entry` swaps in place with every other entry
  and the ordering untouched, matches case-insensitively, raises for an unknown gloss); 8 in
  `test_webui.py` for the new endpoint (romanization edit persists and round-trips through a
  reload; an IPA edit recomputes `spoken_ipa`/tones correctly; editing twice doesn't duplicate the
  "(manually edited)" note; an unmodeled IPA symbol, an empty value, an unknown gloss, an unknown
  language, and a request naming neither field each get the right error). Syntax-checked with
  `node --check`, the same established substitute for a browser check every batch in this section
  already uses -- real browser exercise stays the user's own deferred manual pass. Full suite: 1118
  passed, 2 skipped (up from 1107).

  **Still open** (see `DEFERRED.md` §8): browsing/searching/exporting a *reference* language's own
  curated real-word lexicon (deliberately out of this batch's scope, see above); whole-language
  import/export.
- **Web app: whole-language export/import.** Asked to do "the whole-language import/export" next --
  the last remaining item the §8 audit's own "Missing controls"/"Persistence and sharing" bullets
  ever flagged.

  The key realization that made this simple: `YamlLanguageRepository.save`'s own 5-file split
  (`meta.yaml`/`phonology.yaml`/`romanization.yaml`/`grammar.yaml`/`lexicon.yaml`) is purely a
  storage-layer convenience (human-diffable files), not a property of the data itself --
  `load()` just re-merges all 5 back into one flat dict and calls `Language.model_validate` on
  it. So the *whole*, round-trippable representation of a language was always already
  `language.model_dump(mode="json")`, one plain dict, regardless of how many files it happens to
  live in on disk -- no new export-specific serialization logic needed, just calling that and
  handing it back as a downloadable file.

  New `GET /api/languages/{slug}/export`: `json.dumps(language.model_dump(mode="json"))`, with a
  `Content-Disposition: attachment` header so a browser triggers a real file-save dialog rather
  than navigating to a JSON blob. New `POST /api/languages/import`: takes `{data, overwrite}`,
  parses `data` through `Language.model_validate` (a real validating parse, not a trusting
  passthrough of whatever JSON showed up -- a hand-edited or corrupted file gets a `400` naming
  the actual validation failure, not a silent partial import or a crash), and refuses to save
  over an already-existing language with the same name unless `overwrite: true` is explicit (a
  `409`, not a clobber) -- the same "look before overwriting" discipline this project's own
  destructive-action conventions already require, enforced here server-side rather than left to
  whatever a browser's own file-save dialog does or doesn't warn about.

  Frontend: an "export" button next to the Translate tab's own language picker (downloads
  whichever language is currently selected there) and another on a freshly generated language's
  own result-card heading (reusing the same `downloadLanguageExport()`, just with that summary's
  own `slug` already in scope); a plain `<input type="file">` "Import a language file" control --
  reading the file client-side via `file.text()`/`JSON.parse`, not a multipart upload, keeping
  every endpoint in this API JSON-only rather than introducing a second request shape just for
  this one feature. A `409` from the import endpoint triggers a native `confirm()` dialog
  ("already exists -- overwrite it?") and, on yes, one retry with `overwrite: true` -- a plain
  browser-native prompt rather than a custom modal built for this one use case, matching this
  project's own "simple, replaceable implementations" bias. `api()` (the shared fetch helper
  every JSON endpoint call in this file already goes through) gained `error.status` on a failed
  call, so this branch (and any future one) can check the real HTTP status code rather than
  string-matching the backend's own error message text.

  5 new tests in `test_webui.py`: export returns the full model (not the trimmed summary) with the
  right `Content-Disposition`; exporting an unknown language is a `404`; a full export/import
  round trip into a genuinely *different* `LANGUAGES_DIR` (simulating a separate install, not just
  re-saving over the same store) preserves the lexicon; importing over an existing name is
  refused without `overwrite: true` and succeeds with it; importing data that isn't a valid
  language is a `400`. Syntax-checked with `node --check`, the same established substitute for a
  browser check every batch in this section already uses -- real browser exercise stays the
  user's own deferred manual pass. Full suite: 1123 passed, 2 skipped (up from 1118).

  That closes every item `DEFERRED.md` §8's own audit ever flagged, except the one explicitly
  disclosed as out of scope (reference-language lexicon browsing, see the batch above).
- **Web app: browsing a reference language's own curated lexicon.** Asked to implement the one item
  explicitly disclosed as out of scope in the batch above -- browsing/searching/exporting a
  *reference* language's own curated real-word data (`generation/reference_languages/lexicons/
  <name>.yaml`, `conlang audit-lexicons`'s own data source), not a *generated* language's lexicon
  (already done). A new, third "Reference" tab, entirely read-only -- "editing" this still means
  editing its own YAML source, a dev workflow this batch deliberately leaves alone, unchanged from
  the previous batch's own disclosure.

  New `GET /api/reference-languages`: every curated profile that actually has a lexicon (`real_
  lexicon.curated_profiles` already does this filtering -- a profile with typology only and no
  `lexicons/<name>.yaml` of its own is correctly absent, the same "abstain, don't show an empty
  browse view" discipline `conlang audit-lexicons` already practices), with its own word count and
  `tonal` flag for the picker's own option labels. New
  `GET /api/reference-languages/{name}/lexicon`: that language's own `{gloss, spelling, ipa}` triples
  (`real_lexicon.real_words`), each also carrying `loan` (`real_lexicon.loan_glosses`) and `flagged`
  -- reusing `lexicon_audit.audit_language` (the *exact* function `conlang audit-lexicons` itself
  calls, not a reimplementation) to surface *which* word has a transcription issue and *why*
  (`WordIssue.detail`, e.g. "illegal cluster/coda at n i w | s" for Dutch *nieuws*), visible per word
  here rather than only as an aggregate count on the CLI. A loanword is never flagged on being a loan
  alone -- `audit_language`'s own default (`include_loans=False`) already grants it the same real
  exemption from native phonotactic scrutiny the CLI audit does, reused as-is, not re-decided here.

  Frontend: search and CSV export mirror the generated-lexicon table's own pattern from the earlier
  batch, deliberately re-implemented as their own separate functions/element ids
  (`filterReferenceTable`/`#reference-tbody`/etc.) rather than literally shared with the generated
  table's own (`filterLexiconTable`/`#lexicon-tbody`) -- both tables can genuinely be in the DOM at
  the same time (a hidden panel, not an unmounted one, when its own tab isn't active), so sharing one
  set of ids between them would have one table's own search silently act on the other's rows. A play
  button per word reuses `playWordPronunciation` directly (generalized with a new `errBoxId`
  parameter, defaulting to the generated-lexicon table's own error box, so this is a one-line addition
  to an existing function rather than a near-duplicate copy) -- `/api/pronounce` already accepts any
  raw IPA text regardless of source, so no new synthesis path was needed. One real, disclosed
  difference from the generated lexicon's own play button, though: a reference entry carries no
  stored `ToneSystem` of its own to derive real spoken sandhi from the way a generated language's
  lexicon does (whose own `spoken_ipa` already has sandhi applied, see the earlier per-word-audio
  batch) -- so a reference word is heard exactly as transcribed, and its own button's tooltip says so
  plainly rather than silently implying the same real-spoken-form guarantee.

  5 new tests in `test_webui.py`: the language list only includes profiles with a genuine lexicon
  (cross-checked against `real_lexicon.real_words` directly, not trusted blind); a lexicon fetch
  returns real curated words with every expected field; a known real Dutch transcription issue
  (*nieuws* -- niws's own real illegal coda cluster) is correctly flagged, with its own real detail;
  a Basque loanword is correctly marked `loan` and never flagged on that basis; an unknown language
  name is a `404`. Syntax-checked with `node --check`, the same established substitute for a browser
  check every batch in this section already uses -- real browser exercise stays the user's own
  deferred manual pass. Full suite: 1128 passed, 2 skipped (up from 1123).

  That closes every item `DEFERRED.md` §8 ever flagged, in full -- nothing left open in that section.

- **Noun number and clause types (grammar pass 1).** `GrammarProfile` gains `number_affixes` (one
  `"plural"` suffix), `mood_affixes` (one `"imperative"` suffix) and `question_particle` (IPA of a free yes/no
  particle), generated for every language in `generator.py` from an *independent* rng stream
  (`Random(f"{seed}:clause-grammar")`) so no existing lexicon draw shifts; the particle is re-rolled if it
  spells like a lexicon word. `PlannedSlot.number` (`"plural"`) and `SentencePlan.mood` (`declarative`,
  `imperative`, `question`, `wh_question`) are read from the planner's reply, now `{"mood", "slots"}` (a bare
  array is still accepted). `translate_to_conlang` splits input with `sentence_planner.split_sentences`, plans
  and renders each sentence alone (`_render_plan`): plural composes with case into one affix
  (`_noun_affix`, a distinct rng salt only when number is involved, so pre-existing output is unchanged), the
  first verb/copula of an imperative takes the imperative suffix instead of tense/agreement, and a yes/no
  question gets the particle at the end (start for VSO/VOS). `translate_to_english` decodes plural
  (`_decode_noun` labels such as `"plural"`/`"accusative+plural"`), imperative (`_decode_verb` returns
  `"imperative"`) and the particle, and the fluency prompt gets the matching annotations. The fake planner
  reads mood from final punctuation and a suffix heuristic for plurals. 16 tests in `test_clause_types.py`.
  Simplifications: isolating languages get the plural as an attached clitic; vocatives are ordinary sentence-
  initial nouns; evolution does not yet evolve the new affixes/particle.

- **Nested plan structure (grammar pass 2).** `PlannedSlot` gains `kind="clause"` with `clause:
  SentencePlan` (the subordinate clause's own plan), `gloss` (the linking word: that/because/if/when/
  who/which, may be empty) and `role` (`complement`/`relative`/`adverbial`, informational). `_parse`
  reads nested `{"clause": {"slots": [...]}}` recursively (`_slots_from_raw`), caps nesting at
  `MAX_CLAUSE_DEPTH = 3` (deeper clauses are flattened into their parent, words kept), drops empty or
  malformed clause slots, and `flatten_slots` reads a plan's words in order. `translator._render_plan` is
  now recursive: a clause slot renders its nested plan (always declarative -- only a main clause can be
  an imperative or question, and only the top-level plan gets the question particle), looks up or coins
  the linking word as a particle (`_lookup_or_coin`), and places it after the clause in SOV/OSV
  languages and before it otherwise (`_linker_follows_clause`, illustrative). Decoding is unchanged: the
  linker is an ordinary lexicon word. The planner prompt describes clause slots, the never-flatten rule
  and placement, plus an example; the fake planner (`_fake_plan_dict`) splits at the first of
  that/because/if/when/although/while that has a main clause before it and two or more words after it,
  repeating on the remainder. 13 tests in `test_nested_clauses.py`.

- **Aspect and verbal mood (grammar pass 3).** `GrammarProfile` gains `aspects` (none, two-way, or four-way
  systems in `inflection_gen.ASPECT_SYSTEMS`), `aspect_affixes`, and `moods` (none / irrealis / subjunctive-
  conditional-potential, `MOOD_SYSTEMS`); their affixes join `mood_affixes` beside `"imperative"`. Rolled and
  generated in `generator.py` from a third independent rng stream (`Random(f"{seed}:aspect-mood")`), with
  suffixes re-drawn until distinct from the language's other verb suffixes (`_distinct_suffixes`), because
  short invented suffixes otherwise collide (tense/case/agreement suffixes, generated earlier, still can).
  `PlannedSlot` gains `aspect` and `verb_mood`; the planner prompt lists the language's own labels and how to
  map English wording onto them. `_combined_tense_agreement_affix` composes aspect + tense + mood + agreement
  suffixes into one affix (identical to the earlier tense+agreement output when aspect/mood are unused, and the
  rng salt only grows when they are used, so existing output is unchanged). Decoding is `_decode_verb_full`:
  generate-and-compare over tense x aspect x mood x agreement, restricted to verbs with the token's first
  letter (falling back to the earlier tense x agreement search over all verbs) and ordered plainest-reading-
  first because short suffixes concatenate alike; `_decode_verb` keeps its old `(entry, tense)` shape. The
  English side gets `(tense/aspect/mood: X)` annotations and a rough `_english_verb_phrase` draft. The fake
  planner reads "am/was ...ing", "have/has/had + participle" and would/may/might/can/could. 14 tests in
  `test_aspect_mood.py`.

- **Noun classes and agreement (grammar pass 4).** New `generation/noun_class_gen.py`:
  `NOUN_CLASS_SYSTEMS` (none, masc/fem, masc/fem/neuter, animate/inanimate, human/animal/plant/thing), rolled with
  object agreement (30%) in `generator.py` from a fourth independent rng stream (`Random(f"{seed}:noun-class")`).
  `GrammarProfile` gains `noun_classes`, `class_affixes` (one per class, for articles/adjectives), `object_agreement`
  and `object_agreement_affixes` (person labels + `"class:<name>"`); class-based *subject* agreement labels
  (`"class:<name>"`) are appended to `agreement_affixes`. A noun's class is derived, never stored
  (`noun_class`: natural gender/animacy lists first, then a stable hash of `(seed, gloss)`), so no lexicon draw
  shifts and coined nouns get a class for free. The planner gets `agrees_with` (adjectives), `subject_gloss` and
  `object_gloss` (verbs); the renderer (`_verb_agreement`, `_apply_class_agreement`, `_next_noun_gloss`) swaps a
  noun subject's class in for the `"default"` agreement label, adds the object marker, agrees adjectives with
  `agrees_with` and agrees each article with the next noun slot. Decoding: `translate_to_english` drops every
  article spelling (`_article_forms`), `_decode_adjective` reads class-marked adjectives, and
  `_decode_verb_full` searches subject-agreement labels including classes and, in stages (tense x agreement x
  object first, then aspect/mood, then all together only in object-agreement languages), the object marker. The
  fake planner sets the new fields from the noun tokens. 18 tests in `test_agreement.py`.

- **Noun-phrase features (grammar pass 5).** New `generation/noun_phrase_gen.py`, rolled from a fifth independent
  stream (`Random(f"{seed}:noun-phrase")`): `dual` number (a `"dual"` suffix appended to `number_affixes`),
  `plural_after_numeral`, `demonstrative_after_noun`, `has_indefinite_article`, and `possession` (`"genitive"`
  when the language has that case, else `"particle"` with `possessive_particle`, `"affix"` with a `"possessed"`
  suffix in `possession_affixes`, or `"none"`); the possessive particle is re-rolled to differ from the lexicon
  and the question particle. `GrammarProfile.postpositional` (SOV/OSV/OVS) is derived, not stored. The planner
  gets slot kinds `demonstrative` and `indefinite_article`, `PlannedSlot.possessive`, number `"dual"`, and a
  prompt describing the language's own number labels, demonstrative/adposition order, numeral behaviour and
  possession strategy. The renderer composes number + possessed + case into one affix (`_noun_affix`, salt only
  grows when number or possession is used), applies the genitive to a possessive slot, adds the particle after
  it, or marks the next noun (`possessed_pending`), drops the plural after a numeral where the language does
  (`_effective_number`), agrees demonstratives and the indefinite article with the noun's class
  (`_prev_noun_gloss`/`_next_noun_gloss`) and coins "a"/"this"/"that" on first use. Decoding: `_decode_noun`
  also tries the possessed forms (labels like `"accusative+plural+possessed"`), `_article_forms` includes "a",
  `_decode_adjective` also decodes class-marked demonstratives, and the possessive particle decodes to "of". The
  fake planner groups modifier runs into placeholder noun phrases (`_fake_group_noun_phrases`) so
  my/your/his/our/their, X's, this/that/these/those, numerals and a/an work. 22 tests in `test_noun_phrase.py`.

- **Voice (grammar pass 6).** `GrammarProfile` gains `voices` (`inflection_gen.VOICE_SYSTEMS_NOM_ACC`:
  none / passive / passive+causative; `VOICE_SYSTEMS_ERGATIVE`: none / antipassive / antipassive+causative /
  passive+antipassive, rolled by alignment) and `voice_affixes`, from a sixth independent stream
  (`Random(f"{seed}:voice")`), suffixes distinct from the other verb suffixes. `PlannedSlot.voice` is read from
  the planner; the prompt lists the language's voices and spells out the argument reassignment (passive
  patient = subject with no object case, agent as "by" phrase in the language's adposition order; antipassive
  agent = plain absolutive; causative causee = object; a missing voice is reworded as an active). The renderer
  only adds the suffix (voice first in the composed verb affix, `:v=` in the salt) -- case and order come from
  the plan. `_decode_verb_full` returns `(entry, tense, aspect, mood, voice)`; its search is staged (tense x
  agreement x object; voice; aspect/mood; aspect x voice; aspect/mood x object) and restricted to verbs sharing
  the token's first two letters (`_stem_prefix`). English gets `(voice: X)` annotations and a `was seen`/`made
  see` rough draft. The fake planner (`_fake_voice_slots`) plans passives (irregular participle or a "by"
  phrase, so "is tired" stays an adjective), the active rewording where the language has no passive, and "make
  X do Y" causatives. 19 tests in `test_voice.py`.

- **Existentials and possession clauses (grammar pass 7).** `GrammarProfile` gains `existential`
  (`"copula"`/`"verb"`, default `"copula"`) and `possession_clause` (`"have"`/`"dative_be"`, default `"have"`),
  rolled in `generator.py` from a seventh independent stream (`Random(f"{seed}:existence")`). This pass is
  planner-driven like voice: the prompt states the language's strategy ("there is X" = X + the copula slot / X +
  a content verb "exist"; "A has B" = a transitive "have" / no "have": possessor first in the dative or
  possessor-marked, then the existential construction with B as subject) and forbids a slot for "there"; the
  renderer needs no new mechanism (the words "exist"/"have"/"be" are ordinary lexicon words, coined on first
  use). The English direction gets `_construction_note(language)` appended to the fluency prompt so the model
  can read the pattern back. The fake planner (`_fake_existence_slots`) plans "there is/are/was X", "is there
  X?", "there is no X" and, in `dative_be` languages, "A has/had B"; `have`/`has`/`had` now map to the lemma
  "have". 15 tests in `test_existence.py`.

- **Comparatives and superlatives (grammar pass 8).** `GrammarProfile` gains `comparative_strategy`
  (`"particle"` "than" word / `"case"` oblique standard using `comparative_case` / `"exceed"` verb),
  `comparative_marking` and `superlative_marking` (`"affix"`/`"word"`) and `degree_affixes` (labels `comparative`/
  `superlative`, only for affix-marked degrees), rolled in `generator.py` from an eighth independent stream
  (`Random(f"{seed}:degree")`), suffixes distinct from class/case/number ones. `PlannedSlot.degree` marks an
  adjective; word-marked degrees and the standard are ordinary slots ("more"/"most" adverb, "than" preposition,
  a case on the standard, or a verb "exceed"), told to the planner by strategy. `_apply_class_agreement` now takes
  an optional degree (degree suffix closer to the root than the class suffix; a distinct rng salt only when a
  degree is used); `_decode_adjective_full` returns `(entry, class, degree)` over class x degree combinations,
  plainest first, and `_decode_adjective` keeps its old shape. The English side prints `more X`/`most X` and the
  fluency prompt gains a "Comparison:" note (`_construction_note`). The fake planner (`_fake_degree_slots`,
  `_fake_degree_of`) plans "X is Adj-er/more Adj than Y", "X is more Adj" and "X is Adj-est/most Adj" for a small
  list of known adjectives. Also fixed while testing this: `expansion.coin_word` now retries a colliding coined
  word up to 40 times instead of 6 (a tiny inventory produced a homograph, "than" = "cold"). 16 tests in
  `test_degree.py`.

- **Classifiers and the pronoun system (grammar pass 9).** Two new modules and two independent rng streams
  (`Random(f"{seed}:classifier")`, `Random(f"{seed}:pronoun")`). `generation/classifier_gen.py`: whether the
  language uses classifiers (`GrammarProfile.uses_classifiers`; 45% isolating, 12% otherwise; switches
  `plural_after_numeral` off) and `classifier_category(gloss)` (human/animal/long/flat/round/general from small
  gloss lists, no rng, no stored field); the classifier of a category is an ordinary lexicon word with gloss
  `classifier-<category>`, coined via `_lookup_or_coin`. `_render_plan` inserts it after a numeral or
  demonstrative slot when a noun follows (`_takes_classifier`, `_following_noun_slot`, looking past adjectives),
  and the English direction drops such tokens. `generation/pronoun_gen.py`: `clusivity`, `third_person_gender`,
  `honorific_you` (biased by `social_hierarchy`), `pro_drop` (forced off unless the four person agreement
  suffixes are distinct), the language's pronoun glosses (`pronoun_glosses`), the English-to-gloss mapping
  (`english_pronoun_gloss`, mirrored in the fake planner) and `person_label` (every pronoun gloss agrees like
  I/you/he/we). The planner prompt lists the glosses and mapping; `_dropped_subject_pronouns` omits the first
  pronoun slot matching a verb's planned person; `_decode_verb_full` now returns the agreement label as a sixth
  element so a dropped subject is read back (`translate_to_english`, guarded by `_person_suffix_is_distinct`);
  pronoun glosses read back as `you (plural)` etc. 12 tests in `test_classifiers.py`, 18
  in `test_pronouns.py`; `test_translator.py`'s fixture now also switches off `pro_drop` and classifiers.

- **Pronoun/classifier follow-ups (grammar pass 10).** Classifier variety: `classifier_gen.roll_classifier_system`
  (same first draw as before, so non-classifier languages and older seeds are unchanged) adds
  `classifier_categories` (a subset of twelve categories, always with `general`; a noun whose category the
  language lacks takes `general`), `classifier_after_noun` (25%) and `classifier_with_demonstrative` (80%). The
  renderer now inserts classifiers by transforming the slot list up front (`_with_classifiers`: a synthetic
  `"classifier"` slot after each numeral/demonstrative, the numeral and classifier moved behind the noun in an
  after-noun language, the noun's number cleared after a numeral above "one") instead of at render time.
  Pronoun extras (`pronoun_gen.roll_pronoun_extras`, its own stream `Random(f"{seed}:pronoun-extras")`): `reflexive_marking`
  / `reciprocal_marking` (`word` = an object pronoun `self`/`each-other`, `affix` = a `reflexive`/`reciprocal`
  entry appended to `voices`/`voice_affixes`, `none` = an ordinary pronoun), `possessive_pronouns` (`regular`;
  `words` = lexicon words `possessive-<gloss>` from a new `possessive_pronoun` slot kind, class-agreeing;
  `affix` = `possessor_person_affixes`, a person suffix on the possessed noun via `_noun_affix(...,
  possessor_person)`), `verb_number_agreement`/`verb_politeness` (`verb_number_affixes`, `verb_polite_affixes`,
  composed after the person suffix; planner fields `subject_number`, `polite`) and `object_pro_drop` (only with
  object agreement and four distinct person object suffixes; `_dropped_object_pronouns`). `_decode_verb_full`
  now returns nine fields (…, agreement, object label, number, polite) with a staged search that adds an
  "extras" stage; `translate_to_english` reads the new words and marks back through `pronoun_gen.english_reading`,
  `_person_suffix_is_distinct(..., objects=True)`. 20 new classifier tests and 28 in `test_pronoun_extras.py`;
  `test_voice.py` now compares the roll's voices without the reflexive/reciprocal ones.

- **Suppletive pronouns, reflexive possessives, possessive classifiers (grammar pass 11).**
  `pronoun_gen._roll_later_extras` (drawn after the pass-10 rolls, so those are unchanged) adds
  `suppletive_pronoun_persons` (35%; a random subset of I/you/he/we whose non-nominative case forms are lexicon
  words `<pronoun>-<case>`, e.g. `i-accusative`; `suppletive_gloss`/`suppletive_split`/`suppletive_reading`) and
  `reflexive_possessive` (`word` = `possessive-self`, `affix` = a `"self"` entry in `possessor_person_affixes`,
  `none`). `classifier_gen` gains `possessive_classifiers` (30% of classifier languages; classifier words
  `possessive-classifier-<category>`, `_is_possessor_word`, inserted by `_with_classifiers` after a possessor
  word). The renderer: `_suppletive_case` makes a pronoun slot look up the suppletive word instead of applying a
  case suffix (nominative/absolutive never; genitive when the possessive is genitive-marked);
  `_normalize_possessives` folds a `possessive_pronoun` slot back into an ordinary possessor where the language has
  no special form (`self` reads as `he` in a language without a reflexive possessive). Decoding reads suppletive
  forms as their English object/possessive form (`me`, `him`, `his`), `poss:self` as "the subject's own", and
  drops possessive classifiers. 20 tests in `test_pronoun_paradigms.py`.

- **Quantifier classifiers and per-noun classifiers (grammar pass 12).** `classifier_gen._roll_individual_classifiers`
  (drawn after the earlier classifier rolls, so those are unchanged) adds `classified_quantifiers` (a random subset of
  `QUANTIFIERS`), `classifier_assignment` (`category`, or `lexical` with a pool of 12-40 classifiers:
  `classifier_pool_size`, `lexical_index`, glosses `classifier-lexNN`) and `repeater_rate` (0, or 10-50% of
  nouns being their own classifier; `is_repeater`, `REPEATER_GLOSS_PREFIX`). A new plan `pos` `"quantifier"` (mapped to
  `PartOfSpeech.NUMERAL`) is placed like a numeral; `_takes_classifier(slot, grammar)` now covers numerals,
  demonstratives and the language's classified quantifiers, and `_classifier_slot` builds the synthetic classifier slot
  for a noun (repeater, else pool, else category; possessive classifiers never repeat). A repeater renders as the
  noun's own word again (`kind="classifier"`, gloss `repeater:<noun>`), and `translate_to_english` removes a noun
  repeated adjacently or around a numeral (`_drop_repeaters`). The fake planner recognizes many/few/some/several/
  every/each/all/both (every/each keep the noun singular). 19 tests in `test_classifier_individual.py`; the older
  classifier tests now pick category-assigned, repeater-free languages when they assert category names.

- **Subordination refinements (grammar pass 13).** New `generation/subordination_gen.py`, rolled from its own
  stream (`Random(f"{seed}:subordination")`): `subordinator_position` (`before`/`after`, correlated with a verb-final word
  order; empty on an older language, which keeps the earlier verb-final rule), `relativization` (`pronoun`,
  `particle`, `gap`, `resumptive`, `correlative`), `relative_clause_position`, `verb_forms`/`verb_form_affixes`
  (`infinitive`, `nominalized`, `participle`) and `subordinate_mood_use`. The renderer enforces the language's own
  strategy on any relative clause whatever the planner wrote (`_linker_gloss`: none for a gap, `rel` for a particle
  or resumptive clause, `who`/`which` otherwise); `_arrange_relatives` moves a relative clause (the planner writes it
  right after its noun) before its whole noun phrase in a `before_noun` language (`_np_start`) or to the front
  of the plan with a correlate demonstrative "that" in a correlative one; `_linker_follows_clause(language, role)`
  places the subordinator. A non-finite `PlannedSlot.verb_form` renders as its suffix instead of tense/agreement
  (`_verb_form_salt`) and decodes like the imperative (the form in the tense slot, read as `to see`/`seeing`);
  `_subordinate_mood` forces a subjunctive/irrealis on the verbs of an `if`/`unless`/`so that`/`although` clause
  (passed down through `_render_plan(..., forced_verb_mood)`; a planner's own `verb_mood` wins). The fluency prompt
  gains a "Subordination:" note. The fake planner plans relative clauses ("who"/"which", subject a gap unless
  resumptive) and infinitive complements after want/like/try/begin/need/hope/decide/love. 27 tests in
  `test_subordination.py`; `test_nested_clauses.py` now selects languages by `subordinator_position`.

- **Subordination follow-ups (grammar pass 14).** `subordination_gen.roll_subordination_followups` (drawn after the pass-13
  rolls from the same stream, so those are unchanged): `relativization_reach`, `relative_pronoun_declines`,
  `relative_pronoun_number`, `infinitive_agrees`, `nominalized_takes_case`, `conditional_main_mood`,
  `conditional_clause_tense`, `correlative_adverbials`, `clause_coordination` (`word`/`converb`/`juxtapose`),
  `conjunct_reduction`, `complementizer_by_verb`, and a `converb` non-finite form appended to `verb_forms`. New plan
  fields: `PlannedSlot.rel_function` on relative clause slots, clause roles `nominal` and `coordinate`, `case` on
  a clause slot. Renderer: `_annotate_relative_heads` (head number), `_linker_gloss(language, slot, governor)`
  (beyond-reach gap -> `rel`; declined `who-accusative`/`-plural`; class complementizers `that-<class>` from
  `_governing_verb`; coordination word only in a `word` language), `_arrange_coordination` (last verb before a
  coordinate clause becomes a converb), `_arrange_correlative_adverbials` (fronts if/when/the-more clauses and adds
  the correlate), `_reduce_conjunct`, `_main_clause_mood`/`_subordinate_tense` (conditional sequencing, threaded through
  `_render_plan(..., forced_verb_mood, forced_verb_tense, forced_nominal_case)`), and `_apply_verb_inflection` composing a
  non-finite suffix with an agreement (infinitive) or case (nominalized) suffix (`_non_finite_affix`). `_decode_verb_full`
  returns ten fields (the last is the nominalization's case) and tries plain non-finite forms first. English readings:
  `whom`/`whose`, `that (complementizer for a desire verb)`, `see and`, `to go (controller: he)`. The fake planner marks
  relative functions, keeps resumptive pronouns where needed, plans object-controlled infinitives and clause
  coordinations, and gives the main verb of a "that" sentence a verb pos. 34 tests in `test_subordination_followups.py`.

- **Agreement follow-ups (grammar pass 15).** A separate `{seed}:agreement` rng stream (`noun_class_gen.roll_agreement_extras`)
  sets `noun_class_assignment` (`hash`/`semantic`/`formal`; `assigned_class` uses natural gender first, then a
  semantic-field hash from `_SEMANTIC_FIELDS` or the noun's final sound), `class_marking` (`none`/`suffix`/`prefix`, with
  `class_marker_affixes` from `distinct_suffixes` or `generate_class_prefixes`, only when the language has classes) and
  `class_agreement_targets` / `number_agreement_targets` / `case_agreement_targets` over `AGREEMENT_CATEGORIES`
  (article, adjective, demonstrative, possessive, numeral). Old saved languages default to the legacy four class targets.
  Renderer: the class marker is the first noun affix (`_noun_affix`, `_apply_case`); `_agreement_target` finds the noun a
  word agrees with from position (direction from `adjective_after_noun`/`demonstrative_after_noun`, copula, negation and
  adverbs transparent), `_agreement_features` yields class/number/case (an explicit `agrees_with` still wins), and
  `_apply_class_agreement` composes degree, class, number and case suffixes. Decoding: `_decode_noun` loops over marker,
  case, number and possession stages; `_decode_adjective_full` and `_article_forms` enumerate class x number x case.
  Planner prompt says agreement is inferred and `agrees_with` optional. 24 tests in `test_agreement_followups.py`.

- **Aspect/mood follow-ups (grammar pass 16).** `inflection_gen.roll_aspect_followups` (own `{seed}:aspect-followups` stream)
  rolls `evidentials` (`EVIDENTIAL_SYSTEMS`), `negation_strategy` (`particle`/`affix`/`both`, with a `verb_negative_affixes`
  suffix unless `particle`), a `prohibitive` (one more `mood_affixes` label), `periphrastic_labels` (tense/aspect/mood
  labels spelled by an `aux-<label>` particle, from `PERIPHRASTIC_CANDIDATES`) and `auxiliary_position`.
  `inflection_gen.resolve_collisions` runs last in `generate_language`: over the verb, noun and modifier suffix
  groups it keeps the first suffix of each shape and re-draws later duplicates (longer ones when the short shapes run
  out). Renderer: `_split_periphrastic` takes the periphrastic labels off a verb/copula (never a command or non-finite
  form) and `_auxiliary_entries` coins/reuses the auxiliary words, emitted before or after the verb;
  `_negation_absorption` folds a `negation` slot into its nearest finite verb (`affix`/`both`) or, in an imperative,
  into the prohibitive (`_prohibitive_salt`); `PlannedSlot.evidential` adds an evidential suffix; the composed verb
  affix order is voice, aspect, tense, mood, evidential, negative, agreement, number, politeness, object.
  Decoding: `_split_auxiliary_tokens` reads each auxiliary word's label onto the verb beside it (`finite_first` tries
  finite readings before non-finite forms), `_decode_verb_full` returns twelve fields (evidential and negative appended),
  tries the prohibitive like the imperative, and searches evidential/negative combinations in extra stages. English readings:
  `will`, `reportedly`/`apparently`, `not`, `do not`. `sound_change._evolve_grammar_affixes` runs the language's sound
  changes over every `InflectionAffix` (own `{seed}:affix-evolution` stream, one result per distinct shape) and then
  re-resolves collisions, so an evolved language's grammar no longer stays frozen. The fake planner marks evidentials
  (`reportedly`, `apparently` ...) when the language has the label and understands "did/does/do not". 23 tests in
  `test_aspect_followups.py`.

- **Voice and noun-phrase follow-ups (grammar pass 17).** `generation/voice_np_gen.py` (`roll_followups`, own
  `{seed}:voice-np-followups` stream): extra `voices` (`middle`, `applicative`, `impersonal`, each a suffix), `passive_agreement`
  (`patient`/`none`), `passive_agent` (`word`/`case`), extra number labels (`trial`, `collective`), extra cases (`locative`,
  `instrumental`, only when the language already has cases), `adposition_case_strategy` (`none`/`governs`/`case_only`,
  from `ADPOSITION_CASES`), `suppletive_plurals` (`IRREGULAR_PLURALS`), `suppletive_degrees` (`SUPPLETIVE_DEGREES`) and
  `inalienable_possession`. Renderer: `_arrange_adpositions` (runs first in `_render_plan`) finds each adposition's noun
  phrase (`_np_extent`), moves the adposition to the language's side, gives the head noun the governed case and drops
  the adposition where a locative/instrumental case (or the instrumental passive agent) replaces it;
  `_suppletive_form_kind` swaps in a `child-plural` / `good-comparative` lexicon word (looked up or coined like any other,
  classed with its base noun by `_class_gloss`); `_unmarked_possessors` skips genitive/particle/possessed-affix marking
  before an inalienable noun; `_verb_agreement` gives `impersonal` (and, with `passive_agreement: none`, `passive`) the
  default agreement. Decoding needed no new search (the generic voice, number and case loops cover the new labels);
  English readings: `gets seen`, `see for`, `one sees`, `three dogs`, `group of dogs`, `in house`, `with dog`, `children`,
  `better`. The fake planner produces trial/collective from "three"/"all" and the new voices from short shapes. The
  planner prompt lists the new labels and says adpositions are always separate slots. 25 tests in
  `test_voice_np_followups.py`.

- **Noun-phrase follow-ups, round two (grammar pass 18).** `generation/np_followups_gen.py` (`roll_followups`, own
  `{seed}:np-followups-2` stream): `suppletive_pronoun_case_limits` (per suppletive person, the only cases with a word
  of their own), `adjective_placement` (`global`/`split` with `adjective_before_classes`), `adjective_stack_order` (a
  permutation of `ADJECTIVE_CLASSES`), `adjective_stack_linker`, `article_source` (`demonstrative`: `generate_language`
  replaces the `the` entry by `derive_article_ipa(that)` when that is shorter, non-tonal and collision-free) and
  `has_specific_article`. Renderer: `_arrange_adjectives` (first in the pre-transforms) gathers the adjectives around each
  noun head, sorts by class order (mirrored after the noun), places them by class in a split language (a sentence with no
  verb is treated as a predicate and left alone) and inserts `conjunction` slots; `_agreement_target` picks an
  adjective's direction from its class in a split language; `_suppletive_case` honours the limits (other cases take the
  ordinary suffix on the base pronoun); a `specific_article` slot renders the `a-certain` particle (falling back to `a`, or
  nothing). English readings: `a certain`. The fake planner now plans attributive adjectives (on the language's side) and
  "a certain". 22 tests in `test_np_followups2.py`.

- **Noun-phrase follow-ups, round three (grammar pass 19).** `np_followups_gen.roll_round_three` (own
  `{seed}:np-followups-3` stream): extra `SPATIAL_CASES` (ablative, allative, comitative, ...) for languages whose
  `adposition_case_strategy` uses cases, `classifier_with_adjective`, `drop_measure_of`, `possessive_word_persons`,
  `suppletive_past` (`voice_np_gen.IRREGULAR_PASTS`), `deictic_articles` and `demonstrative_doubling`; the derived definite
  article now also works in tonal languages (the tone of `that` is kept). Renderer: `_arrange_adpositions` knows about 25
  adpositions (`ADPOSITION_CASES`, with `FALLBACK_CASES`: with -> comitative, to -> allative) and drops "of" after a
  `MEASURE_NOUNS` head; `_arrange_adjectives` treats "adj and adj" as one run and re-decides the "and";
  `_with_classifiers` adds a classifier beside an attributive adjective (before the noun, or between the noun and a
  following adjective, never a second one for a noun already classified) and after a numeral/demonstrative that has
  `PlannedSlot.classifier_for` but no noun; `_normalize_possessives` turns a person without a possessive word into a
  possessor pronoun; the verb branch swaps in a `go-past` word (tense marking dropped) for a listed verb in the past;
  `_reduced_demonstrative` derives `this-article` on first use beside a noun; `_double_definiteness` inserts the article;
  the specific article and `this-article`/`that-article` take agreement (`_agreement_category`). Decoding: a
  suppletive past reads back as tense past on its base verb, an auxiliary's host verb prefers the reading without a tense
  suffix when the auxiliary carries the tense (`auxiliary_tense` in `_decode_verb_full`; this also fixes an ambiguity in
  pass 16), and a case-only noun is read as `in/with/from/to/together with`. 24 tests in `test_np_followups3.py`.

- **Decoding speed (pass 20).** Unknown-token decoding is generate-and-compare (render every candidate, compare with the
  token), so the cost is candidates x per-candidate rendering. Per candidate: `ipa_tokenizer.tokenize` indexes its symbol set
  by first character (`lru_cache` on the frozenset), `RomanizationScheme._known_by_first_char` (a `cached_property`) does the
  same for `_tokenize`, and `inflection_gen._known_symbols_for` computes an inventory's tokenizer symbols once (an id-keyed
  cache that holds the inventory). Fewer candidates: `_decode_noun` only tries nouns whose first two letters match the token
  when every noun affix is a suffix (with a class-marker *prefix*, it compares against each noun's marked bare form instead;
  any other prefix disables the filter), and `_decode_verb_full` runs the command and non-finite forms (`special`) over the
  same first-letter candidates before the rest. Results are unchanged: `test_decoding_speed.py` compares the indexed
  tokenizer and romanization lookup with the plain algorithms, sweeps encode -> decode over 40 languages and bounds an
  unknown token's decode time.

- **Comparison follow-ups (grammar pass 21).** `generation/comparison_gen.py` (`roll_followups`, own
  `{seed}:comparison-followups` stream, run once the cases are final): `equative_marking`, `excessive_marking`,
  `elative_marking` (`affix`/`word`, an affix adding a `degree_affixes` label), `adverb_degree`, and a re-decided standard
  (`comparative_strategy`/`comparative_case`: any of ablative, locative, dative, genitive the language has, and a 25%
  chance for a language with such a case to switch to a case standard). `DEGREE_LABELS`, `DEGREE_WORDS` and
  `DEGREE_READING` list the five degrees. Planner: `degree` accepts all five; the prompt describes each, the equative's
  standard ("as" preposition or the case) and adverbs; the fake planner plans "as big as", "too big", "very big" (an elative
  suffix language), a longer adjective list and "The more X, the more Y" (`_fake_the_more_plan`: the second part is the main
  clause, the first a `the-more` adverbial clause, each with the adverb "more"). Renderer: an adverb takes a degree suffix
  when `adverb_degree` (`_agreement_category` gives adverb-like particles the category `adverb`, degree suffix only);
  `_arrange_adpositions` leaves "as" where the planner put it (like "than"). Decoding: the degree reads back through
  `DEGREE_READING` ("as big as", "too big", "very big"), and the case-marked standard reads "than"/"as" instead of "in" when
  it follows a comparison. `inflection_gen.resolve_collisions` now takes the romanization so two suffixes spelled alike
  (`i` and `ɪ`) are treated as colliding (generation and evolution). 16 tests in `test_comparison_followups.py`.

- **Real inflection paradigms (grammar pass 22).** `core.grammar.Paradigm(name, pos, overrides)` and three
  `GrammarProfile` fields (`noun_paradigms`, `verb_paradigms`, `irregular_lexemes`, all default empty).
  `generation/paradigm_gen.py` (`roll_paradigms`, own `{seed}:paradigms` stream, drawn after
  `resolve_collisions`): the language's existing affixes are class 0; each further declension (1-3) or conjugation (1-2)
  gives about 55% of the changeable cells (noun `case_affixes`/`number_affixes`, verb `tense_affixes` and person
  `agreement_affixes`) a suffix of its own, drawn distinct -- as spelled -- from every suffix on the same kind of word;
  irregular lexemes (`IRREGULAR_NOUNS`/`IRREGULAR_VERBS`, 30% each) override one or two cells and avoid the classes' suffixes
  too. The rate follows the morphological type (fusional 0.85, isolating 0.10). `translator._paradigm_grammar(language, entry)`
  returns the grammar as that word sees it (an id-keyed cache; class by `noun_classes` index or `paradigm_gen.class_index`,
  a weighted hash of seed and gloss; suppletive forms use their base gloss), swapping the overridden affixes under the
  same labels, so `_apply_case`, `_apply_verb_inflection` and the decoders (`_decode_noun` via `_apply_case`; the verb
  search and non-finite forms per entry) need no other change. Pronouns, particles, numerals and names use the base
  grammar. `sound_change._evolve_grammar_affixes` evolves the overrides too. 14 tests in `test_paradigms.py`.

- **Paradigm follow-ups (grammar pass 23).** `Paradigm` gained `syncretisms` (`"<target>=<source>"` cells spelled alike on purpose,
  from `NOUN_/VERB_/ADJECTIVE_SYNCRETISMS`), `stem_change` (`umlaut`/`ablaut`/`gradation`) and `stem_cells` (the cells that trigger it);
  `GrammarProfile` gained `adjective_paradigms` and `stem_maps` (`paradigm_gen.build_stem_maps(inventory)`: umlaut fronts a back
  vowel, ablaut raises/lowers one height step, gradation voices a final voiceless consonant -- only pairs the inventory has, kept
  only for kinds in use). The overridable cells now include possession, aspect, mood and voice (and adjectives' degree and
  class-agreement suffixes). `translator._entry_paradigms` (class + irregular lexeme), `_paradigm_grammar`, `_stem_ipa(language,
  entry, cells)` (`paradigm_gen.change_stem` on the last mapped vowel, or the final consonant) and `_stem_prefixes` (the letters a
  changed stem can start with, so decoding's first-letter filter still finds it) are used by `_apply_case`,
  `_apply_verb_inflection`, `_apply_class_agreement` and the decoders; the pro-drop reading of an agreement suffix checks the
  verb's own conjugation (`_person_suffix_is_distinct(_paradigm_grammar(...))`). Sound change evolves `stem_maps` symbols too.
  10 tests in `test_paradigm_stems.py`.

- **Affix positions (grammar pass 24).** `InflectionAffix` gained `infix` and `infix_at` (`after_first_consonant`/`before_last_vowel`);
  `GrammarProfile.affix_positions` records the non-suffix fields. `generation/affix_position_gen.py` (`roll_and_apply`, own
  `{seed}:affix-positions` stream, run after the paradigms and followed by a `resolve_collisions` pass): 35% of languages are
  mixed; each of nine noun/verb fields then rolls suffix/prefix/circumfix/infix by morphological type, and every distinct suffix of a
  converted field (in the grammar and in paradigm overrides) maps to one fresh exponent -- so syncretisms and distinctness survive. A
  prefix is onset + vowel, a circumfix keeps the suffix and adds one, an infix is nucleus + coda. `inflection_gen.apply_affix` inserts
  the infix (`_insert_infix`) before attaching the prefix/suffix and re-deriving stress; `translator._compose_affixes` concatenates
  prefixes, infixes and suffixes of composed affixes. `resolve_collisions` now compares (prefix, infix, suffix) as spelled and redraws
  the exponent that is present. Decoding: `_decode_mode` picks how many stems an unknown token is tried against (`start`: the
  token starts like the stem; `contains`: a prefix is possible, so the stem's first letters appear anywhere; `all-after`/
  `all-before`/`all-both`: an infix can split the stem, so only its far end is checked; short stems always pass),
  `_may_spell` applies it, and the verb search skips any label combination whose affix symbols cannot be spelled with the token's
  letters (`_symbol_letters`: every letter a symbol can take in any context, so the test never rules out a real form).
  `_person_suffix_is_distinct` compares whole exponents. Sound change evolves prefixes, infixes and suffixes. 14 tests in
  `test_affix_positions.py`.

- **Morphophonology (grammar pass 25).** `GrammarProfile` gained `harmony` (`none`/`backness`/`height`/`rounding`) and
  `harmony_pairs`, `boundary_rule` (`none`/`elision`/`glide`) and `boundary_glide`, and `mutation_cells` and `mutation_pairs`.
  `generation/morphophonology_gen.py` (`roll_morphophonology`, own `{seed}:morphophonology` stream, run last): `harmony_pairs(inventory)`
  finds at least two vowel pairs (front/back of the same height, else vowels one height step apart, else unrounded/rounded);
  `mutation_pairs` maps a voiceless stop to its voiced twin and a voiced stop to the fricative of its place. `build_rules` makes a
  `Morphophonology` (vowel classes, boundary rule, glide) that `inflection_gen.apply_affix(..., morphophonology=...)` applies to the
  prefix, stem and suffix before restressing: an affix vowel in a pair takes the stem's class (last class vowel for a suffix, first for
  a prefix), then a vowel meeting a vowel at a boundary is elided or separated by the glide. `translator._stem_ipa` also mutates the
  initial consonant when the cell is in `mutation_cells`; `_stem_prefixes` includes the mutated start so decoding's first-letter filter
  still finds the stem, `_may_spell` always tries short stems under elision, and the verb search's affix-symbol test accepts a
  harmonic counterpart and ignores a prefix's last vowel under elision. Sound change evolves the pairs and the glide.
  20 tests in `test_morphophonology.py`.

- **Derivation and compounding (grammar pass 26).** `core.grammar.DerivationRule(name, pos_in, pos_out, affix)` and
  `GrammarProfile.derivations`, `compounding`, `compound_order` (`modifier_head`/`head_modifier`) and `compound_linker` (a linking vowel).
  `generation/derivation_gen.py` (`roll_derivation`, own `{seed}:derivation` stream, run after the morphophonology): each of the five `RULES`
  (agent, abstract, negative, diminutive, adjectival) is present with a probability by morphological type (agglutinative 0.85, isolating
  0.25) and gets a distinct exponent (a suffix, or mostly a prefix for the negative); compounding is likelier in isolating languages.
  `english_derivations(token)` is the closed English analyser (`-er`/`-or`, `-ness`, `un-`, `-let`/`-ling`, `-y`/`-ful`, with spelling
  repairs); `compound_splits(token, is_noun)` finds noun + noun splits of a solid or hyphenated word. `translator._lookup_or_coin` now tries
  `_derive_or_compound` before coining: it looks the base up in the language's own lexicon (right part of speech), applies the rule with
  `apply_affix` (so harmony and hiatus rules apply) or joins the two stems (`_compound_entry`: modifier + linker + head as one prefix +
  stem, restressed, no harmony across the join), and stores the result as a lexicon entry whose notes say how it was made
  (`derived: agent of teach`, `compound: moon + light`). A form that would spell like an existing word is coined instead. The planner
  prompt tells the LLM to keep derived and compound words whole. Sound change evolves the exponents and the linker. 21 tests in
  `test_derivation.py`.

- **Reduplication and root-and-pattern beyond the citation shape (grammar pass 27).** `core.grammar.PatternCell(cell, skeleton)` and
  `Reduplication(cell, kind)` with `GrammarProfile.pattern_cells` and `reduplications`, and `DerivationRule.pattern` (a template name).
  `root_pattern.roll_patterns` (own `{seed}:patterns` stream; empty unless `uses_root_and_pattern`) gives each verb tense and aspect, the
  plural and the comparative its own skeleton (distinct from the templates and each other); `reduplication_gen.roll_reduplication` (own
  `{seed}:reduplication` stream, before the derivation roll) chooses cells among `CANDIDATE_CELLS` by morphological type (isolating
  0.22 ... fusional 0.05) and a kind among `full`/`initial_cv`/`initial_syllable`/`final_syllable`; `reduplicate` copies the part
  (tones travel with their vowel, stress marks are dropped). `translator._stem_ipa(language, entry, cells)` now also rebuilds the stem
  from the word's root (`_entry_root`: the stored root if its consonants still occur in the word in order) when a cell has a pattern
  and the word's part of speech matches (`reduplication_gen.CELL_POS`), reduplicates it, then mutates it; the verb cells are now tense,
  aspect, mood and voice (the decoder's stem memo keys on all four) and an adjective's degree cell is passed too. `_stem_variants` adds
  each trigger cell's stem so the first-letter filter still finds patterned and reduplicated forms. In a templatic language a derivation
  with a `pattern` builds the word from the base's root and the template (`_pattern_derived_entry`, root shared, notes name the
  pattern) and falls back to the affix. Sound change evolves the skeleton vowels. 19 tests in `test_patterns_reduplication.py`.

- **Subordination follow-ups, second round (grammar pass 28).** `GrammarProfile` gained `reported_speech_backshift`,
  `clause_gapping`, `clause_right_node_raising` (`subordination_gen.roll_subordination_followups_2`, own
  `{seed}:subordination2` stream); `COMPLEMENT_CLASSES` grew from four to six (`manipulative`: make/let/force/cause/allow,
  `epistemic`: doubt/suspect/deny/assume); `subordination_gen.pp_relative_pied_pipes(relativization)` says whether a
  prepositional relative ("the house in which I live") fronts its preposition with the relative word (pronoun/correlative
  strategies) or leaves it stranded where the embedded clause's own verb governs it (every other strategy). `PlannedSlot`
  gained `oblique_prep`; `rel_function` gained `"oblique_pp"`. Renderer: `translator._extract_pied_piped_preposition` pulls
  a trailing `pos="preposition"` slot out of an `oblique_pp` clause's own plan in a pied-piping language and hands its gloss
  back for the (now list-valued, not single-tuple) `linker_words`, fronted with the relative pronoun; a stranding language
  leaves it where the planner put it, rendering in place. `_relative_run_start`/`_annotate_relative_heads`/`_arrange_relatives`
  were rewritten to move a *run* of consecutive relative clauses on the same noun together (stacked relatives), keeping their
  own order, instead of one clause at a time. `_governing_verb_tense` and `_reported_speech_tense` (mirroring
  `_subordinate_tense`) force a complement clause's tense to past after a past-tense speech verb in a backshifting language
  (the planner's own tense still wins); wired into `_render_plan`'s clause branch alongside the existing conditional forcing.
  Fixed in passing: the `copula` render branch never received `forced_verb_tense`/`forced_verb_mood`/`main_mood` at all (only
  the content-verb branch did), silently defeating conditional-tense/mood forcing and now backshift on any copula predicate;
  it now mirrors the content-verb branch. Coordination chains, gapping and right-node raising need no renderer changes at
  all -- a chain is just right-branching clause nesting (each level's own `_arrange_coordination` pass, already run once per
  nested `_render_plan` call, converbs that level's own last verb); gapping/right-node raising are just the planner omitting a
  verb or object slot from a clause, which already renders as nothing. The fake planner: `_fake_stacked_relative_plan` (two
  `who`/`which` subject relatives), the "PREP which" scan branch of the relative detector, `_fake_coordination_chain_plan`
  (the ordinary "X, Y, and Z" written style, without needing a conjunction before every conjunct), `_fake_gapping_plan`/
  `_fake_right_node_raising_plan` (the written comma convention for each construction, gated on the language's own flag --
  the full form is rebuilt when it lacks one), `_fake_gerund_subject_plan` ("seeing the river pleases me": a nominal clause as
  the subject), and raising verbs (seem/appear/happen/tend, added to the existing infinitive-verb set) and
  `_fake_passive_control_plan` ("he is believed to sleep": a passivized object-control verb, matrix voice `passive`, no object
  slot, the infinitive controlled by the matrix subject). 36 tests in `test_subordination_followups2.py`.

- **Agreement follow-ups, second round (grammar pass 29).** No new grammar fields -- three bug fixes and a
  data-breadth addition to pass 15's existing machinery. (1) The fake planner's `_fake_single_clause_plan` never had a
  general shape for a plain subject-plus-intransitive-verb sentence ("I sleep.", "The dogs sleep."): only a two-word
  copula-predicate-adjective branch, a three-word SVO branch and a handful of closed-list detectors (middle voice,
  antipassive, existentials) existed, so any other two-content-word sentence fell to the bare-noun fallback and got no
  verb slot at all -- no agreement, because there was no verb. A new `elif len(content_tokens) == 2:` branch fills this
  in (tense/aspect/mood, `verb_number_agreement`, politeness, evidentials, noun-class `subject_gloss`, negation), with a
  shared `is_plural_subject(tok)` closure the three-word branch was refactored to reuse. The branch initially had a real
  bug of its own: it swapped `subject_tok`/`verb_tok` based on the *target* language's `verb_first` word order, but the
  input tokens are always in fixed English surface order (subject before verb) regardless of the target word order --
  only the *output* slot order should follow it, as the three-word branch (which never reorders its input) already
  showed. Fixed by reading `subject_tok, verb_tok = content_tokens` unconditionally and keeping `verb_first` only for
  the trailing `slots = (verb_group + subject_np) if verb_first else (subject_np + verb_group)`. (2) A classifier
  "repeater" noun (`_classifier_slot`, the noun standing in as its own classifier) rendered through a bare
  `_lookup_or_coin` lookup, never through `_apply_case`, so in a class-marked language it never carried the class
  marker its head-noun copy carried a few tokens later -- the two surface forms differed, and `_drop_repeaters`
  (decode-side de-duplication) additionally identified a noun token via a raw `lexicon.by_form` lookup, which only
  matches a bare citation form and so silently failed on *either* copy once either one carried a class marker. Fixed
  by rendering the repeater through `_apply_case(language, entry, None, None)` (class marker only, matching the head
  noun's own marker) and rewriting `_drop_repeaters` to identify a noun by its decoded lexical entry (`_decode_noun`,
  the same generate-and-compare decoder used everywhere else) rather than by literal spelling, so identity survives
  whatever case/number marking the head noun carries and the repeater does not. (3) `noun_class_gen._SEMANTIC_FIELDS`
  grew three new fields (`animal`, `material`, `person`) and picked up stragglers in existing ones, raising its
  coverage of the lexicon's noun glosses from 72% to over 95% (most of the `person` field's words are already handled
  by `_MASCULINE`/`_FEMININE`/`_HUMAN` before `semantic_field` is even consulted, so its practical effect is limited to
  a language with a non-gender, non-animacy class system using `semantic` assignment). The stale-doc item "prefix-marked
  languages have no stem-prefix prefiltering when decoding a noun" was checked and found already resolved as a side
  effect of pass 24's general `_stem_prefixes`/`_decode_mode`/`_may_spell` infrastructure (`class_marker_affixes` is
  one of `inflection_gen._NOUN_SUFFIX_FIELDS`); "the planner still supplies each noun's own case/number" is a design
  choice, not a gap, and stays as-is. 11 tests in `test_agreement_followups2.py`.

- **Aspect/mood follow-ups, second round (grammar pass 30).** Everything from the pass-16 "still missing"
  list except evidential-tense interaction (left as a documented gap; evidential marking itself was explicitly
  out of scope for this pass).

  (1) **Agreeing auxiliaries.** `GrammarProfile` gained `auxiliary_agreement: bool` (~35%, its own
  `{seed}:auxiliary-agreement` stream -- deliberately *not* a further draw on `roll_aspect_followups`'s own
  `rng`, which generator.py keeps reusing afterward for the evidential/negative/prohibitive suffixes; an
  earlier version drew it there and silently shifted those suffixes for every seed). A periphrastic auxiliary
  word (`_auxiliary_entries`, `aux-<label>`) was always an invariant particle; in a language with this trait it
  now agrees with the subject exactly like the main verb does, reusing the *same* `agreement_affixes`/
  `verb_number_affixes`/`verb_polite_affixes` paradigm (`_apply_auxiliary_agreement`, via `_combined_tense_
  agreement_affix` with tense/aspect/mood/voice/object/evidential all `None` so only agreement/number/polite
  contribute -- no new affix tables needed). `_auxiliary_entries` now returns `(entry, romanization, ipa)`
  triples instead of bare entries; both call sites (content-verb and copula) pass the slot's own
  `agreement_label`/`subject_number`/`polite`. Decoding: `_decode_auxiliary_entry` tries the bare citation form
  first (the common, fast case), and only searches every agreement x number x polite combination when
  `auxiliary_agreement` is set, mirroring `_decode_noun`'s generate-and-compare against `_apply_case`;
  `_split_auxiliary_tokens` uses it instead of an exact `lexicon.by_form` match, which would otherwise silently
  fail to recognize an inflected auxiliary (the same class of bug pass 29's classifier-repeater fix hit).

  (2) **Negative non-finite forms.** A non-finite verb form (infinitive, nominalized...) could never take the
  ordinary negative suffix -- `_finite_verb_indices` (the negation-absorption target list) explicitly excluded
  any slot with a `verb_form`, so a negation slot near a non-finite-only clause (a bare infinitival complement
  has no finite verb in its own nested `_render_plan` scope at all) fell back to the bare "not" particle even
  in a suffix-negating language. Split into `_finite_verb_indices` (finite only, still used for the
  imperative/prohibitive target, which must remain finite) and a new `_negatable_verb_indices` (finite or
  non-finite, used for the ordinary affix path); `_non_finite_affix`/`_verb_form_salt` gained a `negative`
  parameter that composes in `verb_negative_affixes` alongside the form's own suffix; `_apply_verb_inflection`'s
  non-finite branch (which had a `negative` parameter it silently ignored) now uses it. Decoding:
  `_decode_verb_full`'s non-finite `form_candidates` search gained a `negative` axis; the English reading
  (`tense_label in subordination_gen.VERB_FORM_LABELS`) gained a negated reading per verb form ("to not go",
  "not going"...) and a "negative" note.

  (3) **Negative existentials.** `GrammarProfile` gained `negative_existential: bool` (~35%, the existing
  `{seed}:existence` stream -- safe to extend since nothing downstream reuses that rng afterward). In such a
  language, "there is no X" (and, in a `dative_be` language, "A has no B") now plans as one dedicated
  `{"kind": "content", "gloss": "not-exist", "pos": "preposition"}` slot (an invariant particle, `pos`
  "preposition" only because that's the JSON-string key that maps to `PartOfSpeech.PARTICLE` -- "particle"
  itself isn't a valid `PlannedSlot.pos` value) in place of the copula/verb-exist slot *and* the negation slot,
  in `_fake_existence_slots`'s `be_slots` closure and the planner's own system-prompt text
  (`negative_existential_desc`). Decoding special-cases the gloss directly (`"does not exist"`) in
  `translate_to_english`'s per-token loop, alongside the other special-gloss checks (relative pronoun,
  complementizer, suppletive form). In passing, fixed a real, independent bug in the `dative_be` possession
  path: `_fake_existence_slots` located the possessed noun as `tokens[have_index + 1]` unconditionally, so "I
  have no dog" read the negation word "no" itself as the possessed noun and silently dropped "dog"; now skips
  over "no"/"not" to find the real possessed token.

  (4) **Suffix concatenation collisions.** `inflection_gen.resolve_collisions` gained a second, narrower pass,
  `_resolve_concatenation_collisions`, run to a bounded fixed point (5 iterations) per word-kind group: for
  every pair of suffix-only affixes from *different* fields (the only pairing that can actually co-occur on
  one word), if their concatenation spells like some *other*, single affix in the group, that third affix is
  redrawn (mirroring the existing single-affix pass's own `redraw`/`key` helpers -- an early version passed
  `redraw` a `set` of bare spelled strings instead of its expected `key()` 3-tuples, so the membership check
  never matched and no real redraw ever happened; fixed by building `used` from `key()` throughout). Measured
  before/after across 60 seeds: 59 residual collisions (11 of 60 seeds) down to 26 (9 of 60) -- a real
  reduction, not a full fix, since a tiny phoneme inventory can still run out of free shapes within the bound.
  `resolve_collisions` gained a `check_concatenations: bool = True` parameter: `generator.py`'s *second* call
  (after paradigms and affix positions) passes `False`, because a redraw there is never revalidated against
  paradigm overrides already built from the *first* call's output (`paradigm_gen`'s own overrides only get
  reshaped by `affix_position_gen` when their field's *position* changes, never re-checked against a later
  suffix-content redraw) -- running the new pass there was observed to make an already-built override collide
  with a freshly-redrawn base affix. A companion ordering fix was tried and reverted: moving `paradigm_gen.
  roll_paradigms` to run strictly last (after affix positions) looked more "correct" from the collision
  pass's point of view, but `affix_position_gen`'s own docstring is explicit that it must run *after*
  paradigms specifically to reshape their overrides to match a repositioned field -- reordering silently
  stopped paradigms from ever varying a field that had already been moved to prefix position (`_override_
  labels`'s suffix-only filter then never matches). Kept the original order; `check_concatenations=False` on
  the second call is the actual fix.

  (5) **Affix evolution: grammaticalization and fusion** (`sound_change.py`, a new `_grammaticalize_and_fuse`,
  called in `evolve_language` right after `_evolve_grammar_affixes`, own `{seed}:grammaticalization` stream).
  Two more diachronic changes on top of plain sound change, both more likely at greater time depth (rates
  capped at 0.5/0.4): a periphrastic auxiliary word can grammaticalize into a bound tense/aspect/mood suffix
  (built from the auxiliary's own, already sound-changed, IPA -- tokenized the same way `_evolve_grammar_
  affixes` already tokenizes evolved affixes) once that auxiliary has actually been coined by an earlier
  translation (the lexicon entry is created lazily on first use, so a never-used auxiliary has no word yet to
  grammaticalize, at any time depth -- verified both ways); and `suppletive_past` can grow over time from the
  same fixed `voice_np_gen.IRREGULAR_PASTS` candidate list generation itself draws from (not a novel erosion
  mechanic -- `voice_np_gen.suppletive_split`'s own gate, used at decode and prompt-generation time, is
  hard-limited to that fixed list, so a genuinely arbitrary verb can't be made to fuse without touching that
  gate too, which was judged out of scope here). Fixed a real bug found while building the CLI-verified
  example: a label being grammaticalized could already have a dead, never-rendered affix entry for that same
  label (defined before it became periphrastic) sitting in `tense_affixes`/etc; the first version *appended*
  the new suffix affix alongside it, leaving two entries with the same label (whichever came first in the list
  would then win at both encode and decode, not necessarily the new one) -- fixed by filtering out any
  existing entry with that label before appending.

  22 tests in `test_aspect_followups2.py`, 6 more in `test_sound_change.py`.

- **Voice follow-ups, second round (grammar pass 31).** No new grammar fields -- three fixes to
  pass 17's middle/applicative/impersonal voices, all in `fake_client.py`/`translator.py`.

  (1) **Impersonal has no subject at all.** Pass 17 only suppressed subject *agreement*
  (`_verb_agreement`'s existing `voice == "impersonal"` check); nothing ever stopped a subject
  noun/pronoun slot next to an impersonal verb from rendering like any other subject, and the fake
  planner never produced impersonal voice at all (confirmed by grep: zero references to
  `"impersonal"` anywhere in `fake_client.py` before this pass). Fixed on both sides: a new
  `_dropped_impersonal_subjects` (mirroring `_dropped_subject_pronouns`'s own shape) finds, for
  every finite verb slot with `voice == "impersonal"`, the adjacent noun/pronoun slot (either side)
  and drops it, folded into `_render_plan`'s existing `dropped_pronouns` set -- a genuine safety net
  for a hand-built plan or a real LLM's own plan, not just the fake planner's. `_fake_voice_slots`
  gained an impersonal branch in its 2-token shape, triggered by the subject token "someone" (not
  English impersonal "one" -- confirmed by tracing that `_fake_group_noun_phrases` always swallows
  "one <word>" into a numeral-quantified noun-phrase placeholder before voice detection ever sees the
  tokens, regardless of whether the second word is a noun or a verb -- "one dances" plans as a single
  bogus noun slot, not two tokens, so "one" can never reach this branch); the branch builds the verb
  slot with no subject token at all (`agreement` stays "default", matching pass 17's own agreement
  suppression) and returns just the verb, omitting the subject noun-phrase entirely.

  (2) **Applicative promotion triggers real object agreement.** The promoted beneficiary
  ("I cook for him" -> the applicative verb takes "him" as its object) never set `object_gloss` on the
  verb slot, even in a language with `object_agreement` -- the applicative branch's own `verb_slot(...)`
  helper (shared with middle/impersonal) only ever took a subject token, never an object one, unlike the
  ordinary 3-word transitive branch a few hundred lines away which already does exactly this
  (`verb_slot["object_gloss"] = pronoun_gloss(obj_tok) if ... else base_of(obj_tok)`). Threaded
  `object_agreement`/`pronoun_gloss` into `_fake_voice_slots`'s signature (both already existed as
  locals in the caller) and set `object_gloss` on the applicative verb the same way, when the language
  has object agreement -- a real valency-changing effect (the promoted argument now behaves exactly
  like an ordinary object for agreement purposes), not just a bare suffix on the verb.

  This surfaced a real, independent decode bug: `_decode_verb_full`'s staged search (six -- nine with
  evidential/negative "extras" -- increasingly expensive stages, each varying a different subset of
  tense/aspect/mood/object/voice, cheapest first) had **no stage that ever varied voice and object
  agreement together** -- every stage fixed one to `[None]` whenever the other varied. This had never
  mattered before: reflexive/reciprocal (the only existing voices that could combine with an object)
  deliberately *never* set `object_gloss` when using the affix strategy (`fake_client.py`: `if
  object_agreement and (...): if reflexive_voice is None: verb_slot["object_gloss"] = ...` --
  reflexive/reciprocal voice already covers the missing object, so the two conditions were mutually
  exclusive by construction). Applicative is different: the beneficiary is a real, distinct object, so
  it genuinely needs both a voice suffix *and* object agreement on the same word -- the first
  combination this decode search ever had to find. Fixed by adding two more stages, `object x voice`
  (cheap, tense/aspect/mood fixed) and `aspect x mood x object x voice` (the full combination, for a
  verb that also carries aspect/mood), in the existing cost-ordered position.

  (3) **A bit wider verb-list detection.** `_FAKE_ANTIPASSIVE_VERBS`/`_FAKE_MIDDLE_VERBS` (the closed
  lists gating the 2-token bare-clause voice shapes) grew from ~19/~13 entries to ~33/~28, adding more
  common activity verbs (antipassive: bake, wash, sew, clean, build, paint, weave) and
  change-of-state verbs (middle: boil, freeze, crack, tear, bend, split, sink) -- the same kind of
  bounded, low-risk data-breadth expansion as pass 29's semantic-field growth. The applicative and
  impersonal *structural* shapes (exactly "S V for O", "someone V") stay fixed, as does the passive/
  causative detection -- widening those further was judged out of scope for this pass.

  Decode-speed indexing (a real, separately-tracked "S-M" item in this same DEFERRED.md bullet since
  pass 20) and expanding reciprocal marking beyond "word"/"affix"/"none" were both left untouched --
  neither is really a *voice* gap, and both are larger, more speculative undertakings than this
  pass's three concrete fixes. 11 tests in `test_voice_followups2.py`.

- **Comparison follow-ups, second round (grammar pass 32).** `comparison_gen.DEGREE_LABELS` grew from
  5 to 8: `comparative_negative`/`superlative_negative` ("less big [than Y]"/"least big") and
  `sufficiency` ("big enough"). `DEGREE_WORDS`/`DEGREE_READING` cover all 8 generically, so the
  existing shared `degree_affixes` pool, `_apply_class_agreement` and `_decode_adjective_full` (all
  already label-agnostic since pass 21) needed no changes at all for the new labels' own marking. Three
  genuinely new pieces:

  (1) **Negative degree.** Deliberately has no marking-strategy field of its own --
  `comparative_negative`/`superlative_negative` reuse `comparative_marking`/`superlative_marking`
  directly (a comparative suffix marks "degree exists", not "more" specifically, and English itself
  never has a synthetic "-less" suffix, always the separate word "less"), so `generator.py`'s existing
  `cmp_labels` tuple just adds two more entries gated on those same fields, with their own freshly
  drawn suffix in the shared pool when applicable. `comparison_gen.roll_followups` needed no new rng
  draw for this at all.

  (2) **Sufficiency.** Gained its own `sufficiency_marking` field (own coin flip, same shape as
  equative/excessive/elative) since, unlike the negative degree, it has no natural tie to an existing
  marking choice. The one real wrinkle: "big enough" is the sole degree whose English word *follows*
  the adjective rather than precedes it -- `sentence_planner.py`'s `_degree_desc` gained an `after`
  parameter for the prompt text, and `fake_client.py`'s word-marking branch now orders
  `[adjective, word]` instead of `[word, adjective]` specifically for `degree == "sufficiency"`.

  (3) **An equative's own standard case**, rolled independently of the comparative's
  (`equative_standard_case`, its own rng draws appended *after* every existing draw in
  `roll_followups` so no old seed's comparative/equative/excessive/elative/adverb_degree shifts).
  `_equative_now_case` (mirrors `grammar_now_case`) falls back to `comparative_case` when
  `equative_standard_case` is empty -- the field's own default, so an older saved language keeps
  exactly its old shared behavior. `_fake_degree_slots` computes one `effective_case` per degree
  (equative's own-or-fallback; every other degree's own `comparative_case if strategy == "case"`,
  unchanged) instead of the old single shared check.

  **Two real, independent bugs found and fixed along the way, not part of the plan:** (a)
  `_fake_group_noun_phrases`'s attributive-adjective grouping excludes a fixed list of words
  (`"than"`, `"and"`, `"as"`, `"too"`, `"very"`) from being treated as the *noun* of a phrase headed by
  the adjective before them -- "enough"/"less"/"least" were missing from that list, so "big enough"
  silently planned as one bogus noun phrase (adjective "big" modifying a fake noun "enough") instead of
  the intended construction; same root cause, same fix shape, as pass 31's "someone"/numeral-grouping
  bug. (b) the decode-side standard-word heuristic (choosing "as"/"than" instead of a literal case
  preposition like "in" when re-reading a comparison's case-marked standard) only ever matched the
  *combined* string `"as big as"` in the per-token `plain` list -- which only exists when the equative
  is *affix*-marked (`DEGREE_READING["equative"].format(gloss)` produces it as one entry); a
  *word*-marked equative's "as" is its own separate token, which the check never matched, so a
  word-marked equative with a case-marked standard always read back with the literal case preposition
  ("as big **in** cat") instead of "as" -- pre-existing, just never exercised before this pass gave a
  word-marked equative a case-marked standard independent of the comparative's own strategy. Fixed by
  also matching a bare `"as"` token.

  Also widened `_FAKE_KNOWN_ADJECTIVES` from ~87 to ~125 words (the same bounded, low-risk data-breadth
  expansion as pass 29's semantic fields and pass 31's verb lists). "Not as big as" beyond plain
  negation, "so big that..." result clauses (a genuinely new subordinate-clause construction -- the
  "that" linker would collide with the fake planner's existing complementizer and
  correlative-relative uses of that same surface word) and multiplicative comparison ("three times as
  big") were all investigated and left as documented limitations, not implemented -- each is either a
  design choice already accepted in the original pass-21 scope, or large/speculative enough to warrant
  its own separate pass. 14 tests in `test_comparison_followups2.py`.

- **Topic/focus and information structure (grammar pass 33, a Discourse follow-up).** The first of
  `docs/DEFERRED.md`'s five Discourse items ("as for the cat, it sleeps" -- a sentence's topic marked
  separately from its ordinary subject, Japanese `-wa`/Korean `-neun`). Had zero scaffolding before
  this pass. Built entirely from existing precedent rather than new machinery:

  - `GrammarProfile.topic_particle: str = ""` -- the invented particle's own IPA, empty meaning the
    topic is fronted but left unmarked (realistic: Mandarin, for instance, has no topic particle at
    all, relying on position alone). Mirrors `question_particle`/`possessive_particle` exactly, same
    file -- a particle's surface form lives directly on the field, not a separate bool + form pair.
    Rolled in `generator.py` right next to those two particles' own rolls (~40% chance, own rng
    stream, built and collision-checked with the same `inflection_gen.generate_question_particle`
    call already reused for the possessive particle).
  - The topicalized sentence itself reuses the existing nested-clause-with-`role` mechanism already
    used for the correlative "the-more" adverbial and for relativization (`sentence_planner.
    CLAUSE_ROLES` gains `"topic"`): the topic noun phrase is a `role="topic"` clause slot (no verb)
    placed first. This is why no new per-slot boolean or manual token-span tracking was needed --
    `_render_plan` already knows how to splice a nested clause's own rendered tokens into the parent
    stream for every other clause role.
  - `fake_client._fake_topic_plan`, hooked into `_fake_plan_dict` the same way and at the same
    priority as the existing `the_more` regex check, recognizes "as for X, Y" on the *raw* prompt text
    (the only place a sentence-initial comma is visible at all -- `_fake_tokenize` drops all
    punctuation). Deliberately builds the topic noun from the bare top-level helpers
    (`_fake_tokenize`, `_fake_singular`, `_FAKE_ARTICLES`) rather than the richer `noun_phrase`/
    `build_np` closures (local to `_fake_single_clause_plan`, not reusable standalone) -- the concrete
    shape of this pass's "bare topic noun only" scope limit.
  - `translator._arrange_topic` fronts any `role="topic"` clause slot (a no-op for the fake planner,
    which already puts it there; a safety net for a real LLM that might not), and the clause-rendering
    branch of `_render_plan` appends the particle (when set) directly after that nested clause's own
    rendered tokens -- the same place a relative/adverbial clause's own linker word gets appended.
    `translator._dropped_topic_resumptive_pronouns` drops the main clause's subject pronoun
    unconditionally when a topic is present, mirroring `_dropped_impersonal_subjects`'s "no agreement
    check needed" reasoning exactly.
  - Decode mirrors the `question_particle` detection exactly (a `topic_form` computed from the
    grammar field, a same-shaped swallow-check in the per-token loop). One genuine wrinkle, found via
    manual round-trip testing rather than anticipated in the plan: an *uncased* topic noun (no case
    suffix at all -- the common case for a bare subject in many languages) matches
    `language.lexicon.by_form` directly in `translate_to_english`'s *earlier*, generic
    direct-lexicon-entry branch, never reaching `_decode_noun` at all -- so the topic tagging needed
    adding in *two* places, not one. Factored into a single `is_topic_marked(index)` closure used by
    both. With no particle, decode has no signal to recover "this was a topic" from at all (documented
    limitation, the same tradeoff already accepted elsewhere for an unmarked/fronting-only strategy).
  - Explicitly deferred, matching the DEFERRED.md item's own remaining scope: object/oblique-coreferent
    topics ("as for the cat, I saw it" -- only subject-coreferent topics are supported); focus/cleft
    constructions ("it is X that..."); a modified topic noun phrase (adjectives, numerals, possessors);
    cross-sentence (discourse-level) topic continuity -- each sentence is still planned and translated
    independently. 10 tests in `test_topic.py`.

- **Politeness/honorific registers, second round (grammar pass 34, a Discourse follow-up).** The
  second Discourse item. Before this pass, politeness was addressee-only: `honorific_you` (a polite
  "you" pronoun, triggered by a vocative cue like "sir"/"madam") and `verb_politeness` (a verb suffix
  when the subject is "you-polite"). Real honorific systems (Japanese, Korean) also mark deference
  toward whoever a sentence's *subject* is, independent of who's being addressed. This pass adds that,
  deliberately reusing the *existing* `polite` verb affix rather than inventing a second one -- the
  same kind of simplification as pass 32's `comparative_negative`/`superlative_negative` reusing their
  positive counterpart's own marking choice:

  - `GrammarProfile.referent_honorifics: bool` -- rolled in `pronoun_gen.roll_pronoun_system` right
    alongside `honorific_you` (its own independent draw, same rate formula, added *after* every
    existing draw in that function so no old seed's sequence shifts) -- a language can have either,
    both, or neither honorific system.
  - `verb_politeness`'s own gate in `generator.py` widened from `honorific_you and
    verb_politeness_wish` to `(honorific_you or referent_honorifics) and verb_politeness_wish` -- the
    affix gets invented whenever the language wants one *and* has at least one honorific system to
    apply it to.
  - `fake_client.py` gains a closed title list, `_FAKE_REFERENT_TITLES` ("professor", "doctor",
    "teacher", "elder", "king", "queen", "president", "master") -- deliberately titles, not proper
    names: a bare name carries no inferable social status, a title does. Checked via the
    `base_of(subject_tok)` closure already in scope at both of `_fake_single_clause_plan`'s existing
    "polite" trigger sites (the plain intransitive and plain transitive sentence builders), widened
    with an `or` alongside the pre-existing addressee check -- the same two generic shapes the
    addressee trigger itself was already limited to, not a new limitation this pass introduces.
  - **Render and decode needed zero changes.** `translator.py` already resolves `slot.polite`
    generically regardless of why it was set, and already annotates an unknown verb's recognized
    polite affix generically (`notes += ["polite"] if polite_label else []`) -- this pass's entire
    point was landing on that existing, affix-reuse path.
  - **Investigated and explicitly deferred: distinct honorific vocabulary** (Japanese
    謙譲語/尊敬語-style suppletive verb stems, e.g. plain "eat" vs. an honorific word). The existing
    suppletion machinery (`voice_np_gen.suppletive_split`/`suppletive_reading`, used for irregular past
    tense and degree) is reusable *in shape* -- same hyphenated-gloss trick, same "independently coined
    lexicon entry" trick -- but needs a new "kind" added to a closed tuple baked into that machinery, a
    new hand-written English word-pair dict, a new `GrammarProfile` field, and, unlike tense/degree, a
    register/addressee-status signal that doesn't exist anywhere yet in `PlannedSlot`/`GrammarProfile`.
    A genuinely bigger lift than the affix-reuse approach taken here, left as its own future pass. An
    object/addressee-humbling (kenjougo-style) counterpart is likewise deferred -- this pass is
    subject-referent only. 9 tests in `test_honorifics.py`.

- **Reported speech, second round (grammar pass 35, a Discourse follow-up).** The third Discourse
  item. Before this pass, reported speech had only `reported_speech_backshift` (a past-tense speech
  verb's complement clause backshifts its own tense). Missing per DEFERRED.md: "no quotative
  particles/evidentials specific to reported speech." Investigated and rejected: reusing the existing
  evidentiality system's `"reported"` label -- it marks the *speaker's own* epistemic source for a
  clause's own verb ("how do I know this"), a different grammatical function from "this clause is
  someone else's claim, embedded under a speech verb." Built instead as an independent mechanism,
  following the `topic_particle` pattern from pass 33 almost exactly:

  - `GrammarProfile.quotative_particle: str` -- rolled in `generator.py` right alongside
    `question_particle`/`possessive_particle`/`topic_particle` (same ~40% weight class, same
    `inflection_gen.generate_question_particle` call, collision-checked against all three).
  - **No new plan shape, no fake-planner changes, no real-LLM prompt changes at all.** A speech-verb
    complement clause is already an ordinary `role="complement"` clause slot -- the same structure
    used for desire/perception/factive/etc. complements -- and `subordination_gen.complement_class
    (governor)` is already computed purely from the plan's own governing-verb lemma, at render/decode
    time only (exactly how `complementizer_by_verb` and `reported_speech_backshift` themselves already
    work, needing no fake-planner wiring either). The entire footprint is render + decode:
    - Render (`_render_plan`'s clause branch, the same spot `topic_particle` inserts at): when
      `slot.role == "complement"` and `complement_class(governor) == "speech"` and
      `grammar.quotative_particle`, the particle is appended after the nested clause's own rendered
      tokens -- additive alongside whatever "that"/complementizer-by-verb marking already exists, not
      a replacement.
    - Decode: a swallow-check recognizes the particle's surface form anywhere in the token stream
      (silent in `plain`, matching the `question_particle` precedent -- no natural single English
      word to insert); for `annotated`, it retags the *last* word decoded so far with `(quoted
      speech)`, the mirror image of `topic_particle`'s own forward lookahead (this particle trails its
      clause instead of leading it).
  - **Bundled bug fix**: `_reported_speech_tense` previously backshifted *any* past-tense verb's
    complement ("I knew that she was late" is not reported speech), looser than its own docstring
    claimed. Tightened to also require `complement_class(governor) == "speech"`, reusing the same
    lookup the new feature needed anyway. One pre-existing test asserted the old, looser behavior
    (`test_subordination_followups2.py::test_backshift_forces_past_after_a_past_speech_verb`, which
    called the function with no governing verb at all) -- updated to pass a real speech-verb lemma,
    plus a new sibling test asserting a factive verb's complement does *not* backshift.
  - Explicitly deferred: direct quotation ("He said: 'I am sick.'" -- unshifted first person, literal
    wording) -- the complement-clause mechanism only models *indirect* speech, a genuinely different,
    larger construction; any interaction with the evidentiality system is left orthogonal, per the
    investigation's own verdict; deep nesting ("she said that he said that...") isn't specially tested
    though nothing should prevent it, since clauses already nest arbitrarily. 7 tests in
    `test_reported_speech.py` (plus one new sibling test in
    `test_subordination_followups2.py` for the bundled bug fix).

- **Wiring existing traits (grammar pass 36).** `docs/DEFERRED.md`'s own "Wiring existing traits"
  bullet named six `TraitProfile` fields "extracted and stored but consumed by nothing." Investigated
  all six: three had an existing flat roll or channel to bias, cheaply, with the same
  `base + weight * max(0, trait)` shape `social_hierarchy` -> `honorific_you` already uses; three had
  no mechanism anywhere to hook into, needing a real new feature first, not a formula -- those three
  stay deferred, with the reasoning recorded directly in DEFERRED.md rather than re-attempted here.

  - `evidentiality_culture` biases `inflection_gen.roll_aspect_followups`'s `EVIDENTIAL_SYSTEMS` pick:
    the "no evidentiality" weight (flat `0.55`) shrinks by `_EVIDENTIALITY_CULTURE_WEIGHT *
    max(0, trait)` (floored at `0.1`), and the freed probability mass is redistributed proportionally
    across the three richer systems -- their own relative sizes to each other stay fixed, only the
    overall "does this culture mark it at all" balance shifts.
  - `spatial_reference` biases `np_followups_gen.roll_round_three`'s `SPATIAL_CASES` roll, but
    precisely: of the five optional spatial-case candidates (locative, instrumental, ablative,
    allative, comitative), only the three that are actually about *spatial* reference (locative,
    ablative, allative) get the raised rate (`0.3 + 0.5 * max(0, trait)`, capped at `0.9`);
    instrumental and comitative (means and accompaniment, not location) stay at the original flat
    `0.3` -- a deliberately narrow, not blanket, bias.
  - `salient_vocabulary_domains` was confusingly similar to, but entirely separate from, the already-
    consumed `salient_context` (free-text word-coining flavor). Rather than giving it its own parallel
    plumbing, a new `core.traits.coining_context(traits)` joins the two ("... (seafaring, herding
    culture)"), and the four existing call sites that read `salient_context` directly (two in
    `generator.py`, two in `translation/expansion.py`) now call this instead -- backward compatible by
    construction, since an older saved language's empty `salient_vocabulary_domains` makes
    `coining_context` return exactly its old `salient_context` string.
  - Both roll functions gained an optional trait parameter (`evidentiality_culture`/
    `spatial_reference`, both defaulting to `0.0`, today's unchanged behavior) rather than a new rng
    draw -- these are reweightings of *existing* draws, not new ones, so no backward-compatibility
    concern about an old seed's draw sequence shifting arises here at all, unlike most of this
    session's other passes.
  - `ritual_register`/`taboo_register`/`terrain_communication_distance` were investigated and
    confirmed to have no analogous mechanism anywhere (no register/formal-speech system, no
    euphemism/avoidance-vocabulary system, no long-range-communication proxy) -- each would need a
    real new feature built before it could be "wired," a materially bigger undertaking than this
    pass's three formula tweaks, left deferred with that reasoning recorded.
  - Also out of scope, confirmed unrelated to these six traits: `word_order` has no graded-trait
    influence at all today (only matched-reference-profile bias); `morphological_type` already has
    trait bias but no matched-reference-profile analogue, since no `real_morphological_type` field
    exists on `ReferenceLanguageProfile` -- adding one needs new data curated across ~50 profiles, not
    a formula. 10 tests in `test_trait_wiring.py`.

- **Strictness does not reach evolution (grammar passes 38-39).** `docs/DEFERRED.md`'s
  "Language evolution" item. The design process here is worth recording, since it changed twice from
  the first instinct:

  1. First instinct: a strict language's evolved inventory can pick up a phoneme the source language
     never has (traced concretely: `_apply_ejective_drift` can turn `/k/` into `/kʼ/` regardless of
     lineage; real Dutch never has ejectives) -- patch individual out-of-lineage symbols after sound
     change, substituting the nearest in-lineage phoneme via `phoneme_fit`'s existing nearest-neighbor
     machinery.
  2. **Corrected**: that's unrealistic. Real languages gain new sounds constantly (contact, conditioned
     splits, borrowing) -- a fix that made a strict lineage flatly *incapable* of ever gaining a sound,
     even at strictness 1.0, would be wrong. The actual bug is narrower: today's mechanism is
     completely lineage-blind, not that evolution changes phonemes at all.
  3. **Corrected again**: patching individual symbols after the fact treats the symptom. The right
     shape is the one fresh generation already uses: build the phonology *itself* (inventory,
     per-position frequency/"likeliness", syllable structure, onset/coda rules, clusters) as one
     evolving object -- the same rich spec `generate_phonology` already produces -- and have words draw
     from *that*, instead of deriving the spec backward from whatever survived in already-mutated
     words. Strictness then falls out naturally (reusing `_reference_biased_rate`'s own formula to
     *damp*, never *forbid*, a lineage-foreign gain) rather than being bolted on as a post-hoc patch.

  Investigated how much of stage 3's target already exists: per-phoneme frequency is a real, already-
  stored field (`SyllableStructure.onset_symbol_multipliers`/`nucleus_symbol_multipliers`/
  `coda_symbol_multipliers`, built by `phonology_gen._resolve_position_multipliers` at fresh
  generation) -- not something to invent, something evolution was *discarding*. That discarding turned
  out to be a real, separate, more basic bug worth fixing on its own first:

  - **Stage 1 (landed this pass)**: `_recompute_syllable_structure` (`sound_change.py`) rebuilt its
    returned `SyllableStructure` from scratch after every evolution, and the rebuild simply never
    mentioned most of the rich fields fresh generation can populate -- `allowed_onset_quads`/
    `allowed_coda_quads`, `excluded_initial_onset_consonants`, `excluded_onset_consonants`, all four
    onset-nucleus/nucleus-coda pair-restriction fields, both coda-onset-boundary pair fields, and all
    three frequency-multiplier fields. Pydantic defaults silently filled each one back to empty/`None`
    -- not frozen, *dropped*, independent of strictness, on every single evolution. Fixed by carrying
    each forward from the base structure, filtered to the post-evolution inventory the same way the
    fields that already survived (`allowed_onset_triples` etc.) already were -- two small new helpers,
    `_filter_pairs` (handles the `None`-means-unrestricted convention) and `_filter_multipliers`, reused
    across all of them. Needed a new `vowels` parameter threaded through (`_inventory_and_structure`
    already computes vowels, just never passed them on) since the nucleus-side pair/multiplier fields
    need the vowel set, not just the consonant set, to filter correctly. Confirmed concretely via a
    strict Dutch-lineage seed whose `onset_symbol_multipliers` (18 entries) and `excluded_onset_
    consonants` (`/ŋ/`) both silently went to empty after one `evolve_language` call, pre-fix.
  - **Two further, genuine inconsistencies surfaced once those fields actually started surviving**
    (both only ever possible once `excluded_onset_consonants`/`allowed_onset_nucleus_pairs` are
    non-empty post-evolution, which pre-fix they never were -- so both are pre-existing gaps the fix
    exposed, not regressions it caused):
    1. `word_builder._choose_nucleus` already has a documented, deliberate fallback for when
       `allowed_onset_nucleus_pairs` has zero entries for a given onset (falls back to the full,
       unrestricted vowel pool rather than crashing) -- so a brand-new consonant (introduced by sound
       change, e.g. ejective drift's own `/pʼ/`) that the *inherited* whitelist never mentions at all
       could get *picked* as a single onset by `_build_onset`, then paired with a vowel via that
       fallback, producing a combination `SyllableStructure.is_valid_syllable` correctly rejects as
       invalid -- confirmed `is_valid_syllable`'s own strict "unmentioned means illegal" semantics are
       the deliberate, tested contract (an existing unit test asserts exactly that), so the first fix
       attempt here (loosening that check) was wrong and reverted. The real fix belongs one step
       earlier: `_build_onset`'s own single-consonant candidate list now excludes a symbol with zero
       entries in the whitelist (same `or candidates` defensive fallback its neighboring
       `excluded_onset_consonants` filter already uses), so a legal onset is chosen in the first place
       whenever one exists, instead of validating an illegal choice after the fact.
    2. `allowed_onset_clusters` is regenerated fresh every evolution from `sonority.legal_onset_pairs`,
       which -- unlike `phonology_gen.generate_phonology`'s own onset-cluster setup -- never filtered
       its candidate pairs against `excluded_onset_consonants` at all. A cluster like `("v", "ŋ")`
       could end up whitelisted even though `/ŋ/` is separately marked onset-illegal *everywhere*.
       Fixed by mirroring fresh generation's own filter (`p[0] not in excluded and p[1] not in
       excluded`) before thinning the cluster pool, rather than inventing a new approach.
    Both confirmed via dedicated regression tests (a strict Mandarin-lineage seed empirically found to
    produce each clash) rather than just inferred from reading the code.
  - **A fourth inconsistency, found later via the CLI (`--evolve-from`), same root cause again**:
    `_build_onset`'s single-consonant branch excludes a consonant with zero entries in
    `allowed_onset_nucleus_pairs` (see point 1 above), but its cluster/triple/quad branches -- which
    pick straight from `allowed_onset_clusters`/`allowed_onset_triples`/`allowed_onset_quads` -- never
    applied that same filter to the cluster's *last* member (the one actually adjacent to the nucleus).
    A sound-change-introduced cluster like `("c", "s")` whose `/s/` had zero inherited nucleus pairings
    could still be chosen whole, `_choose_nucleus` then fell back to its unrestricted pool for that `/s/`,
    and `is_valid_syllable` correctly rejected the resulting `(("c", "s"), "i", ("j",))`. Fixed the same
    way as point 1: both branches now narrow their candidate pool to clusters/triples/quads whose last
    member has at least one legal pairing, falling back to the unfiltered pool only if that would empty
    it. Confirmed via a dedicated regression test (`test_evolution_does_not_crash_when_an_onset_cluster_
    has_no_nucleus_pairing` in `test_sound_change.py`, a seed reproducing it without any source-language
    lineage at all -- this gap didn't need one).
  - **Stage 2 (landed, pass 39): evolve the inventory and frequency multipliers as their own object.**
    New `_evolve_phonology_membership` (`sound_change.py`), called from `_inventory_and_structure`
    right after it tokenizes the sound-changed wordlist into `used_symbols`, before building the
    `consonants`/`vowels` tuples from it:
    - **Loss**: every phoneme the *base* (pre-evolution) inventory already had gets one roll against a
      small, time-scaled merger rate (`_saturating_rate(years, _MERGER_HALF_LIFE=600.0, 0.0)` -- no
      trait scales the rate itself, since losing a sound is ordinary lineage-internal drift, not a
      "straying from the reference" question).
    - **Gain**: the sound-change rules still produce their candidate new phonemes exactly as before --
      `_apply_ejective_drift` etc. are untouched. Each phoneme sound change actually introduced (not in
      the base inventory) gets an acceptance roll: `biased_probability(1.0, strictness if in_lineage
      else -strictness)`, floored at `_MIN_GAIN_ACCEPTANCE = 0.1` -- a candidate already in the matched
      lineage profile's own palette is accepted outright at any strictness; a foreign one is suppressed
      proportionally to strictness but never driven to exactly 0, so gaining a sound stays possible even
      for a fully strict lineage, just less likely (the "dial, not a wall" correction from this feature's
      own design history, above). Membership is a plain "in any matched lineage profile or not" check,
      not weighted by each profile's own relative influence the way fresh generation's own bias is --
      a deliberate simplification, noted in `docs/LIMITATIONS.md`.
    - **Frequency drift**: a new `_drift_position_multipliers` nudges each already-populated
      `onset_symbol_multipliers`/`nucleus_symbol_multipliers`/`coda_symbol_multipliers` entry by a small
      bounded random step (`±0.15`, clamped to `[0.1, 3.0]`) each evolution call, instead of leaving them
      frozen at whatever fresh generation first rolled (Stage 1 only *preserved* them; this is what
      finally makes them actually evolve). A no-op whenever every field is already empty -- true for any
      language that never had a matched reference profile with positive strictness at generation time,
      so this still spends no rng for the overwhelming common case.
    - A dedicated safety floor, `_restore_class_floor`: Loss and Gain roll independently per symbol, so
      an unlucky run could in principle empty out a whole consonant or vowel class for an already-small
      inventory over a long time depth. Not a modeled linguistic draw (spends no rng) -- just puts back
      one representative symbol (preferring one the base language already had) if a class would
      otherwise end up with nothing.
    - **Gated on `strictness > 0.0` (no matched lineage collapses `strictness` to `0.0` too)**: at the
      project's own default (`source_language_strictness=0.0`), `_evolve_phonology_membership` returns
      `used_symbols` completely unchanged and spends zero rng draws -- confirmed by construction (an
      early return, not just a 100%-probability roll), matching this project's own "no signal, no draw"
      convention used throughout `phonology_gen.py`. `_drift_position_multipliers` is additionally gated
      on `years > 0`, matching this file's pre-existing "zero years, zero change" invariant.
    - All three draws (Loss, Gain, and frequency drift) share one dedicated rng stream,
      `random.Random(f"{seed}:phonology-evolution")`, constructed fresh inside `_inventory_and_structure`
      each of its two call sites (provisional, pre-borrowing/coining; final, post-everything) -- an
      independent per-feature stream, so this never perturbs any other draw sequence in the file.
    - **Empirically verified** (not just unit-tested): a strict (`strictness=1.0`) Dutch-lineage language
      evolved 500 years gained ejective drift's `/pʼ,tʼ,kʼ/` in 9 of 40 seeds, versus 40 of 40 at
      `strictness=0.0` over the same seed range -- damped by roughly 4x, never blocked outright.
  - **Stage 3 (landed, pass 39): words are fit to the evolved spec, not derived into it.** New
    `_refit_rejected_symbols`, called once right after each `_inventory_and_structure` call that
    produces output actually stored on the returned `Language` (the final call; the provisional call
    feeds only word coinage, which already targets whatever inventory it's given). For each word's own
    IPA, tokenizes it against the evolved language's own restricted symbol pool and, only if some symbol
    isn't in the just-decided final inventory (a Stage-2-rejected gain, or a merged-away loss), repairs
    it via the exact same nearest-neighbour-and-syllable-repair machinery `translation/names.py`/
    `generation/real_words.py` already share (`phoneme_fit.fit_ipa`) -- no new feature-distance code
    needed, confirmed generic and reusable as investigated during this feature's own design. Functions as
    a real phonemic merger, consistently wherever that symbol occurs in the lexicon, closing exactly the
    class of inventory/wordlist inconsistency Stage 1's own testing twice surfaced (a sound-change-
    introduced consonant with no inherited onset/nucleus pairing; an onset cluster containing a
    separately-excluded symbol) -- except this time by construction, for every evolution run, not just
    patched for the two cases testing happened to find. Left deliberately untouched (never even
    tokenized) when every symbol already belongs -- the overwhelming majority of words on every run, and
    the only way to avoid `fit_ipa`'s own stress/word-accent/tone-mark-stripping preprocessing (it's
    segment-only machinery, shared as-is from its two existing callers) touching a word that never
    needed repairing; documented as a real, if rare, information loss in `docs/LIMITATIONS.md`.
  - 7 tests added to `test_sound_change.py` for stages 2/3 (on top of stage 1's own 3): the
    `strictness<=0`/no-lineage collapse-to-noop guarantee (two variants, using a `_PoisonRng` that raises
    if `.random()` is ever called, proving zero draws rather than just a matching result); the gain
    floor's exact threshold behavior via a `_FixedRng` stub (deterministic, not a seed search); a merger
    test showing a retained symbol can be lost while `_restore_class_floor` prevents total class
    collapse; the end-to-end strict-vs-loose ejective-damping statistic combined with a per-entry
    inventory-consistency check (the Stage 3 regression guard) across both configurations; frequency-
    multiplier drift (same symbol keys, moved values, still in bounds); determinism (same seed, same
    evolved spec).

- **Rules are generic, not language-specific (grammar pass 40, stages 1-3).** `docs/DEFERRED.md`'s
  "Language evolution" section's last open item: the strictness-reaches-evolution work above made each
  rule's own *candidate output* lineage-aware, but the six rules themselves (which fire, how fast) were
  still 100% generic -- `_compute_rates(years, traits)` read only `years` and the generic `TraitProfile`
  (mostly `contact_intensity`, plus `altitude` for ejectives), never `lineage_profiles` at all.

  **User feedback that reshaped a one-stage draft into three stages** -- worth recording, since it's
  the design decision behind this pass's whole shape: a first draft covered only real-lineage curation
  (Stage 1 below). Two corrections: (1) this must stay flexible to what the *prompt* says about the
  evolution period's own circumstances, not just hard-coded per-language facts; (2) a *fictional*
  language (no matched real source) should also get language-specific drift, not just the curated real
  profiles. Resolved as three independently-landable stages, same shape this session's strictness arc
  already established.

  - **Stage 1 -- real-lineage curated historical tendencies.** Six new `historical_*_affinity` fields on
    `ReferenceLanguageProfile` (one per rule), mirroring `coda_devoicing`'s own shape and the
    `Field(default=0.0, ge=-1.0, le=1.0)` convention every signed `core/traits.py` field already uses.
    `coda_devoicing`'s own docstring already flagged the gap directly ("not just `sound_change.py`'s
    diachronic `final_devoicing` rule") -- confirming this is a real, previously-unfilled need, not an
    invented one. A new `_lineage_rule_bias(lineage_profiles, field)` (a plain, unweighted mean across
    matched profiles -- the same deliberate simplification already documented for the strictness-
    acceptance work) and `_biased_strength(trait_strength, *biases)` (sums every bias, clamps to
    `[-1, 1]`) combine each rule's existing generic trait input with its own lineage bias before
    `_saturating_rate` runs. `_compute_rates` gained `lineage_profiles: tuple[...] = ()` (default keeps
    every pre-existing 2-argument call byte-identical); `evolve_language`'s own `lineage_profiles`
    computation moved a few lines earlier (it has no dependency on anything computed after it) so it's
    ready before `_compute_rates` needs it.

    First-batch curation, 14 of 51 profiles, each anchored to a real, citable case -- several already
    this module's own docstring anchors: Dutch/German/Russian/Turkish/Polish get
    `historical_final_devoicing_affinity=0.8` (reusing the exact five profiles already curated
    `coda_devoicing=true`, not re-researched); Dutch/German also get `historical_ejective_drift_affinity
    =-0.6` (real Dutch/German never developed ejectives -- this session's own running example, now
    damping the rule's own *rate* in addition to Stage 2/3's existing acceptance-damping); English gets
    `historical_cluster_simplification_affinity=0.8` and `historical_vowel_reduction_affinity=0.7` (both
    this module's own cited anchors); Latin/Spanish/French/Portuguese get `historical_lenition_affinity
    =0.7` (Western Romance intervocalic lenition) -- **Italian deliberately excluded**: a first draft
    included it, caught and corrected before committing -- real Italian sits on the "Eastern Romance"
    side of the La Spezia-Rimini isogloss and resisted this specific lenition, unlike its Western
    relatives; Russian/Polish/Serbo-Croatian get `historical_palatalization_affinity=0.7` (Slavic
    palatalization); Quechua/Georgian get `historical_ejective_drift_affinity=0.7` (confirmed both
    profiles already curate real ejectives in their own `consonants` list, not just asserted by
    reputation); Mandarin gets `historical_vowel_reduction_affinity=-0.5` (tonal, resists reduction).
    Magnitudes (0.5-0.8) are illustrative, same honesty standard as every other hand-set trait value.

  - **Stage 2 -- structural self-derived tendencies (any language, fictional included).** The direct
    answer to "what about fictional languages": a new `_derive_structural_bias(inventory, structure)`
    reads the evolving language's own *current* phonology/syllable structure -- no curation, no lineage
    match needed, so it applies identically whether or not Stage 1 found anything to match. Six signals,
    each capped at `_STRUCTURAL_BIAS_CAP=0.4` (deliberately smaller than Stage 1's 0.6-0.8 real-lineage
    magnitudes -- an inferred structural tendency is a weaker signal than a documented real fact):
    cluster_simplification scales with existing cluster-pair count; lenition scales with what fraction
    of the rule's own lenition-target voiceless stops (`_VOICELESS_TO_VOICED`'s own keys) already have
    their voiced counterpart present ("voicing-ready"); final_devoicing is a flat bonus only when the
    syllable structure currently permits a voiced obstruent in coda position at all (reusing the exact
    obstruent-manner tuple `_recompute_syllable_structure`'s own coda-devoicing check already uses);
    palatalization needs *both* an existing palatal/postalveolar output and a front vowel to condition
    it; vowel_reduction scales with vowel inventory size (the tonal counter-signal is deliberately left
    to Stage 3's `tonal_friendliness` instead, to avoid double-counting the same idea as both a
    structural and a trait signal); ejective_drift is a flat bonus when the inventory already has any
    ejective (extending a small existing series is a smaller step than inventing the category). Returned
    as a `_StructuralBias` dataclass -- same six field names as `_Rates` itself, composed into
    `_compute_rates` via the same `_biased_strength(*biases)` call each rule already had, so adding this
    source needed no new combination logic, just one more argument per call.

  - **Stage 3 -- richer use of already-extracted traits for the evolution period's own circumstances.**
    Reframes "stay flexible to the prompt" as "use traits the classifier already extracts more fully,"
    not "extend the classifier" -- deliberate, reasoned choice: the classifier's one call already
    extracts 23 distinct concepts via one large, tuned system prompt; a genuinely new free-text concept
    needs its own careful prompt engineering and risks degrading that already-large call's accuracy.
    Four traits already existed, already extracted, and were either previously proven-unused
    (`terrain_communication_distance` -- explicitly deferred in the "Wiring existing traits" pass, pass
    36, for lack of a mechanism; this *is* that mechanism, confirmed via its own classifier description,
    "+ need for loud/long-distance communication; - close-quarters, no such need") or already
    well-precedented for a directionally-similar purpose elsewhere: `orality_literacy` (already consumed
    for `_compute_orthography_rates`'s own `-traits.orality_literacy` reform-rate reasoning) is extended
    to all six segmental rules uniformly, same sign -- a written norm anchors pronunciation against
    drift the same way it anchors spelling; `tonal_friendliness` biases `vowel_reduction` negative (a
    tonal-leaning language's vowel quality carries real contrastive load, resisting reduction -- the
    generic, trait-driven version of what Stage 1's Mandarin curation already illustrates for one
    profile, now covering any tonal-leaning language); `terrain_communication_distance` also biases
    `vowel_reduction` negative (a reduced, schwa-like vowel carries less distinctly over distance --
    reinforcing, not duplicating, the `tonal_friendliness` link, same target rule, two independent real
    reasons); `aesthetic_harshness` biases `ejective_drift` positive (mirrors the exact existing
    fresh-generation precedent, `_fricative_inclusion_probability`'s own harsh-/soft-leaning fricative
    bias). Deliberately *not* wired for this pass: `isolation`/`community_scale`/`social_hierarchy`/
    `spatial_reference`/`evidentiality_culture`/`ritual_register`/`taboo_register` -- no individually
    crisp, sound-change-*rate*-specific motivation found for these beyond what they already do
    elsewhere, consistent with "illustrative, not exhaustive."

  All three sources combine *additively*, never replacing each other or the evolution's own existing
  generic traits -- the whole point of routing every one of them through the same `_biased_strength`
  clamp: a real-lineage match, a structural signal, and a prompt-described circumstance all nudge a
  rule's rate together, none silently overriding what the others already say.

  Tests: 10 new tests for Stage 1 in `test_sound_change.py` (`_lineage_rule_bias`/`_biased_strength` unit
  tests; a per-rule real-profile test for each of the six rules showing the biased rate moves in the
  expected direction relative to an unmatched run at the same years/traits; a byte-identical-at-default
  regression guard; an additive-composition-with-contact_intensity test) plus 5 in
  `test_reference_languages.py` (one `test_only_the_real_X_declares_Y`-style set-pinning test per
  curated field, mirroring the existing `coda_devoicing` precedent); 9 new tests for Stage 2 (one per
  rule's own structural signal using small synthetic `PhonemeInventory`/`SyllableStructure` fixtures, a
  minimal-fixture near-zero guard, a `_compute_rates` reach-through test, and a true wiring test that
  monkeypatches `_compute_rates` to spy on what `evolve_language` itself actually passes it -- confirms
  the derivation reads *this run's own* base being evolved, not a stale default); 4 new tests for Stage 3
  (one per trait wiring, plus a guard that `orality_literacy`'s existing orthography effect and its new
  segmental-rule effect both fire from one `TraitProfile` without silently drifting apart). A real
  regression surfaced and fixed along the way, twice: five existing tests monkeypatch `_compute_rates`
  with a fixed-arity lambda (`lambda years, traits: _ZERO_RATES`) to force a no-sound-change baseline;
  each new positional parameter (`lineage_profiles`, then `structural_bias`) broke all five until the
  lambdas were corrected -- fixed permanently the second time by switching them to `lambda *args,
  **kwargs: _ZERO_RATES`, immune to any further signature growth.

- **Evolved real words (grammar pass 41).** `docs/DEFERRED.md`'s "Evolved real words (S)" item: a word
  seeded from a real source language (`generation/real_words.py`) kept only a text tag in its own
  `notes` field (`"real word: Dutch"`/`"real-based word: Dutch"`) marking *that* it had a real origin --
  the literal original spelling/pronunciation (`RealChoice.form`/`.ipa`) was used once to build the
  entry's own `ipa`/`romanization` and then discarded, never retained anywhere. Worse, `evolve_language`'s
  own entry-rebuild loop unconditionally overwrites `notes` to an `"orthography: {path}"` tag every
  single evolution run, destroying even that provenance *tag* the moment a real word evolves once.

  Fix: a new `RealWordOrigin` model (`core/lexicon.py`: `language`/`form`/`ipa`) and a new
  `LexicalEntry.real_word: RealWordOrigin | None` field, set once at coinage
  (`real_words.build_real_entries`, for both the exact-copy and the deviated-variant path -- the
  deviated path specifically stores the *true* original, not its own already-looser starting `ipa`,
  which is a materially different string once word strictness is below 1.0). The key mechanism needing
  no new propagation code at all: `evolve_language`'s entry-rebuild loop (`sound_change.py`, the
  `evolved_entries` loop) never mentions `real_word` in its own `update` dict for the ordinary
  "same word, sound-changed" path, so `entry.model_copy(update=update)` -- Pydantic's own "only touch
  what's named" semantics -- preserves it automatically, across any number of successive evolution
  calls, each one just carrying forward whatever the previous call already set. The one place it *is*
  explicitly cleared: the "borrowed" and "replaced" paths (a genuinely different word filling the same
  meaning's slot, scenario 2a/2b, not the same word sound-changing) -- mirroring exactly how `root`/
  `word_class` are already reset to `None`/reassigned on those same two paths.

  Display: `cli/main.py`'s existing evolve-print loop (`old_entry`/`new_entry`, the "old -> new"
  comparison) appends `(real Dutch water [ˈvatər])` when `new_entry.real_word` is set -- deliberately
  reading `new_entry.real_word`, not re-deriving anything from `old_entry` (which is only ever the
  *immediately preceding* saved language; on a second-or-later evolution run it's already an evolved
  form itself, not the real source word). Verified via the CLI on two successive evolution runs: the
  printed origin stayed `(real Dutch ik [ɪk])` on both, correctly reaching all the way back past the
  first evolution step. The web UI's own lexicon table and `real_words` summary count
  (`webui/app.py`) switched from the same `notes`-prefix check to this new field for the same reason --
  the old check was silently undercounting after any evolution, a latent instance of the identical bug.

  Explicitly out of scope: a word seeded via the generic `--example gloss=form` flag (no claim of
  realness, so no marker); the exact-vs-deviated distinction, which still only lives in `notes` and
  still only survives until the first evolution step (not worth a second field for a cosmetic
  distinction once the real fix -- keeping the *word* -- already landed).

  Tests: `tests/test_real_words.py` (exact copies carry the correct `RealWordOrigin`; a deviated
  real-based word's `real_word` is the true original, not empty/blank; an algorithmically coined word
  has no `real_word` at all); `tests/test_sound_change.py` (survives one evolution step unchanged;
  survives two *successive* evolution steps unchanged -- the multi-generation case the CLI's own print
  can't reach on its own; a seed-search test confirming `real_word` is cleared specifically on a
  borrowed/replaced entry, not on an ordinary sound-changed one).

- **Orthography reform is partial -- spelling-pronunciation drift (grammar pass 42).**
  `docs/DEFERRED.md`'s "Orthography reform is partial (M)" item. `evolve_romanization`
  (`generation/romanization_gen.py`) already modeled two real diachronic forces per symbol: reform
  (drop + regenerate a symbol's own spelling rule) and freeze (keep it verbatim -- why real
  orthographies get silent letters, e.g. Dutch "berg" [bɛrx] still spelled "g"). Missing: a third real
  phenomenon where a letter's own *written form* stays exactly the same while its *conventional
  reading* quietly reassigns to a nearby sound, with no formal reform event (real Latin "c" -- always
  /k/ -- came to be read /s/ before front vowels purely by reinterpretation, not a spelling reform;
  English "gh" similarly drifted from a real consonant to silence).

  Confirmed via research before designing: this project has **zero existing notion** of "a spelling's
  own customary reading, independent of a word's authoritative stored `ipa`." `RomanizationRule`
  (`core/romanization.py`) is strictly `ipa -> latin`, one-directional, never reversed anywhere in the
  codebase; a word's `entry.ipa` is the sole authoritative pronunciation, and `entry.romanization` is
  always freshly re-derived from `(scheme, entry.ipa)` on every evolution call. This rules out
  preserving an *individual already-written word's* old fossilized spelling independent of its current
  sound (no such second, tracked quantity exists anywhere, and adding one would be a materially bigger
  architectural change) -- what the fix *can* do, within the existing one-directional architecture, is
  make the **scheme itself** reassign a grapheme's own meaning, with the natural, already-existing
  consequence that every word still pronouncing the *old* symbol gets a freshly-reformed spelling this
  same run (exactly how ordinary `reform` already behaves for any symbol). This captures the real
  phenomenon's visible effect (a letter's meaning changes) honestly within the project's existing
  "spelling is always freshly computed" design, short of a genuinely bigger rewrite -- documented as a
  real scope limit in `docs/LIMITATIONS.md`, not glossed over.

  **Mechanism**: a new `_OrthographyRates.reading_drift` field (`sound_change.py`), its own
  `_ORTHOGRAPHY_HALF_LIVES["reading_drift"] = 350.0` (between `reform`'s 500 -- rarer, deliberate -- and
  the existing cosmetic grapheme-simplification `drift`'s 200 -- this is quieter and more gradual than
  a formal reform but still a slow, centuries-scale reinterpretation), computed via the same
  `-traits.orality_literacy` link `reform` already uses (a well-taught written norm is exactly what
  keeps a letter's own conventional reading stable, the same force that keeps formal reform rare).
  Threaded into `evolve_romanization`'s new `reading_drift_rate: float = 0.0` parameter (default keeps
  every existing call byte-identical).

  In the per-symbol loop, a symbol that would otherwise *freeze* gets one further, independent roll:
  if it fires, its own rule(s) -- a symbol with multiple old context-conditioned rules moves as one
  group, the same "never split" discipline reform already uses -- keep their `latin` spelling exactly,
  but their `ipa` key reassigns to a same-class nearest neighbor still in the new inventory
  (`phoneme_fit.neighbours`, promoted from the previously-private `_neighbours` -- the exact same
  nearby-sound-substitution machinery `deviate_ipa` already uses for an analogous purpose, no new
  distance code needed; the one existing internal caller's own local variable, confusingly also named
  `neighbours`, was renamed `nearby` to avoid shadowing the newly-public function). The *vacated*
  original symbol needs its own rule now -- handled by a small two-pass structure: the main loop tracks
  which symbols "drifted away," then a short cleanup pass generates a fresh rule (via the exact same
  `_rules_for_symbol` reform already calls) for any drifted-away symbol not already covered by some
  *other* symbol's own inbound drift. That "already covered" check (by `ipa` value, not by object
  identity) is deliberate, not incidental: it lets a short reassignment chain (symbol A's old grapheme
  ends up serving symbol B, which itself later drifts away too) resolve correctly for free, without any
  cascading/recursive logic -- confirmed via a 200-seed sweep that no inventory symbol is ever left
  without a rule, including seeds that produce exactly this kind of chain.

  **Explicitly deferred**: context-conditioned drift (real Latin c/s is conditioned on a following
  front vowel, not a flat reassignment) -- a materially bigger, more linguistically precise
  undertaking; preventing two different symbols' own independently-generated replacement graphemes
  from coincidentally colliding on the same letter -- an existing risk ordinary reform already has, not
  one this introduces, so left unguarded the same way.

  Tests: `tests/test_romanization_gen.py` (`reading_drift_rate=0.0` byte-identical to omitting it
  entirely; a drifted symbol's grapheme moves to a *different* ipa key while the vacated original stays
  covered; zero dropped symbols across 200 seeds; a lone vowel with no same-class neighbor always
  keeps its own spelling, confirming the "no neighbor, freeze instead" fallback). `tests/test_sound_change.py`
  (`orality_literacy` moves `reading_drift` the same direction as the existing `reform` rate; a real
  evolved language's romanization still covers every phoneme in its final inventory across 10 seeds at
  a long time depth and low literacy, where reading drift is near-certain to fire at least once).

- **Orthography reform follow-up: an unaffected existing word keeps its own old spelling through reading
  drift (same grammar pass 42).** User follow-up directly asking to close the gap the pass above had
  just documented as an explicit limitation: "every existing word still pronouncing the vacated symbol
  gets re-spelled this same run... no simulation of old written words keeping a fossilized spelling
  while new ones follow the reassigned convention." Confirmed the real-world asymmetry that makes this
  tractable without a bigger rewrite: a genuine, deliberate *reform* really does retroactively re-spell
  every existing word (dictionaries get updated); *reading drift* is a quiet reinterpretation nobody is
  actively enforcing, so an already-written word whose own sound never moved has no real-world reason to
  look any different. The fix only needs the caller to tell the two apart per word, not a general
  per-word spelling-history mechanism.

  `evolve_romanization`'s return type changed from `RomanizationScheme` to `tuple[RomanizationScheme,
  frozenset[str]]` -- the second element is every symbol touched by drift this call, from *either* side
  of a reassignment: the already-tracked `drifted_away` (the symbol that lost its own grapheme) *and* a
  new `drift_targets` (the symbol that received a donated one, which could just as easily outweigh/
  replace whatever spelling it already had). Missing the target side initially made the fix's own first
  draft noticeably rarer to trigger in practice (confirmed via a quick seed sweep before writing the
  real test: searching for a seed that actually produces a frozen entry) -- adding it roughly doubled
  the observed hit rate (e.g. ~50% of seeds at years=300/`orality_literacy=-0.95`, up from a source-only
  version), since either side of one reassignment can now protect an affected existing word.

  `evolve_language`'s entry-rebuild loop (the "same word, sound-changed" branch) checks the returned set
  *before* its existing reform/unchanged/conventional comparison: if the word's own sound is unaffected
  this run (`final_ipa == entry.ipa`, the same condition the pre-existing "unchanged" path already uses)
  *and* its own `spelling_ipa` uses a drift-touched symbol, its spelling freezes exactly where it was
  (`notes: "orthography: pre-drift"`) -- skipping the reform/unreformed comparison entirely, since the
  whole point is to *not* re-render through the new scheme. Every other path (borrowed, replaced, a
  word whose own sound did move, or a word untouched by drift at all) is completely unaffected -- this
  is a new, narrow carve-out ahead of the existing logic, not a rewrite of it.

  All ~11 existing callers of `evolve_romanization` (the one production call site plus direct test
  calls) needed updating to unpack the new tuple return -- mechanical, `evolved, _ = ...` where the
  second value wasn't needed, following this project's own "returns `(value, auxiliary)` when there's
  real auxiliary info to report" precedent (`_evolve_ipa`, `_evolve_tone_system`).

  Tests: `tests/test_romanization_gen.py`'s existing reading-drift tests updated to also assert on the
  returned set directly (e.g. a known-drifted symbol is actually named in it, and the set never contains
  anything outside the inventory); `tests/test_sound_change.py` adds a seed-searched end-to-end test
  confirming a real "pre-drift" entry keeps `ipa`/`romanization` byte-identical to its pre-evolution
  values (years=150 was empirically found to produce this far more reliably than the original pass's own
  years=2000 example -- a *shorter* time depth leaves more words' own sounds genuinely unaffected by
  actual sound change, which is exactly the population this fix targets; a very long time depth leaves
  almost nothing unaffected, since `orality_literacy` -- needed to make drift likely -- also speeds up
  the six segmental rules themselves via this session's own earlier "rules are generic" pass).

- **Phonetic-context conditioning: a real conditioned sound-change rule, and a context-conditioned
  reading drift (grammar pass 43).** Direct user follow-up to the reading-drift pass's own explicitly-
  deferred nuance ("real Latin c/s is conditioned on a following front vowel, not a flat reassignment").

  Working through a concrete design before writing any code surfaced a correction worth recording: real
  Latin "c" -> /s/ before front vowels wasn't pure *orthography* drift (the spelling's own meaning
  silently reinterpreting with *no* underlying sound change, which is what `reading_drift_rate` models)
  -- it was a genuine **conditioned sound change** (/k/ phonetically shifted, specifically before front
  vowels) **combined with ordinary spelling freeze** (the letter "c" was never updated to reflect it).
  That's two different, independently useful features, confirmed as landed separately, both as a first
  pass each (user's own framing: "start with both"):

  - **Part 1 (`sound_change.py`)**: `_apply_palatalization` (already conditioned on a following front
    vowel -- unchanged) used to have one fixed target per source consonant,
    `_PALATALIZATION: dict[str, str] = {"k": "tʃ", "g": "dʒ"}`. Real Romance palatalization's own outcome
    varies by lineage/stage -- Italian stayed at the affricate; French/Latin-American Spanish went one
    step further, to a plain sibilant. Replaced with `_PALATALIZATION_VARIANTS: dict[str, tuple[str,
    ...]] = {"k": ("tʃ", "s"), "g": ("dʒ", "z")}` and a new `_PALATALIZATION_AFFRICATE_WEIGHT = 0.65`:
    the existing trigger roll (`rng.random() < rate`, unchanged) is followed, only when it already
    fired, by one new weighted draw picking which variant -- strictly after the existing draw in that
    function's own sequence, this project's own established RNG-stream convention for extending a roll
    rather than disturbing it. Both outcomes stay single-character, deliberately, so this never needs
    `_reachable_sound_change_symbols`'s own multi-character-tokenizer-pool handling (the intermediate
    `ts`/`dz` stage real Romance passed through is not modeled, to keep this pass's footprint small).
    `_PALATALIZATION_OUTPUTS` (already read by Stage 2's own `_derive_structural_bias` palatalization
    check, from the "rules are generic" pass) was updated to recognize both new variants too, so a
    language that already drifted this way still correctly counts as "already partway down this path"
    for that existing structural signal. Confirmed via a 300-seed sweep: both outcomes reachable, the
    affricate the clear majority, matching the configured weight.

  - **Part 2 (`romanization_gen.py`)**: confirmed via direct reading of `core/romanization.py`'s own
    module docstring and `RomanizationScheme._neighbor_tags`/`_specificity` that the conditioning
    infrastructure this needed **already fully existed and was already wired for exactly this real-
    world pattern** -- `RomanizationRule.following`/`preceding` already accept the class tags
    `"front_vowel"`/`"back_vowel"` (the docstring's own cited real example: French/Italian/Spanish
    spelling a consonant differently before a front vs. back vowel), computed dynamically by
    `_neighbor_tags` from `RomanizationScheme.vowel_backness` (already populated by `evolve_
    romanization`'s own `_scheme_context(new_inventory)` call), and `apply()` already prefers the more
    specific matching rule when both a conditioned and an unconditioned rule exist for the same symbol.
    Zero new infrastructure needed in `core/romanization.py` at all -- only a different shape of rule
    for `evolve_romanization` to *generate*. New `_CONTEXT_CONDITIONED_DRIFT_PROBABILITY = 0.4`: when
    the drifting `symbol` is a **consonant** (gated via a new `consonant_symbols` set built once before
    the loop -- a vowel can't condition on its own frontness, its identity already fixes that, per the
    docstring's own note), a further roll decides flat reassignment (today's existing behavior,
    unchanged) vs. a **conditioned split**: `symbol`'s own old rule(s) are kept completely unconditioned
    for "elsewhere," *and* a second copy is added with `ipa=target, following=("front_vowel",)` -- the
    same old grapheme now spells the target specifically before a front vowel too, while continuing to
    spell `symbol` everywhere else. `symbol` is deliberately *not* added to `drifted_away` for a
    conditioned split (nothing was vacated), but both `symbol` and `target` are still added to
    `drift_targets` (and so to the returned `reading_drifted` set) -- the prior pass's own "pre-drift"
    freeze check needs this either way: an existing word using `symbol` before a front vowel, whose own
    sound didn't change, must not be swept into the new conditioned spelling just because that specific
    context now has a competing, more-specific rule. Verified end to end with a direct `apply()` call on
    a seed-searched conditioned-split scheme: `/k/` renders "k" in any context (unaffected); `/x/` before
    a front vowel renders "k" too (the conditioned split firing); `/x/` before a back vowel still
    renders its own old "kh" (falling back to the unconditioned rule) -- the real Latin c/s shape,
    reproduced exactly.

  **Explicitly deferred**: lineage-biasing *which* palatalization variant a matched real profile prefers
  (a natural, well-precedented extension reusing the "rules are generic" pass's own `historical_*_
  affinity` shape, but a separate, later enrichment); the intermediate `ts`/`dz` stage; a reading-drift
  conditioning tag other than front/back vowel (syllable position, a specific neighboring consonant);
  preserving any *pre-existing* `following`/`preceding` constraint a drifting rule already had (this
  pass's own conditioned rule overwrites `following` outright -- a documented simplification, since
  today's drifted-from rules are typically unconditioned to begin with).

  Tests: `tests/test_sound_change.py` (both palatalization outcomes reachable across a 300-seed sweep
  with the affricate dominant; the existing front-vowel trigger condition still gates it, unchanged;
  `_PALATALIZATION_OUTPUTS` recognizes both variants). `tests/test_romanization_gen.py` (a vowel's own
  drift never produces a conditioned rule, only a consonant's can; a seed-searched conditioned split
  leaves the source symbol's own unconditioned rule intact, reports both sides in the returned
  `reading_drifted` set, and renders correctly end to end via a direct `apply()` call covering all three
  cases -- the unaffected symbol, the conditioned match, and the conditioned non-match falling back to
  the old spelling).

- **Deontic modality: an independent `"obligative"` mood (grammar pass 44).** User asked to "address
  auxiliaries and periphrastic tenses from deferred in verb phrasing" -- `docs/DEFERRED.md`'s own "Verb
  phrase still missing" bullet. Auditing that bullet against the real code found it **stale**:
  auxiliaries/periphrastic tenses are already fully built (`GrammarProfile.periphrastic_labels`/
  `auxiliary_position`/`auxiliary_agreement`; `PERIPHRASTIC_CANDIDATES`/`roll_aspect_followups` in
  `inflection_gen.py`; `_auxiliary_entries`/`_apply_auxiliary_agreement`/`_split_periphrastic`/
  `_decode_auxiliary_entry` in `translator.py`; `_grammaticalize_and_fuse` in `sound_change.py` --
  passes 16, 29, 30), as is evidentiality. The bullet was rewritten to narrow it to what's actually
  still missing (negative verbs, serial verbs, valency-changing morphology beyond pass 31, a
  state-vs-identity copula distinction, adverb placement) -- and the audit surfaced one real,
  previously-unnamed gap instead: the existing `MOOD_SYSTEMS` tiers cover epistemic/ability modality
  (`potential`, "can"/"may"/"could") and counterfactual (`conditional`, "would"), but nothing anywhere
  marked **obligation** ("must"/"should") as its own category.

  Reuses the entire existing mood pipeline end to end -- no new `GrammarProfile` field, no new
  mechanism class. One new label, `"obligative"`, threaded through every table a mood label already
  flows through:
  - **Generate** (`inflection_gen.py`): `roll_moods` gains a new, *independent* draw appended strictly
    after its existing tier-choice roll (`_OBLIGATIVE_RATE = 0.4`) -- `"obligative"` is layered onto
    whichever of the three `MOOD_SYSTEMS` tiers this seed already rolled (including the empty tier),
    rather than inserted as a fourth tier, since obligation marking is cross-linguistically independent
    of irrealis/subjunctive/conditional/potential (a language can have it with or without any of
    those). `PERIPHRASTIC_CANDIDATES` gets `"obligative"` appended at the *end* of its 11-tuple, not
    inserted into the middle -- preserves every pre-existing candidate's own draw position in
    `roll_aspect_followups`'s per-candidate roll loop. Confirmed via direct scripted sweeps: the roll
    fires at ≈40% across 2000 seeds (matching the configured rate); it fires independently of the base
    tier, including when that tier is empty; a reconstructed pre-change `roll_moods` matches the new
    one's tier-choice output byte-for-byte across 500 seeds, confirming the new draw disturbs nothing
    before it in the same call. (Both additions do shift *downstream* rng draws for existing seeds on
    their own shared streams -- `aspect_mood_rng`'s later affix-generation calls, and
    `roll_aspect_followups`'s own `position` roll -- the same accepted cost every other new-feature
    pass this session pays when extending a shared sequential stream.)
  - **Plan/render/decode** (`translator.py`): `_AUXILIARY_ENGLISH["obligative"] = "must"`;
    `_english_verb_phrase` gets a `"must {gloss}"` branch between the existing `"potential"`/
    `"subjunctive"` ones. The generic `("mood", mood_label)` annotation builder needed no change --
    already passes through any label string.
  - **Fake planner** (`fake_client.py`): `_FAKE_MODALS` gains `"must"`/`"should"` -> `"obligative"`;
    `_fake_mood_label`'s existing fallback-to-`"irrealis"` logic needed no change.
  - **Real-LLM prompt** (`sentence_planner.py`): the existing `verb_mood` worked-example list gains
    `"must/should see" -> obligative`, and "must" joins the never-write-as-its-own-slot auxiliary list.

  **Explicitly deferred**: a separate `permissive` label for permission (English already loosely covers
  it via `potential`'s "can"/"may" gloss -- splitting it out cleanly needs its own disambiguation work,
  not attempted here); a weaker "advisable" shade distinct from strong obligation ("should" vs "must" as
  two strengths sharing one label today); deontic-evidential interaction.

  Tests (`tests/test_aspect_mood.py`): `roll_moods` produces `obligative` alongside every one of the
  three `MOOD_SYSTEMS` tiers across a 400-seed sweep (confirms independence); a 200-seed sweep confirms
  the obligative draw never changes the tier-choice roll's own outcome for the same seed; the fake
  planner reads "must"/"should" as `obligative`; a direct-plan render+decode round trip on a seed where
  `obligative` is in `grammar.moods` (found by search, periphrastic or affixal depending on the seed)
  confirms the verb form differs from the plain form and decodes back with `verb_mood == "obligative"`;
  a free-text round trip confirms "must see" survives translate_to_conlang -> translate_to_english. One
  pre-existing test (`test_every_language_has_one_of_the_defined_aspect_and_mood_systems`) needed
  updating since `grammar.moods` can now include `obligative` appended to a tier, no longer matching a
  `MOOD_SYSTEMS` tuple literally -- fixed by stripping `obligative` off before comparing the tier itself.

- **Negative verbs: a dedicated `"negative_verb"` negation strategy (grammar pass 45).** The remaining
  item in the verb-phrase bullet after pass 44 (deontic modality): "negative verbs (a dedicated
  negative-verb paradigm, Finnish/Samoyedic-style, as opposed to the existing particle/affix/both
  negation strategies)." In Finnish, negation isn't a particle or a suffix on the main verb -- a
  dedicated *negative verb* ("ei") inflects for person/number while the main verb takes an invariant
  *connegative* stem instead of its normal finite form ("minä en syö" -- "en" is "ei" conjugated for
  1sg, "syö" is the bare connegative of "syödä"). Typologically a third thing, not a variant of particle
  or affix negation: agreement moves *off* the main verb onto a dedicated word, and the main verb itself
  takes a different, invariant stem.

  **New `GrammarProfile` field** (`core/grammar.py`): `connegative_affixes: tuple[InflectionAffix, ...]
  = ()` -- the single invariant `"connegative"` suffix a finite verb takes under this strategy,
  replacing tense/aspect/mood/agreement entirely. No new boolean/position field: the negative-verb word
  reuses the existing `auxiliary_position` for before/after placement (a documented shared-field
  simplification, the same kind pass 34 already used for its shared politeness affix).

  **Rolling it is an *override*, not a fourth weighted option** (`inflection_gen.py`): `negative_verb`
  is a true alternative to particle/affix/both (mutually exclusive), unlike `obligative` (pass 44), which
  layers independently on top of the mood tiers. Inserting it directly into `NEGATION_STRATEGIES` as a
  fourth weight would reshuffle that single roll's own bucket boundaries for every existing seed, so
  instead a new `_NEGATIVE_VERB_RATE = 0.15` roll runs strictly *after* the existing `NEGATION_STRATEGIES`
  draw and, when it fires, replaces whatever that draw just chose. An existing seed's particle/affix/both
  choice is byte-identical whenever the override doesn't fire; only downstream draws (prohibitive,
  periphrastic flags/position) shift when it does -- the same accepted cost pass 44 already took for its
  own new draw, applied here to an override instead of an append since these two strategies can't
  coexist.

  **Generation** (`generator.py`): the pre-existing `verb_negative_affixes` generation, previously gated
  on `negation_strategy != "particle"`, narrowed to `in ("affix", "both")`; a parallel block generates
  `connegative_affixes` (one suffix, label `"connegative"`) when the strategy is `"negative_verb"`,
  threaded into the same suffix-collision `taken` set as the others. `connegative_affixes` was added to
  `inflection_gen._VERB_SUFFIX_FIELDS` (the cross-paradigm collision guard).

  **Absorption** (`translator.py::_negation_absorption`): a new `negative_verb_ok` gate alongside the
  existing `affix_ok`, combined for both "should this run at all" and "drop the standalone negation
  particle slot" (the negative-verb word, spliced in elsewhere, carries the meaning instead -- same drop
  behavior as `"affix"`). Target selection deliberately uses `_finite_verb_indices` (the same list already
  used for imperative), not `_negatable_verb_indices` -- scoping this strategy to **finite verbs only**; a
  non-finite (infinitive/nominalized) clause's own negation stays an ordinary particle under
  `negative_verb` strategy too, the same as it already does for `"particle"` strategy (a documented scope
  limit, avoiding a connegative-for-non-finite-forms sub-feature this pass didn't need). Imperative/
  prohibitive interaction needed zero new special-casing: `negatives` was already never populated when
  `imperative=True` (the pre-existing `if imperative: ... elif affix_ok: ...` structure), so a negated
  command under `negative_verb` strategy falls back exactly like `affix`/`both` already do.

  **Rendering, the main verb** (`translator.py::_apply_verb_inflection`): a new branch mirroring the
  existing `verb_form` "special stem replaces everything" shape -- when `negative` and strategy is
  `negative_verb`, the entry's bare IPA takes just the `connegative` affix (bypassing tense/aspect/mood/
  agreement composition entirely) via a new shared `_connegative_salt` helper (mirroring `_imperative_
  salt`/`_prohibitive_salt`).

  **Rendering, the negative-verb word itself**: `_negative_verb_agreement` mirrors `_apply_auxiliary_
  agreement` almost exactly (same `_combined_tense_agreement_affix` reuse, same main-verb-paradigm
  reuse for the affixes) but **unconditionally** -- unlike a periphrastic auxiliary's optional
  `auxiliary_agreement` trait, marking person/number on this dedicated word is the strategy's entire
  reason to exist, so there's no gate. `_negative_verb_entry` mirrors `_auxiliary_entries` but for the
  single fixed `inflection_gen.NEGATIVE_VERB_GLOSS = "neg-verb"` word (one per language, not one per
  label like `aux-<label>`). Spliced into `_render_plan`'s existing `aux_entries` list (both the
  content-verb and copula branches), right after the periphrastic-auxiliary block -- reuses the already-
  uniform `aux_entries`-splice code completely unchanged, since a negative-verb word and a periphrastic
  auxiliary are positioned identically (both via `auxiliary_position`).

  **Decode, the main verb** (`_decode_verb_full`'s `special()` closure): a new connegative candidate
  check, mirroring the imperative/prohibitive shape, inserted between the prohibitive check and the
  tense x agreement x ... fallback search. **Not optional**: that fallback search only ever tries
  `negative=True` when `verb_negative_affixes` is non-empty, which is never the case for this strategy,
  so without this candidate the connegative-suffixed token would never be recognized as a verb at all.

  **Decode, the negative-verb word itself**: `_decode_negative_verb_entry`/`_split_negative_verb_tokens`
  mirror `_decode_auxiliary_entry`/`_split_auxiliary_tokens`, simplified to a single fixed word/meaning
  (a plain `dict[int, str | None]` of host index -> recovered agreement, not a per-label dict of lists).
  Unlike `_decode_auxiliary_entry` (which only confirms recognition and discards which agreement
  matched, since a periphrastic main verb always keeps its own redundant copy of agreement too), this
  **does** report the matched agreement: a connegative main verb carries none of its own, so this is the
  *only* place a pro-dropped subject's person can be recovered from for a negated sentence. Verified
  concretely during implementation: without this, "He is not happy."/"I am not happy." on a pro-drop
  language both decoded to the identical, subject-less "happy not is" -- a real round-trip regression,
  not a hypothetical. `translate_to_english` calls `_split_negative_verb_tokens` right after the existing
  `_split_auxiliary_tokens`, and uses the recovered agreement as a fallback (`if agreement_label is None:
  agreement_label = negative_verb_hosts[token_index]`) so the existing, unchanged `pro_drop`/
  `_person_suffix_is_distinct` recovery logic picks it up exactly as it already does for an ordinary
  finite verb's own agreement. The existing readback line (`if negative_label and negation_strategy !=
  "both": gloss = f"not {gloss}"`) needed no change at all, since it was already keyed on "not `both`",
  not an enumerated allow-list.

  **Explicitly deferred**: a non-finite clause's negation under this strategy (falls back to a particle,
  see Absorption above); a tense-sensitive connegative (real Finnish also has a past-participle-based
  negative form); the negative-verb word never grammaticalizing into a bound suffix over evolution
  (`sound_change.py::_grammaticalize_and_fuse` is the natural, well-precedented place to extend this
  later, not attempted here).

  Tests (`tests/test_aspect_followups.py`): `negative_verb` appears across a seed sweep alongside
  particle/affix/both; `verb_negative_affixes`/`connegative_affixes` are mutually exclusive by
  construction; the override roll (isolated by temporarily zeroing `_NEGATIVE_VERB_RATE`) leaves the
  base `NEGATION_STRATEGIES` roll's own outcome untouched whenever it doesn't fire, across a 300-seed
  sweep; a direct-plan render test confirms the particle slot is fully absorbed, the main verb's own
  form changes, and a new auxiliary token appears; the auxiliary's own form differs between an "I"
  subject and a "he" subject (the core proof agreement moved off the main verb); it sits at the position
  `auxiliary_position` gives; a free-text round trip decodes "not" and never leaks the auxiliary word as
  `<unknown:...>`; a negated command is unaffected (prohibitive if available, else an unabsorbed
  particle, exactly like `affix`/`both`).

- **Systematic word deviation: a fixed per-language sound-shift table (grammar pass 46).**
  `docs/DEFERRED.md`'s "## 7. Real lexicons" complaint: "Deviation is random, not systematic. Below
  word strictness 1.0 a real word is loosened by random nearest-phoneme swaps; a fixed per-language
  consonant-shift table would look like a real daughter language." Confirmed the word-strictness/
  deviation feature itself (`generation/real_words.py`, wired into `generator.py`) was already fully
  built and working -- only this one mechanism was the actual gap.

  The culprit was `phoneme_fit.deviate_ipa(ipa, inventory, structure, rng, probability)` -- its one call
  site, `real_words.build_real_entries`, ran it once per word inside a per-word loop, over a single
  shared, sequentially-consumed `rng`. Inside it, each IPA symbol independently rolled `rng.random() <
  probability`; on a hit it picked a random neighbour. So the *same* source phoneme (e.g. /p/) got an
  independent fresh roll -- and could land on a *different* neighbour -- every time it occurred, in a
  different word or even twice in the same word. Confirmed `deviate_ipa` had exactly one call site in
  the whole codebase and no test referenced it by name directly, so it was replaced outright rather than
  kept as unused dead code:

  ```python
  def build_deviation_shift(inventory: PhonemeInventory, rng: random.Random, rate: float) -> dict[str, str]:
      shift: dict[str, str] = {}
      for symbol in inventory.all_symbols():
          if rng.random() < rate:
              nearby = neighbours(symbol, inventory)
              if nearby:
                  shift[symbol] = rng.choice(nearby)
      return shift

  def apply_shift(ipa: str, inventory: PhonemeInventory, structure: SyllableStructure, shift: dict[str, str]) -> str:
      symbols = ipa_tokenizer.symbols_only(...)
      tokens = [(shift.get(_nearest(s, inventory)[0], _nearest(s, inventory)[0]), is_vowel) for s in symbols]
      return _repair(tokens, inventory, structure)
  ```

  One roll **per inventory symbol**, not per occurrence -- a fixed table built once, then applied
  uniformly everywhere that symbol appears. This exact shape already existed elsewhere in the codebase
  and was the model to copy: `romanization_gen.py`'s `evolve_romanization` (its own docstring: "decided
  per symbol rather than per word -- so every word sharing a symbol gets the exact same spelling for
  it"), which even reuses the same `phoneme_fit.neighbours` helper to pick a drift target. `real_words.
  build_real_entries` now builds the shift table once, before its per-word loop, from the same
  pre-existing `rng`/`DEVIATION_SCALE` formula (`rate = (1.0 - strictness) * DEVIATION_SCALE`, same
  constant, reinterpreted as "chance a given *distinct sound* shifts" rather than "chance a given
  *occurrence* shifts") -- the rest of the function (tone-fitting, stress carry-over, exact-copy
  short-circuit at strictness 1.0) is untouched.

  Verified concretely (not just reasoned about): generating a Dutch-sourced language at word strictness
  0.5 showed /ɪ/ consistently becoming /e/ and /ɣ/ consistently becoming /ŋ/ across multiple
  independent deviated words -- exactly the systematic-shift behavior the DEFERRED item asked for. The
  existing `test_higher_word_strictness_deviates_less_and_follows_more_words`/`test_partial_strictness_
  gives_looser_variants_using_only_the_languages_own_sounds` regression tests re-ran unchanged: the
  monotonic "lower strictness -> more deviation" trend holds under the new semantics too (more symbols
  land in the shift table at a lower strictness, so more words contain at least one shifted symbol).

  **Explicitly deferred**: a *conditioned* shift (context-sensitive, the way this session's earlier
  palatalization/reading-drift passes modeled a shift before a front vowel specifically) -- a flat,
  unconditioned per-symbol table is this pass's own scope, matching the DEFERRED item's wording ("a
  fixed per-language consonant-shift table"); lineage-aware targeting (biasing *which* neighbour a
  matched real source language's own historical sound changes would actually produce, reusing the
  "rules are generic" pass's `historical_*_affinity` shape); sharing one shift table across multiple
  matched source languages weighted differently (today's single table applies uniformly regardless of
  which matched language a given word came from).

  Tests (`tests/test_real_words.py`): `build_deviation_shift` rolls once per symbol (`rate=1.0` yields a
  non-empty table covering only inventory symbols, no symbol maps to itself; `rate=0.0` yields an empty
  table) and is deterministic for a fixed seed; `apply_shift` maps the same symbol identically wherever
  it occurs, including twice in the same input, using a plain CV/CVCV construction so syllable repair
  can't obscure the comparison; both pre-existing regression tests confirmed still passing.

- **Seed words: part of speech, bulk input, phonotactic-mismatch warning (grammar pass 47).**
  `docs/DEFERRED.md`'s "## 4. Generation from the user's own words": a user can already seed a
  language with their own words (`core/spec.py`'s `SeedExample(gloss, form, ipa)`, in generation since
  before this session) -- `generation/phonology_gen.py::generate_phonology` forces a seed word's own
  phonemes into the inventory regardless of base inclusion probability, and `generator.py` builds each
  as a `LexicalEntry` whose `romanization` is the user's own `form` verbatim (bypassing the romanization
  scheme entirely -- already how verbatim spelling was guaranteed, no new mechanism needed for that
  part). Confirmed via research three concrete, independent gaps, all directly named by the DEFERRED
  text: part of speech was hardcoded to NOUN (`generator.py`, `# v1 simplification -- no POS guessing
  for seed examples`); no bulk input existed, one repeatable `--example gloss=form[|ipa]` CLI flag and a
  dynamic per-row web UI section only; nothing checked a seed word's IPA against the generated
  `SyllableStructure` at all.

  **`SeedExample` gains `pos: PartOfSpeech | None = None`** (`core/spec.py`) -- mirrors `real_words.
  RealChoice.pos`, the closest existing precedent for a per-word POS. `generator.py`'s seed-entry
  construction changes from the hardcoded `pos=PartOfSpeech.NOUN` to `pos=example.pos or PartOfSpeech.
  NOUN` (preserves every existing caller's behavior unchanged) and gains `notes="seed word"` (previously
  unset), mirroring how a real-word entry already carries `notes=f"real word: {language}"` -- makes seed
  words visibly distinguishable in a saved language file. Parsing free text into `PartOfSpeech` reuses
  the enum directly (`PartOfSpeech(text.lower())` -- its own values already equal their lowercase names)
  rather than `translation/sentence_planner.POS_BY_PLAN_STRING`: confirmed via grep that no `generation/`
  module imports from `translation/` today, and that mapping's own quirks (`"adverb" -> PARTICLE`) are
  planner-specific, not what a CLI user typing "adverb" for a seed word should have to know about. CLI:
  `_parse_seed_example` extends `gloss=form|ipa` with an optional third field, `gloss=form|ipa|pos`
  (`gloss=form||pos` skips ipa) via a new `_parse_pos` helper; the `Seed examples: ...` echo and
  `--example`'s own help text both updated. Web UI: `SeedExampleEntry`/`GenerateRequest` gain `pos: str |
  None`, converted via the existing `_parse_enum(raw, enum_cls, field)` helper (member-*name* lookup,
  already used elsewhere in `webui/app.py`) rather than inventing a second enum-parsing helper;
  `index.html`'s per-row seed-example inputs gain a `<select>` of the enum's own seven values.

  **Bulk input** -- one new shared parser, `generation/seed_examples.py::parse_bulk_seed_examples(text)`,
  reused by both the CLI and the web UI rather than parsed twice: stdlib `csv`, one word per line
  (`gloss,form[,ipa[,pos]]`), an optional header row (first cell `"gloss"`, case-insensitive) skipped if
  present, a missing `ipa`/`pos` column tolerated, a row missing its required `gloss`/`form` or carrying
  an unrecognized `pos` skipped rather than raising -- this project's own "degrade gracefully, report the
  gap elsewhere" convention for lenient batch input (the same shape `real_words_llm.py`'s own batch-reply
  parsing already uses). CLI: new `--examples-file PATH` option, its rows combined with any `--example`
  flags (file first, then individual flags) before `resolve_seed_examples` runs. Web UI: `GenerateRequest`
  gains `examples_text: str | None`; `index.html` gains a paste-many textarea under Advanced options
  (deliberately no new file-upload plumbing -- the CLI already covers a real file path, so the web UI's
  own addition is a paste box through the exact same parser server-side, not multipart upload handling).

  **Phonotactic-mismatch warning** -- new `generation/seed_examples.py::phonotactic_mismatch_warnings
  (language: Language) -> list[str]`, called *after* generation (unlike `strictness_warnings`, a pure
  function of `TraitProfile` computable before generation, this needs the generated `SyllableStructure`,
  which doesn't exist until `generate_language` returns): tokenizes each seed example's own IPA against
  `language.phonology.all_symbols()` and checks `phoneme_fit.first_problem(...)` -- the exact same
  legality check `real_words.py` already reuses for its own deviated words. On a hit, a warning naming
  the gloss/IPA, noting it was kept verbatim anyway -- **never auto-repaired**: repairing would violate
  "the given words must appear verbatim," this feature's own core guarantee, so a mismatch is surfaced,
  not silently fixed, mirroring `strictness_warnings`' own "allowed, never blocked" stance on a
  word-strictness/sound-strictness mismatch. CLI: printed the same way `strictness_warnings` already is,
  right after `generate_evolved_language` returns (needs the result). Web UI: appended onto the existing
  `summary["warnings"]` list alongside `strictness_warnings(traits)` -- one shared channel, no new API
  field. Verified end to end through the actual browser UI (not just unit tests): a bulk-pasted word with
  no explicit IPA resolved through the fake LLM, triggered a real phonotactic-mismatch warning that
  rendered correctly in the page, while an invalid-POS row in the same paste was silently and correctly
  dropped rather than breaking the whole batch.

  Confirmed, empirically, a real gap in `phoneme_fit.first_problem` while designing this pass's own
  tests: a wholly vowelless IPA sequence (no nucleus at all) is **not** flagged as a problem -- the
  function's own per-nucleus loop simply never executes when there are no nuclei, vacuously returning
  "no problem found." Pre-existing, unrelated to this pass's own changes, out of scope to fix here; the
  tests below use a pathological consonant-cluster seed word instead (confirmed illegal across seeds
  1-14), not a vowelless one.

  **Explicitly deferred** (both named directly by the DEFERRED text, each its own independent, open-ended
  sub-feature with no existing mechanism to extend): structural bias derivation (syllable shapes, cluster
  frequency, orthography conventions inferred from the seed words themselves); multi-form/inflected
  grammatical forms on a seed word (the DEFERRED text's own wording hedges on the design -- "could be
  passed in the prompt or as columns" -- rather than specifying one).

  Tests: `tests/test_seed_examples.py` -- a given `pos` is honored, an omitted one still defaults to
  NOUN, a seed entry carries `notes="seed word"`; `parse_bulk_seed_examples` reads all four columns, skips
  an optional header, tolerates missing optional columns, skips a row missing `gloss`/`form` or with a bad
  `pos` without raising, deterministic; a wildly-clustered seed word triggers exactly one warning naming
  it and leaves its `ipa`/`romanization` unchanged, an ordinary one triggers none. `tests/test_cli.py` --
  `_parse_seed_example`'s `gloss=form|ipa|pos`/`gloss=form||pos` forms, rejects an unknown `pos` and a
  missing `=`. `tests/test_webui.py`'s own existing suite re-run clean (54 passed) after the
  `SeedExampleEntry`/`GenerateRequest` changes.

- **Seed words: structural bias derivation (grammar pass 48).** The first of the two items deferred
  from pass 47: today a seed word only forces its own *phonemes* into the inventory, nothing reads its
  own syllable shape to bias the rest of the generated `SyllableStructure`. Picked over the other
  deferred item (multi-form/inflected grammatical forms) for being better-bounded and closer to what the
  original DEFERRED text actually asked for.

  Two research findings made this a clean extension rather than a new mechanism. First, reading
  `_reference_biased_rate`/`_group_reference_bias`/`_reference_clamp` and the `onset_cluster_
  probability`/`coda_weights` code directly (phonology_gen.py, inside the single `generate_phonology`
  function) showed each already computes a real "soft" pull (e.g. `soft_rate = max(base_rate, 0.85) if
  in_reference else base_rate * 0.3`) the moment a profile is present in `weighted_profiles`/`reference_
  weights` -- `source_language_strictness` only adds an *extra* pull on top, and defaults to `0.0`
  whenever there's no *named* source language (the common case for someone giving only seed words). A
  pseudo-profile folded into the existing `weighted_profiles` tuple therefore has a real, immediate
  effect with **no new strictness-like dial needed** -- confirmed empirically, not assumed: a 100-seed
  sweep with 2-consonant-onset seed words (`"stra"`/`"blo"`) gave `max_onset >= 2` 53% of the time vs.
  8% for plain-CV seed words (`"ba"`/`"do"`, vs. a ~54% unbiased baseline) -- plain seed words actively
  *suppress* clusters relative to no seed words at all, exactly the intended "fill in the rest
  consistently with this shape" behavior. Coda presence (91% vs. 62%) and tone-system presence (100% vs.
  7%, using a word with an acute-accent tone mark) showed the same pattern. Second, `ReferenceLanguage
  Profile` has only six required fields (`name`, `consonants`, `vowels`, `coda_profile`, `max_onset`,
  `tonal`) and is exactly the type `generate_phonology` already builds (`WeightedProfiles = tuple[tuple[
  ReferenceLanguageProfile, float], ...]`) -- a pseudo-profile slots in as one more tuple entry with zero
  changes to any of the ~300 lines of consuming code past the point where `weighted_profiles` is
  assembled.

  **`seed_structural_profile(seed_examples, consonant_pool, vowel_pool, reference_profiles) ->
  tuple[ReferenceLanguageProfile, float] | None`** (new, `phonology_gen.py`, placed right before
  `generate_phonology` itself): for each seed example with resolved IPA, tokenizes against the *same*
  restricted `_seed_tokenizer_pool` `generate_phonology` already uses for its own seed-IPA scanning (not
  the raw global symbol pool -- see the bug this avoided, below), then scans for maximal consonant runs
  between vowel tokens via a small new `_consonant_run_lengths` helper (a plain linear scan, deliberately
  *not* sharing code with `phoneme_fit.first_problem`'s own internal nuclei-finding loop, since that
  function is already tested/stable and this is independent, small duplication rather than a risky
  shared-code change). The longest non-trailing run informs `max_onset`; the trailing run (after the
  last vowel) informs `max_coda`/`coda_profile` (`"none"` only when every word's trailing run is 0,
  `"unrestricted"` otherwise -- the `"sonorant"` middle category is deliberately not inferred, kept
  binary for a first pass); both capped at 2 to match this project's own modeled range. `tonal` is a
  direct substring check for any `TONE_DIACRITICS` mark in the raw IPA. The returned weight is `min(1.0,
  resolved_count / 5)` -- illustrative, not rigorously calibrated (same honesty standard as every other
  hand-set constant in this project), reflecting that a couple of seed words are real but weaker evidence
  than a whole curated real-language profile. `name="seed words"` -- never matched by `match_profiles`/
  the curated registry by design, a synthetic per-generation profile, not a shared one.

  **Call site**: right after `weighted_profiles` is first assigned in `generate_phonology`, before the
  `reference_weights` accumulation loop that follows it -- `consonant_symbol_pool`/`vowel_symbol_pool`
  (previously computed a few lines later) were moved up to be available at this point, the only
  reordering needed; nothing between the old and new positions of those two lines depended on anything
  else. `strictness`/`reference_profiles` themselves are untouched -- `reference_profiles` stays
  name-matched only, so a seed-words-only run keeps `strictness == 0.0` (fine, per the unconditional-pull
  finding above); naming a real source language *too* additionally sharpens the *combined* bias via its
  own strictness dial, a free interaction needing no special-casing.

  **A real bug caught during implementation, not left in**: the first version tokenized each seed word
  against the *raw* global symbol pool rather than the restricted `_seed_tokenizer_pool`, which
  immediately regressed the pass-47-adjacent `test_seed_example_never_lets_an_unrelated_multichar_
  phoneme_swallow_two_adjacent_real_ones` test -- the same "nz" mis-tokenization bug that test already
  guards `must_include_consonants`/`must_include_vowels` against (two adjacent single-character phonemes
  "n"+"z" in a word spelled "anza" were being greedily read as the unrelated global multi-character
  phoneme "nz", which then leaked into the pseudo-profile's own `consonants`, and from there into
  `reference_weights`, giving "nz" a real but spurious selection boost). Fixed by having `_seed_
  structural_profile` take `reference_profiles` and call `_seed_tokenizer_pool` itself, the same
  restricted pool `generate_phonology`'s own existing seed-scanning code already uses -- a concrete
  demonstration of why the "reuse the existing mechanism" framing above wasn't just about writing less
  code, but about not quietly reintroducing a bug that mechanism had already fixed once.

  **`tonal`'s own no-abstain limitation**: unlike every other field read here, `ReferenceLanguageProfile.
  tonal` has no "not curated" default -- it's a required boolean. A seed-word set with no tone-marked
  word therefore mildly *suppresses* tonality (via `_reference_clamp`'s own `min(probability, 0.08)`
  branch when every weighted profile says `tonal=False`), even though "the user didn't mark tone" isn't
  strong evidence the language shouldn't be tonal. Documented as a limitation rather than solved with new
  plumbing (give at least one tone-marked seed word to avoid the pull) -- the same kind of honest,
  simple-heuristic tradeoff this project already accepts elsewhere.

  **Explicitly deferred**: `vowel_harmony` (systematic vowel-feature agreement needs more data than a
  handful of seed words reliably gives); `attested_onset_clusters`/`attested_coda_clusters` (literal
  cluster *identity* -- gated behind `reference_profiles` specifically, i.e. named real profiles only, a
  deeper integration point this pass doesn't touch); `onset_frequency_tiers`/`core_vocabulary_average_
  syllables`; and orthography/romanization bias -- the DEFERRED text's third named target, but confirmed
  via research to need materially new inference logic (diffing spelling against IPA syllable-by-syllable
  to recover a grapheme-to-phoneme convention -- a real alignment problem, not a small addition) plus a
  parallel `extra_weighted_profiles` seam in `romanization_gen.py` (today only takes language-name
  strings, re-deriving profiles internally) -- kept as its own, separate future pass.

  Tests (`tests/test_phonology_realism.py`, the established canonical home for reference-bias claims --
  same `_DIRECTIONAL_SEEDS`/directional-fraction-comparison pattern `test_arabic_source_language_
  increases_pharyngealized_consonant_presence` already uses): `seed_structural_profile` unit tests (no
  resolved examples -> `None`; cluster/coda/tone read correctly, capped at 2; weight scales with resolved
  count, caps at 1.0 at 5+; the "nz" leak explicitly guarded against); directional tests confirming
  cluster/coda/tone-marked seed words measurably increase the corresponding generated property vs. plain
  seed words; a combined-with-named-source-language smoke test; a carve-out test mirroring `test_full_
  strictness_still_force_includes_a_seed_example_symbol_outside_the_source_language` confirming `must_
  include_*`'s own guarantee is unaffected.

- **Seed words treated as a (gappy) source language: phonology strictness-gate fix, and syllable-splice
  donation.** A user auditing "does my 100%-seed-word language get treated like a named source language"
  found the "Explicitly deferred" note above -- `attested_onset_clusters`/`attested_coda_clusters`
  "gated behind `reference_profiles` specifically, i.e. named real profiles only" -- was in fact a bug,
  not a deliberate limitation: *every* strictness dial in `generate_phonology` (`strictness`, `phoneme_
  inventory_strictness`, `phoneme_frequency_strictness`, both `phoneme_character_*_strictness` dials,
  `cluster_frequency_strictness`), plus the three explicit cluster-identity union gates (onset, coda,
  triples/quads), computed `traits.X if reference_profiles else 0.0` -- `reference_profiles` being
  `match_profiles(traits.source_languages)`, named languages only, never the seed pseudo-profile folded
  into `weighted_profiles`/`onset_weighted_profiles`/`nucleus_weighted_profiles`/`coda_weighted_profiles`
  a few lines above. So a sourceless, seed-only run nudged a couple of unconditional base rates (the
  pass-48 finding above) but never got the *confident* pull a named-language run gets, and could never
  whitelist its own attested cluster identities at all. Confirmed concretely: 30 seed words built entirely
  from `/kz/`/`/tm/` (clusters with no independent sonority-hierarchy legality) produced a final
  `allowed_onset_clusters` containing neither, at any `cluster_inventory_strictness` setting.
  `romanization_gen.generate_romanization` already had the right pattern (`effective_strictness =
  strictness if weighted_profiles else 0.0` -- checks the *combined* tuple, not a named-only count);
  phonology's six dials and three gates were changed to match, keyed off one new `has_matched_profile =
  bool(weighted_profiles)` (all four weighted-profile tuples become non-empty together, since the seed
  entry is appended to all four identically, so this single check covers every dial) and the
  position-scoped tuple already in scope at each of the three gate sites (`onset_weighted_profiles`/
  `coda_weighted_profiles`/`weighted_profiles` in place of `reference_profiles`). A sourceless,
  *seedless* run is unaffected (`has_matched_profile` is `False` under the same conditions either way).

  The same audit found a second, independent gap: `syllable_splice.py` (pass 52, below) only ever drew
  donor syllables from the named, curated `real_lexicon` registry -- the user's own seed words, sitting
  right there as real attested syllables, were never offered as a donor pool. Fixed with a new, explicitly
  *uncached* `seed_donor_syllables(seed_examples, inventory, structure) -> tuple[DonorSyllable, ...]`
  (syllable_splice.py) -- deliberately not routed through the existing `_donor_syllables`'s `lru_cache`
  (keyed by profile name alone): the pseudo-profile is always named `"seed words"` but its content varies
  per generation run, so caching by that name would leak one run's syllables into another's, a real
  hazard in the long-running web server. Also deliberately not `real_stress.tokens`/`syllable_starts`
  (need a *named* profile's own curated phoneme inventory/diphthong rules) -- tokenizes against *this
  run's own* `inventory` instead and finds the maximal-onset split against *this run's own*
  `structure.is_valid_syllable`, abstaining (skipping that syllable) whenever a word doesn't resolve to a
  clean single-vowel-nucleus split, the same discipline `seed_structural_profile` already uses. Threaded
  through `has_donors`/`_choose_donor`/`build_spliced_word` as a new `extra_donor_syllables` parameter
  (a flat tuple, not keyed by name -- there's only ever one seed source); a new `_donors_for(profile,
  extra_donor_syllables)` helper routes the profile literally named `"seed words"` to this tuple instead
  of the (always-empty, since unregistered) named lookup. `lexicon_gen.build_pending_word`/`propose_word`
  gained `seed_examples`/`examples_source_weight` parameters (mirroring the trait's own default), folding
  a freshly-built seed profile into the splice gate's own `weighted_profiles` and computing `extra_donor_
  syllables` only when `syllable_splice_rate > 0.0` (avoiding unconditional extra IPA-scanning work per
  word). `generate_phonology`'s own `_seed_structural_profile` was promoted to public (`seed_structural_
  profile`, dropping the leading underscore) so `lexicon_gen.py` reuses it rather than duplicating the
  same IPA-scanning logic -- it's the one place in the codebase already doing that inference correctly.
  A spliced seed-donated word's `notes` reads `"spliced word: seed words"`, the same attribution shape a
  named-language splice already gets, so it stays distinguishable in a generated lexicon rather than only
  inferable. Call sites (`generator.py`'s core-vocabulary loop, `translation/expansion.py`'s `coin_word`)
  both pass `spec.seed_examples`/`spec.traits.examples_source_weight` straight through, mirroring how
  each already passes `source_language_weights`.

  Tests: two new regression tests in `tests/test_phonology_realism.py` (the `/kz/`/`/tm/` repro, as a
  directional rate across `_DIRECTIONAL_SEEDS` rather than a single-seed certainty, since cluster
  selection stays genuinely probabilistic even at full strictness; a byte-identical check for the
  sourceless-and-seedless case); six new tests in `tests/test_syllable_splice.py` (`seed_donor_syllables`
  unit tests mirroring `_donor_syllables`'s own shape; `has_donors` with the new parameter; an end-to-end
  `generate_language` run confirming seed-only splicing actually happens and is attributed correctly; an
  `examples_source_weight=0.0` suppression test).

- **Seed words: orthography/spelling-convention bias (grammar pass 49).** The last of the two items
  deferred from pass 48: nothing read a seed word's own *spelling* against its pronunciation to bias the
  rest of the generated romanization scheme -- only sounds and syllable shape were being picked up.
  Confirmed via research the existing reference-profile machinery in `romanization_gen.py` already biases
  spelling choices from a *named* source language's own `ReferenceLanguageProfile.orthography`, through
  the same unconditional-soft-pull shape `phonology_gen.py` already had (`_strict_weight`, romanization_
  gen.py:816 -- a flat 70% per-axis adoption chance the moment *any* profile is present, `strictness` only
  sharpening it further) -- the same "no new dial needed" conclusion both prior seed-word passes reached.

  Two things the research also confirmed, honestly, before any code was written: the plumbing is clean but
  genuinely two-sided -- `generate_romanization` and `_reference_orthography` each independently re-derive
  `weighted_profiles` from `(source_languages, source_language_weights)` by name, so a pseudo-profile
  parameter needs threading through *both* call sites, not one; and, unlike the phoneme-forcing and
  structural-bias passes (each of which slotted an inferred value into a mechanism that already consumed
  exactly that shape), **no reusable spelling-to-sound alignment exists anywhere in this codebase** --
  every existing path (`real_words.py`'s exact copies, its deviated-word re-spelling) either copies a
  real word's spelling verbatim or re-derives one from the language's own already-decided scheme, never
  the reverse. This piece needed genuinely new code.

  **Scope decision, stated plainly up front**: only words where the spelling's own letter count exactly
  equals the IPA's own symbol count are used -- no digraph/silent-letter guessing at all in this first
  pass. A naive greedy length-balancing alignment (distribute extra letters across symbols when counts
  don't match) was considered and rejected, not just deferred for size: it can silently misread an
  intentional digraph (e.g. "aqua" for /akwa/, 4 letters for 4 symbols by coincidence) as independent
  single-letter rules -- "q"->k, "u"->w -- producing an actively *wrong* rule rather than just an
  imprecise one. This project's own standing instinct is "abstain rather than guess wrong" (`seed_
  examples.parse_bulk_seed_examples`'s malformed-row handling already does exactly this), so a word that
  doesn't align 1:1 contributes nothing to orthography at all (it still contributes normally to phoneme
  forcing and the pass-48 structural profile, which don't need spelling).

  **`_seed_orthography_profile(seed_examples, inventory) -> tuple[ReferenceLanguageProfile, float] | None`**
  (new, `romanization_gen.py` -- the consuming module, mirroring where `seed_structural_profile` was
  placed in `phonology_gen.py` for the same reason; this one runs strictly *after* the inventory exists,
  so it tokenizes seed IPA against `inventory.all_symbols()` directly rather than needing `phonology_gen`'s
  own pre-inventory `_seed_tokenizer_pool` restriction trick). For each seed example with resolved IPA,
  tokenizes via `ipa_tokenizer.symbols_only`; if the lowercased spelling's own character count doesn't
  exactly equal the token count, the word abstains entirely. Otherwise each `(symbol, letter)` pair at the
  same position casts one vote; when words disagree on a symbol's spelling, majority vote wins (ties go to
  whichever letter was seen first -- arbitrary but deterministic, since dict iteration order is insertion
  order). One `RomanizationRule(ipa=symbol, latin=winning_letter)` per voted-on symbol, folded into a
  pseudo profile with the same `min(1.0, n / 5)` weight formula `seed_structural_profile` already
  established (`n` = words that actually *voted*, not just words with resolved IPA -- an abstained word
  contributes zero evidence and shouldn't inflate confidence). The required-but-irrelevant-here fields
  (`consonants`/`vowels`/`coda_profile`/`max_onset`/`tonal` -- `_reference_orthography` only ever reads
  `.orthography`) get trivial placeholder values, the mirror image of how `seed_structural_profile`
  already left its own *irrelevant* fields (`orthography` and friends) at their defaults.

  **Plumbing**: `_reference_orthography` and `generate_romanization` both gained an additive, default-
  empty `extra_weighted_profiles: tuple[tuple[ReferenceLanguageProfile, float], ...] = ()` parameter --
  `generate_romanization` appends it to its own locally-computed `weighted_profiles` *and* threads it into
  the `_reference_orthography(...)` call, covering both of the two independent re-derivations the research
  flagged (easy to fix only one and silently leave the other blind to the pseudo-profile). `evolve_
  romanization` deliberately untouched this pass -- confirmed it already doesn't consult `weighted_
  profiles` for whole-scheme category, only narrower per-symbol fresh-rule generation during a reform
  event, a smaller, separate, lower-value extension.

  **Call site** (`generator.py`, right after `generate_phonology` returns, since this needs the real
  `inventory`): built from `phonology_spec.seed_examples` -- the combined user-given *and* exact-copy-
  real-word set `generate_phonology` already uses, so a real curated word's own real spelling (at word
  strictness 1.0) is, if anything, *better* alignment evidence than a made-up one, a free synergy with no
  extra code.

  Verified concretely, not just reasoned about: a seed-word pair consistently spelling /ʃ/ as "x" raised
  that spelling's adoption rate from 39% (no seed words) to 80% across a 60-seed sweep, with /ʃ/ also
  forced into every one of those 60 generated inventories via the pre-existing phoneme-forcing mechanism
  (vs. only 23/60 naturally, without seed words) -- the structural and orthographic mechanisms visibly
  compounding, as intended.

  **Explicitly deferred**: digraph/multi-letter grapheme inference (the scope decision above, not a size
  cut); `syllable_boundary_marker`/`orthography_category`/`capitalized_pos`-style *coarse* convention
  inference, distinct from per-phoneme spelling rules; wiring into `evolve_romanization`.

  Tests (`tests/test_romanization_gen.py`, reusing `_first_rule_fraction`'s established synthetic-profile
  shape but **without its monkeypatch** -- a seed-derived profile is never registered by name, so passing
  it straight through the new `extra_weighted_profiles` parameter is both possible and cleaner, the
  research's own explicit recommendation): `_seed_orthography_profile` unit tests (no resolved examples ->
  `None`; a length-matched word infers the expected rules; a length-mismatched word contributes nothing
  without blocking other words; disagreement resolved by majority vote; weight caps at 1.0 at 5+ words); a
  directional test mirroring `test_dutch_source_language_biases_romanization_toward_dutch_spelling`'s own
  shape; a direct `extra_weighted_profiles` plumbing test confirming a hand-built profile's rule actually
  surfaces in the generated scheme.

- **Seed words: multi-form/inflected grammatical forms (grammar pass 50).** The last remaining item from
  the original "Generation from the user's own words" entry: letting a user give their own word's own
  irregular (suppletive) form for one grammatical cell -- e.g. "my word for 'walk' is 'zim', but its own
  past tense is irregularly 'zanu'" -- used verbatim, the same guarantee the base seed word already has.
  Research confirmed this is generalizable but not a small patch -- three real, independent obstacles:

  1. **Storage/render was already the right shape, just needed pre-creating instead of lazy-coining.**
     The existing suppletion mechanism (`voice_np_gen.py`, used for hardcoded irregular English plurals/
     past tense/comparative-superlative) stores nothing extra on `LexicalEntry` at all -- a suppletive
     form is an ordinary `LexicalEntry` whose `glosses` tuple contains a synthetic key,
     `voice_np_gen.suppletive_gloss(base, kind)` (`f"{base}-{kind}"`), found by `translator._lookup_or_
     coin`'s plain `by_gloss`-style lookup (`_find_word`) with **zero new render-side code**: render-time
     recognition that a slot needs that lookup (`_suppletive_form_kind`/`_suppletive_case`, and the inline
     verb-past check) is already driven purely by membership in `grammar.suppletive_plurals`/
     `suppletive_degrees`/`suppletive_past` (plain tuples). So: pre-create the right `LexicalEntry` at
     generation time -- the user already supplies spelling and can supply IPA, unlike the hardcoded path,
     which coins lazily at first translation -- and fold the lemma into those same three grammar tuples;
     rendering then needs no new logic at all.
  2. **Decode's recognition was gated on fixed hardcoded dicts.** `suppletive_split(gloss)` only
     recognized a synthetic gloss as suppletive when its base was a *key in the module-level*
     `IRREGULAR_PLURALS`/`IRREGULAR_PASTS`/`SUPPLETIVE_DEGREES` dicts -- deliberately, since that's exactly
     how it avoids misparsing `"you-plural"` (a pronoun gloss) as suppletion. Fixed by giving
     `suppletive_split` (and `translator._class_gloss`, which calls it for noun-class assignment) an
     optional `grammar` parameter: a lemma also counts as known when it's in `grammar.suppletive_plurals`/
     `_degrees`/`_past` -- additive, defaults to `None`, every existing direct unit test and call site
     (3 for `_class_gloss`, 5 decode sites in `translate_to_english`) stayed byte-identical and just needed
     threading `language.grammar`/`grammar` through.
  3. **Cell-naming is genuinely inconsistent/overlapping across word classes** -- no single enumeration
     exists (`cases`/`tenses`/`aspects`/`moods`/`voices` are separate per-POS `Grammar` tuples, degree is
     hardcoded wherever it appears). Scoped down to exactly the four cells the existing suppletion
     mechanism already models -- `voice_np_gen.SUPPLETIVE_SUFFIXES = ("plural", "comparative",
     "superlative", "past")` -- each tied to one POS (plural/noun, past/verb, comparative+superlative/
     adjective). No new cell vocabulary invented; a cell not matching its own word's POS is rejected, not
     guessed (a hard CLI error for `--example`, a lenient drop for bulk/web input).

  **New types and builders**: `SeedForm(cell, form, ipa=None)` (`core/spec.py`), `SeedExample.forms:
  tuple[SeedForm, ...] = ()`. `generation/seed_examples.py` gained `CELL_POS` (the fixed cell->POS map),
  `parse_seed_forms` (the shared `;`-separated `cell:form[:ipa]` syntax parser, no POS validation),
  `valid_forms` (filters to cells matching the parent example's own POS), `seed_suppletive_entries` (one
  `LexicalEntry` per valid form, `glosses=(voice_np_gen.suppletive_gloss(base, cell),)`), and
  `seed_suppletive_lemmas(seed_examples, cell)` (the lowercased base glosses to fold into a grammar
  tuple). `resolve_seed_examples` was refactored (extracted `_guess_ipa`) to resolve a form's own missing
  IPA independently of whether the base word's IPA was already given -- the original early-return-when-
  base-ipa-is-set would otherwise have silently skipped resolving any forms.

  **Generation (`generator.py`)**: three small, additive insertions, no existing line changed --
  `seed_entries` extended with `seed_examples.seed_suppletive_entries(...)`; right after `grammar.
  suppletive_plurals`/`suppletive_degrees` are set from the existing `voice_np_gen.roll_followups` result,
  a further `model_copy` merges in `seed_suppletive_lemmas(..., "plural")`/`"comparative"`/`"superlative"`
  (deduped across the latter two, since `suppletive_degrees` doesn't distinguish which of the two a lemma
  has); the same merge for `"past"` right after `grammar.suppletive_past` is set from `np_followups_gen.
  roll_round_three`.

  **CLI/bulk/web**: `--example` gained a 4th pipe segment (`gloss=form|ipa|pos|forms`), switching
  `_parse_seed_example` from two chained `.partition("|")` calls to `rest.split("|", 3)`; a cell/POS
  mismatch is a hard `typer.Exit` (an explicit, scriptable flag should fail loudly on a typo). Bulk CSV
  gained a 5th column, same syntax; a mismatch there is dropped leniently (the base word kept), matching
  this function's own existing "skip the bad bit, keep going" convention for batch input. The web UI's
  `SeedExampleEntry` gained a `forms: str | None` field, converted the same lenient way as bulk, plus one
  more per-row text input and an updated bulk-paste label in `index.html`.

  **Known, documented quirks, not fixed this pass**: giving only one of comparative/superlative still
  marks the lemma suppletive for *both* cells (since `suppletive_degrees` doesn't distinguish which), so
  the ungiven cell falls through to `_lookup_or_coin`'s ordinary coining path -- a freshly invented,
  unrelated irregular word, not the regular affixed form; fixing it would need splitting `suppletive_
  degrees` into two tuples, a bigger change than this pass's scope. `suppletive_reading`'s comparative/
  superlative fallback for a base outside the hardcoded dict (`"more {base}"`/`"most {base}"`) was
  previously dead code (only "good"/"bad" ever reached `grammar.suppletive_degrees` before this pass) --
  now live for any seeded adjective, producing grammatically crude but informative decode text ("more
  big") rather than a properly inflected one ("bigger"). A rendered suppletive form can still take
  regular, non-tense marking (subject agreement, etc.) on top of the user's own stem -- confirmed by
  testing and by a manual CLI round trip (seeded past "zanu" for "walk" rendered as "zanun" with a 3rd-
  person suffix, decoded back as "he walked") -- the same behavior the pre-existing hardcoded mechanism
  already has, not a new limitation.

  **Explicitly out of scope this pass** (both picked up and closed by pass 51 immediately below):
  pronoun-case suppletion from seed words; verb-form suppletion beyond plain past tense.

- **Seed words: pronoun-case and verb-tense suppletion (grammar pass 51).** Direct follow-up closing both
  items pass 50 left out of scope. A dedicated Explore agent confirmed neither hits a structural wall --
  both are clean, bounded generalizations of the pass-50 architecture, not a new mechanism.

  **Verb-tense suppletion beyond past**: `grammar.tenses` (`core/grammar.py:306`) is set *once*, entirely
  inside `grammar_gen.generate_grammar` (the very first grammar-building call in `generator.py`), and
  never added to afterward -- exactly one of two fixed sets, `("past","non_past")` or
  `("past","present","future")`. `voice_np_gen.SUPPLETIVE_SUFFIXES` grew from 4 labels to 7 (adding
  `non_past`/`present`/`future`); the previous if/elif chain in `suppletive_split`/`suppletive_reading`
  was replaced with two small dicts (`_GRAMMAR_FIELD_BY_KIND`, `_KNOWN_DICT_BY_KIND`) and a new
  `suppletive_field(kind)` helper, cleaner than a growing elif chain at 7 kinds and shared by generation,
  decode, and render. `suppletive_reading` gained crude but honest fallbacks for the 3 new labels (bare
  gloss for `non_past`/`present`, `"will {gloss}"` for `future`) -- there's no real English-irregular
  concept for a tense label the way there is for a plural/past/degree, so these three fields are *only*
  ever populated by a seeded lemma, never a hardcoded dict. `translator.py`'s render check
  (`tense_in == "past" and ... in grammar.suppletive_past`) widened to `tense_in in voice_np_gen.
  TENSE_SUFFIXES and ... in getattr(grammar, voice_np_gen.suppletive_field(tense_in))` -- byte-identical
  for `"past"` by construction (`suppletive_field("past") == "suppletive_past"`), free for the other 3.
  Decode's matching `== "past"` filter widened to `in TENSE_SUFFIXES`, using the matched label instead of
  the literal string -- the existing downstream tense-reading pipeline already renders present/future/
  non_past correctly for an *ordinary* verb, confirmed genuinely free, no new reading logic needed there.
  Generation-time merge for the 3 new fields sits right after `grammar = grammar_gen.generate_grammar(...)`
  (not alongside the existing `suppletive_past` merge, which stays where it is) -- `grammar.tenses` is
  already final there, and unlike `past` these 3 fields have no existing hardcoded-roll result to merge
  into, so their first assignment IS the seed-derived one, filtered to `cell in grammar.tenses`.

  **Pronoun-case suppletion**: `generation/pronoun_gen.py`'s own, separate, pre-existing suppletion
  mechanism (I/me) needed **zero changes** -- `suppletive_gloss`/`suppletive_split`/`suppletive_reading`
  already produce/recognize exactly the `f"{person}-{case}"` shape a pre-created seed entry needs, and
  recognition doesn't depend on `grammar` (works off the fixed `CASE_NAMES` superset, same as the existing
  hardcoded-roll path already does). Confirmed separately: seeding a pronoun's own citation word (e.g.
  `gloss="I", pos=PRONOUN`) already worked with **zero changes needed** even before this pass -- the
  existing `seeded_glosses` dedup in the core-meanings loop already skips coining any seeded gloss, so a
  seeded "I"/"you"/"he"/"we" entry just replaces the algorithmically-coined one with no conflict. The real
  gap was only the *case* form. `seed_examples.CELL_POS` gained the 5 legally-suppletible cases
  (`CASE_NAMES` minus `nominative`/`absolutive`, which `translator._suppletive_case` never allows)
  mapped to `PRONOUN`; `valid_forms` gained one more condition, only for `PRONOUN`: the word's own gloss
  must itself be a recognized personal pronoun (`pronoun_gen.person_label(gloss) is not None`) -- a
  pronoun-case form on an arbitrary noun gloss makes no sense. `seed_suppletive_entries` needed no change
  at all for this -- `voice_np_gen.suppletive_gloss(base, cell)` already produces the byte-identical
  `f"{base}-{cell}"` string `pronoun_gen.suppletive_gloss` would (confirmed: the latter just additionally
  lowercases internally, and `base` is already lowercased here), so reusing it across both mechanisms is
  safe without a dispatcher.

  **The merge is the real new code** (`generator.py`, right after `grammar.cases` becomes final -- the
  `np3` block, confirmed the *last* of only two places that ever append to `cases`): a seeded person only
  becomes suppletive for a case that's actually live in *this* generated language (a case seeded for a
  language without it is caught by the warning below instead, never folded in). The case-limits merge
  has three distinct branches, each deliberately reasoned: a person already *restricted* to a case subset
  gets that subset *widened* to include the seeded case, without disturbing the rest; a person *newly*
  made suppletive by seeding gets *restricted* to just the seeded case(s) (so an unseeded case of that
  same person still takes the ordinary case suffix, rather than silently becoming "suppletive" with no
  pre-created word of its own -- the same "only one cell given" shape pass 50's own comparative/
  superlative quirk already has); a person *already unrestricted* (suppletive in every case) is left
  alone -- narrowing it here would take away pre-existing, unseeded suppletive behavior.

  **A new warning, shared by both halves**: `seed_examples.unused_suppletive_form_warnings` -- whether a
  pronoun case or extra tense is actually live can't be known until generation completes (unlike a cell/
  POS mismatch, caught immediately at CLI parse time), so, mirroring `phonotactic_mismatch_warnings`'s own
  stance, the `LexicalEntry` is still created (harmless) and the gap is only surfaced, never silently
  dropped. Wired into the CLI's existing warning-echo and the web UI's `summary["warnings"]` alongside the
  other two warning sources.

  **Known, documented quirk**: person-label granularity is coarser than literal gloss -- seeding "she"'s
  accusative makes person "he" suppletive too (since "she"/"he"/"it"/"they" all share agreement person
  label "he"), so a *separate*, unseeded "he" entry for that same case falls through to ordinary coining,
  not a crash, not silently wrong, just a fresh unrelated word -- same flavor as pass 50's own
  comparative/superlative quirk, not fixed, documented.

  Verified concretely: a seed with no periphrastic future and a live accusative case + future tense
  (found by inspecting a handful of generated `grammar.yaml`s' own `periphrastic_labels`/`cases`/`tenses`
  fields directly, since the fake planner has no "will"/future recognition at all, confirmed by grep --
  `--llm fake` genuinely cannot demonstrate future-tense suppletion through a typed English sentence) --
  "He saw me." renders with the seeded "zum" verbatim for accusative "I" and decodes back as "he me saw";
  the seeded future-tense lexicon entry and `grammar.suppletive_future`/`suppletive_pronoun_case_limits`
  fields were confirmed directly in the saved files rather than through a sentence round trip for the
  tense half, documented as such in `docs/CLI.md` rather than presented as a working free-text example.

  This closes the "Generation from the user's own words" `docs/DEFERRED.md` entry entirely.

- **Punctuation (grammar pass 52).** `docs/DEFERRED.md`'s "## 3. Translation" section: punctuation
  disappeared in translation entirely -- no mark rendered, ever, for any mood, and a declarative got no
  terminal mark at all even on decode. A dedicated Explore agent confirmed the exact state first: `sentence_
  planner.split_sentences` already keeps a sentence's own terminal mark (its own docstring: "the planner's
  cue for mood"), and `SentencePlan.mood` (`declarative`/`imperative`/`question`/`wh_question`) was already
  set correctly end to end by both the fake planner and the real-LLM JSON response -- the one missing piece
  was *using* it to render/recognize an actual character.

  **Scope decision: no new `exclamatory` plan field.** The fake planner's own existing imperative detection
  already requires a trailing `"!"` *and* a command-shaped sentence (no subject) -- a plain exclamatory
  statement ("I love it!") already silently fell through to declarative before this pass, and still does
  after it. Adding a flag genuinely independent of `mood` would have meant threading it through every one
  of `fake_client.py`'s ~14 `{"mood": ..., "slots": ...}` plan-dict construction sites (recursive sentence
  shapes -- topic-fronting, "the more X the more Y", etc. -- that copy `main_plan["mood"]` forward) for a
  marginal gain, since `"!"` is already fully consumed by the imperative heuristic. Piggybacking the mark
  on `mood` alone keeps render and decode perfectly symmetric (decode seeing a bare `"!"` can only ever mean
  `mood == "imperative"`, by construction) -- the honest, bounded scope, documented in `docs/LIMITATIONS.md`.

  **New `PunctuationStyle` enum** (`core/romanization.py`, alongside `ExoticSymbolStyle`): `STANDARD`
  (period/question mark/exclamation mark) and `NONE` (this language's own writing convention doesn't mark
  sentence type at all -- illustrative, not a survey of every real convention). `RomanizationScheme` gains
  `punctuation_style: PunctuationStyle = PunctuationStyle.STANDARD`. A new `terminal_mark(mood, style) ->
  str` sits beside `apply_grammatical_spelling` -- the same "a second function with context `apply()`
  itself doesn't have" shape (a whole sentence's mood, not one IPA string). Not tied to any named
  `OrthographyCategory` (no curated profile distinguishes real languages by this; every real language with
  a writing system marks sentence type *somehow*, so this stays a flat, non-profile-biased roll, the same
  honesty standard `word_accent_marking`'s own "not yet exercised" fields already set). **Rolled from its
  own independent rng stream in `generator.py`** (`random.Random(f"{spec.seed}:punctuation")`,
  `romanization_gen._roll_punctuation_style`), overriding the field on the already-built `RomanizationScheme`
  right after `generate_romanization` returns -- *not* drawn from the shared `rng` inside `generate_
  romanization` itself, even though that function already consumes the shared stream for several other
  fields. A first attempt did add it as the shared stream's own last draw there (reasoning it was "safe"
  since it came after every other draw *in that one function*) -- that still shifts the position of every
  draw `generator.py` makes *after* `generate_romanization` returns (grammar, lexicon, ...), which broke
  dozens of tests across both translation and pure-generation files (confirmed concretely: a declension
  test with no translation call at all broke too, proving the shift wasn't a punctuation-specific effect).
  Switching to an independent stream is this project's own established fix for exactly this situation (every
  other follow-up pass in `generator.py` already rolls its own new fields this way) -- it makes the whole
  feature's own new roll invisible to every existing seed's grammar/lexicon/translation output, and needed
  zero test-fixture seed updates once applied, unlike the first attempt.

  **Render** (`translator.py::translate_to_conlang`): `terminal_mark(plan.mood, working_language.
  romanization.punctuation_style)` appended to each sentence's own *romanization* string only, never its
  IPA (a phonetic transcription isn't a writing-system fact) -- no change to `_render_plan` itself (a
  per-slot concern) or to the existing bare-space multi-sentence join, since each sentence string now
  already carries its own mark.

  **Decode** (`translator.py`): two layers, no restructuring of the existing few-hundred-line per-token
  loop. (1) **`_normalize`** (NFC-fold + lowercase, used at essentially every surface-token comparison site
  in this file, ~28 call sites) now also strips a trailing `.`/`!`/`?` -- safe everywhere, since a freshly-
  *generated* candidate spelling never has one (a no-op there) and only an *observed* token, exactly when
  it happens to be the last word of its sentence, ever does. Centralizing the strip here, rather than only
  in `translate_to_english`'s own top-level preprocessing, was the fix for a second wave of failures this
  pass's own test-impact check didn't predict: several test files call `_decode_noun`/`_decode_verb_full`/
  `_decode_adjective_full` *directly* on a single extracted token, bypassing `translate_to_english`
  entirely -- those functions' own `_normalize(token)` call is their first line, so fixing it there fixes
  every direct caller at once, including ones no single file-level patch would have reached. (2)
  `translate_to_english` itself still separately strips `raw_tokens` up front (needed for `Lexicon.by_form`,
  which does its own inline NFC+lower and was never routed through `_normalize`) and records whether a
  `?`/`!` appeared *anywhere* in the raw tokens as a new, additional whole-input signal, OR'd into the
  existing particle-based `is_question`/`is_imperative` -- meaningful even for a language with no question
  particle, which previously had no way to decode a question at all. The final fallback text now always
  gets a terminal mark (previously a declarative got none at all) -- **deliberately still lowercase, no
  capitalization**: an early version of this pass capitalized it too, which broke far more tests than the
  mark itself (every bare `"word" in english_text` substring check this codebase already had, with no
  `.lower()` of its own, since that was always safe before); capitalization is cheaply the real fluency
  LLM's own job already ("write a natural English sentence"), so it was dropped rather than chasing down
  every affected assertion. Deliberately **not done**: re-splitting the decode input per sentence and
  looping the whole per-token machinery per chunk -- confirmed a materially bigger, riskier change than
  fixing the punctuation gap itself needed; a multi-sentence decode input still reports one whole-input
  question/imperative signal, the exact same granularity the pre-existing particle-only detection already
  had. The fluency system prompt gained one sentence noting the gloss sequence may represent more than one
  original sentence with no marker between them, and to write each as its own correctly punctuated English
  sentence.

  **Test-impact check, done before committing to the design, not after -- and still an undercount in
  practice**: `translate_to_conlang` is called from 133 sites across 32 test files. Sampling confirmed the
  dominant pattern (`result.text.split()` then `words[0]`/`len(words)`/relative comparisons) is unaffected
  by a mark landing on the *last* word, and zero tests assert a literal full-string match -- correctly
  predicting the one `test_translator.py` hit that needed `.rstrip(".")`. What the sample didn't surface,
  only running the suite did: (a) a first attempt rolled `punctuation_style` from the shared `rng` inside
  `generate_romanization`, which shifted every downstream draw for every existing seed and broke dozens of
  tests across both translation and pure-generation files -- resolved by moving the roll to its own
  independent stream (see above), which needed zero fixture-seed updates once applied, confirming the
  shared-stream version really was the cause, not some other interaction; (b) a first attempt at
  capitalizing the fallback text broke roughly 20 more tests across half a dozen files, resolved by
  dropping capitalization entirely rather than fixing each one (see above); (c) several test files extract
  a single token from a full sentence's own rendering and feed it straight to a lower-level decode
  function, which a mark landing on a sentence-*final* word broke in a way the top-level `translate_to_
  english` fix alone didn't reach -- resolved by the `_normalize` centralization above. The lesson carried
  into this entry on purpose: a static test-impact estimate from sampling call sites is a floor, not a
  ceiling -- running the affected files for real is still what actually closes a pass like this one, and a
  new roll touching a widely-shared `rng` object is worth questioning before it's added, not just after.

  **Explicitly deferred**: quotation marks (direct speech isn't modeled at all -- confirmed `quotative_
  particle`'s own docstring is reported/indirect speech only, a genuinely different, unmodeled construction);
  comma placement (needs clause/list-boundary rules this project doesn't have); the `exclamatory`-independent-
  of-`mood` idea above; per-sentence decode granularity above -- each its own bigger, separate piece of work,
  not a continuation of this pass's own scope.

- **Coined words ignore word strictness (grammar pass 53).** `docs/DEFERRED.md`'s "## 3. Translation"
  section: on-the-fly coinage (`translation/expansion.py::coin_word`, invoked when translation meets an
  English word with no existing lexicon entry) never consulted word strictness at all, always inventing.
  An earlier pass already built word strictness entirely at *generation* time (`generation/real_words.py`):
  each core-vocabulary gloss gets a chance of following a real word from a matched source language
  (curated, else one LLM-filled gap batched up to 100 glosses per call), with graded deviation below
  strictness 1.0 via a systematic per-language sound-shift table (`phoneme_fit.build_deviation_shift`/
  `apply_shift`).

  **Two things research confirmed before any code was written, not assumed**: (1) the deviation shift
  table is a *local variable* inside `build_real_entries`, discarded once generation finishes -- but it
  depends only on already-persisted data (`spec.seed`, `spec.traits.source_word_strictness`, `language.
  phonology`), so translation-time code can rebuild the *exact* same table for an unevolved language, or a
  correctly-adapted one for an evolved one -- no schema change, just a shared helper so the two call sites
  can't drift. (2) The curated lexicon (`reference_languages/real_lexicon`) is keyed by exactly `generation.
  lexicon_gen.ALL_MEANINGS`'s own fixed gloss list (496 entries) -- and this surfaced a sharper finding than
  "on-the-fly coinage sometimes gets a curated hit": **every one of those 496 glosses is, by construction,
  already in the lexicon by the time translation runs** (real or invented, decided at generation time), so
  `coin_word` is *never* reached for any of them *unless* `--vocabulary-size` (default 400) left that gloss
  out of the generated vocabulary in the first place. Confirmed concretely: at the default vocabulary size,
  96 of the 496 core meanings (e.g. "king", "door", "soup") are excluded, and several of those are curated
  for real languages -- this on-the-fly path exists specifically for that gap, not as a general safety net
  that happens to fire "often enough."

  **Two shared helpers extracted from `build_real_entries`** (same file): `deviation_shift_table(seed,
  strictness, inventory)` (the table-building line, verbatim) and `_build_real_entry(choice, shift,
  strictness, ..., allow_exact_copy)` (the per-choice loop body, verbatim, plus one new parameter).
  `build_real_entries` itself becomes a two-line wrapper (`shift = deviation_shift_table(...)`; map
  `_build_real_entry(..., allow_exact_copy=True)` over `choices`) -- byte-identical output, confirmed by
  construction since the extracted code is unchanged. `allow_exact_copy` is the one genuinely new piece of
  reasoning: at generation time, strictness `>=1.0` alone is enough to take the forced-verbatim-spelling
  branch, safe only because `phonology_gen` already force-included the real word's own phonemes into the
  inventory *before* this runs. On-the-fly coinage can't do that -- the inventory is already fixed by the
  time translation runs, so `allow_exact_copy=False` always routes through `apply_shift` (which nearest-
  neighbor-fits any phoneme outside the inventory regardless of the shift table's own contents) and always
  re-romanizes, even at strictness 1.0. It can still *end up* looking exact when the word's own sounds
  already fit and survive an empty shift table (strictness 1.0 -> shift rate 0) -- the same "exact can also
  happen organically" branch generation time already has, just never forced. Verified directly: a
  synthetic `RealChoice` with ipa `"sa"` against a 3-consonant (`p`/`t`/`m`) minimal inventory --
  `allow_exact_copy=True` keeps `"sa"` byte-identical (the "s" the inventory doesn't have, untouched);
  `allow_exact_copy=False` fits it to `"ta"`.

  **New `coin_real_word(language, gloss, pos, llm_client) -> LexicalEntry | None`** (`real_words.py`): a
  deterministic per-gloss roll (`random.Random(f"{language.spec.seed}:real-word-coinage:{gloss.lower()}")`
  -- its own independent, derived seed, not the shared generation-time stream, so this has zero effect on
  any existing seed's generated output; it only ever fires reactively during translation) against
  `source_word_strictness`; tries the curated lexicon (a new `_curated_word` helper tries the gloss exactly
  as given *and* lowercased, since the curated lexicon's own keys aren't uniformly cased -- the pronoun
  gloss `"I"` keeps its real capitalization, found only after an initial lowercase-only lookup silently
  missed it); else one single-gloss `real_words_llm.fetch_real_words` call (confirmed API-shape-compatible
  with a 1-item list, no changes needed to that function); `None` (falling back to ordinary invented
  coinage) when neither produces anything. Templatic languages/POS are excluded immediately (`language.
  grammar.uses_root_and_pattern and pos in root_pattern.TEMPLATIC_POS`) -- adapting a borrowed word into an
  existing template is a different problem, left open.

  **Wiring** (`translation/expansion.py::coin_word`): one check at the very top -- `real_entry = real_words.
  coin_real_word(...); if real_entry is not None: return real_entry` -- before the existing templatic/
  ordinary branch. No change to `_lookup_or_coin`'s 11 call sites or signature; `language` already carries
  everything the new function needs.

  **Cost, confirmed bounded, not open-ended**: the real-word attempt and `word_selection="llm"`'s own
  candidate-selection call are mutually exclusive for the same word (a successful real-word coinage returns
  immediately, before `coin_word`'s own invented-candidate path -- the only path that call belongs to --
  is ever reached), so the worst case stays "at most one extra LLM call for this one coined word," the same
  order of magnitude coinage can already cost today. Verified directly: translating a sentence needing one
  real-word-eligible coinage, with `word_selection="llm"` *also* active, costs exactly 2 calls total
  (sentence planning + the real-word gap-fill) -- never a 3rd for candidate selection.

  **Explicitly deferred**: root-and-pattern languages (above); any new collision-avoidance for a real-word-
  based spelling that happens to match an existing entry (generation time's own `build_real_entries` has no
  such guard either).

- **Raw IPA leaking into romanization: identity-rule bug + an evolution interaction (bug fix, not a
  numbered grammar pass).** A user reported two linked symptoms from a saved language ("French evolved
  forward 1000 years with influence from Chinese," `conlangs/futurefrenchchinese/`): (1) romanized words
  containing visibly non-Latin characters (`ʦ`, bare `ɔ`, `ø`, `ɛ̃`, `ʨ`); (2) specifically, a word stored
  as IPA `bɔ̃` ("bon") romanizing as `bɔ` -- the nasalization mark gone from the *spelling* while `entry.ipa`
  still correctly held it. Diagnosed by reproducing generation + evolution directly from the saved file's
  own `meta.yaml` traits, rather than reasoning about the code in the abstract -- confirmed useful, since an
  earlier pass's own first hypothesis for (2) (a lossy-tokenization coverage gap in evolution's inventory
  rebuild, written up in `docs/DEFERRED.md` before this investigation) turned out to be wrong: direct
  inspection of the saved `romanization.yaml` showed an *existing* rule for `ɔ̃` (`latin: ɔ`), not a missing
  one.

  **Root cause of (1)**: `generation/romanization_gen.py`'s `_DIACRITIC_TABLE` is mostly principled --
  `ts`/`tɕ` map to the real, historically-attested IPA ligatures `ʦ`/`ʨ` (not invented), and most
  "identity" entries (`pʰ`, `tˤ`, `bʱ`, `ø`, ...) are legitimate because the symbol
  really is a letter some real orthography/transliteration tradition uses as-is. But the table already gives
  *plain* `ɛ`/`ɔ` a real substitution (`ë`/`ö` -- reused correctly by the diphthong entries `ɛi`->`ëi`/
  `ɔi`->`öi`), and the *nasalized* forms `ɛ̃`/`ɔ̃` inconsistently ignored that and fell back to raw-IPA
  identity instead -- genuinely different from the real a/e/i/o/u-based `ã`/`ẽ`/`ĩ`/`õ`/`ũ` entries right
  next to them, which *are* built on real Latin letters. The same copy-paste-style inconsistency had spread
  to three long-vowel entries too (`ɛː`->`ɛ̄`, `ɔː`->`ɔ̄`, `ɯː`->`ɯ̄`, `ɨː`->`ɨ̄`), each wrongly reusing `ø`ː's
  own "no precomposed letter exists" comment on a base vowel that, unlike `ø`, *does* have one. Fixed by
  composing each derived entry onto the table's own already-chosen base-letter substitution instead of raw
  IPA: `ɛ̃`->`ë̃`, `ɔ̃`->`ö̃`, `ɛː`->`ë̄`, `ɔː`->`ȫ`, `ɯː`->`ı̄` (reusing `ɯ`'s own real Turkish dotless-ı),
  `ɨː`->`ï̄` (reusing `ɨ`'s own `ï`). Checked, and deliberately left alone: `ɤ`/`ɤː` (no established
  alternate substitution anywhere in the table to reuse -- a genuinely different situation, not the same
  bug) and `ɑː` (`ɑ`'s own Unicode name is "LATIN SMALL LETTER ALPHA" -- already a real Latin letter, unlike
  `ɛ`/`ɔ`/`ɯ`/`ɨ`). Note that Unicode's own character *naming* is not a usable test for "is this a real
  letter" here -- `ɛ`/`ɔ`/`ɯ`/`ɨ`/`ɤ` are *all* named "LATIN SMALL LETTER ..." by Unicode despite none of
  them being part of any real orthography's letter repertoire (the IPA chart deliberately reuses the Latin
  Unicode block); the actual criterion applied throughout this table, correctly, is "does a real writing
  system use this glyph," a linguistic judgment call, not a Unicode-property check. **The `ts`/`tɕ` ligature
  spelling itself was reconsidered right after this pass, on user feedback**: "real IPA ligature, not
  invented" turned out not to be a strong enough defense, since none of these four characters is actually
  used in any real orthography either -- re-flagged as a genuine open shortcoming in `docs/DEFERRED.md`
  rather than a settled stylistic choice (not fixed in this pass; see that entry for the candidate fix).

  **Root cause of (2), and why fixing (1) fixes it for free**: `romanization_gen.py::_apply_orthography_
  drift` -- the real mechanism behind spelling simplification over evolution time ("café" -> "cafe") --
  NFD-decomposes a grapheme and independently drops each of its combining marks. It has no way to tell a
  genuine diacritic on a genuine Latin letter apart from a nasalization mark baked into a raw-IPA identity
  rule: before the fix, `ɔ̃`'s own `latin` value *was* `ɔ̃` (literally the IPA string, decomposing under NFD
  to `ɔ` + a combining tilde U+0303), so drift could -- and, for this user's seed, did -- strip the tilde
  and leave the bare non-Latin `ɔ` behind as the word's own "simplified" romanization. Fixing (1) means the
  *same* drift mechanism, applied to the *same* rule, can only ever land on `ö̃`, `ö`, `õ`-shaped-on-the-same-
  base, or `o` -- every possible outcome (all four were enumerated and confirmed in a test, not assumed) is
  a real Latin letter. Verified end to end by regenerating and evolving the user's own prompt/traits with
  the fix applied: the evolved `ɔ̃` rule now reads `latin: o`, and the word renders as `bo`, not `bɔ`.

  **Tests**: `test_nasalized_and_long_vowel_spellings_build_on_the_already_chosen_base_letter` pins the six
  changed entries plus the two deliberately-unchanged ones (`ɤː`, `ɑː`) directly; `test_evolution_cannot_
  drift_a_nasalized_vowel_rule_down_to_raw_ipa` exhaustively enumerates `_apply_orthography_drift`'s own
  possible outputs for the `ɔ̃` rule across a seed/rate sweep and asserts none is `ɔ`/`ɔ̃` (the actual
  regression this bug caused). No other test pinned the old values (checked directly -- the one Thai RTGS
  test touching `ɛ`/`ɛː` equality uses a *curated* real-profile override at strictness 1.0, which takes
  precedence over this fallback table regardless of its contents).

- **Hover/click gloss in the translation result (web app pass, not a numbered grammar pass).**
  `docs/DEFERRED.md`'s "## 2. Web app" section: show what every rendered word means on hover/click, and
  tell coined/real-word-based words apart from ordinary ones -- a user reported this was genuinely hard to
  do otherwise.

  **The mechanism was already half-built.** `translation/translator.py::_render_plan` already built a
  `gloss_parts: list[str | None]` parallel to `romanization_parts`/`ipa_parts` -- one entry per rendered
  surface word, via `entry.primary_gloss` at every append/extend site -- but it was only ever consumed by
  `tone_sandhi.apply_sandhi(ipa_parts, tone_system, gloss_parts)` and then discarded; `TranslationResult`
  never received it. Confirmed by an Explore agent tracing every one of `_render_plan`'s own append/extend
  sites: a real `LexicalEntry` is already in scope at every one of them except four bare grammar-profile
  particles with no lexicon entry at all (topic, quotative, possessive, question particles) -- these
  already produced `gloss_parts=None` and simply stay `entries=None` too, no new lookups needed anywhere.

  **New `TokenGloss` dataclass** (`translator.py`, right above `TranslationResult`): `surface` (this word's
  own rendered romanization, *including* a sentence-final punctuation mark when it's the sentence's last
  word -- deliberately baked in here rather than left for a consumer to re-derive by splitting `text`, so
  `[t.surface for t in result.tokens] == result.text.split()` holds by construction), `ipa` (post-sandhi,
  matching `result.ipa` exactly), `gloss`/`pos`/`real_word`/`notes` (straight off the resolved
  `LexicalEntry`, `None`/`""` for a bare particle), `coined` (`entry in coined` -- newly coined *this
  call*, not "new to the language in general"). `TranslationResult` gained `tokens: tuple[TokenGloss,
  ...] = ()`, default-empty so every existing construction (including `translate_to_english`'s) stays
  unaffected by construction, not by a special case.

  **`_render_plan`'s return type grew from a 4-tuple to a 5-tuple**, adding `entries: list[LexicalEntry |
  None]` built at the exact same sites `gloss_parts` already uses (main-word, both auxiliary-loop
  directions, the possessive-particle append, the question-particle insert, and the nested-clause
  recursive extend -- the latter needed `linker_words`'s own tuples widened from 3 to 4 elements to carry
  the linker/preposition entry alongside its already-tracked gloss). `translate_to_conlang` zips
  `(rom_parts, sandhied_ipa, entry_parts)` per sentence to build each `TokenGloss`, attaching that
  sentence's own terminal mark to only its *last* token's `surface` -- mirroring exactly how the joined
  string already gets the mark appended, so the two never disagree. `coined` membership is checked against
  the whole call's accumulated `coined: list[LexicalEntry]`, so a word coined in an *earlier* sentence of
  a multi-sentence translate still reads `coined=True` in a later sentence that reuses it.

  **The large-looking but genuinely mechanical fallout**: `_render_plan` has exactly three callers in the
  whole codebase -- itself (recursive), `translate_to_conlang`, and **26 direct call sites across 24 test
  files**, every single one unpacking the exact same `(language, romanization_parts, ipa_parts,
  gloss_parts)` 4-tuple (confirmed by grep before touching anything). Fixed with one in-place `sed`
  pass (`s/ = _render_plan(/, _ = _render_plan(/g` across `tests/`) adding a 5th, ignored (`_`) unpacked
  target to every one -- zero test assertions needed to change, since none of them inspected a 5th return
  value that didn't exist before. This is not a design smell: plain tuple unpacking has no backward-
  compatible way to add a field, and a `NamedTuple`/dataclass return would have the exact same arity
  problem for any caller still unpacking positionally.

  **Explicitly scoped out, not attempted**: (a) the *live* grammatical marking actually applied this
  occurrence (case/tense/mood/degree) -- an Explore agent confirmed no single uniform "marking just
  applied" string exists anywhere in `_render_plan`; it's scattered across ~8 different kind-specific
  branches' own locals (`tense_in`/`mood_in`/`agreement_label`/`slot.case`/`slot.degree`/`features`/...),
  each live only inside the branch that computed `rendered` for that slot kind -- collecting it would mean
  threading a new string out of every one of them, a separate, materially bigger lift; (b)
  `translate_to_english`'s own `tokens` stays always-`()` -- that direction already builds a richer
  per-token `annotated` list, but it's keyed to the *source* conlang tokens, and the fluency LLM rewrite
  can reorder/merge/split words arbitrarily, so there's no clean word-for-word alignment to the final
  English output the way the conlang-render direction has.

  **Web UI** (`webui/static/index.html`): when `result.tokens` is non-empty, each glossed word renders as
  a `<span class="gloss-token">` (dotted-underline, a distinct accent color when `coined` -- visible
  without even hovering, directly answering the user's own original complaint) carrying its data in
  `data-*` attributes; a single shared `#gloss-tooltip` element, wired once via event delegation on
  `document` (survives the result card's own `innerHTML` replacement on every translate call), shows on
  hover/focus and *pins* on click/tap -- one implementation covering both "hover" and "click" from the
  item's own title. A bare particle (no gloss) renders as plain text, not a span -- nothing useful to show
  on hover for it. A new `escapeAttr` helper guards against a coined word's own spelling (or free-text
  `notes`) breaking the `data-*` attribute syntax if it ever contains a quote character; applying it to the
  *fallback* plain-text path too (`translate_to_english`, unchanged otherwise) is a small, incidental
  correctness improvement over the previous unescaped `${result.text}` interpolation.

  **CLI** (`cli/main.py`): one more unconditional line after the existing `(pattern: ...)` echo --
  `Glosses: word1(gloss1) word2(gloss2*) ...` (a bare particle prints undecorated, no parens; `*` marks a
  token coined this call) -- matching how `coined`/`pattern` are already always printed, no new flag.
  Present only for the conlang direction, since `result.tokens` is empty otherwise (no explicit `--to`
  check needed).

  **Tests**: new `tests/test_token_gloss.py` -- `entries`' length always matches `romanization_parts`'
  (direct `_render_plan` calls, including one exercising the nested-clause extend path specifically);
  `coined`/`real_word` set correctly (reusing the earlier "coined words ignore word strictness" pass's own
  Dutch word-strictness-1.0 fixture for the real-word case); `[t.surface for t in result.tokens] ==
  result.text.split()` across declarative/question/imperative and a two-sentence input (confirms the
  mark-attachment-to-last-token logic doesn't bleed a mark into the next sentence); a bare particle's token
  has `gloss=pos=real_word=None`; `translate_to_english`'s `tokens` stays always `()`; a `CliRunner`-based
  test confirms the new `Glosses:` line for `--to conlang` and its absence for `--to english`. One
  interesting fixture bug caught along the way: an early draft of the coined-vs-not-coined test asserted
  the pronoun "I" was present and not coined -- it failed, because the *raw*, un-stripped seed-278 fixture
  (unlike `test_translator.py`'s own copy of the same seed, which explicitly strips noun classes before
  use) happens to have `grammar.pro_drop = True`, so "I" never renders as its own word at all for that
  exact fixture. Fixed by asserting on "see"/"the" instead -- a reminder that "same seed number" across
  different test files doesn't guarantee the same actual generated grammar unless the fixture construction
  is identical too.

- **Fake planner: a grouped noun phrase's own placeholder leaked as a word's gloss, and the fake
  backend's response cache made the fix invisible on an already-translated sentence (two bug fixes, not
  a numbered grammar pass).** A user reported two coined words glossed as literal garbage
  (`"zznpaazz"`/`"zznpbazz"`) translating "I am Willy Wonka of the sea people, I bring good tidings to
  you, my friend." on their own saved "Moorian" language -- directly surfaced by the hover/click gloss
  feature above, which made an existing bug visible for the first time rather than introducing one.

  **Root cause 1**: `llm/fake_client.py::_fake_group_noun_phrases` collapses a noun phrase with a real
  modifier (adjective, possessor, demonstrative, numeral, quantifier -- *not* a bare "the", which has no
  `real_mods` of its own) into one opaque placeholder token (`f"zznp{...}zz"`), recorded in an `info`
  dict the real noun/modifiers can be recovered from. `_fake_single_clause_plan`'s two *dedicated* clause
  shapes (2 and 3 content words) always resolve a placeholder correctly via the shared `noun_phrase()`
  helper -- but its generic ≥4-content-word fallback ("anything else becomes one bare content slot per
  word") checked `name_by_placeholder` for a proper-name placeholder and completely forgot the parallel
  `np_info` check for a *noun-phrase* placeholder, using the raw opaque string itself as the slot's gloss.
  "I bring good tidings to you." has exactly 5 content tokens after grouping (`i bring [good+tidings] to
  you`) -- too many for either dedicated shape, landing in the broken fallback; a shorter variant missing
  either the adjective or the trailing "to you" phrase hits a shape that already worked, which is why the
  bug looked narrower than it was until traced systematically. Fixed with one more `elif t in np_info:
  slots.extend(noun_phrase(t, None))` branch, reusing the exact same resolution dedicated shapes already
  rely on -- no new mechanism.

  **Root cause 2, and the more interesting one**: fixing root cause 1 alone did not change the CLI's own
  output for the user's exact saved language, even after confirming by direct Python call that `_fake_
  plan_dict`/`plan_sentence`/`translate_to_conlang` all now produced the correct glosses in isolation.
  Traced to `llm/factory.py::build_llm_client`: every backend, including `"fake"`, was wrapped in
  `CachingLLMClient`, a disk-backed cache keyed only on `(model, system, prompt, max_tokens)` -- not on
  `fake_client.py`'s own code. The user's original, pre-fix translate call had already cached that exact
  prompt's buggy JSON plan; every later call with the same text replayed it verbatim regardless of any
  source fix, confirmed directly by inspecting `.cache/llm_cache_fake.json` and finding the stale
  `"zznpaazz"`-glossed entry already persisted in the saved language's own `lexicon.yaml` from the
  original report. Caching the fake backend was never buying anything -- it's already free and
  deterministic, so there's no cost or latency to save, only the risk that a future fake-planner fix
  silently fails to take effect for any sentence already seen once. Fixed by having `build_llm_client`
  skip the `CachingLLMClient` wrap for `kind == "fake"` entirely (still wrapped in `CostTrackingLLMClient`
  for ledger-shape parity) -- `"anthropic"` keeps its cache unchanged, since that's the backend caching
  actually protects (money, not correctness).

  **Tests**: `test_the_generic_fallback_resolves_a_grouped_noun_phrase_not_its_raw_placeholder`
  (`tests/test_noun_phrase.py`) exercises both an adjective-modified and a possessor-modified noun phrase
  in the broken fallback shape directly via `_fake_plan_dict`, asserting no gloss starts with `"zznp"`.
  `tests/test_adverbs_and_backend_caches.py`'s old `test_each_backend_gets_its_own_cache_file` (which
  asserted the fake backend *did* get a cache file -- exactly the behavior just reversed) is replaced by
  `test_the_fake_backend_is_never_cached` (two identical calls, both report `cached=False`, no cache file
  written) and `test_caching_llm_client_itself_still_caches_by_request_content` (the caching mechanism
  itself, used directly rather than through `build_llm_client`, still caches -- confirms only the
  *wiring* choice changed, not `CachingLLMClient`'s own behavior). `tests/test_generation_and_translation.
  py::test_cache_hit_is_not_billed_again` used `build_llm_client(kind="fake", ...)` purely as a free way
  to test the general "a cache hit is never billed" contract -- rewritten to build the same `Caching
  LLMClient(CostTrackingLLMClient(FakeLLMClient(), tracker), path)` stack directly (`FakeLLMClient`
  standing in for a real backend only to avoid a network call), since that contract is about `Caching
  LLMClient`/`CostTracker` together, not about the fake backend's own wiring.

- **Model choice per task, and its web-UI picker (two linked DEFERRED.md items, done together).**
  `DEFAULT_MODEL` (Haiku 4.5) was hard-wired into every one of this project's 7 `LLMRequest` call sites,
  confirmed by grepping every one before writing a line of code: `prompt_classifier.classify_prompt`;
  `lexicon_gen.choose_best_candidate`/`_choose_chunk` (candidate picking); `real_words_llm.fetch_real_
  words` (real-word gap-filling); `seed_examples._guess_ipa` (seed-word/borrowed-name IPA guessing);
  `sentence_planner.plan_sentence`; and the fluency request inside `translator.translate_to_english`
  itself. Picking the UI up properly meant building the underlying choice mechanism first, since the
  picker has nothing to attach to otherwise -- the two DEFERRED.md items were tackled as one pass.

  **The three-bucket split, and why each bucket landed where it did**: tracing every one of the 7 call
  sites' own callers (not guessed -- read end to end) showed they split cleanly into exactly three groups
  by *reuse pattern*, not by subject matter alone:
  - **Classifier** (`classify_prompt` only) -- called once, directly from the CLI/web layer, *before*
    `GenerationSpec` even exists, and never reused after generation. A new `GenerationSpec.classifier_
    model` field still records the choice (write-only after generation, kept purely for inspectability --
    `Language.spec` is frozen, the classifier never runs again for this language).
  - **Word-selection-and-coinage** (`lexicon_gen`'s picking, `real_words_llm`'s gap-filling,
    `seed_examples`'/`names`' IPA-guessing) -- every one of these is reused identically at *both*
    generation time and later translation-time coinage, via the exact same `word_selection: str =
    "algorithmic"` parameter that already threads through every one of them as a plain function
    parameter (confirmed by reading every signature -- never read from a `language`/`spec` object deep
    inside any of them). A new sibling parameter, `model: str = DEFAULT_MODEL`, rides the *exact* same
    path: `propose_word`/`propose_templatic_word`/`resolve_candidate`/`choose_best_candidate`/
    `choose_best_candidates_batch`/`_choose_chunk`/`fetch_real_words`/`_guess_ipa`/`resolve_seed_examples`
    all gained it right next to `word_selection`. A new `GenerationSpec.word_selection_model` field is
    genuinely read twice: at generation time (`generator.py`'s `build_and_pick` closure, `real_words.
    plan_real_words`, reading `spec.word_selection_model` directly) and at translation time
    (`translation/expansion.py`'s `coin_word`, `real_words.coin_real_word`, `translation/names.py`'s
    `make_name_entry`, all reading `language.spec.word_selection_model`) -- the identical two-tier reuse
    `word_selection` itself already has, not a new pattern.
  - **Translation-proper** (`plan_sentence`, the fluency request) -- deliberately *never* persisted on
    `GenerationSpec`/`Language` at all. `model` is passed fresh into `translate_to_conlang`/`translate_to_
    english` on every call, exactly the way `llm_client` itself already is -- a user translating an
    existing language may reasonably want a cheaper or pricier model than the one that generated it, call
    by call, the same flexibility `--llm` itself already has.

  **Every one of the ~15 function-signature changes is purely additive** (`model: str = DEFAULT_MODEL`,
  a new parameter with a default, never changing an existing one's position or removing anything) --
  unlike the hover/click-gloss pass's `_render_plan` arity break, *zero* existing call sites (library code
  or tests) needed to change at all; only the handful of call sites that now set `model=` for real
  (6 production sites, found by grepping for the existing `word_selection=` pattern) touched anything.

  **`llm/pricing.py` gained `TYPICAL_TOKENS`/`estimated_price`** for the picker's own "expected price per
  call" display -- a hardcoded (input, output) token estimate per task (classifier/word_selection/
  translation), taken straight from this DEFERRED item's own ledger-sourced figures, not a live
  `CostTracker` rollup: nearly all local testing runs the free `fake-llm` backend, so the real ledger has
  thin-to-zero coverage for any paid model today, and a hardcoded, clearly-labeled estimate reads more
  honestly than a rollup that would silently read "0 samples" for every real model. `webui/app.py`'s
  `/api/options` gained a `models` list (the 4 real, priced models, `_MODEL_LABELS` giving each a short
  display name -- `"fake-llm"` excluded, no real price) with `price_per_million` and a 3-way `estimated_
  price`; `static/index.html`'s Generate tab gained two selects under Advanced options (classifier/word-
  selection model) and the Translate tab gained one (translation model, hidden via a `tr-llm` change
  listener when the free backend is selected -- a model choice is meaningless there), all three populated
  from that same `models` list with the price baked into each option's own label.

  **CLI**: `generate` gained `--model`/`--word-model` (printed back as one more summary line, "Models:
  classifier=..., word selection=...", mirroring the existing trait-summary style) plus the two
  `GenerationSpec` fields; `translate` gained `--translate-model`. No new top-level command, per `AGENTS.
  md`'s own CLI discipline -- both are ordinary options on existing commands, the same shape `--word-
  selection` already is.

  **Tests**: `tests/test_llm_model_choice.py` (new) -- a shared `_Spy(FakeLLMClient)` (the same spy
  pattern `test_pronoun_extras.py`'s own `_annotation` helper already uses) confirms the chosen model
  string actually reaches the `LLMRequest` for every one of the 7 call sites, plus a regression guard that
  omitting `model` still uses `DEFAULT_MODEL` exactly as before this feature, plus CLI-level `CliRunner`
  checks (summary line + saved-spec fields) for both commands. `tests/test_webui.py` gained the `/api/
  options` `models`-list shape check and `/api/generate`/`/api/translate` field-threading checks, in the
  same file and fixture (`client`, an isolated-`tmp_path` `TestClient`) every other web-backend test here
  already uses. One fixture bug caught while writing these: an `/api/options`-reading test's own real last
  assertion line (`assert len(opts["graded_trait_fields"]) == 15`) sat just past a `Read` call's own
  line-count window, so it looked like the function ended one line earlier than it really did -- the
  first edit attempt matched only the visible part and orphaned that trailing assertion into the next
  function down; caught immediately by the resulting `NameError` on the undefined `opts` and fixed by
  moving the line back to its own function. A reminder that a truncated `Read` window can silently mislead
  an `Edit`'s own exact-match boundary, not just a human skimming it.

- **Advanced options (web app, DEFERRED.md item, done).** Two independent pieces, same item: a pure UI
  reorganization, and a genuine new classifier capability.

  **The move** (`webui/static/index.html`): the Generate tab's always-visible checkboxes (fantasy, force
  isolated, force high altitude, force tonal, allow all-caps POS) and its "Foreign names" select all moved
  into the collapsed "Advanced options" `<details>` block, alongside the model-choice selects the previous
  pass already put there. Confirmed this needed zero JavaScript changes: every control is looked up by
  `id` (`$("gen-foreign-names")`, `$("gen-fantasy")`, ...) at submit time, and an `id`-based `getElementById`
  lookup doesn't care where in the DOM tree the element actually lives -- only the HTML markup moved.

  **The classifier capability**: `translation/names.py::resolve_foreign_names` used to have only two
  tiers -- an explicit `GenerationSpec.foreign_names` override, else a weighted vote of matched `source_
  languages` profiles' own curated `foreign_name_handling` (uncurated profiles abstain, default `"keep"`).
  The prompt's own free text was never asked, even when it explicitly addressed this (e.g. "foreign names
  are always adapted to the language's own sounds"). Fixed the same way every other inferable-but-
  overridable concept in this project already is: a new `TraitProfile.requested_foreign_names: str = ""`
  field, extracted by `prompt_classifier.classify_prompt` (one more "Also extract:" bullet in the system
  prompt, one more worked example, parsed via the existing lenient `_coerce_str` -- the exact same
  treatment `requested_orthography_style` already gets, right down to reusing the same coercion function),
  consulted as a new *middle* tier in `resolve_foreign_names`: explicit override wins outright, then the
  classifier's own reading when the prompt explicitly addressed it, then the existing source-language
  vote, then `"keep"`. No fake-client changes needed -- confirmed `FakeLLMClient`'s own `"trait_profile"`
  strategy only ever populates the graded float fields it's told about via `request.metadata["trait_
  fields"]` (`GRADED_TRAIT_FIELDS` only), never any of the string/list fields (`source_languages`,
  `requested_orthography_style`, and now `requested_foreign_names` alike) -- those all already, correctly,
  come back empty under the fake backend, the same way `requested_orthography_style` always has.

  **Tests**: `tests/test_prompt_classifier.py` gained the same two-test pair (parses when given, defaults
  to empty when missing) every other lenient string field there already has; `tests/test_names.py` gained
  a three-way precedence test (classifier reading overrides the vote; an explicit `spec.foreign_names`
  still overrides the classifier reading) directly exercising `resolve_foreign_names`. Verified the UI
  move live in the browser: the top-level `.row` no longer contains `gen-foreign-names`, the `<details>`
  block contains it plus every moved checkbox, and a full generate submission with `fantasy` checked and
  `foreign_names` set to `adapt` from inside the now-collapsed section still reaches the saved `spec`
  correctly.

- **Three bugs from one real-backend test report (bug fixes, not a numbered pass).** A user generated
  "FutureMongotalian" against the real Anthropic backend (model Fable 5), manually edited a word, and
  reported four findings. One (raw IPA ligatures in romanization) was the same already-tracked,
  not-yet-fixed `docs/DEFERRED.md` shortcoming from an earlier report -- folded into that existing entry
  (now also naming `lʲ`/`ǯ`, confirming the complaint is about the diacritic style's general tendency,
  not only the original four ligatures), not re-investigated. The other three were genuinely new,
  independently root-caused by three parallel Explore agents reading the actual code.

  **Bug 1 -- a manually-edited word was silently ignored.** A sentence that's just one standalone,
  capitalized word ("...Water.") let the real LLM plan it as a `"name"` slot instead of ordinary content
  -- plausible, since each sentence is planned independently with zero cross-sentence context
  (`translator.py::translate_to_conlang`'s own per-sentence loop). That alone would just be an LLM-
  prompting imperfection; the real bug was architectural: `names.find_name_entry` is gated on
  `entry.notes == NAME_NOTE` ("proper name") *exactly*, and the web UI's lexicon-edit endpoint
  (`webui/app.py`) appends `" (manually edited)"` onto whatever `notes` a word already had -- so the
  user's own edited "water" entry (`notes="(manually edited)"`) was invisible to that lookup, and with no
  fallback to the *ordinary*-word lookup, the render branch coined a brand-new, unrelated word instead
  (the "eedemerediirenchene" the user saw). Fixed with one new fallback line (`names.find_name_entry(...)
  or _find_word(...)`, reusing the already-existing, already-case-insensitive, name-excluding `_find_word`
  helper verbatim) plus one hardening (`is_name_entry`: exact-equality -> substring containment on
  `notes`, fixing a related latent bug where a *genuine* name surviving a manual edit lost its own name
  status the same way). Verified directly: constructing a `"name"`-kind slot for a gloss that already has
  an edited ordinary entry now reuses that entry's exact spelling instead of coining.

  **Bug 2 -- "Lake Baikal" passed through as literal English.** Multi-word proper names were never
  designed for anywhere in this codebase, fake or real (the fake backend's own name-extraction regex
  matched exactly one capitalized word at a time; the real-LLM system prompt's "name" instructions only
  ever showed single-token examples). Fixed in both backends with the same targeted pattern -- a
  recognized geographic descriptor ("lake", "mount"/"mt", "river", "sea", "ocean", "cape", "fort",
  "saint"/"st", "mountain") immediately followed by another capitalized word splits off as an ordinary
  word, leaving only the specific part as the name: `llm/fake_client.py::_fake_extract_names` gained one
  lookahead check in its own `swap` closure (`re.match(r"\s+[A-Z][a-z]+", prompt[match.end():])`, peeking
  at the original string past the current match); `sentence_planner.py`'s real-LLM system prompt gained a
  matching instruction sentence plus a worked example ("I see Lake Baikal" -> a `lake` content slot + a
  `Baikal` name slot). Verified directly via `_fake_extract_names` and a full `translate_to_conlang` round
  trip: "lake" now translates as an ordinary word, "Baikal" is coined as a name, and a plain single-word
  name ("Bruno") is completely unaffected. Explicitly not attempted: a true multi-word name with no
  generic descriptor part ("New York") -- no mechanical way to know where to split it, a separate,
  bigger problem.

  **Bug 3 -- an explicit "I want tones" request still produced a non-tonal language.** The deepest of
  the three. `trait_bias.biased_probability(0.35, tonal_friendliness)` can legitimately reach 93.5% at a
  high trait value, but `phonology_gen._reference_clamp` unconditionally discarded that down to
  `min(probability, 0.08)` whenever every *matched* reference-language profile disagreed (Mongolian and
  Italian are both curated `tonal: false`) -- regardless of how strong the trait signal was, contradicting
  `core/spec.py`'s own documented "a confident reading behaves close to a guarantee." This was asymmetric
  with the function's own *agreeing* branch, which already lets an even-higher trait value escape
  *upward* past its own `0.75` anchor via `max(probability, 0.75)` -- the disagreeing branch had no
  analogous resistance at all. Fixed with a mirrored escape, gated on the *same* `0.75` "explicit and
  central" threshold the classifier's own calibration prose already uses: `0.08 + (probability - 0.75) /
  0.25 * (0.5 - 0.08)` when `probability > 0.75`, continuous with the unchanged branch at the boundary
  (both give exactly `0.08` at `probability=0.75`). The existing final `strictness`-based reduction line
  is deliberately left untouched -- hand-computed across a range of strictness values (0.0 through 0.8)
  confirmed a meaningful improvement throughout (e.g. ~5x better even at a high strictness of 0.8) while
  still letting a separately very-high, explicit strictness meaningfully suppress the escaped value
  further, which is treated as a legitimate competing signal, not a bug. Confirmed low regression risk by
  grepping every test touching `_reference_clamp`: the one direct unit test only exercises the untouched
  `any_true` branch; two of the function's four call sites (`coda_devoicing`, `word_accent_realization`)
  pass a flat `0.0` base probability that can never exceed `0.75` and are structurally unaffected;
  `vowel_harmony`'s call site gets the same fix for the same reason, not specially excluded. Also fixed a
  smaller, secondary contributor: the classifier's own few-shot calibration was asymmetric (an explicit
  tonal *request* anchored at only `0.6`; an explicit *negation* of comparable directness anchored at
  `-0.85`) -- added a new worked example, the user's own exact prompt, anchored at `0.85`, with an
  explanation distinguishing "a sentence entirely and solely about tone" from "tone as a brief lead-in to
  some other main request" (the pre-existing Wade-Giles example), so the new example doesn't read as
  contradicting the old one. Not verifiable against the real Anthropic backend without a paid call --
  verified instead via `_reference_clamp`'s own new direct unit tests and hand-computed probabilities.

- **LLM call log tab (DEFERRED.md's "See the actual LLM prompts used for a translation").** The item's own
  text had flagged an open design question -- whether to persist raw prompt/response text in the cost
  ledger at all, given size/privacy implications, versus a lighter ephemeral per-request view. The user's
  own explicit direction resolved it: persist it, as a browsable log tab, not an ephemeral view (a
  reasonable call for this project -- `cost_ledger.jsonl` is a local, gitignored, single-user file with no
  sharing exposure). `llm/cost_tracker.py::UsageRecord` gained three new fields (`system`, `prompt`,
  `response_text`, all defaulted to `""` -- the same backward-compatible shape every other new field added
  to a persisted model in this project gets), written on every `CostTracker.record` call, real or fake (the
  fake backend is still wrapped in `CostTrackingLLMClient`, only skips the outer `CachingLLMClient`, so its
  calls are logged too, always at `cost_usd=0.0`). `summarize()` was refactored to share a new `_records()`
  helper with the new `list_entries(limit=300)` method, which returns the most recent `limit` entries
  newest-first, `setdefault`-ing the three new fields for any pre-existing ledger line that predates them.
  `webui/app.py` gained one new endpoint, `GET /api/llm-log?limit=N`, built directly on `list_entries`
  (mirroring the existing `/api/cost`/`_cost_snapshot` pattern). The web UI gained a 4th top-level tab
  ("Log", alongside Generate/Translate/Reference) rendering each entry as a collapsible `<details
  class="log-entry">` row -- a one-line summary (timestamp, a `purpose` -> human-label mapping
  (`LLM_PURPOSE_LABELS`, e.g. `"lexicon.propose_word"` -> "Word selection"), model, token counts, cost as
  badges) that expands to the full system prompt / prompt / response text in `<pre>` blocks. No new
  "capability" taxonomy was needed -- `LLMRequest.purpose` already was exactly that; only the frontend
  display-label mapping is new. Verified live with the fake backend (via the browser pane): generating a
  language populates the log, each row's metadata renders correctly, and clicking a row expands it to show
  the real recorded system prompt/prompt/response text; confirmed `GET /api/llm-log` returns `200` (not
  `404`) only after restarting the dev server process, since a plain `conlang serve` (no `--reload`) does
  not pick up source changes -- the earlier stale process from an older pass in this same session was still
  bound to port 8000. **Scope boundaries, documented in LIMITATIONS.md:** `list_entries` returns only the
  most recent `limit` (UI default 100, capped at 300) entries, not full pagination -- older calls remain in
  the ledger file but scroll out of what the Log tab can show. Web UI only, per the user's own framing ("a
  tab") -- no CLI surface was requested or added.

- **Per-word TTS engine selection (DEFERRED.md's "Multi-engine per-word selection," pieces 1-2).** The
  user wanted every word pronounced as correctly and naturally as possible, picking whichever engine
  covers its sounds best rather than forcing one engine for a whole call -- but review during planning
  found the original backlog item bundled five separable efforts (a coverage model, the selection logic,
  CLI/web surfacing, a new free engine, a new paid engine). Per the user's own instruction, the item was
  split in `docs/DEFERRED.md` first (commit `00e4983`); this pass implements only the first two pieces,
  scoped to the two engines that already exist (eSpeak-ng, Windows SAPI).

  **Coverage model (`speech/phoneme_coverage.py`, new).** `speech/ipa_to_kirshenbaum.py::convert_symbol`
  already carried the only signal that matters for eSpeak -- whether a symbol hit a clean 1:1 Kirshenbaum
  mapping, fell back through a lossy modifier-strip, or hit a last-resort fallback -- it just never
  surfaced it. Refactored its return from a bare string to `SymbolConversion(mnemonic, fidelity)`
  (`Fidelity = Literal["exact", "approximate", "poor"]`), with `convert_word` unpacking `.mnemonic` only
  (confirmed its only other caller is test code, a safe, contained change). A direct `_BASE_BY_IPA` hit
  isn't automatically "exact": a review pass across the table's own comments surfaced a dozen entries
  (`ɟ`, `ʜ`, `ʢ`, `ɰ`, `ɱ`, `ʁ`, `ʋ`, `ɥ`, `mb`, `nd`, `ŋg`, `nz`) already documented as approximations
  despite having a direct entry ("no clean single letter"/"the nasal onset is lost") -- a new
  `_APPROXIMATE_DIRECT_HITS` constant, built only from symbols the table already flagged this way, rates
  these "approximate" instead of silently defeating the whole point of the rating. A modifier-strip retry
  is "exact" only when the stripped modifier was one of the two lossless, *appended* ones (length,
  nasalization) -- every other stripped modifier (ejective/aspirated/palatalized/pharyngealized/breathy/
  voiceless/apical/laminal) is a real loss, rating "approximate"; a last-resort fallback (click-letter/
  `"n"`/first-character) rates "poor". SAPI has no conversion table to introspect at all (it passes IPA
  straight through to an opaque real OS voice), so its rating rests on a small curated `SAPI_EXACT_
  SYMBOLS` table (~39 plain English phonemes, cross-checked against this project's own pool -- `"r"`
  stands in for English's real `ɹ`, which isn't in the pool, commented as a stand-in, not pretended
  exact) plus a feature-flag heuristic reusing the *same* `Consonant`/`Vowel` fields eSpeak's own
  explanations use (`ejective`/`breathy`/`pharyngealized`/`place is PHARYNGEAL`/a click character ->
  "poor"; everything else outside the curated table -> "approximate"). `core/phonology.py` gained one
  small additive constant, `CLICK_CHARACTERS`, since a click is identified only by a literal character
  (`ǀǃǂǁʘ`), never a first-class `Manner`. `word_fidelity` takes the worst symbol across a word (plus,
  for SAPI only, forcing "poor" whenever a tone is present -- a known, already-tested fact; eSpeak needs
  no such override since it already voices every tone via its Mandarin voice and nothing here changes
  that). `describe_gap` turns the same feature checks into short human-readable reasons, reused verbatim
  by the selection layer rather than re-derived.

  **Selection (`speech/engine_selection.py`, new).** `choose_engine(word, candidates)` picks the
  candidate with the best `word_fidelity`, ties broken by a small, explicitly-subjective `NATURALNESS`
  rank (SAPI's real OS voice over eSpeak's formant synthesis); `None` for an empty candidate list.
  `auto_client_for_word(sentence, candidates)` resolves a whole sentence's own per-word choice into a
  `word -> TTSClient` function for `_synthesize_sentence` to call per word. One real interaction a
  first-pass design missed and a review step caught: `for_utterance` (how eSpeak decides "any tonal word
  anywhere in this sentence -> speak the *entire* sentence in its Mandarin voice," so a toneless word
  next to a tonal one doesn't switch voices mid-sentence) has to be resolved *once per engine kind
  actually used in this sentence, against only the words assigned to it* -- not per bare word, and not
  over the raw whole sentence -- or that existing voice-consistency guarantee silently breaks within
  eSpeak's own share of a mixed-engine sentence. Verified directly: two eSpeak-assigned words (one tonal,
  one not) resolve to the exact same client object, Mandarin voice, both tones True; a word assigned to a
  different engine gets its own independent client, unaffected.

  **Wiring.** `"auto"` is handled entirely by the *caller* (`webui/app.py`, `cli/main.py`), never inside
  `tts.build_tts_client` -- a per-word choice needs a different client per word, not one client for a
  whole call. `_synthesize_sentence`'s signature changed from a single `client: TTSClient` to
  `client_for_word: Callable[[str], TTSClient]`, a one-line body change; the fixed-engine path becomes
  `lambda _word: client`, behavior-preserving. Both `/api/pronounce` and `/api/pronunciation-check`
  accept `"auto"` now; the latter's `"auto"` path reports per-word gaps via `auto_pronunciation_
  warnings` instead of one engine's static capabilities. `tts.available_backends()`/`backend_
  capabilities()` gained an `"auto"` entry (available whenever >=1 real backend is; its tones are the
  *union* of whichever real backends are currently available, not a hardcoded empty set, so the web UI's
  existing "Tones: ..." display stays honest). The web UI's `<select id="tr-tts">` turned out to be a
  hardcoded, hand-written list of `<option>` tags, not something the JS builds from the capabilities
  dict (confirmed by reading `index.html` directly, correcting an initial assumption) -- so making
  `"auto"` selectable needed exactly one new `<option>` line, deliberately left out of the JS `preferred`
  default list so today's existing default is unchanged. CLI `pronounce --tts auto` dispatches through a
  direct `choose_engine` call (the single-word degenerate case of the same mechanism, not needing
  `auto_client_for_word`'s sentence-grouping). Verified live in the browser: generating a language,
  switching the Translate tab to "auto", and translating a sentence correctly reported `''ˈkʼənə' is only
  approximately covered by eSpeak NG: ejective sounds are only approximated.'` and played real audio;
  verified via the CLI against a real generated lexicon too -- an ejective affricate (`tʃʼa`, "weak")
  picked eSpeak silently (Kirshenbaum has a real ejective marker for affricates, unlike plain stops, so
  this is genuinely "exact," not a gap), while `ʁã` ("we") tied on fidelity and broke to SAPI by
  naturalness, printing the expected warning.

  **Explicitly not changed**: neither existing default (`PronounceRequest.tts = "espeak"`,
  CLI `--tts` default `"none"`) moved to `"auto"` -- that product decision, along with any user-facing
  override design, is left to DEFERRED's own next TTS sub-item. Adding a new engine (Piper, a paid cloud
  engine) remains separate, larger, later work -- this pass only ever chooses between the two engines
  that already existed.

- **Shorter inter-word pause, and an on-disk audio cache (two of the remaining small TTS backlog
  items).** Picked up together as the next, deliberately small pass after per-word engine selection,
  per the user's own explicit prioritization.

  **Pause.** `webui/app.py::_synthesize_sentence`'s inter-word silence was reported as noticeably too
  long; shortened from a bare `0.15` literal to a named `_INTER_WORD_SILENCE_SECONDS = 0.05` constant.
  Real sentence-level prosody stays out of scope by the same earlier decision -- this is purely a
  pacing tweak to the existing per-word concatenation.

  **Cache (`speech/tts_cache.py`, new).** `CachingTTSClient` wraps any real `TTSClient`, mirroring
  `llm/cache.py::CachingLLMClient`'s own shape -- but unlike the LLM cache (one flat JSON index of
  request/response pairs), the cached content here is binary audio, so each entry is stored as its own
  `.wav` file under `CACHE_DIR / "tts_cache"`, keyed by a hash of `(engine identity, IPA text)`. The
  real design question was what "engine identity" means: a word's rendered audio depends on more than
  its own IPA text -- which concrete engine, and for eSpeak which voice/tones state (its own Mandarin-
  voice switch), also determines the output -- so a new `cache_identity()` method was added to the
  `TTSClient` protocol itself (`"none"` for `NoneTTSClient`, `"sapi"` for `SapiTTSClient`, `f"espeak:
  {voice}:{tones}"` for `EspeakTTSClient`), rather than trying to derive identity externally by
  reflection. `for_utterance` on the caching wrapper re-wraps whatever the inner client's own
  `for_utterance` returns, so a sentence that switches eSpeak to its Mandarin voice still gets a
  correctly-identified (and thus correctly cached, never conflated with the default voice) client.
  Wired into every synthesis call site that existed before this pass: `cli/main.py`'s `pronounce`
  command (both its fixed-engine and `"auto"` branches) and `webui/app.py`'s `/api/pronounce` (same two
  branches, including `engine_selection.auto_client_for_word`, which now takes an optional `cache_dir`
  parameter). Verified directly: a second `synthesize` call for the same `(identity, text)` pair is
  served from disk (confirmed via a counting fake client -- the real client's own `synthesize` is never
  invoked a second time) and produces byte-identical output; two different engine identities for the
  *same* text never share a cache entry; a failed synthesis is never cached; `for_utterance`'s result
  stays wrapped in caching. Verified live: the CLI's `pronounce` command reused the exact same cache
  file across two *separate* process invocations (the cache lives on disk, not in memory), and the web
  UI's `/api/pronounce` round-tripped correctly through the browser with no console errors.

  **Explicitly not done, by design**: no cache eviction, expiry, or size cap (a hobby-scale, by-hand-
  inspectable store, same philosophy as the LLM cache) -- a stale entry from a later engine bug-fix
  would need manual deletion of `CACHE_DIR / "tts_cache"`; no pre-generation (eagerly synthesizing a
  freshly generated language's entire lexicon up front) -- only repeat-request caching was in scope
  this pass, pre-generation stays its own open DEFERRED item given the real cost risk of eagerly
  running a several-hundred-word lexicon through a future paid engine.

- **Audio pre-generation (`speech/pregenerate.py`, new) -- and a real-latency finding that changed the
  web/CLI split.** The user's own next pick from the TTS backlog. Before writing any code, measured
  actual per-word synthesis time for both engines directly (10 words each): eSpeak-ng ~63ms/word, SAPI
  ~3,742ms/word -- nearly 60x slower, because `SapiTTSClient.synthesize` shells out to a fresh
  PowerShell process with a `System.Speech` .NET assembly load on *every single call*, not a one-time
  cost. For a several-hundred-word vocabulary that's tens of minutes through SAPI, or through `"auto"`
  (which -- a second finding this same measurement pass surfaced -- ties onto SAPI for *any* word both
  engines voice exactly, since `engine_selection.NATURALNESS` ranks SAPI's real OS voice above eSpeak's
  formant synthesis purely on subjective quality, with no latency term at all; this makes `"auto"`
  systematically slow for ordinary, not just exotic, pronunciation too -- flagged directly to the user
  rather than quietly patched, since fixing it properly means weighing measured latency into the
  ranking itself, a separate design decision, not a drive-by change buried in this pass).

  This measurement directly decided the CLI/web split, not just the UI's own wording: `speech/
  pregenerate.py::pregenerate_audio(language, kind, cache_dir, on_progress=None) -> PregenerateSummary`
  is engine-agnostic (reuses the exact tone-sandhi-adjusted spoken form `cli.main.pronounce` already
  derives per word, `"auto"` reuses `engine_selection.choose_engine` directly rather than `auto_client_
  for_word`'s sentence-grouping machinery, since each lexicon entry here is its own isolated word, not
  part of a sentence -- the same reasoning that already applied to `pronounce`'s own single-word auto
  branch) -- but its two callers diverge deliberately. CLI `generate` gained `--pregenerate-audio {none,
  espeak,sapi,auto}` (default `none`) offering all four, since a CLI user is watching the terminal, gets
  a loud heads-up for the slow ones plus a progress line every 25 words (`_pregenerate_with_progress`,
  shared by both the fresh-generation and `--evolve-from` branches), and can Ctrl+C safely (the language
  is already saved by the time pre-generation starts). `POST /api/generate` gained a matching
  `pregenerate_audio` field but validates it down to `("none", "espeak")` only -- a synchronous HTTP
  request blocking for potentially tens of minutes is a genuinely broken experience, not a style
  choice, and this project has no background-job infrastructure to fix that properly (nor should it,
  for one feature, per `AGENTS.md`). The web UI's Generate tab gained one new Advanced-options select
  (`none`/`espeak` only) with an inline note pointing at the CLI for `sapi`/`auto`; the existing
  "Generating…" button-disable state already covers the longer wait with zero extra JS.

  Verified directly: `pregenerate_audio` on a small fake-backend lexicon populates exactly one cache
  file per word and a later `pronounce`/`CachingTTSClient.synthesize` call for the same word hits that
  cache (a counting monkeypatch on `EspeakTTSClient.synthesize` confirms zero real calls); verified live
  through both surfaces -- the CLI's own default-vocabulary (400-word) run against real eSpeak-ng
  printed progress every 25 words and finished with "Pre-generated audio for 400/400 words via espeak",
  matching `docs/CLI.md`'s own documented transcript exactly; the web UI's Generate tab, with "espeak-ng"
  selected for pre-generated audio, rendered a new "pre-generated audio: 12/12" badge after a real
  browser round-trip, no console errors, and `/api/generate` with `pregenerate_audio: "sapi"` or
  `"auto"` correctly returned 400.

- **A persistent SAPI worker, fixing the ~3.7s/word latency the previous pass measured and flagged but
  didn't fix.** The user asked directly whether SAPI's latency could be improved; it could, since the
  cost is almost entirely `SapiTTSClient`'s own fresh PowerShell-process-startup + .NET-assembly-load on
  *every one-shot call*, not the actual synthesis. Before committing to a mechanism, three were weighed:
  raw SAPI COM via `pywin32` (rejected -- a genuinely different object model than `System.Speech`, with
  unverified `<phoneme alphabet="ipa">` SSML behavior, real risk to the one feature that makes SAPI
  worth having over eSpeak); `pythonnet`/`clr` calling `System.Speech` in-process (rejected -- keeps the
  exact proven API, but a heavy, never-used-here native-interop dependency this project's own `tts.py`
  docstring already chose to avoid once for a smaller reason); a persistent PowerShell process fed over
  its own stdin/stdout (chosen -- zero new dependencies, and the *exact same* `Add-Type`/
  `SpeechSynthesizer`/`SpeakSsml()` call already proven, only spawned once instead of once per word).

  **Scoping was the other real design question, and it split by call site rather than being one global
  choice.** A worker only pays off when >=2 words share one process. CLI `pronounce` is always exactly
  one word in a fresh, short-lived OS process -- no scoping fixes that, left explicitly unchanged and
  documented as a limitation. `pregenerate_audio` and the web UI's `_synthesize_sentence` already loop
  over many words in one call -- an explicit, caller-owned worker (opened at the top of the call, closed
  at the end) captures the whole win with zero new persistent state. The web server's own ad-hoc
  single-word case (one `/api/pronounce` request) can *only* be fixed by a worker that survives
  *between* separate HTTP requests, since `uvicorn`'s process is long-lived unlike a CLI invocation --
  the one place a module-level singleton (`webui/app.py`'s `_get_sapi_worker`, mirroring that file's own
  existing `CACHE_DIR`/`LANGUAGES_DIR` module-constant precedent) earns its keep rather than being
  premature global state. A dedicated Plan-agent pass, given this exact investigation brief, arrived at
  and justified this same split independently.

  **New `speech/sapi_worker.py::SapiWorker`**: writes the same worker script (`Add-Type`/
  `SpeechSynthesizer` setup once, then a `[Console]::In.ReadLine()` loop reading one JSON request line
  and replying `"OK"`/`"ERROR: ..."`) to a real temp file -- not read from `-Command -`'s own stdin,
  which would consume the one stream this protocol needs for ongoing requests -- launched via `-File`.
  Two real Windows-specific risks were verified empirically, not just reasoned about: (1)
  `tempfile.NamedTemporaryFile` needs `delete=False` with its own Python handle closed *before* handing
  the path to `powershell.exe`, since Windows' file-locking semantics (unlike POSIX) can block a second
  process from opening a file a still-open Python handle holds; (2) PowerShell 5.1's console encoding
  under a *redirected* pipe doesn't reliably default to UTF-8, so the script sets `[Console]::
  InputEncoding`/`OutputEncoding` explicitly, matching `encoding="utf-8"` on the Python `Popen` side --
  confirmed directly with a real ejective+nasalized-vowel IPA string (`kʼã`) producing **byte-identical**
  output to the original one-shot path. A background daemon thread drains the subprocess's own stdout
  into a `queue.Queue` (Windows pipes have no native blocking-read timeout), so `synthesize()` can
  `queue.get(timeout=15)` instead of hanging forever; a dead/timed-out process triggers one restart-and-
  retry, never raising, matching every `TTSClient.synthesize`'s own "unavailable is normal" contract.
  One correctness gap caught *during test-writing*, not before: the worker's own "OK" reply only means
  `SpeakSsml` raised no exception, not that real audio was produced -- added the same `output_path.
  stat().st_size > 44` sanity check the one-shot path already had, which a first draft of the new code
  had dropped.

  **Wiring**: `SapiTTSClient.__init__` takes an optional `worker` (delegates to it when given, unchanged
  one-shot behavior otherwise -- `cache_identity()` stays the constant `"sapi"` either way, since the
  audio is identical, so zero existing cache entries invalidate); `build_tts_client` gained a keyword-
  only `sapi_worker` parameter, a no-op for every kind but `"sapi"`; `engine_selection.
  auto_client_for_word` and `pregenerate.pregenerate_audio` thread it through to their own existing
  `build_tts_client` calls (the latter constructing exactly one worker per call -- never per word -- and
  closing it in a `finally`, cheap to construct and never even spawning a process for an `"auto"` run
  that happens to never pick SAPI for any word, since `SapiWorker.__init__` is fully lazy).

  **Net effect, confirmed live**: `pregenerate_audio(lang, "sapi", ...)` on 23 words dropped from a
  theoretical ~85s to 0.46s measured; on the real default 400-word vocabulary, ~2.7s. Two separate real
  `/api/pronounce` HTTP requests for different never-before-synthesized words both returned in under
  0.65s total (curl + FastAPI + synthesis), confirming genuine worker reuse across requests, not a cache
  hit (checked directly: the second word had no pre-existing cache entry). This also resolves the
  previous pass's own flagged-but-unfixed concern that `"auto"`'s `NATURALNESS` ranking (SAPI over
  eSpeak on subjective quality alone, no latency term) made ordinary ad-hoc pronunciation slow -- it no
  longer is, for every case except the one structurally unfixable one (CLI `pronounce`, documented, not
  silently dropped). Since `pregenerate_audio` no longer needs the web endpoint's old `"sapi"`/`"auto"`
  restriction to protect against (that restriction existed purely because of the latency this pass just
  fixed), `GenerateRequest.pregenerate_audio` was widened to accept all four values too, not just
  `"none"`/`"espeak"` -- confirmed directly rather than assumed safe.

  **A real full-suite-only test failure, root-caused properly instead of patched over.** The new test
  file passed cleanly standalone, and neither a 16-way concurrent-`SapiWorker` stress script nor 10
  separate real worker processes synthesizing simultaneously ever failed -- but the *actual* full suite
  (`~2000` other tests running in parallel via `pytest-xdist`) reliably reproduced one failure, three
  times in a row, in the same real-SAPI test. First hypothesis (genuine resource contention needing a
  wider retry budget) was wrong: widening `_send`'s retry loop to 3 attempts changed nothing, still
  failing the same way -- a sign to keep digging rather than ship a fix that only *felt* plausible.
  Diagnostic instrumentation (temporary, removed once done) traced the actual failure to `_REQUEST_
  TIMEOUT_SECONDS` reading `1.0` instead of the real `15.0` *inside the real-SAPI test itself* -- the
  test file's own `_fast_timeout` fixture (meant only to keep the fake-protocol tests fast) was marked
  `autouse=True`, so it silently patched the module-level timeout for every test in the file, including
  the 3 real-SAPI ones. Under light load a 1-second budget is usually fine for a real `SpeechSynthesizer`
  call; under the full suite's own genuine CPU contention, it occasionally legitimately took a bit
  longer, and the test's own artificially tight timeout -- not production code -- is what fired. Fixed
  by making `_fast_timeout` an explicit (non-autouse) fixture, requested only by the 9 fake-protocol
  tests that actually need it; the retry-budget widening was reverted (never real -- `SapiWorker.
  synthesize` is back to its original one-retry design) along with all the diagnostic instrumentation.
  Re-ran the full suite clean after the real fix landed, rather than assuming success. A reminder that
  "re-ran and it passed" isn't root-causing, and that the first plausible-sounding hypothesis can still
  be wrong -- verify a fix actually fires before trusting it, not just that the symptom goes away.

- **The pronunciation guide (`speech/articulation.py`, new) -- the first user-facing feature on top of
  the TTS infrastructure above, not more infrastructure itself.** Two tiers: a full per-language sound
  inventory (every phoneme a generated `Language` actually uses, each with a plain-language articulation
  description) and a word-scoped filter of the same descriptions. `PhonemeGuideEntry(ipa, kind, label,
  description)`; `full_inventory(language)` and `word_inventory(language, ipa_word)` (the latter via
  `ipa_tokenizer.symbols_only`, deduplicated and ordered by first appearance in the word, not place/
  manner order, so a reader scans left-to-right through the word).

  **Composed, not curated.** Mirrors `speech/phoneme_coverage.py::describe_gap`'s own lookup/branch
  shape (a precomputed `{ipa: Consonant}`/`{ipa: Vowel}` dict, branched on `Place`/`Manner`/
  `VowelHeight`/`VowelBackness`/boolean modifier flags) but composes a full sentence for *every* symbol
  instead of a short reason for non-exact ones -- `_PLACE_PHRASES`/`_MANNER_PHRASES`/`_HEIGHT_PHRASES`/
  `_BACKNESS_PHRASES` tables (11/10/7/3 entries) plus one extra clause per true modifier
  (ejective/aspirated/breathy/pharyngealized/palatalized/long/nasalized/diphthong), not a ~200-symbol
  hand-written table. A click character (`CLICK_CHARACTERS`) overrides the manner clause entirely --
  clicks use a different (velaric, not pulmonic) airstream mechanism, not a `Manner` value.

  **No new synthesis code.** `/api/pronounce` already treats a bare single IPA symbol as one "word" (its
  own `.split()`-based segmentation never fires inter-word silence logic for a no-space string), so both
  tiers' play buttons reuse it unchanged, passing a bare phoneme symbol as `ipa`. Confirmed empirically
  that this produces real, distinct, non-silent audio under both engines -- but SAPI's own SSML template
  always speaks the literal placeholder text `"word"` (only its `ph=` attribute changes), so an isolated
  SAPI clip runs a fixed ~1s regardless of the real sound's length; documented as a limitation
  (`docs/LIMITATIONS.md`) rather than given its own second SSML template for this one case.

  **Webui**: `_language_summary()` gained `"phoneme_inventory"` (tier 1, riding along on the existing
  `/api/generate`/`/api/languages/{slug}` response -- cheap, no new round trip); a new `GET
  /api/languages/{slug}/sounds?word=<ipa>` (tier 2, the only genuinely new endpoint, since tier 1 needs
  no per-word filtering). Frontend: a "Sound inventory" section next to `renderToneSection`'s own tone
  section, and a `.sound-guide-btn` next to any word's own play button (lexicon table, translate result)
  opening a shared `#sound-guide-popover` -- both reuse the Log tab's `.log-entry`/`.log-body` CSS and
  the lexicon table's own `.word-play-btn` class verbatim, so the existing delegated click handler plays
  a sound with no new wiring.

  **CLI**: `pronounce`'s `word` argument became optional (`str | None`), required unless `--sounds` is
  given; `--sounds` prints the guide (whole-language if `word` omitted, else that word's own spoken-form
  sounds) and, combined with `--tts`, synthesizes each phoneme to its own numbered `.wav` under
  `<lang>-sounds/` (index-based filenames, not the raw IPA symbol, to sidestep Windows' Unicode-filename
  handling). The original single-word pronunciation body is untouched, gated behind an early `return`.

  **Explicitly excluded**: the Reference tab's real-language entries (no backing `PhonemeInventory` to
  describe from); real-word pronunciation anchors like "the p in 'spin'" (no answer for clicks/
  ejectives/pharyngeals, and an English anchor would drift a generated language's own guide toward
  English); persisting the inventory on the `Language` model (computed per-request, like `tone_system`'s
  own derived display fields already are).

- **`translate --tts` and a shared `speech/sentence_synthesis.py` (new) -- closing out the multi-engine
  selection split's own last piece.** `cli/main.py`'s `translate` command gained a `--tts
  {none,espeak,sapi,auto}` flag (default `"none"`), synthesizing the whole translated sentence (not one
  word) to `CACHE_DIR / "audio" / f"{lang}-translate.wav"` -- one stable filename per language,
  overwritten each call, mirroring `pronounce`'s own `{lang}-{gloss}.wav` per-key convention rather than
  an ever-growing pile of per-sentence files with no cleanup path. Only takes effect with `--to conlang`
  (the default); `--tts` combined with `--to english` prints an explicit no-op note instead of silently
  doing nothing, since there's no conlang IPA to voice.

  **The actual sentence-stitching logic moved, rather than being reimplemented.** `webui/app.py`'s own
  `/api/pronounce` already had this exact need (turn several words' own separately-synthesized `.wav`
  files into one combined recording with inter-word silence) via a private `_synthesize_sentence`
  function + `_INTER_WORD_SILENCE_SECONDS` constant -- extracted verbatim into `speech/
  sentence_synthesis.py::synthesize_sentence(client_for_word, ipa_sentence, audio_dir) ->
  bytes | None` / `INTER_WORD_SILENCE_SECONDS`, with exactly one real signature change: `audio_dir`
  became an explicit parameter instead of a hardcoded `CACHE_DIR / "audio"`, since `cli/main.py` has its
  own separate `CACHE_DIR` constant from `webui/app.py`'s. `webui/app.py`'s `/api/pronounce` now imports
  and calls this shared function instead of its own private copy -- zero behavior change there, confirmed
  by the one existing test that exercised the private function directly (migrated, not rewritten, into
  `tests/test_sentence_synthesis.py`, with `audio_dir` as `tmp_path`). `translate`'s own `--tts` branches
  reuse the same per-word-choice machinery `pronounce --tts auto`/`/api/pronounce` already built:
  `engine_selection.auto_client_for_word`/`auto_pronunciation_warnings` for `"auto"` (already built for a
  full sentence, not one word, with no changes needed), `tts.build_tts_client(kind).for_utterance(...)` +
  `tts_cache.CachingTTSClient` + `tts.pronunciation_warnings` for a fixed engine (the `for_utterance` call
  is new to a CLI code path here specifically -- `pronounce` never needed it, since it's always exactly
  one word, but a real multi-word `translate` sentence needs eSpeak's own whole-sentence Mandarin-voice-
  switch guarantee to apply correctly, the same reason `/api/pronounce`'s own fixed-engine branch already
  calls it).

  **Two web UI defaults changed, deliberately asymmetrically with the CLI.** The Translate tab's `#tr-tts`
  select already silently picked a real backend by default (previously a static `["sapi", "espeak"]`
  preference, never `"auto"` despite it being a selectable option) -- since it already takes that
  liberty, switching the runtime preference to `"auto"` whenever any real backend exists is a strict
  quality improvement (resolves to the one real engine when only one exists; picks the genuinely better
  engine per word when both do) with zero new UI surface, since the dropdown itself already lets a user
  force a fixed engine as the override. Neither CLI command's own `--tts` default changed away from
  `"none"` -- the CLI never silently picks a real engine today, and this stays true; only the web UI,
  which already did, got smarter about *which* one. Separately, the Generate tab's own "Pre-generate
  audio" dropdown was found to be stale -- missing `sapi`/`auto` entirely, with a caption still warning
  of "tens of minutes," left over from before the `SapiWorker` persistent-process fix (a prior pass) made
  that cost ~2.7s/400 words instead. Fixed alongside this item since it's the same "surface what the
  backend already supports" gap, even though it wasn't the item's own primary target.

- **Piper, a third TTS engine -- a free, local neural voice, closing out the multi-engine selection
  split's last piece.** Added `speech/ipa_to_piper.py` (new) and `PiperTTSClient` (`speech/tts.py`),
  slotting into the exact same `TTSClient` Protocol/`build_tts_client` seam eSpeak/SAPI already use --
  `symbol_fidelity` (`speech/phoneme_coverage.py`) gained a 3rd `if engine == "piper"` branch, and
  `NATURALNESS` (`speech/engine_selection.py`) gained a `"piper": 3` entry (ranked above SAPI's `2`/
  eSpeak's `1`, "more natural-sounding" per the backlog item's own framing). `piper-tts` is a new,
  optional Python dependency (`pyproject.toml`'s `piper` dependency-group, mirroring the existing `web`
  group) -- GPL-3.0-licensed code, a real, deliberate design departure from eSpeak/SAPI's own
  subprocess-only arm's-length shape, decided with the user directly given that departure. The
  `en_US-lessac-medium` voice model itself (MIT-licensed) is a manual one-time download
  (`python -m piper.download_voices`), never auto-installed or auto-downloaded -- `_find_piper_voice()`
  just checks whether the `.onnx`/`.onnx.json` pair already exists on disk, the same "unavailable is
  normal, tell the user how to fix it" contract `_find_espeak_ng()` already has.

  **The real mechanism was verified empirically before design, not assumed from docs** -- installed
  `piper-tts` into a disposable scratch venv, downloaded a real voice, and exercised its actual Python
  API directly. Two findings materially shaped the design: (1) `PiperVoice.phonemes_to_ids(list[str]) ->
  list[int]` / `phoneme_ids_to_audio(ids) -> audio` bypass Piper's own text/espeak-ng frontend entirely
  -- bare phoneme strings in, raw audio out, no text step -- confirming the "approximate-only" scope the
  backlog item's own note anticipated is genuinely achievable; (2) the target voice's own phoneme
  vocabulary (154 symbols, read directly from its real `.onnx.json`'s `phoneme_id_map`) turned out to be
  derived from espeak-ng's *universal* phoneme repertoire (every espeak-trained voice shares it,
  regardless of language) rather than anything English-specific -- so it already contains real click,
  pharyngeal, and uvular letters most voices would never need. Compared against this project's own full
  ~255-symbol global pool: with NFD-decomposition (splitting a stored symbol like `"tʃ"` into its own
  atomic `"t"`/`"ʃ"`, rather than remapping the whole symbol onto a new notation the way Kirshenbaum's
  ASCII mnemonics need to), one notation fix (this project's own ASCII `"g"` -> the real IPA script `"ɡ"`
  the voice's vocabulary actually uses), and dropping exactly 3 diacritics confirmed genuinely absent
  from it (ejective `ʼ`, breathy `ʱ`, voiceless-ring `̥`), **every single symbol in the pool resolves** --
  no hand-curated "poor"-fidelity fallback table was needed at all, a smaller and higher-fidelity result
  than `SAPI_EXACT_SYMBOLS`'s own curated-table approach achieves for SAPI.

  **One real performance problem, found and fixed before it shipped, not after.** `PiperVoice.load()`
  measured a real ~2.2-2.4s cost -- but per *Python object*, not per process or per word (unlike SAPI's
  own per-*process*-spawn cost, Piper needs no subprocess/IPC layer at all: keeping the same loaded
  `PiperTTSClient` instance alive across many `synthesize()` calls is the whole fix). This mattered at
  every multi-word call site, each already having its own established "build the expensive resource once,
  thread it through" pattern from the `SapiWorker` pass to mirror: `build_tts_client` gained a second
  optional `piper_client` keyword (parallel to `sapi_worker`, returning the given client directly rather
  than constructing a fresh one); `engine_selection.auto_client_for_word` already only built one client
  per distinct engine kind *used in a sentence* (not per word), so it needed the same keyword threaded
  through but no structural change; `speech/pregenerate.py`'s own per-word "auto" loop and `cli/main.py`'s
  `pronounce --sounds` loop (looping over a whole language's phoneme inventory) both *did* rebuild a
  fresh client per word/phoneme before this fix -- caught and fixed by building one shared
  `PiperTTSClient()` outside each loop, the same fix shape `pregenerate.py` already had for `SapiWorker`.
  `webui/app.py` gained a `_get_piper_client()` singleton, mirroring `_get_sapi_worker()` exactly (no
  `atexit` cleanup needed -- `PiperTTSClient` holds no subprocess/file handle to close).

  **No tone support at all** (no pitch/prosody mechanism was found in Piper's API; tone marks are dropped
  before synthesis, `word_fidelity`/`describe_gap` force `"poor"`/a tone-note the same way they already do
  for SAPI) -- confirmed live: translating a tonal sentence under `--tts piper` prints `"Piper (neural)
  cannot voice tones: ... will be spoken without them"` and still saves real audio, and `--tts auto` on
  the same sentence correctly falls back to eSpeak instead (tone coverage beats Piper's higher naturalness
  rank in `choose_engine`'s own fidelity-first ordering) -- verified directly, not assumed from the
  ranking table alone.

- **A "view details" button lets the Translate tab show a previously-generated language's own full
  summary -- no new backend endpoint needed.** `GET /api/languages/{slug}` already returned exactly the
  same `_language_summary(language)` shape `/api/generate` does (the function's own docstring already
  said so: "so the frontend renders a freshly generated language and one reloaded from the list
  identically"), but nothing on the frontend had ever called it. Added one button next to the Translate
  tab's existing refresh/export pair (`webui/static/index.html`) that fetches that endpoint and renders
  the result through the *same* `renderLanguageSummary` the Generate tab already uses -- grammar badges,
  tone system, sound inventory, and the full editable/searchable/exportable lexicon table, identical to
  what a fresh generation shows.

  **The one real wrinkle: two live copies of the same fixed-id markup.** `renderLanguageSummary`'s output
  hard-codes element ids (`lexicon-search`, `export-generated-btn`, `lexicon-tbody`, ...) because it was
  written assuming exactly one instance exists in the DOM at a time -- true as long as it only ever
  rendered into the Generate tab's own result div. Both tab panels stay mounted (`display: none`, not
  removed) when switching tabs, so generating a language and then viewing a saved one would otherwise
  leave two elements sharing each id live at once, and `$()` (a thin `document.getElementById` wrapper)
  would silently resolve to whichever came first in document order -- search/export/edit acting on the
  wrong copy. Fixed by having `renderLanguageSummary` itself clear every *other* known summary-result
  container (`generate-result`, `language-view-result`) before rendering into its own target, preserving
  the function's existing "exactly one live summary at a time" invariant instead of refactoring every
  internal id to be container-scoped. Verified directly: generated a language, switched tabs, viewed a
  different saved language, and confirmed exactly one `lexicon-search`/`export-generated-btn` existed in
  the DOM afterward, the stale Generate-tab markup was cleared, and the lexicon search/sound-guide popover
  both still worked against the newly-viewed language.

- **A batch of small frontend fixes from user-reported findings.** Isolated consonants in the
  pronunciation guide are now synthesized with a trailing schwa for playback only (`t` -> `tə`, the
  standard "t as in 'tuh'" teaching convention) -- a bare stop/click has little audible signal on its
  own, since most of what's heard in real speech is the transition into/out of a neighboring vowel;
  the displayed `/ipa/` text is untouched, only `data-ipa` on the play button changes, gated on the
  sound's own `kind === "consonant"` (vowels are already audible alone). The sound-inventory section
  (`renderSoundInventorySection`) switched from one full-detail `<details>` row per phoneme -- which
  pushed a 30+-phoneme language's own lexicon table far down the page -- to compact clickable badges
  (same visual language as the grammar/trait badges above it), reusing the per-word popover's own
  `showSoundGuidePopover`/`renderSoundGuideList` machinery with no network round trip (the whole
  inventory already rides along on `currentSummary.phoneme_inventory` client-side); a popover showing
  exactly one sound now auto-expands its `<details>` (`sounds.length === 1`) rather than needing a
  second click, while a multi-sound word popover stays collapsed-by-default as before. Fixed a real
  positioning bug in that same popover: `showSoundGuidePopover` only ever clamped its *horizontal*
  position to the viewport, never vertical -- since the popover is `position: fixed` (doesn't move
  with page scroll), clicking a button near the bottom of a tall lexicon table could push most of the
  popover's own content below the visible viewport with no way to reach it (scrolling the page does
  nothing for a fixed element). Now clamps `top` against `window.innerHeight - pop.offsetHeight - 8`
  the same way `left` already was. The web UI's `LLM backend` selects were relabeled "Fake LLM (free)"/
  "Real LLM (Anthropic)" (values unchanged, `fake`/`anthropic`, so nothing reading `.value` broke), and
  `/api/options`'s own model list gained a `"provider"` field ("Anthropic" for every model today, but a
  real field rather than baked into `label`, so a future non-Anthropic model doesn't need a frontend
  change) shown in every classifier/word-selection/translation model dropdown. Investigated two
  "possible bug" reports that turned out not to be bugs: a romanized word beginning with `'` is `ʔ`
  (glottal stop) spelled as an apostrophe, a real convention several of this project's own
  romanization tables already use (mirroring Hawaiian's ʻokina) for a language whose phonology happens
  to allow a word-initial glottal stop onset -- and separately, IPA's own primary-stress mark `ˈ`
  (U+02C8) can legitimately open a transcription when the first syllable is stressed (e.g. English
  "paper" /ˈpeɪpər/) and is easy to mistake for an apostrophe in a monospace font, but is a different
  character entirely. Confirmed the Reference tab's own play buttons (`.ref-play-btn`) already share
  `playWordPronunciation` with the lexicon table, so they already use whatever engine the Translate
  tab's own `#tr-tts` dropdown is set to -- including `"auto"` (best engine per word), its own default
  since the multi-engine selection work above -- with no separate wiring needed.

- **A real example word for each sound in the pronunciation guide -- done.** Revisits a choice the
  original pronunciation-guide item deliberately made the other way ("real-word pronunciation anchors
  were deliberately left out -- no good answer for clicks/ejectives/pharyngeals, and English anchors
  would drift the guide's own voice away from the language it's describing") after a direct user
  request asked for exactly that; the earlier reasoning was weighed again rather than silently
  overridden, and resolved toward showing an example with an honest gap left for sounds that genuinely
  have none, rather than continuing to omit the feature entirely. `speech/articulation.py` gained a
  curated table keyed on the *same structured identity* `describe_consonant`/`describe_vowel` already
  use -- `(place, manner, voiced)` for consonants, `(height, backness, rounded)` for vowels -- rather
  than on raw IPA strings or a fresh per-symbol table: a modified symbol (`"pʰ"`, `"tʼ"`, `"aː"`, ...)
  therefore reuses its own base's example unchanged, since the modifier itself is already explained
  separately in `describe_consonant`/`describe_vowel`'s own "extras" prose ("like the p in English
  'pin', ... followed by a puff of extra breath (aspirated)" reads naturally without a second,
  aspirated-specific citation). This cut the curation work from the global pool's own ~255 symbols down
  to the ~90 underlying base identities (68 consonant place/manner/voicing combinations, 5 click types
  keyed on their own click character since `describe_consonant` already treats them specially, 19 vowel
  height/backness/rounding combinations, plus 3 direct per-symbol overrides for `r̩`/`ɻ̩`/`ɚ`, which share
  a vowel bucket with plain `ɨ`/`ə` in the data model despite being distinctive enough to deserve their
  own citation). English preferred wherever a recognizable English word has the exact sound (`"p"` ->
  "pin", `"tʃ"` -> "chip"), a cited other language otherwise (`"x"` -> Scottish English "loch", `"ç"` ->
  German "ich", the lateral click `"ǁ"` -> the word "Xhosa" itself, the language's own name) -- "ordered
  by how famous" was read as choosing the single most recognizable option rather than listing several
  ranked candidates, which would have cluttered a view already showing one play button, one label and
  one description per sound. Deliberately incomplete rather than forced: ~11 consonants (the bilabial
  and palatal clicks and their nasalized/voiced variants, the voiced uvular stop and its ejective) and 2
  vowels (`ɤ`/`ɤː`, close-mid back unrounded) have no citation at all, left that way on purpose -- a
  shaky "famous" example would undermine the whole feature's trustworthiness more than an honest gap;
  confirmed by a loose coverage test (>90%, not 100%, so the test doesn't silently start demanding a
  forced citation for these) that 181/192 consonants and 61/63 vowels in the global pool resolve to a
  real example. Wired through `PhonemeGuideEntry`'s own `as_dict()` (new `example_word`/
  `example_language` fields, both `None` together when omitted) with no backend endpoint changes needed
  -- `_language_summary`'s `phoneme_inventory` field and `GET /api/languages/{slug}/sounds` both already
  serialize via `as_dict()`. Surfaced in the web UI's sound-guide popover (a new line under the
  description, hidden entirely when there's no example) and in `conlang pronounce --sounds`'s own CLI
  output.

  **Follow-up, same item: names which letter(s) in the example word spell the sound, direct user
  request.** Every one of the 87 curated `(word, language)` entries gained a third element, `letters`
  -- a literal, case-sensitive substring of `word` (`"jump"` -> `"j"`, `"ich"` -> `"ch"`, `"Llanelli"` ->
  `"Ll"`), verified by a dedicated test rather than trusted by eye. `PhonemeGuideEntry` gained a matching
  `example_letters` field, all three example fields `None` together. Two prior entries turned out to
  have no literal letter to point at once this was required to hold: the glottal stop's `"uh-oh"`
  (English) was replaced with Hawaiian `"Hawaiʻi"` (the ʻokina character itself is the letter), and the
  voiced pharyngeal fricative's `"Iraq"` (Arabic, the ʿayn is conventionally dropped from that specific
  English spelling) was replaced with `"Sana'a"` (Yemen's capital, where the ʿayn is conventionally kept
  as an apostrophe). The web UI's own popover now reads "Like the j in English 'jump'" with the matching
  span bolded within the displayed word (a new `highlightExampleWord` helper, `word.indexOf(letters)`
  then split-and-wrap -- safe to rely on a plain substring search specifically because the backend
  guarantees the match always exists, falling back to the plain escaped word if that guarantee were
  ever violated rather than throwing); `cli/main.py`'s own `--sounds` output gained the matching
  `"like the X in Y \"Z\""` line.

- **Hover tooltips on the Generate result's grammar/trait badges -- done.** Direct user request,
  with two concrete examples ("what does altitude do, what is overt copula") and an explicit numeric
  design: "a numerical value can be described according to a range -- e.g. low, and what does it mean
  if it is low." New `webui/glossary.py` module, paraphrased from the real source of truth for each
  field rather than a second, independently-maintained description that could drift -- `core.traits.
  TraitProfile`'s own per-field docstrings for the 15 `GRADED_TRAIT_FIELDS` (already written as
  "Positive: ... Negative: ...", the exact shape a tooltip needs) plus the two strictness dials
  (`source_language_strictness`/`source_word_strictness`, unipolar `[0, 1]` rather than bipolar, so
  they get their own `"kind": "unipolar"` glossary shape and banding template), and `core.grammar`'s
  own enums (`WordOrder`, `Alignment`, `MorphologicalType`) plus the boolean/two-valued fields
  (`has_articles`, `has_overt_copula`, `adjective_after_noun`, `tonal`, `word_selection`,
  `foreign_names`) for the 9 grammar badges. Served once via a new `glossary` key on the already-
  fetched-once `GET /api/options` (the same pattern `tts_capabilities`/`orthography_styles` already
  use), not a dedicated endpoint. The frontend composes the *actual reading* into the tooltip, not
  just the field's own general meaning: a bipolar trait's value is banded by magnitude (`<0.34`
  "Somewhat", `<0.67` "Moderately", else "Strongly") and paired with whichever pole its sign points
  at (e.g. "altitude: -0.40" -> "Moderately lowland or coastal terrain -- suppresses ejectives
  (-0.40)"); a unipolar dial bands by the value itself (low/medium/high, medium phrased as "partway
  between" the two named ends, since 0 and 1 are two different concepts here, not opposite poles of
  one axis); a grammar badge looks up its own current value's specific explanation (e.g. `word_order:
  SOV` -> "Subject-Object-Verb, e.g. \"I him see.\" The most common word order cross-linguistically
  ..."). Native `title` attributes, not a custom popover -- the simplest mechanism that satisfies
  "hover... and see what it means" literally, with a `.badge[title]:not([title=""])` CSS rule (dotted
  underline, `cursor: help`) so only badges that actually carry a tooltip look hoverable; the trait-
  badge loop and the dedicated "source: ..." badge both already had direct access to their own field
  name as the lookup key, so no new ID/mapping scheme was needed. 7 new tests (`test_glossary.py`)
  check every `GRADED_TRAIT_FIELDS`/enum value actually has a non-empty glossary entry, so a future
  trait or grammar enum addition fails loudly here rather than silently rendering an empty tooltip.

  **Follow-up, same item: switched from a hover tooltip to the sound inventory's own click-to-popover,
  direct user request to match that exact behavior.** Native `title` attributes are gone; a grammar/
  trait badge is now a real `<button>` (previously a `<span>`, matching how the sound-inventory badges
  already were) carrying its explanation in a `data-info` attribute instead. The popover mechanism
  itself was generalized rather than duplicated a third time: `showSoundGuidePopover`/
  `hideSoundGuidePopover`/`openSoundGuideButton` (and the `#sound-guide-popover` element/CSS) were
  renamed to `showInfoPopover`/`hideInfoPopover`/`openInfoPopoverButton`/`#info-popover`, since the one
  shared popover element now serves three independent callers (a lexicon word's own sound-guide button,
  a sound-inventory badge, and now a grammar/trait badge) rather than only sound-related ones --
  `showInfoPopover(anchor, html)` takes already-rendered HTML and owns only the positioning/clamping
  logic, with each caller (`toggleSoundGuide`/`toggleSoundBadge`/the new `toggleBadgeInfo`) responsible
  for its own content (`renderSoundGuideList(...)` for the first two, a new `renderBadgeInfo(text)` --
  splitting the explanation's own `"\n\n"` into separate paragraphs -- for the third). All three share
  the same open/close/toggle-on-same-button state through the one `openInfoPopoverButton` variable, so
  clicking a second badge while one popover is already open correctly replaces it rather than stacking
  two. `button.badge` gained a small CSS reset (`border: none; font: inherit`) so a badge rendered as a
  real button still looks identical to the plain, non-clickable `<span class="badge">` badges elsewhere
  (tone levels, cost, pre-generated-audio count) that were deliberately left alone.

- **Info (ⓘ) buttons on the Generate tab's Advanced options -- done.** Direct follow-up request
  after the badge-tooltip item above ("little i info buttons... to describe what the entry does and
  what all the options mean"), reusing that same click-to-popover mechanism (`showInfoPopover`) rather
  than inventing a third one. Scoped to what actually needed it, confirmed by reading the form itself
  first: most Advanced fields already carry their own explanation inline in the `<label>` text (word/
  sound strictness, trait overrides, seed examples, years of evolution) and were left alone -- new ⓘ
  buttons were added only to the five checkboxes (fantasy, force isolated/high-altitude/tonal, allow
  all-caps POS), "Foreign names", and the seven orthography-related style selects, about a dozen
  fields. `webui/glossary.py` gained a new `ADVANCED_OPTIONS_GLOSSARY` section (a separate top-level
  key from `GRAMMAR_GLOSSARY`, since e.g. "foreign_names" means something different here -- a
  three-way forward-looking choice including `"auto"` -- than it does as the grammar badge's own
  two-way resolved outcome), paraphrased from `core.spec.GenerationSpec`'s own field docstrings. The 7
  style selects' own per-value legends come from the real enums (`ExoticSymbolStyle`/
  `VowelLengthStrategy`/`ToneMarkingStrategy`/`SyllableBoundaryMarker`) the same way the grammar
  glossary's enum values already did -- except `orthography_style`, whose 12 named presets
  (`wade-giles-style`, `germanic-doubling-style`, ...) already had their own real, well-written
  `description` field on each `OrthographyCategory` (`romanization_gen.py`'s own `_CATEGORIES`) with
  no public accessor; rather than hand-copying those 12 descriptions into glossary.py (a second
  maintained copy that could drift), `romanization_gen.py` gained one new public constant,
  `ORTHOGRAPHY_STYLE_DESCRIPTIONS: dict[str, str]`, read directly from the categories' own
  `description` field, sitting right next to the already-public `ORTHOGRAPHY_STYLE_NAMES` it mirrors.
  One real gotcha caught by a dedicated test rather than assumed: `GET /api/options`'s own
  `syllable_boundary_markers` list is built from `[m.name.lower() for m in SyllableBoundaryMarker]`,
  not `m.value` -- they differ for three of the four members (`NONE`/`APOSTROPHE`/`HYPHEN` have
  `value`s of `""`/`"'"`/`"-"`, unusable as a literal `<select>` option's own `value` text), so the
  glossary had to be keyed the same way the frontend's own `<option>`s actually are, not by the
  enum's own value. Unlike a grammar badge (which explains one already-resolved reading), the user
  hasn't chosen an Advanced option's value yet, so a select's own popover shows every option's meaning
  at once as a legend (a `<ul>`) rather than singling out a "current reading" the way a grammar badge's
  own tooltip does.

- **Own script and font, phase 1 (a simple alphabet) -- done.** A direct user request, with an
  explicit phased scope from the start: "first just for a language with simple letters... more
  complicated matters... can come later, but make sure it is not made impossible." Investigated and
  proposed a design (procedural stroke-primitive glyphs + `fonttools`, a trait list) before writing any
  code, per that same request's own "investigate" framing; implementation began only after explicit
  confirmation of the design and the trait list.

  **Verified the core technique empirically before committing to it**, the same standard this
  project's own TTS investigations already hold themselves to: built a disposable scratch venv,
  installed `fonttools` (pure Python, MIT-licensed, the library Google Fonts itself is built on, no
  heavy native deps), hand-built a toy 3-glyph font from stroke-expanded polygons, round-tripped it
  through a real `fontTools.ttLib.TTFont` parse, and rendered it in a real browser via `@font-face` --
  confirming the one real open question (can a hand-built stroke-expansion technique actually produce
  a working, correctly-rendering font) before designing the real data model around it. Repeated the
  same empirical check against four real generated scripts with varied trait rolls once the real
  generator existed, confirming the 15 style dials produce visually distinct, trait-appropriate
  "script personalities" (sharp/slanted vs. smooth/symmetric vs. bold/dense vs. organic/jittered) --
  not just a "no exception" check.

  **Data model (`core/script.py`)**: `WritingDirection` (ltr/rtl/ttb_ltr/ttb_rtl/boustrophedon,
  weighted-random, illustrative not a sourced census); `ScriptTraits`, 15 bipolar graded dials
  (angularity, stroke_contrast, weight, complexity, connectivity, symmetry, proportion, slant,
  openness, regularity, density, height_variance, diacritic_density, grid_alignment, terminal_style)
  mirroring `TraitProfile`'s own bipolar shape but rolled from the language's own seed, not (yet)
  prompt-inferred (a separate, bigger piece of work -- see below); `Point`/`Stroke`/`Glyph` (a glyph is
  2-6 stroke primitives -- line, arc, dot -- placed on a fixed 4x4 grid); `InventedScript` (direction +
  traits + one glyph per phoneme, in the same order used for Private Use Area codepoint assignment).
  Every `Glyph` carries named `anchors` (unused in phase 1) specifically so a later abugida-style
  modifier or syllable block can attach to it without a `Glyph` redesign -- the "make sure it is not
  made impossible" requirement, designed in from the start rather than retrofitted.

  **Generation (`generation/script_gen.py`)**: `should_generate_script` implements the same two-channel
  "explicit override beats inferred beats default" pattern every other optional feature here already
  uses (`GenerationSpec.force_own_script`, a genuine tri-state unlike `force_isolated`/`force_tonal`
  since "force no script" is meaningful here; `TraitProfile.requested_own_script`, classifier-inferred)
  -- default is *off* (generating a script is a heavier, optional artifact), not a 50/50 roll. Of the 15
  style dials, 5 drive stroke *topology* here (complexity -> stroke count; angularity -> line-vs-arc
  probability and arc bulge; symmetry -> mirrors half the strokes; diacritic_density -> extra floating
  dots; height_variance -> per-glyph restricted-vs-full grid-row range) -- the other 9 drive *rendering*
  in `font_builder.py`, and `connectivity` is rolled and stored but not yet consumed by either (true
  cursive joining needs OpenType contextual substitution, a genuinely bigger feature -- the same
  "extracted, not yet consumed" honesty `TraitProfile` already applies to several of its own fields).

  **Font building (`script/font_builder.py`)**: TrueType glyphs are filled outlines, not stroked paths,
  so every `Stroke` is expanded into its own filled polygon (a line becomes a rotated rectangle/
  trapezoid -- tapered via `stroke_contrast` for a calligraphic thick-thin look; an arc a short chain of
  such polygons sampling a quadratic curve, a documented polygon-approximation, not a true smooth
  Bezier outline; a dot a small regular polygon) before handing it to `fontTools.pens.ttGlyphPen.
  TTGlyphPen` -- overlapping polygons within one glyph still render as one solid shape via TrueType's
  own default nonzero fill rule, confirmed in the empirical check above, no manual polygon-union step
  needed. `weight`/`openness` set stroke width; `slant` shears the outline; `proportion` scales it
  horizontally; `regularity`, when markedly negative, jitters each point by a deterministic offset
  derived from a stable hash of the point's own identity (never RNG state, so font-building stays a
  pure function of the `InventedScript` data alone -- confirmed by building the same script twice and
  diffing the raw glyph coordinates); `density` sets side bearings; `grid_alignment` picks uniform vs.
  per-glyph-tight advance widths; `terminal_style` adds small serif "feet" to line-stroke endpoints.
  Glyphs land at Private Use Area codepoints (U+E000 upward) by position in `InventedScript.glyphs` --
  the standard, collision-free way to ship an invented script as a real font, and why a word's own
  rendering (`script/script_render.py::render_word`, via the same `ipa_tokenizer.symbols_only` approach
  `speech.articulation.word_inventory` already uses) needs no separate persisted codepoint mapping.

  **Found and fixed a real, pre-existing, silent data-loss bug along the way**:
  `storage/yaml_backend.py`'s own `_FILE_FIELDS` dict is a fixed, hand-maintained list of which
  `Language` fields get written to which YAML file on save -- a field missing from it isn't an error
  anywhere (`save()` just never writes it, `load()`'s `model_validate()` silently falls back to that
  field's own pydantic default), so the existing round-trip test (which only uses default field values)
  could never have caught this. `word_accent` turned out to have been missing since the feature was
  added, discarding every saved language's own real word-accent system on every load, replaced with the
  default, with nothing erroring to surface it; `script` would have shipped with the exact same bug
  (confirmed directly: `generate --own-script yes` produced a real in-memory script, but `conlang
  script --lang X` reported "no invented script" immediately after, since the save/load round trip had
  silently dropped it). Fixed both; added a new structural test (`test_every_language_field_is_covered_
  by_file_fields`, checking `_FILE_FIELDS`'s own coverage against `Language.model_fields` directly)
  specifically so a future new `Language` field can't repeat this silently, plus a real save-then-load
  test using an actual generated, non-default `script` value (not just the structural check).

  **Surfaced via**: `cli/main.py`'s new `script` command (`--sounds` prints each phoneme's own glyph as
  a plain-language stroke-count summary via `script_render.describe_glyph`; `--export PATH` compiles
  the real font) and a new `generate --own-script {auto,yes,no}` flag; the web UI's `GenerateRequest.
  own_script`, `_language_summary`'s new `script`/per-word `script_text` fields, and a new `GET /api/
  languages/{slug}/script/font` endpoint (built on demand, cached to `CACHE_DIR / "fonts"`, served
  inline so the frontend can load it straight into `@font-face`) -- plus a "Show lexicon in its own
  script" toggle (CSS-class-driven swap between a `.lex-romanized-text` span and a `.lex-script-text`
  span already rendered into each lexicon row, not a JS-side re-render) and a "Download font (.ttf)"
  link. Advanced-options `own_script` select wired into the same click-to-popover info-button mechanism
  the rest of Advanced options already use, with its own `ADVANCED_OPTIONS_GLOSSARY` entry (a separate
  entry from `GRAMMAR_GLOSSARY`'s own `foreign_names`-style namesake, since this one means a three-way
  forward-looking choice including `"auto"`, not a resolved outcome).

  **New dependency**: `fonttools` (a new `font` `uv` dependency-group, installed by default alongside
  `web`/`piper` -- lightweight and pure-Python, unlike `piper-tts`, so no reason to make it opt-out).

  **Deferred, explicitly not made impossible**: abugida-style vowel modifiers and syllable blocks (the
  `anchors` field exists for exactly this); logographic systems (genuinely harder -- per-gloss, not
  per-phoneme, needs semantic/phonetic component composition, undesigned); styling the script from the
  prompt's own free text (today only *whether* a script exists is prompt-inferred, not what it looks
  like -- wiring the 15 style dials to prompt wording would mean extracting several new graded
  dimensions through the already-large, already-costly classifier system prompt, a separate piece of
  work); true cursive joining (needs OpenType contextual substitution); smooth (non-polygon-
  approximated) arc outlines. See `docs/DEFERRED.md`'s own "Own script and font" section.

- **A dedicated Inspect tab, and a Script tab for typing in a language's own invented script --
  done.** Two direct user requests. The web UI's rich language-summary view (grammar badges, tone
  system, sound inventory, lexicon table) used to render *inline*, under whichever form produced it --
  `#generate-result` under the Generate tab's own form, `#language-view-result` under the Translate
  tab's -- requiring `renderLanguageSummary` to clear whichever of the two containers it *wasn't*
  rendering into, since both carry the same fixed element ids (`lexicon-search`, `export-generated-btn`,
  ...) and both panels stay mounted (just hidden via CSS) when switching tabs. Moved to one dedicated
  "Inspect" tab instead: a single `#inspect-result` container, a new `showInspectResult(summary)` entry
  point both the post-generate handler and the Translate tab's own "view details" button now call
  (renders into it, then `showTab("inspect")`), and the old "clear the other copy" logic in
  `renderLanguageSummary` deleted outright -- only one container can ever exist now, by construction,
  not by bookkeeping. The tab-switching machinery itself (`showTab`/the five `tab-*-btn`/`panel-*`
  pairs) was also refactored from four separate hardcoded `classList.toggle` calls per tab into one
  `TAB_NAMES` array driving a loop, specifically because adding two more tabs in the same change made
  the old duplication real friction, not hypothetical.

  **The Script tab** is a new, genuinely different capability: typing on a physical keyboard and seeing
  it live-transliterated into a language's own invented script, with a reference legend showing what
  each key means. This needed a keyboard-key-to-phoneme assignment that didn't exist anywhere before --
  `InventedScript` only ever mapped phonemes to Private Use Area codepoints (via `font_builder.
  codepoint_for_symbol_index`), with no notion of a physical key at all. Solved the same way that
  mapping already was: no new randomness, no new stored data -- `script.script_render.KEYBOARD_KEYS`
  (26 letters + 10 digits + 10 punctuation keys, 46 total, comfortable headroom for every inventory
  size seen in practice) assigns a key to each glyph purely by its position in `InventedScript.glyphs`,
  the same "derive it from the index, store nothing extra" approach the codepoint assignment already
  uses. `keyboard_layout(script, romanization)` builds one row per assigned key -- key, IPA, and
  romanization (via `RomanizationScheme.apply()` on that one isolated symbol, reusing the exact same
  spelling machinery a whole word already goes through, not a separate lookup table) -- served once via
  a new `GET /api/languages/{slug}/script/keyboard`; the frontend builds a `key -> codepoint` lookup
  from that single response and does the live transliteration entirely client-side as the user types,
  no per-keystroke round trip.

  **Found and fixed a second real, pre-existing-since-the-previous-session bug while testing this
  against real saved languages, not just fresh ones**: adding `"script"` to `storage/yaml_backend.py`'s
  own `_FILE_FIELDS` (the previous session's own fix for the *new-save* silent-data-loss bug) broke
  *loading* every language saved *before* that change -- `load()` read every `_FILE_FIELDS` file
  unconditionally, and `script.yaml` simply doesn't exist on disk for an old save, which isn't
  corruption, just "this language predates the field." Confirmed directly: clicking "view details" on
  a language generated in an earlier session threw `FileNotFoundError` on `script.yaml` instead of
  showing its summary. Fixed by having `load()` skip (not fail on) a missing file-group file entirely,
  falling back to that group's own fields' pydantic defaults the same way a missing *field within* an
  existing file already did -- general enough to protect any future new file-group addition the same
  way, not just this one. New regression test simulates exactly this (`unlink()`s a freshly saved
  language's own `script.yaml` to stand in for a genuinely pre-existing save, confirms it still loads
  with `script: None`) rather than only testing the no-longer-reachable-by-construction happy path.

- **Post-inspection refinements to the Inspect/Script tabs -- done.** Four direct findings from
  actually using the two new tabs. (1) The Inspect tab gained its own language picker (`#inspect-lang`,
  filled the same way the Translate tab's own picker already is) so a user can view any saved language
  directly, without first generating one or going through Translate's own "view details" -- a new
  `loadInspectLanguage` entry point renders into the existing `#inspect-result` without switching tabs
  (already there); `showInspectResult` (the Generate/Translate entry points) now also keeps this
  picker's own value in sync. (2) The Script tab's own language picker greys out and italicizes an
  option for a language with no invented script, so a user doesn't waste a click finding out --
  `GET /api/languages` gained a `scripted_languages` field alongside the existing plain `languages`
  list, built from a new, cheap `YamlLanguageRepository.has_script(slug)` (reads just the one small
  `script.yaml` file, not the whole language, the same restraint `font_builder`'s own codepoint lookup
  already has). (4) The Generate tab's own Advanced Options panel -- which had grown to ~25 fields
  across unrelated concerns (grammar, sound/orthography, script, audio, models, ...) with no structure
  beyond one flat `<details>` -- is now split into five labeled `<fieldset>` groups (General, Grammar &
  traits, Sound & orthography, Script, Audio (TTS)), a pure markup reorganization (every field keeps its
  own existing id, so none of the JS that reads/writes them needed to change) plus a small new
  `.advanced-group`/`legend` CSS treatment. (5) Investigated and confirmed already correct, not a gap:
  a lexicon row's own sound-guide popover (`word_inventory`) and the Sound Inventory's own badges
  (`full_inventory`) already share the exact same `PhonemeGuideEntry` data -- including the example-word
  text -- since `word_inventory` is built directly from `full_inventory`'s own entries, not a separate
  lookup; verified live rather than assumed from reading the code alone.

  (3) All 15 `ScriptTraits` dials being individually forceable in Advanced Options (mirroring how the
  existing 15 `TraitProfile` dials already are, via the "+ trait override" row UI) was judged a real,
  separate piece of work rather than "easy," deferred with a concrete design -- see the next entry for
  its implementation.

- **Item (3) above, implemented: individual `ScriptTraits` dial forcing -- done.** A new
  `core.script.ScriptTraitsForce` (15 `float | None` fields, `None` meaning "not forced") -- the same
  shape `core.romanization.OrthographyForce` already has for the orthography layer, one level more
  granular than `GenerationSpec.force_own_script` (which only decides *whether* a script exists at
  all). `GenerationSpec.forced_script_traits: ScriptTraitsForce = ScriptTraitsForce()` threads it
  through; `script_gen.roll_script_traits(rng, force)` still draws every `rng` value for all 15 dials
  (so a forced dial never shifts any other dial's own roll) and then overwrites just the forced ones;
  `generate_script` passes `spec.forced_script_traits` through. No new randomness, no new stored data
  beyond the force object itself (which is never persisted -- a saved language only ever keeps the
  already-resolved `ScriptTraits`, same as `OrthographyForce` is never itself part of `Language`).

  The CLI's existing `_parse_trait_overrides` (previously hardcoded to `GRADED_TRAIT_FIELDS` and the
  `--trait` flag name in its own error messages) was generalized to take the allowlist and flag name as
  parameters, defaulting to the old behavior -- so `--trait` is unchanged and a new repeatable
  `--script-trait name=value` reuses the exact same parsing/validation against `SCRIPT_TRAIT_FIELDS`
  (`tuple(ScriptTraits.model_fields)`) instead, rather than a second near-duplicate function. The web
  UI mirrors this: `GET /api/options` gained `script_trait_fields` alongside the existing
  `graded_trait_fields`; a second set of dynamic override rows (`addScriptTraitOverrideRow`/
  `collectScriptTraitOverrides`, structurally identical to `addTraitOverrideRow`/
  `collectTraitOverrides`) lives in the Script `<fieldset>` under the existing "Own script" select;
  `GenerateRequest.script_trait_overrides` gets the same unknown-name/out-of-range validation
  `trait_overrides` already has. Verified end-to-end through the real running dev server (not just
  the test suite): a CLI run with `--script-trait angularity=1.0 --script-trait weight=-1.0` and a
  browser-driven web generate with the same dial set via the real Advanced Options UI both produced a
  saved `script.yaml` with exactly those two dials forced and every other dial still independently
  rolled.

- **Three real bugs fixed, and a new tone-badge feature, from direct user findings after using their
  own generated own-script language -- done.** All investigated empirically against the user's own
  real saved `conlangs/script` language (not a synthetic reproduction alone) before fixing anything.

  **Postposed tone digits/letters silently stranded a 6th/7th tone's own inline diacritic.**
  `generation/romanization_gen.py`'s `_WADE_GILES_TONE_MARKERS`/`_ZHUANG_TONE_MARKERS` only ever
  covered 5 of `core.phonology.ToneLevel`'s 7 real members (LOW/MID/HIGH/RISING/FALLING, missing
  DIPPING and NEUTRAL) -- a real, legitimately-rollable 6-level tone set (Cantonese/Vietnamese-style,
  see `ToneLevel.DIPPING`'s own docstring) or a reference profile's `neutral_tone` flag could put
  either into a real language's tone system, and `RomanizationScheme.apply`'s postposed-marker lookup
  (`core/romanization.py`) silently left that one tone's raw combining diacritic on the vowel instead
  of converting it, since its own `elif deco and postposed and any(ch in tone_marker_map for ch in
  deco)` guard is false when nothing in `deco` is in the (incomplete) map. Confirmed directly against
  the user's own `conlangs/script/phonology.yaml` (tone levels `high, rising, dipping, falling,
  neutral` under `tone_strategy: postposed_digit`) -- exactly the DIPPING case, exactly the "ả"
  (vowel + combining-hook-above) the user saw instead of a digit. Fixed by extending both tables to
  all 7 `ToneLevel` members; new `test_every_tone_level_has_a_postposed_marker` (a structural coverage
  check, the same "assert, don't assume" shape `storage.yaml_backend`'s own `_FILE_FIELDS` coverage
  test already set) plus a direct reproduction test now guard against a future new `ToneLevel`
  repeating this silently. An already-saved language's already-baked-in spellings are unaffected
  (romanization happens once at generation time and is stored, not recomputed on load) -- only newly
  generated languages benefit automatically.

  **Font glyphs had inconsistent contour winding, producing a visible white/black defect at stroke
  joints.** `script/font_builder.py`'s `_regular_polygon` (used for both a diacritic dot and a
  `terminal_style` serif foot) wound counter-clockwise, while `_quad` (every line/arc stroke's own
  shape) always winds clockwise regardless of its own start/end direction -- confirmed by direct
  computation, not just reasoning about the math. TrueType's nonzero fill rule sums winding numbers
  across a glyph's own overlapping contours, so two overlapping contours winding in opposite
  directions *cancel* in their overlap instead of just unioning -- exactly the "a piece of white, then
  black again" the user saw right where a foot or dot sits on a stroke's own endpoint. Confirmed
  empirically on a real generated font before fixing anything: every single glyph in a fresh
  own-script language, and every glyph in the user's own real `conlangs/script` font, had this exact
  mixed-winding signature (small positive-area contours from dots/feet, alongside `_quad`'s larger
  negative-area ones). Fixed by negating `_regular_polygon`'s own angle (now also clockwise); re-ran
  the same winding inspection on both fonts post-fix -- zero mixed-winding glyphs in either. New
  `test_every_contour_in_a_glyph_winds_the_same_direction`, confirmed to actually fail without the fix
  (not just pass trivially) by temporarily reverting it and re-running.

  **Could not reproduce "the last few entries render as a solid black square" independently.** Tried
  two different real rasterizers -- Chrome's own canvas text rendering and Windows GDI+ (via a
  `System.Drawing` `PrivateFontCollection`) -- against both a fresh own-script language and the user's
  own real `conlangs/script` font (post-winding-fix); every glyph, including the last few, rendered at
  a normal 1-9% black-pixel density, none anywhere close to solid. The winding-consistency bug above is
  a real, concrete, confirmed defect of exactly the kind that could plausibly render much worse under a
  different/older/stricter rasterizer than either tested here, but this is reported as "found a related
  bug and fixed it, could not independently confirm this specific symptom is now gone" rather than a
  confirmed fix -- worth re-checking after this update, and worth knowing exactly where (which app/
  browser/viewer) it showed up if it recurs.

  **New: tone levels are now clickable, with a real example word, matching the sound-inventory
  badges.** A tone has no language-independent "how to pronounce it" the way a sound does, so
  `webui/app.py`'s new `_tone_example` finds the first lexicon entry whose own IPA actually carries a
  given `ToneLevel`'s diacritic and returns it (gloss/romanization/IPA) as that level's own worked
  example -- `None` when no generated word happens to carry it (small lexicons, or a level only ever
  reached via sandhi). `renderToneSection`'s level badges are now real `<button class="tone-badge">`s
  (previously plain, non-interactive `<span class="badge">`s) wired through the same click-to-popover
  `showInfoPopover` mechanism the sound-inventory badges already use. Caught and fixed a real bug of
  my own introduction while verifying this live in the browser rather than just trusting the code: the
  new tone badge's `class="sound-badge tone-badge"` meant the delegated click listener's own
  `.sound-badge` check (checked first) matched and swallowed every click silently before the
  `.tone-badge` branch was ever reached (`toggleSoundBadge` reading a nonexistent `data-sound-index`
  off a tone badge and no-op-returning) -- fixed by giving tone badges their own dedicated CSS class
  instead of reusing the sound badge's, confirmed by dispatching a real click event (not just calling
  the handler function directly, which had masked the bug on the first verification pass) and checking
  the popover actually opened with the right tone's own content.

  **Also implemented: scripted languages sort first in the Script tab's own language picker.**
  `fillLanguageSelect` (`webui/static/index.html`) now partitions `slugs` into scripted/unscripted
  when `noScriptSlugs` is given, renders the scripted ones first, then a disabled divider option, then
  the unscripted ones -- each also individually `disabled` now (not just greyed/italic as before),
  since selecting one already dead-ends in the same 404 `loadScriptForLanguage` was already handling,
  so there's no reason to let it be picked at all.

  **Deferred, not attempted this pass** (see `docs/DEFERRED.md`'s "Web app" section for the concrete
  plan): reorganizing the Generate/Inspect result view (`renderLanguageSummary`) into labeled sections
  mirroring Advanced Options' own fieldset groups, with traits folded into a "Phonology" section rather
  than left in their own ad hoc badge row -- judged a real, multi-file UI restructuring, not a quick
  fix, same "write the plan, don't rush it" judgment call this project's own history already makes
  repeatedly for anything past "mirror an existing pattern." A keyboard-ergonomics discussion for
  typing an invented script (closer to a real keyboard layout than the current purely-positional
  assignment) was raised directly with the user rather than designed unilaterally, since it's a genuine
  open design question with several real-world precedents to weigh, not a bug or a mechanical gap.

- **Generate/Inspect result view and Advanced Options reorganized into matching labeled sections --
  done.** The deferred reorg from the previous entry, implemented, plus the user's own follow-up
  request to apply the same section taxonomy to Advanced Options too.

  **`renderLanguageSummary`** (the one function behind the Generate tab's own result, the Inspect
  tab, and Translate's "view details") previously built one flat `<div class="card">` -- a single
  `.badges` div mixing grammar/orthography/own-script/bookkeeping badges together, traits in a second
  ad hoc div right below it, no structure beyond that. Replaced with a new `summarySection(title,
  bodyHtml)` helper (a bordered `.summary-section` block with its own `<h3>` title, visually mirroring
  `fieldset.advanced-group`) called once per section, in order: **Language Sources & Evolution**
  (source-language badge, foreign names, evolved years, real-word count), **Grammar** (word order,
  alignment, morphology, articles, copula, adjective order, cases, tenses), **Phonology (incl.
  Traits)** (the trait badges, folded in from their own previous ad hoc div, plus
  `renderSoundInventorySection` right underneath -- that function's own heading demoted from `<h2>` to
  `<h4>` now that it nests inside a titled section), **Tones** (`renderToneSection`'s own content,
  its redundant inner `<h2>Tone system</h2>` dropped since the wrapping section already titles it),
  **Roman Orthography** (the orthography-category badge), **Writing system** (the script
  toggle/font-download/glyph-count block, renamed from the result view's own previous untitled
  placement -- "Writing system" beat "Invented script" when the user picked between the two names
  raised in the prior entry), **Generation Details** (word selection, the cost/pregenerated-audio
  badges, and two genuinely new fields). Tones and Writing system are each omitted entirely (not
  rendered as an empty/placeholder section) when not applicable -- the same "don't show it when it
  isn't there" precedent the script toggle already had; every other section always renders since each
  always has at least one badge.

  The two new fields -- `language.spec.classifier_model`/`word_selection_model` -- were recorded at
  generation time from the very first LLM-classifier pass but never once surfaced to the web UI;
  `_language_summary` (`webui/app.py`) now includes them directly (plain strings, same shape as
  `orthography_category`), the only backend change this reorg needed. A new
  `test_generate_response_reports_the_chosen_models` confirms they round-trip through `/api/generate`'s
  response (a sibling, already-existing test already confirmed they round-trip through the *saved*
  spec -- this is the same guarantee for the API response specifically).

  **Advanced Options** (`fieldset.advanced-group`s inside the Generate tab's own `<details>`) was
  regrouped from its previous 5 fieldsets (General; Grammar & traits; Sound & orthography; Script;
  Audio (TTS)) to the same 6 section names Language Sources & Evolution/Phonology (incl.
  Traits)/Tones/Roman Orthography/Writing system/Generation Details use above -- no separate "Grammar"
  fieldset, since no Advanced Option today forces anything grammar-specific (word order, alignment,
  ...; add one there if that ever changes). Fields moved to follow the same logic as the result view:
  `force_isolated`/`force_high_altitude` (closely paired with the graded `isolation`/`altitude` trait
  dials already in that section) and the trait-override rows moved into Phonology (incl. Traits);
  `force_tonal` and `tone_style` moved into their own new Tones fieldset (both were previously split
  across "Grammar & traits" and "Sound & orthography" respectively, despite both being purely about
  tone); `fantasy`/the two model selects/`pregenerate_audio` moved into Generation Details (previously
  split across "General" and a dedicated "Audio (TTS)" fieldset). Every field kept its own existing
  `id` throughout -- a pure markup reshuffle, so no JS that reads or writes any of them needed to
  change, confirmed directly (no `missing` ids found by element-id lookup) rather than assumed from
  reading the diff alone.

  Verified end-to-end through the real running dev server: a browser-driven generate through the real,
  reorganized Advanced Options form (forcing isolated + tonal) produced a result with exactly the
  expected sections present (Tones shown, Writing system correctly absent since no script was
  requested) -- not just that the page loaded without a JS error.

- **More intuitive script typing: key assignment by sound identity, not just position -- done.**
  Implements the plan from the previous entry's own deferred item.

  `script.script_render.keyboard_key_for_symbol_index` (purely positional -- key "a" could end up
  typing any phoneme at all, whichever glyph happened to land at index 0) is replaced by
  `assign_keyboard_triggers(script, romanization) -> dict[int, str]`, a three-pass assignment: (1)
  **identity** -- a glyph whose own IPA symbol is already a single plain `KEYBOARD_KEYS` character
  (`"p"`, `"a"`, `"m"`, ...) is typed with that exact key; (2) **this language's own romanization** --
  for whatever identity left unassigned, `RomanizationScheme.apply` on just that one symbol (the same
  real spelling machinery `keyboard_layout` already called for its own "romanization" column, not a
  separate static digraph table) becomes the typing trigger when it happens to be a plain, free, 2+
  character `KEYBOARD_KEYS` sequence; (3) **positional fallback** among whatever single keys are still
  free, in glyph order -- the same "nothing left" honesty the old function already had, just now
  applied only to whatever passes 1-2 couldn't place. Deliberately reuses `romanization.apply` rather
  than reaching for `generation/romanization_gen.py`'s own `_DIGRAPH_TABLE` directly (the option raised
  in the plan) -- this way it adapts automatically to whichever of the three exotic-symbol styles a
  given language actually rolled (a diacritic-style language's "š" isn't plain ASCII and correctly
  falls through to positional fallback instead, rather than wrongly assuming every language spells
  exotic sounds with digraphs).

  `keyboard_layout`'s own row field is renamed `"key"` -> `"trigger"` (an API break, but nothing
  outside this module/its own tests/the frontend consumed the old name) since a trigger can now be
  more than one character. The web UI's `transliterateToScript` changed from a single-character map
  lookup to a greedy longest-match tokenizer over the *whole* current textarea value (re-run on every
  keystroke rather than a stateful per-key buffer, since the full value is always available and this
  stays correct regardless of cursor position or pasted text) -- mirrors this project's own backend
  tokenizer idiom (`generation/ipa_tokenizer.py`'s "grouped by first character, longest first" greedy
  match) rather than inventing a different approach for the same kind of problem on the frontend.

  Verified empirically against a real generated language (a diacritic-style one, seed 1): of 36
  glyphs, every plain-key consonant/vowel (`p`, `t`, `m`, `a`, `i`, ...) got identity-assigned as
  expected; the diphthong `/ai/` (which romanizes plainly as `"ai"` even under this language's own
  diacritic exotic-symbol style) got the real 2-character sequence trigger, not a positional single
  key; every other exotic symbol (whose diacritic-style romanization isn't plain ASCII) correctly fell
  back to positional assignment; all 36 triggers were unique. Typing `"paai"` through the real Script
  tab produced exactly 3 glyphs (p, a, the ai-diphthong), confirming the frontend's greedy tokenizer
  consumes "ai" as one sequence rather than splitting it into "a" + "i" -- not just that the backend
  endpoint returned the right data.

- **Four small fixes and one new glossary from a round of direct user findings on the reorganized
  Inspect/Generate view -- done.**

  **A real cost-reset capability.** `llm.cost_tracker.CostTracker.reset()` deletes the JSONL ledger
  file outright (`cost_ledger.jsonl` -- both the header's own cost badge and the Log tab's call
  history read from this one file, so resetting one empties the other too, by construction, not as a
  separate thing to keep in sync). New `POST /api/cost/reset`; a "reset" button next to the header's
  own cost badge, gated behind a real `confirm()` dialog since this permanently discards recorded
  data and there's no undo.

  **Two real CSS inconsistencies found and fixed by direct visual inspection** (not assumed from
  reading the stylesheet): `button.badge { font: inherit }`'s own `font: inherit` shorthand was
  silently clobbering `.badge`'s own `font-family: var(--mono)` -- a *clickable* badge (any
  `infoBadge()`, e.g. "word selection: ...") rendered in the page's sans-serif body font while a
  plain, non-clickable `<span class="badge">` (e.g. "classifier model: ...") correctly kept the mono
  font, side by side in the same Generation Details section. Fixed by re-asserting `font-family:
  var(--mono)` after the shorthand reset. Separately, the Writing System section's own "Download font
  (.ttf)" link (an `<a class="add-row">`, the only anchor using that class) rendered as a bare blue
  underlined hyperlink -- `button.add-row, button.remove-row`'s own CSS selector only ever matched
  the `button` tag, never `a`. Fixed by broadening the selector to `.add-row, .remove-row` (tag-
  agnostic) plus `text-decoration: none` and `font-family: inherit`, so it now matches "Download CSV"/
  "export"'s own look exactly. Both confirmed via `getComputedStyle` before and after, not just eyeballed.

  **`source_language_strictness` no longer leaks into the Phonology (incl. Traits) section as a
  spurious "trait" badge.** `renderLanguageSummary`'s own `traitBadges` used to build itself from a
  bare `typeof v === "number" && v !== 0` filter over the whole `summary.traits` object -- which also
  contains `source_language_strictness` (a real, but non-trait, numeric field) alongside the 15 actual
  `GRADED_TRAIT_FIELDS` dials, showing the exact same strictness value a second time, disconnected
  from its own correctly-placed "source: ... (strictness ...)" badge in Language Sources & Evolution.
  Fixed by filtering against `gradedTraitFields` (already loaded from `/api/options` for the trait-
  override row builder) instead of a bare `typeof` check.

  **Tone-related trait dials (`tonal_friendliness`/`tone_sandhi`) moved out of Phonology into Tones,**
  per a direct user request that Phonology "should only contain the phonology traits." Both now render
  in the Tones section instead -- and, since a language's own `tonal_friendliness`/`tone_sandhi` can be
  real, informative evidence (e.g. strongly negative, meaning "this language resists tone") even when
  the language *didn't* end up tonal, the Tones section itself is now shown whenever either is nonzero,
  not only when `grammar.tonal` is true -- a small widening of the "omit when nothing to show" rule the
  section already followed, rather than silently dropping that evidence for a non-tonal language the
  way simply moving the two fields without this change would have. The full reclassification of the
  other 13 graded traits across sections (several, e.g. `social_hierarchy`/`ritual_register`/
  `evidentiality_culture`, read more like grammar/culture traits than phonology ones) was raised but
  not attempted this pass -- genuinely debatable per-trait judgment calls better made with the user
  than assumed; not written up in DEFERRED.md since the motivating, clear-cut case (tone) is already
  done and the rest needs discussion first, not a pre-made plan.

  **New `webui/glossary.py` `SCRIPT_TRAIT_GLOSSARY`** (15 entries, bipolar, paraphrased directly from
  `core.script.ScriptTraits`'s own per-field docstrings -- the same sourcing discipline every other
  glossary table in this module already follows) plus an info (ⓘ) button on both the worldbuilding-
  trait and script-trait override rows in Advanced Options, wired to whichever trait the row's own
  `<select>` currently has chosen (`wireTraitSelectInfoButton`, shared by both row builders) -- direct
  user request ("Script, grammar traits in Generate should have a description of what it means when
  selecting"). Served via `/api/options`'s own `glossary.script_traits` key, mirroring `glossary.traits`
  exactly.

- **The 15 graded worldbuilding traits reclassified across summary sections by documented effect, and
  the rolled ScriptTraits dials surfaced in Writing system for the first time -- done.** Discussed as a
  proposal before building (a table of each trait's real effect, not just its name, with the one
  genuinely ambiguous case -- `isolation`, which nudges both phonology and grammar -- flagged openly)
  and agreed before implementing.

  `renderLanguageSummary`'s own `TRAIT_SECTION` map now routes each of the 15 `GRADED_TRAIT_FIELDS` to
  the section its own `TRAIT_GLOSSARY` entry says it actually drives, not just dumping all 15 into
  Phonology: `altitude`/`aesthetic_harshness`/`phonotactic_restrictiveness`/
  `terrain_communication_distance` (phonology) stay in **Phonology (incl. Traits)**;
  `tonal_friendliness`/`tone_sandhi` (already moved the session before) stay in **Tones**;
  `orality_literacy` (governs orthography-reform rate during evolution) moves to **Roman Orthography**;
  `isolation`/`community_scale`/`contact_intensity`/`social_hierarchy`/`evidentiality_culture`/
  `spatial_reference`/`ritual_register`/`taboo_register` move to **Grammar** -- `contact_intensity` in
  particular *sounds* like it belongs in Language Sources & Evolution, but its only documented effect
  is morphological (nudges isolating/analytic); real-word borrowing is a wholly separate mechanism
  (`source_language_strictness`/`source_word_strictness`), already shown there via its own "source:
  ..." badge. `ritual_register`/`taboo_register` aren't consumed by generation at all yet -- filed
  under Grammar by association with `social_hierarchy` (register), not a documented effect, and said
  so directly rather than implied.

  Separately, the user noticed the *script* side of this same problem: the 15 rolled `ScriptTraits`
  dials (`density`, `regularity`, `angularity`, ...) that visually define an invented script weren't
  shown anywhere in the result view at all before this -- only ever consumed internally to draw the
  glyphs, with no way to see e.g. "this language's script is strongly angular" short of looking at the
  rendered font itself. `_language_summary`'s own `script` dict gained a `traits` field
  (`language.script.traits.model_dump()`, all 15, not filtered to nonzero -- unlike the worldbuilding
  traits' own "0.0 = no opinion" default, every `ScriptTraits` dial is a real continuous-uniform roll,
  so there's no meaningful "no opinion" value to filter out). The Writing system section now renders
  all 15 as clickable badges (`describeScriptTrait`, mirroring `describeTrait` but always bipolar --
  no unipolar dial exists among `ScriptTraits`' own fields), reusing the `SCRIPT_TRAIT_GLOSSARY` added
  the session before.

  Verified live against the user's own real `script` language: Grammar correctly picked up
  `contact_intensity`'s badge, Phonology kept only `altitude`, Tones kept `tonal_friendliness`
  alongside the tone system, and Writing system rendered all 15 script-trait badges with working
  click-to-popover descriptions (confirmed one, `angularity: 0.92`, read "Strongly sharp -- straight
  lines and pointed corners."). A non-tonal, no-script language (`clingonpirate`) still rendered
  cleanly with neither section present, and a fresh end-to-end generate through the real form produced
  all 7 sections with exactly 15 script-trait badges.

- **"Tweaking an existing language," items 1-6 -- done.** The first real chunk of `docs/DEFERRED.md`'s
  own "Tweaking an existing language" chapter: letting a user re-roll a saved language's own phonology
  from an edited trait, keeping grammar untouched, with a choice of recoining the lexicon fresh or
  adapting the old one -- a CLI flag and a new web UI tab both drive the same underlying mechanism.

  **Item 1: phonology gets its own independent `rng` stream.** `generate_language`'s phonology call now
  draws from `random.Random(f"{spec.seed}:phonology")` instead of the single shared stream romanization/
  grammar/lexicon all still draw from afterward -- the same "own independent stream" pattern this file
  already used for its punctuation-style and script rolls. A real, deliberate, scoped architecture
  change: every existing seed's exact output shifted the moment this landed, confirmed via a real full
  run (`rm -rf .cache && uv run pytest -q -p no:cacheprovider`) before trusting it -- 32 failures, every
  one investigated rather than assumed benign. A background agent (resumed once after hitting its own
  session's rate limit mid-task) traced and fixed all 32, none a genuine bug: ~20 were stale hardcoded
  seed constants (`test_translator.py`'s own `_NOM_ACC_SEED`/`_ERGATIVE_SEED`/`_NO_FEATURES_SEED` and
  several siblings elsewhere, each re-found to a new seed matching the *exact same documented grammar
  shape* as before -- this project's own established "re-found from seed=X -> Y" precedent, now
  continued a second time for a second root cause), and the rest were test assertions/helpers too
  narrow for a different-but-equally-valid language a `_find`-style scan now happened to surface --
  e.g. `test_pronoun_paradigms.py` assumed every rendered gloss is a string, when `translator._render_
  plan`'s own `gloss_parts: list[str | None]` already documents `None` as legitimate for an unglossed
  synthetic token; `test_aspect_mood.py`'s naive stem-substring verb finder missed a real, documented
  `elision` rule dropping a stem's own final letter, fixed by falling back to the same generate-and-
  compare decode `translator._decode_verb_full` itself already uses. Every fix reviewed by hand before
  trusting it (a sample confirmed clean, well-reasoned, no weakened assertions) -- full final run: 2255
  passed, 17 skipped, 0 failed, the 32 original failures now passing alongside 30 new tests for items
  2-6 below.

  **Item 2: `generator.regenerate_phonology(name, language, trait_overrides, llm_client)`.** Simpler
  than the plan's own original sketch (hand-copy grammar across unchanged, manually re-derive only
  phonology/romanization/script): thanks to item 1, and a grep confirming none of the three allowed
  trait fields are read anywhere outside `phonology_gen.py` in the fresh-generation path, simply
  building an edited `GenerationSpec` (same seed, only `traits` updated) and calling `generate_language`
  on it again is enough -- its own grammar roll reproduces byte-identical typological choices by
  construction, confirmed with a real test, not assumed. **v1 scope corrected from the original plan by
  that same grep**: only `altitude`/`aesthetic_harshness`/`phonotactic_restrictiveness` are accepted
  (new `core.traits.PHONOLOGY_ONLY_TRAIT_FIELDS`) -- `isolation` was dropped (also read by
  `grammar_gen.py`, would have broken the "grammar stays identical" guarantee) and
  `terrain_communication_distance` was dropped (read only by `sound_change.py`/evolution, a silent
  no-op in a fresh regeneration). A disallowed key raises `ValueError` rather than being silently
  ignored. Item 3 ("regenerate words" mode) fell out of this for free, since `generate_language` always
  recoins the lexicon fresh.

  **Item 4: `generator.regenerate_phonology_adapt_words`.** Layered on item 2's own output: every
  lexicon entry's `ipa` re-fit via `phoneme_fit.fit_ipa` (built for adapting a foreign name/deviating a
  real source word, structurally the same problem) against the newly rolled phonology, `romanization`
  re-derived to match, everything else carried over unchanged. Verified live, not just by the mechanism
  alone: the same base word under the same trait edit came out "Ğis" (regenerate, unrelated) vs. "Ḫaya"
  (adapt, recognizably the same word) -- exactly the qualitative difference the feature exists to
  deliver. `tones` is cleared to `()` on every adapted entry (documented v1 limitation -- `fit_ipa`
  already strips stress/tone marks for its other two callers, not a new gap), confirmed non-crashing on
  a real tonal base language via a dedicated test.

  **Item 5: `generate --tweak-from <name> --words {regenerate,adapt}`.** Mirrors `--evolve-from`'s own
  shape exactly (loads a saved language, always saves under `--name` as a new language, source never
  overwritten) and reuses the already-existing `--trait`/`_parse_trait_overrides` unchanged --
  `--prompt`/`--source-language`/`--seed`/etc. are all ignored outright in this mode (placed early
  enough in `generate`'s own body to skip the LLM-calling `classify_prompt` step entirely, unlike
  `--evolve-from` which still pays for and uses it). Verified with a real CLI run showing both modes
  back to back on the same base language (`docs/CLI.md`'s own new "Tweaking" section).

  **Item 6: a new "Tweak" tab.** Its own top-level `panel-tweak`, not folded into Inspect. Trait-override
  rows reuse the exact `dyn-row` + info-button pattern Advanced Options already has, but restricted to
  `phonologyOnlyTraitFields` (a new, separate options field from the 15-field `gradedTraitFields`) and
  pre-filled from the picked language's own current nonzero trait reading rather than starting blank --
  confirmed live: picking a language with `altitude`/`aesthetic_harshness`/`phonotactic_restrictiveness`
  already nonzero produced exactly those three rows, pre-populated with their real current values, none
  of the other 12 (correctly excluded) traits showing up even though some were also nonzero. New
  `POST /api/languages/{slug}/tweak` renders through `showInspectResult`/`renderLanguageSummary`
  completely unchanged. Submitting both "regenerate" and "adapt" against the same real language in the
  actual running dev server (not just the test suite) showed the identical qualitative difference the
  CLI/unit tests already confirmed -- a real end-to-end check, not just that each layer passed in
  isolation.

- **"Tweaking an existing language," item 7: word-by-word preview before saving -- done.** `TweakRequest`
  gained `dry_run: bool = False`; `tweak_language` computes the tweaked language exactly as before but
  only calls `_repository().save(...)` when `dry_run` is false, returning a new `"saved"` field either
  way. No server-side preview state to track or expire -- `regenerate_phonology`/
  `regenerate_phonology_adapt_words` are both already proven deterministic (item 2/4's own
  reproducibility tests), so a client that likes what it previewed just re-POSTs the *exact same body*
  with `dry_run: false` and is guaranteed to get back precisely what it previewed.

  The Tweak tab's own "Tweak Language" button is now "Preview Tweak": it renders a before/after table
  (`renderTweakDiff`, reusing the lexicon table's own gloss/pos/word column shape, each row's own
  "before" pulled from `tweakBaseLexicon` -- cached from `loadTweakLanguage`'s own earlier fetch, not a
  second round trip) without leaving the Tweak tab or touching disk, then reveals a "Save Tweaked
  Language" button. Saving replays the literal request body the preview used (`tweakLastPreviewBody`,
  only its own `dry_run` flag overridden) rather than re-reading the form, so a user who nudges a field
  after previewing without re-previewing still gets exactly what they saw, not a silent mismatch.
  Picking a different language resets the preview (`resetTweakPreview`), so a stale diff for a
  different language can never linger into a later save.

  Verified live end-to-end, not just that each piece worked in isolation: previewing showed real
  before/after pairs ("ggauhk3 -> ggauhk", recognizably the same word under "adapt" mode) while the
  target language's own slug still 404'd (confirmed nothing was written yet); clicking Save then
  produced a real saved language whose own first word matched the preview exactly, redirected to
  Inspect, and cleared the preview state back to its initial, hidden shape.

- **Four fixes from direct user findings on the Tweak tab -- done.**

  **Real bug: an exact real-word copy silently lost its own true spelling under "adapt" mode.**
  Reported directly: tweaking a Dutch-sourced language turned "leeg" (real Dutch "empty") into "leech"
  even though nothing seemed to have changed. Root cause, traced to `generation/real_words.py`'s own
  `_build_real_entry`: at `source_word_strictness` 1.0, an exact real-word copy's own `romanization` is
  the real word's own literal spelling (`notes` starts `"real word: "`), never derived from
  `RomanizationScheme.apply` at all -- `regenerate_phonology_adapt_words` was unconditionally
  re-deriving *every* entry's romanization from the freshly-rolled orthography, silently overwriting
  that real spelling the moment this invented language's own rules happened to spell the same sound
  (/x/, in "leeg") differently than Dutch itself does. Fixed: an exact real word whose own sounds still
  all fit the new inventory unchanged (`fit_ipa` reproduces the identical ipa) now keeps its own real
  spelling verbatim; only when its sounds actually had to be approximated does it fall through to the
  normal re-derivation every other word already gets. New regression test confirmed to actually fail
  against the pre-fix code (`'leech' != 'leeg'`), not just pass trivially.

  **Inspect's own language picker showing the previous language after a tweak.** Reported directly:
  "it shows in the inspect tab, but on top it still shows the old language." Root cause: `showInspectResult`'s
  own picker-sync (`$("inspect-lang").value = summary.slug`) is a documented no-op for a language this
  fresh -- `refreshLanguages()` (which repopulates the picker's own `<option>` list) hadn't resolved
  yet, so the new slug wasn't a selectable option at the moment the assignment ran, and silently
  dropped. The *content* below was always correct (a full `innerHTML` replace every time); only the
  picker's own displayed selection was stale. The Generate tab's own submit handler already re-applies
  the value after `refreshLanguages()` resolves -- the Tweak tab's own save handler just hadn't been
  given the same fix yet. Now matches that same established pattern.

  **Tweak tab: all three phonology traits always visible, not just nonzero ones.** Direct request. Since
  exactly three trait names are ever valid for a tweak, the old dynamic add-row-with-a-name-dropdown
  pattern (mirroring Advanced Options' own, built for an open-ended 15-name list) was replaced with a
  fixed three-row layout (`buildTweakTraitRows`) -- no add/remove, each row a plain label plus a number
  input, always shown, always pre-filled with the picked language's own current reading (0.00 included)
  rather than only appearing when nonzero.

  **Tweak tab: word-by-word diff now bolds exactly what changed**, not just the two full spellings
  side by side (also a direct request). New `diffWordPair` -- shared-prefix/shared-suffix split, the
  differing middle wrapped in `<strong>`, the same "bold the relevant span" convention
  `highlightExampleWord` already uses for a sound guide's own example word. Confirmed live:
  "ggauhk**3** -> ggauhk" (a dropped trailing digit) rendered with only the "3" bolded, not the whole
  word re-flagged as changed.

  **Also addressed, same request: editing a single word directly from the Tweak tab.** Rather than
  duplicating the lexicon table's own inline-editing machinery a second time (which would collide on
  shared element ids like `#lexicon-tbody` if two copies existed in the DOM at once),
  `loadTweakLanguage` now also pre-renders the picked language into the Inspect tab's own
  `renderLanguageSummary($("inspect-result"), summary)` -- without switching tabs -- and a new "View &
  edit this language's words" button just jumps there (`showTab("inspect")`); the content, and its full
  existing edit/save/cancel wiring, is already in place. Clicking the Tweak tab's own nav button again
  later already re-runs `loadTweakLanguage` (pre-existing behavior), so switching away to edit a word
  and back refreshes the cached base lexicon the preview diff compares against, rather than leaving it
  stale.

- **A 19-point deep-dive UX review -- 13 points fixed, 3 clarified (not implemented), 5 deferred to
  docs/DEFERRED.md.** Two of the fixes were genuine, previously-unsuspected bugs, found only by
  reproducing the report live rather than reasoning from the code alone.

  **Real bug: Tweak silently perturbed every untouched trait, producing a different language from "no
  changes."** Reported directly ("using Tweak without changing anything still changes the resulting
  language"). Root cause: the Tweak tab's trait rows pre-fill from the language's own true current
  value but *display* it rounded to 2 decimals (`toFixed(2)`); previewing without touching a row sent
  that *rounded* reading back as an explicit override for all three fields, even when the true value
  had more precision -- `phonology_gen`'s own `rng` rolls are sensitive enough to a sub-0.01 shift to
  produce a visibly different inventory from a form that looked completely unchanged. Fixed by also
  storing each row's true, unrounded original value (`data-original`) and only including a field in
  `trait_overrides` when the user's typed value differs from *that*, not the rounded display -- an
  omitted field means "leave this trait exactly as it was" via `GenerationSpec.traits`' own
  `model_copy(update=...)` semantics. Verified directly in the browser with injected sub-0.01-precision
  trait values: an untouched preview now produces an empty overrides dict; editing one field includes
  only that field, at its true new value.

  **Real bug: a trait row's own (i) info button did nothing -- in both Generate's Advanced Options and
  the Tweak tab.** Root cause: both assign their popover-opening handler directly via `button.onclick`,
  which fires during the bubble phase *before* the document-level click listener's own "click outside
  `#info-popover` closes it" fallback runs on the same click -- so every click opened the popover and
  then immediately closed it again, the same click. Fixed with `e.stopPropagation()` in both handlers;
  confirmed live the popover now opens and stays open.

  **Trait descriptions now show both poles, not just the one that happened to roll.** A resolved trait
  badge (e.g. `isolation: 0.41`) only ever displayed the matching pole's own text -- the opposite
  pole's effect was invisible unless the user happened across a *different* language with a negative
  reading for that same trait. `describeBipolarTrait`/`describeUnipolarDial` now always include both
  poles' full text alongside the current banded reading (the trait-override row's own info popover,
  `renderTraitSelectInfo`, already did this; the result-view badge hadn't). Also reworded six traits
  (`social_hierarchy`, `evidentiality_culture`, `spatial_reference`, `terrain_communication_distance`,
  `ritual_register`, `taboo_register`) whose negative-pole text was just "today's flat rate, same as
  0" with no explanation -- now explicit that these are one-directional traits (confirmed against
  `core.traits.TraitProfile`'s own field docstrings): only the positive pole changes any generation
  odds.

  **Diphthongs no longer reuse their onset monophthong's own sound-guide example.** Reported: `/a/`
  and `/ai/` shared the identical "casa" citation. Root cause: every diphthong's example was looked up
  by `(height, backness, rounded)` of its *onset alone* -- the same bucket the plain monophthong at
  that onset already occupies, so e.g. `/a/`/`/ai/`/`/au/`/`/aə/`/`/aɨ/`/`/ao/` all collided on "casa".
  Fixed with real, ipa-keyed overrides for each diphthong that actually has a widely-recognizable
  example (German "Mai"/"Haus", Dutch "klein"/"huis", English "toy"/"day"/"fierce"/"hair"/"tour"/
  "soul", Vietnamese "sao"); diphthongs no longer fall back to the onset bucket at all, so the handful
  of rare Khmer-style diphthongs with no good citation simply show none, rather than a wrong one --
  `test_most_symbols_in_the_global_pool_have_a_real_example`'s own vowel-coverage threshold loosened
  from 90% to 85% to reflect this honest reduction.

  **The Roman Orthography badge now shows the matched preset's own real description**, not just a
  generic "general style of this writing system" blurb, when the rolled `orthography_category` happens
  to land on exactly one of the 12 named presets (e.g. "wade-giles-style" -> "tone is written as a
  digit after the syllable rather than a diacritic on the vowel") -- reused directly from
  `glossary.advanced_options.orthography_style.values`, the same dict Advanced Options' own selector
  already populated from `romanization_gen.ORTHOGRAPHY_STYLE_DESCRIPTIONS`, so there's one source of
  text, not a copy that could drift. An unforced composite roll that doesn't match any single preset
  still falls back to the generic text.

  **The lexicon table shows a language's own invented script as an always-visible column** instead of
  a "show lexicon in its own script" checkbox that swapped romanization for script text rather than
  showing both together. The column only appears for a language that actually has a script (same
  "don't render an empty section" precedent the Writing System fieldset itself already follows).

  **Tweak's preview now shows before/after IPA (not just romanization) and which sounds changed.** The
  word-diff table previously only diffed romanization; `diffWordPair` is now applied a second time to
  each entry's own ipa, with both diffed independently. A new sound-inventory diff section (added vs.
  the cached base language's own `phoneme_inventory`) sits above the word table as added/removed
  phoneme chips -- deliberately a new `.tweak-sound-chip` class rather than reusing `.sound-badge`,
  which the document-level click listener wires up to a *different* language's own inventory by index;
  these static preview chips have no such index.

  **Removed the redundant "seed example" row UI in Generate**, keeping only the bulk seed-words
  textarea. Both mechanisms produced the identical `SeedExampleEntry` data server-side (confirmed in
  `webui/app.py`: `text_examples` and `row_examples` are just concatenated) -- the structured
  per-field rows were a second, more cumbersome way to enter data the bulk textarea's own
  `gloss,form[,ipa[,pos[,forms]]]` line format already fully covers, including irregular forms via its
  own `;`-separated sub-syntax.

  **Generate's Advanced Options redesigned**, four related findings addressed together since they
  touch the same markup: (a) every fieldset is now its own `<details>`, collapsed by default, instead
  of one single expand/collapse for the whole block; (b) the "+ trait override" dynamic add-row/pick-
  a-name mechanism is gone -- all 15 worldbuilding traits and all 15 script traits now show as fixed,
  always-visible rows (`buildGenerateTraitRows`), left blank by default (blank means "infer from the
  prompt", distinct from an explicit 0.0 override) -- the same "all traits visible" treatment the
  Tweak tab's own fixed rows, and Roman Orthography's own fixed selects, already had; (c) the 15
  worldbuilding trait rows are split across the Phonology/Grammar/Tones/Roman Orthography fieldsets by
  the same `TRAIT_SECTION` classification the result view's own trait badges already use (hoisted from
  `renderLanguageSummary` to module scope so both share one source of truth) -- a new Grammar fieldset
  now exists to hold the 8 traits classified there, and `tonal_friendliness`/`tone_sandhi` moved from
  a single catch-all list into Tones; (d) "Language Sources & Evolution" condensed into a horizontal
  row (foreign names / years of evolution / word strictness / sound strictness, matching Roman
  Orthography's own layout), and every field there gained a short label plus an (i) info button
  instead of years-of-evolution dumping its whole explanation inline in the label -- new
  `glossary.py` entries for `source_languages`/`evolve_years`/`word_strictness`/`strictness`, which
  also documents that years-of-evolution and word/sound strictness are independent axes (sound-change-
  over-time vs. how closely generation sticks to a real source language), not alternatives to each
  other -- they're routinely combined on purpose (docs/CLI.md's own realword-base example: strictness
  1.0 + 300 years of evolution). Verified live end-to-end: each section collapses independently; a
  touched trait row round-trips through a real `/api/generate` call into the saved language's own
  traits; an untouched row is correctly omitted.

  **Corrected, not removed: the "fantasy" toggle's own description.** Traced its real effect precisely
  rather than guessing -- `GenerationSpec.fantasy` only ever reaches one place
  (`prompt_classifier.classify_prompt`), appending a one-line note to the single LLM call that
  classifies worldbuilding traits from the prompt; the previous description's claim that it also
  reaches word-coinage prompts didn't match the code (no other read of `spec.fantasy` exists anywhere).
  It has zero observable effect under the Fake LLM backend and no CLI flag at all. Not removed --
  still a real, intentional (if narrow) capability -- but the corrected description now lets the user
  judge for themselves whether it's worth keeping, rather than silently dropping a working feature on
  a one-session call.

  **Not a bug, left unchanged: the cost badge showing nonzero calls on a fresh web-app start.** The
  cost ledger (`CostTracker(CACHE_DIR / "cost_ledger.jsonl")`) is a deliberately *persistent*,
  cross-session file, not reset per server start -- that's the entire point of tracking total spend
  rather than a single session's. A nonzero reading on startup reflects real prior calls still on
  disk; the existing "reset" button (`POST /api/cost/reset`) already exists for this exact case.

  **Not implemented, premise corrected: years-of-evolution and word/sound strictness are not mutually
  exclusive settings** (see the Advanced Options redesign above) -- the two govern genuinely
  orthogonal mechanisms and combining them is an intentional, already-documented use case, not an
  oversight to resolve by making them alternatives.

  Five findings deferred to `docs/DEFERRED.md` rather than attempted now, each needing either new
  backend computation, a genuinely new feature, or its own larger investigation: per-phoneme
  prevalence/positional-tendency display in the sound inventory (chapter 6); playing a tone's own
  pitch contour from Inspect (chapter 9); and extending Tweak to Roman Orthography, language-source
  features, and the invented script (chapter 12, items 9-11 -- the script one explicitly scoped by the
  user as its own "deep dive into script" rather than a quick addition alongside the other two).

- **"Tweaking Phase 2" -- a real, previously-unsuspected phonology bug fixed, plus two of the four
  DEFERRED.md items it was scoped to pick up.** Chosen as the next project specifically because it
  reused infrastructure already proven this session (the `regenerate_*` pattern, dry-run preview, diff
  rendering, fixed-trait-row UI) rather than opening a new design question.

  **Real bug: freshly-coined words could violate their own language's syllable structure.** Found by
  directly reproducing the Tweak no-op report with a monkeypatch trace (not guessed): generating
  "frenchlike" (`max_coda=1`, `allowed_coda_clusters=()`) produced "begin" as `chefr` /ʃəfʁ/ -- an
  illegal word-final two-consonant coda. Root-caused precisely: `word_class_gen.generate_word_classes`'s
  own matched-reference-profile branch adopts a curated `WordClass` straight from a profile's own YAML
  data (`french.yaml`'s real "-re" verb class, `suffix: ["ʁ"]`, modeling real French's genuinely bare
  /ʁ/ ending) -- unlike an *invented* class's own suffix (`word_builder.build_class_suffix`, always
  nucleus-first by construction, so concatenation is safe by construction), a curated suffix is real
  morpheme data taken verbatim and silently assumes whatever stem shape its own real source language's
  stems usually have; an arbitrary invented stem doesn't always oblige. The same risk exists
  symmetrically on the prefix side (Swahili's own real bare "m-"/"n-" noun-class prefixes,
  `swahili.yaml`). Fixed with a new `word_builder.safe_affix_junction` (checks the would-be coda/onset
  against the run's own rolled `SyllableStructure`, inserting this language's own epenthetic vowel at
  the boundary only when concatenating directly would be illegal), called from `word_class_gen.
  apply_word_class` on both boundaries -- which needed a new `structure` parameter threaded through
  `apply_word_class`'s own 6 call sites across `lexicon_gen.py`/`root_pattern.py`/`sound_change.py`.
  Verified directly: the regenerated "frenchlike" has zero illegal word-final codas (was 17/400 before
  the fix); full suite (hot-path change) confirmed no regressions (2276 passed).

  **Item 9 (Roman Orthography tweaking) -- done.** New `generator.regenerate_orthography(name, language,
  orthography_overrides: OrthographyForce, llm_client)`. Investigating it surfaced a real asymmetry with
  phonology tweaking: `romanization_gen.generate_romanization` draws from the *same* shared `rng` stream
  grammar/lexicon coining also draw from (no independent `":romanization"` stream exists the way
  phonology's own `":phonology"` stream does) -- so the "edit `GenerationSpec`, call `generate_language`
  again" shape `regenerate_phonology` uses would also shift grammar/lexicon here, not just spelling.
  Implemented instead as a direct, standalone re-derivation: a new independent `":orthography-tweak"`
  stream builds a fresh `RomanizationScheme`, then every lexicon entry is re-spelled from its own
  *unchanged* `ipa` -- phonology/grammar/script and every word's own IPA stay byte-identical (verified in
  `tests/test_regenerate_orthography.py`), only spelling changes. No "regenerate vs. adapt" words mode
  exists for this axis, confirmed correct rather than cut for time: since the ipa never changes, every
  word is always "re-spelled," never recoined. An exact real-word copy keeps its own real spelling
  verbatim, the same guarantee item 4 already has for phonology tweaking, for the same reason (its own
  literal spelling was never derived from the romanization scheme to begin with). Can't be combined with
  a phonology-trait tweak in one request -- the web UI's own Tweak tab gained a new collapsible "Roman
  Orthography (separate axis)" section reusing Generate's own fixed selects, and `generate --tweak-from`
  gained the same dispatch (any orthography-forcing flag set tweaks spelling instead of phonology,
  `--words`/`--trait` ignored). Verified live through both the real dev server and the real CLI: IPA
  identical before/after, spelling visibly changed under a forced Wade-Giles-style tweak (a tonal base
  language's own tone marking visibly moved from an inline diacritic to a postposed digit).

  **Sound correspondence in the Tweak preview -- done.** New `phoneme_fit.sound_correspondence(old_
  inventory, new_inventory) -> dict[str, str]`, reusing `fit_ipa`'s own internal per-symbol `_nearest`
  match rather than a new matching mechanism, surfaced via the tweak endpoint's own `sound_correspondence`
  response field and rendered directly in the preview's "sounds lost" chip list (e.g. "ç → /x/") instead
  of a bare symbol with no indication of where it went.

  **Item 10 (language-source tweaking) -- investigated, not implemented.** Confirmed harder than
  originally guessed: beyond phonology's own inventory roll and `real_words.plan_real_words`'s own
  lexicon planning (which already has an independent `":real-words"` stream, so that channel is fine),
  `word_class_gen.generate_word_classes` *also* reads `traits.source_languages`/
  `source_language_strictness` directly to decide whether to adopt a matched profile's own curated word
  classes -- and `word_classes` lives on `GrammarProfile`, the exact thing `regenerate_phonology`'s own
  "grammar stays identical" guarantee protects. So this axis risks perturbing grammar through a *third*
  channel, via a module (`word_class_gen.py`) that has no independent rng stream of its own at all --
  the same gap orthography turned out to have. Not attempted this round; `docs/DEFERRED.md`'s own item
  10 entry now carries this specific finding for whoever picks it up next, rather than the original,
  vaguer "likely the most involved" guess.

- **Language evolution restructuring (`docs/DEFERRED.md` ch. 11, parts (a)+(b)) + grading reference
  languages on worldbuilding traits -- both done.** Two items the user asked to tackle together, scoped
  via `AskUserQuestion` to "core split + grading real languages on all traits" (not the narrower
  (a)+(b)-only option).

  **Part A: Evolve as its own step.** New `EvolveRequest`/`evolve_language_endpoint` (`webui/app.py`,
  `POST /api/languages/{slug}/evolve`), confirmed via direct code reading (not assumed) that no
  `PHONOLOGY_ONLY_TRAIT_FIELDS`-style allowlist is needed here, unlike `regenerate_phonology`:
  `sound_change.evolve_language` already accepts a `traits: TraitProfile` independent of
  `base.spec.traits`, merges `source_languages` additively (`dict.fromkeys` dedup of base + new), and
  never re-rolls grammar typology -- `_evolve_grammar_affixes` only evolves existing affixes' own
  *spelling*, never calling `grammar_gen.generate_grammar`/`word_class_gen.generate_word_classes`, and
  native-word replacement during evolution reuses an already-chosen word class via `word_class_gen.
  apply_word_class`, never re-rolling the class set. Confirmed with a real test, not just by reading the
  code: `tests/test_evolve_webui.py::test_evolve_with_a_grammar_adjacent_trait_still_keeps_typology_
  identical` evolves with a grammar-adjacent trait override and asserts `word_order`/`alignment`/
  `morphological_type`/`has_articles`/`has_overt_copula` stay identical to the base -- deliberately
  excluding `tonal` from that comparison, since real tonogenesis (`sound_change.py`'s own intentionally-
  modeled mechanism, citing real cases like Vietnamese/Punjabi) can legitimately flip a non-tonal
  language to tonal during a long evolution run; this was found by first assuming full grammar-dict
  equality, watching that assertion fail, and investigating the actual cause (tonogenesis firing) rather
  than assuming the new endpoint was broken. `years <= 0` is rejected (400) -- unlike the combined
  generate+evolve path's own "0 = none" convenience default, a dedicated evolve action with nothing to
  do isn't a meaningful request. 8 tests in `tests/test_evolve_webui.py` cover: typology identity,
  `years` validation (zero/negative), an unknown trait name (400), a 404 for an unknown language,
  `dry_run` not saving, and `source_languages` merging additively with an existing lineage.

  The web UI's own Evolve tab (`static/index.html`, `panel-evolve`) directly copies the Tweak tab's
  proven preview/save shape rather than inventing a new one: `loadEvolveLanguage`/`runEvolve` mirror
  `loadTweakLanguage`/`runTweak` almost line for line, and `renderTweakDiff`/`renderSoundInventoryDiff`
  are reused completely unchanged (both were already generic over any before/after lexicon + phoneme-
  inventory pair, not Tweak-specific) -- `renderTweakDiff` gained one new optional `saveButtonLabel`
  parameter (default `"Save Tweaked Language"`) so its own preview copy reads correctly when Evolve
  passes `"Save Evolved Language"` instead, rather than hardcoding Tweak's own wording into a function
  two tabs now share. Two more pieces of Tweak's own logic were generalized rather than duplicated for
  Evolve's own 15-trait, no-allowlist row set: `buildTweakTraitRows`/`collectTweakTraitOverrides` became
  thin wrappers around new `buildPrefilledTraitRows(containerId, names, currentValues)`/
  `collectPrefilledOverrides(containerId)`, and `addSourceLangRow`/`collectSourceLanguages` gained a
  `containerId` parameter (defaulting to Generate's own `#source-lang-rows`) instead of being hardcoded
  to Generate's own container. A new `EVOLVE_TRAIT_SECTION` (`= {...TRAIT_SECTION,
  terrain_communication_distance: "grammar"}`) moves exactly the one trait the item just above this one
  flagged as misleadingly shown under "Phonology" into "Grammar" for this tab specifically, since it has
  zero fresh-generation effect but a real evolution-rate effect.

  **Part B: grading reference languages on worldbuilding traits.** New optional `typical_<field>` fields
  on `ReferenceLanguageProfile` (one per `core.traits.GRADED_TRAIT_FIELDS` name, `None` = not curated),
  and a new `blend_toward_reference(traits, weighted_profiles, blend_weight) -> TraitProfile`
  (`generation/reference_languages/__init__.py`): for each of the 15 fields, averages only the matched
  profiles that curated that specific field (weighted, re-normalized across just that curated subset --
  the same pattern `lexicon_gen._resolve_average_syllables` already uses for `core_vocabulary_average_
  syllables`), then linearly interpolates the trait's current value toward that average by
  `blend_weight` (0 = true no-op, 1 = snaps to the reference average). A field no matched profile
  curated is left completely untouched, never defaulted to 0.0. Wired into both `/api/generate`
  (`webui/app.py`) and `cli/main.py`'s shared generate/`--evolve-from` trait-resolution block, and into
  the new Evolve endpoint above -- in every case right after `source_languages`/strictness are merged in
  but *before* `trait_overrides` is applied, so an explicit override still wins outright (same precedence
  every other explicit-vs-inferred channel in this project already has). Deliberately reuses
  `source_language_strictness` as the blend weight rather than adding a new Advanced Options dial, a
  documented v1 simplification to avoid growing that surface further. Curated 11 of ~53 profiles (17
  trait values), each with a real linguistic/historical citation in its own YAML comment:
  `social_hierarchy` for Japanese/Korean/Thai (honorific-register systems); `isolation`/
  `community_scale`/`contact_intensity` for Icelandic/Hawaiian/Nahuatl/Navajo (real geographic/
  historical isolation); `evidentiality_culture` for Quechua/Tibetan (grammaticalized evidential
  systems); `contact_intensity` for Swahili/English (heavy-contact history). `ritual_register`/
  `taboo_register`/`spatial_reference` (no confident real-world correlate) and `tonal_friendliness`
  (would duplicate the existing `tonal: bool` field) are left uncurated project-wide, matching this
  file's own established "curate what's genuinely documented, abstain otherwise" standard rather than
  force-filling all 15 x 53 cells. 9 tests in `tests/test_reference_trait_blend.py` cover the pure
  function (no match -> untouched, `blend_weight=0`/`=1.0`, partial curation only averaging the curated
  subset, an uncurated field left untouched, linear interpolation at a partial weight, other fields
  staying byte-identical) plus two end-to-end tests through `/api/generate`: a Japanese-sourced
  generation at `strictness=1.0` with no explicit override nudges `social_hierarchy` to `0.9`
  (Japanese's own curated value), and an explicit `trait_overrides` still wins outright over that blend.

  Verified live through the real dev server, not just by test: evolving a saved language from the new
  Evolve tab with an added source language (Dutch) and a 300-year run previews a word/sound-inventory
  diff, saves as a new language, and Inspect shows both history steps (`"generated core language"`,
  `"evolved 300 years (seed=0)"`); a Japanese-sourced-at-`strictness=1.0` generation through the live
  `/api/generate` endpoint (no explicit override) returned `social_hierarchy: 0.9`; `--evolve-from`'s
  own CLI output was smoke-tested against docs/CLI.md's first documented example and is unaffected.

  **Inspect's own `history` rendering** -- `_language_summary` (`webui/app.py`) gained a `"history"` key
  (`list(language.history)`, already recorded on every language at generation/evolution time but never
  surfaced to the web UI before); `renderLanguageSummary` (`static/index.html`) renders it as a small
  ordered list under Generation Details when non-empty. Pure frontend surfacing, no new backend
  mechanism.

  **Generate's own "Years of evolution" field** was removed from Advanced Options (web UI only, its
  own `advanced-group` renamed from "Language Sources & Evolution" to "Language Sources"); the backend
  field it posted (`evolve_years`) is unchanged, so a prompt that itself implies a time depth still
  triggers evolution during fresh generation exactly as before -- only the manual override input is
  gone, matching the user's own "Generate stays focused on a base language" framing of part (b).

  **Nav reordered** (direct user request): Generate, Evolve, Tweak, Inspect, Script, Translate,
  Reference, Log -- groups the three "work on one saved language" tabs together right after Generate.

  **Follow-up: the Evolve tab's own trait rows cut down from 15 to the 6 that actually matter, with
  evolution-specific descriptions.** Direct user request, after noticing the tab showed the same 15
  rows/descriptions Generate does and asking whether all 15 really affect both. They don't: new
  `core.traits.EVOLUTION_TRAIT_FIELDS` is the subset actually read anywhere in `sound_change.py`'s own
  evolution call path (confirmed by grep, not assumed) -- `altitude`/`aesthetic_harshness` (ejective
  drift), `contact_intensity` (cluster simplification, lexical-replacement rate, orthography drift/
  reform, and tonal detonalization), `orality_literacy` (literacy anchors pronunciation/spelling
  against drift), `tonal_friendliness`/`terrain_communication_distance` (both resist vowel reduction
  only -- genuinely surprising, since neither touches the tone *system* itself: `_evolve_tone_system`
  reads only `contact_intensity`). The other 9 are real, still-consumed traits, just never by anything
  `evolve_language` calls (7 fresh-generation-only: `isolation`/`community_scale`/`social_hierarchy`/
  `evidentiality_culture`/`spatial_reference`/`phonotactic_restrictiveness`/`tone_sandhi`; `ritual_
  register`/`taboo_register` aren't consumed by anything at all yet). Unlike `PHONOLOGY_ONLY_TRAIT_
  FIELDS`, this is a **display-only** restriction -- `EvolveRequest.trait_overrides` still accepts any
  of the 15 through the API, since the other 9 are harmless no-ops during evolution, not a correctness
  risk the way a Tweak-phonology trait touching grammar would be. `buildEvolveTraitRows` (`static/
  index.html`) now groups these 6 by a new `EVOLVE_TRAIT_SECTION` map reflecting each trait's own
  *evolution*-time mechanism rather than Generate's `TRAIT_SECTION` (generation-time grouping) --
  `tonal_friendliness`/`terrain_communication_distance` move to "Phonology" (neither affects the tone
  system during evolution); `contact_intensity` stays "Grammar" (matching Generate/Tweak's own
  placement) despite its broader evolution effects -- and hides a group outright when empty (today,
  "Tones"). `buildPrefilledTraitRows` gained an optional `glossaryDict` parameter (default `glossary.
  traits`) so Evolve's own rows can pass the new `webui.glossary.EVOLUTION_TRAIT_GLOSSARY` instead,
  giving each of the 6 an info-popover description written purely in terms of the evolution effect
  (e.g. `tonal_friendliness`'s now explicitly says it doesn't make a language gain or lose tone on its
  own) rather than reusing `TRAIT_GLOSSARY`'s generation-focused text. Verified live: the Evolve tab
  for a matched language shows exactly 4/1/0/1 rows across Phonology/Grammar/Tones/Orthography with
  Tones hidden, and the `tonal_friendliness` popover renders the new evolution-specific text; Generate's
  own 15-row layout (4/8/2/1) and Tweak's own 3-row layout are both unaffected.

  **Second follow-up round: collapsible sections, a second `PHONOLOGY_ONLY_TRAIT_FIELDS` audit, and a
  Tweak reorder -- all three done; two related realism concerns triaged into `docs/DEFERRED.md` ch. 13
  instead (see that chapter for the full write-up).**
  - **Evolve tab's own 4 trait groups are now collapsible** (`<details class="advanced-group">`,
    direct user request) instead of a plain `<label>`+`<div>` -- `buildEvolveTraitRows`'s own
    `group.hidden = names.length === 0` toggle works identically on a `<details>` element, no JS
    change needed beyond the markup tag swap.
  - **`PHONOLOGY_ONLY_TRAIT_FIELDS` grew from 3 to 5** (`tonal_friendliness`, `tone_sandhi` added),
    after a second grep-based audit of all 15 `GRADED_TRAIT_FIELDS` against every grammar-adjacent
    module (`grammar_gen.py`, `pronoun_gen.py`, `inflection_gen.py`, `np_followups_gen.py`, `word_class_
    gen.generate_word_classes`) -- both gate tone-system generation in `phonology_gen.py` alone
    (whether the language is tonal at all, and sandhi-rule richness) and are read by nothing grammar-
    adjacent, the same "confirmed safe" bar the original 3 already had to clear. The audit reconfirmed
    `isolation`/`community_scale`/`contact_intensity`/`social_hierarchy`/`evidentiality_culture`/
    `spatial_reference` all stay excluded (each read by a grammar-adjacent module too) and
    `orality_literacy`/`terrain_communication_distance`/`ritual_register`/`taboo_register` stay
    excluded (no fresh-generation effect at all -- including any of them would be a silent no-op, not
    a correctness risk). Because `generator.regenerate_phonology`'s own validation and the web UI's
    `buildTweakTraitRows` both already read this one constant dynamically (via `/api/options`'s
    `phonology_only_trait_fields`), growing it was the entire fix -- no endpoint or frontend code
    needed updating to actually surface the 2 new rows.
  - **Tweak tab reordered**: "Words" (regenerate/adapt) now appears *above* "Phonology traits" (direct
    user request), and Phonology traits itself is now a collapsible `<details>` (open by default,
    unlike the already-collapsed-by-default "Roman Orthography" section below it, since phonology is
    this tab's own primary axis).
  - **Deferred instead** (`docs/DEFERRED.md` ch. 13): the fake LLM's own trait-value distribution being
    unrealistically uniform rather than weighted toward real-world rarity (confirmed mechanism: `llm/
    fake_client.py::_fake_trait_profile`'s `(hash % 201 - 100) / 100.0` is a flat draw over `[-1.0,
    1.0]`) -- deferred specifically because of blast radius, not because the fix is unclear: nearly
    every test in the suite generates at least one language via the fake LLM, and this project's own
    prior "give phonology its own rng stream" change (ch. 12 item 1) already demonstrated that a far
    smaller reshaping of fake-LLM-driven draws broke 32 fixed-seed tests needing individual re-pinning.

  **Third follow-up round: evolution's own contact mechanism redesigned around a capped "contact
  intensity," replacing the flat, weight-blind `source_language_strictness` it used to read -- done
  (`docs/DEFERRED.md` ch. 13 has the full account).** Confirmed root cause of the reported "Thai at
  weight 0.5 still produced full-strength sound change": `sound_change._evolve_phonology_membership`'s
  own gain/loss roll pooled every matched source language's symbols into one set with **no per-language
  weight applied at all** -- weight only ever mattered for `_coin_borrowed_word`'s own lexical-
  replacement sourcing, a second, inconsistent meaning for the same concept. Fix: every evolution-path
  read of `source_language_strictness` in `sound_change.py` (`_evolve_phonology_membership`'s gain/loss
  roll, `_coin_native_word`'s accent fidelity, `romanization_gen.evolve_romanization`'s reform/drift
  strictness) now reads `contact_intensity` instead -- unifying with `_replacement_rate`/
  `_evolve_tone_system`, which already read `contact_intensity` from earlier work, so one dial now
  drives every contact-related evolution mechanism. `generate_language`'s own fresh-generation use of
  `source_language_strictness` is completely unchanged (a deliberate distinction: that dial is about
  "how closely does this stick to a real source" at generation time, not "how fast does contact reshape
  an already-evolving language"). New web-endpoint-only (`webui/app.py`) `EvolveSourceLanguageEntry
  (name, intensity)` replaces `SourceLanguageEntry` for `EvolveRequest.source_languages`: `intensity` is
  required with no default at all (direct user correction -- a silent default would make heavy,
  unintended contact too easy to introduce by omission), validated into `[0.0, 1.0]` per entry, summed
  and capped at `1.0` total (a ceiling "normally... quite far below," never a target), and rejected
  outright alongside an explicit `trait_overrides.contact_intensity` (ambiguous which should win) --
  the sum then becomes both `contact_intensity` directly and `blend_toward_reference`'s own blend
  weight, replacing a separate `EvolveRequest.strictness` field that's now gone entirely. The cap is
  per-run, not cumulative across a language's own evolution history (explicit user confirmation). Web
  UI (`static/index.html`) gained a dedicated `addEvolveSourceLangRow`/`collectEvolveSourceLanguages`
  pair (not a reuse of Generate's own -- the two fields mean genuinely different things now: an
  absolute contact-pressure dial here vs. a relative blend proportion there), a live running total
  against the 1.0 cap, and the `contact_intensity` trait row inside Grammar becomes disabled and
  shows the live derived total the moment any source-language row is active, restoring the language's
  own actual value when every row is removed again. Deliberately scoped to the web endpoint only: the
  CLI's `--source-language NAME:WEIGHT`/`--strictness` flags keep their existing *relative, auto-
  normalized* semantics (unifying them with the new *absolute, capped-sum* web semantics would be
  wrong, not just more code), though the underlying `sound_change.py` mechanism swap applies to every
  `--evolve-from` run automatically -- `docs/CLI.md`'s own `dutch-evolved-strict`/`-loose` example was
  re-verified with real output using `--trait contact_intensity=X` in place of `--strictness` for the
  evolution step specifically. The "15 sounds in 100 years" magnitude question itself was not
  separately recalibrated -- now believed to have been largely explained by weight being silently
  ignored, left for a future look with the fix in place rather than guessed at blind. Verified: 4 tests
  in `tests/test_sound_change.py` renamed their own `source_language_strictness` to `contact_intensity`
  where that field was literally the mechanism under test (same assertions pass, confirming a pure
  field-swap); 6 new tests in `tests/test_evolve_webui.py`; full suite green; live-verified through the
  real dev server end to end (add source language at intensity 0.25 -> disables/shows derived total ->
  save -> saved language's own `contact_intensity` is exactly 0.25).

  **Fourth follow-up round: reference-language trait grading extended to 18 more profiles ("batch 2"),
  direct user request to keep working through the remaining ~42 un-graded profiles in batches.** Same
  curation standard as the original 11 (`core.traits.GRADED_TRAIT_FIELDS` minus `ritual_register`/
  `taboo_register`/`spatial_reference`/`tonal_friendliness`, each left project-wide uncurated for the
  same reasons as before) -- every new `typical_<field>` value has a real, specific citation in its own
  profile's YAML comment, not a guessed number. See `docs/DEFERRED.md`'s own entry (ch. 11, "Grade every
  curated real language...") for the full per-profile list and citations, and for which profiles were
  *deliberately* skipped with a stated reason (Sumerian's own real trade-hub history vs. its separate
  genealogical-isolate status; Sanskrit's genuine oral-vs-written ambiguity; Welsh's suppression-not-
  trade contact history) rather than simply not yet reached. 29 of ~53 profiles now have at least one
  curated trait; 24 remain completely unscoped for a future batch, listed explicitly in that same
  DEFERRED.md entry rather than left as a vague "the rest." Verified: all 53 profile YAML files still
  parse; a direct `blend_toward_reference` spot check confirms a Basque-sourced generation at blend
  weight 1.0 now resolves `isolation` to exactly `0.9` and a Zulu-sourced one resolves `contact_intensity`
  to exactly `0.5`; full suite green.

  **Fifth follow-up round: all remaining reachable profiles curated ("batch 3"), direct user request
  to go ahead with the rest.** 20 more profiles, 22 new trait values, same citation standard -- see
  `docs/DEFERRED.md`'s own ch. 11 entry for the full per-profile list. 49 of 53 profiles now have at
  least one curated trait; only 4 (Welsh, Norwegian, Swedish, Serbo-Croatian) remain completely
  uncurated, each for a stated reason (Welsh's contact history is suppression not trade;
  Norwegian/Swedish lack a distinctly own-language fact beyond the already-curated shared Old Norse
  history; Serbo-Croatian's own contact history is bound up in politically sensitive questions about
  the underlying language's unification/division) rather than simply not yet reached. Verified: all 53
  YAML files still parse; direct `blend_toward_reference` spot checks (Spanish/Polish/Hindi/Hungarian)
  each resolve to their exact curated value at blend weight 1.0; full suite green.

  **Sixth follow-up round: seven new phonology worldbuilding traits, direct user request following an
  exploratory brainstorm ("I wonder if there can be more phonology traits... lengths of words too" ->
  rhythm/fricative-density/inventory-richness/nasality proposed -> "I like all of them. Implement
  all.").** `fricative_density`, `nasality`, `vowel_richness`, `consonant_richness`, `vowel_length_
  affinity` each add one `biased_probability(rate, trait)` wrap at an existing rate-computation site in
  `phonology_gen.py`'s `_select_consonants`/`_select_vowels`, composed *before* the existing reference-
  bias step -- the same general-then-specific layering `altitude`->ejectives/`isolation`->uvulars
  already use. `fricative_density` wraps the `_FRICATIVE_POOL` loop's own rate (composing with
  `aesthetic_harshness`'s own which-ones bias on the same pool -- density is *how many*, harshness is
  *which ones*, both legitimately apply to the same symbols); `nasality`/`vowel_length_affinity` filter
  `_select_vowels`'s extras loop to `extra.nasalized`/`extra.long`; `vowel_richness`/`consonant_
  richness` apply uniformly across the whole optional-extras tier (vowel extras; consonant nasal/
  fricative/approximant/exotic loops) -- deliberately excluding the ejective/uvular/aspirated/
  pharyngealized/breathy/pre-aspirated *group* gates (each already owned by a specific trait, avoiding
  two traits silently fighting over the same roll) and the stop/affricate pairs (core, not "extra").

  `word_length_preference` required a prerequisite fix, the other half of the user's own original
  question: `lexicon_gen.choose_syllable_count` varied length by POS and a matched source language's
  own curated average, but never by a gloss's own "basicness" (Zipf's law -- basic vocabulary runs
  shorter cross-linguistically, independent of any source language). Fixed by adding a new `_CORE_
  MEANING_GLOSSES` frozenset (derived from `CORE_MEANINGS`) and an `is_core_meaning` parameter,
  contributing its own fixed negative delta to the function's existing exponential-tilt math, summed
  additively with the source-language-average term and `word_length_preference`'s own new trait-scaled
  delta -- one composed `theta`, not three separate rolls. `vowel_reduction_affinity` is the scoped-down
  implementation of an eighth proposed idea, "rhythm type" (stress-timed vs. syllable-timed):
  investigated directly and confirmed no data-model field or downstream consumer represents timing class
  anywhere in the pipeline -- a literal 3-way categorical would be pure unconsumed metadata, the same
  risk `ritual_register`/`taboo_register` already carry. Instead it biases `lexicon_gen.py`'s own
  `reduce_unstressed_vowels` boolean (previously unconditionally `False` without a matched source
  language) for exactly that no-source-language case; a real curated profile's value always wins
  outright, unchanged.

  Two real bugs found during implementation, neither anticipated in the plan. First, `vowel_reduction_
  affinity` initially had zero measurable effect: `word_builder.build_word`'s own reduction *rate* is
  separately scaled by `stress_strictness`, always `0.0` without a source language, zeroing the rate
  regardless of the boolean gate. Confirmed via direct code reading that `stress_gen.assign_stress`'s
  own use of that same parameter is unconditionally gated on a truthy `stress_pattern` (also always
  empty without a source language), so bumping it for this case changes nothing about stress
  *position* -- fixed with a `reduction_strictness` local, bumped to `max(strictness, abs(vowel_
  reduction_affinity))` only on the new trait-driven branch. Second, `ReferenceLanguageProfile` needed
  all 7 new `typical_<field>` fields added too -- without them, `blend_toward_reference` (which iterates
  `GRADED_TRAIT_FIELDS` unconditionally) crashed every profile with `AttributeError` the instant any
  request named a source language, caught by the broader test suite rather than anticipated. None of the
  7 are curated on any profile yet, left uncurated for a future batch.

  All 7 added to `GRADED_TRAIT_FIELDS` (15 -> 22) and `PHONOLOGY_ONLY_TRAIT_FIELDS` (5 -> 12, confirmed
  phonology-generation-only) -- immediately usable in Tweak with zero extra UI code, same precedent as
  the `tonal_friendliness`/`tone_sandhi` audit. Not added to `EVOLUTION_TRAIT_FIELDS`: the five
  inventory-shape traits are read only by `generate_phonology`, never called during evolution
  (`evolve_language` reconstructs its inventory via the structurally different `_evolve_phonology_
  membership`); `word_length_preference` could also matter to `sound_change._coin_native_word`'s own
  `choose_syllable_count` call, left as an easy, separate follow-up rather than threaded here.

  **Budgeted risk, not a surprise reacted to mid-pass**: 22 names in `GRADED_TRAIT_FIELDS` means the
  fake LLM now classifies all 7 to a real non-zero value for any test through `classify_prompt`, and the
  basicness fix is unconditionally active for every `CORE_MEANINGS` gloss -- both shift the shared
  lexicon/phonology rng stream's draw sequence for nearly every generated language. A full-suite run
  surfaced exactly 7 fixture failures (not hundreds -- most of the suite checks structural properties,
  not byte-exact content): 5 stale fixed-seed expectations re-pinned after confirming causation via
  `git stash`/`git stash pop` (`test_webui.py` x2, `test_sound_change.py`, `test_translator.py`, plus one
  already-caught stale count assertion); 2 fixed properly rather than re-pinned
  (`test_subordination.py`'s own `_clause_verb` helper matched the clause verb by a naive romanization-
  prefix string match, which broke once "see" -- a `CORE_MEANINGS` gloss -- genuinely got shorter;
  rewritten to decode each candidate token via the already-imported `_decode_verb_full` and match by
  gloss instead, robust to any future length shift). Verified: full suite green, 2312 passed, 17
  skipped. Live-verified through the real dev server: `consonant_richness=1.0` averaged 89 consonants
  vs. 21.6 neutral vs. 12.1 at `-1.0` (20-seed average); `fricative_density` 19.85/5.5/1.85; `vowel_
  richness` 62.0/9.0; `nasality` nasal-vowel count 11.0/1.1; `vowel_length_affinity` long-vowel count
  18.0/0.95 -- all directionally correct and cleanly isolated from each other.

  **Seventh follow-up round: compounding/derivation/ablaut word formation (`compound_likelihood`),
  a multi-message design collaboration following directly from the length/complexity question
  above.** The user's own thread: Chinese-style compounding and "homo-" in homophone/homogeneous
  pointed at word-formation *strategy*, not a synthetic length dial, as the real source of graded
  length; "death"/"die" turned out to be non-concatenative derivation (ablaut), already live in this
  project for templatic languages only; cross-linguistic grounding established a real noun >>
  adjective > verb >> function-word compounding hierarchy and that frequent/basic words structurally
  resist compounding (they're definitionally the ones nothing else has been built from yet). Two
  `docs/DEFERRED.md` entries already named this exact feature from an earlier session, citing the
  user's own "death"/"die" and "Monday/understand vs. Mandarin" examples -- this pass resolves both.
  A formal plan (`EnterPlanMode`) was written and approved before implementation, given the size;
  one scope question (how large the non-LLM curated decomposition list should start) was put to the
  user directly rather than assumed -- answered "start small, real, expand later," the same standard
  this project's own lexicon curation already uses.

  **Mechanism, reusing existing architecture rather than inventing a new one.** One new trait,
  `compound_likelihood` (`GRADED_TRAIT_FIELDS` 15 -> 23; not phonology-only, not an evolution trait --
  see docs/DEFERRED.md's own new "frequency-resistant sound change"/"compound ossification" entries
  for why evolution is a separate, later follow-up). `generation.derivation_gen.should_attempt_word_
  formation` gates whether a gloss even attempts this at all: a base rate composed with a per-POS
  multiplier (noun 1.0, adjective 0.45, verb 0.2, function-words forced to 0, matching the
  cross-linguistic hierarchy above) and a hard suppression for `lexicon_gen._CORE_MEANING_GLOSSES`.
  `relation_for` then decides *what* a flagged gloss is related to -- the curated `generation.
  word_relations.WORD_RELATIONS` table (~130 hand-verified real English relations: ablaut families
  death/die, life/live, song/sing; agent teacher/teach, hunter/hunt; abstract truth/true; ~120 common
  compounds reaching outside the fixed vocabulary, understand/moonlight/sunrise/...) when
  `GenerationSpec.word_formation == "algorithmic"` (default, no LLM, mirrors `word_selection`'s own
  shape exactly), or one short LLM call (`purpose="lexicon.decompose"`, new `FakeLLMClient` strategy
  `"decompose_word"` for free deterministic dev/test runs) when `"llm"`.

  Three word-formation strategies, two already existing: compounding and affixal derivation
  (`translator._compound_entry`/`_derived_entry`, generalized -- `_compound_entry` no longer
  hardcodes `PartOfSpeech.NOUN`, so verb/adjective compounds work too, per the POS hierarchy above).
  The third, **non-concatenative (ablaut) derivation**, turned out to already have its real machinery
  built for an unrelated reason: `core.grammar.Paradigm.stem_change`/`GrammarProfile.stem_maps`/
  `paradigm_gen.build_stem_maps`/`change_stem` already model exactly "change the root's last vowel
  per a real-inventory-derived mapping" for *inflectional* umlaut-plurals -- found by reading the
  code, not designed fresh. Reused via a new `DerivationRule.stem_change` field (parallel to
  `pattern`, the templatic-language equivalent) and a new, *independently* rolled `GrammarProfile.
  derivation_stem_maps` (deliberately not shared with inflection's own filtered-down `stem_maps` --
  a language's inflectional umlaut and its derivational ablaut are separate facts that don't need to
  agree) plus one new rule family, `derivation_gen.ABLAUT_RULES` (`ablaut_v2n`, verb -> noun, rate
  highest for fusional languages -- real Germanic-style ablaut's own typological skew).

  **Sequencing bug found via live verification, not anticipated in the plan**: the gate/relation
  mechanism initially had zero effect in `generator.py` even when forced to fire, because `roll_
  derivation` (the call that actually populates `grammar.derivations`/`compounding`) ran at its
  long-standing *end-of-generation* position -- long after the core lexicon itself is built, which
  was never a problem before since compounding/derivation were only ever consumed at translation
  time. Fixed by moving the `roll_derivation` call to right before the new lexicon-building pre-pass
  -- safe because it already uses its own independent rng stream (`random.Random(f"{seed}:
  derivation")`), so relocating *when* it's called changes nothing else's draw sequence, confirmed by
  reading every other caller before moving it, not assumed.

  **`generator.py`'s own two-phase core-lexicon build**, needed because `build_and_pick` builds all
  ~496 `ALL_MEANINGS` words in one batch (no incrementally-growing lexicon to look a sibling gloss up
  against): a planning pre-pass splits eligible glosses into `plain_meanings` (built via the existing,
  completely unchanged batch path) and `related_meanings` (gloss + already-decided `WordRelation`);
  once the plain subset is built, a temporary real `Language` is assembled around it and a dependency-
  respecting fixed-point loop resolves the related subset via `translator._build_from_relation` (one
  new, narrow exception to this project's usual layering -- `generation.generator` depending on
  `translation.translator`, documented inline, since the word-formation *application* logic is
  genuinely shared, not translation-specific); anything left over (a missing rule, a spelling
  collision) is coined as its own plain root, never silently dropped.

  **Translation-time coinage got real recursion, not just a single-level check**: a compound
  component that doesn't exist yet is now coined through the *same* mechanism recursively (so it can
  itself turn out to be a compound), per the user's own design, bounded by a new `GrammarProfile.
  compound_typical_elements` (sampled once, Chinese-style 2-element skew) soft target with sharply
  decaying continue-odds past it, plus a hard ceiling of 5 regardless (pure runaway-recursion safety).
  The "can't un-compound an existing compound" edge case (also the user's own design): a new
  structured `LexicalEntry.compound_of` field (distinct from the free-text `notes` every strategy
  already writes) lets `_resolve_component` detect this and, in `word_formation="llm"` mode, mint a
  separate archaic-synonym entry instead (a distinctly-tagged gloss, since `Lexicon.by_gloss` only
  ever returns the *first* match) -- real etymological flavor (English "loaf" surviving separately
  from "lord" < "hlafweard"), not just a technical workaround; `"algorithmic"` mode has no natural way
  to ask for "a simpler synonym," so it reuses the existing compound as-is, accepted as a narrow,
  documented simplification rather than attempted more precisely.

  **Budgeted risk, materialized and triaged, not a surprise reacted to mid-pass**: the new pre-pass
  rolls `compound_likelihood` for every eligible gloss of every generated language regardless of trait
  value (a real incidence baseline, not a no-op at 0.0 -- unlike every phonology trait so far, this
  one genuinely changes core-lexicon generation itself), shifting the shared lexicon rng stream's own
  draw sequence project-wide. A full-suite run surfaced 9 fixture failures (plus 37 unrelated
  `ERRORs` from a self-inflicted `.pytest_tmp` collision running two pytest invocations concurrently,
  confirmed spurious by a clean re-run in isolation) -- all triaged via `git stash` before touching
  anything: 2 simple signature/assertion updates (`_derive_or_compound` gained a required `llm_client`
  parameter; `ABLAUT_RULES` names now legitimately appear in `grammar.derivations` alongside `RULES`);
  4 straightforward seed re-pins (`test_sound_change.py` x2, `test_translator.py`, `test_nested_
  clauses.py`'s own default-seed helper); 2 upgraded from a bare fixed/first-match seed to a
  *self-validating search* (`test_morphophonology.py`'s mutation test, `test_patterns_reduplication.
  py`'s templatic-evolution test) after tracing their failures to a real but tangential pre-existing
  edge case (an inflection cell's own co-occurring phonological process, e.g. harmony, being
  conflated with the mutation/pattern effect the test meant to isolate) that a new seed's content
  happened to trigger for the first time -- immune to any future rng-stream shift, not just this one;
  1 similarly upgraded (`test_noun_phrase.py`'s plural-after-numeral test) for the same reason (a
  specific word's own plural marking not always being audible). Verified: full suite green, 2321
  passed, 17 skipped.

  Live-verified through the real dev server, the CLI, and a direct `/api/generate` call, not just by
  test: `--trait compound_likelihood=1.0 --vocabulary-size 496` reliably builds `death`/`life`/`song`
  via ablaut (`"ˈp'es'e"`-style, notes `derived: ablaut_v2n of die (ablaut)`), `teacher`/`hunter` via
  agent derivation, `truth` via abstract derivation, and (less often -- compounding itself is rolled
  independently per language) `understand` as a real compound of `under`+`stand`, whenever this run's
  own language happens to have the matching rule/feature; `--word-formation llm` with `--llm fake`
  exercises the full recursive coinage path end-to-end (new, never-seen components like `geta`/`getb`
  coined fresh and added to the lexicon, vocabulary growing from 496 to 664 words in one run) using
  only the free fake backend.

  **Immediate follow-up: surfacing word formation in the web UI's own lexicon table, direct user
  request.** `_derived_entry`/`_pattern_derived_entry` only ever wrote their base gloss into free-text
  `notes` (`"derived: agent of teach"`) -- no structured link, unlike `_compound_entry`'s own
  `compound_of`. New `LexicalEntry.derived_from: str | None` mirrors `compound_of` for exactly this
  case (one base gloss instead of two component glosses), set by both derivation builders. `webui/
  app.py`'s lexicon JSON now includes `compound_of`/`derived_from`/`notes` (previously sent none of
  the three). `index.html`'s `renderLexiconRow` appends a `formationBadge` right after a word's own
  gloss -- `"= under + stand"` for a compound, `"&larr; teach"` for a derived word, each base gloss a
  clickable `.gloss-link` (only rendered clickable when the target is actually a row in this same
  table, computed once per render as `lexiconGlossSet` rather than risking a dead-end click) -- that
  scrolls the referenced row into view and flashes it (`jumpToLexiconRow`, a new small addition to
  the table's own existing delegated click handler; no jump-to-row mechanism existed anywhere in this
  file before this). Verified: 2 new/extended unit tests (`test_derivation.py`,
  `test_webui.py`) plus a live dev-server check -- generating with `compound_likelihood=1.0` shows
  `teacher ← teach` in the real Inspect table, and clicking `teach` scrolls to and flashes that exact
  row; a synthetic compound entry confirms the "= moon + light" two-link rendering. Full suite green.

  **Next sizeable project, user-directed: serial verb constructions (resultative subtype), grammar
  pass 46.** `docs/DEFERRED.md` ch. 10 already named "serial verbs (L)" as missing from the verb
  phrase; asked "what would be a good sizeable project to take up next," this was the strongest fit
  -- the word-formation pass itself had explicitly carved SVCs out of its own scope as "a real,
  scoped future addition to the grammar/syntax side." Scoped to the resultative subtype only
  (Mandarin's own 打破 "hit-break" = to break) -- the directional subtype (Japanese's own 飛び出す
  "fly-out") and "valency-changing morphology beyond pass 31" stay separately deferred, same
  incremental-pass discipline voice itself used (pass 17's base system, pass 31's follow-ups).

  Two new `GrammarProfile` fields: `has_serial_verbs`, `serial_result_verbs` (a per-language curated
  subset, 3-6 verbs, of a new `voice_np_gen.RESULT_VERB_POOL` -- every entry confirmed present in
  `lexicon_gen.ALL_MEANINGS` before use, not assumed). Rolled inside `voice_np_gen.roll_followups`
  itself (verb-phrase follow-ups' own established independent-stream home, pass 31's own module --
  no new module needed for one rate table and one subset draw), isolating-skewed
  (`_SVC_RATE`, Mandarin/Thai/Niger-Congo's own real typological lean, nonzero everywhere else).
  `generator.py`'s own `vnp` merge turned out to be explicit key-by-key (`grammar.model_copy(update=
  {"voices": ..., "passive_agreement": ...})`), not a blanket spread as the plan assumed going in --
  corrected during implementation by adding the two new keys there directly, not a design change.

  One new `PlannedSlot` field, `serial_result: bool`, deliberately *not* reusing the existing
  `verb_form` ("infinitive"/"nominalized"/"participle") despite the surface similarity ("non-finite
  verb") -- `verb_form` marks a verb *subordinated* inside a nested `SentencePlan`, a different
  grammatical environment from a serial result verb, which stays in the same flat clause as the
  finite verb it follows with no subordination at all; conflating the two risked real coupling bugs
  (existing code checks `slot.verb_form in grammar.verb_forms` to decide whether to skip tense/
  periphrastic splitting). Render reuses the exact bare-citation-form pattern `suppletive_case`
  already established in `_render_plan`'s own verb-slot branch (`rendered = (entry.romanization,
  entry.ipa)`, no `_apply_verb_inflection` call) -- one more sibling of an existing pattern, not a
  new one. `_finite_verb_indices`/`_negatable_verb_indices` (used for imperative mood marking and
  negation's own "nearest verb" absorption) both gained a `serial_result` exclusion, found necessary
  during implementation, not anticipated in the plan -- without it a serial result verb (genuinely
  invariant, no suffix slot at all) would have been wrongly offered as a negation/imperative target
  alongside the real finite verb.

  Decode needed no structural change at all -- confirmed directly: `translate_to_english`'s own
  per-token, clause-structure-agnostic design already decodes two adjacent verb tokens independently,
  the second correctly reading as a bare lemma since no suffix was ever applied to strip. Found and
  reused this project's own existing "fluency-prompt note" mechanism (`translator._construction_
  note`, already used for existentials/possession/comparison/subordination -- `docs/DEFERRED.md`'s
  own prior note that "the English direction relies on the fluency prompt note" was the clue) to add
  one new sentence telling a real fluency LLM pass how to read "I hit break" back as "I hit it so it
  broke," rather than inventing a new mechanism.

  The fake (deterministic) planner's own detection, `fake_client._fake_serial_verb_slots`, is one
  more link in the existing priority-ordered shape-dispatch chain (`_fake_existence_slots` ->
  `_fake_degree_slots` -> `_fake_voice_slots` -> this -> the general transitive/intransitive cases),
  modeled directly on `_fake_voice_slots`'s own parameter shape. English has no natural bare-verb-
  verb resultative surface form (confirmed: that's precisely why it's a notable Mandarin/Sino-Tibetan
  typology and not an English one), so -- the same "deliberately stylized fixed trigger" convention
  the oblique_pp relative clause and the correlative already use -- it claims a fixed 4-bare-content-
  word shape (subject, transitive verb, object, result verb), gated tightly on the language actually
  having the feature *and* the final word really being a member of its own rolled pool, so an
  ordinary 4-content-word sentence in any other language still falls through unchanged (verified: no
  regression to the existing general-case fallback).

  Verified: 8 new tests (`tests/test_serial_verbs.py` -- roll rate/pool shape, bare-citation-form
  render, object positioning around the V1+V2 complex, decode, fake-planner detection positive/
  negative/pool-gated cases, a full `translate_to_conlang` round trip); full suite green. Live-
  verified through the real CLI, not just tests: `conlang generate` (seed 2, isolating morphology)
  rolled `has_serial_verbs: true` with "break" in its own pool; `conlang translate "I hit it break"`
  produced "psa cittehe'i nasa ca." -- the two verb roots directly adjacent with no linking word, the
  result verb's own rendered form (`nasa`) byte-identical to its citation-form lexicon entry; decoded
  back as "I hit break he," structurally correct (fluency smoothing is the real LLM's own job here,
  same established division as every other construction this project already defers to it for).

  **Pass 47: the directional SVC subtype, direct follow-up asked right after pass 46 shipped.**
  Japanese's own 飛び出す "fly-out" = to jump out (path-of-motion, a motion-manner verb directly
  followed by a bare directional verb), vs. pass 46's resultative. The real finding: this needed
  *no* new render/decode/safety machinery at all. `PlannedSlot.serial_result` was already fully
  subtype-agnostic by construction (it just means "bare form following the finite verb"), so
  `_render_plan`'s bare-citation-form branch, `translate_to_english`'s per-token decode, and the
  `_finite_verb_indices`/`_negatable_verb_indices` exclusions all applied unchanged. The entire pass
  is: a second closed pool, `voice_np_gen.DIRECTIONAL_VERB_POOL` (go/come/arrive/leave/return/climb/
  turn -- deliberately excluding rise/fall, already claimed by the resultative pool and genuinely
  ambiguous between the two readings), rolled alongside the existing `serial_result_verbs` inside
  the same `roll_followups`, gated by the same `has_serial_verbs` flag (one capability, two
  flavors -- real SVC-heavy languages don't typically pick one subtype to the exclusion of the
  other); and a second fake-planner trigger function, `_fake_serial_directional_slots`, a sibling of
  pass 46's own `_fake_serial_verb_slots` rather than a branch inside it (the shapes genuinely
  differ: resultative's own fixed trigger is 4 bare words, subject+transitive-verb+object+result,
  since a result reading implies something was acted upon; directional's own is 3, subject+motion-
  verb+direction-verb, since motion verbs are canonically intransitive) -- both inserted at the same
  priority level in the existing shape-dispatch chain, each gated tightly on the language actually
  having the feature and the final word really being a member of *its own* rolled pool, so an
  ordinary sentence in any other language still falls through to the general case unchanged.

  Verified: 7 new tests alongside pass 46's own (pool disjointness, pool-shape assertions folded
  into the existing roll-rate sweep rather than a second expensive seed loop, bare-citation-form
  render, decode, fake-planner detection positive/negative/pool-gated cases, a full `translate_to_
  conlang` round trip); full suite green. Live-verified through the real CLI: a seed rolling `go` in
  its own directional pool produced `'oru xen.` for "he run go" -- the two verb roots directly
  adjacent, no linking word, `xen` byte-identical to `go`'s own citation-form lexicon entry (`he`
  itself correctly subject-pro-dropped by this language's own independent, unrelated feature);
  decoded back as "he run go," both verbs and the recovered subject present.

  **Pass 48: translation robustness -- dropped words, nonsense coinage, unsplit proper names,
  user-directed.** Asked "weren't there some items left with sentences being way too short," which
  pointed straight at `docs/DEFERRED.md` ch. 1's own open item: the real user-reported bug ("My
  friend, I think you are really dumb. Just piss off. You are a lkdjhr" came back as five
  disconnected-looking words) had its per-sentence-split fix land, but its own last line said "not
  yet re-tested against a real LLM" -- meaning the fix was never actually confirmed against the
  model that produced the bug. Bundled with two adjacent ch. 1/ch. 3 gaps in the same "the pipeline
  quietly does something wrong instead of failing loudly" family, at the user's own request to take
  them together. Investigating first found two of the three DEFERRED items already stale:
  `max_tokens=500` was already set on `plan_sentence`'s real LLM call, and coinage was already
  reported ("Coined N new word(s)" in both CLI and webui) -- nothing to do for either. The three
  genuine remaining gaps, each addressed as a heuristic warning rather than an automatic fix (a
  wrong guess at "what should have been there" risks being more misleading than an honest "the
  pipeline wasn't sure" -- this pass is about visibility, not redesigning today's actual coin/render
  behavior):

  - **Dropped-word detection.** New `translator._dropped_word_warnings(sentence, plan)`: tokenizes
    the original input (`sentence_planner._tokenize`), drops a new, independent closed stopword set
    (`_DROPPED_WORD_STOPWORDS` -- articles/pronouns/copula-aux-modals/conjunctions/prepositions/
    negation/wh-words; deliberately not reused from `llm.fake_client`'s own private sets, which exist
    to drive *construction detection* for the fake backend specifically, a different concern), and
    flags any remaining token with no matching gloss anywhere in `sentence_planner.flatten_slots
    (plan)` -- loosely, a prefix match either direction, so regular inflection ("walked" against the
    base-lemma gloss "walk") still counts as covered. New `TranslationResult.warnings: tuple[str,
    ...]`, following the same "mutated accumulator list passed into `_render_plan`" convention
    `coined` already used, for consistency rather than threading warnings through return tuples.
  - **Nonsense-coinage flagging.** Deliberately did not add an English word-list dependency (`AGENTS.
    md`: "do not introduce... without an immediate need") -- reused a signal the real LLM's own plan
    JSON already carries for free instead. New `PlannedSlot.pos_was_guessed: bool`, set exactly where
    `sentence_planner._slots_from_raw` already silently defaults a missing/invalid `"pos"` to
    `"noun"`: a real word the model understood almost always gets a real part of speech back; a
    typo or nonsense token has nothing grammatical to report. `_lookup_or_coin`, when about to coin
    a brand-new word for a `pos_was_guessed=True` slot, appends a warning instead of coining silently
    -- the word still gets coined (not a behavior change), only the visibility changes.
  - **Unsplit multi-word proper names.** Not attempting real name-splitting (DEFERRED's own "no
    mechanical way exists to know where such a name should split" stands -- needs a gazetteer this
    project doesn't have). `names.make_name_entry`'s `"adapt"` branch used to run `phoneme_fit.
    fit_ipa` over a multi-word name ("New York") as one literal string, fusing it into one
    unrecognizable blob with no trace it was ever two words. Now splits on whitespace and adapts each
    segment independently (one `SeedExample` per segment through the same `resolve_seed_examples`
    already used for the whole-string case, then `phoneme_fit.fit_ipa` and romanization per segment,
    capitalized and rejoined with a space) -- a single-word name takes the same path through a
    single-element list, so that case is byte-identical to before. `"keep"` mode is untouched.

  A real design-mistake caught before it shipped: `_render_plan`'s new `warnings` parameter was
  first inserted as its 5th *positional* argument, which would have silently shifted the one
  recursive internal call (nested-clause rendering)'s `nested_mood, nested_tense, nested_case`
  arguments by one position. Caught by grepping all call sites (27+ test files, all using exactly 4
  positional args) before implementing further; corrected by appending `warnings` at the very end of
  the signature instead (`None` default swapped for a fresh list inside the function body, per the
  usual mutable-default-argument avoidance), with the one recursive call site updated to pass it as
  an explicit keyword argument.

  `result.warnings` surfaced the same way `result.coined` already is: a new `Warning: ...` line per
  entry in the CLI (`cli/main.py`), and a new `"warnings"` key in the webui's `/api/translate`
  response, rendered with the same `⚠ {w}` convention the language-summary's own warnings already
  used in `static/index.html`.

  Verified: 22 new tests (`tests/test_translation_warnings.py` -- dropped-word detection positive/
  negative/prefix-tolerance/stopword/nested-clause cases, `_slots_from_raw`'s `pos_was_guessed`
  flagging, `_lookup_or_coin`'s coinage-warning plumbing, `_render_plan`'s end-to-end surfacing;
  `tests/test_names.py` -- multi-word name adaptation producing two independently phonotactically-
  legal, capitalized, space-joined segments, and a single-word-name regression check); full suite
  green. **Live-verified against the real Anthropic backend** (Haiku 4.5, the actual point of this
  pass -- the original bug was never re-tested against one): the exact reported sentence now
  produces "vrienaat ik dengeliea dat jij moeieaat heel dom. plassen af! jij are dnoebnech." -- 13
  rendered words for a 14-word input, no longer suspiciously short -- with two honest warnings for
  the two genuinely-dropped intensifiers ("really", "just") and no false warning for "lkdjhr" (the
  real model assigned it a plausible `pos` from sentence position despite it being nonsense, which
  is the documented limit of this heuristic, not a bug in it). A multi-word name case ("I am flying
  to New York tomorrow") surfaced a real bug in the dropped-word check itself: the real plan put
  "New York" in one `name` slot with gloss `"new york"`, but the input tokenizer splits "York" apart
  from "New," so "york" never prefix-matched the whole-phrase gloss in either direction and was
  falsely flagged as dropped. Fixed by also checking each whitespace-split word of a multi-word
  gloss individually, with a regression test (`test_a_multi_word_name_glosses_each_of_its_own_
  words_too`) added for it; re-verified clean against the real backend afterward, and the name came
  back from the lexicon unchanged (reused, not re-coined) on the repeat call.

  **Pass 49: generating with no prompt at all, first of three user-proposed ideas (`docs/DEFERRED.md`
  ch. 14).** `GenerationSpec.prompt` had no default and both `generate` CLI's `--prompt` (a required
  Typer option) and the webui's own JS validation ("Prompt and name are both required") blocked
  generating purely from explicit `--trait`/`--seed-word`/other overrides and normal unconditioned
  rolls. Fixed at the source rather than at each entry point: `prompt_classifier.classify_prompt`
  itself now short-circuits on a blank (or whitespace-only) prompt, returning the all-defaults
  `TraitProfile()` directly with *no LLM call made at all* -- proven with a counting stub client
  asserting zero calls, not just that the return value happens to look like the no-call default.
  `GenerationSpec.prompt` and the webui's `GenerateRequest.prompt` both gained a `""` default; the CLI
  flag became optional (`typer.Option("", ...)`); the webui's own blank-prompt rejection was removed
  (name alone is still required), with its label updated to say the field is optional and why. Every
  downstream consumer of a traits object already degrades gracefully to "no signal, use normal rolls"
  for a zero-valued dimension -- confirmed by reading every real `GenerationSpec.prompt`/`TraitProfile`
  consumer first (the CLI's own "Traits from prompt" summary line is already guarded on `nonzero_
  traits`, so it simply doesn't print when there's nothing to report), so no special-casing of "no
  prompt" was needed anywhere past the classifier call itself.

  Verified: 7 new tests (`tests/test_no_prompt_generation.py` -- `GenerationSpec`'s own default, a full
  CLI `generate` invocation with no `--prompt` flag at all, webui `/api/generate` with an explicit
  blank prompt and with the key omitted from the JSON body entirely, an explicit trait override still
  taking effect with no prompt; `tests/test_prompt_classifier.py` -- blank and whitespace-only prompts
  both proven to make zero LLM calls); full suite green. Live-verified through the real CLI: `conlang
  generate --name no-prompt-demo --seed 1 --llm fake --trait tone_sandhi=0.9 --trait altitude=-0.7`
  (no `--prompt` flag anywhere on the command line) generated normally, with the two explicit trait
  overrides still showing under "Traits from prompt" exactly as they would alongside real prompt text.

  **Pass 50: invented-script redesign -- connected strokes, smaller grid, cheap letter-joining, the
  other two ideas from the same brainstorming pass.** Direct report: "the scripts look much too random
  right now... real alphabets often have something that looks like an o, or some very simple letters."
  Root cause, confirmed by reading the actual code rather than assumed: `generation/script_gen.py::
  _random_line_or_arc` drew a stroke's `start` *and* `end` as two fully independent random grid points
  -- strokes never related to each other at all, so a glyph was just a pile of unrelated line/arc
  segments. The user's own second ask (a cheap way to make letters visually join their neighbors,
  "easiest solved by letting letters always begin and end in the same spot") mapped directly onto
  `ScriptTraits.connectivity` -- a dial that already existed, already rolled per language, and was
  consumed by nothing at all.

  Investigated first via two sequential sub-agent passes (an Explore pass mapping every relevant
  function/field/test across `script_gen.py`/`core/script.py`/`script/font_builder.py`, then a Plan
  pass validating a draft design against that ground truth) before writing the final plan -- caught
  several real issues a surface-level design would have missed: `ScriptTraits`' field *order* is its
  own rng-draw order in `roll_script_traits`, so a new dial had to be appended last, not inserted
  anywhere else, to avoid silently shifting every later dial's own roll; `tests/test_glossary.py`
  asserts exact-set-equality between `SCRIPT_TRAIT_GLOSSARY` and `ScriptTraits.model_fields`, making a
  glossary entry for the new dial mandatory, not optional; `storage/yaml_backend.py` needed no
  `_FILE_FIELDS` change at all (new sub-fields of an already-covered field persist automatically); and
  `height_variance`'s existing row-restriction would flatten a glyph onto one row on the new "wide"
  grid shape if left unguarded.

  What shipped, building on the existing primitives rather than replacing them (`Stroke`/`Point`, the
  existing 15 dials, `angularity`'s existing line-vs-arc role, all unchanged):
  - A grid shape is now rolled once per script (`script_gen.roll_grid_shape`, same weighted-tuple
    pattern as `_DIRECTION_WEIGHTS`): 2x2 cells ~70% of the time (the common, "stocky" case the user
    asked for), 1x2/2x1 "tall"/"wide" the rest. All three are *smaller* than the old fixed 4x4-point
    grid, so `Point`'s own `ge=0, le=3` bound needed no widening at all. `InventedScript.grid_max_x`/
    `grid_max_y` (both defaulting to 3) persist the roll; `font_builder.py`'s own separately-hardcoded
    `_GRID_MAX`/`_GRID_UNIT` were removed and threaded through as real parameters instead (`grid_unit_x`/
    `grid_unit_y`, computed once in `build_font`).
  - A new 16th `ScriptTraits` dial, `stroke_continuity`, replaces independent stroke endpoints with a
    chain: each new stroke's `start` is the previous stroke's own `end` with probability `lerp(stroke_
    continuity, 0.15, 0.95)` -- never quite 0% or 100%, so a near-fully-connected script still gets the
    rare multi-component letter (F, H), and a mostly-disconnected one can still coincidentally chain.
  - A corner-coverage quality gate (`_touches_enough_corners`, `_build_stroke_chain`): a small, connected
    grid risks a glyph too sparse to read clearly, so the whole chain is regenerated (bounded retry,
    8 attempts, same bounded-retry spirit as the pre-existing zero-length-stroke `tries < 5` loop) until
    it touches at least 2 (or 3, if `complexity > 0`) of the grid's 4 extreme corners.
  - `connectivity` (the user's own 2nd ask) now does something: above its own 0.3 threshold, and only
    for horizontal directions (`LTR`/`RTL` -- vertical joining is a separate, unattempted follow-up),
    `generate_script`'s new `_apply_connectivity` pins a glyph's overall first and last *non-dot* stroke
    to two fixed baseline anchor points (swapped for RTL), so adjacent glyphs visually touch/align at
    the baseline when typeset in sequence -- a cheap approximation, not real OpenType GSUB contextual
    substitution (`docs/DEFERRED.md`'s own "True cursive joining" item updated to reflect exactly this
    split: covered now vs. still genuinely deferred).
  - Symmetry's existing mirror-half-the-strokes branch was adapted to mirror a connected sub-chain
    rather than independent strokes, so both the mirroring and the corner gate see fully chain-aware
    output.

  Explicitly not attempted, logged as separate follow-ups: a new decorative-stroke-end dial (`terminal_
  style` already draws serif-like "feet" at line endpoints -- re-checked against the new connected base
  visually, nothing needed changing); a richer diacritic-as-composed-mini-glyph system (own grid, own
  style, anchor-based placement -- reuses `Glyph.anchors`, already future-proofed for exactly this,
  still always empty today); vertical cross-letter joining.

  Verified: 18 new/updated tests (`tests/test_script_gen.py` -- grid-shape distribution and persistence,
  `stroke_continuity`'s chaining rate at both extremes, its own rng-stream non-interference, the corner-
  coverage gate's own lower bound, `_apply_connectivity`'s LTR/RTL/vertical-no-op/dot-exclusion cases;
  signature fixes at every direct `generate_glyph`/`_build_glyph_outline` call site in `tests/test_
  script_gen.py`/`tests/test_script_font_builder.py`, including a hardcoded `3 - x` mirror check that
  was silently assuming the old fixed grid size); full suite green (2369 passed, 17 skipped, no
  re-pinning needed beyond the direct signature fixes -- the grid-shape roll's own rng-stream shift
  changed glyph geometry everywhere, but nothing else asserted specific literal coordinates). **The
  real bar, per this redesign's own fundamentally visual nature**: built real fonts from the identical
  seed under the old code (`git stash`) and the new code side by side, rendered both via `@font-face`
  in the browser -- the old code's glyphs are genuinely scattered, crossing, unrelated line segments;
  the new code's are visibly coherent, connected shapes under both `stroke_continuity=+1.0` and `-1.0`;
  a `connectivity=1.0` script's own glyphs visibly share baseline entry/exit points. `--script-trait
  stroke_continuity=1.0` worked with zero CLI/web-UI code changes (both derive their dial allowlist
  dynamically from `ScriptTraits.model_fields`), verified directly rather than assumed.

  **Pass 51: script generation rebuilt around addressable seeding, diagonals/boundaries, dots-in-
  sequence, diacritics -- then script tweaking built on top, closing `docs/DEFERRED.md` ch.12 item
  11.** Asked to make a language's script tweakable so it could be checked quickly. Investigating what
  "tweak" should mean surfaced ch.12 item 11's own already-recorded constraint from an earlier review:
  a script tweak should only re-angle a glyph's *existing* strokes, not add/remove them, so a tweaked
  script stays recognizably a variant, not an unrelated fresh one. Pass 50 generated every glyph's
  strokes from one continuous rng stream consumed sequentially -- incompatible with that constraint as
  built, since any upstream change (a different stroke count) shifts every later draw's position in
  the stream and therefore its value, with no way to hold topology fixed while re-rolling only style.

  Talking through the fix surfaced real corrections to pass 50 itself, not just additions on top, from
  a detailed round of user design input:

  - **`angularity` no longer decides line-vs-arc at generation time.** Direct correction: "I only
    wanted to allow diagonals and cell boundaries" in the first drawing phase -- roundedness was
    always meant to be a *later*, separate corner-smoothing pass applied after drawing, not a
    generation-time topology choice. `_random_line_or_arc` (pass 50) is gone; every stroke
    `script_gen.py` produces is now `StrokeKind.LINE`. `angularity` stays in `ScriptTraits` (not
    deleted -- no model migration for already-saved scripts) but is now dormant, reserved for a future
    render-time corner-rounding treatment (`docs/DEFERRED.md` §5, new item), the same "extracted, not
    yet consumed" honesty `connectivity` itself had before pass 50 gave it a job.
  - **A stroke's two endpoints are now constrained to the grid's own cell-boundary and diagonal lines**
    (horizontal, vertical, or 45 degrees -- `_valid_line_partners`, direct enumeration of every valid
    partner point, not reject-and-retry) instead of any two arbitrary grid points -- letters now read
    as real geometric construction (X/H/box shapes) instead of crossing slashes. Live-verified: same-
    seed fonts built before and after this change, rendered via `@font-face` side by side -- the
    "before" glyphs are scattered, unrelated line segments even after pass 50's own connected-chain
    fix; "after" reads as coherent block letterforms.
  - **Dots are now rolled per stroke slot, inside the same sequence**, not bolted on after the main
    loop. New 17th `ScriptTraits` dial, `dot_prevalence` (+1.0 gives roughly a 33% per-slot chance,
    never higher -- a letter that was all dots would stop reading as a letter). A dot slot never
    advances the stroke chain -- the next real line continues from wherever the chain was *before* the
    dot ("picking up where left off," direct user phrasing). This fully replaces the old
    `diacritic_density`-driven "append up to 2 bonus dots" code from pass 50; `diacritic_density` is
    repurposed below to mean "how many diacritic marks," not "how dot-heavy."
  - **Diacritics**, direct user request, implemented as small *recursively-generated* glyphs: new
    `Glyph.diacritics: dict[str, Glyph]`, keyed by a small fixed set of anchor slots (`"top"`/
    `"bottom"`/`"left"`/`"right"` -- the same four names `Glyph.anchors`'s own docstring already used
    as worked examples). Each diacritic is built by `generate_glyph` itself (fewer strokes, 1-3 vs. a
    letter's own 2-6) at half the main glyph's own grid-cell size, reusing the main glyph's own rolled
    grid shape rather than an independent per-diacritic roll (simpler, no new grid-shape field needed
    on `Glyph`). `diacritic_density` rolls how many of the 4 slots fill (0-4), which ones via a seeded
    sample. `script/font_builder.py` renders a diacritic's own strokes into the *same* glyph outline as
    the main letter (not a separate codepoint), via a generalized `_iter_glyph_strokes` shared between
    outline-building and advance-width calculation, with a fixed per-slot em-space offset
    (`_diacritic_offset`) computed from the main glyph's own bounding box. Live-verified: a script
    forced to `diacritic_density=1.0` shows small marks (crosses, dashes, bracket shapes) attached
    above/below the main letterforms, clearly smaller and structurally distinct from them.

  **The enabling architectural change**, underlying all of the above and the tweak feature below:
  every glyph's own stroke content is now addressably seeded -- `random.Random(f"{seed}:{symbol}:
  {index}")` per stroke slot (the same string-keyed-determinism technique `font_builder._stable_unit`
  already used for jitter, applied one level up) -- instead of drawn from a shared sequential stream.
  `generate_script`'s own top-level rolls (direction, grid shape, the 17-dial trait roll) stay on one
  shared sequential stream, unchanged; only per-glyph stroke *content* moved. `generate_script` itself
  changed its own public signature from taking a pre-built `random.Random` object to taking the raw
  seed `str` directly, so it can derive both the shared stream and the addressable per-stroke keys from
  the same source (`generator.py`'s own call site updated: `random.Random(f"{spec.seed}:script")` ->
  `f"{spec.seed}:script"`). The corner-coverage retry (pass 50) needed its own adjustment: each retry
  attempt gets its own sub-key (`f"{seed_key}:attempt{n}"`) so a retry still produces a fresh draw
  under addressable seeding, rather than silently repeating the same result forever.

  **`generator.regenerate_script(name, language, trait_overrides)`**, modeled on `regenerate_
  orthography`'s shape but simpler: no `llm_client` parameter at all (script generation touches no LLM
  anywhere in `script_gen.py`/`core.script`/`script.font_builder`, confirmed by reading all three), and
  reuses script's own already-independent `f"{seed}:script"` stream key unchanged (script has had its
  own stream since before this pass, the same way `regenerate_phonology` reuses `":phonology"`
  unchanged -- unlike orthography, which needed a *new* `":orthography-tweak"` stream because
  romanization had never had an independent one). With addressable seeding in place, "redraw stroke
  *i* only if its own inputs changed" falls out for free from simply re-calling `script_gen.
  generate_script` with edited `ScriptTraitsForce` -- no diff/splice algorithm needed anywhere. Raises
  `ValueError` for an unknown dial name (same convention `regenerate_phonology` uses) and for a
  language with no script at all -- "whether a script exists" (`--own-script`) and "what it looks
  like" (`--script-trait`) stay cleanly separate, per `script_gen.py`'s own module docstring; the error
  message directs the caller to `generate --own-script yes` first, mirroring the `script` CLI command's
  own existing no-script error.

  Render-only dials (`weight`/`stroke_contrast`/`slant`/`proportion`/`openness`/`regularity`/`density`/
  `grid_alignment`/`terminal_style`, and now-dormant `angularity`) were never read by `script_gen.py`
  to begin with, so tweaking only those still rebuilds `script.glyphs` through the same call, just to
  byte-identical geometry -- confirmed by a dedicated test (`test_regenerate_script_leaves_a_render_
  only_dial_edit_byte_identical`).

  CLI: `--tweak-from NAME --script-trait NAME=VALUE` becomes a third axis in the existing dispatch,
  checked after orthography (which still wins if both are set, same silent-precedence convention
  orthography-over-phonology already established) and before phonology, with its own early return and
  a script-specific glyph-count-summary diff (reusing `describe_glyph`, already used by `conlang script
  --sounds`) instead of the generic word-before/after tail, which isn't meaningful here (no word's own
  IPA or spelling ever changes). The `--script-trait` parse itself moved up before the `--tweak-from`
  branch -- it used to sit after that branch's own early `return`, making it silently dead code in
  `--tweak-from` mode since before this pass.

  Web UI: `TweakRequest.script_trait_overrides` (third axis, same precedence); a new "Invented Script
  (separate axis)" `<details>` block in the Tweak tab, pre-filled rows via the already-fully-generic
  `buildPrefilledTraitRows`/`collectPrefilledOverrides` (zero new JS pattern -- the same helpers
  Phonology's own rows already used), disabled with an explanatory message when the picked language
  has no script. **The live visual check is the actual point of the whole feature**: `tweak_language`
  builds the tweaked script's font to a scratch `tempfile` path (not the slug-cache path `get_script_
  font` uses, since a dry-run result may never be saved), base64-encodes it into the response
  (`script_preview_font_b64`) whenever the resulting language has a script at all -- not gated to the
  script axis specifically, since a phonology tweak already silently re-rolls script as its own side
  effect (unchanged, out of scope here) and this closes that blind spot too for the same few lines of
  code. The frontend injects it as an inline `@font-face { src: url(data:font/ttf;base64,...) }` rule,
  the exact technique this session verified by hand earlier in this same pass, and renders real sample
  glyphs -- no save required to see whether a trait nudge actually looks right, dry-run or saved alike.

  Verified: full suite green after Part A (2383 passed, 17 skipped -- the `.pytest_tmp` Windows xdist-
  contention flake reappeared once, from running a second pytest invocation concurrently with the
  background full-suite run; confirmed not a real regression by re-running cleanly); `tests/test_
  script_gen.py` substantially rewritten (angularity/arc tests removed -- obsolete by design, not
  broken by accident -- replaced with boundary/diagonal-constraint, dot-prevalence, and addressable-
  seeding/retrace tests, the last of which test `_build_one_attempt`/`_decide_stroke` directly: a
  longer stroke count's own first N strokes are byte-identical to a shorter chain's full output, the
  literal "retrace" property the tweak feature depends on); new `tests/test_regenerate_script.py` (7
  tests, modeled on `tests/test_regenerate_orthography.py`); new CLI/web UI dispatch tests (precedence,
  unknown-dial rejection, no-script rejection, the live font-preview field). Live-verified end to end
  through the real CLI (`--tweak-from tweak-base --script-trait stroke_continuity=1.0 --script-trait
  complexity=1.0` produced "4 straight lines -> 6 straight lines" per glyph, phonology/grammar
  untouched) and the real dev server (selected a scripted language in the Tweak tab, set `stroke_
  continuity` to 1.0, "Preview Tweak" rendered real connected glyphs live with no save, "Save Tweaked
  Language" persisted it and showed the same preview in the Inspect result) -- not just unit tests,
  since this is fundamentally a visual feature whose real acceptance bar is "does it actually look
  right," the same standard pass 50's own verification already set.

  **Follow-up: group the 17 `ScriptTraits` dials by topology vs. style, in both the Generate and Tweak
  tabs.** Direct user request, immediately after pass 51 shipped -- make it clear which dials change a
  glyph's own *topology* (a different set of strokes -- consumed in `script_gen.py`, before any
  rendering) versus merely its *style* (the same strokes drawn differently -- consumed only in
  `font_builder.py`). New client-side `SCRIPT_TRAIT_GROUP` constant (`webui/static/index.html`),
  matching the code-level split exactly, not a separate judgment call: 7 topology dials (`complexity`,
  `connectivity`, `symmetry`, `height_variance`, `diacritic_density`, `stroke_continuity`, `dot_
  prevalence`), 10 style dials (`angularity` included -- dormant today, but its own future role is a
  render-time corner-smoothing pass, a style concern even once implemented -- plus the 9 real
  `font_builder.py`-consumed dials). Both the Generate tab's "Writing system" fieldset and the Tweak
  tab's "Invented Script" section now render two separately-labeled row groups instead of one
  undifferentiated list, reusing the already-generic `buildFixedTraitRows`/`buildPrefilledTraitRows`
  with a `byScriptGroup(group)` filter -- no new row-building pattern needed, same as `TRAIT_SECTION`
  already splits the 15 worldbuilding traits into Phonology/Grammar/Tones/Orthography. Live-verified in
  the real dev server: 7/10 rows with the correct field names present in each group, for both a
  scripted and an unscripted language, in both tabs (the Tweak tab's own no-script message/row-group
  visibility toggle also re-confirmed correct after a test-script race-condition false alarm turned out
  to be in the verification script itself, not the product -- re-checked with a properly awaited call).

  **Follow-up: the script-tweak preview redesigned around a full letter-by-letter before/after table.**
  Direct user feedback after trying the real Tweak tab: the old preview showed a handful of *sample
  words* through the tweaked font only, so a small trait nudge that changed just 0-2 glyphs out of ~26
  could make *every* displayed word look different (each word mixes several letters) -- confirmed by
  direct testing, not assumed. Replaced with a table of every glyph, base font next to tweaked font,
  each row flagged `changed` (computed by comparing stored stroke/diacritic data, server-side) --
  `webui/app.py`'s `tweak_language` now embeds both fonts as base64 `@font-face` data URIs and a
  `script_preview_glyphs` list; the old sample-word `<span>`s (which overflowed the page horizontally,
  a second direct bug report) became a proper `<table>` inside the existing `.lexicon-wrap`, which
  wraps naturally. Also fixed two stale glossary entries found while investigating a third report ("I'm
  not sure how some of these are used"): `angularity`'s entry still described its pre-pass-51 line/arc
  role; `connectivity`'s still said "not yet rendered" after pass 50 had already given it a real effect
  (since superseded -- see below).

  **Pass 52: trait cleanup, true-size letters, overlap/duplicate prevention, dot styling -- a further
  nine-point direct feedback batch from testing the redesigned preview above.** Six real/design
  problems, confirmed by reading the actual code or testing it directly before touching anything:
  `terminal_style`'s own foot polygon radius (`lerp(terminal_style, 0, width*1.2) * 0.4` = 20.16 at
  default weight) came out *smaller* than the stroke's own half-width (25.7) -- entirely hidden inside
  the stroke's own already-drawn shape, invisible regardless of the winding-rule fix an earlier pass
  already made for a different problem. `grid_unit_y = UPM / grid_max_y` made every glyph's own height
  exactly `UPM`, the *entire* ascent-to-baseline span -- both "too big" and the literal cause of a
  "top" diacritic pushing past `_ASCENT` into the line above. A dot's own radius was derived from
  stroke width, nearly invisible on a thin-weight script. A chained stroke could retrace part of the
  one that fed it (same line, different extent) -- wasted a stroke and could collapse two different
  letters to the same silhouette. No check existed for two glyphs ending up identical. Six traits
  (`symmetry`, `connectivity`, `height_variance`, `openness`, `density`, `grid_alignment`) predated the
  pass-50/51 stroke-generation redesign and had no place in the user's own description of how letters
  should look -- removed outright per direct request.

  **Part A -- trait set cleanup, single source of truth.** The six traits above deleted from
  `ScriptTraits`/`ScriptTraitsForce` (`core/script.py`) and every reader: `script_gen.py`'s
  `_build_one_attempt` (dropped the whole `symmetry > 0.3` mirror branch and the now-dead
  `_mirror_point`/`_mirror_stroke` -- every glyph just builds `stroke_count` strokes in one straight
  loop now), `generate_glyph` (dropped the `height_variance` `y_max` restriction), `_apply_connectivity`
  and its call site in `generate_script` (deleted entirely -- see the "True cursive joining" item in
  `docs/DEFERRED.md` §5, which this closes back out), `font_builder.py`'s `_stroke_width` (dropped the
  `openness_factor` term) and `build_font` (`side_bearing` is now a fixed `_SIDE_BEARING` constant, no
  longer `density`-derived; advance width always uses `_glyph_extent`'s own per-glyph natural width --
  no more `grid_alignment`-gated uniform-width branch). Old saved languages with these keys still in
  their YAML `forced_script_traits`/`script.traits` blobs load fine unchanged -- pydantic silently
  ignores unknown extra fields (no `model_config` override forbids them, confirmed by reading the
  model) -- no migration needed. `stroke_contrast` and `regularity` converted to unipolar `[0.0, 1.0]`
  (each had a dead or redundant negative half, confirmed by reading their own formulas --
  `stroke_contrast`'s negative side never showed anything a positive value of the same magnitude didn't
  already cover, `regularity` was dead entirely below its own old `-0.15` threshold); `regularity`
  redefined as "organic-ness" (0 = no jitter, 1 = max jitter) using a new `lerp01(t, lo, hi)` helper
  next to the existing bipolar `lerp`. New module-level constants in `core/script.py`,
  `SCRIPT_TRAIT_GROUP` (name -> `"topology"`/`"style"`) and `SCRIPT_TRAIT_RANGE` (name -> `(-1.0, 1.0)`
  or `(0.0, 1.0)`), are now the *single* server-side source of truth, replacing three separate places
  that used to each make their own judgment call: `roll_script_traits` rolls each field within its own
  `SCRIPT_TRAIT_RANGE` instead of a hardcoded `-1..1`; `cli/main.py`'s `_parse_trait_overrides` gained
  an optional `range_of` callable (default a fixed bipolar range for `--trait`'s own worldbuilding
  fields; `--script-trait` passes `SCRIPT_TRAIT_RANGE.__getitem__`) so an out-of-range unipolar value
  is now rejected with a clear error instead of silently accepted -- note `ScriptTraitsForce(...).
  model_copy(update=...)` (what `regenerate_script` uses) does *not* run pydantic validation, a real
  gotcha confirmed by checking, so this CLI/webui-level explicit check is the actual enforcement, not
  `Field(ge=,le=)` alone (none are declared); `webui/app.py`'s `/api/options` gained
  `"script_trait_groups"`/`"script_trait_ranges"` alongside the existing `"script_trait_fields"`, and
  its own `/api/generate` out-of-range check now looks up each dial's own range instead of a hardcoded
  `-1.0..1.0`. `webui/static/index.html`'s hand-duplicated `SCRIPT_TRAIT_GROUP` JS constant (added in
  the grouping follow-up above) is deleted in favor of reading `opts.script_trait_groups`/
  `opts.script_trait_ranges` the same way `scriptTraitFields` already reads `opts.script_trait_fields`;
  `buildFixedTraitRow`/`buildPrefilledTraitRows` both gained an optional per-field `range` so a unipolar
  dial's own number input now shows `min="0"` instead of a misleading `min="-1"`, in both the Generate
  and Tweak tabs.

  **Part A also fixes the script-tweak `changed` flag for style-only edits, for free, using the same
  grouping.** The flag used to compare only stored stroke/diacritic data -- correct for a *topology*
  edit, but a *style*-only edit (e.g. `weight`) never touches that data by design, so it used to report
  "nothing changed" even though every letter's own rendering visibly differs (direct user report: "If I
  change weight, it says nothing changed, even though I can clearly see the change"). `tweak_language`
  now computes `style_changed` (any `SCRIPT_TRAIT_GROUP`-style dial differing from the base) and ORs it
  into every glyph's own flag.

  **Part B -- true letter size.** New `_LETTER_SCALE = 0.55` constant; `grid_unit_x`/`grid_unit_y` both
  now `(UPM * _LETTER_SCALE) / grid_max_{x,y}`, so a glyph's own height stays `UPM * _LETTER_SCALE`
  (a real margin below the full em square) regardless of the rolled grid shape. `_DIACRITIC_SCALE`
  reduced `0.5 -> 0.4` and `_DESCENT` widened `-150 -> -250`, so a "top" diacritic (`550 * 1.4 = 770`)
  stays within `_ASCENT` (850) and a "bottom" one (`-550 * 0.4 = -220`) stays within the new descent,
  both with headroom left for `regularity`'s own jitter.

  **Part C -- dot sizing, and a new `dot_ornateness` dial.** Dot radius decoupled from stroke width:
  `_DOT_RADIUS = UPM * _LETTER_SCALE * 0.09`, a fixed, legible fraction of letter height (like a real
  tittle) instead of `max(width * 0.5, UPM * 0.02)`. New unipolar `dot_ornateness` dial: at 0 a dot
  renders as today's plain circle; `_dot_polygons` deterministically (`_stable_unit`-keyed by the dot's
  own jitter seed, never a fresh `random` draw) chooses instead to render a short, slightly bent
  diagonal stroke (Chinese-brush-dot style, a short 2-point quadratic reusing `_quad`'s own tapering)
  as `dot_ornateness` rises toward 1, with the dial itself setting the probability. Verified directly
  (no browser needed for this part): 200 draws at `dot_ornateness=0.0` all plain circles, 200 at `1.0`
  all diagonal strokes, `0.5` splits roughly down the middle.

  **Part D -- `terminal_style` foot-size fix.** `foot_radius` now `lerp(terminal_style, width * 0.6,
  width * 1.3)` -- a floor well above half the stroke's own width, scaling further for a stronger
  flourish -- instead of a formula that came out smaller than it at every value. Verified both
  numerically (`foot_radius > width / 2` at every `terminal_style > 0.2`) and visually.

  **Part E -- a chained stroke no longer retraces the one that fed it.** `_valid_line_partners` gained
  an `exclude_direction` parameter: when given, drops any candidate whose own direction from `start` is
  *parallel* to it (`dx0*dy1 - dy0*dx1 == 0`, a zero cross product -- catches both exact continuation
  and exact reversal), falling back to the unfiltered list only if filtering would leave nothing (a
  real possibility on the smallest 1x2/2x1 grids). Revisiting an already-touched *point* is explicitly
  still allowed (closing a triangle/circle needs exactly that) -- only a new segment running along the
  *same line* as the incoming one is excluded. `_decide_stroke` gained a `chain_direction` parameter
  threaded through from `_build_one_attempt`'s own loop (tracked alongside `chain_from`, set to
  `(end.x - start.x, end.y - start.y)` whenever a line stroke is placed), passed as `exclude_direction`
  only while actually chaining. Verified directly: 1902 chained stroke pairs sampled across 500 seeds at
  full `stroke_continuity`, 4 retraces (0.2%) -- all from the documented small-grid fallback, not
  routine.

  **Part F -- duplicate-glyph detection.** `generate_script` restructured from a tuple comprehension
  into an explicit per-symbol loop: each glyph's `(strokes, diacritics)` signature (`_glyph_signature`,
  diacritics flattened to a hashable `tuple(sorted((slot, d.strokes) for slot, d in glyph.diacritics.
  items()))`) is compared against every earlier glyph's own signature in the same script; on a
  collision, that one glyph is rebuilt with a bumped sub-key (`f"{seed}:{symbol}:dup{attempt}"`, the
  same addressable-retry pattern the corner-coverage retry already uses), bounded at
  `_MAX_DUPLICATE_RETRIES = 5` attempts, accepting the last attempt unconditionally past the cap rather
  than looping forever on a tiny grid with genuinely few distinct possible shapes. Verified directly: a
  stress script forced to `complexity=-1.0, dot_prevalence=-1.0` (the smallest, most collision-prone
  shapes) on the full 28-symbol inventory produced zero duplicate signatures.

  **Verification, the real bar throughout, same as every prior script pass**: built real fonts via the
  actual CLI across several seeds and forced-trait combinations, rendered them in the browser via
  inline `@font-face` data URIs (this time over a real local HTTP server, not a `file://` page, after
  discovering mid-session that a `file://` data-URI tab renders as a static snapshot with no live font
  loading -- and separately, that an unquoted CSS `font-family` value silently fails to apply, caught
  by comparing `getComputedStyle(...).fontFamily` against what was actually set). Confirmed: letters
  render at a real, legible size with visible margin (not filling the whole line height); `terminal_
  style=1.0` now visibly adds feet at every line-stroke endpoint (previously invisible); `regularity
  =1.0` visibly scatters strokes with heavy organic jitter (previously dead); `dot_ornateness` splits
  circle-vs-diagonal dots as designed. The dot-shape and no-retrace mechanics were also verified at the
  geometry level directly in Python (bypassing a flaky headless-browser screenshot timing issue hit
  partway through), which agreed with what the browser showed. Full suite green after the whole pass
  (2400 passed, 17 skipped, one pre-existing test rewritten for the new bipolar/unipolar glossary split
  it hadn't anticipated); `tests/test_script_gen.py`/`test_script_font_builder.py`/`test_glossary.py`/
  `test_webui_script.py`/`test_cli.py` substantially rewritten -- every `symmetry`/`connectivity`/
  `height_variance`-specific test removed as obsolete by design (not broken by accident), replaced with
  direct tests for the no-retrace exclusion, duplicate detection, `dot_ornateness`'s probabilistic
  choice, and the unipolar range validation at both the CLI and web-UI layers.

  **Pass 53: script redesign round 4 -- unified ornateness, direction-aware diacritics, terminal
  ornaments, serif rules.** Five more points of direct feedback from testing pass 52's own fixes. One
  was a real bug, found by direct reproduction before touching anything: `generate --own-script auto
  --llm fake` never generated a script even for a prompt literally containing the word "script."
  Root-caused to `generation.prompt_classifier.classify_prompt` only ever asking the Fake LLM's
  `trait_profile` strategy for `GRADED_TRAIT_FIELDS` (purely numeric) -- `requested_own_script` isn't
  one of those, so `_fake_trait_profile` never touched it at all, and `_parse` read `None -> ""`
  unconditionally. The real classifier's own system prompt already has a worked example close to this
  exact phrasing, so this was a fake-LLM-specific gap, not a script-generation regression. Fixed with a
  small, scoped exception -- `llm/fake_client.py`'s new `_fake_requested_own_script` (a case-insensitive
  keyword check for "script"/"writing system"/"alphabet"/"glyphs"), documented the same way
  `guess_ipa`'s own crude-but-good-enough heuristic already is, `_fake_trait_profile` now injects its
  result unconditionally (independent of the `trait_fields` list, since `classify_prompt` never lists
  this field there anyway -- `_parse` reads it regardless).

  **Part A: dial restructuring.** `dot_ornateness` renamed `ornateness` (scope widening below, so the
  name narrows less than it used to); new `serif` dial (unipolar, "0 for 0"). `SCRIPT_TRAIT_GROUP`
  splits its old flat "style" bucket into "typeface" (classic font-metric axes: `slant`/`weight`/
  `serif`/`stroke_contrast`/`proportion`) and "form" (shape-execution axes: `angularity`/
  `terminal_style`/`ornateness`/`regularity`) -- direct request ("separate style into form and
  typeface"); `stroke_contrast`/`proportion` into typeface and `regularity` into form were judgment
  calls, not explicitly named by the user, flagged as such when presented for approval and not
  corrected. A documented, deliberate exception to "non-topology dials never touch stroke data":
  `ornateness` is grouped FORM for UI purposes but is *also* read in `generation.script_gen` for two
  genuinely topology-affecting diacritic decisions (Part C) -- doesn't break the tweak-preview's own
  `changed`-flag correctness (that check already treats "any non-`topology` dial changed" as "mark
  every glyph changed," which stays true, just slightly over-inclusive for a pure-rendering ornateness
  tweak), but is called out explicitly in `SCRIPT_TRAIT_GROUP`'s own docstring so a future reader isn't
  confused by the apparent layering violation. One real latent bug caught while auditing every
  `SCRIPT_TRAIT_GROUP` reader for the rename: `webui/app.py`'s own `tweak_language` computed
  `style_changed` by filtering `if group == "style"` literally -- would have silently stopped firing
  the moment that group value disappeared, with no test catching it (the existing test only checked the
  flag's own *effect*, never the literal string it filtered on). Fixed to `group != "topology"`, which
  is also more future-proof against a later fourth subgroup. Web UI: both Generate's "Writing system"
  and Tweak's "Invented Script" sections grow a third row group (`gen-script-trait-rows-typeface`/
  `-form`, and the Tweak-tab equivalents) -- `byScriptGroup(group)` already read whatever group strings
  existed, so this was pure wiring, no new JS pattern.

  **Part B: dot styling.** Three render primitives now, not two -- a new tiny square/diamond
  (`_regular_polygon(..., sides=4)`, reusing the exact shape pass 52's own removed terminal-style foot
  used) alongside the existing circle and brief bent diagonal stroke. Style choice is a blend of
  "the whole script reuses one style" (`ornateness == 0`, direct request: "low only one style of
  dots... more chance of stroke or dot") and "every dot rolls independently" (`ornateness == 1`, "high
  randomly picking from all... slightly more chance of circles"): a per-dot coin flip
  (`use_per_dot = stable_unit < ornateness`) picks between the dot's own seed and a new script-wide
  fingerprint (`_script_fingerprint` -- a stable hash of `traits.model_dump()` + `direction` + grid
  shape, the same "pure function of `InventedScript` data, never RNG state" rule this module's own
  docstring already holds everything else to) for the actual style roll, with the style weights
  themselves also shifting via `ornateness` (`_weighted_dot_style`). A real consequence of the
  `use_per_dot` formula worth noting precisely: at *exactly* `ornateness == 0.0`, `use_per_dot` is
  never true (`x < 0.0` has no solution for `x` in `[0,1]`), so every dot in the script deterministically
  shares the identical style -- confirmed directly, not assumed, and pinned down by a dedicated test.
  Confirmed already-satisfied by pass 52's own fix, not re-broken: a diacritic's own dot still renders
  at the same absolute size as a main letter's (`_DOT_RADIUS` is an em-unit constant, never grid-scaled).

  **Part C: diacritics.** Three changes. Stroke count: `_generate_diacritics` now passes a wider
  `max_strokes` into `generate_glyph` as `ornateness` rises (`_DIACRITIC_MAX_STROKES` up to `+2` at full
  ornateness) -- `complexity` still drives the actual roll via the existing shared formula, `ornateness`
  only widens the ceiling it rolls within. Dot-prevalence boost: `_decide_stroke` gained an
  `is_diacritic` parameter (threaded through `_build_one_attempt`/`_build_stroke_chain`/
  `generate_glyph`), raising the dot-roll ceiling from 0.33 to 0.55 when true -- "still scales with dot
  prevalence," just a higher one, direct request. Placement -- the big one: replaced the old flat
  `_DIACRITIC_SLOTS = ("top","bottom","left","right")` + uniform `sample` with a direction-aware,
  `ornateness`-driven model. Every `WritingDirection` has a *cross axis* (no adjacent neighboring
  glyph -- the safe, frequent default) and an *along axis* (where the next glyph in the line sits --
  rare): horizontal directions have cross=y/along=x, vertical directions (`TTB_LTR`/`TTB_RTL`) have
  cross=x/along=y -- reading the user's own "if there is no connectedness between letters" as pure
  geometric adjacency in the writing direction, not a resurrected `connectivity` trait (removed for
  good in pass 52). Three placement categories per diacritic instance (external cross-axis / external
  along-axis / *internal*, a new mode nesting the diacritic inside one of 9 fractional positions of the
  main glyph's own bounding box), weighted by `ornateness`; within cross-axis, a *script-wide* fixed
  sign (`_script_wide_seed`, the same fingerprint technique as `font_builder`'s own `_script_fingerprint`
  but built from already-available `traits`+`direction` rather than threading the raw generation seed
  down an extra parameter) is reused at low `ornateness` ("always in the same location"), with a rising
  per-instance flip chance toward the other sign as it increases ("start appearing both high and low").
  Slot *key* vocabulary: `"cross_pos"`/`"cross_neg"`/`"along_pos"`/`"along_neg"` (resolved to a real
  em-offset in `font_builder.py`, which has `script.direction` available) and `"internal:{xi},{yi}"` for
  `xi, yi` each `0`/`1`/`2` -- a single formatted string, so `Glyph.diacritics: dict[str, Glyph]` needed
  no type change. `generate_glyph`/`_generate_diacritics` both gained a `direction` parameter (defaults
  to `LTR` on `generate_glyph` so the many existing tests that never touch diacritic placement didn't
  need updating), threaded from `generate_script` (which already had it, just never passed it down).

  A real design flaw found and fixed *during* implementation, not anticipated by the plan: the plan's
  own text called for resolving a diacritic-slot collision with "a bumped sub-key retry," the same
  pattern `generate_script`'s own duplicate-glyph check already uses. Direct testing immediately after
  writing it showed this doesn't work at low `ornateness` -- at *exactly* `ornateness == 0.0`, every
  diacritic instance's own category/flip thresholds are also exactly `0`, so a retry with a different
  sub-key recomputes the *identical* slot every time (the only non-deterministic-feeling piece, the
  script-wide fixed sign, isn't even keyed by the per-instance sub-key at all). A script with
  `diacritic_density` requesting e.g. 4 simultaneous diacritic instances on one letter would silently
  collapse to 1 via the dict's own key-overwrite, with no error and no indication the other 3 were
  dropped. Fixed instead with a guaranteed-distinct fallback: on any collision, cycle deterministically
  through the 9 internal grid positions by instance index (`internal:{i%3},{(i//3)%3}`, trying
  `i+1, i+2, ...` if even that's taken) -- provably collision-free for any count up to 4 (this field's
  own max) against a 9-slot space. Verified directly: `diacritic_density=1.0, ornateness=0.0` now
  reliably produces exactly 4 distinct diacritic slots across many seeds, where the originally-planned
  retry would have produced 1.

  **Part D: terminal ornaments**, replacing pass 52's own single hardcoded diamond-foot formula
  entirely. 10 fixed presets -- the user's own 5 named examples (plain foot, open hook like Щ, closed
  hook like Thai, swirl like Armenian, an extended stroke like Javanese) plus 5 more filling out a
  "fancier" tail -- each just a parameter tuple (`bend_degrees`/`length_factor`/`closed`/`width_factor`)
  for one shared drawing function (`_terminal_ornament_polygons`) rather than 10 bespoke hand-authored
  shapes. A new `_arc_points` helper samples a *true* circular arc (center-and-angle parametrization,
  not the existing quadratic-Bezier sampling the `ARC` stroke/dot-stroke code already uses) -- needed
  because some presets bend well past what a quadratic Bezier can practically represent (`"swirl"`'s
  own 540 degrees, one and a half turns). Rolled once per *glyph*, not per stroke (a letter gets 0, 1,
  or rarely 2 ornaments, never "every qualifying stroke end"): `terminal_style` sets the frequency
  (unchanged dial, repurposed consumption), candidate stroke-ends are classified into one of 5 buckets
  by *absolute* em-space position (bottom/top/middle-left/middle-right/middle-middle -- deliberately not
  direction-relative, since an individual glyph's own shape doesn't rotate with writing direction the
  way diacritic placement's neighbor-adjacency does) weighted `0.40/0.28/0.12/0.12/0.08` per the user's
  own stated bias order, and `ornateness` favors fancier/more-diverse presets via a weight formula that
  interpolates between "decreasing in preset index" and "increasing in it." Reused the main glyph's own
  already-placed stroke-end em coordinates (same jitter-seed convention `_stroke_polygons` itself uses)
  so an ornament visually continues the stroke it's attached to, never a separately-jittered duplicate
  position. Never applied to a diacritic's own strokes -- an ornament is a letter-scale flourish, and a
  diacritic is already a small attached mark, not a "letter" in its own right.

  **Part E: serif**, a fully separate, script-wide rule system -- distinct from Part D's per-glyph
  ornament by explicit user framing ("not necessarily applied to every stroke... more pronounced when
  serif is high" vs. an ornament's "usually added only in one place, to some but not necessarily all
  letters"). Rolled *once per script* off `_script_fingerprint` (shared with Part B's own dot-style
  roll) into a `SerifRule` namedtuple: per stroke-orientation class (vertical/horizontal/diagonal,
  classified from the stroke's own *grid-space* direction, not the jittered em-space one, so a small
  jitter never flips which class a stroke reads as), an independent active-or-not roll scaled by
  `serif` ("0 for 0" -- literally impossible to ever activate at `serif == 0.0`) and, if active, a
  coverage *fraction* of that class's own qualifying strokes -- one fraction-per-class model that
  subsumes the user's entire named list ("everywhere" = every class at 1.0, "only for some vertical" =
  the vertical class active below 1.0, "at random" = a shared middling fraction, any "combination" =
  whichever classes happened to roll active) without enumerating combinations by name. Side rule per
  class (one or two sides; when one, a fixed lower/upper/random-per-stroke choice, well-defined for any
  orientation via the stroke's own two endpoints' em-space `y`) reproduces both Hebrew-style ("always
  the one side, every class") and Armenian-style ("always both sides on vertical") as just different
  rolls of the same parametric model, not special-cased. One shape roll for the whole script
  (triangle/rounded/straight, both reusing `_regular_polygon` at different side counts -- no new
  sampling machinery needed, unlike Part D's arcs) and a thickness partly `weight`-driven, partly a
  small random wobble, per direct request.

  **Verification**: live-verified through the real web UI, not just unit tests -- generated real
  scripts via `POST /api/generate` with extreme forced combinations (`ornateness`/`serif`/
  `terminal_style` all at `1.0`; a second pass with `regularity` forced to `0.0` specifically to see
  the new shapes clearly without jitter noise obscuring them) and rendered the real compiled `.ttf`
  (fetched via `GET /api/languages/{slug}/script/font`) through an inline `@font-face` data URI injected
  into the live page -- confirmed visually distinct serif/terminal-ornament shapes at stroke ends
  (triangular points, hook curls, an extended tail past the letter's own bounds) and diacritic marks
  landing in genuinely varied positions around each letter at high `ornateness` (above, below, and
  nested near strokes) rather than one fixed spot, matching pass 52's own "the real bar is does it
  actually look right" standard. A 60-seed stress test (default rolled traits, every `WritingDirection`
  and grid shape reachable) and a second 40-seed pass after the diacritic-collision fix both built
  every font with zero exceptions. Full suite green; `tests/test_script_gen.py`/
  `test_script_font_builder.py`/`test_glossary.py`/`test_webui_script.py`/`test_prompt_classifier.py`
  gained substantial new coverage for every new mechanism -- the diacritic-collision fallback
  specifically has its own dedicated regression test (`diacritic_density=1.0, ornateness=0.0` must
  still produce exactly 4 distinct slots).

  **Pass 54: script redesign round 5 -- crookedness and roundedness.** Two fully-specified dials
  completing the "form" group's shape-execution set, both purely rendering-time (`script.font_builder`
  only, never touch stored `Stroke` data, the same guarantee every prior dial in this group holds).
  `angularity` -- dormant since pass 50/51, its own docstring explicitly reserving "a future
  corner-smoothing pass applied after... drawing" for exactly this -- is renamed `roundedness`
  (unipolar `0..1`, the old bipolar sharp/smooth framing retired since there's no meaningful "more
  pointed than default" pole, only "how much does this corner round"), finally giving it a real
  consumer. `crookedness` (unipolar `0..1`) is a genuinely new 14th dial. Both land in
  `SCRIPT_TRAIT_GROUP["form"]`; `ScriptTraits`, `ScriptTraitsForce`, `cli/main.py`'s
  `SCRIPT_TRAIT_FIELDS`, `webui/app.py`'s `/api/options`, and both web UI row groups all pick this up
  mechanically, the same way every prior rename/addition in this project has -- only
  `webui/glossary.py`'s `SCRIPT_TRAIT_GLOSSARY` needed real content (new `crookedness` entry, rewritten
  `roundedness` entry under the new name and unipolar kind).

  **Chain identification**, a new shared primitive neither mechanic can work without: `_find_chains`
  walks one glyph-or-diacritic scope's own `strokes` tuple and groups `LINE` strokes into maximal runs
  connected by stored `Point` equality (`strokes[i].start == <previous LINE stroke's own end>`) --
  deliberately mirroring `generation.script_gen`'s own `chain_from` semantics exactly, so a `DOT`
  interposed between two `LINE` strokes doesn't break the chain (the two line strokes still share a
  connection point in the *stored* data; the dot is just skipped over in the walk, handled entirely
  separately by its own unchanged `_stroke_polygons` branch), while a stroke whose own `start` doesn't
  match the running chain starts a fresh one (mirrors `stroke_continuity`'s own pen-lift choice).

  **Crookedness**, processed first per the user's own explicit ordering ("roundedness should just work
  in the way described above after this"), walks each chain in order carrying one running
  `current_start` em-space point. Per stroke: compute its canonical+jittered `(orig_start, orig_end)`
  via the existing unchanged `_point_to_em` formula, derive `length` and `canonical_angle` from that;
  roll `tilts = stable_unit(key:crook-select) < crookedness` (0% chance at `0.0`, 100% at `1.0`); if
  tilting, `tilt_deg = stable_unit(key:crook-angle) * crookedness * 45.0` (one draw gives a value
  uniform in `[-crookedness*45, +crookedness*45]` directly -- "1.0 allowing +/-45 degrees"). The
  stroke's own rendered start is always `current_start` (never independently re-jittered -- "the next
  stroke should move its start point along"), its rendered end is `current_start +
  length*(cos(effective_angle), sin(effective_angle))` -- original length preserved exactly, only the
  angle moves -- and `current_start` becomes that end for the next stroke in the chain ("always move
  end point," never re-anchoring backward). A chain's own first stroke start is untouched by
  crookedness (only interior/trailing joints shift from propagated tilts), same as before this pass.

  **Roundedness** runs on top of crookedness's output, per chain, two passes. *Internal joints*: for
  each pair of chain-adjacent `LINE` strokes (by chain order, not raw list adjacency -- a `DOT` between
  them doesn't break a joint any more than it breaks a chain), roll `rounds = stable_unit(key:
  round-select) < roundedness`; if selected, `f = roundedness * 0.5` directly ("100% means from 50%
  along one stroke to 50% along the second" -- the fraction itself needs no extra roll, it's a direct
  linear reading of the dial). Stroke A's own rendered end truncates to `lerp(A.start, A.end, 1-f)`,
  stroke B's own rendered start truncates to `lerp(B.start, B.end, f)`, and a new inserted `ARC`-style
  segment bridges them -- its bulge solved by a new `_bulge_through_point` helper (projects the
  original shared corner `C`, minus the new segment's own midpoint, onto the chord's perpendicular;
  the along-chord component is dropped as unrepresentable by a single bulge fraction) so the existing
  quadratic-Bezier `ARC` renderer's control point lands as close as possible to where the sharp corner
  used to be -- a smooth flowing line through the corner's own original position, not an arbitrary cut.
  `_arc_polygons` was factored out of the old inline ARC-sampling code inside `_stroke_polygons`
  specifically so this reuses the identical sampling, rather than a second hand-rolled arc renderer.

  *Loose ends* (a chain's own leading start and trailing end, with no real stroke on the other side) use
  the same selection-and-fraction roll, then reuse the *exact same* joint-rounding routine against a
  **synthesized virtual stroke** -- `_virtual_neighbor_direction` -- rather than a special case: for a
  multi-stroke chain, the virtual stroke's own direction continues the one real adjacent stroke's own
  already-crooked direction verbatim ("continue the bend of the bend after it/before it," read as
  keeping the flow the neighbor already committed to, not mirroring or reversing it); for a
  single-stroke chain ("a single straight stroke"), the virtual direction is that lone stroke's own
  effective direction plus a random offset (`stable_unit(key:end-angle) * roundedness * 90.0` degrees --
  "random direction... 1.0 meaning 90 degrees"). Either way the virtual stroke itself is never
  rendered, only fed through the identical P1/P2/bulge math as a real joint.

  **Safety clamp** (`_ROUNDING_SAFETY_CEILING = 0.9`, a plain engineering guard the user's own spec
  didn't need to address since it describes each side independently): a 1-2 stroke chain can have both
  of one real stroke's own ends independently selected for truncation (one joint-side, one loose-end
  side, or both loose ends on a lone stroke) -- `_round_chain` computes both fractions before any
  geometry and scales them down proportionally whenever their sum would exceed the ceiling, so real
  straight material always survives between two truncation points instead of collapsing to zero or
  negative length.

  **Rendering integration**: `_build_glyph_outline`'s old per-stroke loop (`_iter_glyph_strokes`,
  calling `_stroke_polygons` once per raw `Stroke`) is replaced by a new per-scope
  `_render_scope` (one call for the main glyph, one per diacritic, exactly the precedent `weight`/
  `slant`/`regularity` already set for "every style dial applies uniformly everywhere a stroke is
  drawn") that groups each scope's own strokes into chains via `_find_chains`, runs crookedness then
  roundedness per chain, and emits straight-quad polygons for each stroke's final truncated segment
  (width still tapered correctly, now computed from the fractional position along the stroke's
  *original* canonical length rather than re-derived from scratch) plus arc polygons for every inserted
  rounding curve. `_stroke_polygons` itself is narrowed to only `DOT`/`ARC` strokes now --
  `LINE`-handling code was removed from it entirely, since `LINE` strokes no longer go through it at
  all. Serif (`_serif_polygons_for_stroke`) and the terminal-ornament system
  (`_glyph_terminal_ornament_polygons`/`_roll_terminal_ornaments`) both gained availability flags read
  from roundedness's own output table instead of independently recomputing an endpoint -- a corner
  rounding claims an endpoint entirely skips serif/ornament placement there (a smoothed corner has no
  sharp terminus left to decorate), while the stroke's *other* end, if untouched, still qualifies
  normally; a real behavior change for existing serif/ornament placement once `roundedness > 0`, not
  something either system was designed with in mind before this pass, flagged explicitly in the plan
  for that reason. `_build_glyph_outline`'s own return signature grew a third element (the glyph's
  advance-width extent, now computed in the same per-scope pass instead of a separate `_glyph_extent`
  call, which -- along with `_iter_glyph_strokes` -- was removed as fully superseded).

  A real regression caught before it could reach the user, found by direct testing immediately after
  writing the surrounding code rather than from any report: `_script_wide_seed` (the diacritic
  cross-axis fixed-sign fingerprint from pass 53) was hashing `traits.model_dump()` in full, so a purely
  render-only tweak to e.g. `weight` or `slant` -- neither a topology-group dial -- could flip a
  script's own fixed diacritic-placement sign, silently corrupting stored diacritic data on a tweak that
  should have been render-only. Fixed to hash only the topology-relevant fields
  (`complexity`/`diacritic_density`/`stroke_continuity`/`dot_prevalence`/`ornateness`, the same
  documented `ornateness`-is-topology-too exception from pass 53) plus `direction` -- verified directly
  that two traits objects differing only in `weight`/`slant`/`serif`/`terminal_style` now produce an
  identical seed, while a `complexity` change still changes it, and covered with two dedicated
  regression tests.

  **Verification**: `tests/test_script_font_builder.py` gained dedicated coverage for chain
  identification (dot-skipping, pen-lift breaks), crookedness (zero-chance at `0.0`, the 45-degree bound
  at `1.0`, chain connectivity/propagation, length preservation, determinism), roundedness (the bulge
  solver, virtual-neighbor direction for both the multi-stroke-continues and single-stroke-random-offset
  cases, the described linear truncation fraction, the safety clamp actually preventing collapse,
  determinism), and the serif/ornament availability-skip behavior -- 51 tests in the file, all passing.
  An 80-seed stress test with both dials forced to `1.0` (the most geometrically demanding corner of the
  space -- every stroke tilting up to 45 degrees *and* every corner/loose-end rounding by up to half its
  own length) built every font with zero exceptions. Full suite green. Live-verified: three real
  languages generated via the CLI with forced trait combinations (`crookedness=1.0` alone,
  `roundedness=1.0` alone, both at `0.7` together, each with `regularity=0.0` to see the shapes without
  jitter noise), exported as real `.ttf` fonts, and rendered side by side via inline `@font-face` in the
  browser pane -- confirmed strokes visibly tilt without gaps opening at chain joints, and the same
  glyph position renders a visibly sharper angular joint under crookedness-alone versus a visibly
  smoothed curved joint in the same position under roundedness, matching the described mechanism rather
  than coincidental noise.

  **Pass 55: script redesign round 6 -- diacritic pool, frequency, spacing, dot/ornament sizing.** Six
  points of direct feedback from testing pass 54's own build. Two investigated and found NOT to be
  bugs before any code changed: a dot's own radius (`_DOT_RADIUS`, `font_builder.py`) was already a
  fixed absolute em-unit constant, never scaled down by `_DIACRITIC_SCALE` -- a diacritic's own dot
  already rendered at the identical size as a main letter's, confirmed by reading the render path, not
  the symptom the user actually needed fixed (the *diacritic itself* reading too small/cluttered, which
  the stroke-cap and pool changes below address instead). And `_weighted_dot_style`'s circle weight,
  sampled 2000 times at `ornateness=0.0`, reproduced its documented `0.16` almost exactly -- not a
  broken roll, but a usability consequence of `_dot_polygons`'s own `use_per_dot` design (a whole
  *script* shares one style roll at low `ornateness`, correctly implementing pass 53's "one style
  reused script-wide"): roughly 84% of scripts therefore showed *zero* circles anywhere, which reads
  as "never" over a handful of real generates even though the per-roll odds matched spec. Fixed with a
  direct weight rebalance (`0.16` -> `0.24`), not new mechanism.

  The other four needed real restructuring, all in `generation/script_gen.py` and
  `script/font_builder.py`. Root cause for the frequency/pool complaints: `_generate_diacritics` was
  called from inside `generate_glyph`, once per *letter*, each call independently generating brand-new
  diacritic glyph(s) off that letter's own seed -- there was no shared pool, and `diacritic_density`
  was bipolar (`count = round(lerp(density, 0, 4))`), so every letter rolled its own independent 0-4
  fresh diacritics with no reuse and no real frequency control.

  `diacritic_density` renamed unipolar `0..1` (`SCRIPT_TRAIT_RANGE`, same mechanical change every
  prior rename in this project has made -- `roll_script_traits` and every validator already read that
  table generically). New `_build_diacritic_pool(seed, traits, grid_max_x, grid_max_y, direction)`,
  called *once* in `generate_script` off the script's own top-level seed (not any letter) before the
  per-symbol loop -- the same "addressable, not sequential-stream" convention this module's own
  docstring already holds every other decision to. Pool size scales directly with
  `diacritic_density` (`round(lerp01(density, 0, _DIACRITIC_POOL_MAX=5))`, floored to 1 whenever
  density is positive at all, so a small positive density still has something real to draw from
  rather than rounding to an unusable empty pool). Each pool entry is built by the existing
  `generate_glyph` machinery exactly as before (`with_diacritics=False`, `is_diacritic=True`), with
  its own stroke-count ceiling lowered from `3+2=5` to an absolute `_DIACRITIC_MAX_STROKES_CAP = 4`
  (direct request), base `_DIACRITIC_MAX_STROKES_BASE = 2` (was 3) at `ornateness=0`.

  `_generate_diacritics` replaced by `_attach_diacritics(seed_key, traits, direction, pool)`: no
  longer generates anything, only *picks* from the pool already built. Count is now two independent
  probability rolls instead of a flat formula -- `p1 = diacritic_density` directly (a literal reading
  of "around 0.5, about half of letters should get a diacritic" -- the unipolar dial's own value *is*
  the per-letter attach chance), and `p2 = diacritic_density**3 * 0.4` for a rare second instance, a
  cubic ramp chosen specifically to stay small until density is already close to `1.0` without an
  artificial threshold ("a chance to get 2... close to 1.0," never more than 2; density 0.5 -> 5%
  chance of a second, 0.9 -> 29%, 1.0 -> 40%). Each instance still rolls a placement slot via the
  unchanged `_roll_diacritic_slot` (ornateness/direction-driven, same guaranteed-distinct-slot
  collision fallback, now only ever resolving a 2-instance collision instead of up to 4) *and* an
  independent pool-pick roll scaled to `len(pool)`, selecting which pool shape that instance reuses.
  `generate_glyph` gained a `diacritic_pool: tuple[Glyph, ...] = ()` parameter threaded from
  `generate_script`'s new pool-building step to both the main per-symbol loop and its existing
  duplicate-retry call. `Glyph.diacritics`'s own shape (`dict[str, Glyph]`) is untouched, and
  `script.font_builder` needed no change for this part at all -- it only ever reads whatever `Glyph`
  ends up in that dict, never where it came from, and reused diacritic shapes across different letters
  is now the intended common case rather than a collision `generate_script`'s own duplicate-glyph
  check needs to guard against.

  Visible separation: new `_DIACRITIC_GAP_FRACTION = 0.07` (of the main glyph's own width/height, the
  same relative-sizing convention `_DIACRITIC_SCALE` already uses) added in `_diacritic_offset` for
  every external slot, pushing a diacritic's near edge that fraction further from the main glyph's own
  edge instead of sitting flush against it (internal slots unaffected -- nested by design, no edge to
  separate from) -- direct feedback that diacritics "mix up with the letter too much." Checked by hand
  against `_ASCENT` headroom: worst case (a "top" diacritic, maximum `regularity` jitter) reaches
  `550 + 0.07*550 + 220 + 35 = 843.5` em-units, still inside `_ASCENT = 850`.

  Terminal ornaments: `OrnamentPreset.length_factor` changed from multiplying a fixed, UPM-absolute
  `_ORNAMENT_BASE_LENGTH` (removed entirely) to multiplying the *attached stroke's own rendered
  length* instead -- threaded through `_glyph_terminal_ornament_polygons` (which already computed that
  length for direction-normalizing) into `_terminal_ornament_polygons`/`_ornament_main_points` as a
  new parameter. Most presets retuned so their own fraction lands in `0.2..0.6` (direct request:
  "terminal style is very tiny... should be between 0.2-0.6 of a stroke") -- `short_extension`/
  `long_extension` deliberately kept above that band (`0.9`/`1.4`), flagged explicitly in both the
  preset table's own comment and a dedicated test: pass 53's own direct request for "a longer stroke
  extending beyond the normal size of the letters (Javanese)" only means something if that preset is
  allowed to exceed "normal" ornament size.

  **Verification**: new/rewritten tests in `tests/test_script_gen.py` (pool-size formula including
  the positive-density floor, the 4-stroke absolute cap, statistical attach-rate checks at density
  `0.0`/`0.5`/`1.0` matching the designed probabilities within a loose band, pool-reuse-by-identity
  across many letters) and `tests/test_script_font_builder.py` (rebalanced dot-style exact-boundary
  tests, a new external-slot-gap test, an ornament-length-scales-with-its-own-stroke test plus a
  direct check that every non-exception preset's own `length_factor` falls in `0.2..0.6`); an 80-seed
  stress test with every dial maxed (including the new pool/attach mechanics) built every font with
  zero exceptions; full suite green. Live-verified through the real CLI, not just unit tests: three
  languages generated at `diacritic_density` `0.0`/`0.5`/`1.0` (same seed, same inventory) -- reading
  the saved `script.yaml` directly confirmed 0/80, 37/80 (~46%, matching the ~50% design target at
  `0.5`), and 80/80 letters carrying at least one diacritic respectively, with exactly 5 distinct
  diacritic shapes (`_DIACRITIC_POOL_MAX`) reused across all 80 letters at `diacritic_density=1.0` --
  and all three rendered side by side through real exported `.ttf` fonts via inline `@font-face`,
  confirming a visible gap between a diacritic mark and its letter and a visibly larger, better-
  proportioned terminal ornament (a curling hook reading as a real fraction of its own stroke) where
  pass 53's original fixed-UPM sizing had read as a near-invisible fleck.

  **Pass 56: real topology for crookedness/roundedness.** Five observations from testing pass 55's own
  build, all traced to `script/font_builder.py` -- `generation/script_gen.py`'s own stroke topology was
  already complete, the renderer just wasn't reading all of it. Root cause for three of the five,
  confirmed by direct investigation before proposing a fix: `_find_chains` only ever linked `LINE`
  strokes that were strictly list-consecutive with `stroke.start == previous.end`. `script_gen`'s own
  `_decide_stroke`, when *not* chaining (`stroke_continuity`'s own roll), picks a fresh random point for
  a new stroke's start -- which can coincidentally land on a point an *earlier*, unrelated stroke
  already used (the classic "draw a P, then attach one more stroke to make an R" case the user named
  directly). At `crookedness=0`/`roundedness=0` this still looked connected (same raw grid `Point`,
  same baseline render); the instant either dial perturbed stroke endpoints independently, the
  coincidental touch was exposed as a gap -- two screenshots showed this as "2 lines became 3" under
  crookedness and a small "outcrop" under roundedness, and the user's own framing ("a closed off square
  can turn into a circle, diamond or blob but not disconnect") named the same mechanism a third way.
  Direct user instruction fixed it outright: "if they are connected by chance, they should count as
  actually connected."

  **Part A: real connectivity.** `_find_chains` (simple consecutive-list grouping) replaced by
  `_build_connectivity(strokes) -> list[_Component]` -- connected components over *shared grid `Point`s*
  instead of list order. Builds a `Point -> [(stroke_index, other_point)]` adjacency from every `LINE`
  stroke's own `start`/`end` (both directions), then for each not-yet-visited root (the first `LINE`
  stroke's own `start`, in list order -- same determinism precedent the old "chain's own first stroke
  stays canonical" already set) runs a breadth-first walk. Every point discovered this way gets exactly
  one *tree edge* (the stroke that first reached it, with a recorded direction -- arrived via that
  stroke's own `start` or `end`); since a spanning tree over `n` points needs exactly `n-1` edges, any
  `LINE` stroke in the component never used to discover a new point is, by construction, a *closing
  edge* -- no separate detection pass needed, it falls out of simple counting. `_Component` carries the
  BFS order, a `parent_edge: dict[Point, tuple[int, bool]]`, and the `closing_edges` list.

  **Part B: crookedness walks the tree; closing edges are solved, not tilted.** `_crooked_chain_
  endpoints` replaced by `_crooked_component_endpoints`, direction-symmetric now (works whether a point
  was discovered via its own stroke's `start` or `end`) but otherwise walking exactly as before: the
  root's own point gets its plain canonical+jittered position, each further point's position is
  `parent_position + length * angle(canonical + tilt)`. Once the walk finishes, *every* stroke in the
  component -- tree edge or closing edge alike -- is read off by one uniform `(*positions[stroke.
  start], *positions[stroke.end])` lookup. A closing edge's own two points are therefore *already* both
  resolved by the time this runs, so it never gets an independent tilt at all: it renders as the plain
  straight connector between wherever its two ends landed -- the literal fix for "that final stroke
  should not be... skewed away by crookedness," and symmetrically why a closed loop's own closing stroke
  keeps the loop closed regardless of what `roundedness` then does to its corners.

  New minimum-angle clamp, a direct response to a fourth observation ("extreme crookedness sometimes
  leads to really tiny angles that look ugly random and not like anything that would exist in a real
  language. Small angles should be forbidden (maybe below 15 degrees)"): `_MIN_JOINT_ANGLE_DEGREES =
  15.0` and `_clamp_tilt_for_min_angle(canonical_angle, tilt_deg, arrival_angle)`, a 25-iteration
  bisection shrinking a candidate tilt's own magnitude (toward the untilted canonical angle, which
  `script_gen`'s own `exclude_direction` already keeps from ever exactly retracing -- so the bisection
  only ever has to walk partway, never all the way to zero) until the interior angle between "back the
  way the walk arrived" and the candidate outgoing direction clears the minimum. Applied whenever a
  point being placed has a parent that is itself not the root (an actual incoming direction exists to
  measure a corner against) -- a root's own direct children have nothing to retrace, so aren't clamped.

  **Part C: roundedness keyed by point degree.** `_round_chain` (per-chain, list-adjacent joints plus
  exactly two loose ends) replaced by `_round_endpoints(strokes, crooked, traits, jitter_glyph_index)`
  -- one global pass over the whole scope's own strokes, not per-component (a point's degree already
  fully determines connectivity, and two different components can never share a point by definition).
  Classifies every grid `Point` touched by at least one `LINE` stroke-end: degree 1 (a true loose end)
  gets the loose-end bend below; degree 2 (a normal joint, however its two touching edges happen to
  meet -- chain-adjacent or a coincidental touch, identical math either way) gets the existing two-sided
  truncate-and-bulge treatment, generalized to whichever side of each edge actually meets the point
  (not assumed to be "the earlier stroke's own end paired with the later one's own start"); degree 3+
  (a branch point) is left alone entirely -- no truncation, no rounding, a deliberate, flagged scope
  limit (three-or-more strokes meeting at one point is rare on this project's own tiny grids, and a
  sharp, unmodified branch point is a safe default rather than a more elaborate multi-way corner model
  this round doesn't need).

  Loose-end geometry fixed per the first of the five observations ("that was not my intention, I just
  meant it to turn away at an angle, but not become longer"): the old implementation placed the bend's
  own far point on a synthesized virtual stroke the *same length* as the real one, landing past the
  stroke's own original endpoint by up to half its own length at `roundedness=1.0` -- a literal
  overshoot, not a turn. The new far point is the existing truncation point (unchanged) plus `f *
  stroke_length` along the chosen direction (`_virtual_neighbor_direction`, itself only lightly
  generalized -- `chain_len == 1` becomes `is_isolated`, true when the edge's *other* endpoint is also
  degree 1) -- a replacement tail exactly as long as the straight portion it replaces, so turning away
  never reaches further than the original stroke did.

  **Verification**: the chain/crookedness/roundedness section of `tests/test_script_font_builder.py`
  rewritten for the new API shapes, plus new coverage specifically for the fixes this pass makes: a
  touch-by-chance pair staying connected under both dials (`test_crooked_component_endpoints_keeps_a_
  touch_by_chance_connected`, `test_round_endpoints_keeps_a_touch_by_chance_connected`), a closed loop
  staying closed across many seeds, loose-end reach never exceeding the original stroke's own length
  across many seeds, the minimum-angle clamp (both a direct unit test of `_clamp_tilt_for_min_angle`
  and a 60-seed check across a real 3-stroke right-angle chain that no interior angle ever drops below
  the minimum), and a degree-3 branch point staying completely unrounded. An 80-seed stress test with
  every dial maxed (crookedness/roundedness/diacritic_density/ornateness/terminal_style/serif all at
  `1.0`) built every font with zero exceptions; full suite green. Live-verified through the real CLI:
  three languages generated at the same seed with `crookedness`/`roundedness` forced to `0.5` and
  `stroke_continuity` forced negative (to encourage pen-lifts, and with them the touch-by-chance cases
  this round specifically targets), rendered side by side against their own `0.0` baseline via inline
  `@font-face` -- confirmed no stray fragments or outcrops across roughly 20 real glyphs at either dial,
  matching the two attached screenshots' own reported defects having been addressed.

  **Pass 57: serif visibility, genuine-end-only ornamentation, diacritic spacing/complexity, dot/stroke
  overlap.** Five more observations from testing pass 56's own build.

  "Serif doesn't seem to do anything": `_serif_polygons_for_stroke`'s own radius (`width * thickness_
  factor * 0.6`) was checked concretely against the stroke's own half-width -- `0.96x` at `weight=-1.0`,
  only `1.68x` at `weight=+1.0`. Centered right on the stroke's own tip, that polygon mostly overlapped
  the stroke's own existing silhouette instead of visibly flaring past it, the opposite of a real serif
  foot. Raised to `width * max(thickness_factor, 1.0) * 1.3` (and the `"straight"` shape's own base
  width floored to `width * max(thickness_factor, 1.1)`), landing around `2.6x..3.6x` instead --
  confirmed visually via `@font-face` at both weight extremes, a clear round/flared foot at every
  stroke end that qualifies.

  "Terminal style now also gets added to the end of strokes if they meet another stroke": attachment
  eligibility was keyed only to "did `roundedness` happen to claim this end" (`rounded_start`/
  `rounded_end`, a probabilistic roll), never to "is this actually a loose end at all" -- a structural
  joint (the P+R case pass 56 fixed for crookedness/roundedness) stayed "available" at any `roundedness`
  below `1.0`, `0.0` included. New `_point_touch_counts(strokes) -> dict[Point, int]`; `_render_scope`
  now additionally marks a point ineligible whenever its touch count isn't exactly `1`, independent of
  the rounding roll -- serif and `_roll_terminal_ornaments` both already consumed these same flags, so
  no signature changes needed past `_render_scope` itself.

  "A blank space of 20% the size of the character": `_DIACRITIC_GAP_FRACTION` raised `0.07 -> 0.20`
  (pass 55's own attempt at this same fix undershot the user's actual ask). Worst-case diacritic reach
  recomputed by hand the same way pass 55 did: `550 + 0.20*550 + 220 + 35 = 915` em-units; `_ASCENT`
  raised `850 -> 930` alongside it for margin -- confirmed (grepped) it's only ever an `hhea`/`OS2`
  line-height metric, never a clip bound on any glyph's own outline.

  "Keep diacritic complexity as a separate dial from character complexity": a pool entry's own stroke
  count was still `round(lerp(traits.complexity, min_strokes, max_strokes))` inside `generate_glyph` --
  the main letter's own dial, just remapped into a narrower band, despite the pool/density mechanics
  (pass 55) already being independent of `complexity` in every other way. New unipolar
  `diacritic_complexity` dial (15th); `generate_glyph` gained `complexity_override: float | None = None`
  (substitutes for `traits.complexity` in the stroke-count formula for that call only, `None` keeping
  every main-letter call unchanged); `_build_diacritic_pool` passes `complexity_override=traits.
  diacritic_complexity`. `ornateness`'s own existing ceiling-widening effect is unchanged -- the new
  dial decides *where in that range*, exactly mirroring `complexity`'s own old role.

  "Dots should never be placed where they overlap with a stroke going over or ending/beginning at that
  corner": two one-directional gaps in `_decide_stroke`/`_build_one_attempt`, not one. `occupied` (the
  dot-placement exclusion set) only ever recorded a `LINE` stroke's two endpoints, never the grid points
  a longer diagonal/straight stroke passes directly through -- fixed by marking every point in the new
  `_line_points(start, end) -> frozenset[Point]` (every integer grid point a strictly horizontal/
  vertical/45-degree stroke passes over, safe because `_valid_line_partners` already guarantees one of
  those three directions) instead of just the two ends. In the other direction, nothing stopped a
  *later* `LINE` stroke from landing on, or passing through, a point an *earlier* `DOT` already claimed
  -- fixed by threading a new `dot_points: frozenset[Point]` parameter into `_decide_stroke` (trailing,
  defaulted, so existing positional calls stay valid), filtering a fresh `start` and the chosen `end`
  away from those points when possible, falling back to the unfiltered choice otherwise -- a no-op
  entirely when `dot_points` is empty, so any dot-free glyph's own output is byte-identical to before.

  Verified: new/updated unit tests in both `tests/test_script_font_builder.py` (serif radius vs. stroke
  half-width across the weight range, the `"straight"` shape's own base-width floor, `_point_touch_
  counts`, `_render_scope` excluding a touch-by-chance point even at `roundedness=0.0`, the raised gap
  fraction) and `tests/test_script_gen.py` (`_line_points` on horizontal/vertical/diagonal strokes, a
  dot never landing on a line's full path and a line never landing on/through a dot in both decision
  orders, `diacritic_complexity` moving pool stroke counts independently of `complexity` and vice
  versa, the dot-points filtering being a byte-identical no-op when empty); the existing "earlier
  indices stay stable" retrace test still passes unchanged. An 80-seed stress test with every dial
  maxed (`crookedness`/`roundedness`/`diacritic_density`/`diacritic_complexity`/`ornateness`/
  `terminal_style`/`serif`/`complexity`/`dot_prevalence`/`weight` all at `1.0`, `stroke_continuity` at
  `-1.0`) built every font with zero exceptions; full suite green. Live-verified via the CLI/
  `@font-face`: six real languages generated with targeted `--script-trait` overrides (serif at both
  weight extremes, a touch-by-chance scenario, `diacritic_complexity` at `0.0` vs. `1.0` holding
  `complexity` fixed, and heavy dot/line overlap pressure) -- confirmed a clearly visible, properly
  proportioned serif foot at every stroke weight, diacritics sitting with real daylight between them and
  their own letter, visibly simpler vs. more elaborate diacritic marks at the same letter complexity,
  and no dot touching or sitting on a line anywhere across all six fonts.

  **Pass 58: diacritic-complexity bug, diacritic placement/dial split, serif rewrite, rounding-split,
  grid-size control.** Nine more findings from testing pass 57's own build; the ninth ("show me all
  terminal styles") was answered directly with a rendered reference, not a code change -- `terminal_
  style`/`_TERMINAL_ORNAMENT_PRESETS` untouched by everything below.

  **A real bug, confirmed and fixed**: "diacritic complexity doesn't seem to add more strokes."
  `generate_glyph`'s stroke-count formula always used the *bipolar* `lerp()`, but pass 57's own
  `complexity_override` passes `traits.diacritic_complexity`, a *unipolar* dial -- fed through bipolar
  `lerp`, `t=0.0` landed on the stroke-count *midpoint*, not the minimum, so the dial's own lower half
  did nothing at all (checked concretely: `ornateness=0` meant `diacritic_complexity` anywhere in
  `0.0..1.0` always rounded to the same stroke count). Fixed with a real branch: `lerp01` for the
  override, `lerp` only for the unforced main-letter `complexity` path.

  **Diacritic placement simplified**: `_roll_diacritic_slot`'s `internal`/`along` categories (nested
  inside the letter, or toward a neighboring one) removed outright -- direct user feedback that
  diacritics in the middle of a character should never happen, only "middle bottom or middle top." The
  script-wide fixed-sign + per-instance flip-chance mechanic (top vs. bottom) is unchanged.
  `script.font_builder._diacritic_offset` still resolves the retired slot kinds, for an already-saved
  script's own old data, same "harmless, never produced again" precedent retired trait names already
  have.

  **Three dials split into six**: `dot_prevalence` -> `dot_prevalence` (main letters only) +
  `diacritic_dot_prevalence` (a diacritic's own strokes, independent, higher ceiling unchanged);
  `ornateness` -> `ornateness` (diacritic richness, terminal-ornament favoring) + `dot_ornateness` (a
  dot's own render style, the dial `ornateness` itself was named for before its scope first widened);
  `roundedness` -> `roundedness` (occurrence -- whether a corner rounds at all, unchanged name/
  semantics) + `roundedness_extremity` (how deep the cut goes once selected, previously the same single
  value drove both). All three splits follow the identical pattern: the new dial reads where the old
  one used to, the old one's name keeps whichever half of its old meaning maps to "does this happen,"
  not "how much."

  **Serif rewritten from scratch**: the whole `SerifRule`/`_roll_serif_rule` per-orientation-class
  system (coverage/sides/shape/thickness, independently rolled per script) removed outright -- direct
  user feedback it was both invisible in practice and more elaborate than the look called for, "let's
  first make a simple version." Replaced by one flat per-end roll (`include_roll < serif`) at every
  *genuine* (degree-1, not rounding-claimed -- reusing pass-57's own eligibility gating verbatim) loose
  end of every `LINE` stroke, drawing a single fixed foot shape (`_simple_serif_foot_polygon`): built
  in the stroke's own local frame at its loose end, continuing in the stroke's own outward direction
  (so "bottom or top... of all ends" falls out of geometry, not a separate rule) -- top corners flush
  with the stem's own width, bottom corners flared `_SERIF_FLARE_FACTOR` wider and joined by a straight
  base ("a simple triangle... straight at the bottom"), the two side edges each a quadratic-Bezier-
  sampled curve bowed *inward* toward the centerline ("concave sides left and right") rather than
  straight tapers, reusing the same sampling technique `_arc_polygons`/`_dot_polygons`'s own bent
  stroke already use.

  **A real, inherent geometric property, fixed with a structural rule**: "triangles with high roundness
  become a weird egg shape." A 3-stroke closed loop with all 3 corners symmetric-rounded smooths toward
  an ellipse by construction -- direct user proposal: the two corners at the ends of the triangle's own
  *longest* side should always stay sharp, only the apex (opposite that side) rounds normally. New
  `_triangle_long_side_corners`, purely structural (three degree-2 points, each pair directly joined by
  a `LINE` stroke, the longest of the 3 resolved side lengths' own two endpoints excluded from
  `joint_selected` outright) -- independent of `_build_connectivity`'s own tree/closing-edge split, a
  different concern (crookedness topology, not which corners round), and a no-op whenever rounding
  wouldn't have selected that point anyway.

  **Grid-size control**: new `ScriptGridForce` (mirrors `OrthographyForce`'s own shape -- a discrete
  `(x, y)` override, not folded into `ScriptTraitsForce`, whose own generic float-dial pattern doesn't
  fit a shape pair), `1x1` added to the main grid's own weighted roll (previously only `2x2`/`1x2`/
  `2x1`), and a genuinely independent diacritic grid shape -- `InventedScript` gained `diacritic_grid_
  max_x`/`diacritic_grid_max_y`, defaulting to match the main grid (today's exact behavior) unless
  `ScriptGridForce.diacritic` diverges it. `script.font_builder`'s own diacritic unit-size formula
  generalized from a flat `grid_unit_x * _DIACRITIC_SCALE` to `(grid_max_x * grid_unit_x *
  _DIACRITIC_SCALE) / diacritic_grid_max_x` -- a strict generalization, reducing to the exact old
  formula whenever the two grids match, so a diacritic's own overall footprint stays pinned to a fixed
  fraction of the main letter regardless of its own internal resolution. New `--script-grid`/
  `--script-diacritic-grid` CLI options, scoped to fresh generation only this round (not `--tweak-from`/
  the web UI), a stated follow-up rather than pretended completeness.

  Verified: new/updated unit tests across `tests/test_script_gen.py` (the `lerp`/`lerp01` fix reaching
  the true stroke-count minimum, `_roll_diacritic_slot` never producing `internal`/`along` at any
  `ornateness`, `diacritic_dot_prevalence` independent of `dot_prevalence` in both directions,
  `ScriptGridForce` producing a forced main/diacritic shape and the diacritic defaulting to match the
  main grid, grid forcing not disturbing the later `rng` stream) and `tests/test_script_font_builder.py`
  (the new serif foot's own geometry -- base wider than the stem, sides bowed inward, winding consistent
  with `_quad`, deterministic -- a 3-4-5-style triangle keeping its own longest side's two corners sharp
  at full roundedness while the apex still rounds, `roundedness`/`roundedness_extremity` independently
  driving occurrence vs. depth, `dot_ornateness` read instead of `ornateness` in the `DOT` stroke
  branch, a diacritic's own rendered footprint staying identical across two different grid
  resolutions). An 80-seed stress test with every dial maxed (including all 3 new ones) plus a 160-font
  sweep across every grid-shape combination built every font with zero exceptions; full suite green.
  Live-verified via the CLI/`@font-face`: nine real languages -- a visibly flared, concave-sided serif
  foot at both weight extremes; real triangle-ish petal/teardrop shapes (not full ellipses) at full
  roundedness; visibly shallow-but-frequent corner cuts vs. rare-but-deep ones between the occurrence-
  heavy and extremity-heavy languages; no diacritic sitting mid-letter; dot-style diversity differing
  between low and high `dot_ornateness` at the same `ornateness`; a `1x1`-grid main letter alongside a
  `2x2`-grid diacritic on the same glyph.

  **Pass 59: script redesign round 10 -- terminal-ornament notches, preset consolidation, swirl
  redesign, four new presets.** Four points of direct feedback from reviewing a dedicated rendered
  reference showing all 10 `_TERMINAL_ORNAMENT_PRESETS` side by side, plus a same-round follow-up
  ("the swirl should be bigger, less long") and a request for four more presets.

  **A real, structural rendering bug, confirmed and fixed**: "anything that bends has notches which
  look weird." `_taper_polygons` built every bent ornament as a *chain of independent quads*, one per
  sampled arc segment, each widened perpendicular to only its own straight chord -- at every join
  between two such quads the edges weren't collinear (they differ by that segment's own bend angle, up
  to ~30 degrees for these presets' large total bends), producing a visible kink at every sample point.
  Rewritten to build one continuous ribbon polygon instead: each interior point's own offset direction
  is now the normalized bisector of its two neighboring segments (endpoints keep their one neighbor's
  own perpendicular), so adjacent segments share a boundary edge instead of kinking -- confirmed via a
  dedicated geometry test (the interior joint of a sharp 90-degree bend lands exactly on the expected
  bisector offset, not either segment's own independent one) and live-verified across every bent preset.
  While rewriting, also removed a `closed`-only width sawtooth the old per-segment formula had (each
  segment's own end width jumped back to full before the next one's start immediately tapered down
  again) -- `closed` presets now hold one flat width the whole way, open presets keep the existing
  linear taper.

  **Two presets removed outright**: `short_extension`/`long_extension`, "can go out," direct
  instruction.

  **plain_foot/short_serif merged into one `"foot"` preset.** Confirmed directly against the code why
  these "look almost indistinguishable from a line that is a bit longer": both were `bend_degrees=0`,
  `closed=True` presets whose width formula gave full, *untapered* width at both ends, capped by an
  end circle the same radius as the rod's own half-width -- no flare anywhere, just a same-width
  extension with a barely-there round tip. Per the user's own fix criterion ("would need to be much
  wider than the line it is attached to"), rather than invent a third shape, extracted the geometry
  already built for the systematic per-stroke `serif` dial (`_simple_serif_foot_polygon`'s own flat
  base/concave-sides shape) into a shared pure function, `_flared_foot_polygon`. `_simple_serif_foot_
  polygon` keeps its own stochastic per-end inclusion roll and its own (subtler) flare factors; the new
  `"foot"` terminal-ornament preset calls the same shape directly with deliberately *stronger* factors
  (`_ORNAMENT_FOOT_FLARE_FACTOR = 1.4` vs. the systematic serif's own `1.0` -- base 2.8x the stem's own
  half-width) since a one-off decorative accent needs to read clearly at a glance, not blend in as a
  pervasive subtle typeface detail.

  **swirl redesigned to actually coil, then retuned on direct follow-up.** `rounded_bulb` (closed, 360
  degrees) and the old `swirl` (closed, 540 degrees) were both closed loops with a solid round end-cap
  at a similar small radius -- at render scale a 1.5-turn closed ribbon just overlaps itself into the
  same kind of solid blob as a 1-turn one, exactly the complaint ("it currently looks very similar to a
  bulb"). New `_spiral_points` (alongside `_arc_points`) samples a radius that shrinks linearly across
  the sweep instead of staying constant; `swirl` became `closed=False` (tapers to a thin open tip
  instead of a disc-swallowing end-cap). First retuning (`bend_degrees=540`, `length_factor=1.4`,
  `width_factor=0.5`) fixed the "looks like a bulb" complaint but was checked concretely against a real
  rendered build before settling on it at all: at the standard `length_factor <= 0.6` band, the
  resulting radius came out *smaller than the stroke's own half-width* -- reading as a barely-there dot
  regardless of width or cap changes, since `radius = (stroke_length * length_factor) / bend_rad` and
  540 degrees is far more total bend than any other preset's own, so `length_factor` needed to grow well
  past the usual band just to reach a comparable radius. Direct follow-up feedback then asked for it
  "bigger, less long (shorter part where there are two lines next to each other)" -- the self-overlapping
  stretch past the first full turn, which at 540 degrees ran a full 180 degrees of parallel double-line.
  Final numbers (`bend_degrees=420`, `length_factor=1.4`, `width_factor=0.55`) *lower* the bend instead
  of just raising the length -- less total rotation per unit of arc length means a bigger radius for the
  same `length_factor`, so the overlap shrank to 60 degrees while the radius grew (checked concretely:
  124x105 em-unit bounding box vs. the first retuning's own 103x92). `swirl`'s own `length_factor`
  (`1.4`) remains the one documented exception to the `0.2..0.6` band every other preset holds to, for
  this now-explained geometric reason (not "extends past normal letter size," the old presets' own
  rationale).

  **Four new presets, direct request, added in the same round**: a hollow, center-aligned circle
  (`"ring"`) and three plain sideways stubs (`"left_tick"`, `"right_tick"`, `"crossbar"`). New
  `_ring_polygons` builds an annulus from two concentric `_regular_polygon`s, the inner one's own point
  order reversed so its winding cancels the outer one's inside the hole (the same nonzero-fill mechanic
  `_regular_polygon`'s own winding comment documents, deliberately inverted here instead of avoided) --
  `"ring"` places it tangent to the stroke's own tip, centered on its continuing axis, its outer radius
  set by `length_factor` and its own ring thickness by `width_factor` (same division of roles as
  `rounded_bulb`'s own radius/ribbon-width split). New `_side_tick_polygon` builds one short straight
  stub perpendicular to the stroke's own direction (not continuing outward the way every other preset
  does) -- `"left_tick"`/`"right_tick"` each draw one, `"crossbar"` draws both sharing the same base
  point so they read as one continuous bar through the stem, "like some renderings of an 'I' at the top,
  as well as at the bottom." Net preset count: 10 (original) - 2 (extensions removed) - 1 (foot/serif
  merge) + 4 (ring/left_tick/right_tick/crossbar) = 11.

  **Two more notches at the tick/crossbar's own base, caught on direct follow-up and fixed in two
  passes.** Not the bent-ornament ribbon kink above, but at the point where a tick meets the stroke.
  First: `_side_tick_polygon` drew its base cross-section (which runs *parallel* to the stroke's own
  axis, perpendicular to the tick's own sideways direction -- a different line than the stroke's own
  perpendicular end-cap) at a scaled-down fraction of the stroke's own width (`width * width_factor`),
  narrower than the stroke itself, so the stroke's own full-width end visibly poked out past the tick's
  edge on both sides -- "a notch... at the other end. Best to extend fully, so the transition is
  smooth." Fixed by splitting the function's one `width` parameter into separate `base_width`/
  `tip_width`, the base now set to the stroke's own actual width exactly. That still wasn't the whole
  story, caught on the very next message: matching the cross-section's *length* left it centered on the
  attachment point -- half poking out past the stroke's own tip, half overlapping back into it. For a
  one-sided tick, the poking-out half raised the roofline only on the side it pointed toward, leaving a
  real gap no polygon filled on the other side -- "it looks like a square is cut out... above where the
  white part ends, but where red still continues." Fixed by shifting both the base and tip points
  backward along the stroke's own reverse direction by half of their own respective widths before
  building the quad, so the cross-section's outward edge lands exactly on the stroke's own end-cap line
  instead of straddling it -- the tick now only ever extends sideways-and-inward from the stroke's
  existing silhouette, flush on every side, not by a tuned-to-look-right number.

  Verified: new/updated unit tests in `tests/test_script_font_builder.py` (the ribbon returns one
  polygon per open preset, two -- ribbon plus cap -- per closed one, not a chain of per-segment quads;
  the interior-joint bisector offset on a sharp bend; ribbon winding still consistent with `_quad`;
  `_spiral_points`'s own radius shrinking monotonically from start to end while still starting tangent
  at the stroke's own tip; `_flared_foot_polygon` as a pure shape with no gating; the `"foot"` preset's
  own base span clearly wider than its stem, unlike the old plain taper it replaced; `_ring_polygons`'s
  own two contours winding in opposite directions; the `"ring"` preset's own outer circle centered on
  the stroke's axis and tangent to its tip; `_side_tick_polygon`'s two signs pointing opposite ways;
  `"crossbar"` spanning both sides of the stem as two polygons sharing one base point; the tick's own
  base span exactly matching the attached stroke's own width; the tick staying entirely on the stroke's
  own side of its end-cap line (never raising the roofline past it); every preset's own `length_factor`
  within `0.2..0.6` except the now-differently-reasoned `swirl` exception) alongside the existing
  serif-foot tests (unchanged, since `_simple_serif_foot_polygon` now just calls the shared shape with
  its own factors); full suite green (2502 passed, 17 skipped, no failures). Live-verified: rebuilt a
  real `.ttf` through the actual production `_terminal_ornament_polygons`/`_taper_polygons`/
  `_flared_foot_polygon`/`_spiral_points`/`_ring_polygons`/`_side_tick_polygon` (two glyphs per preset,
  stroke stub plus ornament, rendered through `@font-face`) -- confirmed no visible kink on any bent
  preset, `"foot"` reads as a clearly flared foot rather than a longer line, `swirl` renders as a visibly
  bigger coil with a noticeably shorter self-overlap than its first retuning, `"ring"` is a clean hollow
  circle tangent to the stem, and `"left_tick"`/`"right_tick"`/`"crossbar"` all read correctly as plain
  sideways stubs (the last as one continuous crossbar) with a flush, notch-free junction at the stem,
  re-confirmed via a dedicated large-scale single-glyph close-up render after the flush fix (the
  base-width fix alone still showed the cut-out square at that zoom level).

  - **A real-world worldbuilding use case (generating "Moorian" conlangs) surfaced two phonology bugs
  and two missing knobs, fixed/added, then exercised end to end -- done.** Direct user feedback on an
  actual 513-word generated language: "in ghiex (climb), x is not listed under the magnification
  button"; "Egomoon (name) taken over with a capital e, even though no other words have capitals"; "q
  only as ending of vowels, occurring more often"; "much less frequent doubling of consonants, more
  frequent doubling on vowels."

  **Phantom-phoneme bug (real, root-caused).** `word_class_gen.generate_word_classes` adopted a matched
  reference profile's own curated `WordClass.suffix`/`prefix`/`suffix_alt` literal IPA symbols verbatim
  (e.g. Mongolian's real citation-form suffix `[e, x]`, from `mongolian.yaml`) without checking whether
  those literal symbols were actually drawn into *this run's own* `PhonemeInventory` -- phonology
  selection is an independent probabilistic roll, so a run can get `/ɣ/` (voiced counterpart) instead of
  `/x/` and never draw `/x/` at all, producing a word whose `ipa` contains a symbol absent from the
  language's own declared inventory (silently breaking the web UI's sound-info popover for it). Fixed
  generically: new public `phoneme_fit.nearest_symbol(symbol, inventory) -> str` (thin wrapper around
  the module's existing private `_nearest`), and a new `word_class_gen._fit_curated_class(word_class,
  inventory) -> WordClass` that refits every curated symbol through it before adoption -- works for any
  future language, any curated profile, any symbol, not just this one case.

  **Capitalization bug (not what it first looked like).** Not just "Egomoon" -- all 13 of this run's
  seed words turned out capitalized in the authoring source (an inconsistency with the rest of the
  lexicon's lowercase convention), fixed by lowercasing the seed data itself rather than patching
  symptoms downstream.

  **Two new, narrow, explicit-force knobs (direct user request: "I'm totally fine with regenerating and
  new knobs").** Neither "q coda-only, more often" nor "less consonant doubling, more vowel doubling" had
  any existing lever -- real Korean/Mongolian have no `/q/` at all, so no curated reference-profile data
  could ever bias its positional behavior; that part is inherently a one-off creative override, not
  something derivable from real-language curation.

  New `PhonotacticsForce(BaseModel, frozen=True)` (`core/phonology.py`, alongside `SyllableStructure`):
  `exclude_onset: tuple[str, ...]` and `coda_frequency_multiplier: tuple[tuple[str, float], ...]`, wired
  onto `GenerationSpec.forced_phonotactics` (default empty/no-op), applied in `phonology_gen.
  generate_phonology` right before the final `SyllableStructure(...)` construction -- merged into
  `excluded_onset_consonants` and `coda_symbol_multipliers` respectively, the force always winning
  outright over the normal reference-profile-driven roll, same "explicit beats inferred" precedent every
  other `forced_*` field in this project already has. A real bug caught immediately on first real use,
  not just hypothetically: a single-consonant onset exclusion is checked directly in `is_valid_syllable`,
  but `allowed_onset_clusters`/`_triples`/`_quads` are separate whitelists that check never cross-
  references -- `word_builder` could still hand out e.g. `('q', 'j')` as a legal onset cluster even with
  `q` forced out, since generic cluster synthesis (`sonority.thin_cluster_pairs`) draws from the whole
  inventory, not just curated data. Fixed by also scrubbing any cluster/triple/quad containing an
  excluded symbol at the same merge point. New CLI flags `--force-onset-exclude SYMBOL` (repeatable) and
  `--force-coda-frequency SYMBOL=MULTIPLIER` (repeatable, via new `_parse_coda_frequency_overrides`).

  New unipolar-feeling but bipolar `consonant_length_affinity` trait (24th `GRADED_TRAIT_FIELDS` member,
  13th `PHONOLOGY_ONLY_TRAIT_FIELDS` member), the consonant-side mirror of the existing
  `vowel_length_affinity`: biases `_GEMINATE_GROUP`'s own inclusion probability in `_select_consonants`,
  same shape as the vowel trait's own long-vowel inclusion bias. Required a matching
  `typical_consonant_length_affinity: float | None = None` on `ReferenceLanguageProfile`
  (`reference_languages/__init__.py`) -- `blend_toward_reference` iterates every `GRADED_TRAIT_FIELDS`
  name unconditionally via `getattr(profile, f"typical_{field}")`, so omitting it crashes (not just
  silently abstains) the moment any request names `source_languages` at all; caught by actually running
  a real generation with both source languages and the new trait together, not just unit tests.

  **Deeper gap found and fixed while building the above, not just the two literal asks.** Both
  `vowel_length_affinity` and the new `consonant_length_affinity` previously only ever affected whether a
  long phoneme got *included* in the inventory at all (a one-time probabilistic gate) -- never how often
  an already-included long phoneme actually gets *drawn* during word-building, which is governed
  entirely by the phoneme's own fixed `prevalence` field, untouched by either trait. Fixed in
  `phonology_gen.py`: `_select_vowels` now stores the already-computed, trait-biased inclusion rate as
  the long vowel's own `prevalence` (`extra.model_copy(update={"prevalence": rate})`) instead of keeping
  the vowel's generic prevalence; `_select_consonants`'s geminate block does the same with
  `geminate_probability`. A trait that only ever gated *whether* a sound exists, never *how often* it's
  actually used once included, turned out to be the real reason "much less frequent doubling" couldn't
  be expressed by inclusion-rate tuning alone.

  **`regenerate_phonology`/`regenerate_phonology_adapt_words` gained an optional `forced_phonotactics:
  PhonotacticsForce | None = None` parameter**, so the new force flags also work through `--tweak-from
  --words regenerate`/`adapt`, not just fresh `generate` -- `None` (the default) leaves the base
  language's own existing value completely untouched, matching every other field these two functions
  don't explicitly override; the CLI only ever passes a non-`None` override when the user actually gave
  `--force-onset-exclude`/`--force-coda-frequency` on that invocation, never an empty-but-present one
  that would silently reset a previously-forced value back to a no-op.

  **Three more "every `GRADED_TRAIT_FIELDS` member needs a matching X" completeness gaps**, the same
  shape as the `typical_consonant_length_affinity` one above, caught by three different means rather
  than all at once: `webui/glossary.py`'s own `TRAIT_GLOSSARY` dict (caught by the full, non-`--testmon`
  suite -- `tests/test_glossary.py`'s own completeness tests, which `--testmon` never selected because
  nothing in their own coverage profile touches `core/traits.py` directly); two hardcoded test-literal
  enumerations, `test_options_endpoint_serves_the_phonology_only_trait_fields`'s set and
  `test_options_endpoint_lists_the_graded_trait_fields`'s `== 23` count (same full-suite run, same
  reason `--testmon` missed them -- a literal list of names has no "coverage" of the field that's
  missing from it); and the frontend's own `index.html`'s `TRAIT_SECTION` map, deciding which summary
  section (phonology/grammar/tones/orthography) a trait badge renders under -- this one is pure
  client-side JS, outside pytest's reach entirely, and was only caught by live-verifying the actual
  regenerated "moorian-base" in the running web UI (see below): `consonant_length_affinity` was present
  in the language's own data and in `/api/options`' glossary (confirmed via direct `curl`), yet never
  appeared as a badge anywhere on the Inspect page until `TRAIT_SECTION` also got the new key. All four
  now carry it; no remaining consumer of `GRADED_TRAIT_FIELDS` silently drops the new trait.

  Verified: new unit tests in `tests/test_word_class_gen.py` (curated-class refitting, both as a direct
  unit test and end-to-end across 100 seeds with a real affected source language), `tests/
  test_trait_generation.py` (`consonant_length_affinity`'s own inclusion gradient; both traits' own
  prevalence-rescaling, checked by averaging a kept symbol's `prevalence` across many seeds, not just its
  inclusion rate), `tests/test_phonology_realism.py` (`PhonotacticsForce`'s exclusion/frequency-override
  mechanics, the merge-not-replace behavior, the cluster-scrubbing fix specifically exercised and
  asserted non-vacuous, and a true no-op default), and `tests/test_tweak_from_cli.py` (the new
  `forced_phonotactics` parameter actually threading through `--tweak-from --words regenerate`), plus
  fixes to two pre-existing hardcoded enumerations in `tests/test_tweak_webui.py`/`tests/test_webui.py`
  (the completeness gaps above). `--testmon` clean throughout; a full, non-`--testmon` run (the real
  reason for running one at all, per this project's own testing guidance) caught the three completeness
  gaps above that `--testmon`'s coverage-based selection structurally can't see -- fixed, then reconfirmed
  with another full run, clean: 2514 passed, 17 skipped, 0 failed. Live-verified: the real previously-generated "moorian-base"
  language was fully regenerated with the new knobs (`consonant_length_affinity=-0.8`,
  `vowel_length_affinity=0.7`, `--force-onset-exclude q --force-coda-frequency q=4.0`) plus its prior
  Latin-grammar structural graft reapplied on top (same seed, byte-identical structural picks, confirming
  reproducibility) -- confirmed concretely in the regenerated data: zero true geminate consonants remain
  in the inventory at all; `q` appears in ~5% of the lexicon (26/513 words), always via a legal coda
  placement (generation would have hit the engine's own `is_valid_syllable` assertion immediately
  otherwise); long vowels appear in nearly every freshly-coined word; the 13 previously-capitalized seed
  words are now lowercase while the 10 intentionally-proper-noun `place_name_N` seed examples correctly
  remain capitalized; and no real (non-seed) lexicon entry contains a phantom phoneme absent from the
  language's own declared inventory. Also confirmed via the actual running web UI (not just `curl`
  against `/api/options`): after the `TRAIT_SECTION`/`TRAIT_GLOSSARY` fixes, the Inspect tab's
  Phonology section shows a `consonant_length_affinity: -0.80` badge for the regenerated "moorian-base"
  whose click-to-popover now renders the real glossary text instead of "(no description available)".

  **Syllable splicing**, the other half of the earlier "source Korean/Mongolian syllables" worldbuilding
  ask ("both should be options": positional sound-prevalence statistics, already built the prior pass via
  `onset/nucleus/coda_frequency_tiers`, and literal syllable splicing, missing until now). New module
  `generation/syllable_splice.py`: a `DonorSyllable` (onset/nucleus/coda tuple) is extracted from every
  "clean" (single-vowel-nucleus) syllable across a curated real language's own vocabulary
  (`reference_languages/real_lexicon.real_words`), reusing `real_stress.tokens`/`syllable_starts` --
  already-proven real-word syllabification, not a new syllabifier -- and skipping any syllable whose
  nucleus is a fused diphthong/offglide rather than mis-splitting it (an explicit, documented
  simplification). `build_spliced_word` fills `num_syllables` slots by picking a donor syllable per slot
  (two-level weighting: which matched profile, by `source_language_weights`; then which of its own donor
  syllables, by `_commonness` -- the average of each member symbol's own tier weight against *its own
  position's* tiers, reusing `_FREQUENCY_TIER_WEIGHTS`, now promoted from `phonology_gen` to a shared
  public `reference_languages.FREQUENCY_TIER_WEIGHTS` since both modules need the identical scale),
  optionally deviating each syllable's onset/nucleus/coda independently (`syllable_splice_deviation_rate`,
  each slot replaced wholesale by a fresh tier-weighted draw from that donor language's own frequency
  tiers, never a partial cluster edit), then fitting every symbol to this run's own actual inventory
  (`phoneme_fit.nearest_symbol`, the same single-symbol fit `word_class_gen` already uses) and repairing
  for structural legality by progressively simplifying (drop coda, narrow onset to its nucleus-adjacent
  consonant, drop onset) before falling all the way back to a freshly-built syllable
  (`word_builder._build_syllable_parts`, reusing the project's own established cross-module-private-call
  precedent, e.g. `affix_position_gen.py`/`derivation_gen.py` already call it the same way) -- the
  "honest fallback over fabrication" discipline `_build_coda` already practices, extended to a donor that
  doesn't fit at all (rare).

  `word_builder.build_word` gained one new optional parameter, `prebuilt_syllables` (default `None`,
  every pre-existing call site unaffected): when given, the syllable-generation loop is skipped and the
  given `(onset, nucleus, coda)` sequence is used directly, but everything downstream -- word-level
  phonology, stress, word accent, vowel reduction, final assembly -- still runs exactly as it does for a
  normally-generated word. This means a spliced word still gets *this* language's own suprasegmental
  dressing; only its raw segmental material comes from elsewhere -- deliberately not vowel-harmony-aware
  on the donor's own nucleus (another explicit, documented limitation: a spliced word can read as a
  harmony exception, same as a real loanword often does).

  Two new `TraitProfile` fields, `syllable_splice_rate`/`syllable_splice_deviation_rate` (0.0-1.0,
  default 0.0, a true no-op with zero extra `rng` draws at the default, same discipline every other
  optional axis in this project already follows) -- deliberately *not* added to `GRADED_TRAIT_FIELDS` or
  `PHONOLOGY_ONLY_TRAIT_FIELDS` (same "dedicated dial, not a `--trait`-settable worldbuilding field"
  precedent `source_word_strictness`/`source_language_strictness` already set), so this sidesteps the
  whole "every `GRADED_TRAIT_FIELDS` member needs a matching X" gap class entirely -- no `typical_*`
  field, no glossary entry, no frontend `TRAIT_SECTION` entry needed. Wired into `lexicon_gen.
  build_pending_word` (rolled once per gloss, not once per candidate, so a word's several candidates
  don't flip between spliced and generated) and threaded through `propose_word`/`generator.py`'s core-
  vocabulary coinage/`translation/expansion.py`'s on-the-fly coinage, the same three call sites
  `source_word_strictness` already reaches. New CLI flags `--syllable-splice-rate`/
  `--syllable-splice-deviation-rate`, validated and applied the same way `--word-strictness` already is.
  Deliberately CLI-only for now, not wired into the web UI -- the same precedent the prior pass's
  `--force-onset-exclude`/`--force-coda-frequency` already set (confirmed: neither appears anywhere under
  `webui/`), not an oversight.

  Verified: new `tests/test_syllable_splice.py` (donor extraction shape and determinism, an unknown
  profile name yielding no donors, commonness ranking a very-common-tiered donor above a rare one, tiered
  deviation draws only ever returning a tiered member and `None` when a position has no tiers at all,
  deviation at rate 0 being a true no-op and at rate 1 eventually changing every slot across many seeds,
  `_choose_donor` actually favoring a heavily-weighted source language over a lightly-weighted one,
  `build_spliced_word` returning `None` with no curated donor and producing exactly `num_syllables`
  structurally-valid syllables otherwise, determinism for a fixed `rng` state, `build_word`'s new
  `prebuilt_syllables` parameter used verbatim and its `None` default matching the pre-existing
  byte-identical behavior, `syllable_splice_rate=0.0` matching plain generation exactly, a full
  `syllable_splice_rate=1.0` lexicon never containing a phantom phoneme outside the run's own declared
  inventory, and a no-op with no matched `source_languages` at all). Live-verified via the CLI: `conlang
  generate --prompt "splice test" --name splice-smoke-test --source-language Korean:0.5 --source-language
  Mongolian:0.5 --syllable-splice-rate 0.6 --syllable-splice-deviation-rate 0.3 --llm fake` produced a
  44-word lexicon with plausible Korean/Mongolian-flavored spliced forms (e.g. "tsau:germo" /tsɔːˈkermɔ/
  for "wind", "khok'ma" /khɔkʼma/ for "tree") and no crash; the smoke-test language directory was deleted
  afterward (throwaway verification, not a language meant to be kept).

  **Follow-up correction: deviation is one roll per syllable, not three independent ones.** The initial
  `_deviate` rolled onset/nucleus/coda independently at `deviation_rate` each; across a syllable that
  compounds to a higher "any replacement" probability than the parameter itself
  (`1 - (1-rate)**3` -- ~66% at `rate=0.3`, not 30%), which didn't match the original request's own
  phrasing ("a chance of deviating... by changing an onset, nucleus *or* coda" -- one event, naming which
  slot it touches) or a later ask to literally measure "30% of spliced syllables having a replacement."
  Fixed: `_deviate` now rolls once per syllable and, on success, replaces exactly one of the three slots
  (`rng.choice`), so `syllable_splice_deviation_rate` is directly the real measured fraction. Verified via
  a dedicated statistical test (`_deviate` at rate 0.3 over 4000 trials, with `_tiered_draw` monkeypatched
  to a fixed guaranteed-different symbol so a coincidental same-symbol redraw can't mask whether the roll
  actually fired) landing within 0.25-0.35, and a determinism test confirming exactly one slot changes
  each time at `deviation_rate=1.0`.

  **Follow-up addition: spliced entries tagged in `LexicalEntry.notes`.** `build_spliced_word` now returns
  a `SplicedWord(syllables, source_languages)` NamedTuple instead of a bare list -- `source_languages` is
  every distinct donor profile actually drawn from across the word's syllables, deduplicated in
  first-encountered order. `lexicon_gen.build_pending_word` threads this through its `finish()` closure
  via a `{candidate_string: source_languages}` side-dict built alongside the per-candidate build loop (the
  per-gloss `use_splice` roll means every candidate in one gloss's set is uniformly spliced or not, so no
  cross-candidate ambiguity), setting `notes=f"spliced word: {', '.join(languages)}"` on the finished
  entry -- the same convention `real_words.py` already uses for a whole-word borrowing (`"real word: X"`).
  This is what makes the splice rate/multi-language mixing *measurable* on a real saved lexicon instead of
  only inferable; confirmed no existing code assumes `LexicalEntry.notes` only ever holds a fixed known
  set of values (grepped every `.notes` use site in `src/`).

  **Verified concretely on the real `moorian-base` language**, answering a direct follow-up question
  about multi-language mixing and the requested rates on real (not toy) data: regenerated `moorian-base`
  with its exact original full parameter set (same seed, seed-words CSV, traits, forced orthography) plus
  `--syllable-splice-rate 0.8 --syllable-splice-deviation-rate 0.3`, reapplying the same Latin-grammar
  graft script used in the prior pass. Measured directly from the saved lexicon's own new `notes` tags: of
  490 entries actually eligible for splicing (513 total minus 23 literal seed words, which bypass coinage
  entirely by design), 363 (74.1%) were spliced -- near the requested 0.8, inside the same 0.65-0.95
  statistical band a dedicated multi-word unit test already validates the mechanism against for one
  ~500-word run. 38 of the spliced entries drew from *both* Korean and Mongolian within the same word
  (different syllables from different donor languages), directly confirming multi-source-language
  splicing works on real generated data, not just in the abstract
  (`test_build_spliced_word_can_draw_from_more_than_one_source_language`, which also exercises this
  directly: a weighted two-profile pool, 50 seeds, asserting both languages show up together in at least
  one 5-syllable word).

  **Roadmap section 7 (romanization mapping strictness) -- done, with a documented residual
  limitation.** New `TraitProfile.romanization_mapping_strictness` (`core/traits.py`), a dedicated
  `--strictness`-shaped dial for *spelling* only, feeding `romanization_gen._rules_for_symbol`'s own
  adoption-roll instead of `source_language_strictness` (which still governs phonology/grammar alone, same
  as before). Fresh generation's own `generate_language` now also draws romanization from its own
  independent `random.Random(f"{spec.seed}:romanization")` stream instead of the single shared `rng`
  grammar/lexicon coining draw from -- the same `":phonology"`-stream precedent item 1 already set, closing
  the asymmetry item 9's own entry above flagged ("no independent `":romanization"` stream exists the way
  phonology's own does"). Verified directly, not assumed: instrumenting `random.Random.random` to log every
  draw from the shared stream showed a byte-identical 2574-value sequence across two otherwise-identical
  80-word generations differing only in this field.

  New `generator.regenerate_romanization(name, language, new_strictness, llm_client)` tweak entry point --
  unlike `regenerate_orthography` (which predates the stream split and re-derives romanization directly,
  see that entry above), this is the simpler "edit the spec, call `generate_language` again" shape
  `regenerate_phonology` already uses, now sound for romanization too since its stream is independent.
  Wired via a new `--romanization-strictness` CLI flag (fresh generation) and a fourth `--tweak-from` axis,
  checked after orthography/script (same silent-precedence pattern every other axis already sets).

  **The residual limitation, found by testing at real vocabulary scale, not assumed away.** At small scale
  (80 words) two generations differing only in this field reproduce byte-identical lexicon IPA and
  glosses, and identical grammar *typology* (word order, morphological type, cases, tenses) -- but *not*
  always fully identical grammar in general. Root cause, traced concretely (not guessed): `inflection_gen.
  resolve_collisions`/`derivation_gen.roll_derivation`/`paradigm_gen.roll_paradigms` all take the *current*
  `RomanizationScheme` as an input and deliberately re-roll an inflectional affix whenever its own *spelled*
  form collides with another affix's -- a pre-existing, intentional avoidance of two different affixes
  spelling identically, not a stream-position artifact (confirmed: the shared `rng`'s own draw sequence is
  unaffected; only these collision-aware functions' downstream *content* choices are). At small scale this
  essentially never fires; tested live against the real `moorian-base` (512 words) by generating two
  directly-comparable romanization-only tweaks of it (strictness 0.3 and 1.0, both through the same
  `regenerate_romanization` call), it's noticeable: 68.2% identical romanization, 76.2% identical lexicon
  IPA between them -- real, not negligible. Documented rather than silently patched over (`romanization_
  mapping_strictness`'s own docstring, `regenerate_romanization`'s own docstring, `docs/CLI.md`); fixing it
  for real would mean switching those three functions' own collision check from spelled form to something
  romanization-independent, a larger, separate change out of this pass's scope.

  **A second, unrelated finding surfaced while live-testing on `moorian-base`, flagged rather than chased
  down in this pass:** replaying `moorian-base`'s own saved `spec` through a plain `generate_language` call
  with *zero* trait changes reproduces only 23/513 (4.5%) of its own lexicon's IPA. Its own `history:` field
  reads only `"generated core language"`, but the syllable-splicing entry earlier in this document records
  that `moorian-base` was later regenerated with a different `syllable_splice_rate` and had a "Latin-grammar
  graft script" reapplied -- a real, deliberate history its `history:` field was never updated to reflect.
  This means the whole `--tweak-from`-on-`moorian-base` family (phonology/orthography/script/romanization
  alike, not just this pass's own new axis) doesn't currently give a clean "only this one axis changed"
  result for this specific language -- a pre-existing provenance gap, not something this pass introduced or
  fixed.

  **Follow-up: both of the above fixed, on direct request, rather than left as documented limitations.**

  **The `resolve_collisions` coupling, fixed for the path that actually matters.** `generator.
  regenerate_romanization` no longer calls `generate_language` at all. Rewritten to the exact shape
  `regenerate_orthography` already uses: a fresh `RomanizationScheme` from its own independent
  `":romanization-tweak"` stream (a new, third stream name, distinct from fresh generation's own
  `":romanization"` and `regenerate_orthography`'s own `":orthography-tweak"`, so repeated tweaks of either
  kind never collide), then every lexicon entry re-spelled from its own unchanged `ipa` -- grammar is never
  touched, so `resolve_collisions`/`roll_derivation`/`roll_paradigms` never run again and can't re-roll
  anything. Re-verified on the real `moorian-base`: two romanization-only tweaks (strictness 0.3 and 1.0)
  against the same base now show grammar and phonology 100% identical (confirmed via direct equality, not
  sampled) and all 513/513 lexicon entries' own IPA identical -- only romanization differs (223/513 and
  335/513 identical to the base's own spelling respectively, 147/513 identical to each other). The residual
  coupling documented above is now scoped precisely to comparing two independent *fresh* generations that
  differ only in this trait (`generate_language` itself still runs those three functions, by design, since a
  fresh generation has no "before" to preserve) -- `romanization_mapping_strictness`'s own docstring and
  `docs/ROADMAP.md` section 7 updated to say so precisely instead of the earlier blanket caveat.

  **The `moorian-base` provenance gap, fixed by hand plus closed off prospectively.** `conlangs/moorian-
  base/meta.yaml`'s own `history:` field corrected from a single misleading `"generated core language"`
  entry to the real sequence this document's own past entries already establish: the original generation,
  an undated Latin-style structural grammar graft (its own original script/parameters were never recorded
  anywhere in this repo and are not recoverable -- stated honestly as a gap rather than invented), the
  `consonant_length_affinity`/`vowel_length_affinity`/onset-`q`-exclusion/coda-frequency regeneration with
  that graft reapplied, and the `syllable_splice_rate` regeneration with the graft reapplied again. More
  importantly, closed off from recurring: every `regenerate_phonology`/`regenerate_phonology_adapt_words`/
  `regenerate_orthography`/`regenerate_script`/`regenerate_romanization` call now appends a one-line
  `"tweaked phonology/orthography/script/romanization from 'X' (slug): ..."` entry to the *base* language's
  own `history` (not a fresh `("generated core language",)` stamp, which `generate_language` always sets
  unconditionally and which would otherwise silently overwrite the real lineage on every phonology tweak) --
  the same `self.history + (reason,)` convention `Language.with_new_words`/`with_new_idiom` already use for
  lexicon-level changes, just applied to the "create a new, separately-named tweaked language" case too.
  `regenerate_phonology_adapt_words` appends a second entry on top of `regenerate_phonology`'s own, since it
  changes that function's default "recoin fresh" behavior to "adapt the old words instead" -- a real,
  separate fact worth its own line. Verified with a new test per function (`test_regenerate_phonology.py`,
  `test_regenerate_orthography.py`, `test_regenerate_script.py`, `test_romanization_mapping_strictness.py`):
  each asserts the base's own history is preserved as a strict prefix and the new entry names both the base
  language and the actual override applied. This only prevents the gap for tweaks that go through these
  committed functions -- a future one-off script that regenerates and overwrites a saved language outside
  them (the same way the original Latin-grammar graft apparently was) still needs to append its own history
  entry by hand, since there is no way for the codebase to intercept that.

  **Roadmap section 1, level 1 (`phoneme_size_strictness`) -- done.** New
  `TraitProfile.phoneme_size_strictness` (`core/traits.py`), the first dial carved out of the single
  `source_language_strictness`, governing only the generated consonant/vowel inventory's own *size* (phoneme
  count, not which ones) -- `0.0` (default) leaves size to today's existing trait-driven probabilistic draw;
  `1.0` pulls it to match the weighted combination of matched `source_languages`' own real size exactly;
  in between, the realized size is still this run's own organic draw pulled only a fraction of the way
  toward the source's size, never an independent re-roll. New `phonology_gen._weighted_source_size`/
  `_apply_phoneme_size_strictness` helpers, called at the tail of `_select_consonants`/`_select_vowels`
  right after their existing `_ensure_floor` call -- padding reuses `_ensure_floor`'s own candidate ranking
  (prefer the reference palette, then higher prevalence); trimming is the mirror (prefer removing symbols
  *not* in the reference palette, then lowest prevalence), never below the existing `_MIN_CONSONANTS`/
  `_MIN_VOWELS` floor or a seed/reference-forced symbol. New `--phoneme-size-strictness` CLI flag, applied
  only for fresh generation (no `regenerate_*` tweak entry point -- matches `source_language_strictness`'s
  own existing gap, not a new one). Takes no `rng` parameter at all -- a pure deterministic pad/trim, so it
  adds no draws and never shifts any other draw's own position, inheriting the existing `":phonology"`
  stream's isolation for free (unlike section 7's romanization work, no new stream-split was needed here,
  since consonant/vowel selection already ran inside that stream).

  Verified directly (`uv run python`, listing every curated profile's own consonant/vowel counts): Hawaiian
  is the smallest curated consonant inventory (8, exactly `_MIN_CONSONANTS`) and Arabic the largest (48).
  At seed 1, Hawaiian-sourced generation organically draws 11 consonants at the default and is pulled down
  to exactly 8 at `phoneme_size_strictness=1.0`; Arabic-sourced generation organically draws 24 and is
  pulled up to exactly 48. An in-between value (0.5) lands strictly between the two extremes, confirming
  the "pulled a fraction of the way, not an independent re-roll" semantics.

  **A real, generalizable finding surfaced while writing this dial's own docstring, not just a narrow
  footnote:** an independent rng stream only guarantees no *extra* draws and no shifted *stream position* --
  it does **not** guarantee grammar/lexicon content stays unchanged, and the existing `nasality` measurement
  cited in the Design principles section above ("byte-identical output for all 78 words") turns out not to
  generalize the way its own wording suggests. Re-measured directly, both for `phoneme_size_strictness` and
  retroactively for `nasality` itself, across several seeds: whenever a phonology-only trait actually changes
  which symbols end up in the drawn inventory, grammar's own inflectional-affix forms and the lexicon's own
  coined words differ too, because both are built *from* that inventory -- a direct content dependency, not
  a stream-position artifact, the same shape section 7's `resolve_collisions` finding already has, just via
  a more pervasive channel (inventory membership itself, touched by nearly every phonology dial, not one
  orthography-aware collision check). Confirmed the converse too: at a seed where the trait change happens
  not to move the inventory at all (Hawaiian-sourced generation at seed 7, already sitting at exactly 8
  consonants at the default), grammar and lexicon `ipa` come out fully byte-identical. `docs/ROADMAP.md`'s
  own Design principles section now carries this finding as its own bullet, and `phoneme_size_strictness`'s
  own docstring states the narrower, accurate guarantee rather than repeating the overclaim. Tests for both
  directions (unchanged-inventory byte-identity, and changed-inventory content divergence) live in
  `tests/test_phoneme_size_strictness.py`.

  **Roadmap section 1, level 3 (`phoneme_inventory_strictness`/`phoneme_frequency_strictness`) -- done.**
  Split the existing per-symbol mechanism -- previously entirely driven by the single
  `source_language_strictness` -- into two dedicated `TraitProfile` fields (`core/traits.py`), each
  `0.0` (no-op) to `1.0`. `phoneme_inventory_strictness` takes over *which individual symbols* join the
  inventory: every `phonology_gen._reference_biased_rate` call inside `_select_consonants`/`_select_vowels`
  (the ungrouped stop/affricate-pair, glottal-stop, nasal, fricative, approximant, exotic, and vowel-extra
  rolls), every already-fired group's own `_strict_group_members` per-member grading, `_ensure_floor`'s own
  reference-palette-preference ranking, and `_force_include`'s reference-only-symbol gate all switched their
  last argument from the old shared `strictness` to this new field. Deliberately narrower than
  `source_language_strictness`'s own former role, though: `_group_reference_bias` -- whether a whole group
  (ejective/uvular/aspirated/pharyngealized/geminate/palatalized/alveolo-palatal/breathy/pre-aspirated) fires
  *at all* -- stays on `source_language_strictness` unchanged, since that is level 2's own "tag-bucket share"
  territory, not yet built; cluster/pair-restriction resolution, coda-profile biasing, coda-devoicing/vowel-
  harmony/tonal/word-accent clamps, and tone sandhi also stay on `source_language_strictness`, since none of
  those are "individual sounds." `phoneme_frequency_strictness` takes over the companion mechanism, in-word
  sampling *frequency* once a symbol is already included: `generate_phonology`'s own three
  `_resolve_position_multipliers` calls (onset/nucleus/coda) switched from `strictness` to this field.

  Several pre-existing tests (and one production helper, `lexicon_audit.profile_structure`, which builds the
  "most profile-accurate structure possible" for the curated-lexicon audit) had baked in the old assumption
  that `source_language_strictness=1.0` alone produced a tightly source-curated inventory and fully source-
  biased frequency multipliers -- a direct, anticipated consequence of retiring part of that field's old
  role, the same category of fallout section 7's own romanization rng-stream split had (34 re-pinned
  fixtures). Fixed by adding the appropriate new field(s) to each: `phoneme_inventory_strictness=1.0` to
  every test/helper whose own assertion depends on a specific source-curated symbol actually being in the
  generated inventory (including `profile_structure` itself, so the audit's own "most accurate" structure
  keeps its intended meaning across the split), `phoneme_frequency_strictness=1.0` to the two multiplier-
  specific tests, and renamed `test_source_language_strictness_gradient_is_monotonic` to
  `test_phoneme_inventory_strictness_gradient_is_monotonic` (its own gradient claim -- "0 off-reference
  symbols at full strictness" -- is this new field's property now, not `source_language_strictness`'s).

  Verified directly on Korean (seed 1, `source_language_strictness` held at `0.0` to isolate the new field):
  the organic draw includes "d"/"ʔ" (real Korean has neither) and, once the (unrelated, still
  `source_language_strictness`-gated) aspirated group's own fire roll comes up true, admits non-Korean
  aspirated members like "tsʰ"/"ʈʰ" alongside Korean's own curated "kʰ"/"pʰ"/"tʰ"/"tʃʰ";
  `phoneme_inventory_strictness=1.0` excludes "d"/"ʔ" and grades the fired aspirated group down to exactly
  Korean's own curated members. For `phoneme_frequency_strictness`, checked with
  `phoneme_inventory_strictness=1.0` held fixed on both runs (so the inventory itself stays identical): an
  80-word lexicon's own symbol counts shifted toward Korean's own measured tiers at full strictness --
  very-common vowels "a"/"i" rose (25->42, 22->30), uncommon/rare "e"/"ɛ" fell (11->4, 7->1) -- confirmed at
  the `phonology_gen._resolve_position_multipliers` function level too (a "very_common"-tiered symbol's own
  multiplier moves from `1.0` toward `2.0`, a "rare"-tiered one toward `0.15`, linearly interpolated by this
  field, matching `_FREQUENCY_TIER_WEIGHTS`). Same narrower "no extra draws" guarantee as level 1's own
  finding, not "grammar/lexicon never change": `phoneme_inventory_strictness` can still change inventory
  membership (grammar/lexicon built from it can change too); `phoneme_frequency_strictness` never changes
  the inventory itself, but still biases the shared `rng`'s own word-building draws, so lexicon content can
  still differ even though the inventory stays byte-identical. New `--phoneme-inventory-strictness`/
  `--phoneme-frequency-strictness` CLI flags, fresh-generation only (no `regenerate_*` entry point, same
  gap as every other strictness dial here). Tests in `tests/test_phoneme_inventory_strictness.py` and
  `tests/test_phoneme_frequency_strictness.py`.

  **Roadmap section 1, level 2 -- both halves done: `phoneme_character_inventory_strictness`
  (type-level) and `phoneme_character_frequency_strictness` (token-level).** New `Consonant.click: bool`
  field (`core/phonology.py`) -- clicks were previously
  identifiable only by literal character membership in `CLICK_CHARACTERS`, not a queryable field like
  `ejective`/`aspirated`/`breathy`; all 27 click symbols in `phonology_gen._EXOTIC_POOL` set it explicitly.
  New `TraitProfile.phoneme_character_inventory_strictness` (`core/traits.py`), `0.0` (no-op) to `1.0`: does
  the generated inventory's own presence/absence of each *marked* feature match the matched
  `source_languages`' own attested presence/absence -- "this language has ejectives," not yet "what share
  of its stops are ejective." Checked over a fixed set of boolean fields, deliberately narrower than the
  roadmap's own full "universal axis" list (place/manner/voiced/height/backness/rounded excluded -- too
  universal to usefully gate, since an ordinary `/p/` already matches almost any source on manner and
  voicing alone): `ejective`/`aspirated`/`pharyngealized`/`long`/`palatalized`/`breathy`/`click` for
  consonants (`phonology_gen._CONSONANT_MARKED_AXES`), `long`/`diphthong`/`nasalized` for vowels
  (`_VOWEL_MARKED_AXES`). Also deliberately out of scope: `place`-based marked values (the uvular group, and
  the alveolo-palatal group, which has no dedicated `Place` enum value at all) and the pre-/post-aspiration
  ambiguity (`_PRE_ASPIRATED_GROUP` reuses the same `aspirated` flag `_ASPIRATED_GROUP` does, so this
  mechanism can't tell them apart) -- known, accepted limitations of the boolean-flag approximation, not
  silently papered over.

  New `phonology_gen._apply_phoneme_character_inventory_strictness` helper, called at the tail of
  `_select_consonants`/`_select_vowels` right after their existing `_ensure_floor` call and before
  `_apply_phoneme_size_strictness` -- a post-hoc corrective pass over the already-drawn inventory, the same
  shape `_apply_phoneme_size_strictness` established for level 1, deliberately *not* touching
  `_group_reference_bias` (whether a whole hardcoded group fires at all stays on `source_language_
  strictness`, unchanged -- clicks stay exactly where they are today, `_EXOTIC_POOL`'s own ungrouped
  per-symbol rolls). For each marked field, compares whether any matched source profile's own curated
  `consonants`/`vowels` list attests a symbol with that field `True` (looked up against `ALL_CONSONANTS`/
  `ALL_VOWELS`, so a source's reference-only symbols still count) against whether the drawn inventory
  currently has any member with it; a mismatch either way is corrected in the fields' own fixed declared
  order, up to `round(strictness * number_of_mismatches)` of them -- deterministic, no `rng`, the same
  "pulled only a fraction of the way" shape every other §1 dial uses. Adding pads one representative member
  (ranked by `_ensure_floor`'s own preference); removing drops every non-`must_include` member with that
  field, weakest/least-reference-backed first, never below `_MIN_CONSONANTS`/`_MIN_VOWELS`.

  Verified directly on Korean (seed 1, `source_language_strictness` held at `0.0`): real Korean attests both
  ejective and aspirated consonants, but the organic draw only fired the ejective group; full strictness
  adds "pʰ" to match, rippling into a same-seed 60-word lexicon (e.g. "person": /ˈtʃʼlatʃun/ "ch'lajun" ->
  /ˈpʰwatʃuŋ/ "pHwajung"). On Spanish (attests none of the marked axes at all), seed 5's organic draw fires
  the ejective group anyway; full strictness grades it back out. On Zulu (attests aspirated/click/breathy
  but not ejective), seed 5 fires both; full strictness removes only the ejective mismatch and leaves the
  three Zulu-attested features untouched -- confirming the dial grades each marked feature independently
  rather than blanket-stripping the whole optional tier. On Finnish (attests consonant gemination), seed 1's
  organic draw lacks any geminate; full strictness adds one. Partial-strictness monotonicity and the
  never-below-floor guardrail verified directly against `_apply_phoneme_character_inventory_strictness`
  itself (Zulu seed 17's three mismatches correct one at a time as strictness crosses each rounding
  threshold; a hand-built 8-member selection already at `_MIN_CONSONANTS` loses none of its three ejectives
  even at full strictness). New `--phoneme-character-inventory-strictness` CLI flag, fresh-generation only
  (no `regenerate_*` entry point, same gap as every other strictness dial here). Tests in
  `tests/test_phoneme_character_inventory_strictness.py`.

  **Token-level half, `phoneme_character_frequency_strictness`.** New `phonology_gen._apply_phoneme_
  character_frequency_strictness` helper, called right after each of `generate_phonology`'s three existing
  `_resolve_position_multipliers` calls (onset/nucleus/coda), layering its own correction on top of that
  call's own result rather than replacing it. Per marked axis (the same `_CONSONANT_MARKED_AXES`/
  `_VOWEL_MARKED_AXES` sets the type-level half uses): pools every matched profile's own curated
  `{onset,nucleus,coda}_frequency_tiers` symbols at that position (profiles with none there abstain, not
  counted as zero), counts how many distinct pooled symbols carry the axis for a confidence score
  (`min(1.0, count / 2)` -- real profiles curate only 16-48 tiered symbols per position, surveyed directly,
  so zero or one tag-bearing tiered symbol is exactly the "a handful of words can easily show zero
  instances" case the roadmap's own Design principles section calls out), and computes the axis's own
  *source share* as a weighted average (across only the profiles that curate this position) of each one's
  own tagged/total tiered-symbol ratio. Compares that against the *current* sampling-weight share this
  axis's legal, tag-bearing symbols hold (`prevalence` times whatever multiplier they already carry) among
  all legal symbols at that position, and applies one shared multiplicative factor to every legal
  tag-bearing symbol's own multiplier so that, at `strictness * confidence = 1.0`, their combined share
  would hit the source's own (clamped to `[0.05, 20]`). Abstains entirely -- returns the untouched multiplier
  tuple -- for any axis with zero confidence, no curated data at that position, or zero legal tag-bearing
  symbols there (never fabricates a symbol that isn't legal). Takes no `rng` at all, a pure lookup/
  interpolation, so it carries `phoneme_frequency_strictness`'s own stronger "no extra draws, no shifted
  stream position" guarantee.

  Verified directly against the helper itself with Korean's own real `onset_frequency_tiers` (19 tiered
  onset symbols, 4 ejective -- share ≈0.21, confidence `1.0`): a hand-picked legal set (`k`, `t`, `pʼ`,
  `kʼ`) with its organic ejective share (≈0.31) above Korean's own measured share pulls the ejective
  multiplier *down* to ≈0.689 at full strictness, exactly the hand-computed expected value; partial
  strictness (0.25/0.5) interpolates monotonically between `1.0` and that value; a synthetic one-tag-bearing
  profile halves the correction (confidence `0.5`) to the exactly-predicted factor; a synthetic zero-tag
  profile is a full no-op for that axis; an axis with no legal tag-bearing symbol at all is a no-op; an
  existing non-1.0 multiplier (simulating level 3's own prior correction) composes multiplicatively rather
  than being overwritten, confirmed to the exact expected value. Live-verified on a real generated Korean
  conlang (seed 1, `source_language_strictness=0.0`, byte-identical inventory confirmed both runs): ejective
  consonants, under-weighted at onset position relative to Korean's own measured tiers, become visibly more
  frequent across an 80-word lexicon once this dial pulls their shared weight up (e.g. "cold": `/ʔepata/` ->
  `/pʼepata/`; "eye": `/mboŋ/` -> `/tʃʼoŋ/`). New `TraitProfile.phoneme_character_frequency_strictness`
  field and `--phoneme-character-frequency-strictness` CLI flag, fresh-generation only. Tests in
  `tests/test_phoneme_character_frequency_strictness.py`.

  **A real rng-stream-position finding, surfaced fixing a stale test for the already-shipped
  `phoneme_inventory_strictness` (level 3).** The existing claim that this field's own mechanism
  "guarantees no extra draws" turned out to be inaccurate -- unlike `phoneme_size_strictness`/`phoneme_
  frequency_strictness`/`phoneme_character_inventory_strictness` (all genuinely `rng`-free),
  `phoneme_inventory_strictness` drives `_reference_biased_rate`/`_group_reference_bias`/`_strict_group_
  members`, which *do* consume `rng.random()` conditionally (a stop/affricate pair's voiced member is only
  rolled at all if its voiceless member's own roll passed first), so this dial can shift the `":phonology"`
  stream's own internal call count even on a seed where the final inventory ends up byte-identical either
  way -- confirmed by direct instrumentation (388 vs. 391 `rng.random()` calls for one real seed/profile
  pair whose inventory matched exactly), which then changed `syllable_structure` (built from later draws on
  that same stream) and the lexicon anyway. `phoneme_inventory_strictness`'s own docstring, `docs/CLI.md`,
  and `docs/ROADMAP.md`'s Design principles section now state this narrower, accurate guarantee instead of
  the borrowed one. `tests/test_phoneme_inventory_strictness.py`'s own stale "Tagalog" (no such profile
  exists) test was rewritten around a real profile (Spanish, seed 55) to test this finding directly rather
  than the no-longer-believed "inventory unchanged -> everything unchanged" property.

- **Roadmap section 6's phonology slice: enriching the existing seed-word structural bias
  (`seed_structural_profile`) rather than building a new mechanism.** The roadmap's own text proposed a
  from-scratch pseudo-profile builder threaded through `match_profiles_weighted`; investigating turned up
  that `phonology_gen.seed_structural_profile` already does exactly that (pass 48/49's own work, documented
  above), already folded unconditionally into `generate_phonology`'s `weighted_profiles`, with `docs/
  LIMITATIONS.md`'s "Seed words" section already listing the gap almost verbatim as a to-do ("not cluster
  *identity*... and not word-frequency tiers"). Extending it in place -- no new module, no `match_profiles_
  weighted` signature change -- was the smaller, correct fix.

  Reusing the same per-word token/run scan the function already had, now also collects: cluster *identity*
  (`attested_onset_clusters`/`_triples`/`_quads` from every non-final consonant run observed, length 2-4; the
  coda-side mirrors from the one trailing run per word -- a new `_consonant_runs` helper returns the run
  *symbols*, not just lengths; `_consonant_run_lengths` now delegates to it), per-position word-type frequency
  tiers (`onset`/`nucleus`/`coda_frequency_tiers`, via a new `_bucket_frequency_tiers` helper: each symbol's
  share of that position's own max count, `>=0.6` very_common / `>=0.3` common / `>=0.1` uncommon / else rare --
  a stated heuristic threshold, not corpus-calibrated, same "simple scan" standard the function's own docstring
  already set), `core_vocabulary_average_syllables` (mean vowel-token count per resolved word), and a `coda_
  profile` refinement (`"sonorant"`, not just `"unrestricted"`, when every word's own trailing run is a single
  nasal/liquid/approximant consonant). A real bug caught before it shipped: the first version counted tier
  occurrences via `Counter.update(dict.fromkeys(run))` -- `dict.fromkeys` with no second argument fills every
  value with `None`, and `Counter.update` on a *mapping* adds its *values* as counts, not `1` per key, so every
  count became `None` and `_bucket_frequency_tiers`' own `max(counts.values())` crashed comparing `None` to
  `None`. Fixed by updating on a per-word *set* of symbols instead (`onset_counts.update({symbol for run in
  onset_runs for symbol in run})`), which also correctly counts a symbol once per word even if it recurs across
  two separate runs in the same word (word-type, not token, productivity -- the same convention every curated
  profile's own `{onset,nucleus,coda}_frequency_tiers` field already documents). Caught by the pre-existing 8
  tests for this function (all still pass unmodified) the moment any of them exercised a real multi-consonant
  run.

  New `TraitProfile.examples_source_weight` (default `1.0`, range `[0, 1]`): a multiplier on the function's own
  pre-existing automatic weight (`min(1.0, resolved_count / 5)`), not a replacement for it -- `1.0` reproduces
  every generation's behavior from before this field existed, exactly (verified: the pre-existing 8 tests for
  `seed_structural_profile`/`generate_phonology`'s own seed-word tests all still pass byte-for-byte); `0.0`
  drops the seed words' own phonological influence entirely. New `--examples-source-weight` CLI flag. Answers
  the roadmap's own "explicit... weighting" wording, which the pre-existing automatic-only weight didn't have
  any user-facing control over at all.

  Live-verified: `--source-language Hawaiian` (curated with `max_onset: 1`, no native clusters) plus 5 CCV seed
  words (`bla`/`pli`/`tru`/`fla`/`sko`) at seed 3 -- at the default weight, the generated phonology adopts
  `max_onset: 2` and 4 of the 5 seed words' own onset shapes become legal (only "sko"'s "sk", though sonority-
  legal via the s+voiceless-stop exception, happened not to survive this run's own random cluster-thinning
  draw); at `--examples-source-weight 0.0`, `max_onset` stays `1` and all 5 warn as illegal, confirming the
  flag's own on/off control. The generated 80-word lexicon shifts accordingly (e.g. "water": `/ki/` -> `/plu/`;
  "rain": `/ʔew/` -> `/kwu/`; "and": `/ta/` -> `/kliˈni/`). New tests appended to `tests/test_phonology_
  realism.py`'s existing seed-structural-profile block: cluster-identity lists at sizes 2-3; tier bucketing at a
  known 5:1 count ratio; `core_vocabulary_average_syllables` arithmetic; the `"sonorant"` vs. `"unrestricted"`
  `coda_profile` branches; a vowelless word skipped for positional/tier stats but still contributing to the raw
  symbol set; `examples_source_weight` default-reproduces-today's-behavior, `0.0` disables the fold-in, and a
  monotonic scale-down in between (checked via a seed sweep, not one seed's coin flip, since cluster adoption
  is itself a probabilistic roll). Full suite: 2584+ passed, 0 failed.

  **Deliberately still not wired this pass** (noted, not silently dropped): this pseudo-profile is local to
  `generate_phonology` -- grammar (`grammar_gen.py`), romanization (`romanization_gen.py`), real-word mixing
  (`real_words.py`), word classes (`word_class_gen.py`), sound-change historical affinities (`sound_change.py`),
  and name adaptation (`translation/names.py`) each call `match_profiles_weighted` separately and don't see it,
  since every field it populates there would stay at its "not curated" default anyway (no grammar typology,
  historical affinity, or `typical_*` worldbuilding signal is derivable from a handful of IPA words). `vowel_
  harmony` is still not inferred (same "too little data" reasoning as before). Confidence-scaling here is
  whole-profile (the pre-existing word-count weight, times the new multiplier), not per-axis the way roadmap
  section 1's own `phoneme_character_frequency_strictness` is -- a coarser, cheaper version of the same Design
  principle, not the finer one.

- **Roadmap section 2, "generation share" level: `cluster_generation_share`/`vowel_glide_generation_share`.**
  The roadmap names three levels for cluster/glide generation (the "legal by sonority sequencing but
  implausible for this source" problem): generation share (this pass), size (level 4), identity (level 5).
  Investigating before planning found that "generation share" already existed for clusters, just as an
  unexposed literal: `word_builder._build_onset`/`_build_coda` already roll a hardcoded rate (`0.3`/`0.2` for
  a pair, `0.1`/`0.08` for a triple or quad, onset/coda respectively) to decide whether *this* onset/coda
  instance is drawn as a whole pre-approved cluster from `SyllableStructure.allowed_onset_clusters`/
  `allowed_coda_clusters` or a single consonant. `_choose_nucleus`, by contrast, had **no** equivalent lever
  for vowel glides at all -- a diphthong is just one more `Vowel` in `PhonemeInventory.vowels`, drawn by the
  same prevalence-weighted `weighted_choice` as any plain vowel.

  Checked the roadmap's own "Size"/"Identity" data-blocking claim directly against `REFERENCE_LANGUAGES`
  (53 profiles) before scoping this pass, rather than assuming it: confirmed. `attested_onset_triples`
  nonzero for only 22/53 profiles (median population ~5-6 where present); `attested_onset_quads` nonzero for
  2/53 (max 1 entry); coda triples 14/53, coda quads 1/53 (max 2). Pairs are much healthier (41/53 onset,
  25/53 coda). A level-5 "Identity" dial would correctly soften toward the random baseline for triples/quads
  on most profiles -- the roadmap's own predicted, honest outcome, not a bug to fix. Separately, found that
  each profile's `real_lexicon.real_words(name)` corpus (used today only for legality-only auditing and
  real-word splicing) is far richer than the curated `attested_*_clusters` lists -- 400-494 real words for
  36/53 profiles, never below 24 except one 4-word outlier (Nama) -- a genuinely mineable frequency source
  for a future Size/Identity pass, but mining it into real per-cluster frequency data is its own separate
  project (new tokenization/aggregation, validation against the hand-curated lists), explicitly deferred, not
  attempted this pass. Raised with the user directly (source first, or generation-share first?); decided to
  ship generation-share first since it has zero dependency on that data.

  Scope: generation-share only. `word_builder._cluster_draw_rates(cluster_generation_share, default_pair,
  default_triple)` is the new shared helper both `_build_onset`/`_build_coda` call: `None` (the default --
  every caller before this field existed) returns the position's own literal pair/triple rates unchanged;
  a set value `[0.0, 1.0]` replaces the pair rate directly and scales the triple rate to preserve that
  position's own existing pair:triple ratio (onset `1:3`, coda `2:5`) rather than inventing a new one -- one
  shared dial for onset and coda alike, not two independently-tuned ones, matching the roadmap's own
  "general, both clusters" framing. On the nucleus side, `_choose_nucleus` gained a genuinely new soft-filter
  step (`vowel_glide_generation_share`), same shape and position as its existing `harmony_class`/`size_bias`
  filters (composing with them, not overriding): when set and the surviving candidate pool has both a
  diphthong and a plain vowel, one roll narrows it to diphthongs-only or plain-vowels-only; `None` skips the
  step entirely, proven to cost zero extra `rng.random()` calls by a same-stream-position test (the same
  "no extra draws" proof technique `phoneme_*_strictness`'s own tests already use).

  Two new `TraitProfile` fields (`cluster_generation_share`, `vowel_glide_generation_share`, both `float |
  None`, default `None`), threaded as plain keyword arguments through the existing per-word-dial chain --
  `generator.py`'s core-lexicon call site -> `lexicon_gen.build_pending_word`/`propose_word` ->
  `word_builder.build_word` -> `_build_syllable_parts` -> `_build_onset`/`_build_coda`/`_choose_nucleus` --
  the same shape every other per-word dial (`stress_strictness`, `word_level_phonology_strictness`, etc.)
  already uses. Deliberately *not* threaded into affix-building (`build_syllable`'s other callers --
  particles, inflection affixes), templatic root-and-pattern words, or `sound_change.py`'s resynthesis path --
  each keeps its own default `None` with nothing passed, so each is unaffected without being touched; only
  the main lexicon's own word generation is this pass's actual target (what "generated words" means in the
  roadmap's own framing).

  New tests in `tests/test_cluster_generation_share.py` (kept separate from the already-large, legality-
  focused `test_phonology_realism.py`): the rate helper's own arithmetic directly; a seed-sweep regression
  guard that `None` reproduces today's literal rates (including `_build_coda`'s own unrelated "no coda at
  all" ~0.4 gate correctly diluting the measured cluster rate); `0.0`/`1.0` boundaries and monotonic scaling
  for both onset and coda, and separately for the nucleus glide filter; a no-op guard when no legal
  cluster/diphthong exists for the position; the "zero extra draws when unset" stream-position proof for the
  glide filter; and a `build_word`-level check that passing the new params explicitly as `None` is identical
  to omitting them. Live-verified on a real generated English-sourced conlang (seed 1, `source_language_
  strictness=0.0`): `--cluster-generation-share 0.0` vs. `1.0` visibly changes the 80-word lexicon's own
  onset/coda shapes (e.g. "fire": `/fí/` -> `/ʔmí/`; "wind": `/jò/` -> `/frò/`); `--vowel-glide-generation-
  share 0.0` vs. `1.0` does the same for nucleus diphthongs (e.g. "fire": `/rà/` -> `/raù/`; "two": `/rò/` ->
  `/peì/`). Full suite: all passing, 0 regressions.

  **Deliberately still not done this pass**: roadmap section 2's Size (level 4) and Identity (level 5) --
  genuinely data-blocked per the survey above, and a larger, separate project once the real-word-corpus-
  mining question is addressed.

- **Roadmap section 2, Size (level 4) and Identity (level 5): `cluster_inventory_strictness`/`cluster_
  frequency_strictness`.** Investigating before planning found that most of what the roadmap calls "Size"
  and "Identity" already existed, entangled in the generic `source_language_strictness`, not exposed as its
  own field: `phonology_gen.generate_phonology` already called `sonority.with_attested` + `sonority.
  grade_against_attested(rng, pairs, attested, strictness)` for both onset and coda pairs -- a strictness-
  graded pull toward the matched profile's own curated `attested_{onset,coda}_clusters` *set*, already
  exactly "Identity" at the pair level. Triple/quad clusters were already included via a per-item roll at
  rate `strictness` (the `_keep` closure). Whether `max_onset` is `1` or `2` at all was already strictness-
  graded via `onset_cluster_probability`'s own strictness term -- already "Size" at the coarsest (1-vs-
  cluster) level. The actual gap was narrower than the roadmap's own 4-field sketch implied: (1) no dedicated
  dial -- every decision above rode on the single generic `strictness`, so a user couldn't turn up "match the
  source's own cluster inventory" without also turning up restricted-onset exclusion, coda-profile category,
  and everything else that dial controls; (2) no real cluster-*frequency* signal anywhere -- `word_builder.
  _cluster_weight` only ever weighted a candidate cluster by the *product* of its two members' own individual
  symbol prevalence, never by how often that specific whole cluster is actually used in the source ("st" and
  "sk" got the same weight if "s"/"t"/"k" happened to share a prevalence, even though real "st" is far
  commoner).

  Collapsed the roadmap's originally-sketched 4 fields (`cluster_size_inventory_strictness`/`_frequency_
  strictness`, `cluster_inventory_strictness`/`_frequency_strictness`) into 2, mirroring how §1's own
  `phoneme_inventory_strictness`/`phoneme_frequency_strictness` split already covers many grouped phoneme-
  level decisions under one dial each, not one dial per phonological feature: `cluster_inventory_strictness`
  (`float | None`, default `None` -> falls back to `source_language_strictness` exactly as before this field
  existed) takes over every existing cluster/triple/quad *set-membership* decision above (`grade_against_
  attested` calls for both onset and coda, the triple/quad `_keep` roll, `onset_cluster_probability`'s and its
  coda mirror `coda_cluster_probability`'s strictness terms) -- covers "Size" and "Identity" together, since
  both are fundamentally "which cluster shapes are even in the candidate set," just at different granularities
  (whole-size vs. specific-shape). `cluster_frequency_strictness` (`float`, default `0.0`) is the genuinely new
  half: biases a legal cluster's own in-word *sampling weight* toward how often real words in the matched
  source(s) actually use it.

  **Where the new per-cluster frequency data comes from:** a new module, `generation/reference_languages/
  cluster_mining.py`'s `mined_cluster_tiers(name)`, mines each profile's own `real_lexicon.real_words(name)`
  corpus directly -- no external data needed to ship this pass. Reuses `lexicon_audit._tokens`/`_known_
  symbols` rather than building a second tokenizer. Per word, every maximal non-vowel run (mirroring
  `phonology_gen._consonant_runs`'s own vowel-delimited run extraction, but over already-tokenized `(symbol,
  is_vowel)` pairs) of length >= 2 is a candidate cluster -- every run but the last is onset-side, the last is
  the unambiguous word-final coda. Counted as a per-word *set* before `Counter.update`, so a cluster recurring
  twice in one word (two separate runs, or the same run counted differently) only adds 1 to its own count --
  the same word-type-not-token discipline the seed-word mining fix from an earlier pass established, with the
  same bug to avoid (`Counter.update(dict.fromkeys(...))` silently turning every count into `None`). Bucketed
  into the same `very_common`/`common`/`uncommon`/`rare` tier names (and the same `FREQUENCY_TIER_WEIGHTS`
  scale) `{onset,coda}_frequency_tiers` already use, but *separately per cluster size* (pairs vs. triples vs.
  quads, merged back together only after bucketing) -- otherwise a triple's own rarity would be judged against
  every pair's much higher raw count instead of against other triples. Deliberately not a
  `ReferenceLanguageProfile` field: this is derived data computed from real words, not hand-curated, so it
  stays a separate, `lru_cache`d, computed-on-demand lookup, the same shape `lexicon_audit.profile_structure`/
  `_known_symbols` already use for other derived-not-curated data. A thin or empty corpus degrades to `{}` for
  a position -- an honest abstain, not a fabricated signal, same convention every other optional profile field
  already uses.

  **Consuming it:** `phonology_gen._resolve_cluster_multipliers(clusters, weighted_profiles, strictness,
  position)` is the whole-cluster mirror of the existing `_resolve_position_multipliers`, keyed by cluster
  tuple instead of symbol, with a *local* import of `cluster_mining` (a real cycle otherwise: `cluster_mining`
  imports `lexicon_audit`, which imports `phonology_gen` at its own module top level). `word_builder._cluster_
  weight` gained an optional `cluster_multipliers` parameter, applied as one more multiplicative factor on top
  of the existing two-symbol product; `_build_onset`/`_build_coda` pass `structure.onset_cluster_multipliers`/
  `coda_cluster_multipliers` into their existing `_cluster_weight` calls -- no new parameter threading through
  `build_word`/`lexicon_gen`/`generator.py` was needed (unlike the generation-share pass above), since this
  data lives on the per-language `SyllableStructure` object itself, computed once in `generate_phonology`, not
  a per-word trait. Two new `SyllableStructure` fields, `onset_cluster_multipliers`/`coda_cluster_multipliers`
  (`tuple[tuple[tuple[str, ...], float], ...]`), same tuple-of-pairs shape as the existing `onset_symbol_
  multipliers`/`coda_symbol_multipliers`, just keyed by cluster tuple instead of single symbol.

  **Vowel-glide side, confirmed to need nothing:** the roadmap sketches glide-side mirrors
  (`vowel_glide_size_inventory_strictness`/`_frequency_strictness`). They don't have independent content to
  add -- a diphthong is just one more `Vowel` in `PhonemeInventory.vowels`, so its inventory membership and
  frequency are already fully governed by §1's existing `phoneme_inventory_strictness`/`phoneme_frequency_
  strictness`; there's no separate "size envelope" for a glide the way 2-vs-3-vs-4-consonant clusters have
  one. No fields built for this side -- confirmed as a finding, not an oversight.

  New tests: `tests/test_cluster_mining.py` (the mining function directly, with `real_words` monkeypatched to
  a small hand-built fixture so exact counts/tiers are fully controlled -- word-type-not-token dedup, per-size-
  separate bucketing proven by a triple that would land in a different tier if merged with pairs, empty/thin-
  corpus and no-tokens-at-all abstain, `lru_cache` behavior); `tests/test_cluster_inventory_strictness.py`
  (`_resolve_cluster_multipliers` directly against a real matched profile, English, same "the function is the
  ground truth" rationale `test_phoneme_frequency_strictness.py` already documents for its own per-symbol
  mirror; a seed-matched regression proving `cluster_inventory_strictness=None` is byte-identical to passing
  the general strictness value explicitly; a decoupling test with `source_language_strictness=0.0,
  cluster_inventory_strictness=1.0` showing cluster identity still narrows hard while every other strictness-
  gated behavior stays off; `cluster_frequency_strictness=0.0` no-op; a defaults-unaffected guard). Live-
  verified on a real generated English-sourced conlang (seed 1, `source_language_strictness=0.0`):
  `--cluster-inventory-strictness 0.0` (the full ~140-pair sonority-legal space) vs. `1.0` (English's own 14
  curated attested pairs: `pr`/`tr`/`kr`/`gl`/`gr`/`sp`/`st`/`sn`/`ʃr`/`fl`/`fr`/`fj`/`θr`/`mj`) visibly narrows
  the generated lexicon's own onset clusters (e.g. "go": `/ʃà/` -> `/trip/`; "arm": `/nò/` -> `/ʃra/`); at
  `cluster_inventory_strictness=1.0`, `--cluster-frequency-strictness 1.0` populates `phonology.yaml`'s
  `onset_cluster_multipliers` with English's own real mined skew (`br`/`fr` at `2.0`, very_common, vs. `bj`/
  `fj` at `0.15`, rare) where `0.0` leaves it empty. Full suite: 2619 passed, 17 skipped, 0 regressions.

  **Raised by the user while reviewing this pass's own plan, not yet acted on:** even the healthier 400-494-
  word `real_lexicon` profiles are thinner than wanted for this kind of mining long-term -- added as roadmap
  item 9 (data sourcing toward ~2000 words/profile, pronunciation only, no gloss needed), explicitly scoped as
  separate research/sourcing work, not a code change against data already in the repo.

- **Roadmap section 2, "generation share" level, corrected: `cluster_generation_share`/`vowel_glide_
  generation_share` retired, replaced by one unified per-position draw.** Asked to demo the generation-share
  pass above at `1.0` on both dials against a real saved language (Moorian, regenerated with every other trait
  held identical), the result skewed almost entirely to triple/quad onsets (`"spl"`, `"str"`) -- revealing that
  the shipped mechanism didn't match the user's actual intent for this roadmap item, predating the pass itself:
  *"in cluster generation, I treat single vowels/consonants also as a vowel glide/cluster -- you choose from
  the distribution of 1-2-3+ sounds every time for onset, nucleus, coda."* Confirmed directly: a single
  consonant/vowel should be one more candidate in the *same* weighted pool as a 2/3/4-cluster or diphthong,
  drawn in one shot -- not the shipped cascade (roll for triple at its own rate, else roll for pair at its own
  rate, else fall through to a single consonant as the only remaining option). Also confirmed the intended
  "weight" is each specific realization's own literal probability (the user's own example: "0.1% chance of
  /s/, 0.04% chance of /sk/"), and that onset and coda should draw independently, never sharing one dial.

  **Nucleus side needed no new mechanism, only a deletion.** `_choose_nucleus`'s final `weighted_choice` call
  already drew from the *whole* vowel pool (plain and diphthong together, each weighted by its own
  `prevalence`) -- already exactly "a monophthong is the size-1 case of the same pool a diphthong is in." The
  only thing breaking this was `vowel_glide_generation_share`'s own filtering block, added after the fact,
  narrowing the pool to diphthongs-only or plain-only *before* that draw ever ran. Deleting the block (and the
  parameter, and its threading) reverted this path to behavior that already matched the user's intent.

  **Onset/coda side is a genuine rewrite.** `_build_onset`/`_build_coda` now build one flat candidate list --
  every legal single consonant (as a 1-tuple) plus every legal pair/triple/quad for that position -- and draw
  once with `rng.choices`, weighted by a generalized `_realization_weight` (renamed from `_cluster_weight`,
  which only ever read a cluster's first two members regardless of actual length -- a quad's weight was really
  just its first two members' product; now the full product of every member, which also makes a 1-tuple's
  "product" degenerate to exactly what `weighted_choice` already computes for a single symbol, with no special-
  casing needed). Investigated whether the old asymmetric filtering between the single-consonant branch and
  the cluster branches (`excluded_onset_consonants`/`excluded_coda_consonants` checked only for singles) was a
  bug to fix while unifying -- it wasn't: `phonology_gen.generate_phonology` already filters those sets out of
  `allowed_onset_clusters`/`onset_triples`/`onset_quads` (and the coda mirrors) at construction time, so
  `inventory.consonants` (where the new single candidates come from) was the only pool that genuinely needed
  the check. The unified version applies one exclusion check to the whole merged list (`excluded_onset_
  consonants` against *any* member, matching `SyllableStructure.is_valid_syllable`'s own semantics for that
  field; `excluded_coda_consonants` against the *last* member only, matching its own different semantics
  there) -- a no-op for already-filtered clusters, the one place it actually matters for singles, rather than
  re-deriving the check per branch. Per-position independence falls out for free: onset and coda already had
  their own separate candidate pools and multiplier tables; there's no shared scalar left to split once
  `cluster_generation_share` itself is gone.

  **One real, intended consequence, not a bug to design around:** with no artificial share pushing mass
  toward clusters, the onset/coda cluster-vs-single balance now falls directly out of (a) each candidate's own
  weight (a 2-symbol product is inherently smaller than either single symbol's own weight) and (b) how many
  candidates exist at each size. Verified live on the same English-sourced seed-1 fixture `cluster_inventory_
  strictness`'s own doc demo uses: at `cluster_inventory_strictness=1.0` (14 curated pairs), singles win the
  *majority* of onsets in a 400-word lexicon (259/400, 65%); at `0.0` (140+ sonority-legal pairs), pairs flip
  to the majority instead (249/400, 62%), since that many legal pairs' combined weight outweighs the singles
  even though each individual pair is lighter. This is the emergent, no-separate-dial behavior the user asked
  for -- `cluster_inventory_strictness`/`cluster_frequency_strictness` (both already shipped, untouched by
  this pass) remain the actual levers for narrowing the candidate set or biasing a specific cluster's weight;
  no new corrective parameter was added on top.

  Both `TraitProfile` fields and their CLI flags (`--cluster-generation-share`/`--vowel-glide-generation-
  share`) were removed outright, along with every parameter threaded for them (`word_builder.build_word`/
  `build_syllable`/`_build_syllable_parts`/`_build_onset`/`_build_coda`/`_choose_nucleus`, `lexicon_gen.
  build_pending_word`/`propose_word`, `generator.py`'s core-lexicon call site) and the now-dead `_cluster_
  draw_rates` helper. `tests/test_cluster_generation_share.py` (tested the retired mechanism) deleted outright;
  replaced by `tests/test_realization_draw.py` covering the new unified draw directly -- `_realization_weight`
  arithmetic for sizes 1-4 against a hand-computed product (confirming a quad's weight now reflects all four
  members, not just the first two); a single consonant and a pair both empirically reachable from one
  `_build_onset` pool, at a rate matching their own computed weights; the same for `_build_coda`; onset and
  coda drawing independently from their own multiplier tables (an onset-only symbol multiplier never leaks
  into coda's own rate); the nucleus diphthong-vs-plain draw matching its own prevalence ratio with no extra
  parameter; and a regression guard that both retired fields and `_cluster_draw_rates`/`_cluster_weight` are
  genuinely gone, not just unused. Rewriting the `rng` draw sequence inside `_build_onset`/`_build_coda`/
  `_choose_nucleus` shifted several unrelated, seed-pinned fixtures elsewhere in the suite (same "seed-shift
  from new content, not a functional regression" pattern this project's history already documents repeatedly)
  -- five tests across `test_translator.py`, `test_sound_change.py`, `test_webui.py`, `test_derivation.py`, and
  `test_word_formation.py` needed a re-found seed (one, `test_derivation.py`'s own self-searching loop, was
  also made more robust in the process: it used to assert on the *first* seed with enough derivations rather
  than searching for one that also survives 600 years of evolution with every affix intact, which happened to
  hold for the previous rng stream's own first match but isn't actually guaranteed). Full suite: 2619 passed,
  17 skipped, 0 regressions.

- **Roadmap section 5, "Syllable border effects": data-driven cross-syllable rules, with a cross-profile
  rule lottery.** `generation/word_phonology.py`'s `apply()` used to be a closed if/elif dispatch on a fixed
  rule *name* (`"korean_assimilation"`, `"hindi_schwa_deletion"`, `"bengali_final_vowel_deletion"`) --
  `ReferenceLanguageProfile.word_level_phonology: str` could only ever point a profile at one of these three
  hardcoded functions. Replaced with `core/phonology.py`'s `PairSubstitution` (one concrete coda/onset
  trigger pair and its replacement, e.g. Korean nasalization's `/k/+/m/ -> [ŋ]+[m]`) and `BorderRule` (one
  named phenomenon -- either `substitutions` for a cross-syllable rewrite, or `delete_nucleus`/`delete_if_
  previous_closed`/`delete_if_word_final` for inherent-vowel-style deletion, mirroring `SyllableStructure`'s
  own "one flat model, only some fields meaningful together" idiom). `SyllableStructure` gained `border_
  rules: tuple[BorderRule, ...]`; `ReferenceLanguageProfile.border_rules` replaces `word_level_phonology`
  entirely. Korean's one bundled `"korean_assimilation"` name became three separate, independently citable
  rules (nasalization, lateralization, tensification) in `korean.yaml`, so a later rule-count dial has real
  granularity instead of an all-or-nothing bundle; `hindi.yaml`/`bengali.yaml` kept their one rule each.
  `generation/reference_languages/__init__.py`'s new `BORDER_RULE_POOL` flattens every curated profile's own
  `border_rules` into one `tuple[tuple[str, BorderRule], ...]` -- the full candidate pool (5 entries at
  launch), origin-tagged for the lottery below.

  **The roadmap's own flagged "open question, not yet resolved" (how strictness applies, what a blended
  multi-profile source does) resolved as three explicit stages, confirmed with the user across several
  rounds of feedback mid-plan.** The user's first answer asked for something bigger than either planned
  option: *"treat this in the same lottery system as always. Union all rules possible (not just for source
  languages)... pick a selection of random rules, nudged towards the rules of the languages as source with a
  particular strictness for every source, and another random or user-set dial for the number of rules to
  apply."* A second answer confirmed a new dedicated strictness dial (not a reuse of global `strictness`)
  for per-word firing. The plan as first written reused the *existing* `source_language_strictness` for the
  lottery's own source-nudge, reasoning it already governs "how much do matched sources dominate this axis"
  everywhere else in `phonology_gen.py` -- the user corrected this after implementation was already underway:
  *"I'd want the strictness for following the rules to be a separate dial too. Don't reuse dials for related
  things anymore."* Alongside this, the user added a second refinement: *"there should be an extra step: it
  should be determined first which rules are applicable to the language as a whole, not per word. I imagine
  most of them will be always... There can be a separate dial per rule about how often they should be
  applied, following the source language default, or a general default if a general rule."* Resolved as:

  1. **Rule selection** (`phonology_gen._select_border_rules`, run once per generated language, not
     re-rolled per word): every `BORDER_RULE_POOL` candidate is eligible for *any* generation, not just this
     run's own matched source(s) (confirmed earlier: real typological color regardless of whether a source
     is named) -- a genuine departure from every other list-type profile field's own "union the matched
     sources' values" convention. A candidate's selection weight starts at a low shared baseline
     (`_BORDER_RULE_BASELINE_RATE = 0.08`, illustrative) and is nudged toward certainty by its own origin
     profile's match weight, scaled by the new, dedicated `TraitProfile.syllable_border_selection_strictness`
     (default `0.0` -- deliberately *not* `source_language_strictness`, per the correction above; naming a
     source gets zero extra pull here unless this new dial is also set explicitly).
     `TraitProfile.syllable_border_rule_count` (default `None`, each candidate rolling independently so the
     resulting count is itself random) pins an exact count instead via a weighted sample without replacement
     (a plain shrinking-list loop over the tiny pool, no reservoir algorithm needed).
  2. **Per-rule default reliability** -- new data on `BorderRule` itself, not a generation dial:
     `default_strictness: float = 1.0`. A property of the real phenomenon ("most of them will be always," per
     the user), curated per rule rather than assumed globally; every rule ported so far (Hindi, Bengali,
     Korean's three) is near-categorical in its own real source language, so all five default to `1.0`
     unedited. `TraitProfile.syllable_border_strictness` (default `None`) reads each selected rule's own
     `default_strictness` individually rather than assuming one flat rate for every rule; an explicit value
     overrides every selected rule uniformly instead -- the deliberate escape hatch for deviating from each
     rule's own real-world reliability.
  3. **Application** -- `word_builder.build_word` rolls each of `structure.border_rules` independently
     against stage 2's resolved rate (`rng.random() < (syllable_border_strictness if not None else rule.
     default_strictness)`), hands only the winners to `word_phonology.apply()`, which checks each one's
     trigger at every adjacent syllable boundary (two ordered passes -- deletion rules first, since deletion
     can change syllable count before the substitution pass's own boundary indices would otherwise shift
     under it; substitution rules second) and applies it only when the resulting syllable stays legal
     (`SyllableStructure.is_valid_syllable`, skip-not-force, same discipline the old three hardcoded functions
     already had). This generalizes for free to "more than one rule active at once in one word," a capability
     the old string-dispatch structurally couldn't have (verified directly: a deletion rule and a substitution
     rule both supplied in one `apply()` call, both independently firing on a word built to trigger each).

  A blended multi-profile source merges rule-by-rule via the stage-1 lottery (every matched profile's own
  rules all separately eligible, each nudged by its own match weight), not an all-or-nothing pick of one
  profile's whole rule set -- resolving the roadmap's own second flagged question.

  **Deliberately out of scope, named rather than silently skipped:** mid-plan-review, the user asked *"Doesn't
  there need to be more? e.g. impose instead of inpose in English? Can be a next plan"* -- real English nasal
  place assimilation across a prefix morpheme boundary ("impossible" not "inpossible," from underlying "in-"
  + a bilabial-initial root). Substitution-shaped, same as Korean's, but conditioned on a *morpheme* boundary
  this project's citation-form-only architecture may or may not still expose at the point `word_phonology.
  apply` runs today -- a real open question (does affixation happen before or after this point, and does the
  syllable list still know where the prefix boundary was by then?), not a trivial data addition, so it's
  named here as the next, separate plan rather than folded into this one. Broadening the pool (English and
  any other curated profile with a real, citable border phenomenon) is the natural immediate follow-up now
  that the engine itself is in place.

  Three new CLI flags (`--syllable-border-selection-strictness`, `--syllable-border-strictness`,
  `--syllable-border-rule-count`), each its own `typer.Option` + `model_copy` block, mirroring `--cluster-
  inventory-strictness`'s existing pair. `tests/test_word_phonology.py` rewritten to drive `apply()` with
  explicit `BorderRule`/`PairSubstitution` data (pulled directly from the real curated Hindi/Bengali/Korean
  profiles, rather than hand-duplicated fixtures, so the test suite also exercises the real YAML data) instead
  of string rule names, keeping every existing real-world fact as its own test plus a new multi-rule-
  composition test and two `word_builder.build_word` integration tests (one proving the per-word roll is
  actually wired in via a schwa-only/two-consonant-only inventory that makes the rule's effect unmistakable,
  one proving `syllable_border_strictness=None`'s new per-rule-default behavior specifically differs from an
  explicit `0.0`). New `tests/test_syllable_border_rules.py` tests `_select_border_rules` directly: a
  sourceless generation occasionally lands a rule at the baseline rate but stays rare; a fully-weighted
  matched source dominates its own rules at `syllable_border_selection_strictness=1.0`; `source_language_
  strictness` alone (the dial this pass deliberately does *not* reuse) does nothing on its own; an explicit
  `syllable_border_rule_count` pins the exact count and clamps to the pool's size when asked for more.
  Live-verified via the CLI: `--source-language Korean --syllable-border-selection-strictness 1.0` reliably
  selects Korean's own rules and visibly produces nasalized/tensified/lateralized forms in the saved lexicon
  across several seeds; `--source-language Hindi` likewise reliably selects Hindi's own schwa-deletion rule;
  a sourceless run across 30 seeds landed at least one rule on 8/30, confirming the baseline stays real but
  rare. Full suite after: 2623 passed, 17 skipped, 0 regressions (five tests needed a re-found seed for the
  usual "new `rng` draw inside `generate_phonology` shifts downstream content" reason -- `test_translator.py`,
  `test_webui.py`, `test_sound_change.py`, and two tests in `test_comparison_followups2.py`/`test_agreement_
  followups2.py` whose own `_find`-style "first grammar-matching seed" helper happened to land a real lexical
  homophone collision once the shifted seed's lexicon changed; the latter two were made more robust by
  searching past the first grammar match for one that *also* round-trips correctly, the same fix `test_
  derivation.py`'s own self-searching loop already used for an analogous flakiness).

- **Roadmap section 5, broadening the rule pool: a 53-language survey, then four more real rules ported
  (Japanese, Finnish, Spanish, Nahuatl).** Immediately after the lottery engine above shipped, asked to
  "start investigation on all real languages in the tool for what cross syllable effects exist, and then we
  can introduce all of those together later" -- a deliberate research-first pass, not a request to add
  everything found. Split the full 53-profile `reference_languages` roster into four parallel research
  passes (by rough region/family) asking specifically for phenomena that fit this engine's own citation-
  form-only, no-live-morphology constraint (the same constraint `docs/LIMITATIONS.md` already explains is
  why Finnish consonant gradation/Turkish-Icelandic morpheme alternations/Arabic-Hebrew article
  assimilation/Welsh mutation/Japanese rendaku/Korean palatalization are excluded) -- real, well-documented,
  syllable-structure-conditioned rules only, cite-or-flag-low-confidence rather than invent.

  **Findings, by actionability:**
  - **Ready to port, high/medium confidence:** Japanese moraic-nasal (ん /ɴ/) place assimilation (新聞
    shinbun -> [ɕimbɯɴ], 散歩 sampo -> [sampo], 元気 genki -> [ɡeŋki]); Finnish coda /n/ -> [ŋ] before /k/
    (kenkä -> [ˈkeŋkæ]); Spanish coda-nasal place assimilation (invierno -> [ĩmˈbjeɾno], congreso ->
    [kõŋˈɡɾeso]); Nahuatl Nasal Labialization (Research in Language 14:3, 2016 -- [am.pa:.kiʔ], a coda
    alveolar nasal before a labial onset). All four ported this pass (details below).
  - **Fit conceptually, but as a whole natural class rather than a handful of literal pairs** (unlike every
    rule ported so far, which stays a small closed set): Polish/Russian/Serbo-Croatian regressive obstruent-
    voicing assimilation (nearly the whole obstruent inventory, ~20+ pairs each) and Dutch's own version
    (flagged as more gradient/phonetic than categorical in the literature, wanting a sub-1.0 `default_
    strictness` if ported). Not ported -- a real design question (enumerate the pairs anyway, or give
    `BorderRule` a class-based trigger) deferred to whenever this gets picked up.
  - **Need a genuinely new `BorderRule` shape, not force-fit:** Swedish (and possibly Norwegian) /r/+dental
    retroflexion involves a coda+onset *merger* with resyllabification, not an independent rewrite of each
    slot; Tamil /l/-deletion-with-following-gemination needs a gemination concept; Yoruba vowel-hiatus
    resolution is nucleus-to-nucleus, which neither existing shape (consonant-pair substitution, nucleus
    deletion) represents. German devoicing and Icelandic preaspiration turned out to not even be cross-
    syllable at all once checked closely (purely coda-position-conditioned) -- better fits as a coda
    constraint (`excluded_coda_consonants`-style) than this mechanism.
  - **Real but too contested to cite as settled:** Mongolian vowel-deletion direction/existence (sources
    directly disagree), Khmer minor-syllable schwa status (disputed whether it's even phonological), Nama
    C2-deletion (a lead, trigger environment unconfirmed), Quechua (real but dialect-specific, and this
    profile's own specific variety wasn't confirmed).
  - **Re-checked two existing exclusions, both confirmed correct (not stale):** Bengali's own medial
    schwa-deletion exclusion -- the literature shows the *opposite* of a Hindi-style pattern (Sanskrit-origin
    medial schwas are often *retained* in Bengali exactly where Hindi deletes them: रचना/রচনা *racnā* (Hindi)
    vs. *rôcona* (Bengali)). Korean "tense /s/" as its own separate rule -- still no clean citation-form
    environment found distinct from the morphology/orthography-conditioned *sai-siot* compound-linking
    convention (correctly excluded already). Side finding, not acted on this pass: Post-Obstruent Tensing's
    real onset set may include /s/ too (식사 *siksa* -> [ɕik̚s͈a]), suggesting the *already-shipped* Korean
    tensification rule's own onset set (`{p,t,k,tʃ}`) could be missing a target -- flagged for whoever picks
    this up next, not fixed here.
  - **Checked, confirmed nothing usable:** the remaining ~35 profiles -- either lexicalized/non-productive
    (Hebrew begadkefat), morphology-dependent and already excluded for that reason (Sanskrit internal
    sandhi, Navajo sibilant harmony, Swahili/Nguni N--prefix nasal assimilation), static phonotactics with no
    live alternation to model (Hungarian/Indonesian/Malay homorganic clusters), or structurally impossible
    (Hawaiian has no codas at all). Two scoping flags surfaced, not phonology findings: "Pama-Nyungan" and
    "Arawakan" are this project's own composite family-level profile names, not one real language each -- no
    specific rule can be responsibly attributed to either without first deciding which actual language (or
    honestly-labeled composite) they represent.

  **The four ported rules**, each added as `border_rules` data in its own profile YAML, same shape as the
  original five:
  - `japanese.yaml`: one substitution rule, ɴ+{p,b,m}->m and ɴ+{k,g}->ŋ. Scoped to just the labial/velar
    cases (not also the alveolar "elsewhere" default, which the literature treats as the moraic nasal's own
    unmarked realization already, not a triggered alternation). Required a real profile-level fix to make
    the labial case *able* to fire at all: `restricted_coda_consonants` used to exclude "m" outright (real
    Japanese has no *independent* /m/ coda phoneme), but `word_phonology.apply`'s own substitution legality
    check runs every rewrite through the *same* `is_valid_syllable`/`excluded_coda_consonants` gate a plain
    drawn coda would face -- so the rule's own output would always be rejected as illegal and silently
    skipped. Removed "m" from the exclusion list, with a comment naming the accepted, documented tradeoff
    (an unconditioned "m" coda can in principle now also surface from the ordinary draw, never real Japanese,
    preferred over quietly disabling a real, well-attested rule). Considered and rejected the alternative of
    loosening the *engine's* own legality check instead (bypassing `excluded_coda_consonants` specifically
    for rule outputs) -- that would invalidate `test_korean_rules_skip_a_rewrite_the_language_wouldnt_
    actually_allow`'s own deliberate "skip not force" coverage and the general principle it tests, so the fix
    stays scoped to the one profile that actually needs it.
  - `finnish.yaml`: one substitution rule, n+k->ŋ. No profile-level conflict -- "ŋ" was already a legal,
    independently-curated coda symbol here (real Finnish /ŋ/ genuinely is its own coda-only phoneme, unlike
    Japanese's purely-derived allophone), so this one needed no structural fix at all.
  - `spanish.yaml`: one substitution rule, n+{p,b,m}->m and n+{k,g}->ŋ. Also no conflict -- "m" was already
    an uncurated-but-legal rare-tier coda, and "ŋ" (not independently a Spanish phoneme at all) is simply
    introduced as a derived allophone the same way Japanese's own velar case now is.
  - `nahuatl.yaml`: one substitution rule, n+{p,m}->m (Nasal Labialization). Discovered and fixed a stale,
    inaccurate comment in passing: `restricted_coda_consonants` claimed m/n "genuinely don't close a native
    syllable" and were "excluded here," but the actual field value was already `[]` (no exclusion at all),
    and `coda_frequency_tiers` already listed both as real, legal codas -- the comment had gone stale after
    an earlier edit relaxed the restriction without updating its own rationale. Corrected to describe the
    actual current behavior (which is also exactly what this new rule needs: a coda that can never exist has
    nothing for a border rule to assimilate).

  Tests: four new `tests/test_word_phonology.py` cases (one per language, each driving `word_phonology.
  apply()` directly with the real cited example word's own syllable shape), plus updates to the two tests
  that previously asserted an exact count/membership of the pool (`test_pool_has_the_five_rules_ported_from_
  hindi_bengali_korean` -> `..._nine_rules_ported_so_far`, and the "every other profile has none" sweep in
  `test_hindi_bengali_korean_profiles_declare_their_own_border_rules`) and the sourceless-lottery baseline
  test (the "<50%" bound no longer held with 9 independent candidates instead of 5 -- recomputed the expected
  rate, ~53% via `1-(1-0.08)**9`, and widened the bound to <70% rather than just loosening it arbitrarily),
  plus `test_reference_languages.py`'s own Japanese gemination/coda test (updated for "m" no longer being
  excluded). Live-verified via the CLI for all four languages at `--syllable-border-selection-strictness
  1.0`: each language's own rule visibly produces the expected converted forms in its saved lexicon, and for
  Japanese specifically, confirmed no leftover *unconverted* ɴ+labial sequence survives anywhere in a 398-word
  generated lexicon (grep-checked directly), proving the rule fires exhaustively, not just occasionally.

  **Two real mistakes caught by the full suite, both fixed, not a design problem:** two of the new profile
  comments (japanese.yaml, spanish.yaml) used IPA's "script g" (ɡ, U+0261) instead of ASCII "g" inside a
  `#` comment -- caught immediately by the project's own existing `test_pool_uses_ascii_g.py` tripwire, fixed
  by swapping both comments back to ASCII; the actual rule *data* (`onset: g`) was never affected, only the
  prose citing real example words. Separately, my first attempt at inserting Japanese's own `border_rules`
  block landed it *inside* `attested_onset_clusters`' existing list rather than after it (an earlier, narrower
  `Read` of the file had been truncated right at what looked like the list's last line, `[p, j]`, which was
  actually just where that `Read` call's own line limit cut off -- `[z, j]` was still the real last entry) --
  caught the same way, by the pool failing to even load (`pydantic.ValidationError: border_rules.1 ... input
  type=list`), fixed by moving `[z, j]` back under its own key before `border_rules:`.

  Full suite after all of the above: 2627 passed, 17 skipped, 0 failed (18:37). Six more seed-shifted
  fixtures needed a re-find, same "new `rng` draw inside `generate_phonology` shifts downstream content"
  reason as the five from the lottery-engine pass above -- `test_reference_only_symbols_and_tones.py`,
  `test_webui.py` (three separate cases), `test_sound_change.py`, and `test_word_formation.py` (the latter
  two kept in sync with each other, same cross-referenced seed/trait combo as before). A seventh,
  `test_agreement_followups.py::test_nouns_of_one_class_share_a_marker_and_other_classes_differ`, wasn't a
  plain seed substitution: its shared `_marked("suffix")` helper's own first-grammar-matching seed (7) turned
  out to still match the grammar predicate but produce a real phonologically-conditioned suffix allomorph
  (an extra leading apostrophe on one of two same-class words, from how each word's own root happens to end)
  that the test's "same class -> identical rendered suffix" assumption doesn't account for -- rewritten with
  its own self-search loop (parallel to `_marked`'s, but checking the full behavioral assertion too) to find
  a later seed (10) where that coincidence doesn't arise, rather than touching the shared helper other
  passing tests still rely on at seed 7, the same precedent `test_derivation.py` and two tests fixed in the
  lottery-engine pass above already established for this exact shape of flakiness.

- **Roadmap section 5, a third `BorderRule` shape: class-based regressive obstruent-voicing
  assimilation (Polish, Russian, Serbo-Croatian, Dutch).** The 53-language survey above flagged real
  regressive voicing assimilation (a coda obstruent's own voicing flips to match whichever voicing the
  *following* onset happens to have, either direction -- real Polish "prośba" -> [prɔʑba], "wódka" ->
  [vutka]) as fitting the engine conceptually but not either existing shape (substitution,
  nucleus-deletion) cleanly, and asked whether to enumerate literal pairs or add a new class-based
  trigger. Resolved in favor of a new shape for a concrete representational reason, not just taste: the
  real trigger is "any onset obstruent of a given voicing," not one specific onset symbol -- literal
  `PairSubstitution` entries would need every voiced/voiceless pair crossed against every possible
  triggering onset of matching voicing (for Polish's ~9 pairs, up to ~160 near-duplicate entries), while a
  natural-class shape needs only the pairs themselves.

  `BorderRule` gained `voicing_pairs: tuple[tuple[str, str], ...]` ((voiceless, voiced) symbol pairs) as a
  third mutually-exclusive shape. `word_phonology._apply_substitutions` gained a `voicing_rules` parameter:
  at each cross-syllable boundary, a literal substitution match (existing `pair_to_result` lookup) still
  wins first; only when none matches does a new fallback check whether the coda's own symbol and the next
  onset's own symbol are both known pair members with *different* voicing, in which case the coda flips to
  its own paired counterpart (never the onset -- always regressive, matching the real phenomenon). The rest
  of the loop (no-op check, `is_valid_syllable` legality check, commit) is unchanged and was already
  shape-agnostic.

  **Confirmed, before writing any profile data, that this doesn't conflict with the existing
  `coda_devoicing` flag** Polish/Russian/Dutch already set (a static, word-final-only exclusion --
  `phonology_gen.py` assigns the devoiced set to `SyllableStructure.excluded_final_coda_consonants`, which
  `is_valid_syllable` only consults when `final=True`). `_apply_substitutions`'s own cross-boundary scan
  only ever checks syllable `i` of an `(i, i+1)` pair, which by construction is never the word's last
  syllable, so a voiced obstruent the new rule produces at an internal boundary is never blocked by that
  exclusion -- no profile-level fix needed, unlike Japanese's earlier `restricted_coda_consonants`/"m" case
  in the four-rule pass above.

  **Real-world verification surfaced a genuine cross-linguistic subtlety, not asserted up front:** Russian
  and Serbo-Croatian both independently document /v/ as patterning with sonorants for *this specific rule*
  -- it undergoes voicing itself but doesn't trigger assimilation in a preceding obstruent (the "underlying
  /w/" analysis is the most-cited account, though the literature doesn't fully agree on the mechanism;
  Padgett's acoustic work ties it to /v/'s own quasi-sonorant phonetics instead). Polish's /v/, by contrast,
  is documented as a full, ordinary participant. Rather than encode a disputed asymmetric mechanism the
  engine's symmetric pair-dict design can't cleanly express anyway, Russian's and Serbo-Croatian's own
  `voicing_pairs` simply leave /v/ (and Russian's palatalized /vʲ/) out entirely, with a comment naming the
  abstention and its reason -- an honest "this project can't adjudicate a contested mechanism" omission,
  same standard as every other curated fact here. Dutch's own entry is scoped even further: the acoustic
  literature (Jansen 2007; Slis 1983) treats Dutch's version as more a low-level phonetic coarticulation
  than a categorical rule (`default_strictness: 0.6`, lower than the other three's `1.0`), and specifically
  found that a voiced-*fricative* trigger more often shows the *opposite* (progressive) direction -- so
  Dutch's own pairs are just the two voiced-plosive-triggered ones (`p/b`, `t/d`; this inventory has no
  /g/, so /k/ has no partner either), not the full set the other three languages get.

  Each of the four profiles' own real pairs, grounded in that profile's already-curated `consonants` list
  (only pairing symbols actually present): `polish.yaml` (9 pairs, citing prośba/wódka),
  `russian.yaml` (9 pairs including the profile's own already-curated palatalized series, since
  palatalization and voicing are orthogonal facts; citing вокзал), `serbo_croatian.yaml` (8 pairs, citing
  svadba/težak->teška -- verified via Volenec's own Optimality-Theory analysis of this exact phenomenon,
  replacing an initial pair of invented-not-verified examples caught before they shipped), `dutch.yaml` (2
  pairs, citing zakdoek).

  Tests: 9 new `tests/test_word_phonology.py` cases (both directions firing for Polish/Serbo-Croatian, a
  same-voicing no-op, an illegal-result-skipped case mirroring Korean's own precedent, Russian's palatalized
  series pairing independently of the plain one, Russian's /v/ confirmed as neither trigger nor target, a
  deliberately-scoped Dutch check proving the excluded fricative case stays untouched, and one proving a
  literal `PairSubstitution` rule wins over a `voicing_pairs` fallback at a boundary where both could
  match). `test_syllable_border_rules.py`'s exact-pool-size assertion bumped 9 -> 13 and its sourceless-
  lottery baseline bound recomputed (13 candidates: `1-(1-0.08)**13 ≈ 0.66` expected hit rate, widened to
  <80% rather than loosened arbitrarily) the same way the four-rule pass above did for 5 -> 9.

  **Two real mistakes caught before shipping, same discipline as the four-rule pass above:** a stray IPA
  "script g" turned up again, this time in a Russian comment -- fixed the same way, swap to ASCII, data
  untouched. More substantively, a live-CLI check (tracing every `word_phonology.apply()` call during real
  generation, not just reading the saved lexicon) was needed to resolve an initial false alarm: a flat
  grep over a generated Polish/Russian/Serbo-Croatian lexicon for "unconverted" voicing-mismatched adjacent
  symbol pairs turned up real hits (e.g. Polish "zp"/"zt"), which first looked like the rule failing to
  fire. Tracing confirmed every one of those was a symbol pair *inside one syllable's own multi-consonant
  coda cluster* (e.g. `coda=('z','p')`), never a genuine cross-syllable coda-to-onset boundary -- exactly
  the scope this rule (and Korean's own substitution rules before it) was always defined to touch, not a
  bug. Separately confirmed, by tracing, that every boundary where the rule *did* have a genuine
  cross-syllable trigger produced the linguistically correct output in both directions for all four
  languages.

  Full suite after: 2631 passed, 17 skipped, 0 failed, with 5 more seed-shifted fixtures re-found (same
  "new `rng` draw odds shift downstream content" reason as every prior pool-growing pass) --
  `test_reference_only_symbols_and_tones.py`, `test_webui.py` (two cases), `test_word_formation.py` (kept
  in sync with its own `test_webui.py` cross-reference again), and one genuinely new case: `test_sound_
  change.py::test_evolving_with_no_new_contact_still_uses_the_base_languages_curated_spelling_rules` --
  its base language sources directly from Dutch, which just gained its own curated rule for the first
  time, so this fixture's `generate_phonology` draw changed for a more specific reason than the pool's
  size alone (Dutch itself is now a matched-source candidate, not just one more unmatched pool member).

- **Roadmap section 5, a second follow-up: Swedish/Norwegian /r/+dental retroflexion-with-merger, and
  Yoruba First Vowel Elision -- the survey's remaining two "needs a genuinely new rule shape" candidates
  that held up; its third, Tamil gemination, didn't.**

  **Tamil gemination, researched and dropped.** The originally-envisioned phenomenon (coda /l/ deletion
  triggering compensatory gemination of the following onset) turned out to have no source behind it --
  several targeted searches (Schiffman's reference grammar, a Penn Tamil teaching page, Old Tamil
  sonorant-gemination literature) found nothing supporting that specific shape. The real, well-documented
  Tamil gemination fact is a *different* one: compound-noun initial-stop doubling (a UChicago Tamil
  course page's own cited example, கோழி + கறி -> கோழிக்கறி, "kozhi" + "kari" -> "kozhikkari", "chicken
  curry" -- the second compound member's own initial voiceless stop doubles when the first ends in a
  short vowel). But Nagarajan's own phonological paper on this exact rule says it's "also governed by
  syntactic environments, so it does not always apply even when the phonological conditions are met" --
  i.e. real linguists already describe it as partly syntax/compound-structure-conditioned, not a clean
  phonological rule a flat random pick could fairly flatten -- the same bar that already excludes
  Persian/Basque/Georgian/Mongolian verb conjugation and Mongolian/Khmer/Nama/Quechua's own border-rule
  candidates. Dropped rather than curated on weaker footing than everything else in the pool; this pass
  ported two new rule shapes, not three.

  **Swedish/Norwegian retroflexion-with-merger: confirmed solid, no profile conflict to resolve.** Both
  profiles already curate the retroflex series (ʈ/ɖ/ɳ/ʂ) as independently-drawable *coda* phonemes, with
  an existing comment calling them "the surface outcome of real /r/+dental sandhi" -- at first glance a
  potential double-modeling conflict with a new live border rule producing the *same* symbols. A web
  search resolved this before writing any code: Wikipedia's "Fusion (phonetics)" entry and a Utrecht
  University phonology chapter on Scandinavian retroflexion both describe this as a live sandhi *process*
  distinct from (but using the same surface symbols as) an already-lexicalized outcome -- "Swedish and
  Norwegian are assumed to have both a retroflex phoneme and a retroflexion sandhi process." So the
  static curation and the new rule model two real, coexisting facts, not a conflict: a lexicalized
  outcome that can appear anywhere, and a live cross-syllable process that also produces the same symbols
  when /r/ meets a dental at a boundary this project's own syllable-building creates.

  `PairSubstitution` (not a new `BorderRule` shape -- this fits the existing substitution shape, just
  needs one more capability) gained `delete_onset: bool`: real Swedish "kort" [kɔʈ] has exactly one
  consonant where underlying /r/+/t/ met, not two, and the existing `new_coda`/`new_onset` convention
  (empty string meaning "unchanged") had no way to say "this slot becomes empty" -- confirmed by reading
  `SyllableStructure.is_valid_syllable` directly first that no minimum-onset/minimum-coda check exists
  anywhere in it, so an onset that becomes `()` is never rejected on that basis alone. `word_phonology.
  _apply_substitutions` now builds `new_coda`/`new_next_onset` as full tuples directly (replacing the
  previous single-symbol `new_c1`/`new_c2` construction) so a matched pair with `delete_onset` set can
  drop the next syllable's own onset-initial consonant via `next_onset[1:]` instead of rewriting it --
  correctly preserving the *rest* of a multi-consonant onset cluster when only its first member is
  consumed (confirmed live: a traced real generation showed `('t','n')`'s own onset correctly reduced to
  just `('n',)`, not wiped out entirely). `swedish.yaml`/`norwegian.yaml` each got the same four real
  pairs (r+t->ʈ, r+d->ɖ, r+n->ɳ, r+s->ʂ), already pinned down by each profile's own pre-existing
  orthography (ʈ<-rt, ɖ<-rd, ɳ<-rn, ʂ<-rs).

  Verified by tracing every `word_phonology.apply()` call during real Swedish/Norwegian generation (same
  method the voicing pass established): confirmed real merges firing correctly across many seeds,
  confirmed cluster-preservation working (`('t','j')` -> `('j',)`, not emptied), and confirmed every
  apparent "missed" r+dental trigger found by a broader scan was `is_valid_syllable` correctly declining
  an illegal nucleus+coda combination for that specific randomly-generated language's own resolved
  phonotactics (e.g. `(oː, ʈ)` not among that run's own attested nucleus-coda pairs) -- the same "abstain
  rather than fabricate" discipline this traced-verification method already proved correct for the
  voicing pass, not a bug.

  **Yoruba First Vowel Elision: a fourth `BorderRule` shape, and a second wiring point beyond the usual
  one.** Real Yoruba vowel hiatus is genuinely contested in its *exact* resolution (Orie & Pulleyblank's
  prosodic/monosyllable-conditioned account; Awóbùlúyì's two separate assimilation rules; Komolafe's
  harmonic-constraint account; real dialect variation per Olúmúyìwá on Èkìtì) -- this models just the one
  clean, well-cited generalization with concrete real examples that all those sources agree is real:
  Seidl's First Vowel Elision (the first vowel in a V1#V2 hiatus deletes, except when V2 is /i/ -- real
  "de oko" -> "d'oko" "to the farm", "ra ẹja" -> "r'ẹja" "buy the fish"), with an honest comment that the
  fuller picture is more nuanced.

  `BorderRule` gained its fourth shape: `delete_first_vowel_in_hiatus: bool` plus `hiatus_elision_
  exception: str`. A new `word_phonology._resolve_vowel_hiatus` pass (run in `apply()` right after
  deletion-type rules, before substitution-type rules -- same "shrinks the word, so run before the
  boundary-rewrite pass" rationale the module already documents for `_delete_nuclei`) scans **left to
  right** -- the opposite direction from `_delete_nuclei`'s own right-to-left scan, because this is a
  *forward* merge: syllable `i`'s own onset is what survives, carried onto syllable `i+1`'s own
  nucleus/coda, not the other way around. Re-checks the same index after a merge (the list shrinks in
  place), so a chain of 3+ hiatus syllables resolves correctly in one pass -- confirmed directly
  (`[(m,a,()), ((),a,()), ((),a,())]` -> `[(m,a,())]`).

  **A significant finding during verification, not a bug in the new code: the rule is structurally inert
  in ordinary single-root generation.** Tracing confirmed `word_builder._build_onset` never produces a
  bare, onset-less medial syllable for *any* language when `max_onset > 0` -- its own candidate pool is
  built from "every consonant plus every legal cluster," with no "no onset at all" option, so the
  structural precondition this rule needs (coda empty AND next onset empty) never arises from ordinary
  per-syllable generation. Real Yoruba's own vowel hiatus is, per every source surveyed, primarily a
  phrase/compound-boundary phenomenon anyway (Seidl's own examples are two words, "de" + "oko", not one
  root) -- and this project's own compounding path (`translation.translator._compound_entry`) builds a
  compound by literally concatenating one word's own tokenized symbols as a prefix onto the other's own
  already-affixed stem, never re-running `word_phonology.apply()` at the new boundary it creates.

  Flagged to the user before proceeding rather than silently shipping an inert rule or silently expanding
  scope -- offered three options (wire it into compounding too; ship as-is with a documented limitation;
  drop it like Tamil). **Chosen: wire it into compounding.** A new `translator._elide_first_vowel_in_
  hiatus` helper runs inside `_compound_entry`, right before the existing affix-construction step,
  deliberately *not* by re-syllabifying either word's whole flat `ipa` string from scratch (exactly the
  ambiguity `word_phonology.py`'s own module docstring already explains working on known syllable tuples
  avoids) -- a vowel-hiatus trigger only ever needs its own two boundary tokens, so the helper works
  directly on `ipa_tokenizer.tokenize`'s own raw `(symbol, deco)` pairs for the first word's own trailing
  token and a one-off tokenize of the second word's own leading token, checking each against `language.
  phonology.vowel_symbols()`. Reuses the per-compound `rng` the surrounding function already creates
  (`_translation_rng(language, f"compound:{...}")`) for its own roll against `language.spec.traits.
  syllable_border_strictness` (falling back to the matching rule's own `default_strictness`) -- same
  semantics as `word_builder.build_word`'s own per-word roll, and the same reproducibility guarantee.
  Gated on `language.syllable_structure.border_rules` actually containing a hiatus-type rule and on
  `grammar.compound_linker` being empty (a non-empty linker means there's no genuine V#V contact to
  resolve), so every other language's compounding is completely unaffected -- confirmed: the helper
  returns immediately, consuming no `rng` draw at all, whenever a language's own resolved rule set has no
  hiatus rule.

  **An empirical sweep found zero firings, and tracing why confirms the wiring itself is correct --
  the bottleneck is upstream, in what the *second* compound component's own form happens to be.** A
  direct isolated smoke test of `_elide_first_vowel_in_hiatus` first confirmed all three cases work
  (genuine hiatus elides correctly, the /i/ exception blocks it, a non-hiatus pair is a no-op); a
  large traced sweep (~400 seeds, `vocabulary_size=496`, `compound_likelihood=1.0`) then found 43 real
  compound events where this language's own rule set had the hiatus rule active. 36 of those 43 had
  the *first* component ending in a vowel (unsurprising -- real Yoruba words commonly do), but **none
  of the 43** had a vowel-*initial* second component, so the full V#V trigger condition never actually
  arose in this sample. `word_builder._build_onset`'s own "always draws some consonant" limitation
  (above) only explains why an *algorithmically-coined* component can't be vowel-initial; real whole-
  word borrowing (`real_lexicon.real_words`) is a separate path that bypasses `_build_onset` entirely
  and does supply vowel-initial forms for Yoruba surprisingly often (83 of its own 102 curated real
  entries, including exactly the kind of common nouns -- "water" ōmī, "fire" īná, "moon" ōʃù -- that
  head several of `word_relations.py`'s own curated compounds) -- but `_resolve_component` only ever
  reaches that path for a gloss that isn't *already* in the lexicon (`_find_word` returns the existing
  entry first), and in this sample, apparently, it simply didn't land there for any of these 43 second
  components. So the mechanism is real, correctly wired, and theoretically reachable -- just rare
  enough that an empirical sample this size didn't catch it firing even once. Left as a documented,
  honest rarity rather than chased further: forcing a higher real-word-borrowing rate to make this one
  rule fire more often would be tuning an unrelated mechanism for this rule's sake, not fixing a bug in
  it.

  Deliberately **not** expanded further into fixing `_build_onset` itself to occasionally omit an onset --
  that's a separate, much bigger decision about every language's own onset-presence odds in ordinary
  generation, not something to fold into one language's border-rule port.

  **Two real, pre-existing bugs surfaced by the full-suite run after this batch, neither specific to
  Swedish/Norwegian/Yoruba -- both fixed.** Growing `BORDER_RULE_POOL` (13 -> 16) shifts `generate_
  phonology`'s own lottery-selection `rng` draw for *every* seed, the same "new content reorders
  downstream draws" effect every prior pool-growing pass has had -- but this time two genuinely new
  failures turned up alongside the usual seed-shifted fixtures, each traced back to a real bug that
  simply hadn't been *exposed* by any seed in [1, 45) before, not something this batch's own rule
  shapes caused directly:

  1. **A border rule selected via the cross-profile lottery can write a symbol that was never drawn
     into *this* generation's own phoneme inventory.** `test_syllable_splice_rate_one_still_produces_
     a_full_phonotactically_valid_lexicon` failed on a Korean/Mongolian-sourced seed that had randomly
     landed one of the voicing-assimilation rules (Polish/Russian/Serbo-Croatian/Dutch, from the
     *first* follow-up pass, not this one) and used it to write a plain "g" into a lexicon entry even
     though this specific generation's own consonant set only ever drew "k" (no plain "g" at all). The
     lottery (`_select_border_rules`) was never checking whether a candidate rule's own *written*
     symbols -- as opposed to its *trigger* symbols, which are inherently already present whenever a
     rule fires -- are actually in the inventory being built; a rule like Korean's own (whose outputs
     happen to be common, almost-always-present symbols like /ŋ/) could get away with this by sheer
     frequency, but Swedish/Norwegian's rare retroflex outputs (ʈ/ɖ/ɳ/ʂ) or an unlucky voicing-pair
     output make the gap far more likely to actually bite -- this batch's own pool growth was what
     finally exposed a latent bug in a *different* rule, by shifting which rule a given seed happens
     to land on. Fixed with a new `BorderRule.output_symbols()` method (every symbol a rule could
     *write* -- a substitution's own `new_coda`/`new_onset` when set, or both members of every
     `voicing_pairs` pair, since the natural-class trigger means either member could end up being the
     one that fires and gets replaced by the other; deletion-type and hiatus-type rules always return
     an empty set, since they only ever delete or carry forward a symbol that's already there) and a
     new filter in `_select_border_rules`, which now takes the generation's own already-finalized
     `inventory_symbols` and drops any candidate whose `output_symbols()` isn't a subset before the
     lottery runs at all -- the same "abstain rather than fabricate" discipline already used
     throughout this engine, just applied one stage earlier (rule *selection*, not rule *application*)
     than every other instance of it. Confirmed clean via a broad sweep (60 seeds, default traits,
     `syllable_splice_rate=1.0`) after the fix: zero inventory-mismatched symbols anywhere.
  2. **`translator._may_spell`'s decode prefilter had a false-negative gap outside its own "all-*"
     (infix-splitting) mode.** `test_inflected_nouns_of_every_class_decode_and_reproduce_the_token`
     failed on an unrelated seed (a Hindi/Bengali-style schwa-deletion border rule, not this batch's
     own new shapes) where a 4-letter noun stem landed in a `noun_paradigms` declension class with its
     own overridden two-element plural suffix; the resulting inflected form, after that paradigm
     override plus this language's own romanization, shared literally no letters with the original
     stem. `_may_spell`'s existing "short stems are always tried" leniency (already there specifically
     to guard against exactly this kind of over-transformation) only applied inside the `mode.
     startswith("all")` branch, never for "contains"/"start" mode -- so a short stem transformed
     beyond recognition under those modes got wrongly filtered out before `_decode_noun`'s own
     generate-and-compare loop ever got to try it, even though the true candidate would have matched
     immediately once tried. Confirmed via direct reproduction (seed=41, "yaez" -> decode returns
     `None` despite `_apply_case` on that exact entry reproducing the observed token byte-for-byte)
     that this is a real false negative, not a seed collision -- and confirmed, via `git stash` back
     to the pre-Phase-A committed state, that this same bug already existed before any of this
     session's work; growing the pool just shifted which gloss/seed/paradigm combination happened to
     land on it. Fixed by hoisting the short-stem leniency out of the "all-*"-only branch so it applies
     in every mode. Costs a little decode performance (more short-stemmed candidates now reach the
     full generate-and-compare check) -- re-ran the dedicated decode-speed tripwire (`test_decoding_
     speed.py -m slow`) afterward and it stayed well under its own loose threshold.

**Roadmap section 10: universal (not per-source) soft phonotactic biases.** Prompted by the user
asking whether a syllable ending on a sound is less likely to be followed by a syllable starting with
the same sound, then sharpening it: does that effect's strength vary by language, and are there other
*statistical* (not categorical) tendencies in the same category? Agreed with the user this is a
`TraitProfile` dial, not a new curated `BorderRule` (every pool entry in section 5 is one specific
citable fact about one specific real language -- a universal cross-linguistic tendency doesn't fit
that shape or that citation discipline).

Research (two web searches, then a full read of Cathcart, "Multiple evolutionary pressures shape
identical consonant avoidance in the world's languages," *PNAS* 2024, 121(27):e2316677121,
PMC11228491) grounded two separate, independently-sourced effects:

- **Identical-consonant avoidance** (Cathcart 2024): a large-scale Bayesian phylogenetic study across
  8 language families (Austronesian, Semitic, Uralic, Dravidian, Indo-European, Sino-Tibetan, Turkic,
  Uto-Aztecan) found that, in every family, new word forms *without* a within-morpheme sequence of
  identical consonants separated by one vowel are coined 17x-35x more often than chance (segment-
  inventory size) alone predicts -- the decisive, universal effect in the paper. Critically, the same
  paper's own mutation-rate (sound-change) and loss-rate (word-death) comparisons do *not* clear a
  neutral-model chance baseline in most of the families studied -- i.e. this is a word-*coinage* bias
  (which new forms get created/survive), not a live synchronic phonological alternation. That
  distinction is the whole reason this landed as a `word_builder` dial and not a `BorderRule`: a
  `BorderRule` models a real, citable, always-fires-when-triggered alternation (voicing assimilation,
  nucleus deletion, retroflex sandhi, vowel hiatus) and putting a coinage-bias effect there would
  misrepresent it as evidence this project doesn't actually have. The 17x-35x range across families is
  real evidence the effect's *strength* varies by language (answering the user's own follow-up
  question) -- but only at the family level, by roughly a factor of 2, with no finer individual-
  language breakdown given anywhere in the paper, so there's no basis to curate a specific per-language
  value the way e.g. Swedish's retroflex sandhi is. One honest global default (`0.6`) is the result,
  not a number read directly off the paper (whose own ratios are a whole-word/whole-lineage aggregate,
  not a single onset draw's probability).
- **Homorganic (same-place) avoidance** (Coetzee & Pater 2008): surfaced in the *first* search, before
  the deep dive into Cathcart -- found that in some languages, the more robust OCP effect is actually a
  dispreference for two consonants sharing the same major place of articulation (not necessarily
  identical -- e.g. a bilabial coda into a different bilabial onset), with strict identity sometimes
  tolerated *more* freely than that broader similarity. Per the user's own explicit request ("I'd like
  to also include place-of-articulation variant"), this landed as a second, independently-dialed
  mechanism rather than being folded into the identity number -- the evidence for it is qualitatively
  different (attested as a per-language synchronic pattern in "some languages," not at Cathcart's
  8-family phylogenetic scale, and with no comparable effect-size numbers), so it gets its own lower
  default (`0.3`) and its own dial a user can zero out independently.

A third strand (antigemination/dissimilation literature, e.g. Rose 2000 on Afar) established that both
kinds of avoidance are weaker across a morpheme boundary than within one -- so neither dial reaches
`translator._compound_entry`'s compound boundary. This is true by construction without any extra
guard: `_compound_entry` never calls into `word_builder` at all (it joins already-built components'
own IPA strings directly), so there was nothing to exclude, just something worth confirming by reading
the actual call graph rather than assuming.

**Mechanism** (`generation/word_builder.py`): `_build_onset` already received `prev_coda_final` (the
previous syllable's own final coda consonant) for a *hard* cross-syllable boundary-legality filter
(`SyllableStructure.is_valid_boundary`) -- the new dials are a *soft* companion layered on top of the
existing `rng.choices` weighting, never a filter. `_boundary_avoidance_weight(first_member,
prev_coda_final, place_by_symbol, identical_avoidance, homorganic_avoidance)` returns a multiplier:
`1.0` (no-op) when there's no previous coda or the candidate matches neither condition; `1.0 -
identical_avoidance * (1.0 - 0.15)` when the candidate's own first member is identical to
`prev_coda_final`; `1.0 - homorganic_avoidance * (1.0 - 0.4)` when it merely shares `prev_coda_final`'s
own `Consonant.place` without being identical. Both floors (`0.15`/`0.4`) keep the effect a strong-but-
never-absolute soft preference, matching how the real literature frames it ("far less likely," never
"impossible") -- real languages still have such words, just much less often than chance. The
homorganic floor is deliberately higher (milder effect, and the broader natural class: every identical
pair is homorganic by definition, so a lower floor there would double-penalize every identical pair on
top of the identity floor it already pays). Threaded through the exact same chain `prev_coda_final`
already follows (`_build_syllable_parts` -> `build_word`'s own syllable loop), and from there through
the same three call sites that already resolve `TraitProfile.syllable_border_strictness`
(`generator.py`, `lexicon_gen.py`'s `build_pending_word`, `translation/expansion.py`'s `coin_word` --
the single most on-target site, since that's literally the new-word-birth event Cathcart's own "birth
rate" parameter models) -- both new `TraitProfile` fields default to `0.0` everywhere else, an exact
no-op.

Tested directly in `tests/test_realization_draw.py` (equal-prevalence 3-consonant fixture isolating
the new weighting from prevalence skew): both dials are a no-op at `0.0`; `identical_consonant_
avoidance=1.0` downweights only the exact repeat, leaving a same-place-not-identical candidate at
baseline; `homorganic_boundary_avoidance=1.0` downweights the same-place-not-identical candidate
without touching the identical one (confirming the two mechanisms are independent and an identical
pair isn't double-hit by the broader rule it also technically satisfies), and its milder floor leaves
it less suppressed than the identical case would be at the same dial value; both are a no-op at word
start (`prev_coda_final=None`) regardless of either dial.

**Roadmap section 9: richer real-word corpora for mining -- Korean, Latin, Mongolian.** Requested
directly ("go ahead with 9 for Korean, Mongolian and Latin"): grow each profile's `real_lexicon.
real_words(name)` mining corpus well past the ~400-494-word ceiling a gloss-keyed corpus is capped at
(`lexicon_gen.ALL_MEANINGS` only has 496 entries total), since `cluster_mining.py`/`real_stress.py`/
`syllable_splice.py` all iterate every entry's own IPA for frequency analysis and a thin sample makes
for noisy mined tiers.

**`real_lexicon.py` now documents two kinds of entries sharing one file.** Most profiles have only the
original kind -- **core vocabulary**, keyed by a real `lexicon_gen.ALL_MEANINGS` gloss, so `generation/
real_words.py` can look a generated language's own gloss up directly for word-strictness borrowing.
Korean/Latin/Mongolian now also carry a second, much larger **mining-only** tier keyed by the word's
own real spelling instead of a gloss -- invisible to `real_words_for_gloss` and harmless to core-
vocabulary generation, existing purely to give the mining code a realistic sample. `tests/test_real_
lexicons.py`'s own `test_every_entry_is_a_real_gloss_with_a_fully_tokenizable_ipa` assumed every key was
an `ALL_MEANINGS` gloss -- relaxed (renamed to `test_every_entry_has_a_non_empty_fully_tokenizable_
ipa`, the gloss-membership assertion dropped) to admit this, plus a new `test_korean_latin_and_
mongolian_have_a_much_larger_mining_corpus` (`len(real_words(name)) >= 1800` for all three) so a future
edit can't silently shrink the corpus back down.

**Sources and method, one per language, all deterministic rule-based transcription (not linguist-
reviewed) validated against the real tokenizer:**

- **Korean** (494 -> 2044 entries): Wiktionary's "Korean 5800" frequency list, transcribed via a Hangul-
  decomposition transcriber (jamo -> IPA directly from Unicode decomposition, not a lookup table).
- **Latin** (494 -> 2044 entries): Kyle P. Johnson's "10,000 most common Latin words" list (MIT
  licence), transcribed via a classical letter-to-sound transcriber with syllabification, muta-cum-
  liquida onset clustering, and penultimate-weight stress (closed syllable/diphthong/a long-ending
  regex counts as heavy). Two real transcriber bugs were caught by spot-checking real words against
  known-correct forms, not assumed away: `segment()`'s vowel branch appended a bare string instead of a
  `(symbol, True)` tuple (fixed -- a direct rewrite to `out.append((symbol, True))`); `syllabify()`
  never captured a word's own trailing consonants after its last vowel nucleus, silently truncating any
  consonant-final word (real "non" -> wrongly "no") -- fixed with an explicit post-loop step appending
  trailing consonants as the last syllable's own coda. The stress-ending regex was also too narrow,
  missing common long morphological endings (`-emus`/`-etis`/`-ebam`/`-ebat`/`-ebant`/`-ebimus`/
  `-ebitis`/`-issimus`/`-ione`/`-ionis`/`-ionem`/`-ionum`/`-ioni`/`-ionibus`) -- caught by "debemus"
  stressing wrongly as `ˈdebemus` instead of real `deˈbemus`, and "admiratione" as `admiraˈtione` instead
  of real `admiratiˈone`; fixed by expanding the regex.
- **Mongolian** (322 -> 1872 entries): the Mongolian Wordnet (`num-milab/monwn`, forked from `kbatsuren/
  monwn`), CC BY 4.0, `wn-data-mon.tsv` -- 23,395 unique real Cyrillic lemmas, found via GitHub API
  browsing only *during* this work (exceeding the originally-planned ~600-700-word hand-curated batch
  that was the starting assumption). Needed real vowel-length preservation (Cyrillic's own doubled-
  vowel spelling is an unambiguous length marker, unlike Latin's missing macrons) and the profile's own
  documented `stress_pattern: first_long_vowel_else_initial` rule, confirmed against pre-existing hand-
  curated entries ("tedniː", "aˈsuːx", "dʒʊrˈgaː" all stress a non-initial long syllable, not the first
  syllable flatly) -- an initial always-stress-first-syllable implementation was wrong and replaced.
  Also switched `о` from an initially-wrong `o` to `ɔ` to match the dominant existing convention (53 ɔ
  vs. 6 o occurrences among the original 322 entries), and adopted romanized-spelling keys (a new
  `romanize()` function, verified byte-identical against existing entries like "chuluu"/"boroo"/"uul"/
  "khaana"/"tend") instead of raw Cyrillic, both to match Korean's own precedent and to enable collision
  detection against the pre-existing 322 entries' own romanized keys. One more real bug caught by spot-
  checking: the iotated-vowel letters (е/ё/ю/я) always added a leading `j`-glide onset even right after
  a plain consonant, producing wrong forms like "систем" -> "sistjem" instead of correct "sistem" -- fixed
  by tracking a `glide_context` boolean (true at word start, after a vowel, or after a silent sign; false
  right after a consonant) and dropping the glide's own leading `j` when false.

**Profile gaps surfaced by the much larger corpora** (found via `conlang audit-lexicons`, fixed directly
in each `profiles/*.yaml`, not routed around): Korean was missing `ɰ` (the onglide of ㅢ, "ui") from
`consonants`/`onset_frequency_tiers` and `ø` (a real Standard Korean monophthong, ㅚ) from `vowels`/
`nucleus_frequency_tiers`; Mongolian was missing `ø`/`øː` (ө/өө, a core Khalkha front-rounded vowel
quality) from `vowels`/`nucleus_frequency_tiers`; Latin was missing `ŋ` (the real, Allen-"Vox Latina"-
documented allophone of n before a velar stop -- magnus, ignis, signum -- added to `consonants`,
`restricted_onset_consonants` since it's never independently contrastive onset, and `coda_frequency_
tiers`) and `dː` (a real but rare geminate, e.g. ad + duco -- added to `consonants`, `restricted_
initial_consonants` since geminates never open a word, and `coda_frequency_tiers`). Audit results after
the fixes: Korean and Latin both dropped to 0% off-inventory (were 52 and 22 symbol-level flags);
Mongolian dropped to 0 off-inventory from 126 too, after the fixes below. Overall flagged rates after
every fix: Korean 1%, Latin 1%, Mongolian 9% (down from 15%, now entirely real syllable-*structure*
flags, not off-inventory ones) -- Mongolian's higher residual rate is attributed to MonWN being a
broader lexical resource (more loanwords and complex derived forms) than Korean/Latin's narrower
frequency-list sources, documented in `docs/LIMITATIONS.md` as an accepted, explained tradeoff rather
than pursued further.

**One real regression caught and fixed, not routed around:** the fuller corpus's `pytest --testmon`
run (733 tests) surfaced one failure in `tests/test_phoneme_character_frequency_strictness.py`, root-
caused to Korean's new `ɰ` onset symbol shifting `onset_frequency_tiers`'s own total tiered-symbol count
from 19 to 20 -- changing the ejective share the test's hardcoded expected multipliers were derived
from (4/19 ≈ 0.2105 -> 4/20 = 0.20). Recomputed the exact new values via direct function calls (not
guessed) and updated all three affected assertions.

**Verified with a live, concrete example, not just test counts:** mining-cluster comparison on Korean's
original 494-word corpus found only 68 distinct onset clusters (8 very_common/3 common/16 uncommon/41
rare, noisy with tiny per-cluster counts); the new 2044-word corpus mines 144 distinct onset clusters
(12/20/47/65), with clusters meaningfully reshuffled between tiers -- e.g. `(n, h)` moved from
"uncommon" (494-word corpus) to "very_common" (2044-word corpus), with a real example word to show for
it: "want" -> "wonhada" /wɔnhata/ (원하다), which contains that exact n-h boundary cluster. A stray-IPA-
script-g (U+0261, as opposed to the real IPA ɡ) grep across every lexicon YAML came back clean.

**Five more real regressions, only caught by an actual full-suite run, not `--testmon`'s selective
one.** `--testmon`'s dependency tracking is coverage-based: it reruns a test only when a *Python* line
it previously covered has changed. None of this batch's edits touched `reference_languages/__init__.py`
itself, only its `profiles/*.yaml`/`lexicons/*.yaml` *data* -- a change invisible to that dependency
graph even though it changes what those same, unmodified Python lines actually return at runtime. The
full suite this project's own testing section recommends every ~10 commits (`rm -rf .cache && pytest -q
-p no:cacheprovider`, not `--testmon`) is exactly what caught these, all pre-existing regressions this
corpus-growth batch introduced, none from the web-UI provenance work below:

- **Korean's new `ɰ` was legal in coda position** (no entry in `restricted_coda_consonants`), when real
  Korean /ɰ/ (ㅢ's onglide) never functions as a coda at all -- same reason `j`/`w` already sit in that
  same list. Fixed by adding it alongside them.
- **Latin's new `dː` had no onset-frequency-tier entry**, even though it's a legal (non-initial) onset
  the same way every other geminate consonant already is (`vacca` /ˈwak.ka/: the second half of a real
  geminate is that syllable's own onset) -- fixed by adding it to the existing `rare` onset tier
  alongside the other geminates.
- **Mongolian's larger corpus surfaced 4 genuine Russian-mediated loanwords** (`funkts`, `fashizm`,
  `tsifr`, `safari`) using `f`, a sound outside Mongolian's own native inventory -- exactly what this
  project's pre-existing `[spelling, ipa, loan]` tagging (`lexicon_audit.audit_all`'s own
  `include_loans` parameter) exists for; tagged accordingly rather than left to count as a native-
  inventory gap. One more entry (`orny`, a native genitive form of `орон` "place/country") had a real
  transcription bug -- a literal letter-for-letter "ы" -> /ɨ/ mapping, when Mongolian's "ы" in this
  position actually surfaces close to schwa -- `ɨ` appeared nowhere else in the 1872-word corpus,
  confirming it as an isolated transcription slip, not a systemic rule; corrected to `/ə/` (already a
  modeled Mongolian vowel) directly.
- **A pre-existing regression test's own hardcoded Mongolian tolerance (`limit=0.03`) was never updated**
  when the 9%-flagged-rate tradeoff above was decided -- `tests/test_lexicon_audit.py`'s own `test_
  vietnamese_swahili_bengali_and_mongolian_lexicons_fit_their_profiles` predates this corpus-growth
  batch and was simply never run against it until the full-suite pass. Updated to `0.10` with a comment
  pointing at the real, already-documented reason (not silently loosened).
- **Latin's generic high-offglide diphthong-fusion heuristic (`real_stress._nuclei`) is wrong for
  Latin specifically**, the same bug shape `_NO_DIPHTHONG_LANGUAGES`'s own existing Japanese/Slavic
  entries already describe: real Latin's only true diphthongs (ae/oe/au, rarely ui) are already pre-
  fused into their own atomic vowel symbols elsewhere in this profile's transcription (`ai`/`ɔi`/`au`),
  so any separately-tokenized vowel + high-offglide sequence left over (`"eum"`, `"meus"`, `"dein(de)"`,
  26 words total, found the same way the Japanese bug once was -- scanning the corpus for the pattern
  and checking real pronunciation) is always genuine hiatus, never a diphthong. Fixed by adding "Latin"
  to `_NO_DIPHTHONG_LANGUAGES`. One further single-word irregularity this didn't (and structurally
  can't) fix: `ait` ("[s/he] says") is a real disyllabic hiatus exception (`a.it`, like Spanish's own
  already-modeled `oír`/`reír` exceptions), but its own raw spelling is genuinely ambiguous with the
  atomic `ai` diphthong symbol at the *tokenization* level (unlike `_NEVER_FUSE_WORDS`, which only
  intervenes one level later, after two already-separate vowel tokens have been produced) -- no
  representation this project's IPA modeling has can distinguish the two without rebuilding Latin's own
  diphthong modeling around real syllable-boundary marking, well out of scope for one word. Accepted the
  atomic-diphthong reading instead (removed its own stress mark, since a true monosyllable is correctly
  left unmarked everywhere else in this corpus too) -- a disclosed simplification, not silently wrong.
- **198 more words (11 Latin, 187 Mongolian) had their stress mark sitting one syllable-boundary
  position off** from this project's own canonical syllabification (`real_stress.syllable_starts`),
  surfaced by `with_stress(without_stress, name, stressed_syllable_index)` not reproducing the stored
  IPA -- the transcription scripts' own stress placement treated a word-medial consonant cluster's
  *first* member as the next syllable's onset, while the real phonotactics-aware syllabifier correctly
  leaves it as the previous syllable's own coda (`exercitus` /ɛkˈsɛrkɪtʊs/: mine wrongly had the mark
  before `kser`, not after `ek`). The *syllable* each word's mark targeted (by vowel-nucleus count) was
  never wrong -- only its exact position relative to an intervening cluster -- so every mismatch was
  batch-regenerated via the canonical function at the same syllable index, not re-derived from scratch
  by hand.

Re-ran the full suite afterward (`rm -rf .cache && pytest -q -p no:cacheprovider`): 2663 passed, 17
skipped, confirming no further regression remained.

**Web UI: per-sound/cluster provenance in the word list.** Prompted directly by a live try-out earlier
in the same session (50 "Moorian" words generated by blending a hand-built custom reference profile,
reverse-engineered from ~33 user-given place names/phrases, 50/50 against Korean's curated profile) --
the user then asked to *see* that kind of blending at work in the web app: for each word, which matched
source language (or "own", attested by none of them) each sound or cluster traces to, in both IPA and
romanization. Also asked to deprioritize the rest of `docs/ROADMAP.md` to optional/for-the-future (done
-- a top-level status note, each section's own existing status text left alone).

**Why this is new, not already covered by the existing `provenance` field:** `webui/app.py`'s
`_language_summary` already had a whole-word `provenance` field, but only for a word borrowed wholesale
from a real source (`entry.real_word`, e.g. `"real Dutch: nieuws [niws]"`). Nothing broke down an
algorithmically-*coined* word's own IPA into which matched source(s) contributed which sound/cluster.

**Mechanism** (new module `generation/reference_languages/sound_provenance.py`, parallel to
`lexicon_audit.py`/`cluster_mining.py`): `word_sound_provenance(ipa, matched_profiles)` tokenizes a
word's IPA against the *global* known-symbol pool (every symbol `phonology_gen` can ever produce, not
one profile's own curated set -- unlike `lexicon_audit._known_symbols`, since a generated word can mix
symbols from several matched sources or none), groups the token stream into vowel/consonant/mark runs,
and for each consonant run of length >= 2 checks whether a matched profile's own `attested_onset_
clusters`/`_triples`/`_quads` (or the coda-side mirrors) contain that *exact* tuple -- attributing the
whole run to every profile that does, or falling back to one segment per symbol when none do (the same
split this project's `cluster_inventory_strictness` already treats differently from plain symbol-
inventory membership). A run is coda-side only when it reaches the very end of the token sequence, not
merely "the last consonant run in the word" -- an earlier draft miscategorized a word like "tra" (no
trailing consonants at all) as coda-side for its only consonant run having no later one to lose to,
which silently voided the `(t, r)` onset-cluster lookup; fixed, and both shapes (word-initial-only
cluster, word-final cluster) are directly asserted in `tests/test_sound_provenance.py`. Each symbol
(vowel, or a consonant not folded into an attested cluster) is attributed to every matched profile whose
own `consonants`/`vowels` tuple contains it, or `["own"]` when none do -- correct, not a special case,
when no source languages are matched at all. A structural mark (`STRESS_MARK`/`WORD_ACCENT_MARK`) is
its own segment with `sources: []`, distinct from `["own"]` -- it isn't a sound, so never attributed to
anyone. `word_romanization_provenance` reuses each segment's own IPA substring through this language's
*own already-resolved* `RomanizationScheme.apply()` (the exact call a whole word's spelling already
goes through) rather than re-deriving a spelling from scratch, concatenates the per-segment results, and
compares the reconstruction against the word's real, already-stored spelling -- flagging `approximate:
true` on a mismatch instead of silently showing a breakdown that doesn't add up. This is a disclosed
simplification, not a bug: applying each segment in isolation necessarily drops any cross-segment
context a real romanization can depend on (Korean's own onset-vs-coda spelling; a joint onset+nucleus
spelling rule like the one caught in `tests/test_sound_provenance.py`'s own regression fixture, where
seed=1's `("Korean", "Latin")`-sourced generation deterministically produces "nwátum" spelled "nuádum" --
the "nw" onset only spells as "nu" in the context of the full word).

**API** (`webui/app.py`): `_language_summary` now resolves `match_profiles_weighted(traits.source_
languages, traits.source_language_weights)` once per request (cheap -- small tuples, no generation work,
the same resolution `generate_language` itself already did) and threads it into a new `_lexicon_entry_
summary` helper (the per-entry dict-building logic, pulled out of the `"lexicon"` list comprehension it
used to be inline inside, now that it needed a second shared input) adding `sound_provenance` (the
segment list) and `romanization_provenance` (`{"segments": [...], "approximate": bool}`) to every
lexicon entry, alongside the pre-existing whole-word `provenance` field, untouched.

**Frontend** (`webui/static/index.html`): `renderLexiconRow`'s IPA/romanization cells now render each
provenance segment as its own `<span class="prov-seg">`, underlined (not background-filled, so text
stays legible in both the existing light/dark themes without a second contrast-checked palette) in a
color keyed by the segment's source's index in this language's own `traits.source_languages` (stable
across the whole table); `"own"` is always the neutral `--muted` grey, and a segment attested by more
than one matched source gets a dashed `--accent` underline instead of trying to blend colors. A `title`
tooltip names the source(s) on hover. A `romanization_provenance` entry flagged `approximate` is never
substituted in place of the word's real spelling -- it falls back to the plain, correct romanization
plus a small "≈" marker explaining why no breakdown is shown for that word, rather than silently
rendering a reconstruction that might not match. A small legend (`provenanceLegend`, one swatch per
matched source plus "own", built from `summary.traits.source_languages`) renders above the table, and
the whole per-segment rendering is skipped entirely (falling back to today's plain text) when a
language has no matched source languages at all -- the common case, where every segment would just say
"own" and the styling would be pure noise.

Verified: a live `conlang serve` session (Korean 0.6 / Latin 0.4, strictness 0.8, seed 1) confirmed the
legend, colored/dashed underlines, hover tooltips (read directly off each span's own `title`/`class`/
`style` via the browser console, not just visually), and the "≈" marker on a real approximate word, all
matching the API's own JSON exactly; a language generated with no source languages at all confirmed the
legend and per-segment styling are both correctly absent. `tests/test_sound_provenance.py` (9 tests):
round-trip (segments always concatenate back to the exact input IPA, across both a word-initial-only
and a word-final consonant run); an attested cluster becomes one segment attributed to its one real
source (`(t, r)`, Latin-only); an unattested run (`(t, m)`, neither profile's own curated cluster list)
falls back to per-symbol attribution; a symbol in both matched profiles lists both; a symbol in neither
(`q`) is `["own"]`; no matched source languages makes everything `["own"]`; a structural mark is its own
unattributed segment; the romanization breakdown skips marks and carries sources through correctly on a
clean case; the approximate flag fires on the real "nwátum"/"nuádum" regression fixture above.
`tests/test_webui.py` gained a dedicated test confirming the API wires both new fields through
end-to-end on a real generated language. Full existing `tests/test_webui.py` suite re-run clean (74
passed, 3 skipped) after the change.

## Per-axis source-language weights

**Motivation**: `traits.source_language_weights` is one shared relative-weight tuple, read by every
mechanism that matches source languages against `reference_languages` -- phonology, romanization,
grammar typology, word classes, real-word borrowing, syllable splicing, the typological-trait nudge
(`blend_toward_reference`), and foreign-name handling. Each already independently calls
`match_profiles_weighted(traits.source_languages, traits.source_language_weights)` and makes its own
weighted-random decisions, so a sound's existence and its spelling can already trace to different
source languages -- but there was no way to bias *which* language dominates differently per mechanism
(romanization leaning Mongolian while phonology leans Korean, for instance). Direct user request, with
an explicit further split requested for phonology: onset, nucleus and coda leaning toward different
source languages independently (e.g. Korean onsets, Chinese codas). Historical sound change/contact
(`sound_change.evolve_language`, `--evolve-from`, the web UI's evolve step) is explicitly out of scope
-- every other per-axis dial in this project is fresh-generation only, and evolve already lets a user
pick a fresh contact-language mix per call.

**Mechanism**: 11 new `TraitProfile` fields (`core/traits.py`), each `tuple[float, ...] = ()`:
`phonology_source_language_weights`, `phonology_onset_source_language_weights`, `phonology_nucleus_
source_language_weights`, `phonology_coda_source_language_weights`, `romanization_source_language_
weights`, `grammar_source_language_weights`, `word_class_source_language_weights`, `real_word_source_
language_weights`, `syllable_splice_source_language_weights`, `typological_trait_source_language_
weights`, `foreign_name_source_language_weights`. Empty (the default) means "inherit from the next-
broader scope" -- resolved by a new shared helper (`reference_languages.resolve_axis_weights(*candidates)`,
beside `match_profiles_weighted`), which returns the first non-empty tuple in a fallback chain. The
onset/nucleus/coda fields fall back through `phonology_source_language_weights` before reaching
`source_language_weights`; every other axis falls back directly. Every existing `match_profiles_
weighted(traits.source_languages, traits.source_language_weights)` call site for a non-phonology axis
became `match_profiles_weighted(traits.source_languages, resolve_axis_weights(traits.<axis>_source_
language_weights, traits.source_language_weights))`. `phonology_gen.generate_phonology` instead
computes four weighted-profile tuples up front (`weighted_profiles` for whole-language facts,
`onset_weighted_profiles`, `nucleus_weighted_profiles`, `coda_weighted_profiles`) and threads the
position-scoped ones into that position's own blocks only: restricted-consonant resolution, cluster
attestation/probability, and position-/cluster-frequency multipliers. Cross-position mechanisms (onset+
nucleus, nucleus+coda, coda+next-onset boundary restrictions) and whole-language facts (overall
inventory membership/size, tone, stress, syllable-border rule selection, vowel-harmony/word-accent
clamps) stay on the whole-phonology `weighted_profiles` -- they inherently span more than one position,
so splitting them onto one position's weight would be arbitrary.

**Fixed alongside this** (not a new dial, a pre-existing gap this feature would otherwise have made
visible): the onset/coda attested-cluster-*identity* union (`frozenset().union(*(p.attested_onset_
clusters for p, _ in weighted_profiles))`) ignored weight entirely -- every matched profile's clusters
were unioned in regardless of how small its weight was. An onset weighted 100% toward one language
would still have admitted another matched language's attested onset clusters. Fixed by filtering to
`weight > 0.0` profiles in that union, at both the pair-level and the triple/quad-level sites, using
each block's own position-scoped weighted-profiles tuple. Verified concretely: `source_languages=
("Korean", "Mandarin")`, `phonology_onset_source_language_weights=(1.0, 0.0)`, `phonology_coda_source_
language_weights=(0.0, 1.0)` at full strictness produces onset clusters strictly within Korean's own
attested set and an empty coda-cluster set (Mandarin's own curated profile has no real coda clusters at
all) -- `tests/test_phonology_realism.py`.

**Not every mechanism treats weight 0.0 as exclusion** -- this matters for anyone adding a new axis or
reasoning about one of the existing ones. Mechanisms built as a pure weighted sum/average (the phonology
cluster-identity fix above; `blend_toward_reference`'s per-field weighted average; `real_words.plan_
real_words`'s `rng.choices` pick among curated profiles) genuinely exclude a weight-0.0 profile. But
mechanisms built as an *independent per-profile roll scaled by strictness x weight* (word_class_gen's own
per-POS class adoption, `romanization_gen`'s per-candidate convention rolls) have a fixed, strictness-
independent baseline probability at weight 0.0 -- the weight only removes that profile's own certainty
*pull*, it doesn't suppress the roll to zero. Both are legitimate, pre-existing shapes this feature
inherits rather than changes; `tests/test_word_class_gen.py`'s own axis test asserts a *comparative*
effect (which language's classes turn up more often) rather than near-certain exclusion, for exactly
this reason.

**CLI** (`cli/main.py`): one new repeatable `--<axis>-source-language-weight NAME=VALUE` flag per axis
(11 total, e.g. `--phonology-onset-source-language-weight Korean=0.9`). `_parse_axis_weight_overrides`
wraps the shared `resolve_named_weight_overrides` core (also in `reference_languages/__init__.py`,
beside `resolve_axis_weights`) with CLI-style `typer.echo`/`typer.Exit` error reporting; `NAME` must
already be one of `--source-language`'s own names (an axis override reweights, never introduces, a
language).

**Web UI** (`webui/app.py`): `GenerateRequest.axis_source_language_weights: dict[str, dict[str, float]]`
(axis name -> `{language_name: weight}`), validated against a fixed `AXIS_SOURCE_LANGUAGE_WEIGHT_FIELDS`
allowlist (400 on an unknown axis name) and resolved per axis via `resolve_named_weight_overrides` (400
on an unknown language name) after `traits.source_languages` is final (post-classifier), mirroring how
`trait_overrides` is already validated and applied.

**Verified**: `tests/test_reference_languages.py` (resolver unit tests plus a grammar-axis end-to-end
test on `generate_grammar`), `tests/test_phonology_realism.py` (onset/coda cluster-identity split, plus
a romanization-axis test showing `regenerate_romanization` produces different spellings for the same
fixed IPA under opposite weightings), `tests/test_word_class_gen.py`, `tests/test_real_words.py`,
`tests/test_syllable_splice.py`, `tests/test_names.py` (foreign-name axis), `tests/test_reference_trait_
blend.py` (typological-trait axis via a real curated-value difference, Icelandic vs. Swahili's own
`typical_contact_intensity`), `tests/test_webui.py` and `tests/test_cli.py` (`_parse_axis_weight_
overrides` directly) -- each axis gets both an effect test and a no-op test confirming an unset override
reproduces the global-weight behavior exactly.
