# Sequencing Metadata Curator

Build a queryable SQLite database from a sequencing run report. The curator keeps study, sample, experiment and run identifiers separate. Two runs from the same experiment count as two runs and one experiment.

**Development preview.** This standalone tool demonstrates metadata curation with synthetic records. It contains no research dataset, study selection criteria or scientific findings.

## Try it offline

Python 3.9+ with SQLite support. No packages to install.

```sh
python3 curator.py --demo demo.sqlite
python3 -m unittest -v
```

The demo creates four runs. Study P1 has two samples, two experiments and three runs. One run lacks an instrument platform. P2 has one sample and one run.

## Import your own report

```sh
python3 curator.py --tsv report.tsv catalog.sqlite
```

For a public [ENA run report](https://ena-docs.readthedocs.io/en/latest/retrieval/programmatic-access/file-reports.html), replace STUDY_ACCESSION with the study identifier. This option requests metadata only.

```sh
python3 curator.py --ena STUDY_ACCESSION ena.sqlite
```

Use a fresh output name for every import. The input must be a UTF-8 tab-separated table with one row per run. Additional columns are ignored.

| Field | Rule |
|---|---|
| study_accession | Required study identifier |
| sample_accession | Required sample identifier |
| experiment_accession | Must map to one study, sample and platform |
| run_accession | Unique across the report |
| instrument_platform | Required column. Empty values become SQL NULL |

## Explore the data

Run these queries in any SQLite client.

```sql
SELECT * FROM study_summary ORDER BY study;

SELECT study, run, source, sha256
FROM run_metadata JOIN snapshots ON snapshot = sha256
WHERE platform IS NULL;
```

The five tables are studies, samples, experiments, runs and snapshots. The two views expose joined records and per-study counts. A SHA-256 digest identifies the input bytes. Keep the original report separately for reproducibility.

Imports use a transaction with foreign key enforcement, integrity checks and row-count reconciliation. Duplicate runs and conflicting experiment assignments fail the import. This strict model assumes one sample per experiment. The report is read into memory. Tests use a simulated ENA response.
