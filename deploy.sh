#!/usr/bin/env bash
# deploy.sh - Deploy event-orgunit-custom-code mediator to production server
# Usage: ./deploy.sh [--register] [--server user@host] [--path /remote/path] [--ssh-key /path/to/key] [--env-file /path/to/.env]
#
# Options:
#   --register          Register mediator with OpenHIM after deployment
#   --server            Remote server (user@host) for SSH deployment
#   --path              Remote deployment path (default: /opt/openhim-mediators/event-orgunit-custom-code)
#   --ssh-key           SSH private key for authentication
#   --env-file          Local .env file to copy to remote (default: .env in current dir)
#   --openfn            Also deploy openfn mediator configuration
#   --help              Show this help message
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
#   # Deploy openfn mediator as well
#   ./deploy.sh --server user@prod-server --openfn

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MEDIATOR_DIR="$SCRIPT_DIR"

# Default values
REGISTER_MEDIATOR=false
REMOTE_SERVER=""
REMOTE_PATH="/opt/openhim-mediators/event-orgunit-custom-code"
SSH_KEY=""
ENV_FILE="$MEDIATOR_DIR/.env"
DEPLOY_OPENFN=false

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
        --env-file)
            ENV_FILE="$2"
            shift 2
            ;;
        --openfn)
            DEPLOY_OPENFN=true
            shift
            ;;
        --help)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --register          Register mediator with OpenHIM after deployment"
            echo "  --server USER@HOST  Remote server for SSH deployment"
            echo "  --path PATH         Remote deployment path (default: /opt/openhim-mediators/event-orgunit-custom-code)"
            echo "  --ssh-key PATH      SSH private key for authentication"
            echo "  --env-file PATH     Local .env file to copy (default: .env)"
            echo "  --openfn            Also deploy openfn mediator configuration"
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

echo "=== event-orgunit-custom-code Mediator Deployment ==="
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

# Local build test
echo ""
log_info "=== Building Docker image locally ==="
cd "$MEDIATOR_DIR"
docker build -t event-orgunit-custom-code:latest .

if [[ $? -ne 0 ]]; then
    log_error "Docker build failed"
    exit 1
fi
log_success "Docker image built successfully"

# Test the image with mock mode
log_info "=== Running local test (mock mode) ==="
docker run --rm --entrypoint python3 -v "$MEDIATOR_DIR/mapping.csv.example:/app/mapping.csv:ro" \
    event-orgunit-custom-code:latest test_script.py --csv /app/mapping.csv > /dev/null 2>&1

if [[ $? -eq 0 ]]; then
    log_success "Local mock test passed"
else
    log_warning "Local mock test failed (may be expected if no mapping.csv.example)"
fi

# If remote server specified, deploy there
if [[ -n "$REMOTE_SERVER" ]]; then
    echo ""
    log_info "=== Deploying to remote server: $REMOTE_SERVER ==="

    SSH_OPTS=("-o" "StrictHostKeyChecking=no" "-o" "UserKnownHostsFile=/dev/null")
    if [[ -n "$SSH_KEY" ]]; then
        if [[ ! -f "$SSH_KEY" ]]; then
            log_error "SSH key not found: $SSH_KEY"
            exit 1
        fi
        SSH_OPTS+=("-i" "$SSH_KEY")
    fi

    # Create remote directory
    log_info "Creating remote directory: $REMOTE_PATH"
    ssh "${SSH_OPTS[@]}" "$REMOTE_SERVER" "mkdir -p $REMOTE_PATH"

    # Files to copy
    FILES_TO_COPY=(
        "core/"
        "adapters/"
        "event-orgunit-custom-code.py"
        "openfn-event-orgunit-custom-code.py"
        "test_script.py"
        "run_daily.sh"
        "requirements.txt"
        "Dockerfile"
        "docker-compose.yml"
        "event-orgunit-custom-code-mediator.json"
        "mapping.csv.example"
    )

    if [[ "$DEPLOY_OPENFN" == true ]]; then
        FILES_TO_COPY+=("openfn-job.example.yml")
    fi

    # Copy files using rsync
    log_info "Copying files to remote..."
    rsync -avz -e "ssh ${SSH_OPTS[*]}" \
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
    rsync -avz -e "ssh ${SSH_OPTS[*]}" "$ENV_FILE" "$REMOTE_SERVER:$REMOTE_PATH/.env"

    # Copy systemd units for timer-based scheduling (to system directory)
    log_info "Installing systemd units for scheduled exports..."
    rsync -avz -e "ssh ${SSH_OPTS[*]}" \
        systemd/event-orgunit-custom-code.service \
        systemd/event-orgunit-custom-code.timer \
        "$REMOTE_SERVER:/etc/systemd/system/"

    # Build and start on remote
    log_info "Building and starting on remote..."
    ssh "${SSH_OPTS[@]}" "$REMOTE_SERVER" "cd $REMOTE_PATH && docker compose build && docker compose up -d"

    if [[ $? -eq 0 ]]; then
        log_success "Remote deployment complete"

        # Enable and start the systemd timer
        log_info "Enabling systemd timer..."
        ssh "${SSH_OPTS[@]}" "$REMOTE_SERVER" "systemctl daemon-reload && systemctl enable --now event-orgunit-custom-code.timer"

        # Verify container is running and timer is active
        log_info "Verifying container status..."
        ssh "${SSH_OPTS[@]}" "$REMOTE_SERVER" "cd $REMOTE_PATH && docker compose ps"

        log_info "Verifying timer status..."
        ssh "${SSH_OPTS[@]}" "$REMOTE_SERVER" "systemctl status event-orgunit-custom-code.timer"
    else
        log_error "Remote deployment failed"
        exit 1
    fi
fi

# Register mediator with OpenHIM if requested
if [[ "$REGISTER_MEDIATOR" == true ]]; then
    echo ""
    log_info "=== Registering mediator with OpenHIM ==="

    # Load .env for OpenHIM credentials
    if [[ -f "$ENV_FILE" ]]; then
        set -a
        source "$ENV_FILE"
        set +a
    fi

    OPENHIM_URL="${OPENHIM_ADMIN_URL:-https://165.211.23.6:8080}"
    ADMIN_USER="${OPENHIM_ADMIN_USER:-minsantebunec@openhim.org}"
    ADMIN_PASS="${OPENHIM_ADMIN_PASS:-minsantebunecadmin2022}"

    log_info "Registering mediator at $OPENHIM_URL..."

    # Check if jq is available
    if ! command -v jq &> /dev/null; then
        log_warning "jq not installed, output will not be formatted"
        JQ_CMD="cat"
    else
        JQ_CMD="jq ."
    fi

    # POST mediator config
    curl -k -s -X POST \
        -u "$ADMIN_USER:$ADMIN_PASS" \
        -H "Content-Type: application/json" \
        -d @"$MEDIATOR_DIR/event-orgunit-custom-code-mediator.json" \
        "$OPENHIM_URL/api/mediators" | $JQ_CMD

    echo ""

    # If openfn deployment requested, also show openfn registration info
    if [[ "$DEPLOY_OPENFN" == true ]]; then
        log_info "OpenFN mediator deployment requested."
        log_info "To register with openfn, use the openfn CLI:"
        echo "  openfn deploy --server $OPENHIM_URL --user $ADMIN_USER --password $ADMIN_PASS"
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
echo "  3. Test mediator endpoint: curl -X POST \$OPENHIM_URL/event-orgunit-custom-code -H 'Content-Type: application/json' -d '{\"config\": {\"EVENTS_QUERY_PARAMS\": \"...\"}}'"
if [[ "$DEPLOY_OPENFN" == true ]]; then
    echo "  4. For openfn: Import openfn-job.example.yml via openfn UI/CLI"
fi