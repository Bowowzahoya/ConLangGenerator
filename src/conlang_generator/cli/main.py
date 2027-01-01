from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import typer

from conlang_generator.core.romanization import (
    ExoticSymbolStyle,
    OrthographyForce,
    SyllableBoundaryMarker,
    ToneMarkingStrategy,
    VowelLengthStrategy,
)
from conlang_generator.core.language import Language
from conlang_generator.core.lexicon import PartOfSpeech
from conlang_generator.core.phonology import PhonotacticsForce
from conlang_generator.core.script import SCRIPT_TRAIT_RANGE, ScriptGridForce, ScriptTraits, ScriptTraitsForce
from conlang_generator.core.spec import GenerationSpec, SeedExample, SeedForm
from conlang_generator.core.traits import GRADED_TRAIT_FIELDS, PHONOLOGY_ONLY_TRAIT_FIELDS
from conlang_generator.generation.generator import (
    generate_evolved_language,
    generate_language,
    regenerate_orthography,
    regenerate_phonology,
    regenerate_phonology_adapt_words,
    regenerate_romanization,
    regenerate_script,
)
from conlang_generator.generation.lexicon_gen import ALL_MEANINGS
from conlang_generator.generation.prompt_classifier import classify_prompt
from conlang_generator.generation.real_words import strictness_warnings
from conlang_generator.generation.reference_languages import (
    blend_toward_reference,
    match_profiles_weighted,
    resolve_axis_weights,
    resolve_named_weight_overrides,
)
from conlang_generator.generation.romanization_gen import ORTHOGRAPHY_STYLE_NAMES
from conlang_generator.generation.seed_examples import (
    CELL_POS,
    parse_bulk_seed_examples,
    parse_seed_forms,
    phonotactic_mismatch_warnings,
    resolve_seed_examples,
    unused_suppletive_form_warnings,
)
from conlang_generator.generation.sound_change import evolve_language
from conlang_generator.generation.tone_sandhi import apply_sandhi
from conlang_generator.llm.factory import build_llm_client
from conlang_generator.llm.pricing import DEFAULT_MODEL
from conlang_generator.script.font_builder import build_font
from conlang_generator.script.script_render import describe_glyph
from conlang_generator.speech import articulation, engine_selection, reader, sentence_synthesis, tts_cache
from conlang_generator.speech.pregenerate import pregenerate_audio
from conlang_generator.speech.sapi_worker import SapiWorker
from conlang_generator.speech.tts import PiperTTSClient, available_engine_kinds, build_tts_client, pronunciation_warnings
from conlang_generator.storage.yaml_backend import YamlLanguageRepository
from conlang_generator.translation.translator import translate_to_conlang, translate_to_english

app = typer.Typer(help="Generate constructed languages and translate to/from English.")

LANGUAGES_DIR = Path("conlangs")
CACHE_DIR = Path(".cache")
SCRIPT_TRAIT_FIELDS: tuple[str, ...] = tuple(ScriptTraits.model_fields)
"""The 18 ``ScriptTraits`` dial names, in declaration order -- the
``--script-trait`` flag's own allowlist, the ``ScriptTraits`` analogue of
``GRADED_TRAIT_FIELDS``."""

_GRID_SHAPE_CHOICES: dict[str, tuple[int, int]] = {"2x2": (2, 2), "1x1": (1, 1), "2x1": (2, 1), "1x2": (1, 2)}


def _parse_grid_shape(value: str, flag_name: str) -> tuple[int, int]:
    """Parses one ``--script-grid``/``--script-diacritic-grid`` value against ``_GRID_SHAPE_CHOICES``
    -- a clear error, not a crash, same role ``_parse_trait_overrides`` already plays for
    ``--script-trait``'s own numeric range checks."""
    shape = _GRID_SHAPE_CHOICES.get(value)
    if shape is None:
        typer.echo(
            f"error: {flag_name} must be one of {', '.join(_GRID_SHAPE_CHOICES)}, got: {value}", err=True,
        )
        raise typer.Exit(code=1)
    return shape


def _repository() -> YamlLanguageRepository:
    return YamlLanguageRepository(LANGUAGES_DIR)


def _client(llm: str):
    try:
        return build_llm_client(kind=llm, cache_dir=CACHE_DIR)
    except ValueError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


def _merge_source_languages(
    existing_names: tuple[str, ...],
    existing_weights: tuple[float, ...],
    cli_entries: list[str],
) -> tuple[tuple[str, ...], tuple[float, ...]]:
    """Merges the classifier's own inferred ``source_languages``/
    ``source_language_weights`` with ``--source-language`` CLI entries,
    each optionally suffixed ``:WEIGHT`` (e.g. ``"French:0.7"``) --
    unsuffixed entries (bare ``"French"``) carry no weight opinion of
    their own. A name already present keeps its existing weight unless
    this CLI entry explicitly supplies one (a bare CLI repeat of an
    already-classifier-inferred language shouldn't silently overwrite
    that inferred weight with a default ``1.0``); a genuinely new name
    with no explicit weight defaults to ``1.0``, the same "unweighted
    means equal" fallback ``match_profiles_weighted`` already applies.
    Order is preserved, first-seen wins position (mirrors the plain
    ``dict.fromkeys`` dedup this replaces)."""
    weight_by_name: dict[str, float] = {
        name: (existing_weights[i] if i < len(existing_weights) else 1.0) for i, name in enumerate(existing_names)
    }
    order = list(existing_names)
    for entry in cli_entries:
        name, _, raw_weight = entry.partition(":")
        name = name.strip()
        if name not in weight_by_name:
            order.append(name)
            weight_by_name[name] = 1.0
        if raw_weight:
            try:
                weight_by_name[name] = float(raw_weight)
            except ValueError:
                typer.echo(f"error: --source-language weight must be a number, got {entry!r}", err=True)
                raise typer.Exit(code=1) from None
    return tuple(order), tuple(weight_by_name[name] for name in order)


def _parse_axis_weight_overrides(
    source_languages: tuple[str, ...], base_weights: tuple[float, ...], cli_entries: list[str], flag: str
) -> tuple[float, ...]:
    """Resolves repeatable ``flag`` entries (``NAME=VALUE``) into a full
    per-axis weight tuple aligned to ``source_languages``, via ``reference_
    languages.resolve_named_weight_overrides`` -- unlike ``--source-
    language`` itself, ``NAME`` must already be one of ``source_languages``
    (an axis override reweights, never introduces, a language). ``()`` when
    ``cli_entries`` is empty, so the field's own "empty means inherit"
    fallback (``resolve_axis_weights``) applies untouched."""
    if not cli_entries:
        return ()
    overrides: dict[str, float] = {}
    for entry in cli_entries:
        name, sep, raw_value = entry.partition("=")
        name = name.strip()
        if not sep:
            typer.echo(f"error: {flag} must be 'NAME=VALUE', got {entry!r}", err=True)
            raise typer.Exit(code=1)
        try:
            overrides[name] = float(raw_value)
        except ValueError:
            typer.echo(f"error: {flag} value must be a number, got {entry!r}", err=True)
            raise typer.Exit(code=1) from None
    try:
        return resolve_named_weight_overrides(source_languages, base_weights, overrides)
    except ValueError as exc:
        typer.echo(f"error: {flag} {exc}", err=True)
        raise typer.Exit(code=1) from None


def _parse_enum_option(raw: str | None, enum_cls: type, flag: str):
    if raw is None:
        return None
    # Looked up by member *name* (lowercased), not `.value` -- for every
    # enum here the two already coincide (e.g. VowelLengthStrategy.DOUBLING
    # = "doubling"), except SyllableBoundaryMarker.NONE, whose value is
    # deliberately "" (so it doubles as the literal marker text to insert)
    # rather than the CLI-typed word "none".
    try:
        return enum_cls[raw.upper()]
    except KeyError:
        valid = ", ".join(member.name.lower() for member in enum_cls)
        typer.echo(f"error: {flag} must be one of {valid}, got {raw!r}", err=True)
        raise typer.Exit(code=1) from None


def _parse_trait_overrides(
    raw_entries: list[str],
    valid_names: tuple[str, ...] = GRADED_TRAIT_FIELDS,
    flag: str = "--trait",
    range_of: Callable[[str], tuple[float, float]] = lambda _name: (-1.0, 1.0),
) -> dict[str, float]:
    """Parses repeatable ``FLAG NAME=VALUE`` entries into a
    ``model_copy(update=...)`` payload. ``NAME`` must be one of ``valid_names``,
    defaulting to ``GRADED_TRAIT_FIELDS`` (the 15 worldbuilding traits,
    for ``--trait`` itself) --
    ``source_language_strictness``/``source_word_strictness`` already have
    their own dedicated ``--strictness``/``--word-strictness`` flags, so
    aren't accepted here too, one way to set each rather than two.
    Reused for ``--script-trait`` against ``ScriptTraits.model_fields``
    instead -- the validation/parsing is identical, only the allowed names,
    the flag named in an error, and (via ``range_of``) each name's own
    valid range differ. ``range_of`` defaults to a fixed bipolar
    ``-1.0..1.0`` for every name (``--trait``'s own worldbuilding fields,
    all genuinely bipolar); ``--script-trait`` passes ``core.script.
    SCRIPT_TRAIT_RANGE.__getitem__`` instead, since a few of its dials are
    unipolar ``0.0..1.0`` (no meaningful negative pole -- see that
    constant's own docstring). A later entry for the same name overrides an
    earlier one, the same permissive "last one wins" simplicity
    ``--source-language``'s own weight suffix already has."""
    overrides: dict[str, float] = {}
    for entry in raw_entries:
        name, sep, raw_value = entry.partition("=")
        name = name.strip()
        if not sep or name not in valid_names:
            valid = ", ".join(valid_names)
            typer.echo(f"error: {flag} must be 'NAME=VALUE' with NAME one of {valid}, got {entry!r}", err=True)
            raise typer.Exit(code=1)
        try:
            value = float(raw_value)
        except ValueError:
            typer.echo(f"error: {flag} value must be a number, got {entry!r}", err=True)
            raise typer.Exit(code=1) from None
        lo, hi = range_of(name)
        if not lo <= value <= hi:
            typer.echo(f"error: {flag} value for {name!r} must be between {lo} and {hi}, got {entry!r}", err=True)
            raise typer.Exit(code=1)
        overrides[name] = value
    return overrides


def _parse_frequency_overrides(raw_entries: list[str], flag_name: str) -> tuple[tuple[str, float], ...]:
    """Parses repeatable ``FLAG_NAME SYMBOL=MULTIPLIER`` entries, shared by
    ``--force-coda-frequency`` (``PhonotacticsForce.coda_frequency_
    multiplier``) and ``--force-nucleus-frequency`` (``PhonotacticsForce.
    nucleus_frequency_multiplier``) -- the two are positional mirrors of
    each other and parse identically, only the target field differs.
    Unlike ``_parse_trait_overrides``, ``SYMBOL`` is any literal IPA
    string, not checked against a fixed allowlist (there's no closed set
    of possible phoneme symbols worth enumerating here) -- only the
    multiplier's own numeric shape is validated. A later entry for the
    same symbol overrides an earlier one, same permissive rule as every
    other repeatable NAME=VALUE flag."""
    overrides: dict[str, float] = {}
    for entry in raw_entries:
        symbol, sep, raw_value = entry.partition("=")
        symbol = symbol.strip()
        if not sep or not symbol:
            typer.echo(f"error: {flag_name} must be 'SYMBOL=MULTIPLIER', got {entry!r}", err=True)
            raise typer.Exit(code=1)
        try:
            value = float(raw_value)
        except ValueError:
            typer.echo(f"error: {flag_name} multiplier must be a number, got {entry!r}", err=True)
            raise typer.Exit(code=1) from None
        if value < 0.0:
            typer.echo(f"error: {flag_name} multiplier must be >= 0, got {entry!r}", err=True)
            raise typer.Exit(code=1)
        overrides[symbol] = value
    return tuple(overrides.items())


def _parse_cluster_overrides(raw_entries: list[str]) -> tuple[tuple[str, ...], ...]:
    """Parses repeatable ``--force-exclude-cluster SYM,SYM[,SYM...]``
    entries for ``PhonotacticsForce.exclude_clusters``. Comma-separated
    (not the bare-concatenation the rest of this module reads IPA off
    of) since a single symbol can itself be multiple characters (e.g.
    ``kʰ``) -- there's no way to tell where one symbol ends and the next
    begins without a delimiter. Requires at least 2 symbols (a single
    excluded symbol belongs at ``--force-onset-exclude`` instead)."""
    clusters: list[tuple[str, ...]] = []
    for entry in raw_entries:
        symbols = tuple(s.strip() for s in entry.split(",") if s.strip())
        if len(symbols) < 2:
            typer.echo(
                f"error: --force-exclude-cluster must be 'SYM,SYM[,SYM...]' (at least 2 symbols), got {entry!r}",
                err=True,
            )
            raise typer.Exit(code=1)
        clusters.append(symbols)
    return tuple(dict.fromkeys(clusters))


def _parse_spelling_overrides(raw_entries: list[str]) -> tuple[tuple[str, str], ...]:
    """Parses repeatable ``--force-romanization SYMBOL=SPELLING`` entries
    for ``OrthographyForce.force_spellings``. ``SPELLING`` is any literal
    string (unlike ``_parse_frequency_overrides``'s numeric value), kept
    verbatim including surrounding case -- a later entry for the same
    symbol overrides an earlier one, same permissive rule as every other
    repeatable NAME=VALUE flag."""
    overrides: dict[str, str] = {}
    for entry in raw_entries:
        symbol, sep, spelling = entry.partition("=")
        symbol = symbol.strip()
        if not sep or not symbol or not spelling:
            typer.echo(f"error: --force-romanization must be 'SYMBOL=SPELLING', got {entry!r}", err=True)
            raise typer.Exit(code=1)
        overrides[symbol] = spelling
    return tuple(overrides.items())


def _parse_pos(text: str) -> PartOfSpeech:
    try:
        return PartOfSpeech(text.lower())
    except ValueError:
        options = ", ".join(p.value for p in PartOfSpeech)
        typer.echo(f"error: unknown part of speech {text!r} (expected one of: {options})", err=True)
        raise typer.Exit(code=1)


def _parse_seed_example(raw: str) -> SeedExample:
    if "=" not in raw:
        typer.echo(
            "error: --example must be 'gloss=form', 'gloss=form|ipa', 'gloss=form|ipa|pos' or "
            f"'gloss=form|ipa|pos|forms', got {raw!r}", err=True
        )
        raise typer.Exit(code=1)
    gloss, rest = raw.split("=", 1)
    parts = rest.split("|", 3)
    form = parts[0]
    ipa_text = parts[1] if len(parts) > 1 else ""
    pos_text = parts[2] if len(parts) > 2 else ""
    forms_text = parts[3] if len(parts) > 3 else ""
    pos = _parse_pos(pos_text.strip()) if pos_text.strip() else None
    forms = _parse_seed_example_forms(forms_text, pos or PartOfSpeech.NOUN) if forms_text.strip() else ()
    return SeedExample(gloss=gloss.strip(), form=form.strip(), ipa=(ipa_text.strip() or None), pos=pos, forms=forms)


def _parse_seed_example_forms(text: str, pos: PartOfSpeech) -> tuple[SeedForm, ...]:
    forms = parse_seed_forms(text)
    for form in forms:
        if CELL_POS.get(form.cell) is not pos:
            options = ", ".join(f"{cell} ({value.value})" for cell, value in CELL_POS.items())
            typer.echo(
                f"error: --example form cell {form.cell!r} is not valid for part of speech {pos.value!r} "
                f"(expected one of: {options})", err=True,
            )
            raise typer.Exit(code=1)
    return forms


def _pregenerate_with_progress(language: Language, kind: str) -> None:
    """`--pregenerate-audio`'s own CLI reporting: a heads-up for the
    engines with a real one-time startup cost before starting (see
    `speech.pregenerate`'s own docstring for the measured costs behind
    this warning), then a progress line every 25 words so a long run
    doesn't look hung, then a one-line summary."""
    if kind == "none":
        return
    total = len(language.lexicon.entries)
    if kind in ("sapi", "piper", "auto"):
        typer.echo(
            f"Pre-generating audio for {total} words via {kind} -- 'sapi'/'piper'/'auto' pay a one-time "
            "few-second startup cost (SAPI's own process startup, Piper's own voice load), not a per-word one."
        )
    else:
        typer.echo(f"Pre-generating audio for {total} words via {kind}...")

    def on_progress(done: int, done_total: int) -> None:
        if done % 25 == 0 or done == done_total:
            typer.echo(f"  ...{done}/{done_total}")

    summary = pregenerate_audio(language, kind, CACHE_DIR, on_progress=on_progress)
    failed_note = f" ({summary.failed} failed)" if summary.failed else ""
    typer.echo(f"Pre-generated audio for {summary.synthesized}/{summary.total} words via {kind}{failed_note}.")


@app.command()
def generate(
    prompt: str = typer.Option(
        "", "--prompt",
        help="Free-text description of the language. Optional -- omit it to generate purely from "
        "--trait/--seed-word/other explicit overrides and normal unconditioned rolls, with no "
        "classifier call at all.",
    ),
    name: str = typer.Option(..., "--name", help="Name to save the language under."),
    seed: int = typer.Option(0, "--seed", help="Random seed for reproducibility."),
    llm: str = typer.Option("fake", "--llm", help="LLM backend: fake or anthropic."),
    tonal: bool = typer.Option(False, "--tonal", help="Force phonemic tone (guaranteed, not just likely)."),
    own_script: str = typer.Option(
        "auto",
        "--own-script",
        help="Whether to generate an invented writing system/font for this language: 'auto' (infer from "
        "the prompt, default: no unless it explicitly asks), 'yes', or 'no'.",
    ),
    source_language: list[str] = typer.Option(
        [], "--source-language",
        help="Bias generation toward a known real language's palette (repeatable); merged with any the prompt implies. "
        "Optionally suffix a relative weight, e.g. --source-language 'French:0.7' --source-language 'German:0.3', "
        "for mixing more than one unevenly (weights need not sum to 1 -- normalized automatically). See --strictness.",
    ),
    phonology_source_language_weight: list[str] = typer.Option(
        [], "--phonology-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to whole-language phonology "
        "only (inventory membership/size, tone, stress, cross-position restrictions, syllable-border rules). "
        "Repeatable 'NAME=VALUE' (e.g. --phonology-source-language-weight 'Korean=0.9'); a named language not "
        "listed here keeps its --source-language weight. See --phonology-onset/-nucleus/-coda-source-language-weight "
        "for finer, position-scoped control within phonology itself.",
    ),
    phonology_onset_source_language_weight: list[str] = typer.Option(
        [], "--phonology-onset-source-language-weight",
        help="Per-axis override scoped to onset-only phonology (restricted onset consonants, onset cluster "
        "legality/attestation/probability, onset sampling-frequency multipliers). Repeatable 'NAME=VALUE'. Falls "
        "back to --phonology-source-language-weight, then --source-language's own weights.",
    ),
    phonology_nucleus_source_language_weight: list[str] = typer.Option(
        [], "--phonology-nucleus-source-language-weight",
        help="Per-axis override scoped to nucleus (vowel)-only phonology (nucleus sampling-frequency multipliers). "
        "Repeatable 'NAME=VALUE'. Falls back to --phonology-source-language-weight, then --source-language's own "
        "weights.",
    ),
    phonology_coda_source_language_weight: list[str] = typer.Option(
        [], "--phonology-coda-source-language-weight",
        help="Per-axis override scoped to coda-only phonology (coda-profile roll, restricted coda consonants, coda "
        "cluster legality/attestation/probability, coda sampling-frequency multipliers). Repeatable 'NAME=VALUE'. "
        "Falls back to --phonology-source-language-weight, then --source-language's own weights. E.g. "
        "--source-language Korean --source-language Mandarin --phonology-onset-source-language-weight 'Korean=1.0' "
        "--phonology-coda-source-language-weight 'Mandarin=1.0' leans onsets Korean and codas Mandarin.",
    ),
    romanization_source_language_weight: list[str] = typer.Option(
        [], "--romanization-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to spelling only (see "
        "--romanization-strictness for the companion pull-strength dial). Repeatable 'NAME=VALUE'.",
    ),
    grammar_source_language_weight: list[str] = typer.Option(
        [], "--grammar-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to grammar typology (word "
        "order, morphology type, articles, copula, adjective order). Repeatable 'NAME=VALUE'.",
    ),
    word_class_source_language_weight: list[str] = typer.Option(
        [], "--word-class-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to per-part-of-speech word-"
        "class systems (case/gender/noun class). Repeatable 'NAME=VALUE'.",
    ),
    real_word_source_language_weight: list[str] = typer.Option(
        [], "--real-word-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to real-word borrowing (see "
        "--word-strictness for the companion pull-strength dial). Repeatable 'NAME=VALUE'.",
    ),
    syllable_splice_source_language_weight: list[str] = typer.Option(
        [], "--syllable-splice-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to syllable splicing (which "
        "matched language's own real vocabulary donates syllables). Repeatable 'NAME=VALUE'.",
    ),
    typological_trait_source_language_weight: list[str] = typer.Option(
        [], "--typological-trait-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to the worldbuilding-trait "
        "nudge toward matched languages' own typical readings. Repeatable 'NAME=VALUE'.",
    ),
    foreign_name_source_language_weight: list[str] = typer.Option(
        [], "--foreign-name-source-language-weight",
        help="Per-axis override of --source-language's own relative weights, scoped to the foreign-name "
        "keep-vs-adapt policy vote. Repeatable 'NAME=VALUE'.",
    ),
    strictness: float = typer.Option(
        None, "--strictness",
        help="How closely to hew to --source-language's own phonology/orthography/grammar (0.0-1.0): 0 is today's soft, non-exclusive influence; 1.0 hard-restricts to (the union of) their own declared values. Only meaningful with --source-language (explicit or prompt-inferred); overrides the prompt-inferred value when given. See --romanization-strictness for the separate spelling-only dial.",
    ),
    romanization_strictness: float = typer.Option(
        None, "--romanization-strictness",
        help="A separate --strictness-shaped dial (0.0-1.0) for spelling only: how often a symbol adopts a matched "
        "--source-language's own curated romanization convention outright, instead of a structurally-generated or "
        "generic fallback rule. Independent of --strictness, which only governs phonology/grammar. Only meaningful "
        "with --source-language.",
    ),
    phoneme_size_strictness: float = typer.Option(
        None, "--phoneme-size-strictness",
        help="A separate --strictness-shaped dial (0.0-1.0) for the consonant/vowel inventory's own size only: how "
        "closely the generated inventory's phoneme *count* (not which ones) matches --source-language's own real "
        "size. 0 (default) leaves size to today's existing trait-driven draw; 1.0 pulls it to match the (weighted) "
        "source's own size exactly. Independent of --strictness, which governs which sounds are allowed, not how "
        "many. Only meaningful with --source-language.",
    ),
    phoneme_inventory_strictness: float = typer.Option(
        None, "--phoneme-inventory-strictness",
        help="A separate --strictness-shaped dial (0.0-1.0) for individual-symbol inventory membership only: how "
        "often an ungrouped symbol roll, an already-fired group's own per-member grading, and padding-to-the-floor "
        "all restrict to --source-language's own curated palette. 0 (default) leaves membership to today's "
        "existing draw. Deliberately narrower than --strictness, which still alone governs whether a whole group "
        "(ejective/uvular/aspirated/etc.) fires at all, plus clusters, tone, and vowel-harmony/word-accent. Only "
        "meaningful with --source-language.",
    ),
    phoneme_frequency_strictness: float = typer.Option(
        None, "--phoneme-frequency-strictness",
        help="The companion to --phoneme-inventory-strictness: not whether a symbol is in the inventory, but how "
        "closely its own in-word sampling frequency (separately for onset/nucleus/coda) tracks --source-language's "
        "own measured per-symbol frequency. 0 (default) leaves every symbol at its plain global-pool prevalence. "
        "Only meaningful with --source-language.",
    ),
    phoneme_character_inventory_strictness: float = typer.Option(
        None, "--phoneme-character-inventory-strictness",
        help="A separate --strictness-shaped dial (0.0-1.0) for marked-feature presence: does the generated "
        "inventory's own presence/absence of each marked feature (ejective, aspirated, pharyngealized, geminate, "
        "palatalized, breathy, click for consonants; long, diphthong, nasalized for vowels) match --source-"
        "language's own attested presence/absence -- e.g. 'this language has ejectives,' not 'what share of "
        "its stops are ejective' (see --phoneme-character-frequency-strictness for that). 0 (default) leaves "
        "this to today's existing draw. Only meaningful with --source-language.",
    ),
    phoneme_character_frequency_strictness: float = typer.Option(
        None, "--phoneme-character-frequency-strictness",
        help="The token-level companion to --phoneme-character-inventory-strictness (0.0-1.0): not whether a "
        "marked feature (ejective, aspirated, pharyngealized, geminate, palatalized, breathy, click for "
        "consonants; long, diphthong, nasalized for vowels) is in the inventory at all, but how closely the "
        "*share* of in-word sampling weight it commands, once it's in, tracks --source-language's own measured "
        "share, confidence-scaled down when too few tagged tiered symbols back the measurement. 0 (default) "
        "leaves every symbol's own sampling weight alone. Only meaningful with --source-language.",
    ),
    trait: list[str] = typer.Option(
        [], "--trait",
        help="Directly set one graded worldbuilding trait: 'NAME=VALUE', VALUE from -1.0 (evidence for the trait's "
        "opposite) to +1.0 (strong evidence for it), 0.0 = no opinion (repeatable, one per trait). Overrides that "
        "trait's own prompt-inferred value. NAME is one of: " + ", ".join(GRADED_TRAIT_FIELDS) + ". For "
        "source_language_strictness/source_word_strictness use --strictness/--word-strictness instead.",
    ),
    script_trait: list[str] = typer.Option(
        [], "--script-trait",
        help="Directly set one invented-script style dial: 'NAME=VALUE', VALUE from -1.0 to +1.0 (repeatable, "
        "one per dial). Overrides that dial's own seeded roll; only takes effect when a script is actually "
        "generated (see --own-script). NAME is one of: " + ", ".join(SCRIPT_TRAIT_FIELDS) + ".",
    ),
    script_grid: str = typer.Option(
        None, "--script-grid",
        help="Directly set the invented script's own main-letter grid shape: one of "
        + ", ".join(_GRID_SHAPE_CHOICES) + ". Overrides the normal seeded roll; only takes effect when a "
        "script is actually generated (see --own-script).",
    ),
    script_diacritic_grid: str = typer.Option(
        None, "--script-diacritic-grid",
        help="Directly set the invented script's own diacritic grid shape, independently of "
        "--script-grid: one of " + ", ".join(_GRID_SHAPE_CHOICES) + ". Defaults to matching the main "
        "letter's own grid shape when not given.",
    ),
    example: list[str] = typer.Option(
        [], "--example",
        help="Literal seed word: 'gloss=form', 'gloss=form|ipa', 'gloss=form|ipa|pos' (pos one of "
        f"{', '.join(p.value for p in PartOfSpeech)}; omit ipa with 'gloss=form||pos') or "
        "'gloss=form|ipa|pos|forms' to also give one or more of its own irregular (suppletive) forms -- "
        "'forms' is ';'-separated 'cell:form' or 'cell:form:ipa' entries, cell one of plural (noun), "
        "past/non_past/present/future (verb), comparative/superlative (adjective), or accusative/"
        "ergative/genitive/dative/locative (pronoun, gloss must itself be a personal pronoun -- "
        "I/you/he/she/it/we/they/...); a verb-tense or pronoun-case cell the generated language doesn't "
        "end up having is kept in the lexicon but warned about as unused (only plural/past/comparative/ "
        "superlative are always live). E.g. 'walk=zim|zim|verb|past:zanu' -- repeatable. Always appears "
        "verbatim in the lexicon.",
    ),
    examples_file: Path = typer.Option(
        None, "--examples-file",
        help="CSV file of seed words, one per line: gloss,form[,ipa[,pos[,forms]]] (an optional header row "
        "starting with 'gloss' is skipped; 'forms' is the same ';'-separated 'cell:form[:ipa]' syntax as "
        "--example, and a form whose cell doesn't match the row's own pos is dropped rather than erroring). "
        "Combined with any --example flags, which are applied after the file's rows.",
    ),
    examples_source_weight: float = typer.Option(
        None, "--examples-source-weight",
        help="A multiplier (0.0-1.0) on the automatic, word-count-based weight your own --example/"
        "--examples-file words already carry as a phonological source (syllable shape, cluster identity, "
        "per-position frequency tiers) once their IPA is resolved -- not a replacement for that automatic "
        "weight, just a way to turn it up or down. 1.0 (default) reproduces today's existing unconditional "
        "behavior exactly; 0.0 drops their phonological influence entirely (e.g. words given only to fix "
        "irregular forms). Only meaningful alongside resolved seed words.",
    ),
    cluster_inventory_strictness: float = typer.Option(
        None, "--cluster-inventory-strictness",
        help="How hard a legal onset/coda cluster set (pairs, triples, and quads alike), and whether a "
        "cluster onset/coda exists at all, pulls toward the matched source language(s)' own curated "
        "attested clusters -- roadmap section 2's 'Size'/'Identity' levels, split out of the generic "
        "--source-language-strictness so it can be turned up/down independently of everything else that "
        "dial controls. Unset (default) falls back to --source-language-strictness exactly as before this "
        "flag existed.",
    ),
    cluster_frequency_strictness: float = typer.Option(
        None, "--cluster-frequency-strictness",
        help="Once a cluster is legal, how hard its own in-word sampling weight pulls toward how often real "
        "words in the matched source language(s) actually use that specific cluster, mined from their own "
        "curated vocabulary. 0.0 (default) is a no-op -- a cluster's weight stays just the product of its "
        "members' own individual prevalence, blind to the cluster's own identity.",
    ),
    syllable_border_selection_strictness: float = typer.Option(
        None, "--syllable-border-selection-strictness",
        help="Roadmap section 5: how hard the syllable-border rule lottery (deciding which rules this "
        "language has at all -- see --syllable-border-rule-count) pulls toward a matched source language's "
        "own curated rules, instead of treating the whole curated pool as one flat, unweighted lottery for "
        "everyone. Its own dedicated dial -- unset (default 0.0) means a named source gets no extra pull.",
    ),
    syllable_border_strictness: float = typer.Option(
        None, "--syllable-border-strictness",
        help="Roadmap section 5: once this language's own syllable-border rule set is decided, how often "
        "*each* of those rules fires on a word whose structure meets its trigger. Unset (default) uses each "
        "selected rule's own curated real-world reliability individually (most are categorical -- always "
        "fire) rather than one flat rate for every rule; an explicit value overrides every selected rule "
        "uniformly instead.",
    ),
    syllable_border_rule_count: int = typer.Option(
        None, "--syllable-border-rule-count",
        help="Roadmap section 5: how many syllable-border rules this language ends up with, pinned exactly "
        "(clamped to however many are actually curated). Unset (default) -- every curated rule, from every "
        "profile, rolls independently for inclusion, nudged toward a matched source's own rules by "
        "--source-language-strictness, so the resulting count is itself random.",
    ),
    force_onset_exclude: list[str] = typer.Option(
        [], "--force-onset-exclude",
        help="Force a literal IPA symbol out of onset position entirely, guaranteed regardless of the normal "
        "reference-profile-driven roll (repeatable). For a symbol with no real-language precedent for where "
        "it belongs in a syllable -- e.g. a uvular stop you want to read as coda-only -- see also "
        "--force-coda-frequency.",
    ),
    force_coda_frequency: list[str] = typer.Option(
        [], "--force-coda-frequency",
        help="Force a literal IPA symbol's own in-word sampling weight for coda position: 'SYMBOL=MULTIPLIER' "
        "(repeatable), e.g. --force-coda-frequency 'q=4.0' to make an already-legal coda consonant show up "
        "noticeably more often than its own base prevalence would otherwise give it. 1.0 is a no-op; "
        "overrides any normally-resolved multiplier for the same symbol.",
    ),
    force_exclude_cluster: list[str] = typer.Option(
        [], "--force-exclude-cluster",
        help="Force a specific multi-symbol cluster out of the legal onset/coda candidate pool entirely, "
        "comma-separated IPA symbols, e.g. --force-exclude-cluster 'p,p' to ban a doubled /p/ cluster "
        "(repeatable). Also blocks the same two symbols from landing across a syllable boundary (a coda "
        "immediately before a matching onset). Unlike --identical-consonant-avoidance, this is an outright "
        "ban, not a downweight.",
    ),
    force_exclude_sound: list[str] = typer.Option(
        [], "--force-exclude-sound",
        help="Force a literal IPA symbol out of the consonant inventory entirely (repeatable), e.g. "
        "--force-exclude-sound \"tʼ\" --force-exclude-sound \"pʼ\" to ban a whole sound -- not just from onset "
        "(--force-onset-exclude only restricts position) or one specific cluster (--force-exclude-cluster) -- "
        "so it never appears in the generated phonology or any coined word at all.",
    ),
    force_exclude_vowel: list[str] = typer.Option(
        [], "--force-exclude-vowel",
        help="The vowel-inventory mirror of --force-exclude-sound -- force a literal IPA vowel symbol out of "
        "the vowel inventory entirely (repeatable), e.g. --force-exclude-vowel \"ɔː\" to drop a long vowel "
        "while keeping its short counterpart.",
    ),
    force_nucleus_frequency: list[str] = typer.Option(
        [], "--force-nucleus-frequency",
        help="The nucleus (vowel) mirror of --force-coda-frequency: force a literal IPA vowel symbol's own "
        "in-word sampling weight, 'SYMBOL=MULTIPLIER' (repeatable), e.g. --force-nucleus-frequency 'ɨ=2.0' "
        "to make a vowel show up noticeably more often than its own base prevalence would otherwise give it. "
        "1.0 is a no-op; overrides any normally-resolved multiplier for the same symbol.",
    ),
    evolve_from: str = typer.Option(
        None, "--evolve-from", help="Evolve an existing saved language via sound change instead of generating fresh (requires --years)."
    ),
    years: int = typer.Option(
        None, "--years",
        help="Years of sound change: with --evolve-from, how long to evolve that saved language; otherwise, evolve the "
        "newly generated language this many years (0 = none). Blank uses the time depth the prompt implies.",
    ),
    tweak_from: str = typer.Option(
        None, "--tweak-from",
        help="Re-roll an existing saved language's own phonology from an edited --trait (requires "
        "--words), its Roman Orthography from an edited --orthography-style/etc., its spelling-mapping "
        "strictness from an edited --romanization-strictness, or its invented script from an edited "
        "--script-trait -- exactly one axis per call (orthography wins if set, then script, then "
        "romanization-strictness, then phonology); --prompt/--source-language/--seed/etc. are all "
        "ignored in this mode. --trait's NAME is one of: " + ", ".join(PHONOLOGY_ONLY_TRAIT_FIELDS) + ".",
    ),
    words: str = typer.Option(
        None, "--words",
        help="With --tweak-from, what happens to the lexicon: 'regenerate' (recoin fresh against the new phonology) "
        "or 'adapt' (re-fit each existing word's own IPA to the new phonology instead, so it stays traceably the "
        "same word -- see `conlang generate --tweak-from`'s own help for the trait-name allowlist).",
    ),
    orthography_style: str = typer.Option(
        None, "--orthography-style",
        help=f"Force a whole named orthography style (guaranteed, not just likely). One of: {', '.join(ORTHOGRAPHY_STYLE_NAMES)}.",
    ),
    exotic_symbol_style: str = typer.Option(
        None, "--exotic-symbol-style", help="Force how an exotic sound is spelled: digraph, diacritic, or monoletter."
    ),
    vowel_length_style: str = typer.Option(
        None, "--vowel-length-style", help="Force vowel-length marking: none, doubling, macron, colon, or silent_e."
    ),
    short_vowel_doubling: bool = typer.Option(
        None, "--short-vowel-doubling/--no-short-vowel-doubling",
        help="Force whether a short vowel doubles the following onset consonant.",
    ),
    tone_style: str = typer.Option(
        None, "--tone-style", help="Force tone marking: vowel_diacritic, postposed_digit, postposed_letter, or unmarked."
    ),
    syllable_boundary_marker: str = typer.Option(
        None, "--syllable-boundary-marker", help="Force a separator between a vowel-final and vowel-initial syllable: none, apostrophe, or hyphen."
    ),
    consonant_gemination_marked: bool = typer.Option(
        None, "--consonant-gemination-marked/--no-consonant-gemination-marked",
        help="Force whether a phonemically long/geminate consonant doubles its own letter.",
    ),
    exclude_romanization: list[str] = typer.Option(
        [], "--exclude-romanization",
        help="Ban a literal latin spelling outright, at every priority tier (repeatable), e.g. --exclude-romanization tt "
        "--exclude-romanization pp --exclude-romanization kk to forbid a doubled-letter ejective spelling a matched "
        "source language's own curated convention would otherwise use, falling through to whatever that symbol's next "
        "candidate spelling would have been instead. Bans the rendering, not the sound -- see --force-exclude-sound "
        "to remove a sound from the phonology entirely.",
    ),
    force_romanization: list[str] = typer.Option(
        [], "--force-romanization",
        help="Force one exact literal IPA symbol's own spelling outright, 'SYMBOL=SPELLING' (repeatable), e.g. "
        "--force-romanization 'tʰ=th' --force-romanization 'ɔ=ö' for a specific desired spelling no style axis "
        "or exotic-symbol-style table would naturally reach on its own. Unlike --exclude-romanization (a ban that "
        "falls through to the next candidate), this is a direct answer -- checked first, before every other tier.",
    ),
    allow_all_caps: bool = typer.Option(
        False, "--allow-all-caps",
        help="Permit (not guarantee) a rare roll rendering a whole part-of-speech category in ALL CAPS. Off by default.",
    ),
    vocabulary_size: int = typer.Option(
        400, "--vocabulary-size",
        help="How many basic meanings to pregenerate (most basic first; default 400, max 496). Grammatical "
        "essentials are always included, and any other word is coined on demand during translation, then reused.",
    ),
    word_strictness: float = typer.Option(
        None, "--word-strictness",
        help="How much of the vocabulary follows the --source-language's ACTUAL words (0.0-1.0, separate from --strictness, "
        "which only governs the allowed sounds): higher means more words are real-based AND closer to the real word; "
        "1.0 makes every word an exact copy. Overrides the prompt-inferred value.",
    ),
    syllable_splice_rate: float = typer.Option(
        None, "--syllable-splice-rate",
        help="A third --source-language dial (0.0-1.0), alongside --strictness (sounds) and --word-strictness (whole "
        "words): the per-word chance of coining a word by splicing together syllables lifted from different real "
        "--source-language words, instead of generating fresh. The result has no real-world counterpart, unlike "
        "--word-strictness's whole-word borrowing. See --syllable-splice-deviation-rate.",
    ),
    syllable_splice_deviation_rate: float = typer.Option(
        None, "--syllable-splice-deviation-rate",
        help="With --syllable-splice-rate > 0: what fraction (0.0-1.0) of spliced syllables get a replacement -- "
        "one roll per syllable, and on success exactly one of its onset, nucleus, or coda (picked at random) is "
        "swapped for a different, tier-weighted-common symbol in that position, instead of keeping the donor "
        "syllable's own literal sound.",
    ),
    foreign_names: str = typer.Option(
        None, "--foreign-names",
        help="How the language treats a foreign proper name met in translation: 'keep' (as written, Dutch-style) or "
        "'adapt' (re-fitted to its own sounds, Chinese-style). Default: derived from --source-language, else keep.",
    ),
    word_selection: str = typer.Option(
        "algorithmic", "--word-selection",
        help="How the final pick among each word's already-built candidate spellings is made: 'algorithmic' (default, "
        "no LLM call) or 'llm' (sound-symbolism-informed, one batched request for the whole core vocabulary). "
        "Prompt classification always uses --llm regardless.",
    ),
    word_formation: str = typer.Option(
        "algorithmic", "--word-formation",
        help="How a word flagged by --trait compound_likelihood decides what it's built from: 'algorithmic' "
        "(default, looks it up in a curated compound/derivation list, no LLM call) or 'llm' (asks the configured "
        "LLM, reaching any gloss, not just a pre-tabulated one).",
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model for prompt classification.",
    ),
    word_model: str = typer.Option(
        DEFAULT_MODEL, "--word-model",
        help="Model for word selection/coinage (candidate picking, real-word gap-filling, seed/name IPA guessing) -- "
        "used at generation time and reused for any word coined later during translation.",
    ),
    pregenerate_audio: str = typer.Option(
        "none", "--pregenerate-audio",
        help="Eagerly synthesize and cache every lexicon word's own pronunciation right after generating/evolving "
        "(none/espeak/sapi/piper/auto, default none -- an explicit opt-in, not automatic). 'espeak' is fast "
        "(~60ms/word, measured); 'sapi' and 'piper' each pay one real startup cost (SAPI's own process startup, "
        "Piper's own voice load) shared once across the whole run (~2.7s total for 400 words via sapi, measured), "
        "not per word. Progress prints as it goes; Ctrl+C is safe, the language is already saved by then.",
    ),
) -> None:
    """Generate a new language and save it."""
    if pregenerate_audio not in ("none", "espeak", "sapi", "piper", "auto"):
        typer.echo(
            f"error: --pregenerate-audio must be 'none', 'espeak', 'sapi', 'piper' or 'auto', got {pregenerate_audio!r}",
            err=True,
        )
        raise typer.Exit(code=1)
    if not 1 <= vocabulary_size <= len(ALL_MEANINGS):
        typer.echo(f"error: --vocabulary-size must be between 1 and {len(ALL_MEANINGS)}, got {vocabulary_size}", err=True)
        raise typer.Exit(code=1)
    if word_strictness is not None and not 0.0 <= word_strictness <= 1.0:
        typer.echo(f"error: --word-strictness must be between 0.0 and 1.0, got {word_strictness!r}", err=True)
        raise typer.Exit(code=1)
    if syllable_splice_rate is not None and not 0.0 <= syllable_splice_rate <= 1.0:
        typer.echo(f"error: --syllable-splice-rate must be between 0.0 and 1.0, got {syllable_splice_rate!r}", err=True)
        raise typer.Exit(code=1)
    if syllable_splice_deviation_rate is not None and not 0.0 <= syllable_splice_deviation_rate <= 1.0:
        typer.echo(
            f"error: --syllable-splice-deviation-rate must be between 0.0 and 1.0, got "
            f"{syllable_splice_deviation_rate!r}", err=True,
        )
        raise typer.Exit(code=1)
    if foreign_names is not None and foreign_names not in ("keep", "adapt"):
        typer.echo(f"error: --foreign-names must be 'keep' or 'adapt', got {foreign_names!r}", err=True)
        raise typer.Exit(code=1)
    if own_script not in ("auto", "yes", "no"):
        typer.echo(f"error: --own-script must be 'auto', 'yes', or 'no', got {own_script!r}", err=True)
        raise typer.Exit(code=1)
    force_own_script = None if own_script == "auto" else own_script == "yes"
    if word_selection not in ("algorithmic", "llm"):
        typer.echo(f"error: --word-selection must be 'algorithmic' or 'llm', got {word_selection!r}", err=True)
        raise typer.Exit(code=1)
    if word_formation not in ("algorithmic", "llm"):
        typer.echo(f"error: --word-formation must be 'algorithmic' or 'llm', got {word_formation!r}", err=True)
        raise typer.Exit(code=1)
    if orthography_style is not None and orthography_style not in ORTHOGRAPHY_STYLE_NAMES:
        typer.echo(f"error: --orthography-style must be one of {', '.join(ORTHOGRAPHY_STYLE_NAMES)}, got {orthography_style!r}", err=True)
        raise typer.Exit(code=1)
    if strictness is not None and not 0.0 <= strictness <= 1.0:
        typer.echo(f"error: --strictness must be between 0.0 and 1.0, got {strictness!r}", err=True)
        raise typer.Exit(code=1)
    if romanization_strictness is not None and not 0.0 <= romanization_strictness <= 1.0:
        typer.echo(f"error: --romanization-strictness must be between 0.0 and 1.0, got {romanization_strictness!r}", err=True)
        raise typer.Exit(code=1)
    trait_overrides = _parse_trait_overrides(trait)
    forced_orthography = OrthographyForce(
        style=orthography_style,
        exotic_symbol_style=_parse_enum_option(exotic_symbol_style, ExoticSymbolStyle, "--exotic-symbol-style"),
        vowel_length_strategy=_parse_enum_option(vowel_length_style, VowelLengthStrategy, "--vowel-length-style"),
        short_vowel_consonant_doubling=short_vowel_doubling,
        tone_strategy=_parse_enum_option(tone_style, ToneMarkingStrategy, "--tone-style"),
        syllable_boundary_marker=_parse_enum_option(syllable_boundary_marker, SyllableBoundaryMarker, "--syllable-boundary-marker"),
        consonant_gemination_marked=consonant_gemination_marked,
        exclude_spellings=tuple(dict.fromkeys(exclude_romanization)),
        force_spellings=_parse_spelling_overrides(force_romanization),
    )
    # Parsed here, not down with the fresh-generation path below, so --tweak-from's own branch can
    # read it too -- script_trait_overrides/forced_script_traits used to be parsed after that branch's
    # own early `return`, making --script-trait silently dead in --tweak-from mode.
    script_trait_overrides = _parse_trait_overrides(
        script_trait, SCRIPT_TRAIT_FIELDS, "--script-trait", range_of=SCRIPT_TRAIT_RANGE.__getitem__,
    )
    forced_script_traits = ScriptTraitsForce(**script_trait_overrides)
    forced_script_grid = ScriptGridForce(
        main=_parse_grid_shape(script_grid, "--script-grid") if script_grid is not None else None,
        diacritic=(
            _parse_grid_shape(script_diacritic_grid, "--script-diacritic-grid")
            if script_diacritic_grid is not None else None
        ),
    )
    # Same reasoning as script_trait_overrides above: parsed here, not
    # down with the rest of the fresh-generation path, so --tweak-from's
    # own --words regenerate/adapt branch can pass it into
    # regenerate_phonology/regenerate_phonology_adapt_words too. `None`
    # (not an empty, no-op PhonotacticsForce) when neither flag was
    # given at all, so --tweak-from leaves the base language's own
    # existing forced_phonotactics completely untouched rather than
    # overwriting a previously-forced value back to empty.
    forced_phonotactics = (
        PhonotacticsForce(
            exclude_onset=tuple(dict.fromkeys(force_onset_exclude)),
            coda_frequency_multiplier=_parse_frequency_overrides(force_coda_frequency, "--force-coda-frequency"),
            exclude_clusters=_parse_cluster_overrides(force_exclude_cluster),
            exclude_consonants=tuple(dict.fromkeys(force_exclude_sound)),
            exclude_vowels=tuple(dict.fromkeys(force_exclude_vowel)),
            nucleus_frequency_multiplier=_parse_frequency_overrides(
                force_nucleus_frequency, "--force-nucleus-frequency"
            ),
        )
        if (
            force_onset_exclude or force_coda_frequency or force_exclude_cluster or force_exclude_sound
            or force_exclude_vowel or force_nucleus_frequency
        )
        else None
    )

    if tweak_from is not None:
        # No prompt classification, no --seed, no --source-language --
        # none of that applies here (the base language's own already-
        # resolved spec/seed is reused directly), the same "reinterpreted/
        # ignored in this mode" precedent --evolve-from already sets for
        # its own irrelevant flags.
        repository = _repository()
        try:
            base = repository.load(tweak_from)
        except FileNotFoundError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=1) from exc
        client = _client(llm)
        tweaking_orthography = forced_orthography != OrthographyForce()
        tweaking_script = forced_script_traits != ScriptTraitsForce()
        tweaking_romanization_strictness = romanization_strictness is not None
        if tweaking_orthography:
            # A Roman-Orthography tweak (item 9, docs/DEFERRED.md) is a
            # separate axis from a phonology-trait tweak -- see
            # `regenerate_orthography`'s own docstring for why the two
            # can't be combined in one call. `--words`/`--trait` are
            # ignored here, the same "irrelevant flag in this mode"
            # precedent the comment above already sets.
            try:
                language = regenerate_orthography(name, base, forced_orthography, client)
            except ValueError as exc:
                typer.echo(f"error: {exc}", err=True)
                raise typer.Exit(code=1) from exc
            repository.save(language)
            typer.echo(f"Tweaked '{tweak_from}' -> '{language.name}' ({language.slug}), orthography only.")
        elif tweaking_script:
            # A third, separate axis (item 11, docs/DEFERRED.md) -- same silent precedence as
            # orthography-over-phonology above (checked first, wins outright): --words/--trait are
            # ignored here. Its own early return below, since the shared word-before/after tail isn't
            # meaningful for a script tweak (no word's own IPA or spelling ever changes).
            try:
                language = regenerate_script(name, base, script_trait_overrides)
            except ValueError as exc:
                typer.echo(f"error: {exc}", err=True)
                raise typer.Exit(code=1) from exc
            repository.save(language)
            typer.echo(f"Tweaked '{tweak_from}' -> '{language.name}' ({language.slug}), script only.")
            typer.echo(
                f"Tweaked script traits: {', '.join(f'{k}={v:+.2f}' for k, v in script_trait_overrides.items())}"
            )
            for old_glyph, new_glyph in list(zip(base.script.glyphs, language.script.glyphs))[:6]:
                typer.echo(f"  /{old_glyph.ipa}/: {describe_glyph(old_glyph)} -> {describe_glyph(new_glyph)}")
            typer.echo(f"Saved to {LANGUAGES_DIR / language.slug}")
            return
        elif tweaking_romanization_strictness:
            # A fourth, separate axis (roadmap section 7, docs/ROADMAP.md) --
            # same silent precedence as orthography/script above (checked
            # first, win outright): --words/--trait are ignored here, the
            # same "irrelevant flag in this mode" precedent every other
            # branch already sets.
            language = regenerate_romanization(name, base, romanization_strictness, client)
            repository.save(language)
            typer.echo(f"Tweaked '{tweak_from}' -> '{language.name}' ({language.slug}), romanization only.")
        else:
            if words is None:
                typer.echo("error: --tweak-from requires --words {regenerate,adapt} (unless tweaking orthography/script/romanization-strictness)", err=True)
                raise typer.Exit(code=1)
            if words not in ("regenerate", "adapt"):
                typer.echo(f"error: --words must be 'regenerate' or 'adapt', got {words!r}", err=True)
                raise typer.Exit(code=1)
            regenerate = regenerate_phonology if words == "regenerate" else regenerate_phonology_adapt_words
            try:
                language = regenerate(name, base, trait_overrides, client, forced_phonotactics)
            except ValueError as exc:
                typer.echo(f"error: {exc}", err=True)
                raise typer.Exit(code=1) from exc
            repository.save(language)
            typer.echo(f"Tweaked '{tweak_from}' -> '{language.name}' ({language.slug}), words: {words}.")

        typer.echo(
            f"consonants: {len(base.phonology.consonants)} -> {len(language.phonology.consonants)}, "
            f"vowels: {len(base.phonology.vowels)} -> {len(language.phonology.vowels)}"
        )
        if trait_overrides and not tweaking_orthography and not tweaking_romanization_strictness:
            typer.echo(f"Tweaked traits: {', '.join(f'{k}={v:+.2f}' for k, v in trait_overrides.items())}")
        for old_entry, new_entry in list(zip(base.lexicon.entries, language.lexicon.entries))[:6]:
            arrow = "=" if old_entry.romanization == new_entry.romanization else "->"
            typer.echo(f"  {old_entry.glosses[0]}: {old_entry.romanization} {arrow} {new_entry.romanization}")
        typer.echo(f"Saved to {LANGUAGES_DIR / language.slug}")
        return
    client = _client(llm)
    traits = classify_prompt(prompt, client, model=model)
    if source_language:
        merged_names, merged_weights = _merge_source_languages(
            traits.source_languages, traits.source_language_weights, source_language
        )
        traits = traits.model_copy(update={"source_languages": merged_names, "source_language_weights": merged_weights})
    for cli_entries, field, flag in (
        (phonology_source_language_weight, "phonology_source_language_weights", "--phonology-source-language-weight"),
        (
            phonology_onset_source_language_weight,
            "phonology_onset_source_language_weights",
            "--phonology-onset-source-language-weight",
        ),
        (
            phonology_nucleus_source_language_weight,
            "phonology_nucleus_source_language_weights",
            "--phonology-nucleus-source-language-weight",
        ),
        (
            phonology_coda_source_language_weight,
            "phonology_coda_source_language_weights",
            "--phonology-coda-source-language-weight",
        ),
        (
            romanization_source_language_weight,
            "romanization_source_language_weights",
            "--romanization-source-language-weight",
        ),
        (grammar_source_language_weight, "grammar_source_language_weights", "--grammar-source-language-weight"),
        (
            word_class_source_language_weight,
            "word_class_source_language_weights",
            "--word-class-source-language-weight",
        ),
        (real_word_source_language_weight, "real_word_source_language_weights", "--real-word-source-language-weight"),
        (
            syllable_splice_source_language_weight,
            "syllable_splice_source_language_weights",
            "--syllable-splice-source-language-weight",
        ),
        (
            typological_trait_source_language_weight,
            "typological_trait_source_language_weights",
            "--typological-trait-source-language-weight",
        ),
        (
            foreign_name_source_language_weight,
            "foreign_name_source_language_weights",
            "--foreign-name-source-language-weight",
        ),
    ):
        if cli_entries:
            resolved = _parse_axis_weight_overrides(traits.source_languages, traits.source_language_weights, cli_entries, flag)
            traits = traits.model_copy(update={field: resolved})
    if strictness is not None:
        traits = traits.model_copy(update={"source_language_strictness": strictness})
    if romanization_strictness is not None:
        traits = traits.model_copy(update={"romanization_mapping_strictness": romanization_strictness})
    if phoneme_size_strictness is not None:
        traits = traits.model_copy(update={"phoneme_size_strictness": phoneme_size_strictness})
    if phoneme_inventory_strictness is not None:
        traits = traits.model_copy(update={"phoneme_inventory_strictness": phoneme_inventory_strictness})
    if phoneme_frequency_strictness is not None:
        traits = traits.model_copy(update={"phoneme_frequency_strictness": phoneme_frequency_strictness})
    if phoneme_character_inventory_strictness is not None:
        traits = traits.model_copy(
            update={"phoneme_character_inventory_strictness": phoneme_character_inventory_strictness}
        )
    if phoneme_character_frequency_strictness is not None:
        traits = traits.model_copy(
            update={"phoneme_character_frequency_strictness": phoneme_character_frequency_strictness}
        )
    if examples_source_weight is not None:
        traits = traits.model_copy(update={"examples_source_weight": examples_source_weight})
    if cluster_inventory_strictness is not None:
        traits = traits.model_copy(update={"cluster_inventory_strictness": cluster_inventory_strictness})
    if cluster_frequency_strictness is not None:
        traits = traits.model_copy(update={"cluster_frequency_strictness": cluster_frequency_strictness})
    if syllable_border_selection_strictness is not None:
        traits = traits.model_copy(
            update={"syllable_border_selection_strictness": syllable_border_selection_strictness}
        )
    if syllable_border_strictness is not None:
        traits = traits.model_copy(update={"syllable_border_strictness": syllable_border_strictness})
    if syllable_border_rule_count is not None:
        traits = traits.model_copy(update={"syllable_border_rule_count": syllable_border_rule_count})
    if word_strictness is not None:
        traits = traits.model_copy(update={"source_word_strictness": word_strictness})
    if syllable_splice_rate is not None:
        traits = traits.model_copy(update={"syllable_splice_rate": syllable_splice_rate})
    if syllable_splice_deviation_rate is not None:
        traits = traits.model_copy(update={"syllable_splice_deviation_rate": syllable_splice_deviation_rate})
    # Grading reference languages on worldbuilding traits: nudges the
    # classifier's own trait reading toward whatever matched source
    # language(s) have curated as their own typical reading -- reuses
    # source_language_strictness as the blend weight rather than a new
    # dial (see blend_toward_reference's own docstring). Applies to both
    # fresh generation and --evolve-from, since both share this same
    # trait-resolution block. Before --trait so an explicit override
    # always wins outright.
    traits = blend_toward_reference(
        traits,
        match_profiles_weighted(
            traits.source_languages,
            resolve_axis_weights(traits.typological_trait_source_language_weights, traits.source_language_weights),
        ),
        traits.source_language_strictness,
    )
    if trait_overrides:
        traits = traits.model_copy(update=trait_overrides)
    for warning in strictness_warnings(traits):
        typer.echo(f"warning: {warning}", err=True)

    if evolve_from is not None:
        if years is None:
            typer.echo("error: --evolve-from requires --years", err=True)
            raise typer.Exit(code=1)
        repository = _repository()
        try:
            base = repository.load(evolve_from)
        except FileNotFoundError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=1) from exc

        language = evolve_language(name, base, years, traits, seed, forced_orthography=forced_orthography)
        repository.save(language)

        typer.echo(f"Evolved '{evolve_from}' -> '{language.name}' ({language.slug}) over {years} years.")
        typer.echo(
            f"consonants: {len(base.phonology.consonants)} -> {len(language.phonology.consonants)}, "
            f"vowels: {len(base.phonology.vowels)} -> {len(language.phonology.vowels)}"
        )
        nonzero_traits = {k: v for k, v in traits.model_dump().items() if isinstance(v, float) and v != 0.0}
        if nonzero_traits:
            typer.echo(f"Evolution traits: {', '.join(f'{k}={v:+.2f}' for k, v in nonzero_traits.items())}")
        if forced_orthography != OrthographyForce():
            typer.echo(f"Forced orthography: {forced_orthography.model_dump(exclude_none=True)}")
        for old_entry, new_entry in list(zip(base.lexicon.entries, language.lexicon.entries))[:6]:
            arrow = "=" if old_entry.romanization == new_entry.romanization else "->"
            line = f"  {old_entry.glosses[0]}: {old_entry.romanization} {arrow} {new_entry.romanization}"
            if new_entry.real_word is not None:
                # The word's own true original, regardless of how many
                # evolution steps have happened since it was first coined --
                # `old_entry` above is only ever the *immediately preceding*
                # saved language, which on a second-or-later evolution isn't
                # the real-world source anymore.
                origin = new_entry.real_word
                line += f"  (real {origin.language} {origin.form} [{origin.ipa}])"
            typer.echo(line)
        _pregenerate_with_progress(language, pregenerate_audio)
        typer.echo(f"Saved to {LANGUAGES_DIR / language.slug}")
        return

    file_examples = parse_bulk_seed_examples(examples_file.read_text(encoding="utf-8")) if examples_file else ()
    raw_examples = file_examples + tuple(_parse_seed_example(e) for e in example)
    seed_examples = resolve_seed_examples(raw_examples, client, model=word_model)

    spec = GenerationSpec(
        prompt=prompt,
        seed=seed,
        traits=traits,
        force_tonal=tonal,
        force_own_script=force_own_script,
        forced_orthography=forced_orthography,
        forced_script_traits=forced_script_traits,
        forced_script_grid=forced_script_grid,
        forced_phonotactics=forced_phonotactics if forced_phonotactics is not None else PhonotacticsForce(),
        seed_examples=seed_examples,
        allow_all_caps=allow_all_caps,
        word_selection=word_selection,
        word_formation=word_formation,
        classifier_model=model,
        word_selection_model=word_model,
        vocabulary_size=vocabulary_size,
        evolve_years=years,
        foreign_names=foreign_names,
    )
    language = generate_evolved_language(name, spec, client)
    _repository().save(language)

    typer.echo(f"Generated '{language.name}' ({language.slug}) -- {len(language.lexicon.entries)} core words.")
    if any(step.startswith("evolved") for step in language.history):
        typer.echo(f"Evolved {language.spec.evolve_years} years after generation.")
    typer.echo(
        f"Word order: {language.grammar.word_order.value}, "
        f"morphology: {language.grammar.morphological_type.value}, "
        f"alignment: {language.grammar.alignment.value}, "
        f"tonal: {language.tone_system.enabled}"
    )
    typer.echo(f"Orthography: {language.romanization.category_name}")
    typer.echo(f"Models: classifier={model}, word selection={word_model}")

    nonzero_traits = {
        trait_name: value
        for trait_name, value in traits.model_dump().items()
        if isinstance(value, float) and value != 0.0
    }
    if nonzero_traits:
        rendered = ", ".join(f"{k}={v:+.2f}" for k, v in nonzero_traits.items())
        typer.echo(f"Traits from prompt: {rendered}")
    if traits.source_languages:
        strictness_note = f" (strictness={traits.source_language_strictness:.2f})" if traits.source_language_strictness else ""
        typer.echo(f"Source languages: {', '.join(traits.source_languages)}{strictness_note}")
    if traits.requested_orthography_style:
        typer.echo(f"Requested orthography style: {traits.requested_orthography_style}")
    if traits.requested_foreign_names:
        typer.echo(f"Requested foreign-name handling: {traits.requested_foreign_names}")
    forced = [f for f, on in (("tonal", tonal),) if on]
    if forced:
        typer.echo(f"Forced (guaranteed): {', '.join(forced)}")
    if forced_orthography != OrthographyForce():
        typer.echo(f"Forced orthography: {forced_orthography.model_dump(exclude_none=True)}")
    if forced_script_traits != ScriptTraitsForce():
        typer.echo(f"Forced script traits: {forced_script_traits.model_dump(exclude_none=True)}")
    if seed_examples:
        rendered_examples = ", ".join(
            f"{e.gloss}={e.form} (/{e.ipa}/{f', {e.pos.value}' if e.pos else ''}"
            f"{', forms: ' + '; '.join(f'{f.cell}={f.form}' for f in e.forms) if e.forms else ''})"
            for e in seed_examples
        )
        typer.echo(f"Seed examples: {rendered_examples}")
    for warning in phonotactic_mismatch_warnings(language) + unused_suppletive_form_warnings(language):
        typer.echo(f"warning: {warning}", err=True)

    _pregenerate_with_progress(language, pregenerate_audio)
    typer.echo(f"Saved to {LANGUAGES_DIR / language.slug}")


@app.command()
def translate(
    text: str = typer.Argument(..., help="Text to translate."),
    lang: str = typer.Option(..., "--lang", help="Language name."),
    to: str = typer.Option("conlang", "--to", help="Direction: 'conlang' or 'english'."),
    llm: str = typer.Option("fake", "--llm", help="LLM backend: fake or anthropic."),
    translate_model: str = typer.Option(
        DEFAULT_MODEL, "--translate-model", help="Model for sentence planning and (decode direction) fluency.",
    ),
    tts: str = typer.Option(
        "none",
        "--tts",
        help="Audio synthesis backend for the conlang result: none, espeak, sapi, piper, or auto "
        "(best engine per word). Only has an effect with --to conlang.",
    ),
) -> None:
    """Translate text to or from a generated language."""
    if to not in ("conlang", "english"):
        typer.echo("error: --to must be 'conlang' or 'english'", err=True)
        raise typer.Exit(code=1)

    repository = _repository()
    try:
        language = repository.load(lang)
    except FileNotFoundError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    client = _client(llm)

    if to == "conlang":
        result = translate_to_conlang(text, language, client, model=translate_model)
        typer.echo(result.text)
        typer.echo(f"IPA: /{result.ipa}/")
    else:
        result = translate_to_english(text, language, client, model=translate_model)
        typer.echo(result.text)
        if tts != "none":
            typer.echo("note: --tts has no effect for --to english (no conlang audio to synthesize).")

    if to == "conlang" and tts != "none":
        if tts == "auto":
            client_for_word = engine_selection.auto_client_for_word(
                result.ipa, available_engine_kinds(), cache_dir=CACHE_DIR / "tts_cache",
            )
            for warning in engine_selection.auto_pronunciation_warnings(result.ipa, available_engine_kinds()):
                typer.echo(f"warning: {warning}", err=True)
        else:
            try:
                raw_client = build_tts_client(tts)
            except ValueError as exc:
                typer.echo(f"error: {exc}", err=True)
                raise typer.Exit(code=1) from exc
            if hasattr(raw_client, "for_utterance"):
                raw_client = raw_client.for_utterance(result.ipa)
            fixed_client = tts_cache.CachingTTSClient(raw_client, CACHE_DIR / "tts_cache")
            for warning in pronunciation_warnings(fixed_client.capabilities(), result.ipa):
                typer.echo(f"warning: {warning}", err=True)
            client_for_word = lambda _word: fixed_client  # noqa: E731
        audio = sentence_synthesis.synthesize_sentence(client_for_word, result.ipa, CACHE_DIR / "audio")
        if audio is None:
            typer.echo(f"error: '{tts}' TTS backend unavailable or synthesis failed.", err=True)
            raise typer.Exit(code=1)
        output_path = CACHE_DIR / "audio" / f"{lang}-translate.wav"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(audio)
        typer.echo(f"Audio saved to {output_path}")

    if result.coined:
        repository.save(result.language)
        coined_forms = ", ".join(e.romanization for e in result.coined)
        typer.echo(f"Coined {len(result.coined)} new word(s): {coined_forms}")
    for warning in result.warnings:
        typer.echo(f"Warning: {warning}")
    typer.echo(f"(pattern: {result.pattern})")
    if result.tokens:
        rendered = " ".join(
            f"{t.surface}({t.gloss}{'*' if t.coined else ''})" if t.gloss else t.surface
            for t in result.tokens
        )
        typer.echo(f"Glosses: {rendered}")


@app.command()
def pronounce(
    word: str | None = typer.Argument(
        None,
        help="An English gloss or a conlang word (romanized or IPA form). May be omitted together with "
        "--sounds to print the whole language's sound inventory instead of one word's.",
    ),
    lang: str = typer.Option(..., "--lang", help="Language name."),
    tts: str = typer.Option(
        "none",
        "--tts",
        help="Audio synthesis backend: none, espeak (espeak-ng, once installed), sapi (Windows only), "
        "piper (free local neural voice, once set up), or auto (best engine per word).",
    ),
    sounds: bool = typer.Option(
        False,
        "--sounds",
        help="Print a plain-language articulation guide instead of (or alongside, with --tts) the word's "
        "own pronunciation: every phoneme in the language if WORD is omitted, or just the phonemes used "
        "in WORD if given.",
    ),
) -> None:
    """Show IPA and romanization for a known word, optionally synthesizing real audio -- or, with
    --sounds, a plain-language articulation guide to the language's own phonemes."""
    try:
        language = _repository().load(lang)
    except FileNotFoundError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    if word is None and not sounds:
        typer.echo("error: WORD is required unless --sounds is given.", err=True)
        raise typer.Exit(code=1)

    if sounds:
        if word is None:
            guide_entries = articulation.full_inventory(language)
        else:
            entry = reader.lookup_pronunciation(language, word)
            if entry is None:
                typer.echo(f"'{word}' is not in {lang}'s lexicon yet.")
                raise typer.Exit(code=1)
            spoken_ipa = apply_sandhi([entry.ipa], language.tone_system, [entry.primary_gloss])[0]
            guide_entries = articulation.word_inventory(language, spoken_ipa)
        # Built once, outside the loop -- a fresh SapiTTSClient/PiperTTSClient
        # per phoneme would repay SAPI's real process-startup cost or Piper's
        # real ~2.2-2.4s voice-load cost on every single phoneme in the guide.
        sounds_sapi_worker = SapiWorker() if tts in ("sapi", "auto") else None
        sounds_piper_client = PiperTTSClient() if tts in ("piper", "auto") else None
        try:
            for i, guide_entry in enumerate(guide_entries):
                typer.echo(f"/{guide_entry.ipa}/ -- {guide_entry.label}")
                typer.echo(f"    {guide_entry.description}")
                if guide_entry.example_word:
                    typer.echo(
                        f"    like the {guide_entry.example_letters} in "
                        f'{guide_entry.example_language} "{guide_entry.example_word}"'
                    )
                if tts == "none":
                    continue
                if tts == "auto":
                    choice = engine_selection.choose_engine(guide_entry.ipa, available_engine_kinds())
                    if choice is None:
                        typer.echo("error: no TTS backend available on this machine.", err=True)
                        raise typer.Exit(code=1)
                    client = tts_cache.CachingTTSClient(
                        build_tts_client(
                            choice.kind, sapi_worker=sounds_sapi_worker, piper_client=sounds_piper_client
                        ),
                        CACHE_DIR / "tts_cache",
                    )
                else:
                    try:
                        client = tts_cache.CachingTTSClient(
                            build_tts_client(tts, sapi_worker=sounds_sapi_worker, piper_client=sounds_piper_client),
                            CACHE_DIR / "tts_cache",
                        )
                    except ValueError as exc:
                        typer.echo(f"error: {exc}", err=True)
                        raise typer.Exit(code=1) from exc
                # Index-based filename, not the raw IPA symbol -- sidesteps any
                # Unicode-in-filename issue on Windows.
                output_path = CACHE_DIR / "audio" / f"{lang}-sounds" / f"{i:02d}.wav"
                if client.synthesize(guide_entry.ipa, output_path):
                    typer.echo(f"    audio: {output_path}")
                else:
                    typer.echo("    audio: synthesis failed", err=True)
        finally:
            if sounds_sapi_worker is not None:
                sounds_sapi_worker.close()
        return

    entry = reader.lookup_pronunciation(language, word)
    if entry is None:
        typer.echo(f"'{word}' is not in {lang}'s lexicon yet.")
        raise typer.Exit(code=1)
    typer.echo(reader.describe(entry))

    # A multi-syllable citation form's own tones are stored as drawn --
    # tone_sandhi.apply_sandhi (already the sole consumer of a language's
    # own ToneSandhiRules, previously only ever run across a *sentence*'s
    # words in translator.py) is reused here as a single-word "utterance"
    # of one, so this word's own real spoken pronunciation (which real
    # multi-syllable Mandarin-style citation forms already reflect -- this
    # project's own generation just didn't apply the rule yet) is what
    # actually gets synthesized, not the untouched citation tones. Printed
    # as its own line, not folded into `describe()`'s own citation-form
    # display, and only when sandhi actually changes something -- a
    # toneless or single-syllable word (the common case) prints identically
    # to before.
    spoken_ipa = apply_sandhi([entry.ipa], language.tone_system, [entry.primary_gloss])[0]
    if spoken_ipa != entry.ipa:
        typer.echo(f"Pronounced (tone sandhi): /{spoken_ipa}/")

    if tts == "auto":
        # Single word, so engine_selection.auto_client_for_word's own
        # sentence-grouping (needed for a multi-word for_utterance
        # guarantee) isn't needed here -- a direct choose_engine call is
        # simpler and correct for N=1.
        choice = engine_selection.choose_engine(spoken_ipa, available_engine_kinds())
        if choice is None:
            typer.echo("error: no TTS backend available on this machine.", err=True)
            raise typer.Exit(code=1)
        client = tts_cache.CachingTTSClient(build_tts_client(choice.kind), CACHE_DIR / "tts_cache")
        if choice.notes:
            engine_label = client.capabilities().label
            typer.echo(
                f"warning: '{spoken_ipa}' is only {choice.fidelity}ly covered by {engine_label}: "
                f"{'; '.join(choice.notes)}.",
                err=True,
            )
        output_path = CACHE_DIR / "audio" / f"{lang}-{entry.primary_gloss}.wav"
        if client.synthesize(spoken_ipa, output_path):
            typer.echo(f"Audio saved to {output_path} (voiced with {choice.kind})")
        else:
            typer.echo(f"error: '{choice.kind}' TTS backend unavailable or synthesis failed.", err=True)
            raise typer.Exit(code=1)
    elif tts != "none":
        try:
            client = tts_cache.CachingTTSClient(build_tts_client(tts), CACHE_DIR / "tts_cache")
        except ValueError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=1) from exc
        # Same check the web UI's own /api/pronunciation-check makes
        # (speech/tts.py's own pronunciation_warnings) -- printed before
        # the synthesis attempt below, regardless of whether it then
        # succeeds, so an unvoiceable tone is reported even if playback
        # itself works fine (the engine just silently drops the mark).
        for warning in pronunciation_warnings(client.capabilities(), spoken_ipa):
            typer.echo(f"warning: {warning}", err=True)
        output_path = CACHE_DIR / "audio" / f"{lang}-{entry.primary_gloss}.wav"
        if client.synthesize(spoken_ipa, output_path):
            typer.echo(f"Audio saved to {output_path}")
        else:
            typer.echo(f"error: '{tts}' TTS backend unavailable or synthesis failed.", err=True)
            raise typer.Exit(code=1)


@app.command()
def script(
    lang: str = typer.Option(..., "--lang", help="Language name."),
    sounds: bool = typer.Option(
        False, "--sounds", help="Print each phoneme and a plain-language summary of its own invented glyph."
    ),
    export: Path = typer.Option(
        None, "--export", help="Compile and write this language's own invented script as a real .ttf font file."
    ),
) -> None:
    """Show or export a language's own invented script -- see `generate --own-script` for how one gets
    generated in the first place. Errors if the language has none."""
    try:
        language = _repository().load(lang)
    except FileNotFoundError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if language.script is None:
        typer.echo(
            f"error: '{lang}' has no invented script. Regenerate with `generate --own-script yes` "
            "(or a prompt that asks for one).",
            err=True,
        )
        raise typer.Exit(code=1)

    if sounds:
        typer.echo(f"direction: {language.script.direction.value}")
        for glyph in language.script.glyphs:
            typer.echo(f"/{glyph.ipa}/ -- {describe_glyph(glyph)}")

    if export is not None:
        build_font(language.script, export, language.name)
        typer.echo(f"Font saved to {export}")

    if not sounds and export is None:
        typer.echo(
            f"'{lang}' has an invented script: {len(language.script.glyphs)} glyphs, "
            f"direction {language.script.direction.value}. Use --sounds to list them or --export to "
            "compile a font file."
        )


@app.command("audit-lexicons")
def audit_lexicons(
    languages: list[str] = typer.Argument(None, help="Reference languages to audit (default: every curated one)."),
    examples: int = typer.Option(0, "--examples", min=0, help="Also show up to N flagged words per language."),
    fail_above: float = typer.Option(
        None, "--fail-above", min=0.0, max=1.0, help="Exit with an error if any language's flagged fraction exceeds this."
    ),
    include_loans: bool = typer.Option(False, "--include-loans", help="Also audit words tagged as loanwords."),
) -> None:
    """Check the curated real lexicons against their reference profiles.

    Flags words that use a sound the profile doesn't list, or whose syllables
    the profile's own phonotactics wouldn't allow -- a transcription slip, or
    a profile missing something the language really has."""
    from conlang_generator.generation.reference_languages import lexicon_audit

    audits = lexicon_audit.audit_all(tuple(languages) if languages else None, include_loans)
    if not audits:
        typer.echo("No curated lexicon matches.", err=True)
        raise typer.Exit(code=1)
    typer.echo(lexicon_audit.format_report(audits, examples=examples))
    if fail_above is not None and any(a.flagged_rate > fail_above for a in audits):
        raise typer.Exit(code=1)


@app.command()
def serve(
    port: int = typer.Option(8000, "--port", help="Port to serve the local web UI on."),
    reload: bool = typer.Option(False, "--reload", help="Auto-restart on source changes (development only)."),
) -> None:
    """Run the local browser UI (generate + translate) -- requires the
    optional 'web' dependency group (`uv sync --group web`)."""
    try:
        import uvicorn
    except ImportError as exc:
        typer.echo(
            "error: the web UI needs the optional 'web' dependency group -- run `uv sync --group web` first.",
            err=True,
        )
        raise typer.Exit(code=1) from exc
    uvicorn.run("conlang_generator.webui.app:app", port=port, reload=reload)


def main() -> None:
    # IPA and tone diacritics are outside cp1252 -- Windows terminals default
    # to it, so force UTF-8 output rather than crashing on the first accent.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    app()


if __name__ == "__main__":
    main()
