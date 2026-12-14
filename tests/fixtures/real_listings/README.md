# Real listings (R1)

`r1_lots.json` holds 109 real Wallapop lot listings, used **only as test data**
for the extractor (detection + eligibility policy). It is public listing text.

## Origin
- Sub-block R1 (2026-12-05): three searches with the bot's own client,
  one page each: "lote juegos ps4", "lote juegos ps5" and "lote juegos switch".
- 120 results, 109 unique listings, in their original order.

## Anonymization
- Only `title`, `description`, `price` and `currency` are kept.
- The real listing id and URL are replaced by stable synthetic ids
  (`r1-001` ... `r1-109`). Nothing here links back to the real listing; the
  mapping exists only in an ignored local folder and is never versioned.
- Nothing about the seller is kept (no name, id, location, photo or ratings).
  Phone numbers become `[TELEFONO]`, e-mails `[EMAIL]` and shop names found in
  the text `[VENDEDOR]` (one more, in `r1-071`, at the final privacy review of
  3-commit). A pickup place ("Recogida en ..." with neighbourhood and city, 5
  listings) became `[UBICACION]`, as in 3P-2; that removed 3 `unknown_extra`
  fragments from AMBIGUOUS listings, so `r1_baseline_metrics.json` was
  regenerated on purpose (398 -> 395; dispositions and reasons unchanged).
- Invisible characters (format, bidi, line separators) are written as
  `\uXXXX` escapes, so the file shows them losslessly.

## Use
- `tools/benchmarks/extraction_benchmark.py` runs every listing through the
  detector and the eligibility policy (no network, no valuation) and writes
  `r1_baseline_metrics.json`.
  Blocking fragments are counted for every AMBIGUOUS listing, whatever its
  reason (as in R1), so a listing that is ambiguous for, e.g., "Premium
  Edition" still adds its fragments to the ranking.
- Blockers per AMBIGUOUS listing (3A-2, `blockers_per_ambiguous_listing`,
  measurement only): each AMBIGUOUS listing gets the set of blocker CATEGORIES
  it still has, by the block that would remove them:
  `juego_no_reconocido` (a listed game or a count the catalog does not know, or
  no game detected at all), `edicion` (3E), `riesgo_por_juego` (3D),
  `multiplataforma` (3C), `precio_por_juego` (a price in a fragment or an
  unresolved price basis), `alias_o_subtitulo` (3B, a known game with extra
  name words) and `otro`. The reason gates of the policy (multiplatform,
  edition) count too, and a listing with no included game also carries
  `juego_no_reconocido` (nothing detected) or `otro` (games only as context).
  A blocking fragment takes the first rule that applies, in that order: risk,
  money, edition (the policy's own variant patterns), another platform than the
  included games, identity conflict, list item or count claim, other.
  Outputs: `listings_by_category_count` (histogram), `single_category` (which
  category the one-category listings have), `listings_with_category`, and
  `unlockable_if_category_removed`: a read-only simulation, listings whose
  categories are only that one and that have an included game to value (so
  removing it leaves nothing blocking). It never runs a different code path
  of the bot.
- `tests/unit/test_extraction_benchmark.py` checks that the benchmark runs, is
  deterministic and matches `r1_baseline_metrics.json`. When the extractor
  changes on purpose, regenerate the metrics with
  `python -m tools.benchmarks.extraction_benchmark --write` and review the diff.
- 3B-1 regenerated it on purpose: the clause splitter keeps the dot of a title
  abbreviation ("Bros.", "vs.", "Dr.", "Vol.") and of "Gear.Club" inside the
  title, so 8 listings read joined titles (r1-014, r1-030, r1-074, r1-083,
  r1-085, r1-087, r1-091, r1-099; each change audited by hand). Blocking
  `unknown_extra` 364 -> 352; dispositions and reasons unchanged.

# Title candidates of the R1 lots (3B-0 / 3B-1)

`r1_title_candidates.json` is GROUND TRUTH, not behaviour: the candidate titles
that 3B-0 read in the `unknown_extra` fragments of `r1_lots.json`, labelled by
hand, one row per listing and candidate (827 rows, same synthetic ids `r1-NNN`).
Each row has:

- `texto`: the candidate as the 3B-0 reading gave it (normalized, list marker,
  price and platform removed). Titles split by the old clause splitter are kept
  split here ("plants vs", "zombies garden warfare"), as they came out then.
- `plataforma`: the platforms named in the listing (`?` when none).
- `clase` and `justificacion`:
  - `a`: a real game title, complete (289);
  - `b`: a real title with a typo, an abbreviation, a subtitle, attached noise
    ("precintado", "con caja", a price) or split in two (83);
  - `c`: not a game: a header, sale, logistics, language or state wording, an
    accessory or another product, a console name (430);
  - `d`: doubtful: a title that may not exist with that name, or several titles
    in one text (25).
- `fragmento`: the original text of the fragment it comes from.
- `titulo_esperado` (only `a` and `b`): the clean, complete title to look up in
  IGDB, normalized like the extractor (lower case, no accents or punctuation).
  Titles split in two get the joined title on both halves ("plants vs zombies
  garden warfare", "super smash bros ultimate", "brain training del dr
  kawashima"). Noise attached to a `b` is removed ("elden ring precintado" ->
  "elden ring"); an extra prefix too ("ctr crash team racing ..."). The rules
  never invent a word the seller did not write: when the exact title cannot be
  looked up from the text (an abbreviation like "fc24", a missing word like
  "Super Mario Bros. U Deluxe" without "New", two titles in one text), the
  value is `null` and `motivo_sin_titulo` says why (30 of the 83).

`tools/benchmarks/title_candidates_benchmark.py` runs `extract_title_candidates`
on every listing (detected games as the policy includes them) and writes
`r1_title_candidates_metrics.json`: recall of `a` (gate: at least 90 %), the
same for `b` with a title (informative), every `c` text that comes out (gate:
none), the `d` texts that come out (informative), the missed `a` rows with
their reason, and every output that matches no label, to review by hand.
`tests/unit/test_title_candidates_benchmark.py` checks both gates, the rules of
this fixture and that the saved metrics are current.

# Real comparables: "Grand Theft Auto V PS4" (3-0 / 3P-1)

`r3_0_gta_v_ps4_comparables.json` holds the 40 real results of one search
("Grand Theft Auto V PS4", one page, sub-block 3-0), used **only as test data**
for the comparable filter. Same anonymization as R1: synthetic ids
`g001` ... `g040`, only `title`, `description`, `price` and `currency`, no
seller data, no URLs; the id mapping stays in an ignored local folder. At the
final privacy review (3-commit) a pickup town became `[UBICACION]` (`g004`) and
an unexplained code with 7 digits (a possible reference) became `[REFERENCIA]` (`g009`); no verdict
changed.

Until 3A-2 each listing carried the filter's approved verdict (`expected`,
`rule`), which fixed behaviour, not truth. Since 3A-2 it carries a
ground-truth label instead, `comparable_valido` (`true`, `false`, `"dudoso"`)
and `motivo`, with the SAME written rules as r3p2 (next section), plus one
reason that only appears here: `solo_codigo` (false, a download code without
the physical game). Counts: 19 valid, 7 not valid, 14 doubtful.

| id | label | motivo | why |
|---|---|---|---|
| g002 g004 g007 g010 g012 g013 g014 g015 g016 g017 g019 g024 g026 g028 g029 g030 g036 g037 g038 | true | `valido` | one physical GTA V PS4, complete or nothing said about the box |
| g001 g003 g005 g008 g018 g021 g023 g025 g027 g032 g034 g035 g040 | dudoso | `edicion` | Premium Edition (pending, 3E) |
| g020 | dudoso | `edicion` | "contiene el folleto del Criminal Enterprise Starter Pack": that pack is the Premium Edition content, so it reads as a Premium copy without saying so |
| g006 g009 g022 | false | `solo_caja` | the cover or the box without the game (g009: user decision, 3A-2) |
| g011 | false | `otro_juego` | Mafia Trilogy |
| g031 | false | `lote` | three games, GTA V for PS3 |
| g033 | false | `consola` | PS4 console with GTA V |
| g039 | false | `solo_codigo` | only the Criminal Enterprise Starter Pack code |

`tests/integration/test_gta_v_ps4_comparables.py` checks the truth, not past
verdicts: every listing the filter accepts is labelled valid (hard rule), and
the GTA V recall is the regression value saved by the recall benchmark (game
`gta`). Valid listings the filter still misses (3A-2): `g004` (the seller
separates sentences with emojis, so the whole description reads as text after
the name) and `g029` ("Incluye el mapa físico original en el interior de la
caja": "fisico", "original", "interior" are not neutral). The typical price
calibration takes the GTA V valid listings from these labels too.

# Real comparables with ground truth: typical price calibration (3P-2)

`r3p2_typical_price_comparables.json` holds four real one-page searches made on
2026-12-05 with the bot's own client and the R1 guard (2.5 s between searches,
stop on 403/429/captcha; 4 requests in total): "Super Mario Odyssey Switch" (40),
"Donkey Kong Country Tropical Freeze Switch" (39), "Super Mario Maker 2 Switch"
(40) and "Assassins Creed Mirage PS5" (40). Used **only as test data**.

## Anonymization
Same procedure as R1 and 3-0: synthetic ids (`smo001`..., `dkc001`...,
`smm001`..., `acm001`...), only `title`, `description`, `price` and `currency`,
no seller data and no URLs; the id mapping stays in an ignored local folder.
Phone numbers and e-mails are redacted (none were found). One shop name in a
signature became `[VENDEDOR]`. New in 3P-2: towns named as a meeting point in
the text ("Entrega en mano en ...") became `[UBICACION]` (4 cases).

## Ground-truth labels
Each listing carries `comparable_valido` (`true`, `false` or `"dudoso"`) and a
`motivo`, written by reading every listing for its target game, with these rules:

| motivo | label | rule |
|---|---|---|
| `valido` | true | same game and platform, physical, one unit, complete (box, case, cover or sealed), not broken, not box/cover only, not a lot or accessory |
| `otro_juego` | false | another game |
| `otra_plataforma` | false | same game, another platform (e.g. a PS4 disc in a PS5 search) |
| `lote` | false | several games, or a list of games for sale |
| `consola` | false | console or bundle with hardware |
| `varias_unidades` | false | more than one copy sold together |
| `sin_caja` | false | says no box, or cartridge/card only |
| `solo_caja` | false | box or cover without the game |
| `formato_ambiguo` | dudoso | "cartucho de juego", "formato (fisico en) tarjeta" or "cartucho original" with nothing about the box |
| `edicion` | dudoso | a named edition other than the standard one (Launch, Limited Day One, Deluxe): pending product decision, like "Premium Edition" |
| `region_japonesa` | dudoso | Japanese edition |
| `plataforma_dudosa` | dudoso | the text names another platform (e.g. "Switch 2") |

A listing that says nothing about the box counts as complete (the photos,
which are not stored, usually show it); one that says it has no box does not.
"Dudoso" listings are left out of the calibration and of the metrics.

## Use
- `tests/integration/test_typical_price_calibration.py`: labels and privacy of
  the fixture; the typical price is computed on the **valid** listings, so the
  calibration of the estimator does not depend on the comparable filter. It
  fixes the regression values of the strategy chosen by the user
  (`group_selection = "cheapest_supported"`, 2026-12-05) for the four games and
  GTA V PS4 (`r3_0_gta_v_ps4_comparables.json`).
- `tools/benchmarks/comparable_recall_benchmark.py` (since 3A-2 also GTA V
  PS4 from `r3_0_gta_v_ps4_comparables.json`, as the fifth game `gta`) replays each search
  through the bot's collector (detector, target identity and comparable
  filter) and compares the accepted listings with the labels:
  `recall = accepted valid / valid`, `precision = accepted valid / (accepted
  valid + accepted invalid)`, per game and in total, plus the ids of the valid
  listings it misses. It writes `r3p2_comparable_recall_metrics.json`;
  `tests/unit/test_comparable_recall_benchmark.py` checks that it is
  deterministic and matches the saved metrics. The lexicon work of block 3A
  must raise the recall: regenerate with
  `python -m tools.benchmarks.comparable_recall_benchmark --write` and review
  the diff.

# P-2 price audit: comparables with ground truth and the user's references (7-1)

`p2_price_audit.json` holds the comparables that the supervised P-2 run
(2026-12-11, 1 page per query, Wallapop's default order) ACCEPTED for the 12
games audited in 7-0: GTA V PS4, Donkey Kong Country: Tropical Freeze, Spider-Man
PS4 and 9 Switch controls (182 listings). Used **only as test data**.

## Anonymization
Same procedure as R1, 3-0 and 3P-2: synthetic ids `p2-001` ... `p2-182` (sorted
by game, then price), only `title`, `description`, `price` and `currency`, no
seller data and no URLs; the id mapping stays in an ignored local folder.
Descriptions went through `redact_contact_data` (one phone became `[TELEFONO]`),
three meeting points became `[UBICACION]` and one shop name `[VENDEDOR]`.

## Labels
Each listing carries `label` (`si`, `no` or `?`) and `motivo`, with the r3 rules
of the 3P-2 section above: a listing that says nothing about the box counts as
complete; "cartucho" or "formato (fisico en) tarjeta" with nothing about the box
is `?` (`formato_ambiguo`), because Wallapop's listing card writes it for every
Switch cartridge. 7-0 labelled GTA V, DKC, Spider-Man, SMB Wonder, MK8 Deluxe
and Pokemon Sword; 7-1 labelled the other six controls (`labelled_in: "7-1"`).
The user confirmed the GTA V labels, including its two `?`
(`confirmed_by_user: true`).

## References
`references` holds the user's prices with their source: the review sheet of 7-1
(2026-12-13, looking at the listings) for GTA V 11.50-12.00, Splatoon 3 ~20.00,
Pokemon Sword 22.00-23.00 and FIFA 22 Legacy 4.00; the answer to P-2 for the
controls whose current value the user accepted. The earlier GTA V 9.00-9.50 is
kept as `superseded` (from memory); DKC has none (the user's 24.50 was
cartridge only, not comparable with boxed listings).

## Use
- `tests/integration/test_p2_price_audit_fixture.py`: privacy and labels; the
  typical method reproduces the 12 P-2 prices; `undercut_cheapest` with the
  template parameters gives the prices fixed by the 7-1 sweep, within
  max(10 %, 1 EUR) of every reference.
- `tools/benchmarks/price_rule_benchmark.py` writes `p2_price_rule_metrics.json`
  (K = 2, 3, 4); `tests/unit/test_price_rule_benchmark.py` checks it.

# P-2 lot texts: expected titles line by line (3A-3a)

`p2_lot_texts.json` holds the 54 P-2 candidate lots whose title announces a lot
and whose description has at least three lines (8 ELIGIBLE, 36 AMBIGUOUS and 10
IGNORED in the P-2 run, kept in `disposicion_p2`). It is GROUND TRUTH for the
title candidates of a lot, not behaviour. Used **only as test data**.

## Anonymization
Same procedure as the price audit: synthetic ids `p2l-001` ... `p2l-054` (sorted
by the real id), only `title`, `description`, `price` and `currency`, no seller
data and no URLs; the id mapping stays in an ignored local folder. Texts went
through `redact_contact_data` (nothing to replace) and one delivery place became
`[UBICACION]`.

## Labels
`lineas` has one row per non-empty line (`n` 0 is the listing title):
- `juego`: `esperado` lists its titles, normalized like the extractor, with the
  copies the seller wrote ("FIFA 10 x 2" -> `fifa 10`, 2; "FIFA 20 y 23" -> two
  titles). Noise the seller attached is removed with the R1 rules ("(Precintado)",
  a price, "- PAL ESP", a Spanish "(Edición Platinum)"); an English edition the
  seller wrote stays ("Watch Dogs 2 Deluxe Edition").
- `no_juego` with `motivo`: presentation, sale or price, state, logistics,
  language, header, accessory, console, tags, comment.
- `duda` with `motivo`: a sold or duplicated copy, a typo, an unknown or wrong
  title, a line with a risk (it blocks the lot, so it is never read). Left out of
  precision and recall.
373 game lines (376 titles), 186 not games and 19 doubtful.

## Use
`tests/integration/test_p2_lot_texts_fixture.py`: privacy and format, and the
title candidates measured in 3A-3a as a gate (precision 0.934 and recall 0.970
may rise, never fall; every unbulleted, multi-title and copy line is found).
