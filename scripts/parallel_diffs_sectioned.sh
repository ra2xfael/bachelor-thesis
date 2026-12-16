#!/bin/bash

# --- Configuration ---

# 1. Baseline Root: Must contain subfolders like "1_load_start_page", "2_change_currency_eur"
NORMAL_DIR="$HOME/BA-DATA/baseline"

# 2. Abnormal Root: Contains the Experiment folders (e.g., "experiments-kubernetes...")
ABNORMAL_ROOT_DIR="$HOME/BA-DATA/raw_controlled/2025-12-22"

# 3. Output: Where to save the diffs
OUTPUT_DIR="$HOME/BA-DATA/diffs_controlled/2025-12-22"

# 4. Workers
PARALLEL_WORKERS=8

# --- Execution ---

if [ ! -d "$NORMAL_DIR" ]; then echo "Error: Normal dir '$NORMAL_DIR' not found."; exit 1; fi
if [ ! -d "$ABNORMAL_ROOT_DIR" ]; then echo "Error: Abnormal root '$ABNORMAL_ROOT_DIR' not found."; exit 1; fi

echo "--- Starting Section-Matching Comparison ---"

# We look for directories at depth 2 relative to the root.
# Depth 1 = Experiment Folder (e.g., "experiments-kubernetes...")
# Depth 2 = Section Folder (e.g., "experiments-kubernetes.../1_load_start_page")
(cd "$ABNORMAL_ROOT_DIR" && find . -mindepth 2 -maxdepth 2 -type d) | xargs -P "$PARALLEL_WORKERS" -I {} \
    sh -c '
        # REL_PATH is usually "./experiment_name/section_name"
        REL_PATH="{}"

        ABNORMAL_ROOT="$1"
        OUTPUT_ROOT="$2"
        NORMAL_ROOT="$3"

        # 1. Extract the Section Name (the last part of the path)
        # e.g., "1_load_start_page"
        SECTION_NAME=$(basename "$REL_PATH")

        # 2. Define the specific matching Baseline directory
        # We expect "$NORMAL_ROOT/1_load_start_page" to exist.
        SPECIFIC_NORMAL_DIR="$NORMAL_ROOT/$SECTION_NAME"

        # 3. Define absolute paths
        ABS_ABNORMAL_PATH="$ABNORMAL_ROOT/$REL_PATH"
        ABS_OUTPUT_PATH="$OUTPUT_ROOT/$REL_PATH"

        # 4. Check if we have a baseline for this section
        if [ -d "$SPECIFIC_NORMAL_DIR" ]; then

            # Create output folder
            mkdir -p "$ABS_OUTPUT_PATH"

            # Execute comparison
            # matches: normal/1_load_start_page <-> experiment/1_load_start_page
            python pairwise_comparator.py \
                --normal_dir "$SPECIFIC_NORMAL_DIR" \
                --abnormal_dir "$ABS_ABNORMAL_PATH" \
                --output_dir "$ABS_OUTPUT_PATH"
        else
            # Optional: Warning if the section exists in experiment but NOT in baseline
            # echo "Warning: No baseline found for section: $SECTION_NAME. Skipping."
            :
        fi
    ' sh "$ABNORMAL_ROOT_DIR" "$OUTPUT_DIR" "$NORMAL_DIR"

echo "--- Finished ---"