#!/usr/bin/env bash
# Extract the entire corpus. Re-run with the same run ID after an interruption.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

RUN_ID="whiskey-full-multi-v2"
WORKERS=4
MODEL="gpt-6-luna"
MAX_COST=""
PYTHON_BIN="${PYTHON:-python}"

usage() {
    cat <<'USAGE'
Usage: bash scripts/run_full_whiskey_extraction.sh [options]

Runs fresh Structured Outputs extraction on every eligible stored review,
then writes reports and rebuilds profiles if processing has finished.
Re-run with the same options to resume an interrupted run. Use one runner per
run ID at a time.

Options:
  --run-id ID            Run ID (default: whiskey-full-multi-v2)
  --workers N            Concurrent requests (default: 4)
  --model MODEL          Structured Outputs model (default: gpt-6-luna)
  --max-cost-usd AMOUNT  Optional estimated cost ceiling for the entire run
  --python COMMAND       Python executable (default: python, or $PYTHON)
  -h, --help             Show this help

Required for local runs: whiskey_key. MongoDB variables are needed only for the
first read-only bootstrap. No OPENAI_API_KEY is required.

The cost ceiling is checked between batches; up to N in-flight requests may
exceed it. Without --max-cost-usd, processing continues without a cost ceiling.
USAGE
}

while (($#)); do
    case "$1" in
        --run-id|--workers|--model|--max-cost-usd|--python)
            if (($# < 2)) || [[ "$2" == --* ]]; then
                printf 'Missing value for %s\n' "$1" >&2
                exit 2
            fi
            case "$1" in
                --run-id) RUN_ID="$2" ;;
                --workers) WORKERS="$2" ;;
                --model) MODEL="$2" ;;
                --max-cost-usd) MAX_COST="$2" ;;
                --python) PYTHON_BIN="$2" ;;
            esac
            shift 2
            ;;
        -h|--help) usage; exit 0 ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ ! "$RUN_ID" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]]; then
    printf 'Run ID must start with a letter or number and contain only letters, numbers, ., _, or -.\n' >&2
    exit 2
fi
if [[ ! "$WORKERS" =~ ^[1-9][0-9]*$ ]]; then
    printf 'Workers must be a positive integer.\n' >&2
    exit 2
fi
if [[ -n "$MAX_COST" && ! "$MAX_COST" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
    printf 'Maximum cost must be a nonnegative dollar amount, such as 50 or 12.50.\n' >&2
    exit 2
fi
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    printf 'Python executable not found: %s\n' "$PYTHON_BIN" >&2
    exit 2
fi
for var in whiskey_key; do
    if [[ -z "${!var:-}" ]]; then
        printf 'Missing required environment variable: %s\n' "$var" >&2
        exit 2
    fi
done

mkdir -p data/logs
LOG_FILE="$ROOT_DIR/data/logs/$RUN_ID.log"
REPORT_DIR="$ROOT_DIR/data/local_store/reports"
REPORT_FILE="$REPORT_DIR/$RUN_ID.json"
run_args=(run --all --run-id "$RUN_ID" --model "$MODEL" --workers "$WORKERS" --force-extract)
if [[ -n "$MAX_COST" ]]; then
    run_args+=(--max-cost-usd "$MAX_COST")
fi

printf 'Full corpus run: %s\nModel: %s | Workers: %s\nLog: %s\n' "$RUN_ID" "$MODEL" "$WORKERS" "$LOG_FILE"
if [[ -n "$MAX_COST" ]]; then
    printf 'Estimated run cost ceiling: $%s (checked between batches).\n' "$MAX_COST"
else
    printf 'No cost ceiling is set. Estimated cost is printed as reviews and batches finish.\n'
fi
printf 'To resume after interruption, run this command again with the same run ID and model.\n\n'

"$PYTHON_BIN" -u scripts/run_whiskey_pipeline.py "${run_args[@]}" 2>&1 | tee -a "$LOG_FILE"

printf '\nWriting reports...\n'
"$PYTHON_BIN" scripts/run_whiskey_pipeline.py report --run-id "$RUN_ID" --output "$REPORT_DIR" >> "$LOG_FILE" 2>&1

# The Python runner records failed items instead of exiting nonzero, and may
# stop at a cost ceiling. Inspect persisted status before building profiles.
if ! "$PYTHON_BIN" - "$REPORT_FILE" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as report_file:
    report = json.load(report_file)
statuses = report["post_status"]
print(f"Post status: {statuses}")
print(f"Estimated cost incurred by this run: ${report['incurred_by_this_run_usd']:.4f}")
unfinished = {key: count for key, count in statuses.items() if key not in ("complete", "no_reviews") and count}
if unfinished:
    print(f"Run needs attention before profiles are rebuilt: {unfinished}", file=sys.stderr)
    sys.exit(1)
PY
then
    printf 'See %s. Re-run the script to continue pending posts.\n' "$REPORT_FILE" >&2
    printf 'For failed posts, first run: %s scripts/run_whiskey_pipeline.py retry-errors --run-id %s\n' "$PYTHON_BIN" "$RUN_ID" >&2
    exit 1
fi

printf '\nRebuilding profiles from saved evidence (no model calls)...\n'
"$PYTHON_BIN" scripts/run_whiskey_pipeline.py profiles --run-id "$RUN_ID" 2>&1 | tee -a "$LOG_FILE"
printf '\nReports: %s/%s.{json,md}\nLog: %s\n' "$REPORT_DIR" "$RUN_ID" "$LOG_FILE"
printf 'Export pending identity and attribution cases with:\n'
printf '  %s scripts/run_whiskey_pipeline.py review-queue export data/unit-queue.json --units --run-id %s\n' "$PYTHON_BIN" "$RUN_ID"
