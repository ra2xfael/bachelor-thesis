#!/usr/bin/env python3
"""
apply_test_revert_sequential.py

Apply manifests one-by-one, run a test script after each apply, then revert that manifest
before proceeding to the next.

Behavior:
  For each manifest in the order provided:
    - kubectl apply -f <manifest> (optionally -n <namespace>, --dry-run)
    - wait --stabilize-seconds
    - run test script: python <test-script> <--test-args ...>
      * environment var CURRENT_MANIFEST is set to the manifest path
    - kubectl delete -f <manifest> (unless --revert-mode noop)

It always tries to revert the currently applied manifest even on errors or signals.

Usage example:
  python apply_test_revert_sequential.py \
    --manifests manifests/man1.yaml manifests/*.yaml \
    --test-script ./sample_test_script.py --test-args --wait 10 \
    --stabilize-seconds 5

Author: Assistant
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


def expand_manifest_patterns(patterns: List[str]) -> List[str]:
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


def kubectl_apply(manifest: str, namespace: str = None, dry_run: bool = False) -> Tuple[bool, str]:
  cmd = ["kubectl", "apply", "-f", manifest]
  if namespace:
    cmd += ["-n", namespace]
  if dry_run:
    cmd += ["--dry-run=client"]
  cp = run_cmd(cmd, capture_output=True)
  stdout = getattr(cp, "stdout", "") or ""
  stderr = getattr(cp, "stderr", "") or ""
  ok = isinstance(cp, subprocess.CompletedProcess) and cp.returncode == 0
  if ok:
    print(f"[APPLY OK] {manifest}\n{stdout.strip()}")
  else:
    print(f"[APPLY FAILED] {manifest}\n{stderr.strip() or stdout.strip()}", file=sys.stderr)
  return ok, stdout + stderr


def kubectl_delete(manifest: str, namespace: str = None, dry_run: bool = False) -> Tuple[bool, str]:
  cmd = ["kubectl", "delete", "-f", manifest]
  if namespace:
    cmd += ["-n", namespace]
  if dry_run:
    cmd += ["--dry-run=client"]
  cp = run_cmd(cmd, capture_output=True)
  stdout = getattr(cp, "stdout", "") or ""
  stderr = getattr(cp, "stderr", "") or ""
  ok = isinstance(cp, subprocess.CompletedProcess) and cp.returncode == 0
  if ok:
    print(f"[DELETE OK] {manifest}\n{stdout.strip()}")
  else:
    print(f"[DELETE FAILED] {manifest}\n{stderr.strip() or stdout.strip()}", file=sys.stderr)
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
    print(f"\n[!] Received signal {signum}. Will finish current step and attempt to revert the applied manifest.")
    self.kill_now = True


def parse_args():
  p = argparse.ArgumentParser(description="Apply manifests sequentially, run tests, revert each manifest.")
  p.add_argument("--manifests", "-m", nargs="+", required=True,
                 help="Manifest files or glob patterns (ordered).")
  p.add_argument("--test-script", "-t", required=True, help="Python test script to run after each apply.")
  p.add_argument("--test-args", nargs=argparse.REMAINDER, default=[], help="Args forwarded to test script.")
  p.add_argument("--namespace", "-n", default=None, help="Optional namespace override for kubectl.")
  p.add_argument("--stabilize-seconds", type=int, default=10, help="Wait after apply before running test.")
  p.add_argument("--test-timeout", type=int, default=300, help="Timeout for each test script run (seconds).")
  p.add_argument("--revert-mode", choices=["delete", "noop"], default="delete", help="Revert behavior per manifest.")
  p.add_argument("--dry-run", action="store_true", help="Don't actually call kubectl (applies/deletes are --dry-run).")
  p.add_argument("--stop-on-apply-failure", action="store_true", help="Stop processing if an apply fails.")
  p.add_argument("--stop-on-test-failure", action="store_true", help="Stop processing further manifests if a test fails (still revert current).")
  p.add_argument("--verbose", "-v", action="store_true")
  return p.parse_args()


def main():
  args = parse_args()
  manifests = expand_manifest_patterns(args.manifests)
  if not manifests:
    print("No manifest files found for patterns:", args.manifests, file=sys.stderr)
    sys.exit(2)

  print("Manifests to process (in order):")
  for m in manifests:
    print(" -", m)

  killer = GracefulKiller()
  overall_failures = []

  for manifest in manifests:
    if killer.kill_now:
      print("Termination requested before processing next manifest.")
      break

    applied_this = False
    try:
      # 1) Apply manifest
      ok, out = kubectl_apply(manifest, namespace=args.namespace, dry_run=args.dry_run)
      if not ok:
        overall_failures.append((manifest, "apply_failed", out))
        print(f"[WARN] apply failed for {manifest}")
        if args.stop_on_apply_failure:
          print("stop-on-apply-failure is set; stopping further processing.")
          break
        else:
          # continue to next manifest (no revert needed because not applied)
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
      env["CURRENT_MANIFEST"] = os.path.abspath(manifest)
      env["EXPERIMENT"] = manifest.replace("../", "").replace('/', '-').replace(".yml", "").strip()
      # optional: provide manifest basename and dir as convenience
      env["CURRENT_MANIFEST_BASENAME"] = os.path.basename(manifest)
      env["CURRENT_MANIFEST_DIR"] = os.path.dirname(os.path.abspath(manifest)) or "."
      exit_code, stdout, stderr = run_test_script(args.test_script, args.test_args, timeout=args.test_timeout, env=env)

      if exit_code != 0:
        overall_failures.append((manifest, "test_failed", exit_code))
        print(f"[TEST FAILED] manifest={manifest} exit_code={exit_code}", file=sys.stderr)
        if args.stop_on_test_failure:
          print("stop-on-test-failure set: will revert current manifest and stop further processing.")
          # will revert in finally then break loop below
          # set killer.kill_now to stop immediately after revert
          killer.kill_now = True

    except Exception as e:
      overall_failures.append((manifest, "exception", str(e)))
      print(f"[ERROR] Exception processing {manifest}: {e}", file=sys.stderr)

    finally:
      # 4) Revert the manifest if it was applied and revert-mode is delete
      if applied_this and args.revert_mode == "delete":
        print(f"Reverting manifest: {manifest}")
        ok, out = kubectl_delete(manifest, namespace=args.namespace, dry_run=args.dry_run)
        if not ok:
          overall_failures.append((manifest, "revert_failed", out))
          print(f"[REVERT FAILED] {manifest}", file=sys.stderr)
      else:
        if applied_this and args.revert_mode == "noop":
          print(f"Revert noop: leaving {manifest} applied (dry-run or noop).")
        elif not applied_this:
          print(f"Manifest {manifest} was not applied, skipping revert.")

    # if termination requested, break after revert
    if killer.kill_now:
      print("Stopping further processing due to termination or stop-on-test-failure.")
      break

  # Summary
  print("\n=== RUN SUMMARY ===")
  processed = len(manifests)
  failures = len(overall_failures)
  print(f"Total manifests (in order): {processed}")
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
