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
- `tests/unit/test_extraction_benchmark.py` checks that the benchmark runs, is
  deterministic and matches `r1_baseline_metrics.json`. When the extractor
  changes on purpose, regenerate the metrics with
  `python -m tools.benchmarks.extraction_benchmark --write` and review the diff.

# Real comparables: "Grand Theft Auto V PS4" (3-0 / 3P-1)

`r3_0_gta_v_ps4_comparables.json` holds the 40 real results of one search
("Grand Theft Auto V PS4", one page, sub-block 3-0), used **only as test data**
for the comparable filter. Same anonymization as R1: synthetic ids
`g001` ... `g040`, only `title`, `description`, `price` and `currency`, no
seller data, no URLs; the id mapping stays in an ignored local folder. At the
final privacy review (3-commit) a pickup town became `[UBICACION]` (`g004`) and
an unexplained code with 7 digits (a possible reference) became `[REFERENCIA]` (`g009`); no verdict
changed.

Each listing also carries the approved verdict for the target
Grand Theft Auto V / PS4:
- `expected`: `ACCEPTED` (valid comparable) or `REJECTED`.
- `rule` (only when rejected), by name, so it survives line shifts:

| rule | where (at 3P-1) |
|---|---|
| `not_eligible_individual` | `rule_based_comparable_filter.py:95` (eligibility is not ELIGIBLE_INDIVIDUAL: editions, lots, consoles, codes, unrecognized contents) |
| `identity_residue` | `rule_based_comparable_filter.py:97` (`needs_identity_resolution`: text left after every name of the game) |
| `other_product` | `rule_based_comparable_filter.py:121-126` (other product words, e.g. "protector") |
| `target_not_detected` | `wallapop_price_collector.py:287-299` (the target identity is not detected) |

`tests/integration/test_gta_v_ps4_comparables.py` checks every verdict and
rule. Two rejections are known false negatives kept on purpose until the
lexicon work (block 3A): `g019` ("protector para el polvo", `other_product`)
and `g004` (condition wording in the description, `identity_residue`).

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
- `tools/benchmarks/comparable_recall_benchmark.py` replays each search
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
