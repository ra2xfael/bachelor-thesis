from datetime import datetime
import time
import subprocess
import sys
import os

def main():
  if len(sys.argv) < 2:
    print("Usage: python run_experiment.py <output_folder>")
    sys.exit(1)

  output_folder = f"{os.getenv("RAW_TRACES")}/{datetime.today().strftime('%Y-%m-%d')}/{sys.argv[1]}"

  os.makedirs(output_folder, exist_ok=True)

  print("Timer started. Press Enter to stop...")
  start_time = time.time()

  input()  # Wait for Enter key
  end_time = time.time()

  time_diff = end_time - start_time

  print(f"Time difference: {time_diff:.3f} seconds")

  start_microseconds = int(start_time * 1e6)
  end_microseconds = int(end_time * 1e6)

  # Call the other script with the time difference and output folder
  try:
    subprocess.run(
      ["python", "retrieve_traces.py", output_folder, str(start_microseconds), str(end_microseconds)],
      check=True
    )
  except subprocess.CalledProcessError as e:
    print(f"Error running trace retriever: {e}")

if __name__ == "__main__":
  main()
