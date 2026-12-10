#!/usr/bin/env bash
# deploy.sh - Deploy event-custom-data-code mediator to production server
# Usage: ./deploy.sh [--register] [--server user@host] [--path /remote/path] [--ssh-key /path/to/key] [--ssh-port PORT] [--ssh-password] [--env-file /path/to/.env] [--skip-systemd] [--save-image]
#
# Options:
#   --register          Register mediator with OpenHIM after deployment
#   --server            Remote server (user@host) for SSH deployment
#   --path              Remote deployment path (default: /opt/openhim-mediators/event-custom-data-code)
#   --ssh-key           SSH private key for authentication
#   --ssh-port          SSH port (default: 22)
#   --ssh-password      Prompt for an SSH password (requires sshpass)
#   --env-file          Local .env file to copy to remote (default: .env in current dir)
#   --openfn            Also deploy openfn mediator configuration
#   --skip-systemd      Skip installing, enabling, and verifying the remote systemd timer
#   --save-image        Build locally, save as tar, load on remote (avoids remote Docker Hub pull)
#   --help              Show this help message
#
# Password authentication:
#   --ssh-password prompts securely and passes the password through SSHPASS.
#   For non-interactive deployments, export SSHPASS instead. The password is
#   never placed in the SSH/rsync command line.
#
# Examples:
#   # Local Docker build test only
#   ./deploy.sh
#
#   # Deploy to remote server
#   ./deploy.sh --server user@prod-server --register
#
#   # Deploy with custom SSH key and env file
#   ./deploy.sh --server user@prod-server --ssh-key ~/.ssh/prod_key --env-file .env.prod
#
#   # Deploy over a non-standard SSH port
#   ./deploy.sh --server user@prod-server --ssh-port 2222
#
#   # Deploy with an SSH password prompt
#   ./deploy.sh --server user@prod-server --ssh-password
#
#   # Non-interactive password deployment
#   SSHPASS='...' ./deploy.sh --server user@prod-server
#
#   # Deploy openfn mediator as well
#   ./deploy.sh --server user@prod-server --openfn

set -euo pipefail

trap 'unset SSHPASS 2>/dev/null || true' EXIT

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MEDIATOR_DIR="$SCRIPT_DIR"

# Default values
REGISTER_MEDIATOR=false
REMOTE_SERVER=""
REMOTE_PATH="/opt/openhim-mediators/event-custom-data-code"
SSH_KEY=""
SSH_PORT=22
ASK_SSH_PASSWORD=false
SSH_PASSWORD_MODE=false
ENV_FILE="$MEDIATOR_DIR/.env"
DEPLOY_OPENFN=false
SKIP_SYSTEMD=false
SAVE_IMAGE=false

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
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
        --register)
            REGISTER_MEDIATOR=true
            shift
            ;;
        --server)
            REMOTE_SERVER="$2"
            shift 2
            ;;
        --path)
            REMOTE_PATH="$2"
            shift 2
            ;;
        --ssh-key)
            SSH_KEY="$2"
            shift 2
            ;;
        --ssh-port)
            SSH_PORT="$2"
            shift 2
            ;;
        --ssh-password)
            if [[ $# -gt 1 && "$2" != -* ]]; then
                log_error "Do not append the SSH password after --ssh-password"
                log_error "The flag prompts securely; for non-interactive use, export SSHPASS instead."
                exit 1
            fi
            ASK_SSH_PASSWORD=true
            shift
            ;;
        --env-file)
            ENV_FILE="$2"
            shift 2
            ;;
        --openfn)
            DEPLOY_OPENFN=true
            shift
            ;;
        --skip-systemd)
            SKIP_SYSTEMD=true
            shift
            ;;
        --save-image)
            SAVE_IMAGE=true
            shift
            ;;
        --help)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --register          Register mediator with OpenHIM after deployment"
            echo "  --server USER@HOST  Remote server for SSH deployment"
            echo "  --path PATH         Remote deployment path (default: /opt/openhim-mediators/event-custom-data-code)"
            echo "  --ssh-key PATH      SSH private key for authentication"
            echo "  --ssh-port PORT     SSH port (default: 22)"
            echo "  --ssh-password      Prompt for SSH password (do not append it; SSHPASS can be exported)"
            echo "  --env-file PATH     Local .env file to copy (default: .env)"
            echo "  --openfn            Also deploy openfn mediator configuration"
            echo "  --skip-systemd      Skip installing, enabling, and verifying the remote systemd timer"
            echo "  --save-image        Build locally, save as tar, load on remote (avoids remote Docker Hub pull)"
            echo "  --help              Show this help message"
            exit 0
            ;;
        *)
            log_error "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

if [[ ! "$SSH_PORT" =~ ^[0-9]+$ ]] || (( 10#$SSH_PORT < 1 || 10#$SSH_PORT > 65535 )); then
    log_error "Invalid SSH port: $SSH_PORT (expected 1-65535)"
    exit 1
fi

echo "=== event-custom-data-code Mediator Deployment ==="
echo "Source directory: $MEDIATOR_DIR"

# Check for .env file
if [[ ! -f "$ENV_FILE" ]]; then
    log_warning "Env file not found: $ENV_FILE"
    log_warning "Copy .env.example to .env and fill in values, or specify --env-file"
    if [[ ! -f "$MEDIATOR_DIR/.env" ]]; then
        log_error "No .env file found. Cannot proceed without configuration."
        exit 1
    else
        log_info "Using default .env from $MEDIATOR_DIR/.env"
        ENV_FILE="$MEDIATOR_DIR/.env"
    fi
fi

# Configure SSH password authentication. The password is passed to ssh/rsync
# via the SSHPASS environment variable, never through the command line.
if [[ -n "$REMOTE_SERVER" ]]; then
    if [[ "$ASK_SSH_PASSWORD" == true && -z "${SSHPASS:-}" ]]; then
        if [[ ! -t 0 ]]; then
            log_error "--ssh-password requires an interactive terminal or SSHPASS to be set"
            exit 1
        fi
        if ! command -v sshpass >/dev/null 2>&1; then
            log_error "sshpass is required for --ssh-password"
            log_error "Install it (e.g. sudo apt-get install sshpass) or use --ssh-key"
            exit 1
        fi
        read -r -s -p "SSH password for $REMOTE_SERVER: " SSHPASS
        echo ""
        if [[ -z "$SSHPASS" ]]; then
            log_error "SSH password cannot be empty"
            exit 1
        fi
        export SSHPASS
    fi

    if [[ -n "${SSHPASS:-}" ]]; then
        if ! command -v sshpass >/dev/null 2>&1; then
            log_error "sshpass is required when SSHPASS is set"
            log_error "Install it (e.g. sudo apt-get install sshpass) or unset SSHPASS and use --ssh-key"
            exit 1
        fi
        SSH_PASSWORD_MODE=true
    fi
fi

# Local build test
echo ""
if ! command -v docker >/dev/null 2>&1; then
    log_error "Docker is not installed or not on PATH"
    exit 1
fi
if ! docker info >/dev/null 2>&1; then
    log_error "Cannot access the Docker daemon"
    log_error "If you were just added to the docker group, run 'newgrp docker' or log out and back in."
    exit 1
fi

log_info "=== Building Docker image locally ==="
cd "$MEDIATOR_DIR"
docker build --no-cache -t event-custom-data-code:latest .

if [[ $? -ne 0 ]]; then
    log_error "Docker build failed"
    exit 1
fi
log_success "Docker image built successfully"

# Test the image with mock mode
log_info "=== Running local test (mock mode) ==="
docker run --rm --entrypoint python3 -v "$MEDIATOR_DIR/mappings/orgunit_mapping.csv:/app/mappings/orgunit_mapping.csv:ro" \
    event-custom-data-code:latest test_script.py --csv /app/mappings/orgunit_mapping.csv > /dev/null 2>&1

if [[ $? -eq 0 ]]; then
    log_success "Local mock test passed"
else
    log_warning "Local mock test failed (may be expected if no mappings/orgunit_mapping.csv)"
fi

# If remote server specified, deploy there
if [[ -n "$REMOTE_SERVER" ]]; then
    echo ""
    log_info "=== Deploying to remote server: $REMOTE_SERVER ==="

    SSH_OPTS=("-p" "$SSH_PORT" "-o" "StrictHostKeyChecking=no" "-o" "UserKnownHostsFile=/dev/null")
    if [[ -n "$SSH_KEY" ]]; then
        if [[ ! -f "$SSH_KEY" ]]; then
            log_error "SSH key not found: $SSH_KEY"
            exit 1
        fi
        SSH_OPTS+=("-i" "$SSH_KEY")
    fi

    SSH_CMD=(ssh)
    if [[ "$SSH_PASSWORD_MODE" == true ]]; then
        SSH_CMD=(sshpass -e ssh)
    fi
    SSH_CMD+=("${SSH_OPTS[@]}")
    RSYNC_RSH=$(printf '%q ' "${SSH_CMD[@]}")

    # Create remote directory
    log_info "Creating remote directory: $REMOTE_PATH"
    "${SSH_CMD[@]}" "$REMOTE_SERVER" "mkdir -p $REMOTE_PATH"

    # Files to copy
    FILES_TO_COPY=(
        "core"
        "adapters"
        "http_mediator.py"
        "event-orgunit-custom-code.py"
        "openfn-event-orgunit-custom-code.py"
        "test_script.py"
        "run_daily.sh"
        "requirements.txt"
        "Dockerfile"
        ".dockerignore"
        "docker-compose.yml"
        "event-orgunit-custom-code-mediator.json"
        "mappings"
        "systemd"
    )

    if [[ "$DEPLOY_OPENFN" == true ]]; then
        FILES_TO_COPY+=("openfn-job.example.yml")
    fi

    # Copy files using rsync
    log_info "Copying files to remote..."
    rsync -avz -e "$RSYNC_RSH" \
        --exclude '.git' \
        --exclude '__pycache__' \
        --exclude '*.pyc' \
        --exclude '.pytest_cache' \
        --exclude 'tests/' \
        --exclude '.env' \
        "${FILES_TO_COPY[@]}" \
        "$REMOTE_SERVER:$REMOTE_PATH/"

    # Copy .env file separately
    log_info "Copying configuration file..."
    rsync -avz -e "$RSYNC_RSH" "$ENV_FILE" "$REMOTE_SERVER:$REMOTE_PATH/.env"

    # Ensure the external Docker network exists before compose starts
    log_info "Ensuring Docker network 'openhim-network' exists..."
    if ! "${SSH_CMD[@]}" "$REMOTE_SERVER" "docker network inspect openhim-network >/dev/null 2>&1 || docker network create openhim-network"; then
        log_error "Failed to create Docker network 'openhim-network'"
        exit 1
    fi

    if [[ "$SAVE_IMAGE" == true ]]; then
        # Use already-built image from local test build, save as tar, copy to remote, load there
        log_info "Saving image to tar..."
        docker save event-custom-data-code:latest -o /tmp/event-custom-data-code.tar

        log_info "Copying image tar to remote..."
        rsync -avz -e "$RSYNC_RSH" /tmp/event-custom-data-code.tar "$REMOTE_SERVER:$REMOTE_PATH/event-custom-data-code.tar"

        log_info "Loading image on remote..."
        "${SSH_CMD[@]}" "$REMOTE_SERVER" "cd $REMOTE_PATH && docker load -i event-custom-data-code.tar && rm event-custom-data-code.tar"

        # Tag the loaded image with the docker-compose expected name
        "${SSH_CMD[@]}" "$REMOTE_SERVER" "docker tag event-custom-data-code:latest event-custom-code-data-event-custom-data-code:latest"

        log_info "Starting containers on remote..."
        "${SSH_CMD[@]}" "$REMOTE_SERVER" "cd $REMOTE_PATH && docker compose up -d"
    else
        # Build and start on remote (original behavior)
        log_info "Building and starting on remote..."
        "${SSH_CMD[@]}" "$REMOTE_SERVER" "cd $REMOTE_PATH && docker compose build && docker compose up -d"
    fi

    if [[ $? -eq 0 ]]; then
        log_success "Remote deployment complete"

        if [[ "$SKIP_SYSTEMD" == false ]]; then
            # Install and enable the systemd timer (requires sudo on the remote host)
            log_info "Installing and enabling systemd timer..."
            if ! "${SSH_CMD[@]}" -t "$REMOTE_SERVER" "sudo install -m 0644 '$REMOTE_PATH/systemd/event-orgunit-custom-code.service' /etc/systemd/system/ && sudo install -m 0644 '$REMOTE_PATH/systemd/event-orgunit-custom-code.timer' /etc/systemd/system/ && sudo sed -i \"s|/opt/openhim-mediators/event-custom-data-code|$REMOTE_PATH|g\" /etc/systemd/system/event-orgunit-custom-code.service && sudo systemctl daemon-reload && sudo systemctl enable --now event-orgunit-custom-code.timer"; then
                log_error "Failed to install/enable the systemd timer (remote sudo is required)"
                exit 1
            fi
        else
            log_info "Skipping systemd timer installation (--skip-systemd)"
        fi

        # Verify container is running and timer is active
        log_info "Verifying container status..."
        "${SSH_CMD[@]}" "$REMOTE_SERVER" "cd $REMOTE_PATH && docker compose ps"

        if [[ "$SKIP_SYSTEMD" == false ]]; then
            log_info "Verifying timer status..."
            "${SSH_CMD[@]}" "$REMOTE_SERVER" "systemctl status event-orgunit-custom-code.timer"
        fi
    else
        log_error "Remote deployment failed"
        exit 1
    fi
fi

# Register mediator with OpenHIM if requested
if [[ "$REGISTER_MEDIATOR" == true ]]; then
    echo ""
    log_info "=== Registering mediator with OpenHIM ==="

    # Load OpenHIM credentials without executing .env as shell code.
    OPENHIM_URL=""
    ADMIN_USER=""
    ADMIN_PASS=""
    if [[ -f "$ENV_FILE" ]]; then
        OPENHIM_URL="$(read_env_value OPENHIM_ADMIN_URL "$ENV_FILE" || true)"
        ADMIN_USER="$(read_env_value OPENHIM_ADMIN_USER "$ENV_FILE" || true)"
        ADMIN_PASS="$(read_env_value OPENHIM_ADMIN_PASS "$ENV_FILE" || true)"
    fi

    OPENHIM_URL="${OPENHIM_URL:-https://165.211.23.6:8080}"
    OPENHIM_URL="${OPENHIM_URL%/}"
    ADMIN_USER="${ADMIN_USER:-minsantebunec@openhim.org}"

    if [[ "$OPENHIM_URL" == http://* ]]; then
        log_warning "OPENHIM_ADMIN_URL uses http://; OpenHIM's API is normally HTTPS."
        log_warning "If registration gets an empty reply, change it to https:// in $ENV_FILE."
    fi

    if [[ -z "$ADMIN_PASS" ]]; then
        log_error "OPENHIM_ADMIN_PASS is not set in $ENV_FILE"
        exit 1
    fi

    MEDIATOR_JSON="$MEDIATOR_DIR/event-orgunit-custom-code-mediator.json"
    if [[ ! -f "$MEDIATOR_JSON" ]]; then
        log_error "Mediator registration file not found: $MEDIATOR_JSON"
        exit 1
    fi

    if ! command -v curl &> /dev/null; then
        log_error "curl is required for OpenHIM registration"
        exit 1
    fi

    log_info "Registering mediator at $OPENHIM_URL/mediators..."

    # Check if jq is available
    if ! command -v jq &> /dev/null; then
        log_warning "jq not installed, output will not be formatted"
        JQ_CMD="cat"
    else
        JQ_CMD="jq ."
    fi

    RESPONSE_FILE="$(mktemp)"
    AUTH_FILE="$(mktemp)"
    COOKIE_JAR="$(mktemp)"
    HTTP_CODE="$(curl -k -sS -o "$RESPONSE_FILE" -w '%{http_code}' -X POST \
        -u "$ADMIN_USER:$ADMIN_PASS" \
        -H "Content-Type: application/json" \
        --data-binary "@$MEDIATOR_JSON" \
        "$OPENHIM_URL/mediators" || true)"

    if [[ "$HTTP_CODE" == "401" ]]; then
        log_info "Basic auth was rejected; trying OpenHIM local auth..."
        AUTH_CODE="$(ADMIN_USER="$ADMIN_USER" ADMIN_PASS="$ADMIN_PASS" python3 -c \
            'import json, os; print(json.dumps({"username": os.environ["ADMIN_USER"], "password": os.environ["ADMIN_PASS"]}))' \
            | curl -k -sS -c "$COOKIE_JAR" -o "$AUTH_FILE" -w '%{http_code}' -X POST \
                -H "Content-Type: application/json" \
                --data-binary @- \
                "$OPENHIM_URL/authenticate/local" || true)"

        if [[ "$AUTH_CODE" =~ ^2[0-9][0-9]$ ]]; then
            HTTP_CODE="$(curl -k -sS -b "$COOKIE_JAR" -o "$RESPONSE_FILE" -w '%{http_code}' -X POST \
                -H "Content-Type: application/json" \
                --data-binary "@$MEDIATOR_JSON" \
                "$OPENHIM_URL/mediators" || true)"
        else
            HTTP_CODE="$AUTH_CODE"
            cp "$AUTH_FILE" "$RESPONSE_FILE" 2>/dev/null || true
        fi
    fi

    rm -f "$AUTH_FILE" "$COOKIE_JAR"

    if [[ ! "$HTTP_CODE" =~ ^2[0-9][0-9]$ ]]; then
        log_error "OpenHIM mediator registration failed (HTTP ${HTTP_CODE:-unknown})"
        log_error "Check OPENHIM_ADMIN_USER is the OpenHIM admin email (not a client ID) and OPENHIM_ADMIN_PASS is correct."
        if [[ -s "$RESPONSE_FILE" ]]; then
            $JQ_CMD < "$RESPONSE_FILE" || cat "$RESPONSE_FILE"
        fi
        rm -f "$RESPONSE_FILE"
        exit 1
    fi

    $JQ_CMD < "$RESPONSE_FILE" || cat "$RESPONSE_FILE"
    rm -f "$RESPONSE_FILE"

    echo ""

    # If openfn deployment requested, also show openfn registration info
    if [[ "$DEPLOY_OPENFN" == true ]]; then
        log_info "OpenFN mediator deployment requested."
        log_info "To register with openfn, use the openfn CLI:"
        echo "  openfn deploy --server $OPENHIM_URL --user $ADMIN_USER"
        echo "  You will be prompted for the OpenHIM password."
        echo "  Or manually import: $REMOTE_PATH/openfn-job.example.yml"
    fi

    log_success "Mediator registration complete. Verify in OpenHIM console."
fi

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "Next steps:"
echo "  1. Verify container is running: docker compose ps"
echo "  2. Check logs: docker compose logs -f"
echo "  3. Verify mediator in OpenHIM console. HTTP routing requires the mediator to expose an HTTP endpoint."
if [[ "$DEPLOY_OPENFN" == true ]]; then
    echo "  4. For openfn: Import openfn-job.example.yml via openfn UI/CLI"
fi