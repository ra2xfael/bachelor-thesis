#!/bin/bash

# Script to run trace comparisons in parallel, processing one abnormal directory per worker.
# This version uses the updated 'trace_comparator.py' which accepts --abnormal_dir.

# --- Configuration ---

# Set the path to the directory containing all your normal trace files.
NORMAL_DIR="$HOME/Studium/BA-DATA/normal"

# Set the path to the root directory containing all your abnormal trace directories.
# The script will find all subdirectories within this path.
ABNORMAL_ROOT_DIR="$HOME/Studium/BA-DATA/raw/2025-11-02"

# Set the path where all the resulting .diff files will be saved.
# IMPORTANT: The Python script will create subdirectories here (one per abnormal batch).
OUTPUT_DIR="$HOME/Studium/BA-DATA/diffs/2025-11-02"

# Set the number of parallel workers. (e.g., 4)
PARALLEL_WORKERS=8

# --- Execution ---

# Input validation
if [ ! -d "$NORMAL_DIR" ]; then
    echo "Error: Normal directory '$NORMAL_DIR' not found."
    exit 1
fi
if [ ! -d "$ABNORMAL_ROOT_DIR" ]; then
    echo "Error: Abnormal root directory '$ABNORMAL_ROOT_DIR' not found."
    exit 1
fi

echo "--- Starting Directory-Based Parallel Comparison Runner ---"
echo "Normal Source: $NORMAL_DIR"
echo "Abnormal Root: $ABNORMAL_ROOT_DIR"
echo "Output Target: $OUTPUT_DIR"
echo "Parallel Workers: $PARALLEL_WORKERS"

# 1. 'cd' into ABNORMAL_ROOT_DIR in a subshell (...) to get relative paths (e.g., "./batch1" or "./other/batch3").
# 2. Pipe the list of relative directories to 'xargs'.
# 3. For each relative path '{}', launch a new shell instance ('sh -c').
#    This allows us to run multiple commands (mkdir and python) for each job.
# 4. Inside the shell:
#    - We pass our BASH variables ($ABNORMAL_ROOT_DIR, etc.) as numbered
#      arguments ($1, $2, $3) to 'sh -c' to handle paths with spaces safely.
#    - REL_PATH="{}" gets the relative path (e.g., "./other/batch3") from xargs.
#    - We construct the full abnormal path and the full *desired* output path.
#    - 'mkdir -p' creates the mirrored directory structure in the output location.
#    - 'python' is then called with the *exact* sub-directory for its output.

(cd "$ABNORMAL_ROOT_DIR" && find . -mindepth 1 -type d) | xargs -P "$PARALLEL_WORKERS" -I {} \
    sh -c '
        # Get the relative path from xargs (e.g., "./other/batch3")
        REL_PATH="{}"

        # Assign arguments ($1, $2, $3) to named variables for clarity
        ABNORMAL_ROOT="$1"
        OUTPUT_ROOT="$2"
        NORMAL_SRC="$3"

        # Construct the full paths
        ABS_ABNORMAL_PATH="$ABNORMAL_ROOT/$REL_PATH"
        ABS_OUTPUT_PATH="$OUTPUT_ROOT/$REL_PATH"

        # 1. Ensure the matching output directory exists
        mkdir -p "$ABS_OUTPUT_PATH"

        # 2. Run the comparator on this specific directory
        python pairwise_comparator.py \
            --normal_dir "$NORMAL_SRC" \
            --abnormal_dir "$ABS_ABNORMAL_PATH" \
            --output_dir "$ABS_OUTPUT_PATH"
    ' sh "$ABNORMAL_ROOT_DIR" "$OUTPUT_DIR" "$NORMAL_DIR"

echo "--- Parallel Comparison Runner Finished ---"

