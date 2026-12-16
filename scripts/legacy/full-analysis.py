#!/usr/bin/env python3
"""
pairwise_compare.py

Run pairwise comparisons between every file in a "normal" folder and every file
inside subdirectories of an "abnormal" root folder by invoking an external
script/command for each pair.

This version runs:

    python compare_traces.py --out <abnormal_subdir>/<normalstem>-<abnormalstem>.out <normal> <abnormal>

for each normal (path_a) and abnormal (path_b) file pair, organizing results in
subdirectories matching each abnormal subfolder.
"""

from __future__ import annotations
import argparse
import csv
import datetime
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import islice
from pathlib import Path


def collect_files(root: Path, recursive: bool = True, pattern: str = "*"):
    files = []
    if recursive:
        for p in root.rglob(pattern):
            if p.is_file():
                files.append(p)
    else:
        for p in root.glob(pattern):
            if p.is_file():
                files.append(p)
    files.sort()
    return files


def collect_abnormal_files(abnorm_root: Path, recursive_in_subdirs: bool = False, pattern: str = "*"):
    files = []
    if not abnorm_root.is_dir():
        return files
    for child in sorted(abnorm_root.iterdir()):
        if child.is_dir():
            files.extend(collect_files(child, recursive_in_subdirs, pattern))
    return files


def run_pair(normal: Path, abnormal: Path, abnormal_root: Path, timeout: int | None = None):
    # Derive subdirectory relative to abnormal_root
    rel_subdir = abnormal.parent.relative_to(abnormal_root)
    out_dir = Path(rel_subdir)
    out_dir.mkdir(parents=True, exist_ok=True)

    out_name = f"{normal.stem}-{abnormal.stem}.out"
    out_path = out_dir / out_name

    cmd = [
        "python", "compare_traces.py",
        "--out", str(out_path),
        str(normal), str(abnormal)
    ]

    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return normal, abnormal, completed.returncode, completed.stdout, completed.stderr
    except subprocess.TimeoutExpired as e:
        return normal, abnormal, -1, "", f"TIMEOUT: {e}"
    except Exception as e:
        return normal, abnormal, -2, "", f"EXCEPTION: {e}"


def truncate(s: str, length: int = 200):
    if s is None:
        return ""
    s = s.replace("\r\n", "\\n")
    return s if len(s) <= length else s[:length] + "..."


def main():
    parser = argparse.ArgumentParser(description="Run pairwise trace comparisons between normal and abnormal data.")
    parser.add_argument("--normal-dir", required=True, type=Path)
    parser.add_argument("--abnormal-root", required=True, type=Path)
    parser.add_argument("--normal-recursive", action="store_true")
    parser.add_argument("--abnormal-recursive", action="store_true")
    parser.add_argument("--pattern", default="*")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=None)
    parser.add_argument("--max-pairs", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--log-csv", type=Path, default=Path("pairwise_results.csv"))
    args = parser.parse_args()

    normal_files = collect_files(args.normal_dir, recursive=args.normal_recursive, pattern=args.pattern)
    abnormal_files = collect_abnormal_files(args.abnormal_root, recursive_in_subdirs=args.abnormal_recursive, pattern=args.pattern)

    if not normal_files:
        print(f"No normal files found in {args.normal_dir}")
        return 1
    if not abnormal_files:
        print(f"No abnormal files found in {args.abnormal_root}")
        return 1

    pairs = ((n, a) for n in normal_files for a in abnormal_files)
    if args.max_pairs:
        pairs = islice(pairs, args.max_pairs)

    total_pairs = len(normal_files) * len(abnormal_files)
    print(f"Found {len(normal_files)} normal and {len(abnormal_files)} abnormal files -> up to {total_pairs} pairs.")

    csvfile = open(args.log_csv, "a", newline="", encoding="utf-8")
    writer = csv.writer(csvfile)
    writer.writerow(["timestamp", "normal", "abnormal", "returncode", "stdout_trunc", "stderr_trunc"])

    executor = ThreadPoolExecutor(max_workers=args.workers)
    future_to_pair = {}

    try:
        for n, a in pairs:
            if args.dry_run:
                rel_subdir = a.parent.relative_to(args.abnormal_root)
                out_dir = Path(rel_subdir)
                out_name = f"{n.stem}-{a.stem}.out"
                print(f"python compare_traces.py --out {out_dir}/{out_name} {n} {a}")
                continue

            fut = executor.submit(run_pair, n, a, args.abnormal_root, args.timeout)
            future_to_pair[fut] = (n, a)

        completed = 0
        for fut in as_completed(future_to_pair):
            n, a, ret, out, err = fut.result()
            tstamp = datetime.datetime.now(datetime.UTC).isoformat() + "Z"
            writer.writerow([tstamp, str(n), str(a), ret, truncate(out), truncate(err)])
            csvfile.flush()
            completed += 1
            if completed % 50 == 0:
                print(f"Completed {completed} pairs...")
    finally:
        executor.shutdown(wait=True)
        csvfile.close()

    print("Done.")


if __name__ == "__main__":
    main()
