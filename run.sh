#!/usr/bin/env bash
#
# OVAPI Project Helper Script
#
# Convenient commands for working with the OVAPI stop finder project

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"
DATA_DIR="$PROJECT_ROOT/data"
SITE_DIR="$PROJECT_ROOT/site"
SCRIPTS_DIR="$PROJECT_ROOT/scripts"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

print_header() {
    echo -e "${BLUE}=================================================${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}=================================================${NC}"
}

print_success() {
    echo -e "${GREEN}✓ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠ $1${NC}"
}

print_error() {
    echo -e "${RED}✗ $1${NC}"
}

cmd_download() {
    print_header "Downloading Source Data"
    
    cd "$SCRIPTS_DIR"
    python3 download_sources.py --data-dir "$DATA_DIR" "$@"
    
    print_success "Source data downloaded"
}

cmd_scrape() {
    print_header "Scraping OVAPI Data"
    
    cd "$SCRIPTS_DIR"
    python3 scrape_ovapi.py --output-dir "$DATA_DIR" "$@"
    
    print_success "Data scraping complete!"
    echo ""
    echo "Output files:"
    ls -lh "$DATA_DIR"
}

cmd_serve() {
    print_header "Starting Local Web Server"
    
    if [[ ! -f "$DATA_DIR/cities.json" ]]; then
        print_error "Data files not found. Run './run.sh scrape' first."
        exit 1
    fi
    
    cd "$PROJECT_ROOT"
    echo ""
    echo -e "${GREEN}Server running at: ${BLUE}http://localhost:8000/site/${NC}"
    echo -e "${YELLOW}Press Ctrl+C to stop${NC}"
    echo ""
    
    python3 -m http.server 8000
}

cmd_check() {
    print_header "Checking Project Status"
    
    echo "Python version:"
    python3 --version
    echo ""
    
    echo "Project structure:"
    tree -L 2 -I '__pycache__|*.pyc' "$PROJECT_ROOT" 2>/dev/null || find "$PROJECT_ROOT" -maxdepth 2 -type d
    echo ""
    
    if [[ -f "$DATA_DIR/ovapi.db" ]]; then
        print_success "Database exists: $DATA_DIR/ovapi.db"
        
        echo ""
        echo "Database stats:"
        sqlite3 "$DATA_DIR/ovapi.db" <<EOF
SELECT 'Stop Areas: ' || COUNT(*) FROM stop_areas;
SELECT 'Timing Points: ' || COUNT(*) FROM stops;
SELECT 'Lines: ' || COUNT(*) FROM lines;
SELECT 'Last Scrape: ' || value FROM metadata WHERE key='last_scrape';
EOF
    else
        print_warning "Database not found. Run './run.sh scrape' to create it."
    fi
    
    echo ""
    
    if [[ -f "$DATA_DIR/cities.json" ]]; then
        local city_count=$(python3 -c "import json; print(len(json.load(open('$DATA_DIR/cities.json'))))")
        print_success "JSON files exist ($city_count cities)"
    else
        print_warning "JSON files not found. Run './run.sh scrape' to create them."
    fi
}

cmd_query() {
    print_header "Interactive Database Query"
    
    if [[ ! -f "$DATA_DIR/ovapi.db" ]]; then
        print_error "Database not found. Run './run.sh scrape' first."
        exit 1
    fi
    
    echo "Opening SQLite interactive shell..."
    echo "Useful queries:"
    echo "  SELECT * FROM stops WHERE timing_point_town = 'Amsterdam' LIMIT 10;"
    echo "  SELECT timing_point_town, COUNT(*) FROM stops GROUP BY timing_point_town;"
    echo "  .tables"
    echo "  .schema stops"
    echo ""
    
    sqlite3 "$DATA_DIR/ovapi.db"
}

cmd_import_chb() {
    print_header "Importing CHB Registry Data"
    
    cd "$SCRIPTS_DIR"
    python3 import_chb_xml.py --db "$DATA_DIR/ovapi.db" --cleanup
    
    print_success "CHB data imported and source files cleaned up"
}

cmd_export() {
    print_header "Exporting JSON Files"
    
    cd "$SCRIPTS_DIR"
    python3 scrape_ovapi.py --output-dir "$DATA_DIR" --export-only
    
    print_success "JSON files exported"
}

cmd_import() {
    print_header "Full Data Import"
    
    echo "Step 1: Scraping OVAPI API..."
    cmd_scrape
    
    echo ""
    echo "Step 2: Importing CHB registry..."
    cmd_import_chb
    
    echo ""
    echo "Step 3: Exporting JSON files..."
    cmd_export
    
    print_success "Full import complete!"
}

cmd_cleanup() {
    print_header "Cleaning Up Source Files"
    
    cd "$SCRIPTS_DIR"
    python3 download_sources.py --data-dir "$DATA_DIR" --cleanup
    
    print_success "Source files removed (database and JSON files preserved)"
}

cmd_analyze() {
    print_header "Analyzing Data Quality"
    
    cd "$SCRIPTS_DIR"
    python3 analyze_data.py --db "$DATA_DIR/ovapi.db"
    
    print_success "Analysis complete"
}

cmd_clean() {
    print_header "Cleaning ALL Generated Files"
    
    if [[ -d "$DATA_DIR" ]]; then
        echo "Removing $DATA_DIR..."
        rm -rf "$DATA_DIR"
        print_success "Data directory removed"
    else
        print_warning "Data directory doesn't exist"
    fi
}

cmd_update() {
    print_header "Updating Data (Quick Scrape)"
    
    cd "$SCRIPTS_DIR"
    python3 scrape_ovapi.py --output-dir "$DATA_DIR" --skip-lines
    
    print_success "Data updated (without lines)"
}

cmd_help() {
    echo "OVAPI TPC Finder - Helper Script"
    echo ""
    echo "Usage: $0 <command> [options]"
    echo ""
    echo "Data Collection:"
    echo "  download                Download source data (CHB XML)"
    echo "  scrape [--skip-lines]   Scrape OVAPI API for stops and lines"
    echo "  import-chb              Import CHB registry stops"
    echo "  export                  Export database to JSON files"
    echo "  import                  Full import (scrape + CHB + export)"
    echo ""
    echo "Maintenance:"
    echo "  cleanup                 Remove source files (keep DB and JSON)"
    echo "  clean                   Remove ALL generated data"
    echo "  analyze                 Analyze data quality and gaps"
    echo ""
    echo "Usage:"
    echo "  serve                   Start local web server (port 8000)"
    echo "  check                   Check project status and data"
    echo "  query                   Open interactive database shell"
    echo ""
    echo "Examples:"
    echo "  $0 import              # Full import (recommended first time)"
    echo "  $0 serve               # Start web interface"
    echo "  $0 cleanup             # Remove downloaded XML files"
    echo "  $0 analyze             # Check data quality"
    echo ""
}

# Main command dispatcher
case "${1:-help}" in
    download)
        cmd_download "${@:2}"
        ;;
    scrape)
        cmd_scrape "${@:2}"
        ;;
    import-chb)
        cmd_import_chb
        ;;
    export)
        cmd_export
        ;;
    import)
        cmd_import
        ;;
    cleanup)
        cmd_cleanup
        ;;
    analyze)
        cmd_analyze
        ;;
    serve)
        cmd_serve
        ;;
    check)
        cmd_check
        ;;
    query)
        cmd_query
        ;;
    update)
        cmd_update
        ;;
    clean)
        cmd_clean
        ;;
    help|--help|-h)
        cmd_help
        ;;
    *)
        print_error "Unknown command: $1"
        echo ""
        cmd_help
        exit 1
        ;;
esac
