#!/usr/bin/env bash
# run_daily.sh - Daily incremental event export with dynamic dates
# Runs the event-orgunit-custom-code mediator with yesterday's updatedAfter and today's updatedBefore
#
# Usage:
#   ./run_daily.sh                    # Run once with yesterday->today
#   ./run_daily.sh --days-back 7      # Run with 7 days back -> today
#   ./run_daily.sh --date 20261110    # Run for specific date (updatedAfter=date, updatedBefore=date+1)
#   ./run_daily.sh --cron             # Silent mode for cron (no verbose output)
#
# Cron setup (runs daily at 2:00 AM):
#   0 2 * * * /opt/openhim-mediators/event-orgunit-custom-code/run_daily.sh --cron >> /var/log/event-orgunit-custom-code.log 2>&1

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
PROGRAM_STAGES=""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() {
    [[ "$VERBOSE" == true ]] && echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    [[ "$VERBOSE" == true ]] && echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    [[ "$VERBOSE" == true ]] && echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1" >&2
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
        --program-stages)
            PROGRAM_STAGES="$2"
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
            echo "  --program-stages   Comma-separated programStage IDs (e.g., 'id1,id2,id3')"
            echo "  --cron             Silent mode for cron jobs"
            echo "  --help             Show this help"
            echo ""
            echo "Examples:"
            echo "  $0                                          # Yesterday to today, single programStage from .env"
            echo "  $0 --days-back 7                           # Last 7 days to today"
            echo "  $0 --date 20261110                         # Single day: 20261110 to 20261111"
            echo "  $0 --program-stages 'k0wtavEb314,abc123'  # Multiple programStages"
            echo "  $0 --cron --program-stages 'id1,id2'       # For cron with multiple stages"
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

# Load base query from .env (without date params)
cd "$MEDIATOR_DIR"
source "$ENV_FILE"

# Extract base query params (remove existing updatedAfter/updatedBefore if present)
BASE_QUERY="${EVENTS_QUERY_PARAMS:-}"
if [[ -z "$BASE_QUERY" ]]; then
    log_error "EVENTS_QUERY_PARAMS not set in .env"
    exit 1
fi

# Remove existing date params
BASE_QUERY=$(echo "$BASE_QUERY" | sed -E 's/&?updatedAfter=[0-9]+//g' | sed -E 's/&?updatedBefore=[0-9]+//g' | sed -E 's/^&//' | sed -E 's/&$//')

# Handle multiple programStages if provided
if [[ -n "$PROGRAM_STAGES" ]]; then
    # Remove existing programStage param(s) from base query
    BASE_QUERY=$(echo "$BASE_QUERY" | sed -E 's/&?programStage=[^&]*//g' | sed -E 's/^&//' | sed -E 's/&$//')
    # Add each programStage as separate param with validation
    IFS=',' read -ra STAGE_ARRAY <<< "$PROGRAM_STAGES"
    for STAGE in "${STAGE_ARRAY[@]}"; do
        # Validate programStage ID: only alphanumeric, underscore, hyphen allowed
        if [[ ! "$STAGE" =~ ^[a-zA-Z0-9_-]+$ ]]; then
            log_error "Invalid programStage ID: '$STAGE' (only alphanumeric, underscore, hyphen allowed)"
            exit 1
        fi
        BASE_QUERY="${BASE_QUERY}&programStage=${STAGE}"
    done
    log_info "Using programStages: ${STAGE_ARRAY[*]}"
fi

# Build final query with dynamic dates
FINAL_QUERY="${BASE_QUERY}&updatedAfter=${UPDATED_AFTER}&updatedBefore=${UPDATED_BEFORE}"

log_info "Running mediator with dynamic query..."
# Log only date params (not full query) to avoid potential sensitive data in logs
log_info "Date range: updatedAfter=${UPDATED_AFTER} updatedBefore=${UPDATED_BEFORE}"

# Run mediator via docker compose
# Use 'run --rm' to execute and remove container after
# Pass the dynamic query via environment variable
EVENTS_QUERY_PARAMS="$FINAL_QUERY" docker compose --env-file "$ENV_FILE" run --rm \
    -e EVENTS_QUERY_PARAMS="$FINAL_QUERY" \
    event-orgunit-custom-code

EXIT_CODE=$?

if [[ $EXIT_CODE -eq 0 ]]; then
    log_success "Daily export completed successfully"
    log_info "Date range: $UPDATED_AFTER to $UPDATED_BEFORE"
else
    log_error "Daily export failed with exit code $EXIT_CODE"
    exit $EXIT_CODE
fi