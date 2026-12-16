#!/usr/bin/env python3
"""
run-chaos-experiments.py

Apply chaos experiments one-by-one, run a test script after each apply, then revert that experiment
before proceeding to the next.

Behavior:
  For each experiment file in the order provided:
    - chaosctl apply -f <experiment_file> (optionally -n <namespace>, --dry-run)
    - wait --stabilize-seconds
    - run test script: python <test-script> <--test-args ...>
      * environment var CURRENT_EXPERIMENT is set to the experiment file path
    - chaosctl delete -f <experiment_file> (unless --revert-mode noop)

It always tries to revert the currently applied experiment even on errors or signals.

Usage example:
  python run-chaos-experiments.py \
    --experiments experiments/exp1.yaml experiments/*.yaml \
    --test-script ./sample_test_script.py --test-args --wait 10 \
    --stabilize-seconds 5

"""

import argparse
import glob
import os
import shlex
import signal
import subprocess
import sys
import time
from typing import List, Tuple

# ----------------- helpers -----------------


def run_cmd(cmd: List[str], capture_output=False, check=False, env=None, text=True) -> subprocess.CompletedProcess:
  if not capture_output:
    print(f"> {' '.join(shlex.quote(p) for p in cmd)}")
  try:
    return subprocess.run(cmd, capture_output=capture_output, check=check, env=env, text=text)
  except subprocess.CalledProcessError as e:
    return e


def expand_experiment_patterns(patterns: List[str]) -> List[str]:
  files = []
  for p in patterns:
    # prefer glob expansion; allow explicit files too
    matched = glob.glob(p)
    if not matched and os.path.exists(p):
      matched = [p]
    for m in matched:
      if os.path.isfile(m) and m not in files:
        files.append(m)
  return files


def chaosctl_apply(experiment: str, namespace: str = None, dry_run: bool = False) -> Tuple[bool, str]:
  cmd = ["chaosctl", "apply", "-f", experiment]
  if namespace:
    cmd += ["-n", namespace]
  if dry_run:
    cmd += ["--dry-run=client"]
  cp = run_cmd(cmd, capture_output=True)
  stdout = getattr(cp, "stdout", "") or ""
  stderr = getattr(cp, "stderr", "") or ""
  ok = isinstance(cp, subprocess.CompletedProcess) and cp.returncode == 0
  if ok:
    print(f"[APPLY OK] {experiment}\n{stdout.strip()}")
  else:
    print(f"[APPLY FAILED] {experiment}\n{stderr.strip() or stdout.strip()}", file=sys.stderr)
  return ok, stdout + stderr


def chaosctl_delete(experiment: str, namespace: str = None, dry_run: bool = False) -> Tuple[bool, str]:
  cmd = ["chaosctl", "delete", "-f", experiment]
  if namespace:
    cmd += ["-n", namespace]
  if dry_run:
    cmd += ["--dry-run=client"]
  cp = run_cmd(cmd, capture_output=True)
  stdout = getattr(cp, "stdout", "") or ""
  stderr = getattr(cp, "stderr", "") or ""
  ok = isinstance(cp, subprocess.CompletedProcess) and cp.returncode == 0
  if ok:
    print(f"[DELETE OK] {experiment}\n{stdout.strip()}")
  else:
    print(f"[DELETE FAILED] {experiment}\n{stderr.strip() or stdout.strip()}", file=sys.stderr)
  return ok, stdout + stderr


def run_test_script(script_path: str, script_args: List[str], timeout: int, env=None) -> Tuple[int, str, str]:
  cmd = [sys.executable, script_path] + script_args
  print(f"Running test script: {' '.join(shlex.quote(x) for x in cmd)} (timeout {timeout}s)")
  try:
    proc = subprocess.run(cmd, capture_output=False, text=True, timeout=timeout, env=env)
    if proc.stdout:
      print("--- test stdout ---")
      print(proc.stdout.strip())
    if proc.stderr:
      print("--- test stderr ---", file=sys.stderr)
      print(proc.stderr.strip(), file=sys.stderr)
    return proc.returncode, proc.stdout, proc.stderr
  except subprocess.TimeoutExpired as e:
    print(f"[TEST TIMEOUT after {timeout}s]", file=sys.stderr)
    return 124, e.stdout or "", str(e)


# ----------------- orchestration -----------------


class GracefulKiller:
  def __init__(self):
    self.kill_now = False
    signal.signal(signal.SIGINT, self._on_signal)
    signal.signal(signal.SIGTERM, self._on_signal)

  def _on_signal(self, signum, frame):
    print(f"\n[!] Received signal {signum}. Will finish current step and attempt to revert the applied experiment.")
    self.kill_now = True


def parse_args():
  p = argparse.ArgumentParser(description="Apply chaos experiments sequentially, run tests, revert each experiment.")
  p.add_argument("--experiments", "-e", nargs="+", required=True,
                 help="Experiment files or glob patterns (ordered).")
  p.add_argument("--test-script", "-t", required=True, help="Python test script to run after each apply.")
  p.add_argument("--test-args", nargs=argparse.REMAINDER, default=[], help="Args forwarded to test script.")
  p.add_argument("--namespace", "-n", default=None, help="Optional namespace override for chaosctl.")
  p.add_argument("--stabilize-seconds", type=int, default=10, help="Wait after apply before running test.")
  p.add_argument("--test-timeout", type=int, default=300, help="Timeout for each test script run (seconds).")
  p.add_argument("--revert-mode", choices=["delete", "noop"], default="delete", help="Revert behavior per experiment.")
  p.add_argument("--dry-run", action="store_true", help="Don't actually call chaosctl (applies/deletes are --dry-run).")
  p.add_argument("--stop-on-apply-failure", action="store_true", help="Stop processing if an apply fails.")
  p.add_argument("--stop-on-test-failure", action="store_true", help="Stop processing further experiments if a test fails (still revert current).")
  p.add_argument("--verbose", "-v", action="store_true")
  return p.parse_args()


def main():
  args = parse_args()
  experiments = expand_experiment_patterns(args.experiments)
  if not experiments:
    print("No experiment files found for patterns:", args.experiments, file=sys.stderr)
    sys.exit(2)

  print("Experiments to process (in order):")
  for e in experiments:
    print(" -", e)

  killer = GracefulKiller()
  overall_failures = []

  for experiment in experiments:
    if killer.kill_now:
      print("Termination requested before processing next experiment.")
      break

    applied_this = False
    try:
      # 1) Apply experiment
      ok, out = chaosctl_apply(experiment, namespace=args.namespace, dry_run=args.dry_run)
      if not ok:
        overall_failures.append((experiment, "apply_failed", out))
        print(f"[WARN] apply failed for {experiment}")
        if args.stop_on_apply_failure:
          print("stop-on-apply-failure is set; stopping further processing.")
          break
        else:
          # continue to next experiment (no revert needed because not applied)
          continue
      applied_this = True

      # 2) Stabilize
      if args.stabilize_seconds > 0:
        print(f"Waiting {args.stabilize_seconds}s for stabilization...")
        for i in range(args.stabilize_seconds):
          if killer.kill_now:
            print("Termination requested during stabilization.")
            break
          time.sleep(1)

      # 3) Run test script
      env = os.environ.copy()
      env["CURRENT_EXPERIMENT"] = os.path.abspath(experiment)
      env["EXPERIMENT"] = experiment.replace("../", "").replace('/', '-').replace(".yml", "").strip()
      # optional: provide experiment basename and dir as convenience
      env["CURRENT_EXPERIMENT_BASENAME"] = os.path.basename(experiment)
      env["CURRENT_EXPERIMENT_DIR"] = os.path.dirname(os.path.abspath(experiment)) or "."
      exit_code, stdout, stderr = run_test_script(args.test_script, args.test_args, timeout=args.test_timeout, env=env)

      if exit_code != 0:
        overall_failures.append((experiment, "test_failed", exit_code))
        print(f"[TEST FAILED] experiment={experiment} exit_code={exit_code}", file=sys.stderr)
        if args.stop_on_test_failure:
          print("stop-on-test-failure set: will revert current experiment and stop further processing.")
          # will revert in finally then break loop below
          # set killer.kill_now to stop immediately after revert
          killer.kill_now = True

    except Exception as e:
      overall_failures.append((experiment, "exception", str(e)))
      print(f"[ERROR] Exception processing {experiment}: {e}", file=sys.stderr)

    finally:
      # 4) Revert the experiment if it was applied and revert-mode is delete
      if applied_this and args.revert_mode == "delete":
        print(f"Reverting experiment: {experiment}")
        ok, out = chaosctl_delete(experiment, namespace=args.namespace, dry_run=args.dry_run)
        if not ok:
          overall_failures.append((experiment, "revert_failed", out))
          print(f"[REVERT FAILED] {experiment}", file=sys.stderr)
      else:
        if applied_this and args.revert_mode == "noop":
          print(f"Revert noop: leaving {experiment} applied (dry-run or noop).")
        elif not applied_this:
          print(f"Experiment {experiment} was not applied, skipping revert.")

    # if termination requested, break after revert
    if killer.kill_now:
      print("Stopping further processing due to termination or stop-on-test-failure.")
      break

  # Summary
  print("\n=== RUN SUMMARY ===")
  processed = len(experiments)
  failures = len(overall_failures)
  print(f"Total experiments (in order): {processed}")
  print(f"Failures recorded: {failures}")
  if failures:
    for f in overall_failures:
      print(" -", f)
    sys.exit(1)
  else:
    print("All steps completed with no recorded failures.")
    sys.exit(0)


if __name__ == "__main__":
  main()
