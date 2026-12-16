import os
import argparse
import subprocess
from pathlib import Path
import sys

# Name of the external script you want to call.
# This script must be in the same directory as this runner script, or in your system's PATH.
COMPARISON_SCRIPT = "compare_trace.py"

def compare_all_traces(normal_dir: Path, abnormal_dir: Path, output_dir: Path):
  """
  Compares every file in the normal directory against every file in the abnormal directory
  using the external COMPARISON_SCRIPT.
  """

  # Check if the external script exists before starting
  if not Path(COMPARISON_SCRIPT).is_file():
    # Check environment PATH as a fallback
    if not any(os.access(os.path.join(p, COMPARISON_SCRIPT), os.X_OK)
               for p in os.environ.get("PATH", "").split(os.pathsep)):
      print(f"Error: Comparison script '{COMPARISON_SCRIPT}' not found.")
      print("Please ensure it is in the current directory or accessible via system PATH.")
      sys.exit(1)

  # 1. Ensure the output directory exists
  try:
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Output directory confirmed: {output_dir}")
  except Exception as e:
    print(f"Error creating output directory: {e}")
    sys.exit(1)

  # 2. List all files in the normal and abnormal directories
  normal_files = sorted([f for f in normal_dir.iterdir() if f.is_file()])
  abnormal_files = sorted([f for f in abnormal_dir.iterdir() if f.is_file()])

  if not normal_files or not abnormal_files:
    print("Warning: One or both directories contain no files. No comparisons performed.")
    return

  print(f"\nFound {len(normal_files)} normal files and {len(abnormal_files)} abnormal files.")
  total_comparisons = len(normal_files) * len(abnormal_files)
  print(f"Starting {total_comparisons} total comparisons...")

  comparison_count = 0

  # 3. Iterate over all pairs
  for normal_file in normal_files:
    for abnormal_file in abnormal_files:
      # Generate a descriptive output filename using the base names of the files
      normal_name = normal_file.stem
      abnormal_name = abnormal_file.stem
      output_filename = f"{normal_name}_vs_{abnormal_name}.diff"

      # Construct the command:
      # python compare_traces.py --out <out_path> <normal_file> <abnormal_file>
      command = [
        "python",
        COMPARISON_SCRIPT,
        "--outdir",
        str(output_dir),
        "--out",
        str(output_filename),
        str(normal_file),
        str(abnormal_file)
      ]

      #print(f"\nRunning comparison ({comparison_count + 1}): {normal_file.name} vs {abnormal_file.name}")

      # 4. Execute the command
      try:
        subprocess.run(
          command,
          capture_output=True, # Captures stdout and stderr
          text=True,           # Decodes stdout/stderr as text
          check=True           # Raises CalledProcessError for non-zero exit codes
        )
        #print(f"SUCCESS: Diff written to {output_dir}/{output_filename}")
      except subprocess.CalledProcessError as e:
        # Handle errors returned by compare_traces.py
        print(f"ERROR: Comparison FAILED for pair. Return Code: {e.returncode}")
        # Print script's error output for debugging
        if e.stdout:
          print(f"Script Stdout:\n{e.stdout.strip()}")
        if e.stderr:
          print(f"Script Stderr:\n{e.stderr.strip()}")
      except Exception as e:
        # Handle unexpected system errors (e.g., 'python' command not found)
        print(f"An unexpected system error occurred: {e}")

      comparison_count += 1
      if comparison_count % 1000 == 0:
        print(f"Completed {comparison_count} of {total_comparisons}")

  print(f"\n--- Script Finished ---")
  print(f"Completed {comparison_count} total comparisons.")


if __name__ == "__main__":
  parser = argparse.ArgumentParser(
    description="Automates running 'compare_traces.py' for all file pairs between two directories.",
    formatter_class=argparse.RawTextHelpFormatter
  )
  parser.add_argument(
    '--normal_dir',
    type=Path,
    required=True,
    help="Path to the directory containing normal case files."
  )
  parser.add_argument(
    '--abnormal_dir',
    type=Path,
    required=True,
    help="Path to the directory containing abnormal case files."
  )
  parser.add_argument(
    '--output_dir',
    type=Path,
    required=True,
    help="Path to the directory where all comparison diff files will be stored."
  )

  args = parser.parse_args()

  # Final validation check on input paths
  if not args.normal_dir.is_dir():
    print(f"Error: Normal directory not found at {args.normal_dir}")
    sys.exit(1)
  if not args.abnormal_dir.is_dir():
    print(f"Error: Abnormal directory not found at {args.abnormal_dir}")
    sys.exit(1)

  compare_all_traces(args.normal_dir, args.abnormal_dir, args.output_dir)