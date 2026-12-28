"""Build a validated SQLite snapshot from run metadata."""
import argparse
import csv
import hashlib
import io
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

FIELDS = ("study_accession", "sample_accession", "experiment_accession",
          "run_accession", "instrument_platform")
DEMO = ("\t".join(FIELDS) + "\n"
        "P1\tS1\tE1\tR1\tILLUMINA\n"
        "P1\tS1\tE1\tR2\tILLUMINA\n"
        "P1\tS2\tE2\tR3\t\n"
        "P2\tS3\tE3\tR4\tPACBIO_SMRT\n").encode()
SCHEMA = """
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TABLE snapshots(source TEXT NOT NULL, sha256 TEXT PRIMARY KEY NOT NULL);
CREATE TABLE studies(study TEXT PRIMARY KEY NOT NULL);
CREATE TABLE samples(sample TEXT PRIMARY KEY NOT NULL);
CREATE TABLE experiments(
    experiment TEXT PRIMARY KEY NOT NULL,
    study TEXT NOT NULL REFERENCES studies,
    sample TEXT NOT NULL REFERENCES samples,
    platform TEXT
);
CREATE TABLE runs(
    run TEXT PRIMARY KEY NOT NULL,
    experiment TEXT NOT NULL REFERENCES experiments,
    snapshot TEXT NOT NULL REFERENCES snapshots
);
CREATE VIEW run_metadata AS
    SELECT study, sample, experiment, run, platform, snapshot
    FROM runs JOIN experiments USING(experiment);
CREATE VIEW study_summary AS
    SELECT study, count(DISTINCT sample) AS samples,
           count(DISTINCT experiment) AS experiments, count(*) AS runs,
           count(*) - count(platform) AS missing_platform
    FROM run_metadata GROUP BY study;
"""


def fetch(accession):
    if not re.fullmatch(r"(?:[ESD]RP|PRJ[EDN][A-Z])[0-9]+", accession):
        raise ValueError("expected a study accession")
    params = urlencode(dict(accession=accession, result="read_run",
                            format="tsv", fields=",".join(FIELDS)))
    with urlopen("https://www.ebi.ac.uk/ena/portal/api/filereport?" + params,
                 timeout=45) as response:
        return response.read()


def build(raw, source, output):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="\t",
                            strict=True)
    headers = reader.fieldnames or []
    if not set(FIELDS).issubset(headers) or len(set(headers)) != len(headers):
        raise ValueError("expected unique headers including " + ", ".join(FIELDS))
    digest = hashlib.sha256(raw).hexdigest()
    output = Path(output)
    output.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(output)) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO snapshots VALUES (?,?)", (source, digest))
            count = 0
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"line {reader.line_num}: ragged row")
                study, sample, exp, run, platform = (row[k].strip() for k in FIELDS)
                if not all((study, sample, exp, run)):
                    raise ValueError(f"line {reader.line_num}: missing identifier")
                db.execute("INSERT OR IGNORE INTO studies VALUES (?)", (study,))
                db.execute("INSERT OR IGNORE INTO samples VALUES (?)", (sample,))
                attributes = (study, sample, platform or None)
                previous = db.execute(
                    "SELECT study,sample,platform FROM experiments WHERE experiment=?",
                    (exp,)).fetchone()
                if previous is None:
                    db.execute("INSERT INTO experiments VALUES (?,?,?,?)",
                               (exp, *attributes))
                elif previous != attributes:
                    raise ValueError(f"line {reader.line_num}: conflicting experiment {exp}")
                db.execute("INSERT INTO runs VALUES (?,?,?)", (run, exp, digest))
                count += 1
            if not count:
                raise ValueError("no runs returned")
            if (db.execute("PRAGMA foreign_key_check").fetchone() or
                    db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or
                    db.execute("SELECT count(*) FROM run_metadata").fetchone() != (count,)):
                raise ValueError("database verification failed")
            return db.execute("SELECT * FROM study_summary ORDER BY study").fetchall()
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo", action="store_true")
    group.add_argument("--tsv", type=Path)
    group.add_argument("--ena", metavar="STUDY")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.tsv:
            raw, source = args.tsv.read_bytes(), args.tsv.name
        elif args.ena:
            raw, source = fetch(args.ena), "ENA:" + args.ena
        else:
            raw, source = DEMO, "synthetic"
        results = build(raw, source, args.output)
    except (OSError, sqlite3.Error, ValueError, csv.Error) as error:
        parser.error(str(error))
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["study", "samples", "experiments", "runs", "missing_platform"])
    writer.writerows(results)


if __name__ == "__main__":
    main()
