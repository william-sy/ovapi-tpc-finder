# OVAPI Data Scraper

Python script to scrape v0.ovapi.nl and generate SQLite database + JSON files for the web interface.

## Requirements

- Python 3.7+
- No external dependencies (uses stdlib only)

## Usage

### Basic Usage

```bash
python3 scrape_ovapi.py
```

This will:
1. Create `./data/` directory
2. Scrape stop areas and timing points
3. Scrape all transport lines (~250MB download)
4. Generate SQLite database
5. Export JSON files for web interface

### Skip Lines (Faster)

To skip the large lines download:

```bash
python3 scrape_ovapi.py --skip-lines
```

This is faster but won't include line information in the database.

### Custom Output Directory

```bash
python3 scrape_ovapi.py --output-dir /path/to/output
```

## Output Files

### SQLite Database: `ovapi.db`

Tables:
- `stop_areas` - Stop area codes with metadata
- `stops` - Individual timing points
- `lines` - Transport lines
- `line_stops` - Junction table (line-to-stop relationships)
- `metadata` - Scrape metadata (timestamp, version)

### JSON Files

- `cities.json` - List of cities with stop counts
- `stops_by_city.json` - All stops organized by city
- `lines_by_operator.json` - All lines organized by operator

## Performance

- **With lines**: ~5-10 minutes, ~250MB download
- **Without lines** (`--skip-lines`): ~2-3 minutes, ~20MB download

Rate limiting is built-in (1 second delay per 10 requests).

## Database Schema

```sql
-- Stop areas (groups)
CREATE TABLE stop_areas (
    stop_area_code TEXT PRIMARY KEY,
    timing_point_town TEXT,
    timing_point_name TEXT,
    latitude REAL,
    longitude REAL
);

-- Individual timing points
CREATE TABLE stops (
    timing_point_code TEXT PRIMARY KEY,
    timing_point_name TEXT NOT NULL,
    timing_point_town TEXT NOT NULL,
    stop_area_code TEXT,
    latitude REAL,
    longitude REAL,
    search_text TEXT,
    FOREIGN KEY (stop_area_code) REFERENCES stop_areas(stop_area_code)
);

-- Transport lines
CREATE TABLE lines (
    line_id TEXT PRIMARY KEY,
    line_public_number TEXT,
    line_planning_number TEXT,
    line_name TEXT,
    line_direction INTEGER,
    transport_type TEXT,
    data_owner_code TEXT,
    destination_name TEXT,
    destination_code TEXT,
    wheelchair_accessible TEXT
);

-- Line-to-stop relationships
CREATE TABLE line_stops (
    line_id TEXT,
    timing_point_code TEXT,
    observed_at TEXT,
    PRIMARY KEY (line_id, timing_point_code)
);
```

## Example Queries

```sql
-- Find all stops in Amsterdam
SELECT * FROM stops 
WHERE timing_point_town = 'Amsterdam'
ORDER BY timing_point_name;

-- Search stops by name
SELECT * FROM stops 
WHERE search_text LIKE '%centraal%'
LIMIT 20;

-- Get all bus lines operated by GVB
SELECT * FROM lines 
WHERE transport_type = 'BUS' 
AND data_owner_code = 'GVB';

-- Count stops per city
SELECT timing_point_town, COUNT(*) as count
FROM stops
GROUP BY timing_point_town
ORDER BY count DESC
LIMIT 10;
```

## Automation

### Manual Updates

Run the scraper periodically to keep data fresh:

```bash
# Daily cron job
0 2 * * * cd /path/to/ovapi/scripts && python3 scrape_ovapi.py --output-dir ../data
```

### GitHub Actions

See `.github/workflows/update-data.yml` for automated updates.

## Troubleshooting

### "Connection timeout"

The API might be slow or rate-limiting. The script will retry automatically.

### "No data received"

Check if v0.ovapi.nl is accessible:

```bash
curl -I http://v0.ovapi.nl/stopareacode/
```

### Large memory usage

The `/line/` endpoint returns ~250MB of data. Use `--skip-lines` if you don't need line information.

## API Endpoints Used

- `/stopareacode/` - All stop area codes
- `/stopareacode/{code}` - Detailed stop area data
- `/line/` - All transport lines (optional)

See `../api-docs/README.md` for full API documentation.

## Contributing

Improvements welcome! Some ideas:

- Parallel requests for faster scraping
- Incremental updates (only changed data)
- Better error handling and retry logic
- Progress bar with `tqdm`
- Line-to-stop discovery from real-time data
