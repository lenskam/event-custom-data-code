#!/usr/bin/env bash
# run_daily.sh - Daily incremental event export with dynamic dates
# Runs the event-custom-data-code mediator with yesterday's updatedAfter and today's updatedBefore
#
# Usage:
#   ./run_daily.sh                    # Run once with yesterday->today
#   ./run_daily.sh --days-back 7      # Run with 7 days back -> today
#   ./run_daily.sh --date 20261110    # Run for specific date (updatedAfter=date, updatedBefore=date+1)
#   ./run_daily.sh --cron             # Silent mode for cron (no verbose output)
#
# Cron setup (runs daily at 2:00 AM):
#   0 2 * * * /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron >> /var/log/event-custom-data-code.log 2>&1

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MEDIATOR_DIR="$SCRIPT_DIR"
COMPOSE_FILE="$MEDIATOR_DIR/docker-compose.yml"
ENV_FILE="$MEDIATOR_DIR/.env"

# Default values
DAYS_BACK=1
SPECIFIC_DATE=""
CRON_MODE=false
VERBOSE=true
PROGRAM_STAGES=()

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# Spinner characters
SPINNER_CHARS=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')

log_info() {
    if [[ "$VERBOSE" == true ]]; then
        echo -e "${BLUE}[INFO]${NC} $1"
    fi
}

log_success() {
    if [[ "$VERBOSE" == true ]]; then
        echo -e "${GREEN}[SUCCESS]${NC} $1"
    fi
}

log_warning() {
    if [[ "$VERBOSE" == true ]]; then
        echo -e "${YELLOW}[WARNING]${NC} $1"
    fi
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1" >&2
}

log_stage() {
    if [[ "$VERBOSE" == true ]]; then
        echo -e "${CYAN}[STAGE]${NC} $1"
    fi
}

# Spinner function for visual feedback during long operations
show_spinner() {
    local pid=$1
    local message=$2
    local i=0
    if [[ "$VERBOSE" == true ]]; then
        while kill -0 $pid 2>/dev/null; do
            printf "\r${CYAN}[%s]${NC} %s" "${SPINNER_CHARS[i]}" "$message"
            i=$(( (i + 1) % ${#SPINNER_CHARS[@]} ))
            sleep 0.1
        done
        printf "\r\033[K"  # Clear line
    else
        wait $pid || true
    fi
}

# Read a KEY=VALUE entry from an env file without executing it as shell code.
read_env_value() {
    local key="$1"
    local file="$2"
    local line name value

    while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%$'\r'}"
        line="${line#"${line%%[![:space:]]*}"}"
        [[ -z "$line" || "$line" == \#* || "$line" != *=* ]] && continue

        name="${line%%=*}"
        name="${name%"${name##*[![:space:]]}"}"
        [[ "$name" != "$key" ]] && continue

        value="${line#*=}"
        if [[ ${#value} -ge 2 && "$value" == \"*\" ]]; then
            value="${value:1:${#value}-2}"
        elif [[ ${#value} -ge 2 && "$value" == \'*\' ]]; then
            value="${value:1:${#value}-2}"
        fi
        printf '%s' "$value"
        return 0
    done < "$file"
    return 0
}

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --days-back)
            DAYS_BACK="$2"
            shift 2
            ;;
        --date)
            SPECIFIC_DATE="$2"
            shift 2
            ;;
        --program-stage)
            # Validate programStage ID
            if [[ ! "$2" =~ ^[a-zA-Z0-9_-]+$ ]]; then
                log_error "Invalid programStage ID: '$2' (only alphanumeric, underscore, hyphen allowed)"
                exit 1
            fi
            PROGRAM_STAGES+=("$2")
            shift 2
            ;;
        --cron)
            CRON_MODE=true
            VERBOSE=false
            shift
            ;;
        --help|-h)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --days-back N      Number of days back for updatedAfter (default: 1 = yesterday)"
            echo "  --date YYYYMMDD    Specific date for updatedAfter (updatedBefore = date+1)"
            echo "  --program-stage ID ProgramStage ID (can be specified multiple times)"
            echo "  --cron             Silent mode for cron jobs"
            echo "  --help             Show this help"
            echo ""
            echo "Examples:"
            echo "  $0                                              # Yesterday to today, programStages from .env"
            echo "  $0 --days-back 7                               # Last 7 days to today"
            echo "  $0 --date 20261110                             # Single day: 20261110 to 20261111"
            echo "  $0 --program-stage k0wtavEb314 --program-stage abc123  # Multiple programStages"
            echo "  $0 --cron --program-stage id1 --program-stage id2      # For cron with multiple stages"
            exit 0
            ;;
        *)
            log_error "Unknown option: $1"
            echo "Use --help for usage"
            exit 1
            ;;
    esac
done

# Validate DAYS_BACK is a number
if ! [[ "$DAYS_BACK" =~ ^[0-9]+$ ]]; then
    log_error "--days-back must be a positive integer"
    exit 1
fi

# Calculate dates
if [[ -n "$SPECIFIC_DATE" ]]; then
    # Validate date format
    if ! [[ "$SPECIFIC_DATE" =~ ^[0-9]{8}$ ]]; then
        log_error "--date must be in YYYYMMDD format"
        exit 1
    fi
    UPDATED_AFTER="$SPECIFIC_DATE"
    # Calculate next day
    if date -d "$SPECIFIC_DATE +1 day" +%Y%m%d >/dev/null 2>&1; then
        UPDATED_BEFORE=$(date -d "$SPECIFIC_DATE +1 day" +%Y%m%d)
    else
        log_error "Invalid date or date calculation failed"
        exit 1
    fi
    log_info "Single day export: $UPDATED_AFTER to $UPDATED_BEFORE"
else
    # Relative dates
    if date -d "-$DAYS_BACK days" +%Y%m%d >/dev/null 2>&1; then
        UPDATED_AFTER=$(date -d "-$DAYS_BACK days" +%Y%m%d)
    else
        log_error "Date calculation failed for $DAYS_BACK days back"
        exit 1
    fi
    UPDATED_BEFORE=$(date +%Y%m%d)
    log_info "Incremental export: last $DAYS_BACK day(s) ($UPDATED_AFTER to $UPDATED_BEFORE)"
fi

# Check required files
if [[ ! -f "$ENV_FILE" ]]; then
    log_error "Environment file not found: $ENV_FILE"
    log_error "Copy .env.example to .env and configure"
    exit 1
fi

if [[ ! -f "$COMPOSE_FILE" ]]; then
    log_error "Docker compose file not found: $COMPOSE_FILE"
    exit 1
fi

# Load base query from .env (without date params) without executing .env as shell code.
cd "$MEDIATOR_DIR"
EVENTS_QUERY_PARAMS="$(read_env_value EVENTS_QUERY_PARAMS "$ENV_FILE" || true)"

# Extract base query params (remove existing updatedAfter/updatedBefore if present)
BASE_QUERY="${EVENTS_QUERY_PARAMS:-}"
if [[ -z "$BASE_QUERY" ]]; then
    log_error "EVENTS_QUERY_PARAMS not set in .env"
    exit 1
fi

# Remove existing date params
BASE_QUERY=$(echo "$BASE_QUERY" | sed -E 's/&?updatedAfter=[0-9]+//g' | sed -E 's/&?updatedBefore=[0-9]+//g' | sed -E 's/^&//' | sed -E 's/&$//')

# Handle programStage params:
# 1. If provided via --program-stage CLI args, use those
# 2. Otherwise, read PROGRAM_STAGES from .env (comma-separated)
# 3. Otherwise, fall back to programStage in BASE_QUERY
if [[ ${#PROGRAM_STAGES[@]} -eq 0 ]]; then
    # Read from .env
    ENV_PROGRAM_STAGES="$(read_env_value PROGRAM_STAGES "$ENV_FILE" || true)"
    if [[ -n "$ENV_PROGRAM_STAGES" ]]; then
        IFS=',' read -ra PROGRAM_STAGES <<< "$ENV_PROGRAM_STAGES"
        # Trim whitespace
        for i in "${!PROGRAM_STAGES[@]}"; do
            PROGRAM_STAGES[i]="${PROGRAM_STAGES[i]##*( )}"
            PROGRAM_STAGES[i]="${PROGRAM_STAGES[i]%%*( )}"
        done
        log_info "Using program stages from .env: ${PROGRAM_STAGES[*]}"
    fi
fi

# If still no program stages, try to extract from BASE_QUERY (backward compat)
if [[ ${#PROGRAM_STAGES[@]} -eq 0 ]]; then
    if echo "$BASE_QUERY" | grep -q 'programStage='; then
        # Extract first programStage from query
        STAGE=$(echo "$BASE_QUERY" | sed -n 's/.*[&?]programStage=\([^&]*\).*/\1/p' | head -1)
        if [[ -n "$STAGE" ]]; then
            PROGRAM_STAGES=("$STAGE")
            log_info "Using programStage from EVENTS_QUERY_PARAMS: $STAGE"
        fi
    fi
fi

# Remove existing programStage param(s) from base query
BASE_QUERY=$(echo "$BASE_QUERY" | sed -E 's/&?programStage=[^&]*//g' | sed -E 's/^&//' | sed -E 's/&$//')

# Build final query with dynamic dates (without programStage - will be added per stage)
BASE_QUERY_WITH_DATES="${BASE_QUERY}&updatedAfter=${UPDATED_AFTER}&updatedBefore=${UPDATED_BEFORE}"

# Summary arrays for final report
TOTAL_EVENTS_FETCHED=0
TOTAL_EVENTS_TRANSFORMED=0
TOTAL_SYNCED=0
TOTAL_SKIPPED=0
TOTAL_FAILED=0
STAGE_RESULTS=()

log_info "=========================================="
log_info "Starting daily export"
log_info "Date range: updatedAfter=${UPDATED_AFTER} updatedBefore=${UPDATED_BEFORE}"
if [[ ${#PROGRAM_STAGES[@]} -gt 0 ]]; then
    log_info "Program stages to process: ${#PROGRAM_STAGES[@]} (${PROGRAM_STAGES[*]})"
else
    log_info "No programStage filter (fetching all)"
fi
log_info "=========================================="

# Process each programStage
STAGE_NUM=0
for STAGE in "${PROGRAM_STAGES[@]}"; do
    STAGE_NUM=$((STAGE_NUM + 1))
    log_stage "[$STAGE_NUM/${#PROGRAM_STAGES[@]}] Processing programStage: $STAGE"

    # Build query for this programStage
    if [[ -n "$STAGE" ]]; then
        STAGE_QUERY="${BASE_QUERY_WITH_DATES}&programStage=${STAGE}"
    else
        STAGE_QUERY="${BASE_QUERY_WITH_DATES}"
    fi

    log_info "  Query: ${STAGE_QUERY}"

    # Run mediator for this programStage
    log_info "  Starting mediator..."

    # Create a temp file to capture output
    OUTPUT_FILE=$(mktemp)

    # Run in background to show spinner
    (
        EVENTS_QUERY_PARAMS="$STAGE_QUERY" docker compose --env-file "$ENV_FILE" run --rm \
            -e EVENTS_QUERY_PARAMS="$STAGE_QUERY" \
            event-custom-data-code event-orgunit-custom-code.py
    ) >"$OUTPUT_FILE" 2>&1 &
    MEDIATOR_PID=$!

    show_spinner $MEDIATOR_PID "Fetching and transforming events for programStage=$STAGE"
    EXIT_CODE=0
    wait $MEDIATOR_PID || EXIT_CODE=$?

    # Read output
    OUTPUT=$(cat "$OUTPUT_FILE")
    rm -f "$OUTPUT_FILE"

    if [[ $EXIT_CODE -ne 0 ]]; then
        log_error "  Mediator failed with exit code $EXIT_CODE"
        echo "$OUTPUT"
        STAGE_RESULTS+=("$STAGE|FAILED|0|0|0|0")
        TOTAL_FAILED=$((TOTAL_FAILED + 1))
        continue
    fi

    # Parse JSON output for summary
    # Extract last line which should be the JSON result
    RESULT_LINE=$(echo "$OUTPUT" | tail -1)

    EVENTS_FETCHED=0
    EVENTS_TRANSFORMED=0
    SYNCED=0
    SKIPPED=0
    FAILED=0

    if echo "$RESULT_LINE" | grep -q '^{'; then
        # Parse JSON output safely (avoid eval)
        PARSED_JSON=$(echo "$RESULT_LINE" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    meta = data.get('metadata', {})
    result = {
        'fetched': meta.get('totalEvents', 0),
        'transformed': meta.get('replacedCount', 0) + meta.get('missingCount', 0),
        'synced': meta.get('syncedCount', 0),
        'skipped': meta.get('skippedCount', 0),
        'failed': meta.get('failedCount', 0)
    }
    print(json.dumps(result))
except:
    print(json.dumps({}))
" 2>/dev/null)

        if [[ -n "$PARSED_JSON" ]] && [[ "$PARSED_JSON" != "{}" ]]; then
            EVENTS_FETCHED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('fetched', 0))")
            EVENTS_TRANSFORMED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('transformed', 0))")
            SYNCED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('synced', 0))")
            SKIPPED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('skipped', 0))")
            FAILED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('failed', 0))")
        fi
    fi

    log_success "  Completed programStage=$STAGE"
    log_info "    Events fetched: $EVENTS_FETCHED"
    log_info "    Events transformed: $EVENTS_TRANSFORMED (replaced: $(($EVENTS_TRANSFORMED - 0)), missing: 0)"
    log_info "    Synced: $SYNCED, Skipped: $SKIPPED, Failed: $FAILED"

    STAGE_RESULTS+=("$STAGE|OK|$EVENTS_FETCHED|$EVENTS_TRANSFORMED|$SYNCED|$SKIPPED|$FAILED")
    TOTAL_EVENTS_FETCHED=$((TOTAL_EVENTS_FETCHED + EVENTS_FETCHED))
    TOTAL_EVENTS_TRANSFORMED=$((TOTAL_EVENTS_TRANSFORMED + EVENTS_TRANSFORMED))
    TOTAL_SYNCED=$((TOTAL_SYNCED + SYNCED))
    TOTAL_SKIPPED=$((TOTAL_SKIPPED + SKIPPED))
    TOTAL_FAILED=$((TOTAL_FAILED + FAILED))
done

# If no program stages specified, run once without programStage filter
if [[ ${#PROGRAM_STAGES[@]} -eq 0 ]]; then
    log_stage "[1/1] Processing (no programStage filter)"

    STAGE_QUERY="${BASE_QUERY_WITH_DATES}"
    log_info "  Query: ${STAGE_QUERY}"
    log_info "  Starting mediator..."

    OUTPUT_FILE=$(mktemp)

    (
        EVENTS_QUERY_PARAMS="$STAGE_QUERY" docker compose --env-file "$ENV_FILE" run --rm \
            -e EVENTS_QUERY_PARAMS="$STAGE_QUERY" \
            event-custom-data-code event-orgunit-custom-code.py
    ) >"$OUTPUT_FILE" 2>&1 &
    MEDIATOR_PID=$!

    show_spinner $MEDIATOR_PID "Fetching and transforming events"
    EXIT_CODE=0
    wait $MEDIATOR_PID || EXIT_CODE=$?

    OUTPUT=$(cat "$OUTPUT_FILE")
    rm -f "$OUTPUT_FILE"

    if [[ $EXIT_CODE -ne 0 ]]; then
        log_error "  Mediator failed with exit code $EXIT_CODE"
        echo "$OUTPUT"
        exit $EXIT_CODE
    fi

    RESULT_LINE=$(echo "$OUTPUT" | tail -1)

    EVENTS_FETCHED=0
    EVENTS_TRANSFORMED=0
    SYNCED=0
    SKIPPED=0
    FAILED=0

    if echo "$RESULT_LINE" | grep -q '^{'; then
        # Parse JSON output safely (avoid eval)
        PARSED_JSON=$(echo "$RESULT_LINE" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    meta = data.get('metadata', {})
    result = {
        'fetched': meta.get('totalEvents', 0),
        'transformed': meta.get('replacedCount', 0) + meta.get('missingCount', 0),
        'synced': meta.get('syncedCount', 0),
        'skipped': meta.get('skippedCount', 0),
        'failed': meta.get('failedCount', 0)
    }
    print(json.dumps(result))
except:
    print(json.dumps({}))
" 2>/dev/null)

        if [[ -n "$PARSED_JSON" ]] && [[ "$PARSED_JSON" != "{}" ]]; then
            EVENTS_FETCHED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('fetched', 0))")
            EVENTS_TRANSFORMED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('transformed', 0))")
            SYNCED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('synced', 0))")
            SKIPPED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('skipped', 0))")
            FAILED=$(echo "$PARSED_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin).get('failed', 0))")
        fi
    fi

    log_success "  Completed"
    log_info "    Events fetched: $EVENTS_FETCHED"
    log_info "    Events transformed: $EVENTS_TRANSFORMED"
    log_info "    Synced: $SYNCED, Skipped: $SKIPPED, Failed: $FAILED"

    TOTAL_EVENTS_FETCHED=$((TOTAL_EVENTS_FETCHED + EVENTS_FETCHED))
    TOTAL_EVENTS_TRANSFORMED=$((TOTAL_EVENTS_TRANSFORMED + EVENTS_TRANSFORMED))
    TOTAL_SYNCED=$((TOTAL_SYNCED + SYNCED))
    TOTAL_SKIPPED=$((TOTAL_SKIPPED + SKIPPED))
    TOTAL_FAILED=$((TOTAL_FAILED + FAILED))
fi

# Final summary
echo ""
log_info "=========================================="
log_info "EXPORT SUMMARY"
log_info "=========================================="
printf "${BOLD}%-20s %10s %12s %8s %8s %8s${NC}\n" "ProgramStage" "Fetched" "Transformed" "Synced" "Skipped" "Failed"
for result in "${STAGE_RESULTS[@]}"; do
    IFS='|' read -r STAGE STATUS FETCHED TRANSFORMED SYNCED SKIPPED FAILED <<< "$result"
    if [[ "$STATUS" == "OK" ]]; then
        printf "%-20s %10s %12s %8s %8s %8s\n" "$STAGE" "$FETCHED" "$TRANSFORMED" "$SYNCED" "$SKIPPED" "$FAILED"
    else
        printf "${RED}%-20s %10s %12s %8s %8s %8s${NC}\n" "$STAGE" "FAILED" "-" "-" "-" "-"
    fi
done
printf "${BOLD}%-20s %10s %12s %8s %8s %8s${NC}\n" "TOTAL" "$TOTAL_EVENTS_FETCHED" "$TOTAL_EVENTS_TRANSFORMED" "$TOTAL_SYNCED" "$TOTAL_SKIPPED" "$TOTAL_FAILED"
log_info "=========================================="
log_info "Date range: $UPDATED_AFTER to $UPDATED_BEFORE"

if [[ $TOTAL_FAILED -gt 0 ]]; then
    log_error "Export completed with $TOTAL_FAILED failed programStage(s)"
    exit 1
else
    log_success "Daily export completed successfully"
    exit 0
fi