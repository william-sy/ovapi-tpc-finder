# OVAPI TPC Finder

A comprehensive tool for discovering and searching Timing Point Codes (TPCs) for Dutch public transport stops. Built for the [Home Assistant OVAPI Integration](https://github.com/william-sy/ovapi).

## Features

- 🔍 **Search 53,000+ stops** across the Netherlands
- 🚌 **Multi-source data** from v0.ovapi.nl API and CHB registry
- 🎯 **Filter by line number** to find specific routes
- 👥 **Pair detection** for bidirectional stops
- 📋 **Multi-select & CSV export** for bulk configuration
- 🌐 **Clean web interface** for easy TPC lookup
- 🗄️ **SQLite database** for offline searching

## What is a TPC?

A Timing Point Code (TPC) is an 8-digit identifier for a specific public transport stop/platform in the Netherlands. Examples:
- `30001953` - Amsterdam Centraal (platform 1)

TPCs are used by the OVAPI system to provide real-time departure information.

## Quick Start

### Prerequisites

- Python 3.7+
- ~2GB disk space for data
- Internet connection for initial data download

### Installation

```bash
# Clone or download this directory
cd ovapi-tpc-finder

# Optional: Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# No dependencies needed - uses Python stdlib only!
```

### Usage

```bash
# Full import (recommended first time)
./run.sh import

# Or step-by-step:
./run.sh scrape      # Scrape OVAPI API
./run.sh import-chb  # Import CHB registry data
./run.sh export      # Generate JSON files

# Start web interface
./run.sh serve
# Open http://localhost:8000/site/

# Clean up downloaded source files (keeps database & JSON)
./run.sh cleanup
```

## Project Structure

```
ovapi-tpc-finder/
├── data/                          # Generated data (not in git)
│   ├── ovapi.db                  # SQLite database (53k stops)
│   ├── cities.json               # City index
│   ├── stops_by_city.json        # Stops grouped by city
│   └── lines_by_stop.json        # Line relationships
│
├── scripts/                       # Data collection scripts
│   ├── scrape_ovapi.py           # Scrape v0.ovapi.nl API
│   ├── import_chb_xml.py         # Import CHB registry stops
│   ├── download_sources.py       # Download source data files
│   ├── analyze_data.py           # Data quality analysis
│   └── add_missing_stop.py       # Manual stop addition helper
│
├── site/                          # Web interface
│   ├── index.html                # Main search page
│   ├── app.js                    # Search logic
│   └── style.css                 # Styling
│
└── run.sh                         # Convenience CLI
```

## Data Sources

1. **v0.ovapi.nl API** - Real-time and scheduled transit data
   - Stop areas and timing points
   - Line information and relationships
   - Real-time departure data

2. **CHB Registry** - Official stop registry from data.ndovloket.nl
   - Complete stop database (~53k stops)
   - Official stop names and locations
   - Status information (active/out-of-use)

3. **Manual Supplements** - For edge cases
   - `data/supplements/missing_stops.json`
   - Manually curated stops not in automated sources

## Web Interface Features

### Search & Filter
- **City search** with autocomplete
- **Stop name** search
- **Line number** filter (e.g., filter to see only line 4 stops)

### Selection Tools
- **Select All / Deselect All** - Bulk selection
- **Pair Mode** - Click paired stops (same name) to copy both TPCs
- **Copy Selected** - Export multiple TPCs as CSV format
- **Hover highlighting** - Shows stop pairs in orange

### Stop Information
Each stop card displays:
- Stop name and timing point code (TPC)
- Stop area code
- Coordinates (latitude/longitude)
- Operator and user stop code
- Lines serving this stop
- Real-time data availability

## Command Reference

### run.sh Commands

```bash
./run.sh scrape          # Scrape OVAPI API for stops and lines
./run.sh import-chb      # Import stops from CHB XML registry
./run.sh export          # Export database to JSON files
./run.sh import          # Full import (scrape + CHB + export)
./run.sh serve           # Start web server (port 8000)
./run.sh analyze         # Analyze data quality
./run.sh cleanup         # Remove source files, keep database/JSON
./run.sh clean           # Remove ALL generated data
```

### Advanced Options

```bash
# Scraping options
python3 scripts/scrape_ovapi.py --skip-lines      # Skip 250MB line data
python3 scripts/scrape_ovapi.py --reset           # Drop database and start fresh
python3 scripts/scrape_ovapi.py --only-tpc        # Only scrape TPC real-time data
python3 scripts/scrape_ovapi.py --export-only     # Just export to JSON

# CHB import options
python3 scripts/import_chb_xml.py --dry-run       # Preview what would be imported
python3 scripts/import_chb_xml.py --cleanup       # Remove XML after import

# Analysis
python3 scripts/analyze_data.py                   # Compare with GTFS, show gaps
python3 scripts/analyze_data.py --limit 50        # Show more problematic stops

# Manual stop addition
python3 scripts/add_missing_stop.py 12345678 --town Amsterdam
```

## Database Schema

### stops
- `timing_point_code` (PK) - 8-digit TPC
- `timing_point_name` - Stop name
- `timing_point_town` - City/town
- `stop_area_code` - Area code (if available)
- `latitude`, `longitude` - Coordinates
- `search_text` - Full-text search index
- `data_owner_code` - Operator/source
- `user_stop_code` - Alternative stop code
- `has_realtime_data` - Real-time availability

### lines
- `line_id` (PK)
- `line_public_number` - Line number (e.g., "4")
- `line_name` - Line name
- `transport_type` - bus/tram/train/metro/ferry
- `destination_name` - Final destination
- `data_owner_code` - Operator

### line_stops
- Links lines to stops with observation timestamps

## Development

### Adding Custom Data

Create `data/supplements/missing_stops.json`:
```json
{
  "stops": [
    {
      "timing_point_code": "12345678",
      "timing_point_name": "Example Stop",
      "timing_point_town": "Amsterdam",
      "latitude": 52.3676,
      "longitude": 4.9041,
      "notes": "Manually added for testing"
    }
  ]
}
```

Supplements are loaded automatically during export.

### Rate Limiting

The scraper implements rate limiting (1 second per 10 requests) to be respectful to the v0.ovapi.nl API. Full scrapes take ~10-15 minutes.

### Incremental Updates

The scraper supports incremental mode - it won't re-fetch data that's already been processed. Use `--no-incremental` to force a full refresh.

## Troubleshooting

### "No stops found for city"
- Run `./run.sh import` to populate the database
- Check that JSON files exist in `data/`

### "Line filter not working"
- Ensure you've run the full scrape (not just CHB import)
- CHB stops don't have line relationships until scraped from API

### "Missing coordinates"
- CHB data uses RD (Rijksdriehoek) coordinates, not lat/lon
- Run OVAPI scrape to get WGS84 coordinates

### "Database locked"
- Stop any running scrapers
- Close web interface
- Delete `data/ovapi.db-journal` if it exists

## Performance

- **Initial import**: ~15 minutes (with 250MB line data)
- **CHB import**: ~2-3 minutes (53k stops)
- **Database size**: ~10MB (53k stops + lines)
- **JSON exports**: ~5MB total
- **Web interface**: Instant search (client-side)

## License

MIT License - See main repository for details

## Contributing

This tool is part of the [OVAPI Home Assistant Integration](https://github.com/william-sy/ovapi) project. Contributions welcome!

## Links

- [OVAPI Website](http://v0.ovapi.nl)
- [CHB Data Portal](https://data.ndovloket.nl)
- [Home Assistant Integration](https://github.com/william-sy/ovapi)
