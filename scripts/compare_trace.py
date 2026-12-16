#!/usr/bin/env python3
"""
trace_compare_v2.py

Enhanced Trace Comparison with Correlation Metrics and Fuzzy Matching.
"""
from __future__ import annotations
import json
import argparse
from typing import Dict, Any, List, Tuple, Optional
from pathlib import Path
from collections import defaultdict

# -------------------------
# Loading & normalization
# -------------------------
def load_spans(path: str) -> List[Dict[str, Any]]:
  """Auto-detect opentelemetry/OTLP JSON vs Jaeger-style JSON."""
  with open(path, "r", encoding="utf-8") as f:
    jd = json.load(f)

  # Jaeger Query API format
  if isinstance(jd, dict) and "data" in jd and isinstance(jd["data"], list):
    spans = []
    for trace_block in jd["data"]:
      processes = trace_block.get("processes", {})
      for raw in trace_block.get("spans", []):
        spans.append(normalize_jaeger_span(raw, processes))
    return spans

  # OTLP-style
  if isinstance(jd, dict) and "resourceSpans" in jd:
    spans = []
    for rs in jd["resourceSpans"]:
      service_name = None
      for a in rs.get("resource", {}).get("attributes", []):
        if a.get("key") == "service.name":
          v = a.get("value", {})
          service_name = v.get("stringValue") or v.get("string_value") or service_name
      for scope in rs.get("scopeSpans", rs.get("instrumentationLibrarySpans", [])):
        for s in scope.get("spans", []):
          spans.append(normalize_span(s, service_name))
    return spans

  if isinstance(jd, dict) and "spans" in jd:
    return [normalize_span(s, None) for s in jd["spans"]]
  if isinstance(jd, list):
    return [normalize_span(s, None) for s in jd]

  raise ValueError("Unrecognized trace JSON format.")

def normalize_jaeger_span(raw: Dict[str, Any], processes: Dict[str, Any]) -> Dict[str, Any]:
  spanId = raw.get("spanID") or raw.get("spanId") or raw.get("id")
  name = raw.get("operationName") or raw.get("name") or "<unknown>"
  parent = None
  for ref in raw.get("references", []) or []:
    if (ref.get("refType") or "").upper() == "CHILD_OF":
      parent = ref.get("spanID") or ref.get("spanId") or ref.get("span_id")
      break

  process_id = raw.get("processID")
  serviceName = "<unknown>"
  if process_id and isinstance(processes, dict):
    p = processes.get(process_id, {})
    serviceName = p.get("serviceName") or p.get("service_name") or serviceName

  attrs = {}
  for t in raw.get("tags", []) or []:
    k = t.get("key")
    v = t.get("value")
    if k is not None: attrs[k] = v

  duration_ms = -1.0
  if raw.get("duration") is not None:
    try:
      duration_ms = float(raw.get("duration")) / 1000.0
    except: pass

  return {
    "spanId": spanId, "parentSpanId": parent, "name": name,
    "serviceName": serviceName, "attributes": attrs, "duration_ms": duration_ms
  }

def normalize_span(raw: Dict[str, Any], default_service: Optional[str]) -> Dict[str, Any]:
  spanId = raw.get("spanId") or raw.get("id") or raw.get("span_id")
  parent = raw.get("parentSpanId") or raw.get("parent") or raw.get("parent_span_id")
  name = raw.get("name") or raw.get("operationName") or raw.get("span_name") or "<unknown>"

  attrs = {}
  raw_attrs = raw.get("attributes") or raw.get("tags") or []
  if isinstance(raw_attrs, dict):
    attrs = dict(raw_attrs)
  else:
    for a in raw_attrs:
      k = a.get("key")
      v = a.get("value", {})
      val = v.get("stringValue") or v.get("intValue") or v.get("boolValue") or v
      if k: attrs[k] = val

  serviceName = default_service or raw.get("serviceName") or "<unknown>"

  duration_ms = -1.0
  if raw.get("duration") is not None:
    try: duration_ms = float(raw["duration"])
    except: pass
  elif "endTimeUnixNano" in raw and "startTimeUnixNano" in raw:
    try: duration_ms = (int(raw["endTimeUnixNano"]) - int(raw["startTimeUnixNano"])) / 1_000_000.0
    except: pass

  return {
    "spanId": spanId, "parentSpanId": parent, "name": name,
    "serviceName": serviceName, "attributes": attrs, "duration_ms": duration_ms
  }

# -------------------------
# Tree building & signatures
# -------------------------
def build_span_tree(spans: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
  by_id = {s["spanId"]: dict(s, children=[]) for s in spans if s.get("spanId")}
  roots = []
  for sid, s in list(by_id.items()):
    pid = s.get("parentSpanId")
    if pid and pid in by_id:
      by_id[pid]["children"].append(s)
    else:
      roots.append(s)
  return by_id, roots

def compute_path(span_id: str, by_id: Dict[str, Dict[str, Any]]) -> List[str]:
  parents = {}
  for sid, s in by_id.items():
    for c in s.get("children", []):
      parents[c["spanId"]] = sid
  path = []
  cur_id = span_id
  while cur_id and cur_id in by_id:
    s = by_id[cur_id]
    path.append(f'{s["serviceName"]}:{s["name"]}')
    cur_id = parents.get(cur_id)
  path.reverse()
  return path

def signature_for_span(span: Dict[str, Any], path: List[str]) -> str:
  # Strict signature: Service + Name + Last 8 steps of path
  N = 8
  path_sig = "/".join(path[-N:]) if path else f'{span["serviceName"]}:{span["name"]}'
  return f'{span["serviceName"]}|{span["name"]}|{path_sig}'

def index_spans(spans: List[Dict[str, Any]]) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Dict[str, Any]]]:
  by_id, _ = build_span_tree(spans)
  sig_index = defaultdict(list)
  for sid, s in by_id.items():
    path = compute_path(sid, by_id)
    sig = signature_for_span(s, path)
    s["_signature"] = sig # Store for easy access
    sig_index[sig].append(s)
  return sig_index, by_id

# -------------------------
# Comparison logic
# -------------------------
def compare_traces(path_a: str, path_b: str, duration_threshold_ms: float = 10.0) -> Dict[str, Any]:
  spans_a = load_spans(path_a)
  spans_b = load_spans(path_b)

  # Build Indices
  sig_index_a, by_id_a = index_spans(spans_a)
  sig_index_b, by_id_b = index_spans(spans_b)

  results = {
    "matches": [],
    "missing_in_b": [],
    "extra_in_b": [],
    "summary": {}
  }

  matched_a_ids = set()
  matched_b_ids = set()

  # --- PASS 1: Exact Signature Matching ---
  for sig, list_a in sig_index_a.items():
    list_b = sig_index_b.get(sig, [])
    # Match min count (order preserving)
    n = min(len(list_a), len(list_b))
    for i in range(n):
      sa, sb = list_a[i], list_b[i]
      record_match(sa, sb, "exact", results, duration_threshold_ms)
      matched_a_ids.add(sa["spanId"])
      matched_b_ids.add(sb["spanId"])

  # --- PASS 2: Soft/Fuzzy Matching (Same Service & Name, different path) ---
  # Group remaining spans by simple "Service|Name" key
  def get_simple_key(s): return f"{s['serviceName']}|{s['name']}"

  unmatched_a = [s for sid, s in by_id_a.items() if sid not in matched_a_ids]
  unmatched_b = [s for sid, s in by_id_b.items() if sid not in matched_b_ids]

  fuzzy_map_b = defaultdict(list)
  for s in unmatched_b:
    fuzzy_map_b[get_simple_key(s)].append(s)

  for sa in unmatched_a:
    key = get_simple_key(sa)
    candidates = fuzzy_map_b.get(key, [])
    if candidates:
      # Take the first one (Greedy match)
      sb = candidates.pop(0)
      record_match(sa, sb, "fuzzy", results, duration_threshold_ms)
      matched_a_ids.add(sa["spanId"])
      matched_b_ids.add(sb["spanId"])
    else:
      # Truly missing
      results["missing_in_b"].append({
        "spanId": sa["spanId"],
        "service": sa["serviceName"],
        "name": sa["name"]
      })

  # Collect leftovers in B
  for sid, s in by_id_b.items():
    if sid not in matched_b_ids:
      results["extra_in_b"].append({
        "spanId": s["spanId"],
        "service": s["serviceName"],
        "name": s["name"]
      })

  # --- Metrics Calculation ---
  total_spans = len(by_id_a) + len(by_id_b)
  total_matches = len(results["matches"])
  # Dice Coefficient: 2*intersection / (len_a + len_b)
  similarity_score = (2.0 * total_matches / total_spans * 100.0) if total_spans > 0 else 0.0

  results["summary"] = {
    "spans_in_a": len(by_id_a),
    "spans_in_b": len(by_id_b),
    "total_matches": total_matches,
    "exact_matches": sum(1 for m in results["matches"] if m["match_type"] == "exact"),
    "fuzzy_matches": sum(1 for m in results["matches"] if m["match_type"] == "fuzzy"),
    "missing_in_b": len(results["missing_in_b"]),
    "extra_in_b": len(results["extra_in_b"]),
    "similarity_score_percent": round(similarity_score, 2),
    "duration_threshold_ms": duration_threshold_ms
  }
  return results

def record_match(sa, sb, mtype, results, threshold):
  da = sa.get("duration_ms", -1.0)
  db = sb.get("duration_ms", -1.0)
  dur_delta = db - da if (da >= 0 and db >= 0) else None
  dur_flag = abs(dur_delta) > threshold if dur_delta is not None else False

  results["matches"].append({
    "match_type": mtype,
    "signature": sa.get("_signature"),
    "spanA": sa["spanId"],
    "spanB": sb["spanId"],
    "service": sa["serviceName"],
    "name": sa["name"],
    "durationA": da,
    "durationB": db,
    "delta": dur_delta,
    "flagged": dur_flag
  })

# -------------------------
# Output helpers
# -------------------------
def render_human_report(result: Dict[str, Any], max_examples: int = 50) -> str:
  s = result.get("summary", {})
  lines = [
    "TRACE CORRELATION REPORT",
    "========================",
    f"Trace Similarity Score: {s.get('similarity_score_percent')}%",
    "========================",
    f"Spans A: {s.get('spans_in_a')} | Spans B: {s.get('spans_in_b')}",
    f"Total Matches: {s.get('total_matches')} "
    f"(Exact: {s.get('exact_matches')}, Soft/Fuzzy: {s.get('fuzzy_matches')})",
    f"Missing in B: {s.get('missing_in_b')} | Extra in B: {s.get('extra_in_b')}",
    "-" * 40
  ]

  matches = result.get("matches", [])

  # 1. Soft Matches Section (Important to see what moved)
  fuzzy = [m for m in matches if m["match_type"] == "fuzzy"]
  if fuzzy:
    lines.append(f"\n[!] SOFT MATCHES ({len(fuzzy)})")
    lines.append("(Spans found but with different structure/parents)")
    for m in fuzzy[:max_examples]:
      lines.append(f"  - {m['service']} {m['name']} (Delta: {m['delta']:.2f}ms)")

  # 2. Performance Regressions
  slow = [m for m in matches if m.get("flagged")]
  if slow:
    lines.append(f"\n[!] DURATION ALERTS (>{s.get('duration_threshold_ms')}ms change)")
    for m in slow[:max_examples]:
      mark = "(Soft)" if m["match_type"] == "fuzzy" else ""
      lines.append(f"  - {m['service']} {m['name']} {mark}")
      lines.append(f"    A: {m['durationA']}ms -> B: {m['durationB']}ms (Diff: {m['delta']:.2f}ms)")

  # 3. Missing Spans
  if result.get("missing_in_b"):
    lines.append("\n[-] MISSING IN TRACE B")
    for e in result["missing_in_b"][:max_examples]:
      lines.append(f"  - {e.get('service')} {e.get('name')}")

  return "\n".join(lines)

def write_outputs(result: Dict[str, Any], outdir: str, out_prefix: str) -> Tuple[str, str]:
  """
  Writes JSON and Text report.
  Adds the similarity score to the filename for easy file-system searching.
  Example: mytrace_score_95_diff.json
  """
  outdir_path = Path(outdir)
  outdir_path.mkdir(parents=True, exist_ok=True)

  # Extract score for filename (integer for cleaner filenames)
  score = int(result.get("summary", {}).get("similarity_score_percent", 0))

  # Construct filenames with score
  base_name = f"{score}_{out_prefix}"
  json_path = outdir_path / f"{base_name}_diff.json"
  report_path = outdir_path / f"{base_name}_report.txt"

  with open(json_path, "w", encoding="utf-8") as f:
    json.dump(result, f, indent=2)

  with open(report_path, "w", encoding="utf-8") as f:
    f.write(render_human_report(result))

  return str(json_path), str(report_path)

def main():
  p = argparse.ArgumentParser(description="Compare two traces and calculate correlation score.")
  p.add_argument("trace_a", help="Path to baseline trace JSON (A)")
  p.add_argument("trace_b", help="Path to comparison trace JSON (B)")
  p.add_argument("--threshold", type=float, default=10.0, help="Duration change threshold in ms")
  p.add_argument("--out", default="trace_compare", help="Output prefix")
  p.add_argument("--outdir", default="./outputs", help="Output directory")
  args = p.parse_args()

  res = compare_traces(args.trace_a, args.trace_b, args.threshold)

  # Pass the result to write_outputs, which now handles the filename logic
  json_path, report_path = write_outputs(res, args.outdir, args.out)

  score = res['summary']['similarity_score_percent']
  print(f"Similarity Score: {score}%")
  print(f"Machine-readable JSON: {json_path}")
  print(f"Human-readable Report: {report_path}")

if __name__ == "__main__":
  main()
