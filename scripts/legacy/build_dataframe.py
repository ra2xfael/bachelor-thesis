import os
from sys import exception
from datetime import date

import pandas as pd
import json

INPUT = "jaeger_traces"

OUTPUT = f"dataframes-op_name/{date.today().isoformat()}"
MAX_FILE_NAME_LENGTH = 200

def load_json(folder):
  jsons = []

  for filename in os.listdir(folder):
    if filename.endswith(".json"):
      file_path = os.path.join(folder, filename)
      try:
        with open(file_path, "r", encoding="utf-8") as file:
          data = json.load(file)
          jsons.append(data)
      except Exception as e:
        print(f"Failed to load {file_path}: {e}")
  return jsons

def replace_process_id_with_service_name(data):
  for span in data["data"][0]["spans"]:
    process_id = span["processID"]
    span["processID"] = data["data"][0]["processes"][process_id]["serviceName"]
  print(data)
  return data

# Returns map of dataframes consisting of the spans of each trace (key is traceid)
def json_files_to_span_dataframes(folder_path):
  dataframes = {}
  jsons = []

  for filename in os.listdir(folder_path):
    if filename.endswith('.json'):
      file_path = os.path.join(folder_path, filename)
      try:
        with open(file_path, 'r', encoding='utf-8') as f:
          data = json.load(f)
          data = replace_process_id_with_service_name(data)
          spans = data["data"][0]["spans"]
          jsons.append(spans)
          # If the JSON is a list of records (common format), convert directly
          print(data["data"][0]["spans"])
          df = pd.DataFrame(data["data"][0]["spans"])
          # Store DataFrame using filename without extension
          key = os.path.splitext(filename)[0]
          dataframes[key] = df
          print(f"Loaded '{filename}' into DataFrame.")
      except Exception as e:
        print(f"Failed to process {filename}: {e}")

  return dataframes, jsons

def json_files_to_process_dataframes(folder_path):
  dataframes = {}

  for filename in os.listdir(folder_path):
    if filename.endswith('.json'):
      file_path = os.path.join(folder_path, filename)
      try:
        with open(file_path, 'r', encoding='utf-8') as f:
          data = json.load(f)
          # If the JSON is a list of records (common format), convert directly
          print(data["data"][0]["processes"])
          df = pd.DataFrame(data["data"][0]["processes"])
          # Store DataFrame using filename without extension
          key = os.path.splitext(filename)[0]
          dataframes[key] = df.transpose()
          print(f"Loaded '{filename}' into DataFrame.")
      except Exception as e:
        print(f"Failed to process {filename}: {e}")

  return dataframes

def aggregate_same_type(jsons):
  trace_categories = {}

  for trace in jsons:
    trace = trace["data"][0]
    services = []
    for span in trace["spans"]:
      # process_name = trace["processes"][span["processID"]]["serviceName"]
      process_name = span["operationName"]
      services.append(process_name)
    service_string = ",".join(services)
    if len(trace) == 0:
      continue
    if not service_string in trace_categories.keys():
      trace_categories[service_string] = [trace]
    else:
      trace_categories[service_string].append(trace)

  # Sortieren funktioniert evtl. nicht zuverlässig?
  trace_categories = dict(sorted(trace_categories.items(), key=lambda item: len(item), reverse=True))
  print(trace_categories)

  return trace_categories

def build_dataframes(traces):
  records = []
  for trace in traces:
    trace_id = trace["traceID"]

    for span in trace["spans"]:
      record = {
        "traceID": trace_id,
        "spanID": span["spanID"],
        "operationName": span.get("operationName"),
        "startTime": span.get("startTime"),
        "duration": span.get("duration"),
        "processID": span.get("processID")
      }

      # Flatten tags
      for tag in span.get("tags", []):
        key = f"tag:{tag['key']}"
        record[key] = tag["value"]

      records.append(record)
  return pd.DataFrame(records)

def main():
  os.makedirs(OUTPUT, exist_ok=True)

  raw_jsons = load_json("jaeger_traces")
  categories = aggregate_same_type(raw_jsons)

  for category in categories:
    filename = "".join(x for x in category if x.isalnum())
    filename = f"{len(categories[category])}-{filename[:MAX_FILE_NAME_LENGTH] if len(filename) > MAX_FILE_NAME_LENGTH else filename}"
    df: pd.DataFrame = build_dataframes(categories[category])
    df.to_csv(f"{OUTPUT}/{filename}")

main()

