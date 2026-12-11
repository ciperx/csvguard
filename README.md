# csvguard

A tiny, dependency-free checker for the most common broken-report cause: a CSV header
that has drifted from the schema the rest of the pipeline expects.

`csvguard` reports **missing**, **extra**, **duplicated** and **renamed** columns, notices
column reordering and ragged rows, and can write a repaired copy **without touching the
values**. Single file, standard library only, exit codes you can wire into a shell script.

## Why

A report generator fails and the data is fine — one column is spelled `ammount` instead of
`amount`. Fixing that by hand is fine once; fixing it on every run is how pipelines rot.
`csvguard` makes the drift loud and the repair mechanical.

## Install

```bash
curl -O https://raw.githubusercontent.com/ciperx/csvguard/main/csvguard.py
chmod +x csvguard.py
```

Python 3.9+ (tested on 3.14). No third-party packages.

## Usage

```bash
# compare a file against an inline schema
python3 csvguard.py check data.csv --expect id,date,region,amount,currency

# compare against a schema file (one column per line, or comma-separated)
python3 csvguard.py check data.csv --expect-file tests/schema.txt

# machine-readable output
python3 csvguard.py check data.csv --expect-file tests/schema.txt --json

# write a repaired copy: rename near-misses, drop extra columns, restore order
python3 csvguard.py fix data.csv --expect-file tests/schema.txt -o fixed.csv
```

Exit codes: `0` headers match, `1` drift found, `2` usage or IO error.

## What it detects

| Finding | Example |
| --- | --- |
| `missing` | schema wants `amount`, file has nothing similar |
| `renamed` | `ammount` → `amount` (similarity ≥ `--fuzzy`, default 0.75) |
| `extra` | `notes` present, not in schema (dropped by `fix`) |
| `duplicated` | the same column name twice |
| `reordered` | all columns present, wrong order (`fix` restores schema order) |
| `ragged_rows` | a row whose cell count differs from the header |

Delimiter (`,` `;` tab `|`), UTF-8 BOM and blank lines are handled automatically.

## Real output

```console
$ python3 csvguard.py check tests/clean.csv --expect-file tests/schema.txt
OK tests/clean.csv delimiter=',' rows=2
$ echo $?
0

$ python3 csvguard.py check tests/drift.csv --expect-file tests/schema.txt
DRIFT tests/drift.csv delimiter=',' rows=2
  extra: notes
  renamed: 'ammount' -> 'amount'
  order differs from expected
$ echo $?
1

$ python3 csvguard.py fix tests/drift.csv --expect-file tests/schema.txt
id,date,region,amount,currency
1,2026-12-01,EU,120.50,EUR
2,2026-12-01,US,80.00,USD
```

## Limits (on purpose)

- It never guesses that a column is missing; below the similarity cutoff it reports `extra`
  and `missing` and leaves the decision to you.
- `fix` only renames, drops and reorders columns. It does not coerce types, parse dates or
  rewrite cell values.
- No streaming mode yet: the file is read into memory. Fine for reports up to a few hundred
  MB; use `csv` directly for anything larger.

## Tests

`tests/` holds two fixtures: a clean file and one with a misspelled, reordered header plus an
extra column. The real output above comes from those files.

## License

MIT — see [LICENSE](LICENSE).
