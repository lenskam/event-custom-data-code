#!/usr/bin/env bash
# apply-channels.sh - Register/update the event-custom-data-code mediator and its
# channels on an OpenHIM instance.
#
# This script MUTATES the OpenHIM instance. Review the JSON files in this
# directory before running it. It is idempotent: re-running updates the
# existing mediator/channels rather than creating duplicates.
#
# Usage:
#   ./apply-channels.sh --env-file ../.env
#   SIGEC_PORT=8088 SIGEC_PATH=/api/events ./apply-channels.sh
#
# Required (from --env-file or the environment):
#   OPENHIM_ADMIN_URL     e.g. https://165.211.23.6:8080
#   OPENHIM_ADMIN_USER    OpenHIM admin email
#   OPENHIM_ADMIN_PASS    OpenHIM admin password
#
# Required for the downstream SIGEC channel (from the environment):
#   SIGEC_HOST            SIGEC BUNEC hostname or IP (default: the OpenHIM host)
#   SIGEC_PORT            SIGEC BUNEC port (no default - must be supplied)
#   SIGEC_PATH            SIGEC BUNEC path (no default - must be supplied)
#
# Optional:
#   SIGEC_USER / SIGEC_PASS   Basic auth credentials for the SIGEC route
#   SIGEC_SECURED             "true" (https, default) or "false" (http)
#
#   --dry-run                 Show what would change without mutating OpenHIM

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$SCRIPT_DIR/../.env"
MEDIATOR_PORT=3005

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log_info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
log_error()   { echo -e "${RED}[ERROR]${NC} $1" >&2; }

# Read a KEY=VALUE entry from an env file without executing it as shell code.
read_env_value() {
    local key="$1" file="$2" line name value
    while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%$'\r'}"
        line="${line#"${line%%[![:space:]]*}"}"
        [[ -z "$line" || "$line" == \#* || "$line" != *=* ]] && continue
        name="${line%%=*}"; name="${name%"${name##*[![:space:]]}"}"
        [[ "$name" != "$key" ]] && continue
        value="${line#*=}"
        if [[ ${#value} -ge 2 && "$value" == \"*\" ]]; then value="${value:1:${#value}-2}"
        elif [[ ${#value} -ge 2 && "$value" == \'*\' ]]; then value="${value:1:${#value}-2}"; fi
        printf '%s' "$value"
        return 0
    done < "$file"
    return 0
}

DRY_RUN=false
while [[ $# -gt 0 ]]; do
    case $1 in
        --env-file) ENV_FILE="$2"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        --help) sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) log_error "Unknown option: $1"; exit 1 ;;
    esac
done

for tool in curl jq; do
    command -v "$tool" >/dev/null 2>&1 || { log_error "$tool is required"; exit 1; }
done
[[ -f "$ENV_FILE" ]] || { log_error "Env file not found: $ENV_FILE"; exit 1; }

OPENHIM_URL="$(read_env_value OPENHIM_ADMIN_URL "$ENV_FILE" || true)"
ADMIN_USER="$(read_env_value OPENHIM_ADMIN_USER "$ENV_FILE" || true)"
ADMIN_PASS="$(read_env_value OPENHIM_ADMIN_PASS "$ENV_FILE" || true)"
OPENHIM_URL="${OPENHIM_URL:-https://165.211.23.6:8080}"
OPENHIM_URL="${OPENHIM_URL%/}"

[[ -n "$ADMIN_PASS" ]] || { log_error "OPENHIM_ADMIN_PASS is not set in $ENV_FILE"; exit 1; }

# SIGEC target - environment variables win over the env file.
SIGEC_HOST="${SIGEC_HOST:-$(read_env_value SIGEC_HOST "$ENV_FILE" || true)}"
SIGEC_PORT="${SIGEC_PORT:-$(read_env_value SIGEC_PORT "$ENV_FILE" || true)}"
SIGEC_PATH="${SIGEC_PATH:-$(read_env_value SIGEC_PATH "$ENV_FILE" || true)}"
SIGEC_USER="${SIGEC_USER:-$(read_env_value SIGEC_USER "$ENV_FILE" || true)}"
SIGEC_PASS="${SIGEC_PASS:-$(read_env_value SIGEC_PASS "$ENV_FILE" || true)}"
SIGEC_SECURED="${SIGEC_SECURED:-$(read_env_value SIGEC_SECURED "$ENV_FILE" || true)}"
# Default to plain HTTP: the verified SIGEC target (165.211.23.6:5001) is a
# cleartext Tomcat port. Set SIGEC_SECURED=true for a TLS target - a mismatched
# value here shows up as a TLS handshake failure at delivery time.
SIGEC_SECURED="${SIGEC_SECURED:-false}"

if [[ -z "$SIGEC_HOST" ]]; then
    # Default to the OpenHIM host itself (SIGEC BUNEC runs on the same server).
    SIGEC_HOST="$(printf '%s' "$OPENHIM_URL" | sed -E 's#^https?://##; s#[:/].*$##')"
fi

[[ -n "$SIGEC_PORT" ]] || { log_error "SIGEC_PORT is required (set it in the environment or $ENV_FILE)"; exit 1; }
[[ -n "$SIGEC_PATH" ]] || { log_error "SIGEC_PATH is required (set it in the environment or $ENV_FILE)"; exit 1; }

log_info "OpenHIM:       $OPENHIM_URL"
log_info "SIGEC target:  http(s)://$SIGEC_HOST:$SIGEC_PORT$SIGEC_PATH"
if [[ -z "$SIGEC_USER" ]]; then
    log_warning "SIGEC_USER is not set - the downstream route will be created without basic auth."
    log_warning "The SIGEC webapp rejected the DHIS2 credentials during verification, so it"
    log_warning "almost certainly needs its own credentials. Without them the route will 401."
fi

RESP_FILE="$(mktemp)"
COOKIE_JAR="$(mktemp)"
trap 'rm -f "$RESP_FILE" "$COOKIE_JAR"' EXIT

# AUTH_ARGS holds whichever credential mechanism OpenHIM accepted.
AUTH_ARGS=()
AUTH_CODE="$(curl -k -sS -o /dev/null -w '%{http_code}' -u "$ADMIN_USER:$ADMIN_PASS" "$OPENHIM_URL/channels" || true)"
if [[ "$AUTH_CODE" == "401" ]]; then
    log_info "Basic auth rejected; using OpenHIM local auth..."
    LOCAL_CODE="$(curl -k -sS -c "$COOKIE_JAR" -o /dev/null -w '%{http_code}' -X POST \
        -H "Content-Type: application/json" \
        --data-binary "$(jq -nc --arg u "$ADMIN_USER" --arg p "$ADMIN_PASS" '{username:$u,password:$p}')" \
        "$OPENHIM_URL/authenticate/local" || true)"
    if [[ "$LOCAL_CODE" =~ ^2[0-9][0-9]$ ]]; then
        AUTH_ARGS=(-b "$COOKIE_JAR")
    else
        log_error "Authentication failed (basic=$AUTH_CODE local=$LOCAL_CODE)"; exit 1
    fi
elif [[ "$AUTH_CODE" =~ ^2[0-9][0-9]$ ]]; then
    AUTH_ARGS=(-u "$ADMIN_USER:$ADMIN_PASS")
else
    log_error "Cannot reach OpenHIM at $OPENHIM_URL (HTTP $AUTH_CODE)"; exit 1
fi

# api METHOD PATH [BODY] -> response body in $RESP_FILE, status in $HTTP_CODE.
# The body is written to a file rather than stdout so that HTTP_CODE survives:
# assigning it inside a command substitution would run in a subshell and the
# assignment would be lost.
HTTP_CODE=""
api() {
    local method="$1" path="$2" body="${3:-}"
    local args=(-k -sS --max-time 60 "${AUTH_ARGS[@]}" -o "$RESP_FILE" -w '%{http_code}')
    if [[ -n "$body" ]]; then
        args+=(-X "$method" -H "Content-Type: application/json" --data-binary "$body")
    fi
    HTTP_CODE="$(curl "${args[@]}" "$OPENHIM_URL$path" || true)"
}

# --- 1. Register/update the mediator ---------------------------------------
# OpenHIM has no PUT /mediators/:id. POST /mediators upserts, but only applies
# the update when the posted version is semver-greater than the stored one
# (openhim-core-js src/api/mediators.js: `semver.gt(mediator.version, existing.version)`).
# Re-posting the same version is a silent no-op - which is why the endpoint
# stayed on port 3000 after the port was changed to 3005.
MEDIATOR_JSON="$SCRIPT_DIR/../event-orgunit-custom-code-mediator.json"
MED_VERSION="$(jq -r '.version' "$MEDIATOR_JSON")"

log_info "=== Registering mediator (version $MED_VERSION, endpoint port $MEDIATOR_PORT) ==="
api GET /mediators
[[ "$HTTP_CODE" =~ ^2[0-9][0-9]$ ]] || { log_error "Cannot list mediators (HTTP $HTTP_CODE)"; exit 1; }
MED_INFO="$(jq -c '.[] | select(.urn=="urn:openhim-mediator:event-custom-data-code")
             | {id: ._id, version: .version, port: .endpoints[0].port}' "$RESP_FILE" | head -1)"

if [[ -z "$MED_INFO" || "$MED_INFO" == "null" ]]; then
    log_warning "Mediator not registered yet - registering it now"
    MED_BODY="$(jq '.' "$MEDIATOR_JSON")"
    if [[ "$DRY_RUN" == true ]]; then
        log_info "[dry-run] would POST /mediators (version $MED_VERSION)"
    else
        api POST /mediators "$MED_BODY"
        [[ "$HTTP_CODE" =~ ^2[0-9][0-9]$ ]] || { log_error "Mediator registration failed (HTTP $HTTP_CODE)"; cat "$RESP_FILE"; exit 1; }
        log_success "Mediator registered (version $MED_VERSION)"
    fi
else
    MED_ID="$(jq -r '.id' <<<"$MED_INFO")"
    LIVE_VERSION="$(jq -r '.version' <<<"$MED_INFO")"
    LIVE_PORT="$(jq -r '.port' <<<"$MED_INFO")"
    if [[ "$LIVE_VERSION" == "$MED_VERSION" ]]; then
        log_error "Registered mediator is already at version $LIVE_VERSION."
        log_error "OpenHIM only applies a mediator update when the version increases."
        log_error "Bump \"version\" in $MEDIATOR_JSON and re-run."
        exit 1
    fi
    MED_BODY="$(jq '.' "$MEDIATOR_JSON")"
    if [[ "$DRY_RUN" == true ]]; then
        log_info "[dry-run] would POST /mediators  version $LIVE_VERSION -> $MED_VERSION, port $LIVE_PORT -> $MEDIATOR_PORT"
    else
        api POST /mediators "$MED_BODY"
        [[ "$HTTP_CODE" =~ ^2[0-9][0-9]$ ]] || { log_error "Mediator update failed (HTTP $HTTP_CODE)"; cat "$RESP_FILE"; exit 1; }
        log_success "Mediator updated (version $LIVE_VERSION -> $MED_VERSION, port $LIVE_PORT -> $MEDIATOR_PORT)"
    fi
fi

# --- 2. Create or update a channel ------------------------------------------
apply_channel() {
    local name="$1" body="$2" existing_id
    api GET /channels
    [[ "$HTTP_CODE" =~ ^2[0-9][0-9]$ ]] || { log_error "Cannot list channels (HTTP $HTTP_CODE)"; exit 1; }
    existing_id="$(jq -r --arg n "$name" '.[] | select(.name==$n) | ._id' "$RESP_FILE" | head -1)"
    if [[ -n "$existing_id" && "$existing_id" != "null" ]]; then
        log_info "Updating existing channel '$name'"
        if [[ "$DRY_RUN" == true ]]; then
            log_info "[dry-run] would PUT /channels/$existing_id"
            printf '%s\n' "$body" | jq '.'
            return 0
        fi
        api PUT "/channels/$existing_id" "$body"
    else
        log_info "Creating channel '$name'"
        if [[ "$DRY_RUN" == true ]]; then
            log_info "[dry-run] would POST /channels"
            printf '%s\n' "$body" | jq '.'
            return 0
        fi
        api POST /channels "$body"
    fi
    if [[ "$HTTP_CODE" =~ ^2[0-9][0-9]$ ]]; then
        log_success "Channel '$name' applied (HTTP $HTTP_CODE)"
    else
        log_error "Channel '$name' failed (HTTP $HTTP_CODE)"; cat "$RESP_FILE"; exit 1
    fi
}

# --- 2a. The client-facing channel that invokes the mediator ---------------
log_info "=== Applying channel 'event-custom-data-code' ==="
EVENT_BODY="$(jq '.' "$SCRIPT_DIR/channel-event-custom-data-code.json")"
apply_channel "event-custom-data-code" "$EVENT_BODY"

# --- 2b. The downstream channel that reaches SIGEC BUNEC --------------------
log_info "=== Applying channel 'sigec-bunec-events' ==="
SIGEC_BODY="$(jq \
    --arg host "$SIGEC_HOST" \
    --argjson port "$SIGEC_PORT" \
    --arg path "$SIGEC_PATH" \
    --arg user "$SIGEC_USER" \
    --arg pass "$SIGEC_PASS" \
    --argjson secured "$SIGEC_SECURED" \
    '.routes[0].host = $host
     | .routes[0].port = $port
     | .routes[0].path = $path
     | .routes[0].secured = $secured
     | .routes[0].username = $user
     | .routes[0].password = $pass' \
    "$SCRIPT_DIR/channel-sigec-bunec-events.json")"
apply_channel "sigec-bunec-events" "$SIGEC_BODY"

echo ""
log_success "=== OpenHIM configuration applied ==="
echo ""
echo "Next steps:"
echo "  1. Set TARGET_SYSTEM_CHANNEL=/sigec-bunec-events in .env (and on the deployed server)."
echo "  2. Deploy the mediator so it is reachable as event-custom-data-code:3005 on openhim-network."
echo "  3. Test the channel:"
echo "     curl -k -sS -X POST $OPENHIM_URL/event-custom-data-code -H 'Content-Type: application/json' -d '{}'"
echo "  4. NOTE: the mediator does not yet forward to /sigec-bunec-events - see openhim/README.md."
