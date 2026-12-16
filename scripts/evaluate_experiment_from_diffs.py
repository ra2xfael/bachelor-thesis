import os
import json
import re
import argparse
import sys
from collections import defaultdict
from pathlib import Path

# ================= CONFIGURATION =================

# MAPPING: Folder Name -> A LIST of Baseline Trace IDs you want to track.
OPERATIONS_MAP = {
  "1_load_start_page": {
    "095a1ea8a8c1bb79db23f20f164c56cf": "Load images from image-provider", # Load images from provider
    "5a8acaab2c3c2d13d2268eb6475f32cd": "Load products", # Load products
    "fbe06bef991a1a7a743e157b2e90e261": "Load cart", # Load cart
    "e6b826593e19030fdaa907319c8e1f76": "Load supported currencies" # load supported currencies
  },
  "2_change_currency_eur": {
    "1d873268bfaa04a2b08870856b6812f1": "Load products and currency conversions", # Load products and currency conversion
  },
  "3_load_product_page": {
    "ec6de731f9961da79d6f97c9dac915a2": "Load ads",# load ads
    "271a0398c763f117f8f4960d81cd4a7a": "Load product data", # load product data
    "67dadc2c934d3e2824f99881a6cc6e27": "Load product recommendations" # load product recommendations
  },
  "4_add_item_to_basket-go_to_checkout": {
    "b502c9003bdd16974a875dff3e47828e": "Calculate shipping", # calculate shipping
    "c412077a1f9b05e45942bed4a44aea91": "Load cart", # Load cart
    "a83c8bd1c2294fbbc3ad28be00102ccf": "Add product to cart" # Add item to cart
  },
  "5_complete_checkout": {
    "58139256b1a46248c787c19a47b4637b": "Submit checkout" # Submit checkout
  }
}

DEFAULT_ROOT_DIR = "~/BA-DATA"
# Threshold for duration alerts (in ms)
DURATION_ALERT_THRESHOLD_MS = 10.0
# =================================================

def parse_args():
  """
  Parses command line arguments.
  """
  parser = argparse.ArgumentParser(description="Analyze distributed trace diffs for thesis evaluation.")
  parser.add_argument(
    "root_dir",
    nargs="?",
    default=DEFAULT_ROOT_DIR,
    help="The root directory containing the experiment folders (e.g., 1_load_start_page). Defaults to internal constant if not provided."
  )
  return parser.parse_args()

def parse_filename(filename):
  """
  Parses filenames like: 100_<idA>_vs_<idB>.diff_diff.json
  Returns: (similarity_score, trace_a_id)
  """
  match = re.match(r"(\d+)_([a-f0-9]+)_vs_([a-f0-9]+)\.diff_diff\.json", filename)
  if match:
    return int(match.group(1)), match.group(2)
  return 0, None

def generate_concise_summary(json_path):
  """
  Reads the diff JSON and returns a formatted list of strings describing the issues.
  """
  try:
    with open(json_path, 'r') as f:
      data = json.load(f)
  except Exception as e:
    return [f"Error reading file: {e}"]

  findings = []

  # 1. Analyse Missing Spans
  missing_map = defaultdict(list)
  if "missing_in_b" in data:
    for span in data["missing_in_b"]:
      service = span.get("service", "unknown")
      name = span.get("name", "unknown")
      missing_map[service].append(name)

  for service, spans in missing_map.items():
    spans_str = ", ".join(spans)
    findings.append(f"- [Missing span] {service}: {spans_str}")

  # 2. Analyse Extra Spans
  extra_map = defaultdict(list)
  if "extra_in_b" in data:
    for span in data["extra_in_b"]:
      service = span.get("service", "unknown")
      name = span.get("name", "unknown")
      extra_map[service].append(name)

  for service, spans in extra_map.items():
    spans_str = ", ".join(spans)
    findings.append(f"- [Extra span] {service}: {spans_str}")

  # 3. Analyse Duration Alerts
  if "matches" in data:
    for match in data["matches"]:
      if match.get("delta", 0) > DURATION_ALERT_THRESHOLD_MS:
        service = match.get("service", "unknown")
        name = match.get("name", "unknown")
        delta = match.get("delta", 0)
        findings.append(f"- [Latency Diff] {service} {name} (+{delta:.0f}ms)")

  if not findings:
    findings.append("- No significant structural or latency differences found.")

  return findings

def main():
  args = parse_args()
  root_path = Path(args.root_dir)

  if not root_path.exists():
    print(f"Error: The directory '{root_path}' does not exist.")
    sys.exit(1)

  print(f"### Report for: {root_path.name}\n")

  sorted_folders = sorted(OPERATIONS_MAP.keys(), key=lambda x: x.split('_')[0])

  for folder_name in sorted_folders:
    baseline_dict = OPERATIONS_MAP[folder_name]
    folder_path = root_path / folder_name

    print(f"#### {folder_name.replace('_', ' ')}")

    if not folder_path.exists():
      print("- Folder not found\n")
      continue

    for trace_id, description in baseline_dict.items():
      best_file = None
      max_similarity = -1

      # Find best match for this specific trace_id
      for file_path in folder_path.glob("*.diff_diff.json"):
        sim_score, trace_a = parse_filename(file_path.name)

        if trace_a == trace_id:
          if sim_score > max_similarity:
            max_similarity = sim_score
            best_file = file_path

      print(f"**Operation: {description}** (ID: {trace_id})")

      if best_file:
        summary_lines = generate_concise_summary(best_file)
        for line in summary_lines:
          print(line)
      else:
        print(f"- [CRITICAL] Whole trace missing (No correlation found in experiment)")

      print("")

if __name__ == "__main__":
  main()