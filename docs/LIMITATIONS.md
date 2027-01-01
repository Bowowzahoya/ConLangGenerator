# Known limitations

Things this project **consciously does not do**: each was looked at, and
either declined for a stated reason or implemented as a deliberate
simplification. Not a backlog -- see `DEFERRED.md` for work that is simply
not done yet. Broader architecture notes live in `architecture/OVERVIEW.md`.

## Sounds and phonology

- **No positional allophones.** Spanish `β ð ɣ`, Arabic emphatic
  pharyngealization spreading onto neighbouring vowels, and any
  "intervocalic-only" sound are out of scope: the mechanism would need
  positional allophony, which the phoneme model does not have. Spanish
  lexicons are phonemic (`b d g`).
- **Vietnamese creaky/glottalized tones (ngã, nặng)** are approximated as
  plain pitch; phonation type is not a modeled dimension.
- **Reference-only symbols are never drawn at random** (`ɭ ɽ ʈʂ β ɸ ɕ …`):
  they appear only through seed/real words or a strict source profile.
  Drawing them would re-seed all existing output.
- **Russian `ʃʲ`/`ʒʲ` not added**: ш/ж are always hard, so there is no soft
  counterpart to model.
- **Portuguese diphthongal nasals (`ãw`, `õj`) and French `œ̃` vs `ɛ̃`** are
  not distinguished.
- **Sanskrit Vedic accent declined**: the profile targets accentless
  Classical Sanskrit; Vedic accent is a sentence-level rule, and its data
  sits in specialist dictionaries.
- **Rules that need live morphology are not modeled**: Finnish consonant
  gradation, Turkish/Icelandic morpheme-boundary alternations, Arabic/Hebrew
  article assimilation, Welsh mutation, Japanese rendaku, Korean
  palatalization (*같이*). Bengali's medial inherent-vowel pattern and
  Korean tense /s/ are left out because they are not documented confidently
  enough or not modeled. Mandarin neutral tone and Tibetan tone culmination
  are real but not rule-capturable.
- **The curated syllable-border rule pool (roadmap section 5) only has
  entries from Hindi (schwa deletion), Bengali (word-final only), Korean
  (nasalization, lateralization, tensification), Japanese (moraic-nasal
  place assimilation), Finnish (/n/+/k/ -> [ŋk]), Spanish (coda-nasal
  place assimilation), Nahuatl (nasal labialization before a labial
  onset), Polish/Russian/Serbo-Croatian (regressive obstruent-voicing
  assimilation), Dutch (the same, scoped to just its voiced-plosive-
  triggered pairs), Swedish/Norwegian (/r/+dental retroflexion-with-
  merger), and Yoruba (First Vowel Elision in vowel hiatus)** -- any
  generated language can land any pool rule regardless of its own
  source(s) (not just these fourteen), but the pool itself is still only
  as wide as what's been curated so far. The voicing-assimilation rules
  only ever fire at a genuine cross-syllable boundary (coda-final symbol
  -> next onset-initial symbol), never within a single syllable's own
  multi-consonant coda or onset cluster -- a real scope limit inherited
  from the engine's existing substitution mechanism (the same one
  Korean's own rules already have), not specific to voicing. Yoruba's
  own rule additionally fires at a compound word-boundary (wired into
  `translation.translator._compound_entry` specifically, since that's
  real Yoruba hiatus's own actual linguistic locus), not just inside one
  root the way every other rule here does -- but even there it's rare
  enough to be theoretical in practice: a traced sweep of ~400 seeds
  found 43 real compound events where this rule was active, and *none*
  had a vowel-initial second component, so the trigger never actually
  fired in that sample. This project's own compound-pair glosses need
  the *second* component's own coined/borrowed form to happen to be
  vowel-initial, and `word_builder._build_onset` never produces a vowel-
  initial word via ordinary algorithmic generation for *any* language;
  the one path that can (real whole-word borrowing) only gets reached
  for a gloss not already in the lexicon, which rarely applies to the
  common nouns these compounds draw on -- see `architecture/OVERVIEW.
  md`'s own entry for the full verification trail. A broader survey across all 53
  curated reference languages (see `architecture/OVERVIEW.md`'s own
  entries on this) found a few more real candidates too contested in the
  literature to cite as settled (Tamil's own best-documented gemination
  fact turned out to be partly syntax-conditioned, not a clean
  phonological rule; Mongolian/Khmer/Nama/Quechua likewise) -- not
  ported.
- **`TraitProfile.identical_consonant_avoidance`/`homorganic_boundary_
  avoidance` (roadmap section 10) are both one single global default for
  every generated language, not per-language-curated like the `BorderRule`
  pool above.** The real-world grounding (Cathcart 2024 PNAS for identity;
  Coetzee & Pater 2008 for place) only documents strength variation at the
  language-*family* level (a roughly 2x spread across 8 families for the
  identity effect) or as "present in some languages" (the place effect,
  with no comparable effect-size data at all) -- neither source supports
  curating a specific value per individual language the way e.g. Swedish's
  retroflex sandhi is curated, so this project doesn't pretend to. Both
  dials also apply only within single-root word generation
  (`word_builder.build_word`): they never reach a compound boundary
  (`translator._compound_entry`), consistent with the literature finding
  this kind of avoidance weaker across morpheme boundaries than within one.
- **Serbo-Croatian pitch accent is the least reliable data in the project**
  (233 words from hand recall). Expect real per-word errors.
- **The diacritic romanization style spells `ts`/`tɕ` (and voiced `dz`/
  `dʑ`) with the real, historically-attested single-character IPA
  ligatures `ʦ`/`ʨ`/`ʣ`/`ʥ`** -- genuine IPA characters, not invented,
  but not good behavior: a real user mistook this for raw IPA leaking
  through unromanized, and reasonably so, since no real-world
  orthography actually uses these letters in ordinary writing, unlike
  this same table's other "identity" choices (`ø`, `pʰ`, `bʱ`, ...),
  which really are letters some real orthography or transliteration
  tradition uses as-is. Tracked as an open shortcoming in
  `docs/DEFERRED.md`, not a settled stylistic choice -- the fix (switch
  to an ordinary Latin-extended letter or digraph, reusing one of the
  monoletter/digraph tables' own existing choices for these same four
  symbols) is designed but not yet implemented.

## Real lexicons

- **Best-effort transcription, not linguist-verified**, written to the
  modeled phoneme set (simplified diphthongs, no unmodeled affricates).
- **One word per meaning**: no synonyms, register variants or polysemy.
  Verbs are in citation form, so a strict copy inherits infinitive endings.
- **No inflected forms from real data**: plurals, cases and conjugations of
  a copied word are invented affixes, not the source language's own.
- **Tibetan, Navajo and Zulu/Xhosa are written toneless** although their
  profiles are tonal.
- **Korean, Latin and Mongolian carry a second, much larger tier of
  mining-only entries** (roadmap §9) keyed by the word's own real spelling
  rather than a core-vocabulary gloss, never used by word selection or
  translation -- only by frequency-mining code. These were transcribed by a
  small deterministic script per language, not reviewed word-by-word by a
  linguist (the same "best-effort" standard as the rest of this file, at a
  much larger scale). Known gaps: no vowel reduction/harmony for Mongolian;
  no h-aspiration-merge, liaison, or palatalization for Korean; and Latin's
  stress placement for an open penult is only as good as a short hard-coded
  list of long-vowel endings, since no macron data exists at this scale --
  some open-penult-long-vowel words will get antepenult stress when the
  real word is actually penult-stressed. Mongolian's corpus (1872 entries)
  rests on a single source (the Mongolian Wordnet) found only while this
  work was underway, rather than the dedicated per-language frequency lists
  Korean and Latin (2044 entries each) draw on.
- **The systematic deviation shift is a flat, unconditioned per-symbol table**, not a context-sensitive
  sound law (unlike, say, palatalization's own front-vowel conditioning elsewhere in this project) --
  a given sound either always shifts or never does, regardless of its position or neighbors. Targets
  are picked by feature-distance nearest-neighbor, not real historical sound-law knowledge, and there is
  no lineage-specific bias on *which* neighbour a matched real source language would actually produce
  (e.g. nothing nudges a Dutch-sourced shift toward Dutch's own real historical sound changes
  specifically). One table is shared across every word regardless of which matched source language it
  came from, when more than one is weighted.
- **On-the-fly real-word coinage during translation only ever fires for a
  core-vocabulary gloss `--vocabulary-size` left out of generation** (the
  curated lexicons are keyed by the fixed ~496-gloss core-meanings list,
  and every one of those glosses already has a lexicon entry, real or
  invented, the moment generation finishes -- so `coin_word` is never
  reached for any of them unless the generated vocabulary is smaller than
  the full list, the default case). An arbitrary English word typed
  during translation that *isn't* one of those ~496 glosses can only ever
  reach a real word via one single, un-batched LLM call (costing
  noticeably more per word than generation's own batched gap-fill), and
  often won't even then.
- **Root-and-pattern (templatic) languages never get an on-the-fly
  real-word coinage** -- adapting a borrowed word into an existing
  template (which root to extract, whether the donor word even has a
  compatible consonant skeleton) is a different problem than ordinary
  phonological deviation, not attempted.
- **A real-word-based on-the-fly coinage is never checked against the
  rest of the lexicon for a spelling collision** -- the same non-
  guarantee generation-time real words already have.

## Seed words

- **Structural bias from seed words is a simple per-word scan, not real phonological analysis.**
  `seed_structural_profile` (roadmap section 6's phonology slice) reads onset/coda cluster *size*
  (capped at 2 for the `max_onset`/`max_coda` fields themselves, though the underlying cluster-*identity*
  lists below aren't), cluster *identity* (`attested_onset_clusters`/`_triples`/`_quads` and their coda-side
  mirrors -- a seed word with "str-" now biases toward "str"-shaped onsets specifically, not just
  "2-consonant onsets in general"), per-position word-type frequency tiers (`onset`/`nucleus`/
  `coda_frequency_tiers`, bucketed by a stated share-of-max heuristic, not a corpus-calibrated one),
  `core_vocabulary_average_syllables`, and whether a tone mark is present. A multi-consonant run between
  two vowels is genuinely ambiguous without a real syllabifier (which this project doesn't have) --
  onset of the next syllable, coda of the previous one, or some split of both. `_split_internal_run`
  resolves this via the maximal-onset principle graded against the *universal* sonority hierarchy (the
  same rule `generate_phonology` itself uses for its own onset-cluster candidate pool) -- real
  improvement over the even rougher original "every such run is pure onset signal" reading (which
  misread e.g. a seed word's internal "mp"/"lkm" as a 2-/3-consonant onset cluster no sonority rule
  would ever license as one), but still just a heuristic: a run whose real syllable boundary a human
  would place differently than sonority predicts (a genuinely lexicalized, non-sonority-legal cluster)
  still gets misread, and the word-initial run specifically never contributes coda evidence at all
  (nothing precedes it to be a coda *of*), only onset evidence. Still **not** inferred:
  `vowel_harmony` (too little data in a handful of seed words to detect systematic vowel-feature
  agreement reliably), and nothing beyond phonology -- grammar/romanization/historical-affinity/
  `typical_*` worldbuilding readings don't read this pseudo-profile at all, since it's local to
  `generate_phonology`. `TraitProfile.examples_source_weight` (default `1.0`, same scale as a
  `--source-language` weight) multiplies the whole profile's own automatic, word-count-based weight;
  it scales the pull up or down but doesn't add per-axis confidence beyond what the tier-bucketing
  heuristic itself already does. A seed-word set with no tone-marked word mildly *suppresses* tonality
  (`ReferenceLanguageProfile.tonal` has no "not curated" option, so the inference is always a hard
  True/False), even when that's not the user's intent -- give at least one tone-marked seed word to
  avoid this.
- **Spelling-convention inference from seed words only uses exact-length-matched words, never digraphs.**
  `_seed_orthography_profile` compares a seed word's own letter count against its IPA symbol count and
  abstains entirely when they don't match -- so a word spelled with any digraph, doubled letter, or
  silent letter (e.g. "sh" for /ʃ/, one symbol spelled with two letters) contributes no spelling evidence
  at all, even though it would still force its own phonemes into the inventory and contribute to the
  separate syllable-shape bias. This is deliberate (a greedy length-balancing alignment was considered and
  rejected as *actively wrong* in the common case, not just imprecise -- see `architecture/OVERVIEW.md`'s
  pass-49 entry), not an oversight, but it does mean the feature's own value is proportional to how
  phonetically transparent the user's own spelling habit happens to be. No coarse conventions
  (`syllable_boundary_marker`, `orthography_category`, capitalization rules) are inferred either, only
  per-phoneme spelling rules; and the bias only applies at fresh generation, not during `evolve_language`.
- **A phonotactically-illegal seed word is kept verbatim and only warned about, never repaired** --
  repairing it would violate the feature's own core guarantee (the given words must appear exactly as
  given), so a mismatch with the generated syllable structure is surfaced as a warning, not silently
  fixed.
- **A user-given irregular form is restricted to a fixed set of cells.** `SeedExample.forms` lets a word
  carry its own irregular (suppletive) `plural` (noun), `past`/`non_past`/`present`/`future` (verb),
  `comparative`/`superlative` (adjective), or `accusative`/`ergative`/`genitive`/`dative`/`locative`
  (pronoun -- the word's own gloss must itself be a recognized personal pronoun, "I"/"you"/"he"/"she"/
  "it"/"we"/"they"/...; `nominative`/`absolutive` are never suppletive, by this grammar's own design) --
  reused cell vocabulary rather than a new generic one, since cell-naming is genuinely inconsistent across
  word classes in this grammar (e.g. "number" means something different for a noun than for verb
  agreement). A cell not matching its own word's part of speech is rejected (a hard CLI error for
  `--example`, a lenient silent drop for bulk/web input), not guessed. Still unseedable: aspect/mood
  suppletion, and anything beyond these specific cells -- no mechanism exists for those, hardcoded or
  user-given.
- **A seeded pronoun-case or extra-tense cell the generated language doesn't end up having is kept in the
  lexicon but never used.** Unlike a cell/POS mismatch (caught immediately at parse time), whether a
  language actually rolls a given case or tense system can't be known until generation completes --
  `seed_examples.unused_suppletive_form_warnings` surfaces it (never silently drops it), the same stance
  `phonotactic_mismatch_warnings` already takes.
- **Seeding one pronoun's case form can make a *different* pronoun's same case suppletive too, unseeded.**
  Suppletion is gated by *agreement person label* ("I"/"you"/"he"/"we"), not by literal gloss -- "she"/
  "it"/"they" all share person label "he" with literal "he" itself. Seeding "she"'s own accusative form
  makes person "he" suppletive for accusative, so if the language also has a separate "he" pronoun
  (`third_person_gender`), its own accusative falls through to ordinary coining (a fresh, unrelated
  irregular word), not the regular case suffix and not a crash.
- **A seeded `non_past`/`present`/`future` verb form has no hardcoded-English-irregular fallback and no
  agreement-aware reading.** `suppletive_reading` reads it as the bare gloss (`non_past`/`present`) or
  `"will {gloss}"` (`future`) -- crude, but there's no real English-irregular concept for a tense label to
  begin with, so this mirrors the existing `"more {base}"` degree fallback's own honesty level.
- **Giving only one of comparative/superlative still makes the *other* cell suppletive too.** `grammar.
  suppletive_degrees` doesn't distinguish which of the two cells a lemma has (the pre-existing hardcoded
  mechanism always supplies both together, e.g. "good"->"better"/"best"), so the cell the user didn't give
  a form for still falls through to ordinary coining -- a freshly invented, unrelated irregular word, not
  the regularly affixed comparative/superlative.
- **A seeded suppletive form's own English decode reading can be crude.** `suppletive_reading`'s
  comparative/superlative fallback for a gloss outside the hardcoded English-irregular dict produces
  `"more {gloss}"`/`"most {gloss}"` rather than a properly inflected English word (e.g. "more big" instead
  of "bigger") -- this fallback path existed before this feature but was previously unreachable (only
  "good"/"bad" ever reached `suppletive_degrees`), so it's now exercised for the first time.
- **A rendered suppletive form can still carry regular, non-cell marking.** The user's own given spelling
  is used verbatim as the *lexicon entry*, but the *rendered sentence word* can still take other, unrelated
  regular marking on top (e.g. subject agreement on a suppletive past-tense verb) -- the same behavior the
  pre-existing hardcoded mechanism already has; "appears verbatim" is a guarantee about the stored entry
  and the specific cell asked for, not about every possible rendered surface form.

## Tones

- **Sandhi is not reflected in the romanized output.** Declined: the
  English decoder matches citation-form spellings exactly, so respelling
  would break round-tripping, and Pinyin convention itself keeps citation
  tones. Sandhi is applied in pronunciation and TTS only.
- **Sandhi chains are simple citation-tone pairings**, not prosodic-phrase
  aware. Mandarin's sandhi before a neutral-tone syllable is not modeled.
- **Mandarin particles 的/了/吗 are not generated**: isolating languages have
  no analytic case/tense/aspect particles here (the only free particle is
  the yes/no question one, and it is a single invented syllable, not 吗
  specifically).
- **Other tone systems were surveyed and left without sandhi**, each for a
  stated reason: Thai (syllable-internal tone assignment), Vietnamese and
  Tibetan (no productive sandhi), Cantonese (unconditioned "changed tone"),
  Yoruba (downstep needs a register the 3-level system lacks).
- **Nguni High-tone shift is a simplification**: the rightmost High moves to
  the antepenult, without the penult conditioning or the verb tense/aspect
  interactions of the real system. Meeussen's Rule is modeled.
- **Tone evolution simplifications**: tone splits only cover `HIGH`→`LOW` and
  `RISING`→`DIPPING`; sandhi lexicalization ignores the actual neighbouring
  word and only applies to rules that rewrite the earlier syllable.
  Tonogenesis is only modeled through coda-`ʔ` loss.

## Pronunciation (TTS)

- **The per-engine phoneme coverage rating is an approximation, not a measured fact, especially for
  SAPI.** `speech.phoneme_coverage.symbol_fidelity` rates eSpeak directly from `ipa_to_kirshenbaum.
  convert_symbol`'s own fallback path (a real signal: whether a clean 1:1 mapping exists, or one was
  reached only by dropping a real distinction). SAPI has no equivalent conversion step to introspect
  (it passes IPA straight through to an opaque real OS voice), so its rating rests on a small curated
  table of plain English phonemes (`SAPI_EXACT_SYMBOLS`, ~39 symbols) plus a feature-flag heuristic
  (ejective/breathy/pharyngealized/pharyngeal/click -> "poor", everything else outside the curated
  table -> "approximate") -- never verified by ear against a real installed voice.
- **Fidelity is about the IPA-to-engine-input mapping, not the acoustic output -- eSpeak's own
  `en-us` voice is now verified by real WAV-amplitude measurement, not just by mnemonic plausibility,
  but only for eSpeak.** Prompted by a real report (clicking a sound's own play button in the web
  UI's "Sound inventory" produced no audible sound for a large number of symbols): every symbol in
  this project's ~255-symbol global phoneme pool was actually synthesized through eSpeak-ng 1.52.0's
  `en-us` voice and its WAV output inspected for nonzero amplitude, not just checked for a successful
  `synthesize()` call (a silent WAV is still a valid, non-empty file -- `synthesize()`'s own
  True/False contract can't see the difference). 37 symbols -- mostly retroflex/uvular/implosive
  consonants, epiglottal/pharyngeal fricatives, a bare click letter with no preceding base consonant,
  and several vowels (æ/ɑ/ɐ/ɨ/y/ø/œ/ɯ/ɤ and their long forms) -- turned out to synthesize as pure
  silence under this specific engine version and voice, even though their Kirshenbaum mnemonic is a
  real, documented 1:1 mapping. Fixed in `speech.ipa_to_kirshenbaum._BASE_BY_IPA`: each now routes to
  a different, audible fallback instead (see `_ESPEAK_SILENT_UNDER_EN_US`'s own docstring for the
  full list and the fallback chosen for each), with fidelity correctly downgraded to "approximate".
  This was a real, narrow empirical finding about *this* eSpeak-ng version/voice combination, not a
  general claim about Kirshenbaum -- a different espeak-ng version, or a non-English voice, could
  behave differently, and this hasn't been re-verified after an eSpeak-ng upgrade. SAPI and Piper's
  own acoustic output remain unverified by ear (still tracked in "Untested by ear" in
  `docs/DEFERRED.md`) -- only eSpeak had a cheap, scriptable way to inspect raw PCM samples directly.
- **A tonal word's segmental fidelity rating doesn't reflect eSpeak's own tone-triggered voice switch.**
  `speech.phoneme_coverage.word_fidelity` rates each symbol's own Kirshenbaum mapping the same way
  whether or not the word ends up tonal -- but a tonal word is actually voiced entirely by eSpeak's
  Mandarin (`cmn`) voice (see `docs/DEFERRED.md`'s "eSpeak tonal voice is Mandarin-only" item), whose
  own phoneme inventory may approximate that word's real consonants/vowels differently than the rating
  assumes. Only tone *coverage* is rated for this (and rated as fully covered, correctly) -- the
  segmental side of the same voice switch isn't folded in. Investigated (see the DEFERRED.md item above)
  and confirmed there's no available fix via eSpeak-ng's own SSML prosody mechanism, so this stays a
  standing, known gap rather than a pending one.
- **Per-word engine selection never mixes engines within one word.** A word is voiced entirely by
  whichever single engine wins for it; there's no attempt to splice different engines' audio together
  for an individual word's own mixed-fidelity sounds (matching pitch/timbre/volume at a mid-word seam
  would be its own separate, harder problem).
- **`"auto"` only ever considers the three engines that exist today (eSpeak, SAPI, Piper).** No
  ranking/coverage data exists yet for a future engine (a paid cloud engine) -- adding one needs its own
  coverage curation, not just adding its name to a candidate list.
- **Piper ships exactly one voice (`en_US-lessac-medium`), with no selection mechanism.** No accent/
  language/speaker choice -- every language this project generates is voiced by the same single English
  voice, approximated through `speech/ipa_to_piper.py`'s own phoneme-ID mapping regardless of how
  phonologically distant the generated language actually is from English.
- **Piper's phoneme-mapping quality has never been verified by ear**, the same "Untested by ear" caveat
  `docs/DEFERRED.md` already carries for eSpeak/SAPI -- the mapping is principled (derived from the real
  voice's own vocabulary, not guessed) but whether an approximated symbol (ejective/breathy/voiceless
  dropped, or a sound decomposed into separate base letters that would normally co-articulate) actually
  sounds reasonable has not been checked by listening.
- **Piper cannot voice tones at all**, not even approximately -- no pitch/prosody mechanism was found in
  its own API (see `docs/DEFERRED.md`'s own eSpeak-Mandarin-voice investigation for the closest this
  project came to a per-engine pitch-control mechanism, and why it didn't pan out for eSpeak either).
  Tone marks are silently dropped before synthesis, the same honest "spoken, just toneless" treatment
  SAPI already has.
- **`piper-tts` is a GPL-3.0-licensed direct Python import**, unlike eSpeak-ng/SAPI, which this project
  only ever shells out to as a subprocess. It lives in its own optional, not-installed-by-default `uv`
  dependency-group and is never bundled or distributed by this project, but it's a materially tighter
  coupling than the other two engines' own arm's-length shape.
- **The audio cache never expires and is never invalidated.** `speech.tts_cache.CachingTTSClient` stores
  one `.wav` file per `(engine identity, IPA text)` combination under `CACHE_DIR / "tts_cache"` forever
  -- there's no size cap, no eviction, and no way to force a re-synthesis short of deleting the
  directory by hand (e.g. after fixing a real bug in an engine's own synthesis path, a stale cached
  file would silently keep serving the old, buggy audio for already-pronounced words).
- **Pre-generation has no partial-failure detail.** `PregenerateSummary` reports only aggregate
  synthesized/failed counts, not which specific words failed or why -- a real failure (e.g. a symbol
  neither engine can render at all) is indistinguishable from "engine unavailable" in the summary alone.
- **A single, standalone CLI `pronounce --tts sapi`/`auto` call still pays SAPI's own one-time ~3.7s
  startup cost, every time.** `speech.sapi_worker.SapiWorker` fixes this everywhere a process can
  amortize that cost across *multiple* words -- pre-generation, a multi-word sentence, and (via the
  web server's own long-lived singleton, `webui/app.py`'s `_get_sapi_worker`) every `/api/pronounce`
  request after the very first one on that server. A CLI `pronounce` invocation is always exactly one
  word, and each CLI invocation is a fresh OS process that exits right after -- there's no second word
  for a worker to amortize against, and no process survives between separate CLI calls. Fixing this
  would need a persistent cross-invocation background daemon, a materially bigger, separate feature,
  not attempted here.
- **The persistent SAPI worker adds real protocol-level surface the one-shot path didn't have.** A
  line-based JSON request/response protocol over the worker process's own stdin/stdout (with a 15s
  timeout and one restart-on-failure retry) is new machinery `speech/tts.py`'s original design
  specifically avoided by staying one-shot. Confirmed byte-identical output to the original one-shot
  path for the same input, and confirmed UTF-8 round-trips correctly for exotic IPA -- but this is a
  more complex mechanism than a single `subprocess.run` call, with its own failure modes (a wedged pipe,
  a worker that dies mid-batch) the retry-once logic is designed to recover from, not guaranteed to
  survive every possible failure shape.
- **An isolated single-sound clip from the pronunciation guide runs a fixed ~1s under SAPI, regardless
  of the sound's real length.** `SapiTTSClient`'s SSML template always speaks the literal placeholder
  text `"word"`, with only the `ph=` attribute overridden to the real phoneme -- confirmed (byte
  comparison) that different symbols really do produce different audio content, but the engine's own
  timing/envelope tracks the placeholder text's natural length, not the actual (short) sound. eSpeak's
  own isolated-sound clips are shorter and cleaner, with no such mismatch. Not fixed with a dedicated
  second SSML template for this one case -- `speech.articulation`/the pronunciation guide reuses
  `engine_selection`/`"auto"` unchanged, same engine choice a normal word gets.
- **The pronunciation guide has no entries for the Reference tab's real-language lexicons.**
  `generation/reference_languages/real_lexicon.py`'s entries store only `gloss`/`spelling`/`ipa` strings,
  with no backing `PhonemeInventory`/`Place`/`Manner` data to describe from -- tier 1/2 of
  `speech.articulation` only ever operate on a generated `Language`'s own inventory.
- **The pronunciation guide gives no real-word anchors ("like the p in 'spin'").** Deliberately out of
  scope: there's no good English equivalent for many sounds (clicks, ejectives, pharyngeals), and
  anchoring a generated language's own sound guide in English examples would drift its voice away from
  the language it's describing.

## Grammar and translation

- **Translation is LLM-planned.** A sentence is turned
  into a plan (`SentencePlan`, order/case/tense/article/copula/negation/
  conjunction) by the LLM, then rendered deterministically. There is no
  real parser, and no agreement beyond
  what the plan states. Subordinate clauses (complement, relative, adverbial)
  nest to a depth of 3, deeper ones are flattened; the linking word is placed
  after the clause in verb-final (SOV/OSV) languages and before it otherwise,
  and subordinate verbs get no special form. Yes/no questions use one free particle, imperatives
  one suffix, plural one suffix (isolating languages get it as an attached
  clitic); there is no dual, gender or noun class, and vocatives are
  ordinary sentence-initial nouns. There is no idiom generation/matching (`Lexicon.idioms` exists
  but is unused).
- **A multi-word proper name only splits for the "generic descriptor + specific name" pattern**
  ("Lake Baikal", "Mount Everest" -- the descriptor becomes an ordinary word, the rest becomes the
  name). A true multi-word name with no generic part ("New York", "Los Angeles") still has no
  handling anywhere: it passes through as one literal unit under the "keep" foreign-name policy, or
  gets silently fused into one native-looking word under "adapt" (the embedded space is dropped by
  the IPA tokenizer with no trace of the original word boundary).
- **A word recovered by falling back from a misclassified "name" slot to an existing ordinary
  lexicon entry never gets case-marked under the "keep" foreign-name policy**, even if the
  sentence's own grammar would otherwise mark it -- the word's spelling is always correct either
  way, only its case/agreement marking is skipped in this one fallback path.
- **A very high, explicit `source_language_strictness` can still meaningfully suppress even a
  strong, explicit opposing trait signal** (e.g. tonal_friendliness) during generation --
  deliberate: strictness is itself a real, competing signal when the prompt asks to closely
  resemble named reference languages, not something the trait-vs-profile blend fully overrides.
- **The hover/click gloss data on a translation result is static per-entry, not the live marking
  actually applied this occurrence.** `TranslationResult.tokens` surfaces each rendered word's English
  gloss, part of speech, real-word origin, notes, and whether it was coined this call -- all already
  resolved on its `LexicalEntry` -- but not which case/tense/mood/degree was actually applied to produce
  that specific surface form. No single uniform "marking just applied" string exists anywhere in
  `_render_plan` to surface; it's scattered across many kind-specific branches' own local variables.
  Separately, this data exists only for `translate_to_conlang` (`tokens` is always `()` for
  `translate_to_english`) -- that direction's own fluency-LLM rewrite can reorder, merge, or split words
  arbitrarily, so there is no clean word-for-word alignment to the final English output to expose.
- **Sentence-final punctuation is mood-derived only -- no independent
  exclamation signal, no comma, no quotation mark.** `terminal_mark`
  reads only `SentencePlan.mood`, so a plain exclamatory statement ("I
  love it!") still renders and decodes as an ordinary declarative -- `"!"`
  is produced, and recognized, only for `mood == "imperative"`, exactly
  matching the fake planner's own existing "!" detection (which already
  requires a command-shaped sentence, not just a trailing "!"). Adding a
  genuinely independent exclamatory flag was scoped out: it would need
  threading through every one of the fake client's ~14 plan-dict
  construction sites that copy a nested plan's own `mood` forward, for a
  gain this project's own English-decode fallback doesn't otherwise need.
  Commas and quotation marks aren't modeled at all -- no clause/list-
  boundary rules exist for the former, and direct quotation (as opposed
  to the already-modeled indirect/reported speech) isn't a construction
  this project's planner produces for the latter.
- **Decoding a multi-sentence conlang string reports one whole-input
  question/imperative signal, not one per sentence.** `translate_to_
  english` was deliberately not restructured to re-split its input and
  loop the per-token decode machinery per sentence (a materially bigger
  change than fixing punctuation itself needed) -- a `?`/`!` anywhere in
  a multi-sentence input marks the *whole* decoded output as a question/
  command, the same granularity the particle-based detection it extends
  already had. A `punctuation_style: "none"` language's own rendered
  text has no mark to re-split on at all, so this limitation is total for
  such a language's multi-sentence output.
- **Decode's fallback English text is never capitalized.** It gets a
  terminal mark now, but the first letter stays lowercase -- capitalizing
  it was tried and dropped: this project's own fallback text has always
  been lowercase, so dozens of existing substring checks (`"word" in
  english_text`, no `.lower()` of their own) assumed it, and capitalizing
  broke far more of them than the mark itself did. A real fluency LLM
  call already capitalizes naturally (it's asked to "write a natural
  English sentence"); only the deterministic fake-client fallback stays
  lowercase.
- **Aspect and verbal mood are single suffixes** in a fixed order (aspect, tense,
  mood, agreement), chosen from illustrative label sets (two-way or four-way
  aspect; irrealis or subjunctive/conditional/potential). Auxiliaries ("have",
  "would", "is ...-ing") are separate words only for the labels a language
  rolls as periphrastic (each an `aux-<label>` particle before or after the verb; a further
  rolled trait lets it agree with the subject like a real auxiliary "have"/"has", otherwise it
  stays invariant). Evidentials (reported/inferred/witnessed) are a further optional verb
  suffix set by the planner -- there is no obligatory evidential system, and no evidential-tense
  interaction. Negation is a word, a verb suffix (on a finite or non-finite verb
  alike) or both (negative concord), and a language may have a prohibitive for negated commands;
  a further rolled trait gives "there is no X" (and "A has no B") one dedicated
  negative-existential word instead of the ordinary negated predicate, otherwise it falls back to
  the plain negation particle. Suffixes are checked pairwise (a concatenation, e.g. tense+agreement,
  against every other single suffix, not just individually) but this is a bounded pass, not a
  guarantee -- a small phoneme inventory can still leave a genuine collision, and decoding then
  prefers the reading with the fewest labels. Evolving a language can now, the longer the time
  depth, grammaticalize a periphrastic auxiliary into a bound suffix (only once that auxiliary has
  actually been coined by an earlier translation) and grow a suppletive-past list -- from the same
  small, fixed candidate list ordinary generation already draws from, not a novel, arbitrary-verb
  erosion mechanic.
- **Noun classes are illustrative**: one of five fixed systems, derived from
  the English gloss (natural gender/animacy first, otherwise a hash, a semantic
  field from a curated gloss list covering most core nouns, or the noun's final
  sound), never stored on the lexicon entry. A gloss outside that list falls
  back to the arbitrary hash assignment. The noun itself carries its class (a
  prefix or suffix) in about a third of class languages, otherwise it shows
  only through agreement -- including a classifier "repeater" noun, which
  carries the same class marker as the head noun it repeats.
  Articles, adjectives, demonstratives, possessive words and sometimes numerals
  agree in class, and a rolled subset also in number and case; verbs agree with
  subject and optionally object, including a plain subject-plus-intransitive-verb
  sentence. Agreement is worked out from word position, so
  the planner need not name the noun. A very small inventory can repeat a suffix across labels.
- **Voice and noun-phrase follow-ups are illustrative**: the middle, applicative and impersonal
  voices are one suffix each. An impersonal verb has no subject at all (dropped even from an
  already-built plan, not just left unagreed with); an applicative verb's promoted beneficiary
  triggers the verb's own object agreement, in a language that has it, but still keeps whatever
  case the plan gives it -- no further applicative-aware case reassignment. The passive agent is
  "by" or an instrumental case, and the passive
  agrees with its patient or not. Trial, collective, locative and instrumental are extra rolled
  labels (the cases only in a language that already has cases). An adposition is moved to the
  language's side and either kept (governing a case from a small English table) or replaced by
  its case; the case is read back as "in" or "with" only. Irregular plurals and the
  good/bad comparatives come from small fixed lists, and inalienable possession covers body
  parts and kin from a short word list.
- **Adjective order, pronoun suppletion and articles are illustrative**: stacked adjectives are
  ordered by five word-list classes (quality, size, age, colour, other) in a rolled order, mirrored after the
  noun, optionally joined by "and"; a "split" language puts some classes before and the rest after
  the noun. A suppletive pronoun person can be suppletive in only some of its cases. A language may have
  a third, specific article ("a certain"; invariant, it does not agree) and/or a definite article
  built by reducing "that" (non-tonal languages only).
- **More noun-phrase constructions are illustrative**: irregular pasts (`go-past`) come from a list
  of about a dozen verbs and replace the tense marking; possessive words may exist for only some
  persons; a classifier can also follow an adjective or stand in for a missing noun
  (`classifier_for`); "of" is dropped between a measure noun and a mass noun; ablative, allative and
  comitative cases join languages whose adposition strategy uses cases; an attributive demonstrative may
  be a reduced clitic (`this-article`) and may be doubled with the definite article; the specific
  article agrees like the other articles.
- **Degrees are illustrative**: comparative, superlative, equative ("as big as"), excessive ("too big"),
  elative ("very big"), the negative degree ("less big [than Y]", "least big") and sufficiency ("big
  enough", the one degree word that follows the adjective rather than precedes it) are each a suffix or
  an adverb word, rolled per language (the negative degree shares its positive counterpart's own
  marking choice rather than rolling its own). The standard of a comparison is "than", a case (ablative,
  locative, dative or genitive), or the verb "exceed"; an equative's own standard case is rolled
  independently of the comparative's, falling back to it when not otherwise set. Adverbs take a degree
  suffix only in some languages; "more" of a noun is just the word "more"; there is no "not as big as"
  beyond plain negation, no "so big that..." result clause, and no comparison of quantities beyond the
  word "more" ("three times as big" is left to the planner).
- **Paradigms are illustrative**: a language may have up to three extra declensions, two extra conjugations and two
  adjective classes, each changing some of the case/number/possession, tense/agreement/aspect/mood/voice or degree/class
  suffixes (the rest are shared, sometimes by a patterned syncretism such as accusative = nominative), and a few irregular
  lexemes with cells of their own. A class may also change the stem in one trigger cell: umlaut (a back vowel fronts),
  ablaut (a vowel shifts, as in strong verbs) or consonant gradation (a final voiceless consonant voices), each a rule over
  the language's own inventory. A noun's class follows its gender where the language has gender, otherwise a hash of its
  gloss; verbs and adjectives follow a hash.
- **Affix positions are illustrative**: about a third of languages put some inflectional fields in another position
  -- a prefix (an open syllable), a circumfix (a prefix around the usual suffix) or an infix (after the stem's first
  consonant or before its last vowel) -- chosen per field (noun case, number, possession; verb tense, agreement, aspect,
  mood, voice, object agreement, verb number) by morphological type; the rest are suffixing. Exponents are drawn fresh but keep
  the paradigm's shape (labels that shared a suffix share the new exponent). Infixing can produce odd clusters, and
  no affix triggers sandhi.
- **Morphophonology is illustrative**: some languages have vowel harmony (an affix's vowels take the class of the stem's
  last vowel, or its first for a prefix, over vowel pairs the inventory has, by backness, height or rounding), a hiatus
  rule where a vowel meets a vowel across an affix boundary (drop the stem's or prefix's vowel, or insert a glide), and
  lenition of the stem's initial consonant in one or two cells (a voiceless stop voices, a voiced stop becomes the
  fricative of its place). These are simple, exceptionless rules; they do not apply to compounds or citation suffixes.
- **Derivation and compounding are illustrative**: a language may have up to five derivational affixes (agent "-er",
  abstract "-ness", negative "un-", diminutive "-let", adjectival "-y"; agglutinative languages most often) and may
  compound nouns (modifier first or head first, sometimes with a linking vowel). An English word such as "teacher",
  "happiness", "unhappy" or "moonlight" is built from words the language already has when a suffix
  heuristic finds a base in its lexicon, and coined as usual otherwise. The result is stored as an ordinary word.
- **Reduplication and vowel patterns are illustrative**: a language may reduplicate the stem (in full, its first CV or syllable, or its
  final syllable) to mark the plural, an aspect or an intensive degree, in addition to the cell's affix. A root-and-pattern language
  also marks each verb tense and aspect, the plural and the comparative with its own vowel melody on the root, and derives
  agent, abstract and adjectival words from a base's root and a template. Roots are triliteral; after sound change a word
  whose root consonants have shifted falls back to its citation stem.
- **Noun-phrase features are illustrative**: the dual is one extra suffix; the
  possessive particle, possessed-noun suffix and genitive are the only
  possession strategies (no alienable/inalienable split, no agreement with the
  possessed noun); the indefinite article "a" and demonstratives are ordinary
  lexicon words coined on first use; numerals stand directly before their noun
  and there are no classifiers; adposition order is only told to the planner.
  In the fake planner a possessor name ("Bruno's") is not marked possessive.
- **Voice is a verb suffix plus planner-driven argument reassignment**: the
  agent of a passive is a "by" phrase, never an agent case; only passive,
  antipassive (ergative languages) and causative exist, one suffix each.
  Nothing checks that the planner reassigned the arguments correctly.
- **Existentials and possession clauses are planner-driven**: two strategies
  each (copula or "exist"; "have" or a dative-possessor construction). The
  renderer does not check that the planner really followed the strategy, and
  the English direction is told the strategy in the fluency prompt rather than
  parsing it.
- **Degree marking is one suffix or word per degree**, and the standard of
  comparison uses one of three strategies ("than" word, oblique case, "exceed"
  verb). Nothing checks the planner used the language's strategy; equatives and
  degree of adverbs/nouns are not modeled.
- **Classifiers and pronouns are illustrative**: six fixed classifier categories
  from small gloss lists, always directly after the numeral or demonstrative;
  pronoun number and politeness never reach the verb (agreement stays
  I/you/he/we, so `they` agrees like `he`); person suffixes can still collide
  (that is why pro-drop is switched off in such a language); the polite,
  inclusive and plural readings depend on the planner. Nothing checks that
  the planner used the language's own pronoun glosses.
- **Pronoun extras are illustrative**: a reflexive/reciprocal is a word, a voice
  suffix or an ordinary pronoun (no long-distance or emphatic reflexives);
  possessive pronouns are one word or suffix per person, not a full case
  paradigm; verb number and politeness are single suffixes triggered by the
  planner's `subject_number`/`polite` fields; object pro-drop only works with
  person object agreement. Classifier categories come from small gloss lists.
- **Suppletion is per person and only for pronouns**: a suppletive person has
  one word per marked case (all cases the language marks, except the
  nominative/absolutive), chosen by a coin flip per person, with no
  regularity (no shared stems); it only applies in a language that has that
  case. A possessive classifier is one word per category in the same category
  inventory as numeral classifiers.
- **Classifier assignment is a stand-in**: a lexical pool assigns each noun a
  classifier by a stable hash (no semantic pattern), a repeater is a hash-picked
  share of nouns, and which quantifiers take a classifier is a coin flip per
  quantifier. Nothing checks that the planner marks quantifiers with
  `"pos":"quantifier"`; an unmarked one is read as an ordinary word.
- **Subordination is planner-shaped and enforced only at the edges**: the
  renderer applies the relative strategy, clause position, linker placement and
  the non-finite suffix, but it cannot check that the planner built the clause
  correctly (a gap language still needs the planner to leave the relativized
  noun out; a resumptive one to keep it). Only subject-position relatives are
  modeled; subordinate verbs get no tense sequencing beyond the forced mood.
- **The follow-up subordination features are again mostly planner-driven**:
  `rel_function`, an infinitive's controller and a nominal clause's case come
  from the planner, and a resumptive pronoun has to be written by it (the
  renderer only switches the linking word to `rel`). Complementizer classes are
  six fixed lists of English verbs; conditional sequencing is one fixed "if"
  tense and one main-clause mood.
- **The second follow-up round is illustrative in the same way**: a prepositional
  relative clause ("the house in which I live") is pied-piped or stranded purely by
  the language's own relativization strategy, with no resumptive fallback; stacked
  relatives and coordination chains are each right-branching plan nesting, with no
  depth limit in the renderer but a narrow fake-planner detector (two stacked
  relatives, three-conjunct chains); a raising verb ("seem") renders exactly like a
  control verb; a passivized-control matrix ("he is believed to...") is restricted
  to a pronoun subject; reported-speech backshift is a rendering default the
  planner's own tense still overrides, so it only shows through a directly built
  plan, not through the fake planner's free text; gapping and right-node raising are
  each represented by simply omitting a slot from the plan, detected in the fake
  planner only from the written comma convention ("I eat rice, and she, beans.").
- **Topicalization is subject-coreferent and the topic noun phrase is bare**: "as for the cat, it
  sleeps" fronts the topic and marks it with a dedicated particle in the languages that rolled one
  (otherwise unmarked, like Mandarin); the main clause's own resumptive subject is dropped. No
  object/oblique-coreferent topics ("as for the cat, I saw it"), no adjectives/numerals/possessors on
  the topic noun itself, no focus/cleft constructions ("it is X that..."), no cross-sentence topic
  continuity -- each sentence is still planned and translated independently. Without a particle,
  decode has no signal left to recover "this was a topic" from -- it reads back as an ordinary fronted
  subject.
- **Addressee and referent honorifics deliberately share one surface affix**: "the professor sleeps"
  (a subject-referent honorific) marks the verb with the *same* "polite" suffix as "you (polite)
  sleep" (addressee politeness) -- a simplification, not a claim that real languages always conflate
  the two (Japanese, for instance, keeps them morphologically distinct). The fake planner's referent
  trigger is a closed title list (professor, doctor, teacher, elder, king, queen, president, master),
  not actually inferred social status, and a bare proper name never triggers it. No distinct honorific
  vocabulary (a different word entirely for a polite register) and no object/addressee-humbling
  marking.
- **The quotative particle is additive, speech-class-gated by a fixed lemma list**: it marks a
  complement clause under "say"/"tell"/"claim"/"report"/... alongside (never instead of) whatever
  "that"/complementizer-by-verb marking the language already has -- not real semantic classification
  of the governing verb, just the same closed `_SPEECH` lemma set the complementizer system already
  uses. Only indirect speech is modeled (the embedded clause's own pronouns/tense follow the ordinary
  planner rules); there is no direct-quotation construction, and the quotative particle has no
  modeled interaction with the (separate) evidentiality system's own "reported" label.
- **Trait wiring is still simple linear reweighting of existing flat rolls, not a deeper typological
  model**: `evidentiality_culture` and `spatial_reference` each raise an existing roll's rate by a
  fixed formula, nothing more. Half of `docs/DEFERRED.md`'s six named traits
  (`ritual_register`/`taboo_register`/`terrain_communication_distance`) remain completely unconsumed
  -- no register, euphemism, or long-range-communication mechanism exists yet for any of them to bias.
- **Deontic modality covers obligation only**: the new `"obligative"` mood (glossed "must") has no
  separate `permissive` label for permission (English already loosely covers it via `potential`'s
  "can"/"may" gloss) and no "should" vs "must" strength distinction -- both share one label.
- **The dedicated negative-verb strategy (`negation_strategy == "negative_verb"`) is scoped to finite
  verbs with a single, tense-invariant connegative stem**: a non-finite (infinitive/nominalized)
  clause's own negation still falls back to an ordinary particle even under this strategy, the same as
  `"particle"` strategy; real Finnish also varies its connegative by tense (a past-participle-based
  negative form), not modeled here; the negative-verb word never grammaticalizes into a bound suffix
  over evolution, unlike a periphrastic auxiliary (`sound_change._grammaticalize_and_fuse` would be the
  natural place to extend this later). Rolling it is an *override* on top of the existing particle/
  affix/both roll (15% chance, illustrative, not rigorously calibrated), not a fourth weighted option in
  that same roll -- chosen specifically to avoid reshuffling every existing seed's own particle/affix/
  both choice.
- **Sentence-context spelling** (agreement-driven capitalization, mute
  letters, capitalization of specific words) is out of scope.
- **Punctuation is dropped in translation** (see DEFERRED for the plan). Text is split into sentences on `.!?`, so an abbreviation like "Dr." splits wrongly.
- **No cost/latency guarantees for the LLM**: results depend on the model.

## Language evolution

- **Only sound change plus tone-system change and lexical replacement.** No
  grammar evolution (case loss, grammaticalization), semantic shift,
  borrowing or family-tree/dialect branching; history is a flat list.
- **Sound-change rules are generic**, not a language's own likely
  developments.
- **Strictness damps evolution's lineage-foreign sound change; it doesn't prevent it.** The
  sound-change rules themselves (ejective drift, lenition, etc.) are still generic and still fire at
  the same rate regardless of source language -- only each candidate change's *acceptance* into the
  final inventory is lineage-aware (`_evolve_phonology_membership`, gated on `strictness > 0.0`),
  floored at a 10% minimum so a fully-foreign gain stays possible even at strictness 1.0 (never a hard
  wall). The per-symbol acceptance roll isn't weighted by each matched source language's own relative
  influence the way fresh generation's own bias is (unlike `source_language_weights` elsewhere) --
  membership in *any* matched lineage profile is enough. The added phoneme-loss ("merger") mechanism is
  a flat, generic rate, not modeled per real merger pathway. A word refit after a lineage-rejected or
  merged-away phoneme (`phoneme_fit.fit_ipa`) loses its own stress mark, word-accent mark and tone
  marks, since that shared, segment-only machinery doesn't model any of the three -- a rare path (only
  a word that actually used a rejected symbol is touched), but a real information loss when it fires.
- **The six sound-change rules' own rates are now language-specific, but only partially.** Real-lineage
  curation (`historical_*_affinity` on `ReferenceLanguageProfile`) covers 14 of 51 profiles so far --
  the rest default to neutral (today's purely generic behavior). The per-profile bias is an unweighted
  mean across multiple matched lineages, not weighted by `source_language_weights` the way fresh
  generation's own bias is. Structural self-derived tendencies (`_derive_structural_bias`) are a small,
  illustrative set of signals (cluster richness, voicing-readiness, an existing palatal output, vowel
  count, an existing ejective) -- not every plausible structural predictor, and each is capped well
  below the curated-lineage magnitudes since it's a weaker, inferred signal rather than a documented
  real fact. The evolution-period trait wiring (`orality_literacy`/`tonal_friendliness`/
  `terrain_communication_distance`/`aesthetic_harshness`) reuses today's fixed, already-extracted trait
  set rather than extracting new free-text evolution-period concepts (e.g. a dedicated "contact donor
  language's own character") -- the prompt classifier itself is unchanged. The rules' own *mechanics*
  are still generic sound laws either way: only each rule's *rate* (whether it fires faster or slower)
  is now lineage/structure/trait-aware, not which sounds specifically change into which.
- **A word's own real-world origin (`LexicalEntry.real_word`) is only tracked for words sourced via
  `generation/real_words.py`** (curated or LLM-filled real source-language vocabulary) -- a word seeded
  through the generic `--example gloss=form` CLI/API flag carries no such marker, even if the user
  happened to type in a real word, since that flag makes no claim either way about realness. The field
  doesn't track the exact-vs-deviated distinction evolution's own `notes` tag used to carry either (both
  kinds just get the same literal real-source form/ipa) -- only `notes` still distinguishes "real word"
  from "real-based word," and only until the first evolution step overwrites it.
- **Reading drift can now split by front/back vowel context, but only that one context.** A drifting
  *consonant* can produce a conditioned split (old grapheme keeps its own meaning, plus a new one
  specifically before a front vowel, the real Latin c/s shape) via the existing `following=
  ("front_vowel",)` class tag -- but no other conditioning environment (a specific neighboring
  consonant, syllable position, word-finality) is ever considered for a drift, and a vowel's own drift
  is always flat (a vowel can't condition on its own frontness). An *existing* word whose own sound
  didn't move keeps its own old spelling through either kind of drift (`notes: "orthography:
  pre-drift"`) -- only a newly-coined/replaced word, or one whose sound genuinely changed this run,
  follows the (possibly conditioned) new convention; this still isn't a general "every word remembers
  its own historical spelling" mechanism, just the one path (reading drift specifically) where an
  unaffected existing word's spelling is deliberately protected -- an ordinary *reform* still
  legitimately re-spells every existing word using the affected symbol (matching how real deliberate
  reforms actually work). Two different symbols' own freshly-generated replacement graphemes can
  coincidentally collide (pick the same letter) -- an existing risk `_rules_for_symbol` already has for
  ordinary reform, not newly introduced here.
- **Orthography drift's diacritic-stripping mechanism assumes every combining mark it finds sits on a
  genuine Latin base letter** (`_apply_orthography_drift`, NFD-decompose + randomly drop each combining
  mark -- the real "café" -> "cafe" mechanism). This is now true by construction for every entry in
  `_DIACRITIC_TABLE` (fixed after a user report -- see the nasalized/long-vowel entries, which used to be
  raw-IPA identity rules whose own "diacritic" was really a phonemic nasalization/length mark, not a
  spelling diacritic at all, so drift could strip it down to a bare non-Latin IPA character), but it is not
  a generically enforced invariant: a future addition to that table, or to the digraph/monoletter tables,
  that again uses a raw IPA string with a combining mark as its own "latin" value would reopen the same
  failure mode, and nothing currently checks for it automatically.
- **Palatalization's own two real outcomes (affricate vs. sibilant) are a flat, un-curated 0.65/0.35
  weight**, not biased by which real lineage is matched (a Romance-lineage language is no more likely
  to reach the sibilant stage than any other) -- a natural, deferred extension of the same
  `historical_*_affinity` shape the "rules are generic" pass already established for the other six
  rules. The intermediate `ts`/`dz` affricate-to-sibilant stage real Romance went through isn't modeled
  at all, only the two endpoints.

## Classifier

- **Atmospheric prompts can make the classifier volunteer a source
  language** (e.g. "guttural desert language" → Arabic, strictness 0.15).
  Known, harmless quirk.

## LLM usage and cost

- **The per-model, per-task price shown in the CLI/web model picker is a fixed estimate, not measured
  per call.** `llm/pricing.py`'s `TYPICAL_TOKENS` hardcodes one (input, output) token-count guess per
  task (classifier/word_selection/translation); real per-purpose cost-ledger data exists (`CostTracker`
  already records it) but has thin-to-zero local coverage for any paid model, since almost all testing
  runs the free `fake-llm` backend. Word-selection cost especially varies with vocabulary/candidate-list
  size -- one flat number can't capture that. Treat the shown price as a ballpark, not a quote.
- **The web UI's Log tab shows only the most recent entries, not the full ledger.** `CostTracker.
  list_entries()` returns at most `limit` (default 100 in the UI, capped at 300) newest-first records;
  a long-lived `cost_ledger.jsonl` keeps every call ever made, but older ones scroll out of what the Log
  tab can show -- there's no pagination, search, or date filter. The full history is always still in the
  ledger file itself if needed.
