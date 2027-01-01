# CLI

Five commands. `generate`, `translate`, `pronounce` are the core trio per
AGENTS.md's CLI discipline -- new capabilities should extend one of these
rather than add a new top-level command. `audit-lexicons` (curated-data QA)
and `serve` (the local web UI) are separate utility commands, not part of
that trio, and don't compete with it for scope.

Languages are saved under `./conlangs/<slug>/` (YAML files, gitignored --
regeneratable). LLM cache and cost ledger live under `./.cache/`.

## `conlang generate`

Generate a new language and save it.

```bash
conlang generate --prompt "isolated mountain language, tonal" --name test-lang \
  --seed 42 --trait isolation=1.0 --trait altitude=1.0 --tonal --llm fake
```

```
Generated 'test-lang' (test-lang) -- 400 core words.
Word order: SOV, morphology: fusional, alignment: ergative_absolutive, tonal: True
Orthography: diacritic
Models: classifier=claude-haiku-4-5-20251001, word selection=claude-haiku-4-5-20251001
Traits from prompt: isolation=+1.00, altitude=+1.00, community_scale=-0.43, contact_intensity=+0.23, aesthetic_harshness=-0.78, tonal_friendliness=-0.92, phonotactic_restrictiveness=-0.05, tone_sandhi=-0.85, evidentiality_culture=-0.42, spatial_reference=-0.61, social_hierarchy=-0.90, orality_literacy=-0.74, ritual_register=+0.77, taboo_register=+0.45, terrain_communication_distance=+0.21
Forced (guaranteed): tonal
Saved to conlangs\test-lang
```

`--prompt` is read by an LLM classification stage
(`generation/prompt_classifier.py`) into a graded, **bipolar**
`TraitProfile` -- "Traits from prompt" reports every dimension the
classifier found any evidence for (`0.0` = no evidence and is omitted).
Positive values are evidence *for* a dimension's named pole, negative
values are evidence for its *opposite* (e.g. `tonal_friendliness=-0.92`
above is strong evidence the language should specifically *not* be
tonal). Either direction only *biases* generation probability -- it never
guarantees an outcome on its own. `--trait NAME=VALUE` (repeatable, one
per trait) sets a specific dimension directly instead of relying on the
prompt to imply it -- `NAME` is one of the 15 fields the "Traits from
prompt" line above can show (`isolation`, `altitude`, `community_scale`,
`contact_intensity`, `aesthetic_harshness`, `tonal_friendliness`,
`phonotactic_restrictiveness`, `tone_sandhi`, `social_hierarchy`,
`orality_literacy`, `evidentiality_culture`, `spatial_reference`,
`ritual_register`, `taboo_register`, `terrain_communication_distance`),
`VALUE` the same -1.0..1.0 range, and it overrides that one trait's own
prompt-inferred value without touching any other:

```bash
conlang generate --prompt "a plain language" --name trait-test --seed 1 \
  --llm fake --trait tone_sandhi=0.9 --trait altitude=-0.7
```

`--prompt` is itself optional -- omit it entirely to generate purely from
`--trait`/`--seed-word`/other explicit overrides and this language's own
normal unconditioned rolls, with no classifier call made at all (nothing to
classify from blank text, so nothing is spent on one):

```bash
conlang generate --name no-prompt-demo --seed 1 \
  --llm fake --trait tone_sandhi=0.9 --trait altitude=-0.7
```

```
Generated 'no-prompt-demo' (no-prompt-demo) -- 399 core words.
Word order: SOV, morphology: fusional, alignment: nominative_accusative, tonal: False
Orthography: digraph + colon
Models: classifier=claude-haiku-4-5-20251001, word selection=claude-haiku-4-5-20251001
Traits from prompt: altitude=-0.70, tone_sandhi=+0.90
Saved to conlangs\no-prompt-demo
```

(The `--trait` overrides still show under "Traits from prompt" -- that line
reports every nonzero dimension regardless of source, prompt-inferred or
explicit, same as with a prompt present.)

```
Generated 'trait-test' (trait-test) -- 400 core words.
Word order: SOV, morphology: fusional, alignment: nominative_accusative, tonal: False
Orthography: digraph
Traits from prompt: isolation=-0.12, altitude=-0.70, community_scale=+0.71, ..., tone_sandhi=+0.90, ...
Saved to conlangs\trait-test
```

`source_language_strictness`/`source_word_strictness` -- also graded,
0.0-1.0 -- aren't among `--trait`'s own accepted names; they already have
their own dedicated `--strictness`/`--word-strictness` flags above, one
way to set each rather than two. `--tonal` is a separate, absolute channel
-- "Forced (guaranteed)" -- that bypasses the probability entirely,
regardless of what the prompt says or the trait reading. Isolation/
altitude used to have their own `--isolated`/`--high-altitude` flags for
this same "guaranteed" effect, but those were removed: `biased_probability`
already reaches exactly `1.0` at a trait strength of `1.0`, so `--trait
isolation=1.0`/`--trait altitude=1.0` above already guarantee the same
outcome outright -- a separate flag was pure duplication of that math, not
a distinct capability. `--seed` controls reproducibility; `--llm` selects
`fake` (default) or `anthropic`. `--vocabulary-size` (default 400, max
496) sets how many basic meanings get pregenerated up front -- anything
else is coined on demand during translation and reused after that.

`--source-language` (repeatable) and `--example` (repeatable) bias
generation toward a real language's sound, or its actual words, or insert
literal words:

```bash
conlang generate --prompt "a small trading language" --name island-tongue --seed 7 --llm fake \
  --source-language Japanese --example "water=aqua" --example "mountain=yama|jama"
```

```
Generated 'island-tongue' (island-tongue) -- 398 core words.
Word order: SOV, morphology: isolating, alignment: nominative_accusative, tonal: False
Orthography: scholarly-macron-gemination-style
Traits from prompt: ...
Source languages: Japanese
Seed examples: water=aqua (/akwa/), mountain=yama (/jama/)
Saved to conlangs\island-tongue
```

`--source-language` matches (case-insensitively, by name or alias)
against a hand-curated set of real languages, one YAML file per language
under `generation/reference_languages/profiles/` (53 as of this writing
-- run `conlang audit-lexicons` with no arguments to list every one
currently curated) and softly biases the phoneme palette, coda typology,
cluster tolerance, and tonality toward it -- a bias, not an override;
unmatched names are silently ignored. Repeat the flag to mix more than
one, optionally suffixing a relative weight (`--source-language
'French:0.7' --source-language 'German:0.3'`; weights need not sum to 1,
normalized automatically). It's merged with whatever `--prompt` itself
implies (the classifier also extracts named languages from free text,
including ones only atmospherically evoked, not just named -- e.g.
"lowlands among windmills and canals" -- though `--llm fake` never does
either kind -- that part needs `--llm anthropic` to see for real). Many
matched profiles also carry a few of their own real spelling conventions
(Dutch spells /u/ as "oe", for instance); when one of them matches,
generated words are somewhat more likely to use those conventions instead
of the generic fallback.

`--strictness` (0.0-1.0) controls how hard that bias is pulled: 0 is
today's soft, non-exclusive influence, 1.0 hard-restricts the generated
phonology/orthography/grammar to (the union of) the matched profile(s)'
own declared values. Separately, `--word-strictness` (0.0-1.0) controls
how much of the *vocabulary itself* is based on the source language's own
real curated words, rather than just its allowed sounds -- higher means
more core-vocabulary entries are real-based *and* closer to the real
word, with 1.0 making every one of them an exact copy:

```bash
conlang generate --prompt "Mandarin using actual real words" --name mandarin-real \
  --seed 5 --source-language Mandarin --strictness 0.2 --word-strictness 0.9 --llm fake
```

```
warning: word strictness (0.90) is well above sound strictness (0.20): words based on real
source-language words will keep their own sounds while the rest of the vocabulary may sound very
different (a split vocabulary). Raise the sound strictness to keep the two consistent.
Generated 'mandarin-real' (mandarin-real) -- 398 core words.
Word order: SVO, morphology: fusional, alignment: nominative_accusative, tonal: True
Orthography: wade-giles-style
Traits from prompt: ...
Source languages: Mandarin (strictness=0.20)
Saved to conlangs\mandarin-real
```

Word strictness set well above sound strictness prints that warning (to
stderr) rather than blocking -- a real-word-heavy vocabulary sitting on
top of a looser, more invented sound system is a legitimate choice (a
deliberately "split" aesthetic), just one worth flagging. The reverse
(low word strictness, high sound strictness) is normal and silent.

A third, independent dial, `--syllable-splice-rate` (0.0-1.0), coins a
word by splicing together *syllables* lifted from different real
`--source-language` words, rather than generating fresh (the normal case)
or copying/deviating one whole real word (`--word-strictness` above) --
the result has no real-world counterpart at all. Rolled once per word, not
every word has to be spliced; which real syllable gets picked favors a
commonly-tiered one over a rare one (each matched profile's own curated
`{onset,nucleus,coda}_frequency_tiers`). `--syllable-splice-deviation-rate`
(0.0-1.0) is what fraction of spliced syllables get a replacement: one roll
per syllable, and on success exactly one of its onset, nucleus, or coda
(picked at random) swaps for a different, tier-weighted-common symbol in
that position instead of staying the donor's literal sound:

```bash
conlang generate --prompt "a language built from spliced real syllables" --name spliced-demo \
  --seed 1 --source-language Korean:0.5 --source-language Mongolian:0.5 \
  --syllable-splice-rate 0.4 --syllable-splice-deviation-rate 0.2 --llm fake
```

Only takes effect against a `--source-language` with curated real
vocabulary (`conlang audit-lexicons` lists which ones); a no-op otherwise,
same as every other optional axis here.

A fourth, independent dial, `--romanization-strictness` (0.0-1.0),
controls *spelling* only -- not phonology/grammar, which `--strictness`
above still governs on its own. It's how often a symbol with no inherited
rule adopts a matched `--source-language`'s own curated romanization
convention outright, instead of falling through to a structurally-generated
or generic fallback rule; 0.0 (the default) reproduces today's existing
soft bias exactly, 1.0 pulls that adoption roll toward certainty:

```bash
conlang generate --prompt "Korean-biased spelling" --name korean-rom \
  --seed 11 --source-language Korean --romanization-strictness 1.0 --llm fake
```

Romanization is drawn from its own independent rng stream, so tuning this
dial alone never reshuffles the rest of the generation and, in every case
measured so far, leaves the core lexicon's own chosen words and their IPA
untouched too. Comparing two independent *fresh* generations that differ
only in this field is not a full guarantee that grammar never shifts at
all, though: a handful of inflectional affixes can occasionally come out
with a different exponent, because the generator deliberately re-rolls an
affix whenever its *spelled* form collides with another one -- a
pre-existing, intentional avoidance of two different affixes spelling
identically, not a bug in this dial (see `docs/ROADMAP.md` section 7 for
the measured numbers). `--tweak-from` below sidesteps this entirely --
tweaking an *existing* saved language's romanization strictness never
re-rolls grammar at all, since it never regenerates grammar in the first
place.

A fifth, independent dial, `--phoneme-size-strictness` (0.0-1.0), controls
only the consonant/vowel inventory's own *size* (count, not which sounds) --
not which sounds are allowed (`--strictness`) or how they're spelled
(`--romanization-strictness`). 0.0 (the default) leaves size to today's
existing trait-driven draw; 1.0 pulls it to match the (weighted)
`--source-language`'s own real size exactly:

```bash
conlang generate --prompt "Hawaiian-like, small inventory" --name haw-strict \
  --seed 1 --source-language Hawaiian --phoneme-size-strictness 1.0 --llm fake
```

Verified directly: Hawaiian (the smallest curated profile, 8 consonants) at
seed 1 organically draws 11 consonants at the default; `--phoneme-size-
strictness 1.0` pulls it down to exactly 8. The mirror case (Arabic, the
largest at 48) pulls a smaller organic draw *up* to exactly 48. This already
runs inside phonology's own independent `":phonology"` rng stream, so no new
stream-isolation work was needed -- but that's a narrower guarantee than it
sounds: it means no *extra* draws and no shifted stream *position*, not that
grammar/lexicon never change. Grammar's own inflectional-affix forms and the
lexicon's own coined words are built *from* the inventory, so whenever this
dial actually changes which symbols end up in it, grammar and lexicon content
can change too -- a direct content dependency, not a stream-position
artifact (see `docs/ROADMAP.md` section 1's own design-principles note for
the fuller finding, which turned out to generalize beyond this one dial).

Two more dials, `--phoneme-inventory-strictness` and `--phoneme-frequency-
strictness` (0.0-1.0 each), split roadmap section 1's "individual sounds"
level out of the old, single `--strictness`: not the inventory's overall
*size* (`--phoneme-size-strictness` above) but which specific symbols make
it in, and how often each one gets used once it has. `--phoneme-inventory-
strictness` governs the former -- an ungrouped symbol's own inclusion roll,
an already-fired group's own per-member grading (e.g. which aspirated stops
join once the aspirated series fires at all), and padding-to-the-floor's own
palette preference -- while `--strictness` itself still alone decides
whether a whole group (ejective/uvular/aspirated/etc.) fires *at all*, plus
clusters, tone, and vowel-harmony/word-accent, all out of this section's own
scope. `--phoneme-frequency-strictness` governs the latter: how closely
each already-included symbol's own in-word sampling frequency (separately
for onset/nucleus/coda) tracks the source's own measured per-symbol
frequency, never touching which symbols are present.

Verified directly on Korean (seed 1, `--strictness 0.0` held fixed so only
the new dial moves): the organic draw includes "d" and "ʔ" (real Korean has
neither -- one plain coronal stop /t/, no glottal stop) and omits the whole
aspirated series; `--phoneme-inventory-strictness 1.0` drops "d"/"ʔ" and,
once the aspirated group's own (unrelated, `--strictness`-gated) fire/no-
fire roll comes up true, keeps only Korean's own curated aspirated members
("kʰ"/"pʰ"/"tʰ"/"tʃʰ") while grading out non-Korean ones like "tsʰ"/"ʈʰ".
Concretely, in one same-seed pair of otherwise-identical 60-word lexicons:

```text
water: loose /ŋitʼ/ "ngitt"   ->  strict /ŋitʰ/ "ngit"
tree:  loose /pʼɔtʃʼ/ "ppoch'" ->  strict /pʰɛtʃʼ/ "pHech'"
sleep: loose /likʼ/ "lik'"    ->  strict /hikʰ/ "hik"
```

`--phoneme-frequency-strictness`, checked with inventory membership held
fixed (`--phoneme-inventory-strictness 1.0` on both runs, so only the
sampling weights move): the inventory itself stayed identical, but across
an 80-word lexicon the symbol counts shifted toward Korean's own measured
tiers -- "a"/"i" (Korean's own very-common vowels) rose (25->42, 22->30)
while "e"/"ɛ" (uncommon/rare) fell (11->4, 7->1):

```bash
conlang generate --prompt "a test language" --name korean-strict \
  --seed 1 --source-language Korean --strictness 0.0 \
  --phoneme-inventory-strictness 1.0 --phoneme-frequency-strictness 1.0 --llm fake
```

Both dials run inside phonology's own independent `":phonology"` rng stream
and never touch the shared `rng` grammar/lexicon read from directly -- but
the two don't carry the same stream-position guarantee. `--phoneme-
frequency-strictness`'s own mechanism (`_resolve_position_multipliers`)
takes no `rng` at all, a pure lookup/interpolation, so it genuinely has
`--phoneme-size-strictness`'s own stronger "no extra draws, no shifted
stream position" guarantee; it never changes the inventory itself, but
still biases which words the shared `rng` ends up coining, since that
sampling-weight bias feeds the same word-building draws grammar/lexicon
content depends on. `--phoneme-inventory-strictness` does not have that
guarantee: its own mechanism (`_reference_biased_rate`/`_group_reference_
bias`/`_strict_group_members`) *does* consume `rng.random()`
conditionally -- e.g. a stop/affricate pair's voiced member is only
rolled at all if its voiceless member's own roll passed first -- so this
dial can shift the `":phonology"` stream's own internal position even on
a seed where the final inventory comes out byte-identical either way
(confirmed directly by instrumentation: 388 vs. 391 `rng.random()` calls
for one such seed/profile pair), which can change `syllable_structure` and
therefore lexicon content anyway. So "no extra draws" only holds for
`--phoneme-frequency-strictness`/`--phoneme-size-strictness` here, not for
`--phoneme-inventory-strictness` -- and for every one of them, "grammar/
lexicon never change" never holds at all.

`--phoneme-character-inventory-strictness` (0.0-1.0) is roadmap section 1's
"group share" level -- the type-level half; `--phoneme-character-frequency-
strictness` below is its token-level companion. Not whether a symbol is in
the inventory (the two dials above) but whether the inventory's own presence/absence of
each *marked* feature matches the source's own attested presence/absence:
"this language has ejectives," not "what share of its stops are ejective."
Checked over a fixed set of marked features -- ejective, aspirated,
pharyngealized, geminate, palatalized, breathy, click for consonants; long,
diphthong, nasalized for vowels -- deliberately narrower than every
universal axis the source profiles carry (place/manner/voiced/height/
backness/rounded are too universal to usefully gate this way: an ordinary
/p/ already matches almost any source on manner and voicing alone). 0
(default) leaves this to today's existing draw; 1.0 adds a representative
member for every marked feature the source attests but the draw lacks, and
removes every one the draw has but the source doesn't attest anywhere.

Verified directly on Korean (seed 1, `--strictness 0.0` held fixed): real
Korean's own curated palette (korean.yaml) attests ejective consonants
("pʼ"/"tʼ"/"kʼ"/"tʃʼ") and aspirated ones ("pʰ"/"tʰ"/"kʰ"/"tʃʰ"), but the
organic draw at this seed only fired the ejective group, not the aspirated
one; `--phoneme-character-inventory-strictness 1.0` adds "pʰ" to match.
That single inventory change ripples through the shared word-building
`rng` (the same "not a stream-position artifact, a direct content
dependency" finding every other §1 dial already has) across a same-seed
60-word lexicon:

```text
I:      loose /ŋaʔ/ "nga'"        ->  strict /lapʼ/ "lapp"
we:     loose /tjitʼ/ "tyitt"      ->  strict /dwikʼ/ "dwik'"
sun:    loose /ˈkʼmalun/ "k'malun" ->  strict /ˈkʼjajuŋ/ "k'yayung"
stone:  loose /weˈkʼun/ "wek'un"   ->  strict /weˈmuŋ/ "wemung"
child:  loose /ˈtʼmilun/ "ttmilun" ->  strict /ˈkʼmiluŋ/ "k'milung"
person: loose /ˈtʃʼlatʃun/ "ch'lajun" -> strict /ˈpʰwatʃuŋ/ "pHwajung"
name:   loose /ˈweot/ "weot"       ->  strict /ˈpʰeot/ "pHeot"
```

```bash
conlang generate --prompt "a test language" --name korean-l2-strict \
  --seed 1 --source-language Korean --strictness 0.0 \
  --phoneme-character-inventory-strictness 1.0 --llm fake
```

Same rng-stream-isolation guarantee as every other §1 dial (draws nothing
from `rng` itself, a pure deterministic pad/trim) and the same caveat: "no
extra draws" is not "grammar/lexicon never change," since both are built
*from* the inventory this dial can itself change. This pass also leaves
`place`-based marked values (the uvular group, and the alveolo-palatal
group, which has no dedicated place category at all) and the pre-/post-
aspiration ambiguity (`--phoneme-inventory-strictness`'s own pre-aspirated
group reuses the same `aspirated` flag the post-aspirated group does, so
this mechanism can't tell them apart) as known, explicit limitations, not
silently papered over.

`--phoneme-character-frequency-strictness` (0.0-1.0) is `--phoneme-
character-inventory-strictness`'s own token-level companion, finishing
roadmap section 1's "group share" level. Not whether a marked feature is in
the inventory at all, but how closely the *share* of in-word sampling
weight it commands, once it's in, tracks the source's own measured share --
the same fixed marked-feature set, one position (onset/nucleus/coda) at a
time, since the same feature can be common in one position and rare in
another. The source's own `{onset,nucleus,coda}_frequency_tiers` (curated
by word-type productivity, the same data `--phoneme-frequency-strictness`
reads) is the only real sample of in-word usage this project has, and real
profiles curate only 16-48 tiered symbols per position -- so this dial
confidence-scales down whenever too few tagged tiered symbols back the
measurement (`effective_strictness = strictness * min(1.0, tag_bearing_
tiered_symbol_count / 2)`), rather than treating "we happened to see zero
examples" as "the source has none of this." 0 (default) leaves every
symbol's own sampling weight alone; never fabricates a symbol that isn't
already legal at that position.

Verified directly on Korean (seed 1, `--strictness 0.0` held fixed, an
80-word lexicon): the inventory itself stayed byte-identical (confirmed via
direct comparison), but ejective consonants -- more common among Korean's
own tiered onset symbols than this particular organic draw's legal-onset
set otherwise gives them -- show up noticeably more often once this dial
pulls their shared sampling weight up:

```text
cold:  loose /ˈʔepata/ "'epada"    ->  strict /ˈpʼepata/ "ppepada"
old:   loose /ˈʔøːta/ "'eu:da"     ->  strict /ˈpʼøːta/ "ppeu:da"
to:    loose /ʔɔ/ "'o"             ->  strict /pʼɔ/ "ppo"
eye:   loose /mboŋ/ "mbong"        ->  strict /tʃʼoŋ/ "ch'ong"
drink: loose /matʃ/ "maj"          ->  strict /kʼatʃ/ "k'aj"
they:  loose /mba/ "mba"           ->  strict /tʃʼa/ "ch'a"
low:   loose /ʔnoəmˈwɯta/ "'noumweuda"  ->  strict /pʼmoəmˈwɯta/ "ppmoumweuda"
```

```bash
conlang generate --prompt "a test language" --name korean-charfreq-strict \
  --seed 1 --source-language Korean --strictness 0.0 \
  --phoneme-character-frequency-strictness 1.0 --llm fake
```

Takes no `rng` at all (a pure lookup/interpolation layered on top of
`--phoneme-frequency-strictness`'s own result), so it carries `--phoneme-
frequency-strictness`'s own stronger "no extra draws, no shifted stream
position" guarantee, not `--phoneme-character-inventory-strictness`'s or
`--phoneme-inventory-strictness`'s weaker one -- but, same as every other
§1 dial, that is still not "lexicon never changes": it biases which
symbols the shared `rng`'s own word-building draws favor, so lexicon
content differs above even with an unshifted stream position and a
byte-identical inventory.

`--example` takes `gloss=form` (IPA guessed from the spelling),
`gloss=form|ipa` (explicit pronunciation), `gloss=form|ipa|pos` (also sets
its part of speech -- one of `noun`, `verb`, `adjective`, `pronoun`,
`particle`, `numeral`, `other`; omit `ipa` with `gloss=form||pos`; defaults
to `noun` when not given, as before) or `gloss=form|ipa|pos|forms` (also
gives one or more of the word's own irregular forms -- see below) and
always inserts that literal word under that gloss, replacing whatever
core-vocabulary generation would have produced -- its phonemes are also
guaranteed to be in the generated inventory. `--examples-file PATH` reads
many at once from a CSV file, one word per line (`gloss,form[,ipa[,pos[,
forms]]]`; an optional header row starting with `gloss` is skipped) --
combined with any `--example` flags, which are applied after the file's
own rows. Word-level only; sentence-level examples aren't supported yet.

If a seed word's own IPA isn't a legal syllable shape under this language's
own generated phonotactics, it is still kept exactly as given -- never
repaired -- and a warning prints instead:

```bash
conlang generate --prompt "a plain language" --name warn-test --seed 5 \
  --llm fake --example "test=bzdrga|bzdrga"
```

```
Seed examples: test=bzdrga (/bzdrga/)
warning: seed word 'test' (bzdrga) is not a legal syllable shape in this language's own generated phonology -- kept verbatim anyway.
```

A `seedwords.csv` with:

```
gloss,form,ipa,pos
fish,zumba,,verb
water,aqua,,noun
```

combined with a repeated `--example` (file rows first, then the flags):

```bash
conlang generate --prompt "a plain language" --name file-test --seed 5 \
  --llm fake --examples-file seedwords.csv --example "run=korru|korːu|verb"
```

```
Seed examples: fish=zumba (/zumba/, verb), water=aqua (/akwa/, noun), run=korru (/korːu/, verb)
```

Seed words also bias the *shape* of the rest of the language, not just which
sounds it uses: whether the generated phonology allows 2-consonant onset
clusters, codas, and a tone system each lean toward whatever the seed words'
own syllables look like. Verified at the same seed, only the seed words
differ:

```bash
conlang generate --prompt "a plain language" --name cluster-test --seed 3 \
  --llm fake --example "test=stra|stra" --example "test2=blo|blo"
conlang generate --prompt "a plain language" --name plain-test --seed 3 \
  --llm fake --example "test=ba|ba" --example "test2=do|do"
```

The first language's saved `phonology.yaml` has `max_onset: 2`; the second's
has `max_onset: 1` -- the only difference between the two runs is the seed
words' own syllable shape. (The first run also prints a phonotactic-mismatch
warning for `stra`/`blo` themselves -- "str" is a 3-consonant cluster, still
over the 2-consonant cap this biases *toward*, not an unlimited one.)

Beyond cluster *size*, seed words also bias cluster *identity*, per-position
frequency tiers (which onset/nucleus/coda sounds are common vs. rare), and
average word length -- roadmap section 6's phonology slice, the same
mechanism as above, just reading more out of the same word list. `--source-
language Hawaiian` alone (no clusters at all: `max_onset: 1`) plus 5
CCV seed words biases the generated phonology toward specifically *those*
clusters:

```bash
conlang generate --prompt "a test language" --name hawaiian-clusters-on \
  --seed 3 --source-language Hawaiian --strictness 0.0 --vocabulary-size 80 --llm fake \
  --example "bowl=bla|bla|noun" --example "net=pli|pli|noun" --example "spear=tru|tru|noun" \
  --example "leaf=fla|fla|noun" --example "fish=sko|sko|noun"
conlang generate --prompt "a test language" --name hawaiian-clusters-off \
  --seed 3 --source-language Hawaiian --strictness 0.0 --vocabulary-size 80 --llm fake \
  --example "bowl=bla|bla|noun" --example "net=pli|pli|noun" --example "spear=tru|tru|noun" \
  --example "leaf=fla|fla|noun" --example "fish=sko|sko|noun" --examples-source-weight 0.0
```

With the seed words' own phonological influence left at its default weight
(`1.0`), only 1 of the 5 seed words ("sko") still warns as an illegal
shape -- "sk" is sonority-legal (the classic s+voiceless-stop exception) and
does get biased toward, but this run's own random cluster-thinning draw
(`sonority.thin_cluster_pairs`, which keeps a random subset of the
sonority-legal space even when biased) happened not to keep it; at
`--examples-source-weight 0.0`, all 5 warn, since the generated phonology
never adopts 2-consonant onsets at all (Hawaiian's own curated profile has
none). The generated core lexicon's own words shift accordingly -- real
pairs from the same seed, `examples-source-weight 0.0` vs. default:

```
water: /ki/ -> /plu/
rain:  /ʔew/ -> /kwu/
and:   /ta/ -> /kliˈni/
child: /wiː/ -> /trõː/
eye:   /bĩ/ -> /treː/
we:    /hi/ -> /tnoː/
```

`--examples-source-weight FLOAT` (0.0-1.0) is a multiplier on top of this
automatic, word-count-based weight (`min(1.0, resolved_word_count / 5)`) --
not a replacement for it. `1.0` (the default) reproduces every generation's
behavior from before this flag existed, exactly; `0.0` drops the seed words'
own phonological influence entirely (useful when they were only given to
fix an irregular form, not meant to bias the rest of the phonology); values
between scale the pull down without disabling it. Only meaningful alongside
resolved seed words -- a no-op with none. This only feeds `generate_
phonology`; it doesn't (yet) bias grammar, romanization, historical sound-
change affinities, or worldbuilding-trait typicality the way a named
`--source-language` profile can -- see `docs/LIMITATIONS.md`'s "Seed words"
section.

Roadmap section 2 used to expose a separate "generation share" dial
(`--cluster-generation-share`/`--vowel-glide-generation-share`) for *how
often* a generated word uses a legal cluster/diphthong rather than a
single consonant/vowel, independently of *which* ones are legal at all.
That dial was retired: a single consonant/vowel is now one more candidate
in the *same* weighted pool as a cluster or diphthong (sizes 1 through 4
for onset/coda, 1-2 for nucleus), scored by each candidate's own
prevalence/frequency weight and drawn once -- not a fallback reached only
when a separate cluster roll fails. There's nothing left to set directly
for "how often," since it's no longer an independent axis; it falls
straight out of `--cluster-inventory-strictness`/`--cluster-frequency-
strictness` below (which candidates are even legal, and how their
individual weights compare), the same machinery that already governs
*which* cluster shows up.

`--cluster-inventory-strictness` splits cluster-identity grading out of
the generic `--strictness`, the same way `--phoneme-inventory-strictness`
was already split out of it: unset (default) falls back to `--strictness`
exactly as before this flag existed; an explicit value decouples
cluster-identity grading from every *other* thing `--strictness`
controls. Verified at the same seed, with `--strictness 0.0` fixed so
only cluster identity itself moves:

```bash
conlang generate --prompt "a test language" --name eng-cis-on --seed 1 \
  --source-language English --strictness 0.0 --llm fake --cluster-inventory-strictness 1.0
conlang generate --prompt "a test language" --name eng-cis-off --seed 1 \
  --source-language English --strictness 0.0 --llm fake --cluster-inventory-strictness 0.0
```

At `0.0` the onset set is the full sonority-legal space (over 140 pairs for
English's own consonant inventory); at `1.0` it narrows hard to English's
own 14 curated attested pairs (`pr`, `tr`, `kr`, `gl`, `gr`, `sp`, `st`,
`sn`, `ʃr`, `fl`, `fr`, `fj`, `θr`, `mj`). The shift shows up throughout the
generated lexicon (`--cluster-inventory-strictness 1.0` vs. `0.0`):

```
go:    /trar/     -> /dʒnĩ́/
also:  /nuʒ/      -> /pmózd/
cruel: /maw/      -> /tʃnoə̀mˈʔʃɪ̀jtʃ/
arm:   /riˈmbomb/ -> /bɔfmɤː̀m/
blue:  /zu/       -> /vlìjˈdjɔ̀wʒ/
heat:  /riˈlubŋib/ -> /fnəbnúddʒrú/
egg:   /riˈzav/   -> /dnitʃzø̀ʔ/
```

In both languages a single consonant and a multi-consonant cluster come
from the *same* weighted draw -- there's no separate dial pushing mass
toward one or the other, so how often each size actually wins is purely
a function of how many legal candidates exist at that size and their own
prevalence/frequency weight (see "What changed" above). Counting every
onset in each generated 400-word lexicon by its own consonant count shows
this directly:

| onset size | 1.0 (14 curated pairs) | 0.0 (140+ sonority-legal pairs) |
|---|---|---|
| 1 (single consonant) | 259 (65%) | 110 (28%) |
| 2 | 128 (32%) | 249 (62%) |
| 3+ | 13 (3%) | 41 (10%) |

Narrower (`1.0`) doesn't just mean "fewer cluster *shapes*" -- with only
14 legal pairs to compete against several dozen single consonants, a
single consonant actually wins the *majority* of the time. Wider (`0.0`)
flips that: 140+ legal pairs' combined weight outweighs the single
consonants even though each individual pair is lighter than any one
single. This is the intended, no-separate-dial consequence of the
unified draw, not a bug -- `--cluster-inventory-strictness` (narrowing
the candidate *set*) is the actual lever for "I want fewer clusters
overall," not a "how often" dial layered on top.

Identity's other half, "once a cluster is legal, how often is *this
specific* one actually used" (as opposed to a same-prevalence-product
competitor), is `--cluster-frequency-strictness` -- the genuinely new
piece, since no existing mechanism tracked a whole cluster's own real
usage frequency at all (only the product of its two members' individual
symbol prevalence). It's mined directly from the matched source's own
curated real-word vocabulary (`generation/reference_languages/cluster_
mining.py`), the same ~400-500-word corpus `docs/ROADMAP.md` now also
flags as too thin to lean on *too* heavily long-term. Default `0.0` is a
no-op; saved `phonology.yaml` shows the effect directly at `1.0` (English's
own real words use `br`/`fr` far more than `bj`/`fj`, even though all four
are equally legal attested pairs):

```bash
conlang generate --prompt "a test language" --name eng-cfs-on --seed 1 \
  --source-language English --strictness 0.0 --llm fake \
  --cluster-inventory-strictness 1.0 --cluster-frequency-strictness 1.0
```

```yaml
onset_cluster_multipliers:
  - [[p, l], 0.5]
  - [[b, l], 1.0]
  - [[b, r], 2.0]      # very_common in English's own real words
  - [[b, j], 0.15]     # rare
  - [[t, r], 1.0]
  - [[d, r], 0.5]
  - [[f, r], 2.0]      # very_common
  - [[f, j], 0.15]     # rare
  - [[θ, r], 0.5]
```

`--cluster-frequency-strictness 0.0` (the default) leaves this list empty --
every legal cluster keeps its plain symbol-product weight, same as today.

Roadmap section 5 ("Syllable border effects"): real cross-syllable
phenomena (Hindi/Bengali-shaped inherent-vowel deletion, Korean-shaped
nasalization/lateralization/tensification), now data-driven and selected
through a three-stage lottery across the *entire* curated pool, not just a
named source's own rules. `--syllable-border-selection-strictness` (stage 1
-- which rules a language has at all) nudges the lottery toward a matched
source's own rules; unset (default `0.0`) means naming a source gets no
extra pull, deliberately -- it's its own dial, not a reuse of
`--source-language-strictness`:

```bash
conlang generate --prompt "a test language" --name kor-border --seed 1 \
  --source-language Korean --strictness 0.0 --llm fake --syllable-border-selection-strictness 1.0
```

```yaml
# saved phonology.yaml
border_rules:
- substitutions: [...]  # nasalization
- substitutions: [...]  # lateralization
- substitutions: [...]  # tensification
```

`--syllable-border-rule-count` pins an exact count instead of letting each
candidate roll independently (clamped to the pool's actual size when asked
for more than exists). `--syllable-border-strictness` is stage 2 -- how
often each *selected* rule actually fires on a word whose structure meets
its trigger. Unset (default) uses each rule's own curated real-world
reliability individually (every rule ported so far defaults to `1.0` --
these are citable phenomena that always apply to a word meeting their
environment, not a vague tendency); an explicit value overrides every
selected rule uniformly instead. A sourceless generation still occasionally
picks up a rule from the pool at a low baseline rate (confirmed: "not just
for source languages"), while staying rare for anyone not matching that
rule's own origin language.

Seed words also bias *spelling*, but only for a word whose own letter count
exactly matches its own sound count (no digraph guessing -- a word like "sh"
for one sound would misread as two separate letter rules, so it's skipped
rather than guessed wrong). Verified at the same seed:

```bash
conlang generate --prompt "a plain language" --name orth-seed --seed 1 \
  --llm fake --example "x1=xa|ʃa" --example "x2=xo|ʃo"
conlang generate --prompt "a plain language" --name orth-plain --seed 1 --llm fake
```

The first language's saved `romanization.yaml` spells `ʃ` as `x` (matching
the seed words' own convention); the second spells it `sh` -- again, the only
difference between the two runs is the seed words themselves.

A seed word can also give one or more of its own irregular (suppletive)
grammatical forms -- a 4th `|`-separated segment, `cell:form[:ipa]`
(`;`-separated for more than one), `cell` one of `plural` (noun), `past`
(verb), `comparative`/`superlative` (adjective); a cell not matching the
word's own part of speech is a hard error, not a silent skip:

```bash
conlang generate --prompt "a plain language" --name irregular-seed --seed 5 \
  --llm fake --example "walk=zim|zim|verb|past:zanu"
```

```
Seed examples: walk=zim (/zim/, verb, forms: past=zanu)
```

```bash
conlang translate "He walked." --lang irregular-seed --to conlang --llm fake
```

```
mun zanin
IPA: /mun ˈzanin/
```

The verb renders from the user's own given stem "zanu" (plus the regular
subject-agreement suffix "-in" -- a seeded form replaces the regular *tense*
affixation, not unrelated marking) rather than a regularly tense-affixed
"zim...". Decoding it reads back the irregular past tense correctly:

```bash
conlang translate "mun zanin" --lang irregular-seed --to english --llm fake
```

```
he walked
```

A mismatched cell is rejected immediately rather than silently ignored:

```bash
conlang generate --prompt "a plain language" --name irregular-bad --seed 5 \
  --llm fake --example "walk=zim|zim|verb|plural:zimu"
```

```
error: --example form cell 'plural' is not valid for part of speech 'verb' (expected one of: plural (noun), past (verb), non_past (verb), present (verb), future (verb), comparative (adjective), superlative (adjective), accusative (pronoun), ergative (pronoun), genitive (pronoun), dative (pronoun), locative (pronoun))
```

A pronoun can also carry its own irregular case form -- the word's own
gloss must itself be a recognized personal pronoun ("I"/"you"/"he"/"she"/
"it"/"we"/"they"/...). Seeding "I"'s own irregular accusative renders
verbatim wherever "I" is the object, and decodes back correctly:

```bash
conlang generate --prompt "a plain language" --name irregular-future --seed 50 \
  --llm fake --example "walk=zim|zim|verb|future:zufu" --example "I=zu|zu|pronoun|accusative:zum"
```

```
Seed examples: walk=zim (/zim/, verb, forms: future=zufu), I=zu (/zu/, pronoun, forms: accusative=zum)
```

```bash
conlang translate "He saw me." --lang irregular-future --to conlang --llm fake
```

```
kimta zum kikeez
IPA: /ˈkimta zum kikeˈez/
```

```bash
conlang translate "kimta zum kikeez" --lang irregular-future --to english --llm fake
```

```
he me saw
```

The same seed's `--example "walk=zim|zim|verb|future:zufu"` seeds an
irregular *future* tense the same way the earlier example seeded an
irregular past -- but `--llm fake` has no "will"/future recognition at
all in free text, so there's no sentence to type for it; inspecting the
saved language directly confirms the mechanism instead: `grammar.yaml`'s
`suppletive_future` lists `walk`, and `lexicon.yaml` has a `walk-future`
entry spelled `zufu`, exactly as given. Seeding a case or tense the
generated language doesn't end up having is never an error -- it's kept
in the lexicon but flagged as unused:

```bash
conlang generate --prompt "a plain language" --name irregular-unused --seed 2 \
  --llm fake --example "walk=zim|zim|verb|future:zufu" --example "I=zu|zu|pronoun|accusative:zum"
```

```
warning: seed word 'walk' gave an irregular future form, but this language's tense system has no future -- kept in the lexicon but never used.
```

Two smaller flags round out word generation: `--word-selection` picks
between the default `algorithmic` (a seeded, no-LLM choice among each
word's own already-built candidate spellings) and `llm`
(sound-symbolism-informed, one batched request for the whole core
vocabulary); `--allow-all-caps` permits (doesn't guarantee) a rare roll
rendering a whole part-of-speech category in ALL CAPS, off by default.
`--foreign-names` sets how the language treats a foreign proper name met
in translation -- `keep` (as written, Dutch-style) or `adapt` (re-fitted
to its own sounds, Chinese-style); defaults to whatever the matched
`--source-language` implies, else `keep`.

`--trait compound_likelihood=X` controls how often a word is built from
others the language already has (compounding, or an affixal/ablaut
derivation -- "death" from "die", "teacher" from "teach") instead of a
fresh, unrelated root; positive favors Mandarin-style recomposition,
negative favors English-style fresh coinage even where a real relation
exists. `--word-formation` picks how a flagged word decides *what* it's
related to: the default `algorithmic` (a curated list of real English
compounds/derivations, `generation/word_relations.py`, no LLM call) or
`llm` (asks the configured LLM, reaching any gloss, not just a
pre-tabulated one):

```bash
conlang generate --prompt "a plain language" --name wordform-demo --seed 18 \
  --vocabulary-size 496 --trait compound_likelihood=1.0 --llm fake
```

```
Generated 'wordform-demo' (wordform-demo) -- 494 core words.
...
```

Its lexicon includes `truth`, built as `derived: abstract of true` rather
than a fresh root -- real relatedness only ever gets *realized* when the
language actually has a matching derivation rule or compounds at all
(rolled independently per language), so which of the curated table's
relations show up varies by seed, the same "a trait biases, it doesn't
force" shape every other graded trait in this project already has.

### Model choice

`--model` picks the model for prompt classification; `--word-model` picks
the model for every "pick or fill in a word's form" task (candidate
selection under `--word-selection llm`, real-word gap-filling, a seed
word's or borrowed name's guessed IPA) -- both recorded on the saved
language and the latter reused for any word coined later during
translation. `translate` has its own `--translate-model`, for sentence
planning and (decode direction) fluency -- never persisted, since a later
translation call may reasonably want a different model than the one that
generated the language. All three default to Haiku 4.5 (the cheapest
current model) and are ignored by `--llm fake`, which never reads
`request.model` at all:

```bash
conlang generate --prompt "a plain language" --name model-doc-demo --seed 2 \
  --llm fake --model claude-sonnet-5 --word-model claude-opus-5
```

```
Generated 'model-doc-demo' (model-doc-demo) -- 400 core words.
Word order: VSO, morphology: agglutinative, alignment: nominative_accusative, tonal: False
Orthography: monoletter
Models: classifier=claude-sonnet-5, word selection=claude-opus-5
...
```

```bash
conlang translate "I see the mountain" --lang model-doc-demo --to conlang \
  --llm fake --translate-model claude-sonnet-5
```

```
noniyiyeo ga kuaye yiyu.
IPA: /nøˈnijijɛːø gə ˈkuəjæ ˈjiju/
(pattern: llm-plan)
Glosses: noniyiyeo(see) ga(I) kuaye(the) yiyu.(mountain)
```

With `--llm fake` the chosen model never changes the *output* (the fake
backend ignores `request.model` entirely) -- only the saved `spec.
classifier_model`/`spec.word_selection_model` fields and the printed
"Models: ..." summary line show it took effect; the web UI's own model
picker (Generate tab's Advanced options, Translate tab) shows each
choice's own estimated price per call, from `llm/pricing.py`'s fixed,
honestly-labeled `TYPICAL_TOKENS` estimate -- not a measurement, see
`docs/LIMITATIONS.md`.

### Orthography style

A generated language's spelling conventions come from six independent
axes, all logged onto the saved language's `romanization.yaml`: how an
otherwise-exotic sound gets spelled (two ASCII letters, one Latin-Extended
letter, or a "shallow" one-ASCII-letter-per-sound system in the spirit of
Finnish/Swahili); whether/how vowel length is marked (doubling, a macron,
a colon, English-style trailing silent-e, or not at all) plus whether a
short vowel doubles the *following* onset consonant instead (Dutch/German
-- "zitten" vs. "zaten"); how tone (if any) surfaces (an inline diacritic,
a digit or letter after the syllable, or unmarked); whether/how a
vowel-initial syllable following a vowel-final one gets a separator (an
apostrophe, a hyphen, or none -- Pinyin's own real rule: "Xi'an" vs.
"Xian"); and whether a phonemically long/geminate consonant doubles its
own letter, independent of any neighboring vowel (Italian/Finnish/Japanese
-- "sono" vs. "sonno"). Because these are independent, nothing stops a
generated language from combining, say, Dutch/German-style doubling with
Wade-Giles-style postposed-digit tone marking -- a combination neither
real system has on its own. Ten named presets exist for real, attested
combinations (`digraph-style`, `diacritic-style`, `monoletter-style`,
`germanic-doubling-style`, `scholarly-macron-style`, `wade-giles-style`,
`zhuang-style`, `pinyin-style`, `silent-e-style`, `gemination-style`) --
`pinyin-style` and `wade-giles-style` are deliberately two different
presets, since real Pinyin and Wade-Giles are two different, both-real
romanizations of the same language, differing specifically on tone
marking. A matched `--source-language` profile can lean the whole roll
toward its own declared preset (Dutch toward `germanic-doubling-style`,
Mandarin toward `wade-giles-style`, Japanese and Hawaiian toward
`scholarly-macron-style`, Finnish toward `gemination-style`), and the
prompt itself can too, when it explicitly asks for a specific convention
(e.g. "mark tone with a number after each syllable, Wade-Giles
style" -- same `--llm fake`-can't-see-wording caveat as
`--source-language` above). Absent any of that, each axis is rolled
independently rather than picking one of the ten fixed bundles, so
combinations none of them have are freely reachable.

For an unconditional guarantee -- for testing, or when you want a
specific style and nothing else -- eight flags force it outright, the
same "guaranteed, not just likely" spirit as `--tonal` (or `--trait
isolation=1.0`/`--trait altitude=1.0`):

- `--orthography-style NAME` forces one of the ten named presets exactly.
- `--exotic-symbol-style {digraph,diacritic,monoletter}`
- `--vowel-length-style {none,doubling,macron,colon,silent_e}`
- `--short-vowel-doubling` / `--no-short-vowel-doubling`
- `--tone-style {vowel_diacritic,postposed_digit,postposed_letter,unmarked}`
- `--syllable-boundary-marker {none,apostrophe,hyphen}`
- `--consonant-gemination-marked` / `--no-consonant-gemination-marked`
- `--exclude-romanization SPELLING` (repeatable) -- bans a literal latin
  spelling outright, at every priority tier (a matched source language's
  own curated deviation included), falling through to whatever that
  symbol's next candidate spelling would have been instead of leaving it
  unmapped. Unlike the other seven flags above, this doesn't pick a
  *style* axis -- it bans one exact rendering, the same "ban the
  rendering, not the sound" shape `--force-exclude-cluster`/
  `--force-exclude-sound` already give phonology. Useful when a matched
  source language's own authentic convention (e.g. real Korean
  romanization's doubled-letter tense/ejective series, `pp`/`tt`/`kk`)
  isn't the spelling you want for this language specifically:

```bash
conlang generate --prompt "a Korean-accented trading language" --name korean-apostrophe-ejectives \
  --llm fake --source-language Korean --strictness 1.0 \
  --exclude-romanization tt --exclude-romanization pp --exclude-romanization kk
```

falls through past Korean's own `tʼ -> tt` deviation to its contact-table
fallback instead, spelling the same sound `t'` (apostrophe) rather than a
doubled letter.

- `--force-romanization SYMBOL=SPELLING` (repeatable) -- the inverse of
  `--exclude-romanization`: forces one exact `(ipa, latin)` mapping, e.g.
  `--force-romanization "tʰ=th"`. Unlike every other orthography flag
  above, this doesn't ban a candidate and fall through to the next tier --
  it's a direct answer, checked *before* any tier (a matched source
  language's own curated deviation included), for a spelling no named
  style axis could ever reach on its own (e.g. plain ASCII `"th"` for
  aspiration rather than a scheme's own capital-`"H"` digraph or literal
  IPA `"ʰ"` modifier letter):

```bash
conlang generate --prompt "a trading language" --name plain-h-aspiration \
  --llm fake --force-romanization "pʰ=ph" --force-romanization "tʰ=th" --force-romanization "kʰ=kh"
```

`--orthography-style` sets the whole starting point; any of the other
flags then override just that one axis (or, for `--exclude-romanization`/
`--force-romanization`, one specific symbol) on top, so they compose
across different presets:

```bash
conlang generate --prompt "a trading language" --name doubling-with-digits \
  --llm fake --orthography-style germanic-doubling-style --tone-style postposed_digit
```

produces a language with Dutch/German-style vowel-length doubling *and*
Wade-Giles-style postposed-digit tone marking together -- `romanization.yaml`
shows `vowel_length_strategy: doubling`, `short_vowel_consonant_doubling:
true`, and `tone_strategy: postposed_digit` all at once. The same eight
flags work with `--evolve-from` too, as a deliberate, user-triggered
orthography reform mid-evolution (see below).

### Forcing specific phonotactics (`--force-onset-exclude`, `--force-coda-frequency`, `--force-exclude-cluster`, `--force-exclude-sound`, `--force-exclude-vowel`, `--force-nucleus-frequency`)

The above orthography-forcing flags are spelling-layer only -- they never
change which *sounds* occur or where. For a purely creative positional
preference no real source language's own curated data could ever justify
on its own (e.g. "this one uvular stop should never start a syllable, and
should show up noticeably more often at the end of one"), for banning a
specific cluster outright (e.g. "no doubled /p/ or /t/"), or for banning a
sound entirely (e.g. "no ejectives at all"), six more flags force the
underlying phonotactics directly, same "guaranteed, not just likely"
spirit as the orthography flags above:

- `--force-onset-exclude SYMBOL` (repeatable) -- forces a literal IPA
  symbol out of onset position entirely, including as part of any onset
  cluster, not just a single-consonant onset. The symbol can still appear
  in coda position.
- `--force-coda-frequency SYMBOL=MULTIPLIER` (repeatable) -- multiplies
  that symbol's own in-word sampling weight specifically in coda
  position (`1.0` is a no-op, `>1.0` makes it more common there, `<1.0`
  rarer); independent of the symbol's own global `prevalence`.
- `--force-exclude-cluster SYM,SYM[,SYM...]` (repeatable, comma-separated
  IPA symbols) -- bans a specific multi-symbol cluster outright, in
  either onset or coda position, including the same two symbols split
  across a syllable boundary (a coda immediately before a matching
  onset). Unlike `--trait identical_consonant_avoidance=...`, which only
  ever *downweights* a doubled consonant at word-coinage time and never
  forbids it, this is a hard, structural exclusion -- and it isn't
  limited to doubled consonants: any specific cluster, e.g. `s,t`, can be
  banned the same way.
- `--force-exclude-sound SYMBOL` (repeatable) -- removes a literal IPA
  symbol from the consonant inventory entirely, e.g.
  `--force-exclude-sound "tʼ" --force-exclude-sound "pʼ"` to drop two
  specific ejectives while leaving the rest of an ejective series (e.g.
  `kʼ`) untouched. Stronger than `--force-onset-exclude`: the symbol
  never appears in onset *or* coda, never appears in `phonology.yaml`'s
  own consonant list, and is removed even if a seed word's own IPA would
  otherwise force it into the inventory.
- `--force-exclude-vowel SYMBOL` (repeatable) -- the vowel-inventory
  mirror of `--force-exclude-sound`: removes a literal IPA vowel symbol
  from the vowel inventory entirely, e.g. `--force-exclude-vowel "ɔː"` to
  drop a long vowel while keeping its short counterpart.
- `--force-nucleus-frequency SYMBOL=MULTIPLIER` (repeatable) -- the
  nucleus (vowel) mirror of `--force-coda-frequency`: multiplies that
  vowel symbol's own in-word sampling weight (`1.0` is a no-op); useful
  for a purely creative preference like "this one vowel should show up
  noticeably more often than its own base prevalence would otherwise
  give it."

```bash
conlang generate --prompt "a language with one unusual coda-only sound" \
  --name coda-q-demo --llm fake --force-onset-exclude q --force-coda-frequency q=4.0 \
  --force-exclude-cluster p,p --force-exclude-cluster t,t --force-exclude-sound "tʼ" \
  --force-exclude-vowel "ɔː" --force-nucleus-frequency "i=2.0"
```

All six apply after the normal reference-profile-driven phonotactics
roll, so they win outright over it, and all compose with
`--source-language`/`--trait` as usual. They also work with
`--tweak-from --words regenerate` (see below), letting an existing saved
language's own vocabulary be regenerated under the new constraint without
re-rolling its grammar.

### Evolution (`--years`, with or without `--evolve-from`)

`--years` triggers rule-based diachronic sound change, in either of two
modes. The web UI's own dedicated Evolve tab (`POST /api/languages/{slug}/
evolve`) is the equivalent of the `--evolve-from` mode below -- evolving an
already-saved language on its own, separate from Generate's own combined
generate+evolve path -- with all 15 worldbuilding traits available as
overrides there (no allowlist, unlike the Tweak tab's own three), since
evolving never re-rolls grammar typology no matter which trait changes (see
docs/DEFERRED.md ch. 11). `--evolve-from` itself is unchanged by that
addition and remains the CLI's own entry point -- no new top-level `evolve`
command was added, per this project's own CLI discipline.

- **With `--evolve-from NAME`**: evolve an *existing saved language*
  instead of generating fresh -- this is how a real starting vocabulary
  (seeded with `--example`, see above) becomes "Dutch after 200 years of
  English contact":

  ```bash
  conlang generate --name dutch-en200 --evolve-from dutch-base --years 200 \
    --prompt "two hundred years of heavy English contact" --llm fake
  ```

  ```
  Evolved 'dutch-base' -> 'dutch-en200' (dutch-en200) over 200 years.
  consonants: 19 -> 24, vowels: 16 -> 15
  Evolution traits: isolation=+0.26, altitude=+0.01, community_scale=-0.94, ...
    I: noel = noel
    you: paaw = paaw
    he: smaap = smaap
    we: ja = ja
    this: grook -> rook
    that: ho = ho
  Saved to conlangs\dutch-en200
  ```

  `--prompt`/`--source-language` are reinterpreted in this mode: they
  describe the evolution period's own character (steering *how* the base
  language changes), not a fresh language's.

  When the base language's own words were sourced from a real language
  (`--word-strictness`, see above), each printed line also shows that
  word's own real original -- surviving any number of evolution steps,
  not just the one shown here:

  ```bash
  conlang generate --prompt p --name realword-base --seed 3 \
    --source-language Dutch --strictness 1.0 --word-strictness 1.0 --llm fake
  conlang generate --name realword-evolved --evolve-from realword-base \
    --years 300 --seed 1 --prompt "evolution period" --llm fake
  ```

  ```
  Evolved 'realword-base' -> 'realword-evolved' (realword-evolved) over 300 years.
  consonants: 19 -> 25, vowels: 16 -> 16
  Evolution traits: ...
    I: ik -> ik'  (real Dutch ik [ɪk])
    you: jij = jij  (real Dutch jij [jɛi])
    he: hij = hij  (real Dutch hij [hɛi])
    we: wij = wij  (real Dutch wij [wɛi])
    this: dit = dit  (real Dutch dit [dɪt])
    that: dat = dat  (real Dutch dat [dɑt])
  Saved to conlangs\realword-evolved
  ```

  Evolving `realword-evolved` a second time still prints `(real Dutch ik
  [ɪk])` for "I" -- the annotation always names the true original real
  word, not whatever the immediately-preceding saved language's own form
  happened to be.

- **Without `--evolve-from`**: generate a fresh language exactly as
  `--prompt`/`--source-language`/etc. describe, then immediately evolve
  *that* language forward `--years` years before saving -- one step, not
  two separate `generate` calls:

  ```bash
  conlang generate --prompt "a language evolved forward 300 years under heavy contact" \
    --name evolved-fresh --seed 11 --years 300 --llm fake
  ```

  ```
  Generated 'evolved-fresh' (evolved-fresh) -- 399 core words.
  Evolved 300 years after generation.
  Word order: SOV, morphology: isolating, alignment: nominative_accusative, tonal: False
  Orthography: monoletter + short-vowel-doubling
  Traits from prompt: ...
  Saved to conlangs\evolved-fresh
  ```

  Here `--prompt` still classifies the fresh language's own traits as
  usual; the same reading also drives the evolution period's character,
  since there's only one prompt to read from.

### Tweaking (`--tweak-from`/`--words`)

`--tweak-from NAME` re-rolls an *existing* saved language's own phonology
from an edited `--trait`, instead of generating fresh or evolving through
time -- "I'd like to change aesthetic harshness, and then either
regenerate the words or adapt the old ones to the new sounds." Unlike
`--evolve-from`, `--prompt`/`--source-language`/`--seed`/etc. are all
ignored outright (the base language's own already-resolved seed/spec is
reused directly; `--prompt` is still required syntactically, same as
`--evolve-from`, but never read). `--trait` is restricted to the 5 dials
confirmed (by grepping every grammar-adjacent module) to only ever affect
phonology (`altitude`, `aesthetic_harshness`, `phonotactic_restrictiveness`,
`tonal_friendliness`, `tone_sandhi` -- any other name, including the
tempting-sounding `isolation`, is rejected outright rather than silently
also shifting grammar; see `core.traits.PHONOLOGY_ONLY_TRAIT_FIELDS`'s own
docstring for why). `--words` picks what happens to the lexicon:
`regenerate` recoins it fresh against the new phonology, `adapt` re-fits
each existing word's own IPA to the new phonology instead, so it stays
recognizably the same word:

```bash
conlang generate --prompt p --name tweak-base --seed 5 --llm fake --vocabulary-size 10
conlang generate --tweak-from tweak-base --name tweak-regen --words regenerate \
  --trait aesthetic_harshness=0.9 --prompt ignored --llm fake
conlang generate --tweak-from tweak-base --name tweak-adapt --words adapt \
  --trait aesthetic_harshness=0.9 --prompt ignored --llm fake
```

```
Tweaked 'tweak-base' -> 'tweak-regen' (tweak-regen), words: regenerate.
consonants: 21 -> 20, vowels: 13 -> 12
Tweaked traits: aesthetic_harshness=+0.90
  I: Hya -> Ğis
  you: Wi -> Lat
  ...
Saved to conlangs\tweak-regen
```

```
Tweaked 'tweak-base' -> 'tweak-adapt' (tweak-adapt), words: adapt.
consonants: 21 -> 20, vowels: 13 -> 12
Tweaked traits: aesthetic_harshness=+0.90
  I: Hya -> Ḫaya
  you: Wi -> I
  we: Mu = Mu
  ...
Saved to conlangs\tweak-adapt
```

The qualitative difference is visible right in that output: `regenerate`
produces entirely unrelated new words ("Hya" -> "Ğis"), while `adapt`
keeps each word recognizably related to its own previous form (some even
survive unchanged, like "we" above) -- the whole point of the "adapt"
mode, not just a cosmetic difference. `--tweak-from`'s own grammar (word
order, alignment, cases, tenses, ...) is always guaranteed identical to
the base language's; only phonology, romanization, script, and the
lexicon's own concrete spellings change. See `docs/DEFERRED.md`'s
"Tweaking an existing language" chapter for the full design and its
still-open items (a dedicated web UI tab among them).

**Tweaking Roman Orthography instead of phonology**: any of the usual
orthography-forcing flags (`--orthography-style`, `--exotic-symbol-style`,
`--vowel-length-style`, `--syllable-boundary-marker`,
`--short-vowel-doubling`, `--consonant-gemination-marked`) combined with
`--tweak-from` re-derives just the romanization scheme and every word's own
spelling -- phonology, grammar, and every word's own IPA stay byte-identical.
A separate axis from the phonology tweak above: `--words`/`--trait` are
ignored when any orthography flag is set (the two can't be combined in one
call; see `generation.generator.regenerate_orthography`'s own docstring):

```bash
conlang generate --tweak-from tweak-base --name tweak-ortho \
  --orthography-style wade-giles-style --prompt ignored --llm fake
```

```
Tweaked 'tweak-base' -> 'tweak-ortho' (tweak-ortho), orthography only.
consonants: 19 -> 19, vowels: 13 -> 13
  I: Zal -> zal1
  you: Raw -> raw3
  he: Ma -> ma5
  we: Zir -> zir3
  this: Na -> na3
  that: Se -> se4
Saved to conlangs\tweak-ortho
```

(This particular base language is tonal, so forcing Wade-Giles-style
here visibly moves its own tone marking from an inline diacritic to a
postposed digit -- a real, substantive change under "orthography only"
even though the sounds themselves never moved.)

**Tweaking the invented script instead of phonology**: one or more
`--script-trait NAME=VALUE` flags combined with `--tweak-from` re-rolls just
the invented script (requires the base language to actually have one --
`generate --own-script yes` first) -- phonology, grammar, romanization, and
every word's own IPA/spelling all stay byte-identical. A third axis,
checked after orthography (which still wins if both are set in one call)
and before `--trait`/`--words`: unlike those, this needs no LLM call at all
(script generation is 100% procedural), and the addressable, per-stroke
seeding the stroke-generation redesign introduced means a small trait nudge
redraws only the strokes whose own inputs actually changed, not the whole
glyph set from scratch:

```bash
conlang generate --prompt p --name tweak-base --seed 5 --llm fake \
  --vocabulary-size 10 --own-script yes
conlang generate --tweak-from tweak-base --name tweak-script --prompt ignored \
  --llm fake --script-trait stroke_continuity=1.0 --script-trait complexity=1.0
```

```
Tweaked 'tweak-base' -> 'tweak-script' (tweak-script), script only.
Tweaked script traits: stroke_continuity=+1.00, complexity=+1.00
  /t/: 4 straight lines -> 6 straight lines
  /k/: 4 straight lines -> 6 straight lines
  /ʔ/: 4 straight lines -> 6 straight lines
  /n/: 4 straight lines -> 6 straight lines
  /m/: 4 straight lines -> 6 straight lines
  /p/: 4 straight lines -> 6 straight lines
Saved to conlangs\tweak-script
```

The web UI's own Tweak tab has a matching "Invented Script (separate axis)"
section, pre-filled with the picked language's current dial readings --
"Preview Tweak" there renders the tweaked script's real glyphs live (an
inline `@font-face` built from the preview response itself), no save
required to see whether a trait nudge actually looks right.

**Tweaking romanization-mapping strictness instead of phonology**:
`--romanization-strictness VALUE` combined with `--tweak-from` re-rolls
just the romanization scheme (roadmap section 7, `docs/ROADMAP.md`) --
phonology, grammar, script, and the core lexicon's own chosen words/IPA
all stay byte-identical, unconditionally (this re-derives only the
romanization scheme and re-spells the existing lexicon directly, the same
way orthography-tweaking below does, so it never re-rolls grammar at all
-- unlike comparing two independent *fresh* generations, see that
section's note). A fourth axis, checked after orthography/script (which
still win if either is also set) and before `--trait`/`--words`:

```bash
conlang generate --tweak-from tweak-base --name tweak-romstrict \
  --romanization-strictness 1.0 --prompt ignored --llm fake
```

```
Tweaked 'tweak-base' -> 'tweak-romstrict' (tweak-romstrict), romanization only.
consonants: 19 -> 19, vowels: 13 -> 13
  ...
Saved to conlangs\tweak-romstrict
```

**Spelling-pronunciation drift** (low `orality_literacy`, a long enough
time depth) can also reassign a letter's own conventional reading with no
formal spelling reform -- the written form itself never changes, only
which sound it's understood to represent going forward:

```bash
conlang generate --prompt p --name drift-base --seed 2 --llm fake
conlang generate --name drift-evolved --evolve-from drift-base --years 300 \
  --seed 2 --prompt p --trait orality_literacy=-0.95 --llm fake
```

No CLI flag prints the romanization scheme's own rules directly, but
inspecting both saved languages' own `romanization.rules` confirms the
letter "k" -- which spelled /k/ in `drift-base` -- now spells the ejective
/kʼ/ in `drift-evolved`, with no reform having touched either symbol's own
grapheme.

An *existing* word whose own sound didn't move keeps its own old spelling
through this -- it's not swept into the new convention, only future
coinages are. The CLI's own evolve-print can't show this distinctly from
an ordinary unchanged word (both print with `=`), but the entry's own
`notes` field does: here, "I" (`gaì`) stays spelled exactly `gaì` and is
tagged `orthography: pre-drift`, since the vowel it uses just received a
drifted-in alternative spelling this run -- its own sound never moved, so
it keeps its historical spelling rather than possibly rendering with the
new alternative.

**Palatalization now has two real outcomes**, not just one: most of the
time a plain stop before a front vowel becomes an affricate (`tʃ`/`dʒ`,
Italian-like), but about a third of the time it goes one step further to a
plain sibilant (`s`/`z`, French/Latin-American-Spanish-like):

```bash
conlang generate --name pal-test-3 --evolve-from drift2-base --years 300 \
  --seed 3 --prompt p --trait altitude=0 --trait contact_intensity=-0.3 --llm fake
```

Inspecting `pal-test-3`'s own `phonology.consonants` (against `drift2-base`'s)
shows `z` newly present alongside the usual `tʃ`/`dʒ` -- the sibilant
outcome actually firing, not just the affricate.

**Reading drift can also split by context now**, instead of always moving a
grapheme wholesale: a drifting *consonant* can keep its own old meaning
everywhere *and* gain a second meaning specifically before a front vowel --
the real Latin "c" shape (still /k/ before a back vowel, /s/ before a front
one), via `--llm fake`'s own deterministic hashing at
`--prompt p --trait orality_literacy=-0.95 --years 300 --seed 4` evolving
`drift2-base`: inspecting the saved language's own `romanization.rules`
shows the grapheme "k" with three rules -- unconditioned for both `/k/` and
`/kʼ/`, *and* a third, conditioned one (`following=("front_vowel",)`) now
also spelling `/g/` specifically before a front vowel, while `/g/` keeps a
separate, unconditioned spelling of its own everywhere else. (Exact rule
sets are sensitive to every other trait dimension too, which `--llm fake`
hashes from the prompt string -- the inspection method, not a specific
CLI-reproducible rule table, is the durable thing to rely on here.)

Leaving `--years` blank uses the time depth the prompt itself implies
(e.g. "evolved forward 200 years"); `--years 0` with `--evolve-from`
evolves nothing (a no-op round trip, useful for testing).

`--llm fake`'s prompt hashing means the trait line in either mode isn't
actually reacting to the prompt's own wording -- same caveat as always,
worse in `--evolve-from` mode since two different prompt strings (base vs.
evolved) get unrelated hash noise; use `--llm anthropic`, or construct a
`TraitProfile` directly in Python, for a real side-by-side comparison at a
fixed trait profile across several `--years` values.

**`contact_intensity` (not `--strictness`) drives this during evolution --
changed, see `docs/DEFERRED.md` ch. 13.** `--strictness`/`source_language_
strictness` used to double as evolution's own "how closely does the
inventory stick to the lineage" dial too; direct user request ("sound
strictness should be removed from evolution -- that belongs in generating
languages inspired by a language") moved this to `contact_intensity`
instead, read throughout `sound_change.py`'s evolution mechanics (phoneme-
inventory gain/loss, lexical-replacement rate, orthography reform/drift
speed, native-word accent fidelity, tonal detonalization chance) -- gaining
a sound stays possible even under heavy contact (damped, never blocked),
while losing one is an independent, bounded, at-most-one-symbol-per-run
event. `--strictness`/`--source-language` still work exactly as before for
*fresh* generation (`dutch-base-strict` below), and still set the blend
weight for grading reference languages on worldbuilding traits (ch. 11);
only evolution's own inventory/orthography mechanics switched dials. The
web UI's own Evolve tab derives `contact_intensity` automatically from its
own per-source-language "intensity" fields (capped at a combined 1.0); the
CLI has no equivalent convenience yet -- set it directly with `--trait
contact_intensity=X`. Same base language, same seed, evolved 500 years two
different ways:

```bash
conlang generate --name dutch-base-strict --prompt p --source-language Dutch --strictness 1.0 --seed 1 --llm fake
conlang generate --name dutch-evolved-strict --evolve-from dutch-base-strict \
  --years 500 --source-language Dutch --trait contact_intensity=1.0 --seed 5 --prompt p --llm fake
conlang generate --name dutch-evolved-loose --evolve-from dutch-base-strict \
  --years 500 --trait contact_intensity=0.0 --seed 5 --prompt p --llm fake
```

```
Evolved 'dutch-base-strict' -> 'dutch-evolved-strict' (dutch-evolved-strict) over 500 years.
consonants: 19 -> 19, vowels: 16 -> 14
...
Evolved 'dutch-base-strict' -> 'dutch-evolved-loose' (dutch-evolved-loose) over 500 years.
consonants: 19 -> 24, vowels: 16 -> 13
...
```

At `contact_intensity=1.0` the inventory stays close to its original size
(a small bounded loss, no net foreign gain); at `contact_intensity=0.0` the
same 500 years under the same underlying sound-change rolls lets the
inventory balloon with contact-driven gains instead.

Two kinds of change run, independently gated: six gradient, per-position
**segmental** rules (cluster simplification, lenition, final devoicing,
palatalization, vowel reduction, ejective drift), each scaling from the
world-typical base rate toward -- never reaching -- certainty as `years`
grows, so small `--years` stays close to the original and large `--years`
drifts further, never becoming unrecognizable instantly; and, for a
tonal language, up to one **tone-system-level** change per run
(detonalization, a tone merger, a tone split, sandhi lexicalization, or --
for a currently non-tonal language -- tonogenesis), each its own
whole-language roll rather than a per-position rate, since tone
contrastiveness is systemic (see `generation/sound_change.py`'s own
`_evolve_tone_system` docstring for the real linguistic anchor behind
each). `contact_intensity` scales the simplification-leaning segmental
rules and accelerates detonalization; `altitude` scales ejective drift's
rate upward while positive `contact_intensity` additionally suppresses it
directly (heavy sustained contact keeps ejectives unlikely regardless of
time depth, not just slower to appear). Grammar is carried over from the
base language unchanged; the tone *system* is not, and may end up
enabled, disabled, or with a different level/sandhi inventory than it
started with.

Orthography evolves through two independent mechanisms, not just re-derived
from the changed IPA. A word may be **replaced** outright -- borrowed from a
`--source-language`'s own phoneme pool and spelling conventions if one is
set, otherwise coined natively -- at a rate that also depends on the word's
part of speech (pronouns/numerals resist replacement far longer than nouns,
which resist longer than verbs/adjectives -- a rough glottochronological
stability ranking, `lexicon_gen.STABILITY_TIER`). Every other word's
spelling comes from one evolved romanization scheme, decided per *symbol*
(not per word, so two words sharing a symbol always agree): each symbol is
either **frozen** (kept exactly as it was, even though the sound changed --
more likely the more literate/standardized the evolution period was
described as) or **reformed** (regenerated, inheriting the base scheme's
own rules for symbols that survive but a fresh style/reference lookup for
new ones) -- reform is deliberately rare by default (anchored to how
infrequent real spelling reforms are, e.g. Dutch's own 1804/1863/1946/1996/
2005), then **orthography-only drift** (dropped diacritics/ejective marks)
may simplify the result further, independent of any sound change. A word
whose sound didn't change at all this run keeps its *own* stored spelling
verbatim rather than being reconstructed through the scheme, preserving
any exception it carries.

A romanization rule can also be conditioned on syllable structure (open vs.
closed), for real orthographies that spell the same vowel differently
depending on it -- e.g. Dutch marks vowel length by doubling only in a
closed syllable ("vuur" /vy:r/ vs. "vuren" /'vy:rən/, `uu` vs. `u`); this
applies to both fresh generation's `--source-language` bias and evolution.
See `core/romanization.py`, `generation/sound_change.py`, and
`generation/romanization_gen.py`'s module docstrings for the full rule
list, rate model, and rationale.

`--pregenerate-audio {none,espeak,sapi,piper,auto}` (default `none`)
eagerly synthesizes and caches every word's own pronunciation right after
generating, instead of waiting for the first real `pronounce`/`translate`
request to pay that cost -- an explicit opt-in, never automatic:

```bash
conlang generate --prompt "isolated mountain language, tonal" --name test-lang \
  --seed 42 --trait isolation=1.0 --trait altitude=1.0 --tonal --llm fake --pregenerate-audio espeak
```

```
Generated 'test-lang' (test-lang) -- 400 core words.
...
Pre-generating audio for 400 words via espeak...
  ...25/400
  ...50/400
  ...
  ...400/400
Pre-generated audio for 400/400 words via espeak.
Saved to .../conlangs/test-lang
```

`espeak` is fast (measured ~60ms/word). `sapi` used to pay a fresh
PowerShell+.NET startup cost on *every single word* (~3.7s/word, tens of
minutes for a full vocabulary) -- fixed by `speech/sapi_worker.
py::SapiWorker`, one persistent process shared across the whole lexicon
instead of one per word (confirmed: the same 400-word vocabulary now
takes ~2.7s total via `sapi`, not tens of minutes). `piper` (a free,
local neural voice -- see "Setting up Piper" below) similarly pays one
real ~2.2-2.4s voice-load cost, shared once across the whole lexicon the
same way, not per word. `auto` shares whichever of these costs its own
per-word choices actually touch. The web UI's own `/api/generate`
accepts all these values too, not just `none`/`espeak` -- and the
Generate tab's own "Pre-generate audio" dropdown offers `sapi`/`piper`/
`auto` directly too, not just through the CLI. A progress line still
prints every 25 words so a run doesn't look hung if the backend
genuinely is slow for some other reason; Ctrl+C is safe, the language
itself is already saved by the time pre-generation starts.

The one place this fix *doesn't* reach is a single CLI `pronounce
--tts sapi`/`piper`/`auto` call on its own -- each CLI invocation is a
fresh OS process that exits right after, so there's no second word for
a persistent worker/loaded voice to amortize its own startup cost
against. That one case stays at the original per-engine cost,
documented in `docs/LIMITATIONS.md`.

### Setting up Piper

`piper` needs two one-time steps before it reports itself available
(the same "external tool, not installed by default" contract
eSpeak-ng/SAPI already have -- no auto-install, no auto-download):

```bash
uv sync --group piper
uv run python -m piper.download_voices en_US-lessac-medium --download-dir .cache/piper_voices
```

`piper-tts` (the Python package) is GPL-3.0 licensed; the
`en_US-lessac-medium` voice model itself is MIT licensed. Both are
optional -- nothing elsewhere in this project depends on `piper` being
installed. Only this one voice is supported; synthesis bypasses Piper's
own text/espeak-ng frontend entirely, converting this project's own IPA
directly into the voice's own phoneme IDs instead (see
`speech/ipa_to_piper.py`). Piper has no tone/pitch mechanism at all, so
a tonal word is still spoken, just toneless -- the same honest
limitation SAPI already has.

## `conlang translate`

Translate text to or from a generated language.

```bash
conlang translate "the mountain is high" --lang test-lang --to conlang --llm fake
```

```
twiza kiggx chmixp'ii:ait dkhehat.
IPA: /twìa kɪ́ɢ ˈtʃmípʼɯːait dχə̂a/
(pattern: llm-plan)
```

```bash
conlang translate "twiza kiggx chmixp'ii:ait dkhehat." --lang test-lang --to english --llm fake
```

```
mountain is high.
(pattern: llm-plan)
```

An English sentence with a word outside the core vocabulary triggers word
coinage, which is saved back to the language automatically:

```bash
conlang translate "I see the boat" --lang test-lang --to conlang --llm fake
```

```
nimtz lizmafakay twiza lil'jhah.
IPA: /nɪ̀mt lìmaˈfakaj twìa ˈlīlʔhâ/
Coined 1 new word(s): lil'jhah
(pattern: llm-plan)
Glosses: nimtz(I) lizmafakay(see) twiza(the) lil'jhah.(boat*)
```

`translate` (conlang direction only) may also print one `Warning: ...` line
per issue it noticed but didn't treat as an error -- a real LLM plan possibly
dropping an input content word entirely, or coining a brand-new word for a
token it never recognized as a real word (`pos` missing or unrecognized in
its own plan JSON). Both are heuristics, not guarantees, and neither blocks
or changes the translation itself -- see `TranslationResult.warnings`'s own
docstring in `translation/translator.py`. Live-verified against the real
Anthropic backend (`--llm anthropic`): the original bug report "My friend, I
think you are really dumb. Just piss off. You are a lkdjhr" now prints
`Warning: possibly dropped: "really" (no matching word found in the
translated plan)` and the same for `"just"` -- both genuinely-dropped
intensifiers -- alongside a 13-word rendered output for the 14-word input,
no longer suspiciously short.

The `Glosses:` line (conlang direction only -- absent from an `english`
decode, since there's no equivalent per-word alignment there, see below)
is the CLI's own view of `TranslationResult.tokens`: `word(gloss)` for
every word the renderer resolved to a real lexicon entry, a trailing `*`
marking one coined during *this* call, and a bare particle (no entry at
all -- an article-less language's question particle, say) printed
undecorated with no parentheses. The web UI's Translate tab shows the
same data as a hover/click tooltip per word instead, with a coined word
visually underlined in the accent color.

On-the-fly coinage also consults word strictness (`--word-strictness`, see
`generate` above) and syllable splicing (`--syllable-splice-rate`/
`--syllable-splice-deviation-rate`, see `generate` above) the same way the
pregenerated core vocabulary already does: a word outside the *generated*
vocabulary (narrower than the full ~496-gloss core-meanings list whenever
`--vocabulary-size` is below it, the default) gets the same chance of
being a real word from the matched source language, or a spliced one,
instead of an invented one. Verified on `word-strict-demo`
(`--source-language Dutch --strictness 1.0 --word-strictness 1.0`, "king"
excluded from its own generated vocabulary):

```bash
conlang translate "I see the king" --lang word-strict-demo --to conlang --llm fake
```

```
zieniekon le hakoning.
IPA: /ˈzinikɔn lɛ ˈhakonɪŋ/
Coined 1 new word(s): koning
(pattern: llm-plan)
```

"koning" is the real Dutch word for "king" (inspecting the saved lexicon
shows `notes: 'real word: Dutch'`). The same translation on a `--word-
strictness 0.0` language coins an ordinary invented word instead (e.g.
"gieltte"). This only ever reaches a real word for a gloss the curated
lexicon happens to cover; anything else either costs one extra LLM call
(not batched the way generation's own gap-filling is) or falls back to
inventing, same as before this feature existed.

`--to` is `conlang` (default) or `english`. An LLM call
(`translation/sentence_planner.py`) drafts the sentence's own
*structure* first -- word order, which arguments get case-marked,
whether an article/copula/negation/conjunction appears, what tense/
agreement a finite verb takes -- never a word's actual spelling or
phonology; that structural plan is then rendered entirely through this
project's own existing, deterministic word-lookup/coinage and
inflection machinery. `(pattern: llm-plan)` always prints that label
now (translation used to recognize a small fixed set of sentence
shapes; it doesn't anymore -- the LLM-drafted plan can produce
genuinely arbitrary structure). `--llm fake` still produces a real,
grammar-shaped plan deterministically (not just a word-for-word
fallback), but -- same caveat as `generate`'s own prompt handling --
isn't actually reacting to the English wording itself; use `--llm
anthropic` for that.

Text is split into sentences (on `.`, `!`, `?`) and each is planned and
rendered on its own. The sentence's mood comes from the planner (with a
real LLM it reads the wording; `--llm fake` goes by the final punctuation and
a few heuristics): a plural noun takes the language's own plural suffix, an
imperative verb takes its own imperative suffix (no tense/agreement), a yes/no
question gets the language's free question particle (sentence-final, or
sentence-initial in verb-initial languages), and a wh-question keeps its
own question word and takes no particle. Every generated language now has a
plural suffix, an imperative suffix and a question particle (older saved
languages lack them and leave nouns/verbs unmarked). Subordinate clauses ("I see that you see the river", "... because ...",
relative clauses with a real LLM) are nested in the plan and rendered in
place, with the linking word ("that", "because", ...) coined like any
particle and placed after its clause in verb-final languages and before it
elsewhere. Each sentence also gets a terminal punctuation mark of its
own -- a period, question mark or exclamation mark matching its mood --
per this language's own `RomanizationScheme.punctuation_style` (most
languages: `standard`; a small illustrative fraction: `none`, no mark at
all). Verified with `--llm fake` on a language generated with `--seed 3
--prompt "a plain language"`:

```bash
conlang translate "I see the mountains." --lang t1 --to conlang --llm fake
conlang translate "Do you see the mountain?" --lang t1 --to conlang --llm fake
conlang translate "Go home!" --lang t1 --to conlang --llm fake
```

```
bsaw uu:m bigyaiwin vasauminayaiw.
ma uu:m bigyain vasauminanaiw pvi?
bitnaplup'uin payuy!
```

(Here `pvi` is the question particle, and the `-aiw`-style ending on
`vasauminayaiw` is plural on top of the object case.) Translating back marks
them: `conlang translate "ma uu:m bigyain vasauminanaiw pvi?" --lang t1 --to english`
gives `you mountain see?`, and `"bitnaplup'uin payuy!"` gives `home go!`.

A language whose own `punctuation_style` rolled `none` (an illustrative
minority -- most roll `standard`, as above) gets no terminal mark at all,
regardless of mood. Verified with `--seed 1 --prompt "a plain language"`:

```bash
conlang translate "I see the mountain." --lang no-punct --to conlang --llm fake
```

```
key lu tne'ai 'anmgyunee'
IPA: /kəj lu tnəˈʔai ʔãmgjuˈnəəʔ/
(pattern: llm-plan)
```

```bash
conlang translate "I see that you see the river." --lang t1 --to conlang --llm fake
```

```
bsaw vasaum ma gam dia vasauminan tu
```

(`tu` is the coined `that`, sentence-final because `t1` is SOV. The `--llm fake`
planner nests a clause after `that`/`because`/`if`/`when`/`although`/`while`
only, and treats the main clause simply; a real LLM handles relative clauses
too.)

Verbs also carry **aspect** and a **verbal mood**, each its own system
separate from tense. Every generated language rolls its own aspect system
(none, two-way perfective/imperfective, or four-way perfective/progressive/
perfect/habitual) and its own verbal moods (none, just irrealis, or
subjunctive/conditional/potential); the imperative is a separate sentence
mood (above). The planner maps the English wording to the closest label the
language has ("is seeing" -> progressive, or imperfective in a two-way
system; "has seen" -> perfect, or perfective; "would see" -> conditional, or
irrealis), and a language with no such label leaves the verb unmarked. Tense
and aspect are independent ("was seeing" is past + progressive). Verified
with `--llm fake` on a language generated with `--seed 12 --prompt "x"` (a
two-way aspect system, irrealis only):

```bash
conlang translate "I see the river." --lang t2 --to conlang --llm fake
conlang translate "I am seeing the river." --lang t2 --to conlang --llm fake
conlang translate "I would see the river." --lang t2 --to conlang --llm fake
```

```
mu1 tfi1niri knal3 mun3lu1min
mu1 tfi1noiri knal3 mun3lu1min
mu1 tfi1nira'i knal3 mun3lu1min
```

Translating the verb forms back gives `I is seeing river` and `I might see
river` (the plain, fake-LLM draft; a real LLM turns the annotations into
fluent English).

**Deontic modality.** Independent of which mood tier (if any) a language
rolled, it separately has a ~40% chance of also marking **obligation**
("must"/"should") with its own `obligative` mood label -- realized as an
ordinary verb suffix, or via a periphrastic auxiliary, exactly like any
other mood. Verified with `--llm fake` on `--seed 10 --prompt "a plain
language"` (an affixal `obligative`, no periphrastic auxiliary involved):

```bash
conlang translate "He sleeps." --lang oblig-test --to conlang --llm fake
conlang translate "He must sleep." --lang oblig-test --to conlang --llm fake
```

```
ʦamë kumëuo
ʦamë kumëuĩao
```

The verb takes a distinct suffix (`kumëuo` -> `kumëuĩao`); translating it
back gives `he must sleep`.

**Negative verbs (Finnish/Samoyedic-style).** Independent of particle/
affix/both, a language has a ~15% chance of instead using a dedicated
**negative verb**: a separate word that carries subject agreement, while
the main verb takes an invariant `connegative` stem instead of its usual
tense/aspect/mood/agreement. Verified with `--llm fake` on `--seed 19
--prompt "a plain language"`:

```bash
conlang translate "He sleeps." --lang negverb-test --to conlang --llm fake
conlang translate "He does not sleep." --lang negverb-test --to conlang --llm fake
conlang translate "I do not sleep." --lang negverb-test --to conlang --llm fake
```

```
k̓ěm wũrãyu
k̓ěm rěṅu’ wũrun
wom rěṅom wũrun
```

The main verb's own form changes (`wũrãyu` -> `wũrun`, the connegative
suffix), and the new negative-verb word itself (`rěṅu’`/`rěṅom`) agrees
with the subject -- a different form for "he" than for "I". Translating
either sentence back gives `he not sleep`/`I not sleep`.

**Noun classes and agreement.** Every language rolls a noun-class system
(none, masculine/feminine, masculine/feminine/neuter, animate/inanimate, or
human/animal/plant/thing) and whether its verb also agrees with the object.
A noun's class is worked out from its English lemma (natural gender and
animacy first, otherwise a stable hash) and shows only through agreement:
the article agrees with the next noun, an adjective with its noun (or, as a
predicate, the sentence's subject), a verb with a noun subject (person
agreement stays for pronouns), and, where the language has object agreement,
with its object (by person for a pronoun, by class for a noun). Verified with
`--llm fake` on a language generated with `--seed 3 --prompt p` (SOV, an
animate/inanimate system, articles, and object agreement):

```bash
conlang translate "the dog sees the river" --lang t3 --to conlang --llm fake
conlang translate "I see the dog" --lang t3 --to conlang --llm fake
conlang translate "I see the river" --lang t3 --to conlang --llm fake
```

```
swisu:k pnait swisums lignasa skutusbusalach
mipap swisu:k pnaita skutusbusu-iwg
mipap swisums lignasa skutusbusu-ach
```

The article is `swisu:k` before the animate `dog` and `swisums` before the
inanimate `river`, and the last word is the verb: its ending changes with the
subject's class in the first sentence and with the object's class in the other
two (`-iwg` after an animate object, `-ach` after an inanimate one).
Translating back drops the articles and reads the verb.

**Noun-phrase features.** Every language also rolls: an optional **dual**
number beside the plural; whether a noun after a numeral above "one" keeps its
plural; whether demonstratives (this/that) come before or after their noun
(and agree with its class); an optional **indefinite article** ("a"); and how
**possession** is marked -- the genitive case when the language has one,
otherwise a free particle after the possessor, a suffix on the possessed noun,
or nothing at all. Adposition order follows the word order (postpositions in
object-before-verb languages) and is passed to the planner. Verified with
`--llm fake` on `--seed 7 --prompt p` (SOV, particle possession, a dual,
singular after numerals) and `--seed 11` (SVO, possessed-noun suffix):

```bash
conlang translate "I see my river." --lang t4 --to conlang --llm fake
conlang translate "I see two rivers." --lang t4 --to conlang --llm fake
conlang translate "I see my river." --lang t5 --to conlang --llm fake
```

```
skè skè nu phuzó nǐ-i-akhes
skè tà phuzó nǐ-i-akhes
ṅɔ̄̄ tʰīnaṅiroṅoň ṅɔ̄̄ nʲōni
```

In the first, `nu` is the possessive particle after the possessor `skè`; in the
second, `phuzó` stays singular after the numeral `tà` because this language
does not pluralize after numerals; in the third, the possessed noun `nʲōn`
takes the suffix `-i`. Translating back marks a particle as `of` and a suffixed
noun as possessed. A demonstrative or article that has no matching word in
the language is coined on first use, like any word.

**Voice.** Every language rolls a voice system beyond the active: none, or a
passive (optionally with a causative) in a nominative-accusative language; or
an antipassive (optionally with a causative or a passive) in an
ergative-absolutive one. A voice is a verb suffix; the planner also
reassigns the arguments -- in a passive the patient is the subject with no
object case and the agent, if stated, follows or precedes "by" (per the
language's adposition order); in an antipassive the agent is a plain
absolutive subject; in a causative the causee becomes the object. A
language lacking the needed voice gets an ordinary active rewording. Verified
with `--llm fake` on `--seed 6 --prompt p` (SVO, passive and causative):

```bash
conlang translate "The dog sees the river." --lang t6 --to conlang --llm fake
conlang translate "The river is seen by the dog." --lang t6 --to conlang --llm fake
conlang translate "I made the dog see the river." --lang t6 --to conlang --llm fake
```

```
fan fusevo yutu
yut fuseevo taw' fan
da'a fusovepid fanu yut
```

In the passive the verb takes its voice suffix (`fusevo` -> `fuseevo`), the
patient `yut` moves to subject position without the object marker `-u`, and
`taw'` is "by". Translating the passive back gives `river is seen by dog`.
(`--llm fake` recognizes a passive only with an irregular participle or a
"by" phrase, and a causative only as "make X do Y"; a real LLM handles the
rest, including antipassives, which the fake planner never produces.)

**Existentials and possession clauses.** Every language chooses how to say
"there is X" -- X plus the copula (or just X where there is no overt copula),
or X plus a dedicated verb "exist" -- and how to say "A has B" -- the
transitive verb "have", or, with no verb "have", A first (in the dative if the
language has one, otherwise possessor-marked) followed by the existential
construction with B as its subject. The planner is told the language's own
strategy and writes the plan accordingly (never a slot for "there"), and the
English direction is told how to read the pattern back. Verified with
`--llm fake`: `--seed 2` is a copula + "have" language (SVO), `--seed 8` an
"exist" verb + dative-possessor language (SVO, dative case):

```bash
conlang translate "There is a dog." --lang t8 --to conlang --llm fake
conlang translate "I have a dog." --lang t8 --to conlang --llm fake
conlang translate "There is a dog." --lang t7 --to conlang --llm fake
conlang translate "I have a dog." --lang t7 --to conlang --llm fake
```

```
ts'sēi fyaě kỉkngẻeaa
gaì khîee ts'sēi fyaěu
na2pzu5zai te'3 ha2xo5goet
mi4ha na2pzu5zai te'3 ha2xo5goet
```

In `t8` the noun `fyaě` takes the copula `kỉkngẻeaa` for "there is", and "I
have a dog" uses the verb `khîee` with an object-marked `fyaěu`. In `t7`
"there is" is the verb `ha2xo5goet` ("exist"), and "I have a dog" is the same
construction with the possessor `mi4ha` (dative "I") in front and no verb
"have" at all. A question ("Is there a river?") gets the language's question
particle as usual. (`--llm fake` recognizes "there is/are/was X", "is there
X?", "there is no X" and, in dative-possessor languages, "A has/had B".)

**Comparatives and superlatives.** Every language decides how to mark the
comparative ("bigger") and the superlative ("biggest") -- each independently a
suffix on the adjective or a separate word ("more"/"most") -- and how to mark
the standard of comparison ("than Y"): a word "than" beside the standard (in
the language's adposition order), the standard in an oblique case (no extra
word), or a verb "exceed" with the standard as its object. The planner is told
the language's own choices; the English direction is given them too. Verified
with `--llm fake`: `--seed 2` (comparative and superlative suffixes, standard in
the dative case) and `--seed 6` (words "more"/"most" and a particle "than", no
overt copula):

```bash
conlang translate "The dog is bigger than the cat." --lang t9 --to conlang --llm fake
conlang translate "The dog is the biggest." --lang t9 --to conlang --llm fake
conlang translate "The dog is bigger than the cat." --lang t10 --to conlang --llm fake
conlang translate "The dog is the biggest." --lang t10 --to conlang --llm fake
```

```
sīi fyaě kỉkngẻeaa mbnaèaai sīoi knaỉa
sīi fyaě kỉkngẻeaa mbnaèii
fan hanv dudatyaum nuw la
fan 'us dudatyaum
```

In `t9` the adjective `mbnaè-` takes `-aai` (comparative) or `-ii` (superlative)
and the cat `knaỉa` is in the dative with its own agreeing article; in `t10`
the same sentence is `dog more big than cat` (`hanv` = "more", `nuw` = "than")
and the superlative is `dog most big` (`'us` = "most"). Translating
`t9`'s superlative back gives `dog is most big` (the plain draft; a real LLM
smooths it into "the dog is the biggest"). `--llm fake` plans only the
"X is [more/-er/most/-est] Adj [than Y]" shape from a small list of known
adjectives; a real LLM handles the rest.

**Classifiers.** A language may use numeral classifiers (12% of the time, 45%
when it is isolating): a classifier word, chosen by the noun's meaning (human,
animal, long, flat, round, general), follows a numeral or demonstrative before
its noun, and the noun stays singular after a numeral. The renderer adds the
classifier itself (the planner is told not to); each category's classifier is an
ordinary lexicon word coined on first use, and it is dropped when translating
back to English. Verified with `--llm fake` on `--seed 4 --prompt p` (SVO,
isolating, classifiers):

```bash
conlang translate "I see two dogs." --lang t11 --to conlang --llm fake
conlang translate "I see two rivers." --lang t11 --to conlang --llm fake
```

```
mudz ngazkhejshiaash pngu'j fngux lizmij
mudz ngazkhejshiaash pngu'j pigx dejtslanz
```

The numeral `pngu'j` ("two") is followed by `fngux` (animal classifier) before
`lizmij` (dog), and by `pigx` (long-thing classifier) before `dejtslanz`
(river). Translating the second back gives `I see two river`.

Classifier languages vary: each has classifiers for its own subset of twelve
noun categories (human, animal, long, flat, round, plant, container,
building, vehicle, tool, food, plus a general one that takes any noun whose
category the language lacks); a quarter put the numeral and classifier after
the noun (noun-numeral-classifier, as in Thai) instead of before it; and most
(80%) also use a classifier after a demonstrative.

**Pronoun system.** Beyond the core I/you/he/we, every language always has
`you-plural` and `they`, and rolls: an inclusive/exclusive split of "we" (15%),
a separate `she` and `it` instead of one third person (35%), a polite
`you-polite` (15%, more likely with a high `social_hierarchy` trait), and
**pro-drop** (35%, only if the four person suffixes on the verb are distinct):
the subject pronoun is omitted when the verb's agreement names the person.
The planner is given the language's pronoun glosses and how to map English
pronouns onto them; plural and polite pronouns agree like their singular person
and `they` like `he`. New pronouns are coined on first use, read back as e.g.
`you (plural)`, and a dropped subject is read back from the verb's agreement.
Verified with `--llm fake` on `--seed 6 --prompt p` (separate `she`/`it`, pro-drop):

```bash
conlang translate "I see the river." --lang t12 --to conlang --llm fake
conlang translate "She sees the river." --lang t12 --to conlang --llm fake
conlang translate "You see the river." --lang t12 --to conlang --llm fake
```

```
fusevid yutu
fusevan yutu
fusevad yutu
```

No pronoun is written: the verb `fusev-` ends in `-id` (I), `-an` (she) or `-ad`
(you), and `yutu` is the object. Translating the last back gives `you see
river`. (The fake planner maps she/it/they/me/him/us/them and, with a language
that has one, `you-polite` after a cue word like "sir"; a real LLM decides
politeness and clusivity from context.)

**Reflexives, reciprocals, possessive pronouns, verb number and politeness,
object pro-drop.** Every language also chooses:

- how to say "himself" and "each other": a word (`self`, `each-other`, an
  object pronoun), a suffix on the verb (a `reflexive`/`reciprocal` voice, no
  object), or just an ordinary pronoun;
- how to say "my/your/his...": the personal pronoun plus the language's
  possession marking (as before), a possessive word per person
  (`possessive-I`, `possessive-you`... agreeing with the noun's class), or a
  person suffix on the possessed noun;
- whether the verb marks a plural subject (25%) and, in a language with a
  polite "you", a polite subject (60% of those) with a suffix of its own;
- whether an object pronoun is omitted when the verb's object agreement names
  it (only where the verb agrees with objects by person).

The planner is told each choice; the English direction reads them back
(`oneself`, `each other`, `my`, `possessed by: I`, `subject: plural`,
`polite`, and a dropped object such as `him`). Verified with `--llm fake`:
`--seed 7 --prompt p` (SVO; reflexive suffix, reciprocal word, possessive
words, verb number) and `--seed 3` (SVO; reflexive word, possessive person
suffix, object pro-drop):

```bash
conlang translate "He sees the dog." --lang t13 --to conlang --llm fake
conlang translate "He sees himself." --lang t13 --to conlang --llm fake
conlang translate "They see each other." --lang t13 --to conlang --llm fake
conlang translate "I see my dog." --lang t13 --to conlang --llm fake
conlang translate "They see the dog." --lang t13 --to conlang --llm fake
conlang translate "I see my dog." --lang t14 --to conlang --llm fake
conlang translate "He sees you." --lang t14 --to conlang --llm fake
```

```
tā ngûgo phutâ nǐ-i-u-udh
tā nǐ-ei-i-u
pủh nǎd nǐ-i-u-umbeny
skè bsēko phutâ nǐ-i-akhudh
pủh ngûgo phutâ nǐ-i-u-umbudh
mipap pnaitida skutusbusu-iwg
pyasdut skutusbusu-ask
```

In `t13`, "himself" is a verb suffix (`nǐ-ei-i-u`, no object); "each other" is
the word `nǎd`; "my" is the word `bsēko` before `phutâ` (dog); and the verb of
"They see the dog" ends in `-umbudh` where "He sees the dog" ends in `-udh`
(the `-umb` marks a plural subject). In `t14`, "my dog" is `pnaitida` (the dog
with a first-person suffix `-da`), and "He sees you" has no object pronoun: the
verb ending `-ask` names "you"; translating it back gives `he see you`.

**Suppletive pronoun forms, reflexive possessives, possessive classifiers.** Some
languages give a personal pronoun's non-nominative forms words of their own
(I/me/my: 35% of languages, for a random subset of I/you/he/we; the other
persons keep the ordinary case suffix), so "me" is a lexicon word
(`i-accusative`) rather than "I" plus a suffix. A language may also have a
reflexive possessive ("his own dog"): a word (`possessive-self`), a suffix on the
noun, or nothing special. And a classifier language may put a possessive
classifier between a possessor word and the possessed noun (30% of classifier
languages; chosen by the possessed noun's category). The planner is told all of
these; the English direction reads them back (`me`, `his`, `one's own`, and drops
the possessive classifier). Verified with `--llm fake` on `--seed 15 --prompt p`
(SOV, suppletive I/he/we, reflexive-possessive suffix) and `--seed 74`
(SVO, possessive words, possessive classifiers):

```bash
conlang translate "He sees me." --lang t19 --to conlang --llm fake
conlang translate "I see him." --lang t19 --to conlang --llm fake
conlang translate "He sees his dog." --lang t19 --to conlang --llm fake
conlang translate "He sees his own dog." --lang t19 --to conlang --llm fake
conlang translate "I see my dog." --lang t18 --to conlang --llm fake
conlang translate "I see my river." --lang t18 --to conlang --llm fake
```

```
rok2 snaw5 ski3nãkaim
kav4 tłi5 ski3nãkaa
rok2 sin2 smãms4nu2la ski3nãkaim
rok2 smãms4nu2lowa ski3nãkaim
ku2 pawi2ura pu1ko1mim kiy3 da3
ku2 pawi2ura pu1ko1mar ngiy3 taung3
```

In `t19`, `rok2` is "he" and `kav4` "I", but the object forms are their own words:
`snaw5` is "me" and `tłi5` is "him"; the genitive "his" is `sin2` (a word, not
a suffix on `rok2`), while "his own" has no separate word -- the noun takes the
reflexive-possessive suffix (`smãms4nu2lowa`, against plain `smãms4nu2la`). In
`t18`, "my" is the possessive word `pu1ko1m-` (agreeing with the noun) followed by
a possessive classifier: `kiy3` (the general one) before "dog" and `ngiy3` (the
long-thing one) before "river"; translating the last back gives `I see my river`
(the classifier is dropped).

**Classifiers with quantifiers, and per-noun classifiers.** In a classifier
language, a quantifier ("many", "few", "some", "several", "all", "every", "each",
"both", "how many") takes a classifier like a numeral does -- but each language
picks a random half of these quantifiers that do (the rest stand bare, and their
noun keeps its plural). And a noun's classifier need not follow its meaning: 30%
of classifier languages assign each noun one of a pool of 12-40 classifiers
(arbitrary but stable, `classifier-lex14`), and 60% have *repeaters* -- 10-50% of
nouns are their own classifier ("two river river"), the repeated noun being
dropped again when translating back to English. Verified with `--llm fake` on
`--seed 85 --prompt p` (SVO; a pool of 35 classifiers, about half the nouns
repeaters, "many"/"few" classified, "all" not):

```bash
conlang translate "I see two dogs." --lang t20 --to conlang --llm fake
conlang translate "I see two rivers." --lang t20 --to conlang --llm fake
conlang translate "I see two boats." --lang t20 --to conlang --llm fake
conlang translate "I see many dogs." --lang t20 --to conlang --llm fake
conlang translate "I see all dogs." --lang t20 --to conlang --llm fake
```

```
nek maman'ung kin tig penat
nek maman'ung kin nguleng nguleng
nek maman'ung kin 'u kuwon
nek maman'ung ye' tig penat
nek maman'ung yik penata
```

After the numeral `kin` ("two") comes a classifier: `tig` for dog, `'u` for boat --
words from the language's pool -- but for "river" the noun repeats itself
(`nguleng nguleng`). "Many" (`ye'`) takes the same classifier as a numeral
(`ye' tig penat`), while "all" (`yik`) does not, and its noun stays plural
(`penata`). The planner is told which quantifiers take a classifier (and to write
them as `"pos":"quantifier"`); it never writes a classifier itself.

**Subordination.** Clauses inside clauses are no longer laid out by a rule of
thumb; each language rolls how it does them:

- **Where the subordinator goes** ("that", "because", "if"): before or after its
  clause (after in about 70% of verb-final languages, before in about 85% of the
  rest).
- **Relative clauses**: a relative *pronoun* (who/which), one invariant *particle*,
  a *gap* (no linking word, the relativized noun simply left out, as in
  Japanese), a *resumptive* pronoun kept in the clause, or a *correlative* (the
  relative clause comes first and the main clause points back with "that"); and the
  clause goes before or after its noun (mostly before in object-before-verb
  languages).
- **Non-finite verbs**: an *infinitive* ("I want to see"), a *nominalized* form and
  a *participle* ("the man sleeping"), each a suffix that replaces tense and
  agreement (a language without one uses a finite clause with a repeated subject).
- **Subjunctive in subordinate clauses**: about half the languages put the verb of
  an "if"/"unless"/"so that"/"although" clause in the subjunctive or irrealis (if
  they have one).

The renderer enforces the relative-clause strategy and position itself, whatever
linking word the planner wrote. Verified with `--llm fake` on `--seed 26`
(SVO; a relative particle, clause before its noun; an infinitive; irrealis in "if"
clauses), `--seed 6` (a correlative) and `--seed 13` (a gap):

```bash
conlang translate "I see the dog who sleeps." --lang t22 --to conlang --llm fake
conlang translate "I want to see the river." --lang t22 --to conlang --llm fake
conlang translate "I see the river if you see the dog." --lang t22 --to conlang --llm fake
conlang translate "I see the dog who sleeps." --lang t23 --to conlang --llm fake
conlang translate "I see the dog who sleeps." --lang t24 --to conlang --llm fake
```

```
sey3 gʱi1yunʲineṅ bʱa3unʲiṅ xʲẽ3 ṅɔ̃ṅ1mʲem3
sey3 po1da3unʲin gʱi1yow ǯʱi3muy
sey3 gʱi1yunʲinaṅ ǯʱi3muy ǯʱu1say1đew3 pa3du3 gʱi1yunʲiwireṅ ṅɔ̃ṅ1mʲem3
mun kapdihevo fusevid yuw fanu
lāt mùnê'o'o nuwōkáhū'e mì'o'u
```

In `t22` the relative clause is `bʱa3unʲiṅ` ("sleeps") plus the relative particle
`xʲẽ3`, and both come *before* the noun `ṅɔ̃ṅ1mʲem3` ("dog"); "want to see" is the
plain infinitive `gʱi1yow` with no subject or tense; and the verb after "if" (`…wireṅ`,
irrealis) differs from the main verb (`…naṅ`); translating that sentence back gives
`I see river if you might see dog`. In `t23` the relative clause (`mun kapdihevo`)
opens the sentence and the main clause points back with `yuw` ("that") before the
noun (the subject "I" is dropped, this language being pro-drop). In `t24` the
relative clause is just the verb `mì'o'u` after the noun, with no linking word.

**Subordination follow-ups.** Eight more choices per language:

- **Relativization reach.** A gap or particle relative clause reaches only up to a
  rolled position on the hierarchy subject > object > oblique > possessor; a clause
  beyond it ("the man whose dog...") takes the invariant word `rel` plus a resumptive
  pronoun. The planner marks each relative clause's `rel_function`.
- **Declining relative pronouns.** Where a language uses relative pronouns they may
  take the case of their function (who/whom/whose) and a plural, as separate lexicon
  words (`who-accusative`, `who-genitive-plural`).
- **Infinitives that agree with their controller** ("I told him to go": the
  infinitive takes "him"'s person), and **nominalized clauses** ("seeing the river")
  that take the case of their function.
- **Conditionals**: the main clause of an "if" sentence takes the conditional mood,
  and the "if" clause a fixed tense, in about half the languages.
- **Correlatives beyond relatives**: "if"/"when"/"the more" clauses come first, with a
  correlate ("then") opening the main clause.
- **Clause coordination**: a conjunction word, a *converb* (the first verb takes a
  medial suffix, no conjunction) or plain juxtaposition; a shared subject pronoun
  can be dropped from the second clause.
- **Complementizers by verb class**: separate "that" words after speech/thought,
  desire, perception and factive verbs.

The renderer enforces all of these whatever the planner wrote, except where noted; the
English direction reads them back (`whom`, `whose`, `that`, `see and`, `to go`).
Verified with `--llm fake` on `--seed 54 --prompt p` (SVO; a gap relative reaching only
to objects, verb-class complementizers, correlatives, agreeing infinitives) and
`--seed 62` (a converb coordination):

```bash
conlang translate "I see the dog which I hear." --lang t25 --to conlang --llm fake
conlang translate "I see the man whose dog sleeps." --lang t25 --to conlang --llm fake
conlang translate "I told him to go." --lang t25 --to conlang --llm fake
conlang translate "I want to go." --lang t25 --to conlang --llm fake
conlang translate "I think that you see the river." --lang t25 --to conlang --llm fake
conlang translate "I know that you see the river." --lang t25 --to conlang --llm fake
conlang translate "I see the river if you sleep." --lang t25 --to conlang --llm fake
conlang translate "I see the dog and I hear the cat." --lang t26 --to conlang --llm fake
```

```
gin riwtahuggidip tuctut gin pwipidi
gin riwtahuggidip buh kic gnold tuctuttan hi-idi
gin qalpri-itipo gnold tmido-oso
gin ze-idip tmido-osip
gin dobinidi clo me riwtahuggidip pmip
gin spirbosdidi we me riwtahuggidip pmip
peso me hi sna gin riwtahuggidatip pmip
nảw fa2aimt lan3ça4ṅa nảw tim1ĵi2ṅumimt guṅ5mɛ̄5ma
```

In `t25`, "the dog which I hear" is a bare gap (an object relative is within its reach),
but "the man whose dog sleeps" -- a possessor, beyond the reach -- takes `kic` (`rel`) and
keeps a resumptive pronoun `gnold` ("he", possessive) before "dog". The infinitive of
"go" is `tmido-oso` after "told him" and `tmido-osip` after "want" (it agrees with its
controller, "he" and "I"). The complementizer is `clo` after "think" (speech), `we`
after "know" (factive) and `yan` after "see" (perception). In the "if" sentence the
clause `me hi` ("you sleep") leads, "then" (`sna`) opens the main clause, and the main
verb (`…datip`) is in the conditional mood. In `t26` there is no "and": the first verb
"see" takes the converb suffix (`fa2aimt`); translating back gives `I see and dog I hear cat`.

### `--tts`: synthesizing the translated sentence

`--tts {none,espeak,sapi,piper,auto}` (default `none`) synthesizes the
whole translated sentence -- not just one word, see `conlang pronounce`'s
own `--tts` below -- to one `.wav` file, stitching each word's own audio
together with a short gap between them (`speech/sentence_synthesis.py`,
shared with the web UI's own `/api/pronounce`). Only has an effect with
`--to conlang` (the default); `--tts` with `--to english` prints a note
and synthesizes nothing, since there's no conlang IPA to voice:

```bash
conlang translate "I see the mountain" --lang doc-translate-tts-test --tts auto
```

```
sajdsifj niz yoz'atxpajmak kozkuyon
IPA: /ˈsādsīf ŋì jòʔátpāmak kœ̀kuˈjoŋ/
Audio saved to .cache\audio\doc-translate-tts-test-translate.wav
(pattern: llm-plan)
Glosses: sajdsifj(I) niz(the) yoz'atxpajmak(mountain) kozkuyon(see)
```

Before synthesis, any word the chosen engine can't voice exactly prints
a warning the same way `pronounce --tts` does (`engine_selection.
auto_pronunciation_warnings` for `"auto"`, `tts.pronunciation_warnings`
for a fixed engine) -- synthesis still happens regardless, the warning
is informational. The audio is saved to one stable filename per
language (`<lang>-translate.wav`, overwritten each call), not a new file
per sentence, mirroring `pronounce`'s own one-file-per-word convention:

```bash
conlang translate "sajdsifj niz yoz'atxpajmak kozkuyon" --lang doc-translate-tts-test --to english --tts espeak
```

```
I mountain see.
note: --tts has no effect for --to english (no conlang audio to synthesize).
(pattern: llm-plan)
```

CLI `--tts` always defaults to `"none"` here too, same as `pronounce`'s
own -- nothing is synthesized unless explicitly asked. (The web UI's own
Translate tab is different: it already silently picks a real backend by
default, and now prefers `"auto"` there -- see `conlang pronounce`'s own
`--tts` section below for the full defaults discussion.)

## `conlang pronounce`

Show IPA and romanization for a known word (English gloss or conlang
form), optionally synthesizing real audio.

```bash
conlang pronounce "mountain" --lang test-lang
```

```
IPA: /kɪ́ɢ/  Romanized: kiggx  Tone contour: ˥˥ (55)
```

`Tone contour:` (Chao pitch-letter/digit pairs, one per tone-bearing
syllable) only appears for a tonal language's own word. A word whose
sandhi rules change its actual spoken form gets a second line showing
that real pronunciation, distinct from its stored citation form:

```bash
conlang pronounce "on" --lang zulu-doc
```

```
IPA: /njáˈsí/  Romanized: nyásí  Tone contour: ˥˥ (55) ˥˥ (55)
Pronounced (tone sandhi): /njáˈsì/
```

`--tts {none,espeak,sapi,piper,auto}` (default `none`) synthesizes the
word's own *spoken* pronunciation (the post-sandhi form above, when
sandhi applies) to a `.wav` file under `./.cache/audio/`. Before attempting
synthesis, it also prints a warning (to stderr) for any tone in the word
the chosen engine genuinely can't voice -- the same check the web UI's
own `/api/pronunciation-check` makes, so a CLI user gets the same
heads-up:

```bash
conlang pronounce "on" --lang zulu-doc --tts sapi
```

```
IPA: /njáˈsí/  Romanized: nyásí  Tone contour: ˥˥ (55) ˥˥ (55)
Pronounced (tone sandhi): /njáˈsì/
warning: Windows SAPI cannot voice tones: the low, high tone marks in this text will be spoken without them.
Audio saved to .cache\audio\zulu-doc-on.wav
```

`espeak` needs `espeak-ng` installed separately; `sapi` is Windows-only
(the built-in Speech API) and can't voice any tone at all (SAPI itself
rejects IPA tone marks); `piper` needs its own one-time setup (see
"Setting up Piper" above) and also can't voice any tone at all (no
pitch mechanism exists). eSpeak voices every tone through its own
Mandarin voice instead, so the same word under `--tts espeak` prints no
warning. The warning only fires when a synthesis backend is actually
selected -- `--tts none` (the default) never checks or prints it, since
nothing gets synthesized to warn about.

`--tts auto` picks whichever of `espeak`/`sapi`/`piper` actually covers
the word's own sounds best (`speech.phoneme_coverage`'s per-phoneme
exact/approximate/poor rating, not just the tones-only check the fixed
engines get), breaking a tie between equally-covering engines by a small
naturalness rank (Piper's own neural voice over SAPI's real OS voice
over eSpeak's formant synthesis -- `speech/engine_selection.py`'s own
`NATURALNESS`). When even the best available engine only approximates
something, it says so -- naming the actual reason, not just "approximate":

```bash
conlang pronounce "we" --lang doc-auto-test --tts auto
```

```
IPA: /ʁã/  Romanized: řã
warning: 'ʁã' is only approximately covered by Windows SAPI: some sounds in this word are only approximated.
Audio saved to .cache\audio\doc-auto-test-we.wav (voiced with sapi)
```

A word eSpeak covers exactly (even one with an ejective -- Kirshenbaum
has a real ejective marker for affricates, just not for plain stops)
gets no warning at all, and the output names which engine was actually
picked:

```bash
conlang pronounce "weak" --lang doc-auto-test --tts auto
```

```
IPA: /tʃʼa/  Romanized: č̓a
Audio saved to .cache\audio\doc-auto-test-weak.wav (voiced with espeak)
```

`--tts auto` is not the default for any CLI command (`pronounce` or
`translate`) -- both always default to `"none"`, matching this
project's "nothing happens unless asked" CLI precedent; only the web
UI's own Translate tab, which already silently picks a real backend by
default today, now prefers `"auto"` there instead of a static
sapi-then-espeak guess (a strict quality improvement, since it already
takes that liberty). The fixed-engine dropdown/flag is the override in
both places -- no separate override mechanism was added.

### `--sounds`: a plain-language pronunciation guide

`--sounds` prints a plain-language articulation description (tongue/
lips position, not IPA jargon) for each phoneme instead of synthesizing
the word itself -- the whole language's own inventory when `word` is
omitted, or just the sounds used in `word` (its real spoken form, after
tone sandhi) when it's given:

```bash
conlang pronounce --lang doc-sounds-test --sounds
```

```
/p/ -- voiceless bilabial stop
    Press your lips together, then fully block the airflow for a moment, then release it suddenly, without your vocal cords buzzing (voiceless).
/t/ -- voiceless alveolar stop
    Touch your tongue tip to the ridge just behind your upper front teeth, then fully block the airflow for a moment, then release it suddenly, without your vocal cords buzzing (voiceless).
...
```

```bash
conlang pronounce I --lang doc-sounds-test --sounds
```

```
/l/ -- voiced alveolar lateral approximant
    Touch your tongue tip to the ridge just behind your upper front teeth, then let the air flow around the sides of your tongue, with your vocal cords buzzing (voiced).
/u/ -- close back rounded vowel
    Raise your tongue high, close to the roof of your mouth, and pull it back toward your throat, with rounded lips.
/s/ -- voiceless alveolar fricative
    Touch your tongue tip to the ridge just behind your upper front teeth, then leave a narrow gap there so the air hisses or buzzes through, without your vocal cords buzzing (voiceless).
/ŋ/ -- voiced velar nasal
    Raise the back of your tongue to the soft palate, further back on the roof of your mouth, then let the air flow out through your nose instead of your mouth, with your vocal cords buzzing (voiced).
/ə/ -- mid central unrounded vowel
    Hold your tongue roughly in the middle, neither high nor low, and keep it resting in the middle of your mouth, with your lips relaxed, not rounded.
/j/ -- voiced palatal approximant
    Raise the body of your tongue to the hard palate, the roof of your mouth, then narrow the gap there without quite causing friction, with your vocal cords buzzing (voiced).
```

Only the sounds in `I`'s own spoken form (`ˈlūsŋə̄j`) appear, in the
order they occur in the word -- not the whole language's inventory.
Combined with `--tts`, each phoneme is also synthesized on its own
(same engine-selection rules as a normal word), one `.wav` per sound
under `./.cache/audio/<lang>-sounds/`:

```bash
conlang pronounce I --lang doc-sounds-test --sounds --tts espeak
```

```
/l/ -- voiced alveolar lateral approximant
    Touch your tongue tip to the ridge just behind your upper front teeth, then let the air flow around the sides of your tongue, with your vocal cords buzzing (voiced).
    audio: .cache\audio\doc-sounds-test-sounds\00.wav
...
```

The web UI shows the same two tiers: a "Sound inventory" section under
each generated language's summary, and a small button next to any
word's own play button that pops up just that word's own sounds.
SAPI's own isolated-sound clips run a fixed ~1 second regardless of the
sound's real length (see `docs/LIMITATIONS.md`); eSpeak's are shorter
and cleaner.

## `conlang script`

Show or export a language's own invented writing system -- a
procedurally generated glyph for each sound, in the style of 13 graded
dials (bold vs. thin, geometric vs. organic, monoline vs. calligraphic,
...) and a writing direction (left-to-right,
right-to-left, top-to-bottom,
...) rolled once for that language. Not every language has one -- it's
an optional, off-by-default artifact; see `generate --own-script`
below for how one gets generated in the first place. Errors clearly if
the language has none:

```bash
conlang script --lang doc-script-noscript
```

```
error: 'doc-script-noscript' has no invented script. Regenerate with `generate --own-script yes` (or a prompt that asks for one).
```

With no flags, prints a one-line summary:

```bash
conlang script --lang doc-script-test
```

```
'doc-script-test' has an invented script: 37 glyphs, direction rtl. Use --sounds to list them or --export to compile a font file.
```

`--sounds` lists every phoneme and a plain-language stroke-count summary
of its own glyph (the actual shape is only really visible once the
compiled font is loaded -- this is just enough to orient a reader
looking at raw terminal text):

```bash
conlang script --lang doc-script-test --sounds
```

```
direction: ltr
/p/ -- 3 straight lines
/t/ -- 3 straight lines
/d/ -- 2 straight lines, 1 dot
/k/ -- 1 straight line, 2 dots
/g/ -- 3 straight lines
...
```

Every stroke is generated as a straight line (along a grid cell boundary or diagonal) or a dot --
generation itself never produces a curved stroke. `roundedness` can still curve a rendered stroke's own
corners at font-build time (see `core/script.py`'s own `roundedness` docstring), but that's a purely
rendering-time effect layered on top of this straight-line/dot topology, not a different stroke kind
generated here.

`--export PATH` compiles the script into a real, installable `.ttf`
font file (via `fonttools`, a new `font` dependency group, installed by
default) -- each glyph lives at a Private Use Area codepoint (U+E000
upward), the standard, collision-free way to ship an invented script as
a real font:

```bash
conlang script --lang doc-script-test --export doc-script-test.ttf
```

```
Font saved to doc-script-test.ttf
```

The web UI offers the same font, built on demand and cached, via
`GET /api/languages/{slug}/script/font`, and a "Show lexicon in its own
script" toggle that loads it with `@font-face` and swaps the lexicon
table's own word column over to it, no local font install needed.

Only a simple alphabet is implemented so far -- one atomic glyph per
phoneme, no composition. A later abugida-style vowel modifier (Hindi-
like) or syllable block (Hangul-like) is a real extension, not
precluded by the current design (every glyph already carries named
attachment points for exactly this, just unused today) -- see
`architecture/OVERVIEW.md`. A logographic system (Chinese-like, one
glyph per *gloss* rather than per sound) is a genuinely harder, separate
problem, not modeled at all yet.

### `generate --own-script`

`conlang generate` itself decides *whether* a language gets an invented
script, via `--own-script {auto,yes,no}` (default `auto`): `auto` infers
from the prompt (via the same trait classifier as everything else) --
`"yes"` only if the prompt explicitly asks for an invented writing
system, `"no"` (the common case) otherwise; `yes`/`no` force the
decision outright regardless of what the prompt says, the same
unconditional-override shape `--tonal` already has. Generating a script is cheap (plain seeded procedural
generation, like phonology/romanization) -- the `script` command's own
`--export` is the only part that needs the `font` dependency group.

```bash
conlang generate --prompt "a mountain language" --name doc-script-test --own-script yes
```

### `generate --script-trait`

Once a script is generated, its 18 dials -- grouped by what they actually change, not just listed --
are rolled from the language's own seed, same as everything else:

- **Topology** (changes which strokes get drawn, a different set of shapes): `complexity`,
  `diacritic_density`, `diacritic_complexity`, `stroke_continuity`, `dot_prevalence`,
  `diacritic_dot_prevalence`.
- **Typeface** (classic font-metric axes -- redraws the same strokes differently, never changes which
  strokes exist): `slant`, `weight`, `serif`, `stroke_contrast`, `proportion`.
- **Form** (shape-execution axes -- also never changes which strokes exist, except `ornateness`, which
  is a documented exception -- see below): `crookedness` (tilts a stroke slightly off its own canonical
  angle, propagated so a connected chain never visibly disconnects), `roundedness` (whether a given
  corner rounds at all), `roundedness_extremity` (how deep the cut goes once it does), `terminal_style`,
  `ornateness`, `dot_ornateness`, `regularity`.

`terminal_style` and `serif` are deliberately two separate mechanisms: `terminal_style` governs how
often a letter gets its own occasional *terminal ornament* (a hook, swirl, foot, ring, or tick -- one of 11 fixed
presets, favored plainer-or-fancier by `ornateness`) at one stroke-end, usually just one
letter at a time; `serif` governs how often a simple, fixed foot shape (a flared, concave-sided triangle
with a straight base) is attached to a *genuine* stroke terminal -- a true loose end, nothing else
touching it -- pervasively across the whole script, the way a real typeface's own serif style applies
everywhere, not an occasional per-letter flourish. `roundedness`/`roundedness_extremity` are a similar
split: `roundedness` alone decides how many corners round at all, `roundedness_extremity` alone decides
how deep each one cuts once selected. `ornateness`/`dot_ornateness` are a parallel split: `dot_
ornateness` governs only a dot's own render style (plain circle / tiny square / brief bent stroke);
`ornateness` governs everything else it used to -- a diacritic's own stroke richness and which of
`terminal_style`'s 11 presets gets favored -- and no longer touches *where* a diacritic sits at all (see
below). `ornateness` is also the one dial consumed on both sides of the topology/style split -- it also
widens a diacritic's own stroke-count ceiling (see `core/script.py`'s own docstring for the full
nuance).

A letter's own diacritic mark(s), if any, are drawn from a small *pool* of reusable shapes built once
for the whole script -- never freshly invented per letter -- scaling from 0 shapes at
`diacritic_density=0.0` up to 5 at `1.0`. Per letter, `diacritic_density` directly reads as the chance
of at least one diacritic (`0.5` -> roughly half of letters carry one); a second, rarer one on the same
letter is only a real possibility once density is already close to `1.0`. Each diacritic is capped at
4 strokes, and `diacritic_complexity` -- kept deliberately independent of the main letter's own
`complexity` -- decides where within that cap a given pool entry actually lands. A diacritic always
sits on the cross axis relative to the writing direction -- top/bottom for a horizontal script,
left/right for a vertical one -- never nested inside the main letter's own grid or toward a
neighboring letter; `diacritic_dot_prevalence`, independent of the main letter's own `dot_prevalence`,
is how often a diacritic's own strokes become bare dots instead of lines.

Most dials are bipolar (`-1.0..1.0`, a positive value evidence *for* the named pole, negative for its
opposite); `stroke_contrast`, `regularity`, `ornateness`, `dot_ornateness`, `serif`, `crookedness`,
`roundedness`, `roundedness_extremity`, `diacritic_density`, and `diacritic_complexity` are unipolar
(`0.0..1.0` only) -- each has no meaningful "opposite pole" below 0 (monoline/geometric/plain/no-
serifs/never-tilts/always-sharp/no-diacritics/minimal-diacritics is already the `0.0` end, not a
separate negative extreme).
`--script-trait NAME=VALUE` (repeatable, one per dial) sets a specific dial directly, `VALUE` checked
against that dial's own range -- NAME against this own, separate 18-dial list, not the 15 worldbuilding
`--trait` names. Overriding a dial only takes effect when a script is actually generated (`--own-script
yes`, or a prompt `auto` infers one from); every other, unforced dial still rolls normally.

```bash
conlang generate --prompt "a mountain language" --name doc-script-trait-test --own-script yes \
  --script-trait dot_prevalence=1.0 --script-trait weight=-1.0 --script-trait serif=1.0 \
  --script-trait ornateness=1.0 --script-trait crookedness=1.0 --script-trait roundedness=1.0 \
  --script-trait diacritic_density=1.0
```

```
Generated 'doc-script-trait-test' (doc-script-trait-test) -- 399 core words.
Word order: SVO, morphology: isolating, alignment: nominative_accusative, tonal: True
Orthography: monoletter + colon
Traits from prompt: ...
Forced script traits: {'crookedness': 1.0, 'roundedness': 1.0, 'weight': -1.0, 'diacritic_density': 1.0,
  'dot_prevalence': 1.0, 'serif': 1.0, 'ornateness': 1.0}
Saved to conlangs\doc-script-trait-test
```

`stroke_continuity` governs whether a glyph's own strokes chain continuously (each new stroke
starting where the last one ended) or lift and restart fresh elsewhere, as a real multi-component
letter like F or H would need -- the mechanism behind generated scripts looking like coherent
letterforms rather than piles of unrelated line segments (see `architecture/OVERVIEW.md`'s pass-50
entry). A chained stroke never runs back along the same line as the one that just fed it (pass 52 --
see that entry for why).

```bash
conlang generate --prompt "a mountain language" --name doc-stroke-continuity-test --own-script yes \
  --script-trait stroke_continuity=1.0
conlang script --lang doc-stroke-continuity-test
```

```
'doc-stroke-continuity-test' has an invented script: 27 glyphs, direction ltr. Use --sounds to list them or --export to compile a font file.
```

### `generate --script-grid`/`--script-diacritic-grid`

Independent of the 18 graded dials above, `--script-grid`/`--script-diacritic-grid` directly set the
invented script's own discrete grid shape -- one of `2x2` (the common case, 3x3 points), `1x1`
(minimal, 4 points), `2x1`, `1x2` -- instead of letting `generate_script` roll one. `--script-diacritic
-grid` sets the diacritic's own grid shape independently; left unset, a diacritic's own grid always
matches the main letter's own. Both only take effect when a script is actually generated.

```bash
conlang generate --prompt "a mountain language" --name doc-script-grid-test --own-script yes \
  --script-grid 1x1 --script-diacritic-grid 2x2 --script-trait diacritic_density=1.0
```

```
Generated 'doc-script-grid-test' (doc-script-grid-test) -- 399 core words.
Word order: SVO, morphology: isolating, alignment: nominative_accusative, tonal: True
Orthography: monoletter + colon
Traits from prompt: ...
Forced script traits: {'diacritic_density': 1.0}
Saved to conlangs\doc-script-grid-test
```

## `conlang audit-lexicons`

Check the curated real lexicons (`generation/reference_languages/lexicons/`)
against their own reference profiles -- a transcription slip, or a
profile missing something the language really has.

```bash
conlang audit-lexicons Dutch Zulu
```

```
language         words  loans  off-profile  structure  flagged
Dutch              494      0            0          2      0%
Zulu                84      0            0          0      0%
all                578      0                              0%
```

With no language names given, audits every curated profile (53 as of
this writing). `off-profile` counts words using a sound the profile
doesn't list; `structure` counts words whose syllables the profile's own
phonotactics wouldn't allow. `--examples N` also prints up to N flagged
words per language; `--fail-above RATE` exits with an error if any
language's own flagged fraction exceeds it (for CI); `--include-loans`
also audits words tagged as loanwords (excluded by default, since a
loanword legitimately doesn't have to follow its host language's own
native phonotactics).

## `conlang serve`

Run the local browser UI (generate + translate).

```bash
conlang serve --port 8000
```

Requires the optional `web` dependency group: `uv sync --group web`.
`--reload` auto-restarts on source changes (development only). See
the README's Web app section for what the UI covers, and
`docs/DEFERRED.md` §2 for what is still planned.

**Agreement follow-ups.** Per language: how nouns without natural gender get a class
(arbitrarily, by semantic field, or by final sound), whether the noun itself carries
its class as a prefix or suffix, and which of article, adjective, demonstrative,
possessive and numeral agree in class, number and case. The renderer works out the
agreeing noun from word position. Verified with `--llm fake` on `--seed 7 --prompt p`
(three classes, class suffix on the noun):

```bash
conlang translate "I see the dog." --lang t26 --to conlang --llm fake
conlang translate "I see the river." --lang t26 --to conlang --llm fake
conlang translate "The river is big." --lang t26 --to conlang --llm fake
```

Gives `skè ngûgo phutâ-al nǐ-i-akhudh` and `skè ngûgang phuzó-i nǐ-i-akhip`: the nouns
`phutâ-` (dog) and `phuzó-` (river) end in different class markers (`-al`, `-i`).

**Aspect/mood follow-ups.** Per language: which tenses, aspects and moods are spelled with an
auxiliary word (before or after the verb) instead of a suffix; an evidential system
(`reported`/`inferred`/`witnessed`); whether negation is a word, a verb suffix or both; and a
prohibitive for negated commands. Inflectional suffixes no longer repeat within a paradigm, and
they change when a language evolves. Verified with `--llm fake` on `--seed 27 --prompt p`
(negation as a verb suffix, a prohibitive, all three evidentials, periphrastic future/perfect
before the verb):

```bash
conlang translate "I did not see the river." --lang t27 --to conlang --llm fake
conlang translate "I will see the river." --lang t27 --to conlang --llm fake
conlang translate "I reportedly see the river." --lang t27 --to conlang --llm fake
conlang translate "Do not see the river!" --lang t27 --to conlang --llm fake
```

The negated verb `ksinàaaokan` carries past and the negative suffix (read back as `not saw`); the
future is the auxiliary `nīfprúkǎ` before the plain verb `ksinà` (read back as `will see`);
`ksinàaiyokan` adds the reported evidential (`reportedly`); and the negated command is the single
prohibitive form `ksinàap` (`do not see!`).

**Voice and noun-phrase follow-ups.** Per language: extra voices (middle, applicative,
impersonal); whether the passive agrees and whether its agent is "by" or an instrumental case;
trial and collective number; locative and instrumental case, with adpositions either kept
(governing a case) or replaced by it; irregular plurals (`child` -> `children`) and
comparatives (`good` -> `better`) as words of their own; and inalienable possession. Verified
with `--llm fake`: `--seed 6 --prompt p` (middle voice, trial) as `t28`, `--seed 5` (applicative
voice) as `t29`, `--seed 2` (irregular plurals) as `t30`:

```bash
conlang translate "The door opens." --lang t28 --to conlang --llm fake
conlang translate "I cook for him." --lang t29 --to conlang --llm fake
conlang translate "I see the children." --lang t30 --to conlang --llm fake
conlang translate "I see the child." --lang t30 --to conlang --llm fake
```

The middle verb `fukilnevo` reads back as `gets opened`; the applicative verb `za3memiwy'` as `I cook for` (with `khir4` = `him`);
and `t30`'s irregular plural (`kèkhuẻi`) is a different word from the singular (`fyǐi`) and reads
back as `children`.

**Noun-phrase follow-ups, round two.** Per language: a suppletive pronoun may be suppletive in only some of
its cases; adjectives keep to a language-wide order when stacked (and may be joined by "and" or split
around the noun by class); and a third article ("a certain") or a definite article reduced from "that" may
exist. Verified with `--llm fake`: `--seed 2 --prompt p` as `t31` (specific article; the pronoun `I`
suppletive only in accusative and dative) and `--seed 4` as `t32` (adjectives ordered quality, colour, size
and joined by "and"):

```bash
conlang translate "I see a certain dog." --lang t31 --to conlang --llm fake
conlang translate "I see a dog." --lang t31 --to conlang --llm fake
conlang translate "I see the big red dog." --lang t32 --to conlang --llm fake
conlang translate "I see the red big dog." --lang t32 --to conlang --llm fake
```

`t31` gives `fnaīnyê` for "a certain" (read back as `a certain`) against `ts'sēi` for plain "a"; `t32`
gives the same six words for both adjective orders, with the joining word `shiz` between the two
adjectives (read back as `red and big`).

**Noun-phrase follow-ups, round three.** Per language: irregular pasts as words of their own (`go` ->
`went`), a reduced clitic form of "this/that" beside a noun, and more spatial cases (ablative, allative,
comitative) with a wider list of adpositions; also classifiers beside adjectives, "of" dropped in "a cup of
water", possessive words for only some persons, and a doubled definite article. Verified with `--llm fake`:
`--seed 3 --prompt p` as `t34` (irregular pasts, ablative/allative/comitative) and `--seed 1` as `t35`
(a reduced demonstrative):

```bash
conlang translate "I see the river." --lang t34 --to conlang --llm fake
conlang translate "I saw the river." --lang t34 --to conlang --llm fake
conlang translate "I see this dog." --lang t35 --to conlang --llm fake
```

In `t34` the verb of "I saw the river" is `saisasu-ach`, a word of its own for the past of "see", against
`skutusbusu-ach` for the present, and it reads back as `saw`. In `t35` "this" is `toh` on its own but the
reduced `oh` beside a noun.

**Comparison follow-ups.** Per language: the equative ("as big as"), excessive ("too big") and elative
("very big") are each a suffix or an adverb; the standard of a comparison may take an ablative or locative (or
dative/genitive) case instead of "than"; some languages also put a degree suffix on adverbs; and "the more...,
the more..." is written as two parallel parts. Verified with `--llm fake`: `--seed 2 --prompt p` as `t36` (all
five degrees are suffixes; dative standard) and `--seed 3` as `t37` (adverbs for every degree; locative standard):

```bash
conlang translate "The dog is as big as the cat." --lang t36 --to conlang --llm fake
conlang translate "The dog is too big." --lang t36 --to conlang --llm fake
conlang translate "The dog is very big." --lang t36 --to conlang --llm fake
conlang translate "The dog is bigger than the cat." --lang t37 --to conlang --llm fake
conlang translate "The more you read, the more you learn." --lang t37 --to conlang --llm fake
```

In `t36` "big" is `mbnaèi` and becomes `mbnaèeia` (as big as), `mbnaèeui` (too big) and `mbnaèaii` (very big);
the equative's standard is `sīoi knaỉa`, "the cat" in the dative. In `t37` the standard `chami-ue` carries the
locative and reads back as `than cat`.

**Real inflection paradigms.** A fusional language may have several declensions and conjugations and a few irregular
words, instead of one suffix per feature for every word. Verified with `--llm fake` on `--seed 1 --prompt p`
(`t38`, fusional: two extra declensions, one extra conjugation, irregular `dog`, `hand`, `be`, `go`, `have` and `say`):

```bash
conlang translate "I see the birds." --lang t38 --to conlang --llm fake
conlang translate "I see the rivers." --lang t38 --to conlang --llm fake
conlang translate "I see the dogs." --lang t38 --to conlang --llm fake
```

The plural accusative of the ordinary noun `bird` is `haijamu` (plural `-am`, accusative `-u`); `river` belongs
to another declension (`co'q'ejaiu`, plural `-ai`); and `dog` is irregular (`pux'aru`, plural `-ar`). Verbs differ the same way, by conjugation: a verb in a further class changes some of the tense or person suffixes.

**Paradigm follow-ups.** Classes now also cover possession, aspect, mood, voice and degree cells, can pattern their shared cells
(a neuter-like declension spelling the accusative like the nominative), and can change the stem (umlaut, ablaut for strong verbs,
consonant gradation). On the same `t38` (`--seed 1 --prompt p`, regenerated with these fields: a declension where the
accusative equals the nominative, and strong verbs with ablaut):

```bash
conlang translate "I see the moon." --lang t38 --to conlang --llm fake
conlang translate "I see the fire." --lang t38 --to conlang --llm fake
```

`moon` is in the syncretic declension, so its accusative `numzriqak` is also its nominative form; `fire` is in the
base declension and has a distinct accusative (`sadjkaxfu` against the nominative `sadjkaxfoq`). Stem changes show in the verbs: `see` is a strong verb whose stem vowel shifts in the past (IPA `ˈmə̀patʃoŋ` against the present `ˈmàpujoŋ`; this language spells both vowels `a`, so the shift shows only in the IPA), and the CLI language marks the past with an auxiliary word, so the exact forms are checked in `tests/test_paradigm_stems.py`.

**Affix positions.** Some languages inflect by prefix, circumfix or infix instead of only by suffix. Verified with `--llm fake`:
`--seed 13 --prompt p` as `t40` (a circumfix for number, an infix for object agreement) and `--seed 6` as `u6` (an infix for aspect):

```bash
conlang translate "I see the dog." --lang t40 --to conlang --llm fake
conlang translate "I see the dogs." --lang t40 --to conlang --llm fake
conlang translate "I see the dog." --lang u6 --to conlang --llm fake
conlang translate "I am seeing the dog." --lang u6 --to conlang --llm fake
conlang translate "I have seen the dog." --lang u6 --to conlang --llm fake
```

In `t40` the plural wraps the stem (`nuwōkáhū'o'i` "dog" becomes `linuwōkáhū'e'u'o'i`: a prefix in front and a suffix before
the case ending). In `u6` the aspect goes inside the verb: the plain `fuseirhid` becomes `fanuseirhid` (progressive) and
`fe'useirhid` (perfect), the infixes `-an-` and `-e'-` placed before the stem's last vowel. Both read back correctly
(`I see dogs`, `I see dog`).

**Morphophonology.** Some languages mutate the stem's initial consonant in some cells, resolve a vowel-vowel clash at an affix
boundary (dropping a vowel or inserting a glide) and/or make affix vowels agree with the stem's (vowel harmony). Verified with
`--llm fake`: `--seed 19 --prompt p` as `m19` (the plural lenites the initial consonant: `t` -> `d`, `d` -> `z`, `k` -> `ng`),
`--seed 24` as `m24` (elision) and `--seed 20` as `m20` (a glide `j`):

```bash
conlang translate "I see the wind." --lang m19 --to conlang --llm fake
conlang translate "I see the winds." --lang m19 --to conlang --llm fake
conlang translate "I see the waters." --lang m24 --to conlang --llm fake
conlang translate "I see the waters." --lang m20 --to conlang --llm fake
```

In `m19` "wind" is `tì'` and its plural is `dì'e` (the initial consonant weakens and the plural suffix follows). In `m24` the
vowel-final stem `pi` "water" loses its vowel before the vowel-initial plural (`paka`, from `p` + `ak` + the case ending). Both read
back correctly (`I see winds`, `I waters see`). Vowel harmony is exercised in `tests/test_morphophonology.py`; it was not rolled by any of the CLI
seeds tried, since it needs an inventory with two matching vowel pairs.

**Derivation and compounding.** An English word the language has no word for is built from words it has, when it can:
`teacher` from `teach` plus the language's agent suffix, `unhappy` from `happy` plus its negative prefix, `moonlight` from `moon`
and `light`. Verified with `--llm fake` on `--seed 8 --prompt p` as `d8` (agent, abstract, negative and diminutive rules; modifier-first compounds):

```bash
conlang translate "I see the teacher." --lang d8 --to conlang --llm fake
conlang translate "The dog is unhappy." --lang d8 --to conlang --llm fake
conlang translate "I see the moonlight." --lang d8 --to conlang --llm fake
```

Each reports the one word it added: `na3me` "teacher" (`nam3` "teach" plus the agent suffix), `tapiz1kom4` "unhappy" (the negative prefix `ta-` on
`piz1kom4` "happy") and `pil2nak3` "moonlight" (`pil2` "moon" + `nak3` "light"). The lexicon records how each was made
(`derived: agent of teach`, `compound: moon + light`), so later sentences reuse the word.

**Reduplication and root-and-pattern inflection.** Some languages mark the plural, an aspect or a degree by copying part of the stem;
a root-and-pattern (Semitic-style) language marks tense, aspect, the plural and the comparative by changing the vowels around the root's
consonants. Verified with `--llm fake`: `--seed 14 --prompt p` as `r14` (the plural copies the first CV) and
`--seed 2 --prompt "an Arabic-like language" --source-language Arabic --strictness 0.6` as `a2` (vowel patterns):

```bash
conlang translate "I see the dog." --lang r14 --to conlang --llm fake
conlang translate "I see the dogs." --lang r14 --to conlang --llm fake
conlang translate "I saw the river." --lang a2 --to conlang --llm fake
conlang translate "I see the river." --lang a2 --to conlang --llm fake
conlang translate "I see the rivers." --lang a2 --to conlang --llm fake
```

In `r14` "dog" `kyó` becomes `kyókyóen` (the copy plus the plural suffix). In `a2` the verb's vowels change with the tense
around the same consonants (`ẓālāzikhs` past, `ẓeluzirtikhs` present), and the plural of "river" is a different vowel melody on the root
(`misyisi't` -> `soyosuyimi't`). All read back correctly (`I saw river`, `I see rivers`, `dogs I see`).

**Subordination follow-ups, second round.** Per language: a prepositional relative clause ("the house
in which I live") fronts its preposition with the relative word or leaves it stranded, purely by the
language's own relativization strategy; two relative clauses may stack on the same noun; a raising verb
("seem") and a passivized-control verb ("he is believed to...") use the same infinitive machinery as an
ordinary control verb; a nominalized clause may be the sentence's subject; clauses may coordinate in a
chain of three or more; a shared verb (gapping) or a shared object (right-node raising) may be dropped from
all but one conjunct; and the complementizer classes grow from four to six (manipulative, epistemic).
Verified with `--llm fake` on `--seed 1 --prompt p` (stacked relatives; a nominal subject clause),
`--seed 2` (converb coordination, chained), `--seed 3` (pied-piped prepositional relatives),
`--seed 4` (gapping), `--seed 5` (right-node raising) and `--seed 8` (passivized control):

```bash
conlang translate "I see the house in which I live." --lang s3 --to conlang --llm fake
conlang translate "I see the dog which barks which bites." --lang s1 --to conlang --llm fake
conlang translate "Seeing the river pleases me." --lang s1 --to conlang --llm fake
conlang translate "He is known to sleep." --lang s8 --to conlang --llm fake
conlang translate "I go, you go, and she works." --lang s2 --to conlang --llm fake
conlang translate "I eat rice, and she, beans." --lang s4 --to conlang --llm fake
conlang translate "I washed, and she cooked, the fish." --lang s5 --to conlang --llm fake
```

`s3` reads back as `I live in which I house see` -- "in" and "which" sit together, pied-piped. `s1`'s
stacked relatives read back as `bark bite I dog see` (both clauses kept), and its nominal-subject sentence
as `seeing river please I`. `s8`'s passivized control reads back exactly as written: `he is known to
sleep`. `s2`'s three-clause chain reads back `I go and you go and she work` (its converb coordination
marks the first two clauses, not the last). `s4`'s gapped sentence drops the second clause's verb
(`I eat and rice she beans`); `s5`'s right-node-raised sentence keeps the shared object only in the last
clause (`wash and fish he cooked`). A directly built plan (not the fake planner, which always infers an
explicit tense) also verifies reported-speech tense backshift; see `test_subordination_followups2.py`.

**Agreement follow-ups, second round.** A plain subject-plus-intransitive-verb sentence ("I sleep.",
"The dogs sleep.") now gets a verb slot with real person/number agreement -- the fake planner's other
sentence shapes (a copula predicate, a subject-verb-object transitive) already had this, but this plainer
shape fell through to a bare-noun fallback with no verb at all. A classifier "repeater" noun (the noun
standing in as its own numeral classifier) now carries the same class marker its head-noun copy carries a
few tokens later, and decodes back to one reading instead of two. Verified with `--llm fake` on
`--seed 4 --prompt p` as `s9` (verb number agreement) and `--seed 39 --prompt p` as `s10`
(class-marked classifier repeater):

```bash
conlang translate "I sleep." --lang s9 --to conlang --llm fake
conlang translate "The dogs sleep." --lang s9 --to conlang --llm fake
conlang translate "The dog sleeps." --lang s9 --to conlang --llm fake
conlang translate "I see two dogs." --lang s10 --to conlang --llm fake
```

In `s9`, "The dogs sleep." renders `lizma 'riune` and "The dog sleeps." renders `lizmij 'riun` -- the verb
itself differs (`'riune` vs `'riun`), and each reads back correctly (`dogs sleep`, `dog sleep`). In `s10`
(suffix class marking), "I see two dogs." renders `fut napuken ma nukot'imu'ip nukot'imu'ipik`: the
repeater classifier `nukot'imu'ip` and the head noun `nukot'imu'ipik` both carry the class suffix, differing
only in the head noun's own accusative case marking, and the sentence reads back as `I see two dog` --
one "dog", not two.

**Aspect/mood follow-ups, second round.** A periphrastic auxiliary word can now agree with the subject
like a real auxiliary "have"/"has", per language, instead of always being an invariant particle; and the
ordinary negative suffix can now mark a non-finite verb form (infinitive, nominalized...), not only a
finite one -- a bare infinitival complement, which has no finite verb of its own, previously always fell
back to the plain "not" particle even in a suffix-negating language. Verified with `--llm fake` on
`--seed 56 --prompt p` as `s13` (agreeing auxiliary):

```bash
conlang translate "I saw the river." --lang s13 --to conlang --llm fake
conlang translate "He saw the river." --lang s13 --to conlang --llm fake
```

`s13`'s past auxiliary itself changes with the subject -- `lan̄mimas kāwim hyúkîs nêrêo dỳr` ("I saw the
river") against `lan̄mias kāwi sēkhlás nêrêo dỳr` ("he saw the river"): the auxiliary `kāwim`/`kāwi`
differs (not just the main verb's own, separately-differing agreement suffix), and each reads back
correctly (`saw I river`, `saw he river`). The negative non-finite suffix is verified directly (the fake
planner has no free-text shape for a negated bare infinitive):
`test_a_negated_infinitive_carries_the_suffix_not_a_bare_particle` and
`test_the_negated_infinitive_decodes_with_the_negative_flag` in `test_aspect_followups2.py`.

**Negative existentials.** "There is no X" (and, in a `dative_be` language, "A has no B") can now use one
dedicated word for the whole predicate instead of the ordinary negated existential/copula plus a separate
"not". Verified with `--llm fake` on `--seed 2 --prompt p` as `s14`:

```bash
conlang translate "There is a dog." --lang s14 --to conlang --llm fake
conlang translate "There is no dog." --lang s14 --to conlang --llm fake
```

`s14`'s positive existential is the ordinary 3-word construction, `ts'sēyi fyaě kỉkngẻyeaa`; the negative
one collapses to two words, `ghû fyaě` -- one dedicated word (`ghû`) for the whole negated predicate,
reading back as `does not exist dog`.

**Affix evolution: grammaticalization and fusion.** `conlang generate --evolve-from`/`--years` (see
"Evolution" above) can now, the longer the time depth, (1) grammaticalize a periphrastic auxiliary word
into a bound tense/aspect/mood suffix -- a real, common drift (Latin "cantare habeo" > French
"chanter-ai" > "-ai") -- once that auxiliary has actually been coined by some earlier translation (an
auxiliary a language has never needed has no word yet to grammaticalize); and (2) grow `suppletive_past`
over time, from the same fixed candidate list generation itself draws from, since real languages keep
accumulating irregularity. Verified end to end:

```bash
conlang generate --name base1 --seed 1 --prompt p --llm fake
conlang translate "I saw the river." --lang base1 --to conlang --llm fake
conlang generate --name evolved1 --evolve-from base1 --years 8000 --seed 2 \
  --prompt "evolved forward 8000 years" --llm fake
conlang translate "I saw the river." --lang evolved1 --to conlang --llm fake
```

`base1` has "past" as a periphrastic auxiliary; translating first coins its `aux-past` word. Evolved 8000
years (seed 2), "past" is gone from `periphrastic_labels` and `evolved1` renders "I saw the river." as
`gogah hap kuyebdaru madobiaiy` -- four words, no separate auxiliary -- reading back as `I river saw`.

**Suffix concatenation collisions.** A second, narrower collision-resolution pass now also catches a
suffix *concatenation* (e.g. tense+agreement) that happens to spell the same as some other, single
affix -- suffixes were previously only checked one at a time, so e.g. an accusative-case suffix plus a
plural-number suffix could spell exactly like an unrelated dual-number suffix. Measured directly (not a
CLI-visible change): across 60 generated languages, this dropped the number of such residual collisions
from 59 (11 of 60 seeds affected) to 26 (9 of 60 seeds) -- a real reduction, not a full fix, since only
pairs from different fields are checked and a very small phoneme inventory can run out of free shapes;
see `test_resolve_collisions_also_fixes_a_two_affix_concatenation` in `test_aspect_followups2.py`.

**Voice follow-ups, second round.** An impersonal verb now has no subject at all in the plan (not just
no subject agreement); an applicative verb's promoted beneficiary now triggers the verb's own object
agreement in a language that has it, a real valency-changing effect (this also surfaced and fixed a
decode-search gap: voice and object agreement were never tried together before). Verified with
`--llm fake` on `--seed 1 --prompt p` as `s15` (impersonal) and `--seed 3 --prompt p` as `s16`
(applicative + object agreement):

```bash
conlang translate "Someone dances." --lang s15 --to conlang --llm fake
conlang translate "I cook for him." --lang s16 --to conlang --llm fake
```

`s15` renders "Someone dances." as the single word `gazopuyar` -- no subject word at all -- reading
back as `one dances`. `s16` renders "I cook for him." as `mipap yiyadusu-am`: the beneficiary "him" is
pro-dropped (recoverable from the verb's own object agreement, exactly like an ordinary object would
be), and it reads back correctly as `I cook for him`.

**Comparison follow-ups, second round.** A negative degree ("less big [than Y]", "least big") and a
sufficiency degree ("big enough" -- the one degree word that follows the adjective, not precedes it);
an equative's own standard case, rolled independently of the comparative's. Verified with `--llm fake`
on `--seed 3 --prompt p` as `s18` (sufficiency as a suffix, negative degree as a word) and
`--seed 39 --prompt p` as `s17` (the equative's own case, different from the comparative's own
particle strategy):

```bash
conlang translate "The dog is big enough." --lang s18 --to conlang --llm fake
conlang translate "The dog is less big than the cat." --lang s18 --to conlang --llm fake
conlang translate "The dog is as big as the cat." --lang s17 --to conlang --llm fake
conlang translate "The dog is bigger than the cat." --lang s17 --to conlang --llm fake
```

`s18`'s "big enough" renders as one suffixed word (`stazaumbu:k`, against the bare `stazu:k` for "big"
alone) and reads back as `dog is big enough`; "less big than the cat" reads back as `dog is less big
than cat`. `s17` marks the equative's own standard with the locative case (rolled independently) while
the comparative, in the very same language, still uses the particle "than" -- `bigger than the cat`
renders with a separate `than`-glossed word and reads back as `dog is more big than cat`, while
"as big as the cat" carries no such word at all, the standard instead taking the locative case, and
reads back (via the plain, not-yet-fluent decode text) as `dog is as cat big`.

**Topic/focus and information structure (Discourse follow-up).** "As for the cat, it sleeps" is a
topicalized sentence: the topic noun phrase is fronted and, in a language that rolled one, followed by
a dedicated topic particle; the main clause's own subject pronoun, coreferent with the topic, is
dropped. Verified with `--llm fake` on `--seed 2 --prompt p` as `s19` (has a topic particle) and
`--seed 1 --prompt p` as `s20` (fronts the topic but marks it with nothing, like Mandarin):

```bash
conlang translate "As for the cat, it sleeps." --lang s19 --to conlang --llm fake
conlang translate "As for the cat, it sleeps." --lang s20 --to conlang --llm fake
```

`s19` renders it as `sīyoi knaỉ kne féyeoiaa`, reading back as `as for cat sleep` -- the particle
(`kne`) is recognized on decode and prepended as "as for"; the resumptive subject is gone from both
the render and the reading (recovered instead from the verb's own agreement, same as any other
pro-dropped subject). `s20` renders it as `hapx hailx yozluyar`, reading back as `cat sleep` -- the
topic noun is still fronted (ahead of the verb, exactly as in `s19`) but, with no particle to recognize,
decode has no signal that it was ever a topic rather than an ordinary subject -- a documented
limitation of the unmarked strategy, not a bug.

**Politeness/honorific registers, second round (Discourse follow-up).** "The professor sleeps" marks
the verb with the *same* politeness affix as addressee politeness ("you (polite) sleep"), reusing it
for a subject-referent honorific instead of inventing a second one. Verified with `--llm fake` on
`--seed 5 --prompt p` as `s21` (`referent_honorifics` and `verb_politeness` both rolled true):

```bash
conlang translate "The professor sleeps." --lang s21 --to conlang --llm fake
conlang translate "The dog sleeps." --lang s21 --to conlang --llm fake
```

"The professor sleeps." renders as `nuhim1tal3 hiwinger`; "The dog sleeps." as `repe3nuw hiwar` -- the
two verbs differ by more than the noun-class agreement suffix every subject here would get regardless
(this language also has noun classes, masculine/feminine): decoding each verb form directly shows the
professor's carries the polite affix (`polite=True`) and the dog's doesn't (`polite=False`), even
though neither sentence addresses anyone as "you" at all. Both still read back in plain English as
`professor sleep`/`dog sleep` -- the "(polite)" distinction is an annotation for the real-LLM fluency
pass, not shown in the rough `--llm fake` decode text (the same way "(comparative)" etc. aren't).

**Reported speech, second round (Discourse follow-up).** "He said that she was late" marks the
complement clause with a dedicated quotative particle, additional to (not replacing) whatever "that"
marking the language already has -- only when the governing verb is a speech verb ("say", "tell",
"claim", ...), never a factive/epistemic one ("know", "want", "see"). Verified with `--llm fake` on
`--seed 2 --prompt p` as `s22` (`quotative_particle` rolled true):

```bash
conlang translate "He said that she was late." --lang s22 --to conlang --llm fake
conlang translate "He knew that she was late." --lang s22 --to conlang --llm fake
```

"He said that she was late." renders as `nē fyě hmēyoiaa hù fnyàngûyi fyě kỉkngẻyoiaa nē ya` -- the
trailing `ya` is the quotative particle, present only here. "He knew that she was late." renders as
`nē fyě hủfyǐyoiaa hù fnyàngûyi fyě kỉkngẻyoiaa nē`, otherwise near-identical, with no trailing particle
at all: "knew" isn't a speech verb, so the complement clause it governs is an ordinary "that"-clause,
not reported speech. Both decode in plain `--llm fake` text the same way regardless (the particle is
swallowed silently on decode, like the question particle) -- the distinction only shows up as a
"(quoted speech)" annotation in the real-LLM fluency prompt, the same way "(polite)" does above.
