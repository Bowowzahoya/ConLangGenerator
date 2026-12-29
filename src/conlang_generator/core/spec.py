"""The resolved generation request: a free-text prompt, an LLM-classified
graded reading of it (``traits``), and explicit hard overrides.

Two structurally separate channels feed generation, and they must not be
confused:

- ``traits`` comes from ``generation/prompt_classifier.py`` reading
  ``prompt``. Its values scale directly to probability (see ``TraitProfile``
  and ``generation/trait_bias.py``) -- a confident reading behaves close to
  a guarantee, but the classifier is calibrated to rarely be that confident.
  It's inference, not a command.
- ``force_tonal``/``forced_orthography`` come only from explicit CLI flags
  (default ``False``/all-``None``) and guarantee their outcome outright
  regardless of the prompt or the classifier's assessment. This is the
  unconditional channel testing should use. (``force_isolated``/
  ``force_high_altitude`` used to live here too, but were removed: every
  consumer read them as `1.0 if force else biased_probability(base_rate,
  trait)`, and `biased_probability` already reaches exactly `1.0` at
  `trait=1.0` -- so setting `isolation`/`altitude` to `1.0` via a trait
  override was already byte-identical to the force flag, making the flag
  pure duplication, not a distinct capability.)

``seed_examples`` is a third, similarly explicit channel: literal words a
user supplies (not inferred, not probabilistic) that must appear verbatim
in the generated lexicon -- see ``generation/seed_examples.py`` for how
``ipa`` gets filled in when not given directly.
"""

from __future__ import annotations

from pydantic import BaseModel

from conlang_generator.core.lexicon import PartOfSpeech
from conlang_generator.core.phonology import PhonotacticsForce
from conlang_generator.core.romanization import OrthographyForce
from conlang_generator.core.script import ScriptGridForce, ScriptTraitsForce
from conlang_generator.core.traits import TraitProfile
from conlang_generator.llm.pricing import DEFAULT_MODEL


class SeedForm(BaseModel, frozen=True):
    """A user-given irregular (suppletive) form of a ``SeedExample``, e.g.
    the word's own irregular past tense -- appears verbatim, the same
    guarantee the base word already has. See ``generation/seed_examples.
    py``'s ``CELL_POS`` for the fixed cell vocabulary."""

    cell: str
    """``"plural"`` (noun), ``"past"`` (verb), or ``"comparative"``/
    ``"superlative"`` (adjective) -- the same vocabulary ``generation.
    voice_np_gen.SUPPLETIVE_SUFFIXES`` already uses for its own hardcoded
    irregular forms. A cell that doesn't match its own ``SeedExample``'s
    own ``pos`` is rejected rather than guessed (see ``generation/
    seed_examples.py``'s ``valid_forms``)."""
    form: str
    """The user's own spelling of this form, verbatim."""
    ipa: str | None = None
    """Explicit pronunciation if given; ``None`` means ``resolve_seed_
    examples`` guesses one, the same way it already does for the parent
    ``SeedExample.ipa``."""


class SeedExample(BaseModel, frozen=True):
    gloss: str
    form: str
    """The user's own spelling of the word -- orthography, not IPA."""
    ipa: str | None = None
    """Explicit pronunciation if the user gave one; ``None`` means
    ``generation/seed_examples.resolve_seed_examples`` should guess one
    from ``form`` before generation runs."""
    pos: PartOfSpeech | None = None
    """The word's part of speech, if the user gave one; ``None`` defaults
    to ``PartOfSpeech.NOUN`` at coinage (``generator.py``) -- today's
    pre-existing behavior, unchanged for any caller that never sets this."""
    forms: tuple[SeedForm, ...] = ()
    """User-given irregular (suppletive) forms of this word -- empty means
    every grammatical form is derived regularly, today's pre-existing
    behavior. See ``SeedForm``."""


class GenerationSpec(BaseModel, frozen=True):
    prompt: str = ""
    """Free-text description read by `generation.prompt_classifier.classify_prompt`. Blank is a
    first-class choice, not an error -- it skips that classifier call entirely (nothing to
    classify), generating purely from `traits`/explicit `force_*` overrides and normal
    unconditioned rolls."""
    seed: int
    traits: TraitProfile = TraitProfile()
    force_tonal: bool = False
    force_own_script: bool | None = None
    """Unlike the three ``force_*`` flags above (which only ever *force
    on* -- there's no "force not tonal"), this is a genuine tri-state:
    ``None`` (the default) means "not forced, let ``traits.requested_
    own_script`` decide" (see that field's own docstring); ``True``/
    ``False`` force generating (or not generating) an invented script
    outright, regardless of what the prompt says. Consulted by
    ``generation.script_gen.should_generate_script``."""
    forced_orthography: OrthographyForce = OrthographyForce()
    """Same unconditional channel as the ``force_*`` fields above, for the
    romanization layer specifically -- see ``OrthographyForce``'s own
    docstring. All-``None`` (the default) means "not forced, let
    ``traits.source_languages``/``traits.requested_orthography_style``/
    the normal roll decide" -- see ``generation/romanization_gen.py``."""
    forced_script_traits: ScriptTraitsForce = ScriptTraitsForce()
    """Same unconditional channel again, one level more granular: forces
    individual ``ScriptTraits`` dials (roundedness, weight, ...) rather
    than whether a script is generated at all (that's still
    ``force_own_script`` above). All-``None`` (the default) means "not
    forced, let ``generation.script_gen.roll_script_traits`` decide" --
    only consulted when a script is actually generated."""
    forced_script_grid: ScriptGridForce = ScriptGridForce()
    """Same unconditional channel once more, for a script's own discrete grid shape(s) instead of its
    graded dials (that's still ``forced_script_traits`` above) -- a separate model, not folded into
    ``ScriptTraitsForce``, since a grid shape is an ``(x, y)`` cell-count pair, not a float. All-
    ``None`` (the default) means "not forced, let ``generation.script_gen.generate_script`` roll the
    main grid normally and the diacritic grid match it" -- only consulted when a script is actually
    generated."""
    forced_phonotactics: PhonotacticsForce = PhonotacticsForce()
    """Same unconditional channel again, for a single symbol's own onset/
    coda positional behavior -- see ``PhonotacticsForce``'s own docstring.
    All-empty (the default) means "not forced, let the normal reference-
    profile-driven roll in ``generation/phonology_gen.py`` decide"."""
    seed_examples: tuple[SeedExample, ...] = ()
    """Literal words the user supplied; always fully resolved (``ipa`` set)
    by the time this reaches ``generate_language`` -- see
    ``cli/main.py``'s ``generate`` command."""
    allow_all_caps: bool = False
    """Opt-in gate (default off) for `romanization_gen`'s all-caps POS
    roll -- unlike `force_*` above, this *permits* a possibility rather
    than forcing one: no real language renders whole word classes in full
    caps, so a plain run should never produce one unless the user asks."""
    word_selection: str = "algorithmic"
    """How the final pick among a word's already-built, already-valid
    candidate spellings is made -- ``"algorithmic"`` (default): a uniform
    seeded-rng pick, no LLM call; ``"llm"``: sound-symbolism-informed pick
    via the configured LLM (batched into one request for the initial
    core vocabulary). Candidate *building* is algorithmic either way, and
    prompt classification always uses the configured LLM backend
    regardless -- this only governs the last pick. Also honored for words
    coined later during translation (``translation/expansion.py``)."""
    vocabulary_size: int = 400
    """How many meanings to pregenerate (a prefix of ``generation/
    lexicon_gen.ALL_MEANINGS``, most basic first; capped at what exists,
    and the grammatical essentials are always included). Words outside it
    are still coined on demand when translation needs them, then reused --
    see ``translation/expansion.py``."""
    foreign_names: str | None = None
    """How this language treats a foreign proper name met in translation:
    ``"keep"`` (used as written, Dutch-style) or ``"adapt"`` (re-fitted to
    this language's own sounds, Chinese-style). ``None`` (default) derives
    it from the matched ``source_languages`` (each profile's curated
    ``foreign_name_handling``), falling back to ``"keep"`` -- see
    ``translation/names.py``."""
    evolve_years: int | None = None
    """Years of sound change to run on the freshly generated language before
    it is returned (``generator.generate_evolved_language``). ``None``
    (default) falls back to the prompt-inferred ``traits.time_depth_years``;
    ``0`` forces no evolution. Real source-language words
    (``traits.source_word_strictness``) evolve like any other word."""
    classifier_model: str = DEFAULT_MODEL
    """Which LLM model ``prompt_classifier.classify_prompt`` used to read
    traits from the prompt -- recorded for inspectability only (``Language.
    spec`` is frozen after generation and the classifier never runs again
    for this language)."""
    word_selection_model: str = DEFAULT_MODEL
    """Which LLM model backs every "pick or fill in a word's form" task
    this language's generation, and later translation-time coinage, use:
    ``lexicon_gen``'s candidate-selection pick (``word_selection="llm"``),
    ``real_words_llm``'s real-word gap-filling, and ``seed_examples``'/
    ``names``' IPA-guessing for a seed word or a borrowed name. Reused at
    translation time (``translation/expansion.py``'s ``coin_word``,
    ``translation/names.py``'s ``make_name_entry``) the same way
    ``word_selection`` itself already is."""
    word_formation: str = "algorithmic"
    """How a gloss flagged by ``traits.compound_likelihood`` (compounding/
    derivation/ablaut-relatedness instead of a fresh root) decides *what*
    it's related to -- ``"algorithmic"`` (default): looks the gloss up in
    the curated ``generation.word_relations.WORD_RELATIONS`` table, no LLM
    call; ``"llm"``: asks the configured LLM to name the 1-2 component
    English glosses instead, reaching any gloss, not just a pre-tabulated
    one. Same "off by default, no cost unless asked" shape as
    ``word_selection``, and a genuinely separate decision from it: this is
    about *what a word is built from*, ``word_selection`` is about picking
    among already-built candidate spellings. Consulted during initial core-
    vocabulary generation and later translation-time coinage alike (see
    ``generation.derivation_gen``)."""
