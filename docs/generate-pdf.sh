#!/usr/bin/env bash
###############################################################################
# generate-pdf.sh — Générateur de rapports PDF pour la documentation DHIS2–SIGEC
#
# Utilisation :
#   ./docs/generate-pdf.sh [options]
#
# Options :
#   -t, --type TYPE       Type de rapport : full | admin | user | api
#                         (défaut : full)
#   -o, --output FICHIER  Fichier de sortie PDF
#   -T, --title TITRE     Titre du document
#   -A, --author AUTEUR   Auteur du document
#   -D, --date DATE       Date du document (format : JJ/MM/AAAA)
#   -l, --lang LANGUE     Langue (fr | en) — défaut : fr
#   -p, --pandoc ENGINE   Moteur PDF (xelatex | latex | pdflatex) — défaut : xelatex
#   -h, --help            Affiche cette aide
#
# Exemples :
#   ./docs/generate-pdf.sh -t full -o DHIS2-SIGEC_Documentation.pdf
#   ./docs/generate-pdf.sh -t admin -o guide-administrateur.pdf -A "Équipe IT"
#   ./docs/generate-pdf.sh -t user -l en -o user-manual.pdf
###############################################################################

set -euo pipefail

# --- Valeurs par défaut ------------------------------------------------------
REPORT_TYPE="full"
OUTPUT_FILE=""
TITLE="Documentation Technique — Interopérabilité DHIS2 (MINSANTE) ↔ SIGEC (BUNEC)"
SUBTITLE="Vital Strategies – Data for Health (D4H)"
AUTHOR="Kamdem Noubissi Lens Steve — IT Specialist"
DATE="$(date +'%d/%m/%Y')"
LANG="fr"
PANDOC_ENGINE="xelatex"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
DOCS_DIR="${PROJECT_DIR}/docs"

# --- Couleurs pour l'affichage ----------------------------------------------
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_success(){ echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERREUR]${NC} $*" >&2; }

# --- Aide -------------------------------------------------------------------
show_help() {
    cat <<EOF
Usage: $0 [options]

Génère un rapport PDF à partir des fichiers Markdown de documentation.

Options :
  -t, --type TYPE       Type de rapport : full | admin | user | api
                        (défaut : full)
  -o, --output FICHIER  Fichier de sortie PDF
  -T, --title TITRE     Titre du document
  -A, --author AUTEUR   Auteur du document
  -D, --date DATE       Date du document (format : JJ/MM/AAAA)
  -l, --lang LANGUE     Langue (fr | en) — défaut : fr
  -p, --pandoc ENGINE   Moteur PDF (xelatex | latex | pdflatex) — défaut : xelatex
  -h, --help            Affiche cette aide

Exemples :
  $0 -t full -o DHIS2-SIGEC_Documentation.pdf
  $0 -t admin -o guide-administrateur.pdf -A "Équipe IT"
  $0 -t user -l en -o user-manual.pdf
  $0 -t api -o reference-api.pdf -p pdflatex

Types de rapport disponibles :
  full   — Documentation complète (tous les fichiers MD)
  admin  — Guide administrateur (installation, opérations, SOPs)
  user   — Manuel utilisateur (présentation, systèmes clients, SOPs)
  api    — Référence API (uniquement le fichier api.md)
EOF
}

# --- Vérification des prérequis ---------------------------------------------
check_prerequisites() {
    if ! command -v pandoc &>/dev/null; then
        log_error "pandoc n'est pas installé. Veuillez l'installer d'abord."
        log_info "Installation sans sudo :"
        echo "  wget https://github.com/jgm/pandoc/releases/latest/download/pandoc-$(curl -s https://api.github.com/repos/jgm/pandoc/releases/latest | grep tag_name | cut -d '"' -f 4)-linux-amd64.tar.gz"
        echo "  tar -xvf pandoc-*-linux-amd64.tar.gz"
        echo "  cp pandoc-*/linux-amd64/pandoc ~/.local/bin/"
        echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
        exit 1
    fi

    # Vérifier que le moteur PDF demandé est disponible
    case "$PANDOC_ENGINE" in
        xelatex|latex|pdflatex)
            if ! command -v "$PANDOC_ENGINE" &>/dev/null; then
                log_warn "$PANDOC_ENGINE n'est pas trouvé, tentative avec pdflatex..."
                if command -v pdflatex &>/dev/null; then
                    PANDOC_ENGINE="pdflatex"
                else
                    log_error "Aucun moteur LaTeX trouvé. Installez texlive ou utilisez un autre moteur."
                    exit 1
                fi
            fi
            ;;
        *)
            log_error "Moteur PDF invalide : $PANDOC_ENGINE (choix : xelatex, latex, pdflatex)"
            exit 1
            ;;
    esac

    # Vérifier que le répertoire docs existe
    if [[ ! -d "$DOCS_DIR" ]]; then
        log_error "Répertoire docs introuvable : $DOCS_DIR"
        exit 1
    fi
}

# --- Sélection des fichiers selon le type de rapport ------------------------
select_files() {
    local type="$1"
    local files=""

    case "$type" in
        full)
            files=(
                "${DOCS_DIR}/overview.md"
                "${DOCS_DIR}/dhis2-sigec.md"
                "${DOCS_DIR}/openhim-core.md"
                "${DOCS_DIR}/openfn-etl.md"
                "${DOCS_DIR}/installation.md"
                "${DOCS_DIR}/api.md"
                "${DOCS_DIR}/operations.md"
                "${DOCS_DIR}/sops.md"
                "${DOCS_DIR}/monitoring.md"
                "${DOCS_DIR}/annexes.md"
            )
            ;;
        admin)
            files=(
                "${DOCS_DIR}/overview.md"
                "${DOCS_DIR}/installation.md"
                "${DOCS_DIR}/operations.md"
                "${DOCS_DIR}/sops.md"
                "${DOCS_DIR}/monitoring.md"
            )
            ;;
        user)
            files=(
                "${DOCS_DIR}/overview.md"
                "${DOCS_DIR}/dhis2-sigec.md"
                "${DOCS_DIR}/sops.md"
                "${DOCS_DIR}/monitoring.md"
            )
            ;;
        api)
            files=(
                "${DOCS_DIR}/api.md"
            )
            ;;
        *)
            log_error "Type de rapport invalide : $type (choix : full, admin, user, api)"
            exit 1
            ;;
    esac

    # Vérifier que tous les fichiers existent
    for f in "${files[@]}"; do
        if [[ ! -f "$f" ]]; then
            log_error "Fichier introuvable : $f"
            exit 1
        fi
    done

    echo "${files[*]}"
}

# --- Génération du nom de fichier par défaut --------------------------------
default_output() {
    local type="$1"
    case "$type" in
        full)   echo "DHIS2-SIGEC_Documentation_Complète.pdf" ;;
        admin)  echo "Guide_Administrateur_DHIS2-SIGEC.pdf" ;;
        user)   echo "Manuel_Utilisateur_DHIS2-SIGEC.pdf" ;;
        api)    echo "Reference_API_Mediator.pdf" ;;
        *)      echo "documentation.pdf" ;;
    esac
}

# --- Analyse des arguments --------------------------------------------------
parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -t|--type)
                REPORT_TYPE="$2"
                shift 2
                ;;
            -o|--output)
                OUTPUT_FILE="$2"
                shift 2
                ;;
            -T|--title)
                TITLE="$2"
                shift 2
                ;;
            -A|--author)
                AUTHOR="$2"
                shift 2
                ;;
            -D|--date)
                DATE="$2"
                shift 2
                ;;
            -l|--lang)
                LANG="$2"
                shift 2
                ;;
            -p|--pandoc)
                PANDOC_ENGINE="$2"
                shift 2
                ;;
            -h|--help)
                show_help
                exit 0
                ;;
            *)
                log_error "Option inconnue : $1"
                log_info "Utilisez -h ou --help pour l'aide."
                exit 1
                ;;
        esac
    done

    # Définir le fichier de sortie par défaut si non spécifié
    if [[ -z "$OUTPUT_FILE" ]]; then
        OUTPUT_FILE="$(default_output "$REPORT_TYPE")"
    fi
}

# --- Génération du PDF ------------------------------------------------------
generate_pdf() {
    local files="$1"
    local output="$2"

    log_info "Génération du PDF : $output"
    log_info "Type de rapport : $REPORT_TYPE"
    log_info "Moteur PDF : $PANDOC_ENGINE"
    log_info "Langue : $LANG"
    echo ""

    # Construire la commande pandoc
    local cmd=(
        pandoc
        $files
        -o "$output"
        --from markdown
        --to pdf
        --table-of-contents
        --pdf-engine="$PANDOC_ENGINE"
        --variable title="$TITLE"
        --variable subtitle="$SUBTITLE"
        --variable author="$AUTHOR"
        --variable date="$DATE"
        --variable geometry:margin=1in
        --variable fontsize=11pt
        --variable lang="${LANG}-FR"
    )

    # Afficher la commande (pour débogage)
    log_info "Exécution : pandoc ${#files[@]} fichiers → $output"
    echo ""

    # Exécuter
    if "${cmd[@]}"; then
        log_success "PDF généré avec succès : $output"
        if [[ -f "$output" ]]; then
            local size
            size=$(du -h "$output" | cut -f1)
            log_info "Taille : $size"
            log_info "Chemin : $(realpath "$output")"
        fi
    else
        log_error "Échec de la génération du PDF."
        exit 1
    fi
}

# --- Point d'entrée ---------------------------------------------------------
main() {
    parse_args "$@"
    check_prerequisites
    local files
    files=$(select_files "$REPORT_TYPE")
    generate_pdf "$files" "$OUTPUT_FILE"
}

main "$@"
