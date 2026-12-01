# schemalens

[![CI](https://github.com/Aaron367123/schemalens/actions/workflows/ci.yml/badge.svg)](https://github.com/Aaron367123/schemalens/actions/workflows/ci.yml)

Reverse-engineer the schema of an unknown database or folder of CSVs.

**[Try it in your browser](https://aaron367123.github.io/demos/schemalens/index.html?autorun=clinic)**
(the real package running on Pyodide; files you drop in never leave your machine) ·
[Case study](https://aaron367123.github.io/projects/schemalens.html)

Point it at a SQLite file or a directory of CSV exports with no documentation and it tells you what is in
there: the type of every column (from the values, not the declared types), the primary key of every table,
the foreign-key relationships between tables with a confidence score and the evidence behind it, the
data-quality problems that will break a migration, and an ER diagram.

```
pip install -e .
schemalens report path/to/client_export/ --out report.html
```

## Why

Data migration starts with someone handing over "the data": a database dump with constraints stripped,
or a zip of CSVs from a system nobody on the project has seen. Before anything can be mapped into the
new system you have to work out which column is the key, which columns point at which tables, and where
the data contradicts itself (orders for patients who were deleted, a status column spelled three ways,
dates in two formats). That is usually done by hand with a lot of `SELECT DISTINCT`. schemalens does
the first pass automatically, shows its working, and is honest about what it is unsure of.

The core is standard-library Python (`sqlite3`, `csv`, `re`, `datetime`, ...), so the same package also
runs in the browser under Pyodide: see the [browser demo](#browser-demo).

## Quick start

```bash
python -m venv .venv && .venv/Scripts/activate        # Windows; use .venv/bin/activate elsewhere
pip install -e ".[dev]"

schemalens profile  chinook.sqlite                     # per-column profile
schemalens infer    chinook.sqlite --ignore-declared   # keys + relationships, with evidence
schemalens quality  export_folder/ --fail-on high      # findings; exit 1 if any are high severity
schemalens report   export_folder/ --out report.html   # everything, as one self-contained page
schemalens infer    export_folder/ -f mermaid          # also: json, md, dot, ddl
schemalens export-csv chinook.sqlite out/              # dump a SQLite DB to one CSV per table
```

Inputs: a SQLite file, a single CSV/TSV file, or a folder of them (one table per file, delimiter
sniffed per file, UTF-8 with Latin-1 fallback). `--ignore-declared` makes it ignore any PRIMARY KEY /
FOREIGN KEY constraints declared in SQLite, which is how the evaluation works. Other engines can be
added by implementing the small `Source` interface in `src/schemalens/sources.py` (tables, columns,
row count, ordered scan; declared constraints optional).

| Format | `profile` | `infer` | `quality` | `report` |
|---|:-:|:-:|:-:|:-:|
| text (terminal) | default | default | default | |
| HTML (self-contained, Mermaid from a pinned CDN build) | | | | default |
| JSON ([documented, versioned](docs/json-schema.md)) | yes | yes | yes | yes |
| Markdown | yes | yes | yes | yes |
| Mermaid `erDiagram` / Graphviz DOT / SQL DDL | | yes | | yes |

## Example: Chinook with its constraints ignored

`schemalens infer Chinook_Sqlite.sqlite --ignore-declared -f mermaid --er-columns keys` (all 11 tables,
key columns only; confidence in brackets):

```mermaid
erDiagram
    Album {
        int AlbumId PK
        int ArtistId FK
    }
    Artist {
        int ArtistId PK
    }
    Customer {
        int CustomerId PK
        int SupportRepId FK
    }
    Employee {
        int EmployeeId PK
        int ReportsTo FK
    }
    Genre {
        int GenreId PK
    }
    Invoice {
        int InvoiceId PK
        int CustomerId FK
    }
    InvoiceLine {
        int InvoiceLineId PK
        int InvoiceId FK
        int TrackId FK
    }
    MediaType {
        int MediaTypeId PK
    }
    Playlist {
        int PlaylistId PK
    }
    PlaylistTrack {
        int PlaylistId PK, FK
        int TrackId PK, FK
    }
    Track {
        int TrackId PK
        int AlbumId FK
        int MediaTypeId FK
        int GenreId FK
    }
    Artist ||--o{ Album : "ArtistId (1.00)"
    Employee ||--o{ Customer : "SupportRepId (0.75)"
    Employee |o--o{ Employee : "ReportsTo (0.75)"
    Customer ||--o{ Invoice : "CustomerId (1.00)"
    Invoice ||--o{ InvoiceLine : "InvoiceId (1.00)"
    Track ||--o{ InvoiceLine : "TrackId (1.00)"
    Playlist ||--o{ PlaylistTrack : "PlaylistId (1.00)"
    Track ||--o{ PlaylistTrack : "TrackId (1.00)"
    Album ||--o{ Track : "AlbumId (1.00)"
    Genre ||--o{ Track : "GenreId (1.00)"
    MediaType ||--o{ Track : "MediaTypeId (1.00)"
```

The hard one, `Customer.SupportRepId -> Employee.EmployeeId`, comes with its evidence:

```
0.75  Customer.SupportRepId -> Employee.EmployeeId
      - 100.0% of 3 distinct values (and 100.0% of rows) found in Employee.EmployeeId (+0.35)
      - name: role name 'SupportRepId' (~'rep') pointing at a people table (+0.35)
      - types: int -> int (+0.15)
      - only 3 distinct value(s): weak evidence (-0.10)
      - best of 10 candidate parents (next: Track.TrackId at 0.00)
```

The values {3, 4, 5} are also contained in nine other integer keys, which is exactly why containment
alone is not enough. A full HTML report is in [`docs/examples/chinook-report.html`](docs/examples/chinook-report.html).

## How inference works

**1. Profiling.** One streaming pass per table builds a value-to-count map per column (capped at 200,000
distinct values per column). Each distinct value is classified once (`int`, `float`, `bool`, `date`,
`datetime`, `uuid`, `email`, `text`, `blob`; zero-padded digit strings such as `01581` stay text). A
column's type is the single observed type, a widening (int+float, date+datetime), or the dominant type
if it covers at least 90% of values; otherwise text. Blank strings and placeholders such as `NULL` or
`N/A` are counted as missing, not as values. The profile also records nulls, distinct count, uniqueness,
min/max/mean, length range, top values, value "shapes" (`A9A 9A9`) and date formats.
Tables over `--max-rows` (default 1,000,000) are **sampled deterministically**: evenly spaced rows by
position, no randomness, so every run sees the same rows.

**2. Candidate keys.** Any non-null, unique column is a candidate, scored with an additive scorecard
(`src/schemalens/keys.py`):

| Signal | Weight |
|---|---:|
| unique and non-null (base) | +0.40 |
| name is the table's own key (`id`, `CustomerId` in `Customer(s)`, `customer_code`) | +0.30 |
| other key-like suffix (`...id`, `...key`, `...code`, `...no`) | +0.15 |
| named after *another* table's key (looks like a foreign key) | -0.20 |
| integer / UUID values | +0.10 |
| dense integer sequence (distinct / (max-min+1) >= 0.9) | +0.10 |
| first column / second column | +0.10 / +0.05 |
| long text (max length > 40) | -0.20 |
| float / date-time / e-mail values | -0.25 / -0.25 / -0.05 |

If no single column scores at least 0.5, a bounded search looks for minimal unique combinations of 2,
then 3 columns from a pool of the 8 most key-like columns, pruning any combination whose distinct-count
product is below the row count and any superset of a key already found. Composite keys score 0.35, plus
up to 0.15 for key-like names, +0.25 when every column is named after a table's key (a junction table
such as `PlaylistTrack`), +0.05 if they are the leading columns, and -0.05 per column beyond two. A column
named as the table's own key that is *almost* unique (>= 80% unique, <= 20% NULL) is kept as a
**violated** key with a -0.25 penalty, so a broken primary key is reported rather than silently replaced.
The best candidate scoring at least 0.30 becomes the primary key.

**3. Foreign keys by inclusion dependency.** For every child column (int, text, UUID or e-mail; not
boolean-like) and every referenceable key (each table's primary key plus other strong single-column
keys), compute what share of the child's distinct values, and of its rows, exist in the parent.
Candidates need distinct containment >= 0.9 (`--containment`), or row containment >= 0.9 with distinct
containment >= 0.5, so orphans are tolerated and reported rather than hiding the relationship. Each
candidate is scored (`src/schemalens/relationships.py`):

| Signal | Weight |
|---|---:|
| naming evidence (0..1, below) | x 0.50 |
| containment (mean of distinct and row containment) | x 0.35 |
| type agreement (same type 1, int vs text 0.5) | x 0.15 |
| child has <= 2 / <= 5 distinct values (booleans, small ints) | -0.30 / -0.20; halved with fair naming evidence, waived with strong |
| child column is its own table's single-column key | -0.35 unless the name matches |
| self-reference without naming evidence | -0.30 |
| values also contained in *k* other keys, weak naming | -0.08 per extra key, max -0.32 |

Naming evidence: the same name as the parent key, or `<parent table>` + key suffix, scores 1.0; ending
with the parent key name (`manager_staff_id`) 0.85; containing the parent table name 0.75; a role word
(`rep`, `manager`, `reportsto`, `owner`, ...) pointing at a table of people 0.70; a word that prefixes
the parent table name (`ShipVia` -> `Shippers`) 0.55; close spelling 0.5. Each child column keeps only
its best parent. At **0.55 or above** a relationship is asserted; from **0.40 to 0.55** it is listed as a
suggestion and never asserted. With no naming evidence the maximum score is 0.50, so containment alone
never asserts a relationship: on data with cryptic column names you get suggestions, not claims.

**4. Data-quality checks** (`src/schemalens/quality.py`), each with a severity, a count and sample values:
orphaned rows (from the relationships, with the missing values), duplicate key values, NULL/empty keys,
mixed types (a typed column with 80-99% conforming values), inconsistent date formats, leading/trailing
whitespace (medium severity in key columns, where joins silently fail), case-only variants in categorical
columns, and missing values encoded more than one way (NULL, `''`, `'N/A'`).

## Evaluation

`python scripts/fetch_datasets.py && python scripts/make_tpch.py && python scripts/evaluate.py` regenerates
[`docs/evaluation.md`](docs/evaluation.md) and `docs/evaluation.json`. Ground truth is each database's
declared PRIMARY KEY / FOREIGN KEY constraints; inference runs with `--ignore-declared` on the SQLite file
and on a CSV export of every table (no types at all). A relationship is correct only if child table,
child column, parent table and parent column all match.

Chinook, Northwind and Sakila are **development** sets: the heuristics were designed or corrected while
looking at them, so their scores are optimistic. The evaluation is run in rounds, each with a fresh
held-out set:

- **Round 1** held out **Sakila**. With the weights frozen and committed (`1427cd5`) before it was ever
  run, it scored PK precision 0.93 / recall 0.88 and FK precision 0.86 / recall 0.86.
- **Round 2** fixed the four error causes Sakila exposed (below), which makes Sakila a development set,
  and holds out **TPC-H**. Its ground truth was written from the TPC-H specification and committed
  (`bd26596`) and the heuristics frozen (`0db1a2a`) before schemalens was run on it once.

| Dataset | Role | Input | PK precision | PK recall | PK F1 | FK precision | FK recall | FK F1 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Chinook (11 tables, 11 FKs) | development | SQLite | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| | | CSV | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| Northwind (13 tables, 13 FKs) | development | SQLite | 1.00 | 0.85 | 0.92 | 1.00 | 0.85 | 0.92 |
| | | CSV | 1.00 | 0.85 | 0.92 | 1.00 | 0.85 | 0.92 |
| Sakila (16 tables, 22 FKs) | development (round-1 held-out) | SQLite | 1.00 | 0.94 | 0.97 | 1.00 | 0.95 | 0.98 |
| | | CSV | 1.00 | 0.94 | 0.97 | 1.00 | 0.95 | 0.98 |
| **TPC-H (8 tables, 10 FKs)** | **held-out** | SQLite | 1.00 | 1.00 | 1.00 | 1.00 | 0.70 | 0.82 |
| | | CSV | 1.00 | 1.00 | 1.00 | 1.00 | 0.70 | 0.82 |

TPC-H (scale factor 0.01, about 87,000 rows) is generated locally by `scripts/make_tpch.py` using
DuckDB's built-in `dbgen`, so nothing is downloaded or redistributed. It is a useful test because its
naming differs from every development set: columns carry a table prefix (`o_custkey` references
`customer.c_custkey`) and keys end in `key`. That style is public and was known in advance, but no rule
was written for it. SQLite and CSV results are identical on all four datasets, which is the point of
inferring from values rather than declared types.

Every miss, with the reason the harness extracted:

- **Northwind** (2 PK and 2 FK misses): `CustomerCustomerDemo` and `CustomerDemographics` are empty
  tables. There is nothing to infer from, and the tool does not guess.
- **Sakila**: `film_text` is empty, and `film.original_language_id` is always NULL. In round 1 it also
  showed four real flaws, each fixed with a general rule and a unit test that fails on the old code:
  - `film_category`: every film has one category, so `film_id` alone was unique and the composite
    `(film_id, category_id)` was never searched. A unique column named after *another* table's key no
    longer blocks the composite search, but the composite must be a junction (every column named after
    a table's key), so one-to-one extension tables keep their single key.
  - `film.rental_duration -> rental.rental_id`: "<table name> + an ordinary word" describes the table,
    it doesn't point at it, so it no longer counts as naming evidence (`ShipVia -> Shippers` still does).
  - `store.store_id -> store.manager_staff_id`: a table's own key never references another of its own
    columns, and a unique column named after another table's key is not a target for references.
  - `film.language_id` holds only the value 1 and was skipped as boolean-like. A single-valued column
    named exactly after another table's key is now still considered.
- **TPC-H, held-out** (3 FK misses, no false positives, every primary key right including the two
  composite ones):
  - `lineitem.(l_partkey, l_suppkey) -> partsupp`: a composite foreign key. Only single-column foreign
    keys are inferred.
  - `orders.o_custkey -> customer.c_custkey` and `lineitem.l_suppkey -> supplier.s_suppkey`: no naming
    rule connects `o_custkey` to `customer` (the prefix hides the shared word), and the values also fit
    inside `part.p_partkey`, so both scored below the acceptance threshold (0.42 and 0.34) in a tie.

### Messy-migration detection

`scripts/make_messy.py` copies a clean database without constraints and injects known problems with a
fixed seed (about 2% of rows each, two of each kind where the schema allows), writing a manifest of what
went where. Over seeds 1-3:

| Dataset | Role | Injected | Detected | Recall | False alarms |
|---|---|---:|---:|---:|---:|
| Chinook | development | 45 | 45 | 1.00 | 0 |
| Northwind | development | 48 | 48 | 1.00 | 0 |
| Sakila | development | 36 | 35 | 0.97 | 0 |
| **TPC-H** | **held-out** | **42** | **22** | **0.52** | 0 |

On the development sets 128 of 129 injected problems are found, but the held-out set shows that number
is optimistic, for two reasons:

- **Damaged keys with prefixed names.** When duplicates or NULLs are injected into a key, the column is
  no longer unique, and with declared constraints ignored the tool only treats a near-unique column as a
  damaged key if it has a familiar own-key name (`id`, `nation_id`, `NationKey`). `n_nationkey` doesn't
  match, so no key is inferred for that table and the duplicate and NULL-key checks never run (12 of the
  20 misses). The orphan checks that depend on the missed relationships account for 6 more.
- **Case variants in a high-cardinality column** (`o_clerk`, about 1,300 distinct values) are not
  flagged: that check is aimed at categorical columns (2 misses).

The generator and the checks were written together and the problem types map one-to-one onto the
checks, so even the development numbers show that the checks fire at ~2% contamination on real schemas
and stay quiet otherwise, not that they catch everything a real client export contains.

The clean databases also produce findings, and most are real: Chinook has `'Edinburgh '` with a trailing
space (1 customer, 7 invoices); the Northwind port mixes `YYYY-MM-DD` and `YYYY-MM-DD hh:mm:ss` in its
order dates (830 of 16,282 rows) and has a `'Val2 '` customer ID with a trailing space that 159 orders
reference; TPC-H's generated text fields end in spaces (3,588 of 15,000 order comments). One is a false
positive the harness can't label: TPC-H's `l_shipinstruct` has a legitimate value `'NONE'`, which the
tool reads as a missing-value marker. These were verified with SQL.

## Browser demo

`demo/` is a static page that loads [Pyodide](https://pyodide.org) 0.26.4 and Mermaid 11.4.1 from
jsDelivr (pinned versions), copies this package's `.py` files into the in-browser Python, and runs it on
a bundled sample or on files you drop on the page. Dropped files are read locally and never uploaded.

```bash
python scripts/sync_demo.py          # after changing src/: copies the package into demo/py/
python -m http.server 8000           # from the repo root; any static server works
# open http://localhost:8000/demo/   (add ?theme=light, or ?autorun=clinic / ?autorun=chinook)
```

Samples: a synthetic "messy clinic" EMR-style export (`scripts/make_demo_data.py`, fixed seed, entirely
fabricated, with planted orphans, a double-loaded patient, mixed date formats and more) and Chinook as
typeless CSVs (redistributed under its licence). `tests/test_demo_sync.py` fails if the demo's copy of
the package drifts from `src/`.

## Limitations

- **Single-column foreign keys only.** Composite FKs are missed (TPC-H's `lineitem -> partsupp`).
- **Table-prefixed names** (`o_custkey`, `n_nationkey`) give no naming evidence, so their relationships
  stay below the acceptance threshold, and a damaged key with such a name is not recognised (TPC-H).
- **Naming matters.** Without naming evidence a relationship is at most a suggestion, by design. Role
  names outside a small built-in list end up as suggestions (`SupportRepId -> Employee` works;
  `prescriber_id -> providers` in the clinic demo does not).
- **Uniqueness is a property of the data you have**, not of the business rule. Junction tables are now
  handled when every column is named after a table's key; other accidental uniqueness can still win.
- Tiny tables give weak evidence, and single-valued columns are only considered as FK children when
  their name matches another table's key exactly.
- Above `--max-rows` the profile is a deterministic systematic sample, so counts on those tables are
  estimates, and uniqueness and containment are only checked on the sample.
- Date detection covers common formats (ISO, `MM/DD/YYYY`, `DD/MM/YYYY`, `DD.MM.YYYY`, `DD-Mon-YYYY`,
  `Mon DD, YYYY`); a column where every slash date is ambiguous cannot tell US from European order.
- Only SQLite and CSV are implemented. The `Source` interface is the extension point.

## Project layout

```
src/schemalens/    sources.py profile.py values.py names.py keys.py relationships.py quality.py
                   analyze.py render.py report.py cli.py evaluation.py
scripts/           fetch_datasets.py evaluate.py make_messy.py make_demo_data.py sync_demo.py
tests/             pytest suite (fixture: a small "shop" DB with known keys, relationships and problems)
demo/              static browser demo (Pyodide)
docs/              evaluation.md/.json, json-schema.md, examples/
```

## Licence

Code: MIT, see [LICENSE](LICENSE). Datasets keep their own licences, see [DATASETS.md](DATASETS.md);
only Chinook (MIT-style) is redistributed, in `demo/samples/chinook/` and `docs/examples/`, with its notice.
