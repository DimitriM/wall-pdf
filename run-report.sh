#!/usr/bin/env bash
# Build the Docker image (if needed) and generate the charging report PDF.
#
# Usage:
#   WALLBOX_USER=you@example.com ./run-report.sh             # asks for the password, settings below
#   WALLBOX_USER=you@example.com ./run-report.sh 11          # report on November
#   WALLBOX_USER=you@example.com ./run-report.sh 12 2025     # report on December 2025
#   WALLBOX_USER=you@example.com ./run-report.sh 10 2026 3   # one report on October to December 2026
#
# The Wallbox login comes from the WALLBOX_USER and WALLBOX_PASSWORD environment variables.
# If WALLBOX_PASSWORD is not set, the script asks for it (without showing what you type).
#
# The PDF is saved to ./reports, or to the folder in OUTPUT_DIR if set.
set -euo pipefail

# ---- Settings ---------------------------------------------------------------

# (First) month to report on, 1-12 (required, overridden by the 1st argument)
REPORT_MONTH="11"

# Year of REPORT_MONTH; empty means the current year (overridden by the 2nd argument)
REPORT_YEAR=""

# Number of consecutive months in one report, starting at REPORT_MONTH (overridden by the 3rd argument)
# e.g. REPORT_MONTH=10 with REPORT_MONTH_COUNT=3 reports on October to December
REPORT_MONTH_COUNT="1"

# CREG region: Vlaanderen, Brussel or Wallonië
REPORT_REGION="Vlaanderen"
# -----------------------------------------------------------------------------

REPORT_MONTH="${1:-$REPORT_MONTH}"
REPORT_YEAR="${2:-$REPORT_YEAR}"
REPORT_MONTH_COUNT="${3:-$REPORT_MONTH_COUNT}"

OUTPUT_DIR="${OUTPUT_DIR:-reports}"
IMAGE="wall-pdf"

# Wallbox login from the environment; ask for the password if it isn't set
if [[ -z "${WALLBOX_USER:-}" ]]; then
    echo "Set WALLBOX_USER to your Wallbox account email, e.g.:" >&2
    echo "    WALLBOX_USER=you@example.com $0 $*" >&2
    exit 1
fi
if [[ -z "${WALLBOX_PASSWORD:-}" ]]; then
    read -rsp "Wallbox password for $WALLBOX_USER: " WALLBOX_PASSWORD
    echo
fi
# Exported and passed to Docker by name only, so the password doesn't appear in the process list
export WALLBOX_USER WALLBOX_PASSWORD

cd "$(dirname "$0")"

echo "Building image..."
docker build --quiet --tag "$IMAGE" . >/dev/null

mkdir -p "$OUTPUT_DIR"

# Run as the current user so the PDF is owned by you, not root
docker run --rm \
    -e WALLBOX_USER \
    -e WALLBOX_PASSWORD \
    -e REPORT_MONTH="$REPORT_MONTH" \
    -e REPORT_YEAR="$REPORT_YEAR" \
    -e REPORT_MONTH_COUNT="$REPORT_MONTH_COUNT" \
    -e REPORT_REGION="$REPORT_REGION" \
    --user "$(id -u):$(id -g)" \
    --volume "$(cd "$OUTPUT_DIR" && pwd):/reports" \
    "$IMAGE" python /app/main.py
