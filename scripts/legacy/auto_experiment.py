from datetime import datetime
import time
import subprocess
import sys
import os

def main():
  name = ""
  if len(sys.argv) < 2:
    if not os.getenv("EXPERIMENT"):
      print("Usage: python run_experiment.py <output_folder>")
      sys.exit(1)
    else:
      name = os.getenv("EXPERIMENT")
  else:
    name = sys.argv[1]

  output_folder = f"data/raw_traces/{datetime.today().strftime('%Y-%m-%d')}/{name}-{datetime.today().strftime('%H:%M')}"

  os.makedirs(output_folder, exist_ok=True)

  print("Timer started. Press Enter to stop...")
  start_time = time.time()

  time.sleep(1)
  try:
    subprocess.run(
      ["python", "make_request.py"],
      check=True
    )
  except subprocess.CalledProcessError as e:
    print(f"Error running request: {e}")
  time.sleep(1)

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
