# OVAPI Ecosystem - Complete Setup

This repository now includes a comprehensive ecosystem for working with v0.ovapi.nl data:

## 📁 Project Structure

```
ovapi/
├── api-docs/              # Complete API documentation
│   └── README.md          # Endpoints, schemas, examples
├── custom_components/     # Home Assistant integration
│   └── ovapi/            
├── scripts/               # Data scraping tools
│   ├── scrape_ovapi.py   # Main scraper script
│   └── README.md         # Scraper documentation
├── site/                  # Static web interface
│   ├── index.html        # Search interface
│   ├── style.css         # Styling
│   ├── app.js            # JavaScript logic
│   └── README.md         # Web interface docs
├── data/                  # Generated data (not in git)
│   ├── ovapi.db          # SQLite database
│   ├── cities.json       # City index
│   ├── stops_by_city.json # Stop data
│   └── lines_by_operator.json # Line data
└── run.sh                 # Helper script
```

## 🚀 Quick Start

### 1. Scrape Data

```bash
# Fast scrape (without lines, ~2-3 minutes)
./run.sh scrape --skip-lines

# Full scrape (with lines, ~5-10 minutes, 250MB)
./run.sh scrape
```

### 2. Launch Web Interface

```bash
./run.sh serve
```

Open http://localhost:8000 to search for timing point codes.

### 3. Check Status

```bash
./run.sh check
```

## 📚 Documentation

- **[API Documentation](api-docs/README.md)** - Complete v0.ovapi.nl API reference
- **[Scraper Docs](scripts/README.md)** - How to use the data scraper
- **[Web Interface](site/README.md)** - Static site documentation
- **[Integration](custom_components/ovapi/)** - Home Assistant integration

## 🔧 Available Commands

```bash
./run.sh scrape [--skip-lines]   # Scrape OVAPI data
./run.sh serve                   # Start local web server
./run.sh check                   # Check project status
./run.sh query                   # Interactive database shell
./run.sh update                  # Quick data update
./run.sh clean                   # Remove generated files
./run.sh help                    # Show help
```

## 🎯 Use Cases

### For Users

1. **Find Timing Point Codes**: Use the web interface to search for stops
2. **Setup Integration**: Copy TPCs directly into Home Assistant
3. **Explore Data**: Browse all stops and lines in your city

### For Developers

1. **Query Database**: SQLite database with searchable stop/line data
2. **Build Tools**: JSON exports for custom applications
3. **API Reference**: Complete documentation of v0.ovapi.nl

## 📊 Database Schema

The SQLite database includes:

- **stop_areas** - Stop area groupings
- **stops** - Individual timing points (searchable)
- **lines** - Transport lines with metadata
- **line_stops** - Line-to-stop relationships
- **metadata** - Scrape timestamps

Example queries:

```sql
-- Find stops in Amsterdam
SELECT * FROM stops WHERE timing_point_town = 'Amsterdam';

-- Search by name
SELECT * FROM stops WHERE search_text LIKE '%centraal%';

-- Count stops per city
SELECT timing_point_town, COUNT(*) FROM stops 
GROUP BY timing_point_town ORDER BY COUNT(*) DESC;
```

## 🌐 Web Interface Features

- 🔍 Search by city and stop name
- 📋 One-click copy of timing point codes
- 📍 Coordinates for each stop
- 📱 Mobile-responsive design
- ⚡ Static (no server needed for production)

## 🤖 Automation

### Manual Updates

```bash
# Update data weekly
./run.sh update
```

### GitHub Actions (Optional)

Create `.github/workflows/update-data.yml`:

```yaml
name: Update OVAPI Data

on:
  schedule:
    - cron: '0 2 * * 0'  # Weekly on Sunday at 2 AM
  workflow_dispatch:      # Manual trigger

jobs:
  update:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.x'
      - name: Scrape data
        run: |
          cd scripts
          python3 scrape_ovapi.py --output-dir ../data --skip-lines
      - name: Commit changes
        run: |
          git config user.name "GitHub Actions"
          git config user.email "actions@github.com"
          git add data/
          git commit -m "Update OVAPI data" || echo "No changes"
          git push
```

## 🔗 Resources

- **OVAPI Website**: http://v0.ovapi.nl
- **Home Assistant**: https://www.home-assistant.io
- **GitHub Repo**: https://github.com/william-sy/ovapi

## 📝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

Areas for contribution:
- Additional API endpoints
- Better line-to-stop discovery
- UI improvements
- Performance optimizations
- Documentation improvements

## ⚖️ License

See [LICENSE](LICENSE) file.

## 🙏 Acknowledgments

- v0.ovapi.nl for providing the public transport API
- Dutch public transport operators for the data
- Home Assistant community

---

**Ready to get started?** Run `./run.sh scrape --skip-lines` then `./run.sh serve`! 🚀
