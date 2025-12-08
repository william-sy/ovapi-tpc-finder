#!/usr/bin/env python3
"""
OVAPI Data Scraper

Scrapes v0.ovapi.nl endpoints and generates:
1. SQLite database with stops, lines, and relationships
2. JSON files for web interface
3. Search index for quick lookups

Usage:
    python3 scrape_ovapi.py [--output-dir ./data] [--skip-lines]
"""

import argparse
import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote


class OVAPIScraper:
    """Scraper for v0.ovapi.nl API endpoints"""
    
    BASE_URL = "http://v0.ovapi.nl"
    
    @staticmethod
    def normalize_town_name(town: str) -> str:
        """Normalize town names to consistent capitalization"""
        if not town:
            return town
        # Use title case but preserve special cases like 's-Hertogenbosch
        # First apply title case
        normalized = town.title()
        # Fix common patterns
        normalized = normalized.replace("'S-", "'s-")
        return normalized
    
    def __init__(self, output_dir: Path, batch_size: int = 1):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        self.db_path = self.output_dir / "ovapi.db"
        self.conn = None
        self.cursor = None
        self.batch_size = batch_size
        
    def fetch_json(self, endpoint: str, silent_404: bool = False, silent: bool = False) -> Dict[str, Any]:
        """Fetch JSON from API endpoint with error handling"""
        url = f"{self.BASE_URL}{endpoint}"
        
        if not silent:
            print(f"Fetching {url}...")
        
        try:
            with urlopen(url, timeout=60) as response:
                data = json.loads(response.read().decode('utf-8'))
                return data
        except HTTPError as e:
            if e.code == 404 and silent_404:
                # Silently skip 404s for stops that don't exist
                return {}
            print(f"Error fetching {url}: {e}")
            return {}
        except URLError as e:
            print(f"Error fetching {url}: {e}")
            return {}
        except json.JSONDecodeError as e:
            print(f"Error decoding JSON from {url}: {e}")
            return {}
    
    def init_database(self, reset=False):
        """Initialize SQLite database with schema"""
        print(f"Initializing database at {self.db_path}...")
        
        self.conn = sqlite3.connect(self.db_path)
        self.cursor = self.conn.cursor()
        
        # Only drop tables if reset is requested
        if reset:
            print("Resetting database (dropping all tables)...")
            self.cursor.execute("DROP TABLE IF EXISTS line_stops")
            self.cursor.execute("DROP TABLE IF EXISTS stops")
            self.cursor.execute("DROP TABLE IF EXISTS lines")
            self.cursor.execute("DROP TABLE IF EXISTS stop_areas")
            self.cursor.execute("DROP TABLE IF EXISTS metadata")
        
        # Stop areas (groups of related stops)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS stop_areas (
                stop_area_code TEXT PRIMARY KEY,
                timing_point_town TEXT,
                timing_point_name TEXT,
                latitude REAL,
                longitude REAL
            )
        """)
        
        # Individual stops/timing points
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS stops (
                timing_point_code TEXT PRIMARY KEY,
                timing_point_name TEXT NOT NULL,
                timing_point_town TEXT NOT NULL,
                stop_area_code TEXT,
                latitude REAL,
                longitude REAL,
                search_text TEXT,
                data_owner_code TEXT,
                user_stop_code TEXT,
                has_realtime_data INTEGER DEFAULT 0,
                FOREIGN KEY (stop_area_code) REFERENCES stop_areas(stop_area_code)
            )
        """)
        
        # Transport lines
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS lines (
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
            )
        """)
        
        # Junction table: which stops are on which lines
        # (We'll populate this opportunistically from real-time data)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS line_stops (
                line_id TEXT,
                timing_point_code TEXT,
                observed_at TEXT,
                PRIMARY KEY (line_id, timing_point_code),
                FOREIGN KEY (line_id) REFERENCES lines(line_id),
                FOREIGN KEY (timing_point_code) REFERENCES stops(timing_point_code)
            )
        """)
        
        # Metadata about the scrape
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        
        # Create indexes for searching
        self.cursor.execute("CREATE INDEX IF NOT EXISTS idx_stops_search ON stops(search_text)")
        self.cursor.execute("CREATE INDEX IF NOT EXISTS idx_stops_town ON stops(timing_point_town)")
        self.cursor.execute("CREATE INDEX IF NOT EXISTS idx_stops_area ON stops(stop_area_code)")
        self.cursor.execute("CREATE INDEX IF NOT EXISTS idx_lines_number ON lines(line_public_number)")
        self.cursor.execute("CREATE INDEX IF NOT EXISTS idx_lines_type ON lines(transport_type)")
        
        self.conn.commit()
        print("Database schema created.")
    
    def scrape_stop_areas(self):
        """Scrape all stop area codes"""
        print("\n=== Scraping Stop Areas ===")
        
        data = self.fetch_json("/stopareacode/")
        if not data:
            print("Warning: No stop area data received")
            return
        
        stop_areas = []
        stops = []
        
        for stop_area_code, info in data.items():
            # Extract basic info
            town = self.normalize_town_name(info.get('TimingPointTown', ''))
            name = info.get('TimingPointName', '')
            lat = info.get('Latitude')
            lon = info.get('Longitude')
            
            stop_areas.append((
                stop_area_code,
                town,
                name,
                lat,
                lon
            ))
            
            print(f"  {stop_area_code}: {name} ({town})")
        
        # Insert stop areas
        self.cursor.executemany("""
            INSERT OR REPLACE INTO stop_areas 
            (stop_area_code, timing_point_town, timing_point_name, latitude, longitude)
            VALUES (?, ?, ?, ?, ?)
        """, stop_areas)
        
        self.conn.commit()
        print(f"Inserted {len(stop_areas)} stop areas")
    
    def scrape_stop_areas_detailed(self):
        """Scrape detailed stop area data to get timing point codes"""
        print("\n=== Scraping Detailed Stop Areas ===")
        
        # First, get all stop area codes
        self.cursor.execute("SELECT stop_area_code FROM stop_areas")
        area_codes = [row[0] for row in self.cursor.fetchall()]
        
        print(f"Found {len(area_codes)} stop area codes to query")
        if self.batch_size > 1:
            print(f"Using batch size of {self.batch_size} - reducing to ~{len(area_codes) // self.batch_size} API calls")
        
        stops = []
        processed = 0
        
        # Process in batches
        for i in range(0, len(area_codes), self.batch_size):
            batch = area_codes[i:i + self.batch_size]
            
            # Rate limiting - be nice to the API
            if processed > 0 and processed % (10 * self.batch_size) == 0:
                print(f"  Progress: {processed}/{len(area_codes)}")
                time.sleep(1)  # 1 second between batches
            
            # URL-encode area codes and create batch endpoint
            encoded_batch = [quote(code, safe='') for code in batch]
            batch_endpoint = f"/stopareacode/{','.join(encoded_batch)}"
            data = self.fetch_json(batch_endpoint, silent_404=True, silent=self.batch_size > 1)
            
            if not data:
                processed += len(batch)
                continue
            
            # Process each area code in the response
            for area_code in batch:
                if area_code not in data:
                    processed += 1
                    continue
                
                area_data = data[area_code]
                
                # Each area can have multiple timing points
                for tpc, tpc_data in area_data.items():
                    if 'Stop' not in tpc_data:
                        continue
                    
                    stop_info = tpc_data['Stop']
                    
                    tpc = stop_info.get('TimingPointCode', tpc)
                    name = stop_info.get('TimingPointName', '')
                    town = self.normalize_town_name(stop_info.get('TimingPointTown', ''))
                    lat = stop_info.get('Latitude')
                    lon = stop_info.get('Longitude')
                    
                    # Create search text (lowercase for case-insensitive search)
                    search_text = f"{town} {name}".lower()
                    
                    stops.append((
                        tpc,
                        name,
                        town,
                        area_code,
                        lat,
                        lon,
                        search_text
                    ))
                
                processed += 1
        
        # Insert stops
        self.cursor.executemany("""
            INSERT OR REPLACE INTO stops
            (timing_point_code, timing_point_name, timing_point_town, 
             stop_area_code, latitude, longitude, search_text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, stops)
        
        self.conn.commit()
        print(f"Inserted {len(stops)} timing points")
    
    def scrape_tpc_realtime_data(self, incremental=True):
        """Scrape real-time data from /tpc/ endpoints to enrich stop data"""
        print("\n=== Scraping Real-Time TPC Data ===")
        
        # Get timing point codes that haven't been enriched yet
        if incremental:
            self.cursor.execute("""
                SELECT timing_point_code FROM stops 
                WHERE has_realtime_data = 0 OR has_realtime_data IS NULL 
                   OR latitude IS NULL OR longitude IS NULL
            """)
            print("Running in incremental mode - only fetching unenriched stops and stops missing coordinates...")
        else:
            self.cursor.execute("SELECT timing_point_code FROM stops")
            print("Running in full mode - fetching all stops...")
            
        tpc_codes = [row[0] for row in self.cursor.fetchall()]
        
        if not tpc_codes:
            print("No timing point codes to process!")
            return
        
        print(f"Found {len(tpc_codes)} timing point codes to query")
        if self.batch_size > 1:
            print(f"Using batch size of {self.batch_size} - reducing to ~{len(tpc_codes) // self.batch_size} API calls")
        print("This will take a while - fetching real-time data for each TPC...")
        
        processed = 0
        enriched_stops = []
        lines_data = []
        line_stops_data = []
        now = datetime.now().isoformat()
        
        # Process in batches
        for i in range(0, len(tpc_codes), self.batch_size):
            batch = tpc_codes[i:i + self.batch_size]
            
            # Rate limiting - be nice to the API
            if processed > 0 and processed % (10 * self.batch_size) == 0:
                print(f"  Progress: {processed}/{len(tpc_codes)}")
                time.sleep(1)  # 1 second between batches
            
            # Fetch real-time data for this batch of TPCs
            batch_endpoint = f"/tpc/{','.join(batch)}"
            data = self.fetch_json(batch_endpoint, silent_404=True, silent=self.batch_size > 1)
            
            if not data:
                processed += len(batch)
                continue
            
            # Process each TPC in the response
            for tpc in batch:
                if tpc not in data:
                    processed += 1
                    continue
                
                tpc_info = data[tpc]
                
                # Extract stop-level metadata
                data_owner_code = None
                user_stop_code = None
                has_passes = False
                
                # Get coordinates from Stop object
                lat = None
                lon = None
                if 'Stop' in tpc_info and isinstance(tpc_info['Stop'], dict):
                    lat = tpc_info['Stop'].get('Latitude')
                    lon = tpc_info['Stop'].get('Longitude')
                
                # Check if there are any passes (real-time data)
                if 'Passes' in tpc_info and tpc_info['Passes']:
                    has_passes = True
                    
                    # Process each operator's data
                    for operator_code, operator_data in tpc_info['Passes'].items():
                        data_owner_code = operator_code
                    
                    # Process each line
                    for line_number, line_info in operator_data.items():
                        # Skip if line_info is not a dict (sometimes it's a boolean)
                        if not isinstance(line_info, dict):
                            continue
                        if 'Passes' not in line_info:
                            continue
                        
                        # Extract line metadata from first pass
                        passes = line_info['Passes']
                        if not passes or not isinstance(passes, list):
                            continue
                        
                        first_pass = passes[0]
                        
                        # Build unique line ID
                        line_id = f"{operator_code}_{line_number}_{first_pass.get('LineDirection', 0)}"
                        
                        # Extract line details
                        line_data = (
                            line_id,
                            line_number,
                            first_pass.get('LinePlanningNumber', ''),
                            first_pass.get('LineName', ''),
                            first_pass.get('LineDirection', 0),
                            first_pass.get('TransportType', ''),
                            operator_code,
                            first_pass.get('DestinationName50', ''),
                            first_pass.get('DestinationCode', ''),
                            first_pass.get('WheelChairAccessible', '')
                        )
                        lines_data.append(line_data)
                        
                        # Record line-stop relationship
                        line_stops_data.append((line_id, tpc, now))
                        
                        # Get user stop code from passes
                        if not user_stop_code:
                            user_stop_code = first_pass.get('UserStopCode', '')
                
                # Update stop with enriched data including coordinates
                enriched_stops.append((
                    lat,
                    lon,
                    data_owner_code,
                    user_stop_code,
                    1 if has_passes else 0,
                    tpc
                ))
                
                processed += 1
        
        # Update stops with enriched data including coordinates
        self.cursor.executemany("""
            UPDATE stops 
            SET latitude = ?, longitude = ?, data_owner_code = ?, user_stop_code = ?, has_realtime_data = ?
            WHERE timing_point_code = ?
        """, enriched_stops)
        
        # Insert lines (ignore duplicates)
        self.cursor.executemany("""
            INSERT OR IGNORE INTO lines
            (line_id, line_public_number, line_planning_number, line_name, 
             line_direction, transport_type, data_owner_code, destination_name,
             destination_code, wheelchair_accessible)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, lines_data)
        
        # Insert line-stop relationships
        self.cursor.executemany("""
            INSERT OR REPLACE INTO line_stops
            (line_id, timing_point_code, observed_at)
            VALUES (?, ?, ?)
        """, line_stops_data)
        
        self.conn.commit()
        print(f"Enriched {len(enriched_stops)} stops")
        print(f"Found {len(set(lines_data))} unique lines")
        print(f"Recorded {len(line_stops_data)} line-stop relationships")
    
    def discover_tpcs_from_lines(self):
        """Discover all TPCs by scraping the /line/ endpoint and extract stop data directly"""
        print("\n=== Discovering TPCs and Stops from Lines ===")
        print("Warning: This endpoint returns ~250MB of data. This may take a while...")
        print("Extracting stops and lines from line data...")
        
        # First, get list of all lines
        data = self.fetch_json("/line/")
        if not data:
            print("Warning: No line data received")
            return
        
        print(f"Found {len(data)} lines, fetching detailed data...")
        if self.batch_size > 1:
            print(f"Using batch size of {self.batch_size} - reducing to ~{len(data) // self.batch_size} API calls")
        
        lines_data = []
        line_stops_data = []
        stops_from_network = {}  # tpc -> stop_info dict
        now = datetime.now().isoformat()
        
        # First, store all line metadata from the bulk response
        line_ids = []
        for line_id, metadata in data.items():
            lines_data.append((
                line_id,
                metadata.get('LinePublicNumber'),
                metadata.get('LinePlanningNumber'),
                metadata.get('LineName', ''),
                metadata.get('LineDirection', 0),
                metadata.get('TransportType', ''),
                metadata.get('DataOwnerCode', ''),
                metadata.get('DestinationName50', ''),
                metadata.get('DestinationCode', ''),
                metadata.get('LineWheelchairAccessible')
            ))
            line_ids.append(line_id)
        
        processed = 0
        # Now fetch detailed line data in batches
        for i in range(0, len(line_ids), self.batch_size):
            batch = line_ids[i:i + self.batch_size]
            
            if processed > 0 and processed % (100 * self.batch_size) == 0:
                print(f"  Progress: {processed}/{len(line_ids)} lines - Found {len(stops_from_network)} stops, {len(line_stops_data)} relationships")
                time.sleep(0.5)
            
            # Fetch batch of line details
            batch_endpoint = f"/line/{','.join(batch)}"
            line_details = self.fetch_json(batch_endpoint, silent_404=True, silent=self.batch_size > 1)
            
            if not line_details:
                processed += len(batch)
                continue
            
            # Process each line in the batch
            for line_id in batch:
                if line_id not in line_details:
                    processed += 1
                    continue
                
                info = line_details[line_id]
                data_owner_code = data[line_id].get('DataOwnerCode', '')
                
                processed += 1
            
            # Extract stops from Network object (has complete stop details!)
            if 'Network' in info and isinstance(info['Network'], dict):
                for journey_pattern_id, journey_pattern in info['Network'].items():
                    if isinstance(journey_pattern, dict):
                        for stop_order, stop_info in journey_pattern.items():
                            if isinstance(stop_info, dict) and 'TimingPointCode' in stop_info:
                                tpc = stop_info['TimingPointCode']
                                
                                # Store stop info (prefer most complete data)
                                if tpc not in stops_from_network or stops_from_network[tpc].get('Latitude') is None:
                                    stops_from_network[tpc] = {
                                        'TimingPointCode': tpc,
                                        'TimingPointName': stop_info.get('TimingPointName', 'Unknown'),
                                        'TimingPointTown': stop_info.get('TimingPointTown', 'Unknown'),
                                        'Latitude': stop_info.get('Latitude'),
                                        'Longitude': stop_info.get('Longitude'),
                                        'StopAreaCode': stop_info.get('StopAreaCode'),
                                        'DataOwnerCode': data_owner_code
                                    }
                                
                                # Record line-stop relationship
                                line_stops_data.append((line_id, tpc, now))
            
            # Also extract from Stops object if present
            if 'Stops' in info and isinstance(info['Stops'], dict):
                for tpc, stop_info in info['Stops'].items():
                    if isinstance(stop_info, dict):
                        # Record line-stop relationship
                        line_stops_data.append((line_id, tpc, now))
                        
                        # Store stop info if we don't have it yet
                        if tpc not in stops_from_network:
                            stops_from_network[tpc] = {
                                'TimingPointCode': tpc,
                                'TimingPointName': stop_info.get('TimingPointName', 'Unknown'),
                                'TimingPointTown': stop_info.get('TimingPointTown', 'Unknown'),
                                'Latitude': stop_info.get('Latitude'),
                                'Longitude': stop_info.get('Longitude'),
                                'StopAreaCode': stop_info.get('StopAreaCode'),
                                'DataOwnerCode': data_owner_code
                            }
            
            # Extract from Actuals (real-time trip data)
            if 'Actuals' in info and isinstance(info['Actuals'], dict):
                for trip_id, trip_info in info['Actuals'].items():
                    if isinstance(trip_info, dict) and 'TimingPointCode' in trip_info:
                        tpc = trip_info['TimingPointCode']
                        
                        # Record line-stop relationship
                        line_stops_data.append((line_id, tpc, now))
                        
                        # Store stop info if we don't have it yet
                        if tpc not in stops_from_network:
                            stops_from_network[tpc] = {
                                'TimingPointCode': tpc,
                                'TimingPointName': trip_info.get('TimingPointName', 'Unknown'),
                                'TimingPointTown': trip_info.get('TimingPointTown', 'Unknown'),
                                'Latitude': trip_info.get('Latitude'),
                                'Longitude': trip_info.get('Longitude'),
                                'StopAreaCode': None,
                                'DataOwnerCode': trip_info.get('DataOwnerCode', data_owner_code)
                            }
        
        print(f"Discovered {len(stops_from_network)} unique TPCs from {len(lines_data)} lines")
        print(f"Found {len(line_stops_data)} line-stop relationships")
        
        # Insert lines
        self.cursor.executemany("""
            INSERT OR IGNORE INTO lines
            (line_id, line_public_number, line_planning_number, line_name,
             line_direction, transport_type, data_owner_code, destination_name,
             destination_code, wheelchair_accessible)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, lines_data)
        
        # Get existing TPCs
        self.cursor.execute("SELECT timing_point_code FROM stops")
        existing_tpcs = {row[0] for row in self.cursor.fetchall()}
        
        # Insert new stops
        new_stops = []
        for tpc, stop_info in stops_from_network.items():
            if tpc not in existing_tpcs:
                town = self.normalize_town_name(stop_info.get('TimingPointTown', 'Unknown'))
                name = stop_info.get('TimingPointName', 'Unknown')
                search_text = f"{town} {name}".lower()
                
                new_stops.append((
                    tpc,
                    name,
                    town,
                    stop_info.get('StopAreaCode'),
                    stop_info.get('Latitude'),
                    stop_info.get('Longitude'),
                    search_text,
                    stop_info.get('DataOwnerCode'),
                    None,  # user_stop_code
                    0  # has_realtime_data (will be updated by TPC scrape)
                ))
        
        if new_stops:
            self.cursor.executemany("""
                INSERT OR REPLACE INTO stops
                (timing_point_code, timing_point_name, timing_point_town, 
                 stop_area_code, latitude, longitude, search_text,
                 data_owner_code, user_stop_code, has_realtime_data)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, new_stops)
            print(f"Added {len(new_stops)} new stops from line data")
        
        # Insert line-stop relationships
        self.cursor.executemany("""
            INSERT OR IGNORE INTO line_stops
            (line_id, timing_point_code, observed_at)
            VALUES (?, ?, ?)
        """, line_stops_data)
        
        self.conn.commit()
        print(f"Recorded {len(line_stops_data)} line-stop relationships")
    
    def discover_tpcs_by_line_number(self, line_numbers=None):
        """Discover TPCs by fetching real-time data for specific lines"""
        print("\n=== Discovering TPCs by Line Number ===")
        
        if line_numbers:
            print(f"Looking for lines: {line_numbers}")
        
        # Get all lines in the database
        if line_numbers:
            placeholders = ','.join('?' * len(line_numbers))
            self.cursor.execute(f"""
                SELECT line_id, line_public_number, data_owner_code 
                FROM lines 
                WHERE line_public_number IN ({placeholders})
            """, line_numbers)
        else:
            self.cursor.execute("""
                SELECT line_id, line_public_number, data_owner_code 
                FROM lines 
                LIMIT 100
            """)
        
        lines = self.cursor.fetchall()
        print(f"Checking {len(lines)} lines for active stops...")
        
        discovered_stops = {}
        processed = 0
        
        for line_id, line_number, operator in lines:
            if processed > 0 and processed % 10 == 0:
                print(f"  Progress: {processed}/{len(lines)} - Found {len(discovered_stops)} stops")
                time.sleep(1)
            
            # Get known stops for this line
            self.cursor.execute("""
                SELECT timing_point_code FROM line_stops 
                WHERE line_id = ?
                LIMIT 1
            """, (line_id,))
            
            result = self.cursor.fetchone()
            if not result:
                processed += 1
                continue
            
            # Fetch real-time data for one stop on this line
            sample_tpc = result[0]
            data = self.fetch_json(f"/tpc/{sample_tpc}", silent_404=True)
            
            if not data or sample_tpc not in data:
                processed += 1
                continue
            
            tpc_info = data[sample_tpc]
            
            # Look for this line's passes
            if 'Passes' in tpc_info and isinstance(tpc_info['Passes'], dict):
                for op_code, operator_data in tpc_info['Passes'].items():
                    if not isinstance(operator_data, dict):
                        continue
                    
                    for ln, line_info in operator_data.items():
                        if ln != line_number:
                            continue
                        
                        if not isinstance(line_info, dict) or 'Passes' not in line_info:
                            continue
                        
                        passes = line_info.get('Passes', [])
                        if not isinstance(passes, list):
                            continue
                        
                        # Extract all stops from passes
                        for pass_info in passes:
                            if isinstance(pass_info, dict) and 'TimingPointCode' in pass_info:
                                tpc = pass_info['TimingPointCode']
                                if tpc not in discovered_stops:
                                    discovered_stops[tpc] = {
                                        'TimingPointCode': tpc,
                                        'TimingPointName': pass_info.get('TimingPointName', 'Unknown'),
                                        'TimingPointTown': pass_info.get('TimingPointTown', 'Unknown'),
                                        'UserStopCode': pass_info.get('UserStopCode', ''),
                                        'DataOwnerCode': pass_info.get('DataOwnerCode', ''),
                                        'Latitude': pass_info.get('Latitude'),
                                        'Longitude': pass_info.get('Longitude')
                                    }
            
            processed += 1
        
        print(f"Discovered {len(discovered_stops)} stops from line queries")
        
        # Get existing TPCs
        self.cursor.execute("SELECT timing_point_code FROM stops")
        existing_tpcs = {row[0] for row in self.cursor.fetchall()}
        
        # Insert new stops
        new_stops = []
        for tpc, stop_info in discovered_stops.items():
            if tpc not in existing_tpcs:
                town = self.normalize_town_name(stop_info.get('TimingPointTown', 'Unknown'))
                name = stop_info.get('TimingPointName', 'Unknown')
                search_text = f"{town} {name}".lower()
                
                new_stops.append((
                    tpc,
                    name,
                    town,
                    None,
                    stop_info.get('Latitude'),
                    stop_info.get('Longitude'),
                    search_text,
                    stop_info.get('DataOwnerCode'),
                    stop_info.get('UserStopCode'),
                    1
                ))
        
        if new_stops:
            self.cursor.executemany("""
                INSERT OR REPLACE INTO stops
                (timing_point_code, timing_point_name, timing_point_town, 
                 stop_area_code, latitude, longitude, search_text,
                 data_owner_code, user_stop_code, has_realtime_data)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, new_stops)
            self.conn.commit()
            print(f"Added {len(new_stops)} new stops from line queries")
    
    def discover_tpcs_from_realtime_sampling(self):
        """Sample existing TPCs to discover related stops from real-time data"""
        print("\n=== Discovering Additional TPCs from Real-Time Sampling ===")
        
        # Get all known TPCs, prioritizing those with line relationships
        self.cursor.execute("""
            SELECT DISTINCT s.timing_point_code 
            FROM stops s
            LEFT JOIN line_stops ls ON s.timing_point_code = ls.timing_point_code
            ORDER BY ls.timing_point_code IS NOT NULL DESC
            LIMIT 2000
        """)
        sample_tpcs = [row[0] for row in self.cursor.fetchall()]
        
        print(f"Sampling {len(sample_tpcs)} TPCs to discover related stops...")
        if self.batch_size > 1:
            print(f"Using batch size of {self.batch_size}")
        
        discovered_tpcs = set()
        processed = 0
        
        # Process in batches
        for i in range(0, len(sample_tpcs), self.batch_size):
            batch = sample_tpcs[i:i + self.batch_size]
            
            if processed > 0 and processed % (50 * self.batch_size) == 0:
                print(f"  Progress: {processed}/{len(sample_tpcs)} - Found {len(discovered_tpcs)} new TPCs so far")
                time.sleep(1)
            
            batch_endpoint = f"/tpc/{','.join(batch)}"
            data = self.fetch_json(batch_endpoint, silent_404=True)
            
            if not data:
                processed += len(batch)
                continue
            
            # Process each TPC in the batch
            for tpc in batch:
                if tpc not in data:
                    processed += 1
                    continue
                
                tpc_info = data[tpc]
            
            # Extract TPCs from real-time passes
            if 'Passes' in tpc_info and isinstance(tpc_info['Passes'], dict):
                for operator_code, operator_data in tpc_info['Passes'].items():
                    if not isinstance(operator_data, dict):
                        continue
                    
                    for line_number, line_info in operator_data.items():
                        if not isinstance(line_info, dict) or 'Passes' not in line_info:
                            continue
                        
                        passes = line_info.get('Passes', [])
                        if not isinstance(passes, list):
                            continue
                        
                        # Each pass has TimingPointCode for other stops on this line
                        for pass_info in passes:
                            if isinstance(pass_info, dict) and 'TimingPointCode' in pass_info:
                                discovered_tpcs.add(pass_info['TimingPointCode'])
            
            processed += 1
        
        print(f"Discovered {len(discovered_tpcs)} total TPCs from real-time sampling")
        
        # Get existing TPCs
        self.cursor.execute("SELECT timing_point_code FROM stops")
        existing_tpcs = {row[0] for row in self.cursor.fetchall()}
        
        new_tpcs = discovered_tpcs - existing_tpcs
        print(f"Found {len(new_tpcs)} new TPCs not in database")
        
        if not new_tpcs:
            print("No new TPCs to fetch")
            return
        
        # Fetch details for new TPCs
        print("\n=== Fetching Details for Newly Discovered TPCs ===")
        if self.batch_size > 1:
            print(f"Using batch size of {self.batch_size}")
        processed = 0
        new_stops = []
        new_tpcs_list = list(new_tpcs)
        
        # Process in batches
        for i in range(0, len(new_tpcs_list), self.batch_size):
            batch = new_tpcs_list[i:i + self.batch_size]
            
            if processed > 0 and processed % (50 * self.batch_size) == 0:
                print(f"  Progress: {processed}/{len(new_tpcs_list)}")
                time.sleep(1)
            
            batch_endpoint = f"/tpc/{','.join(batch)}"
            data = self.fetch_json(batch_endpoint, silent_404=True)
            
            if not data:
                processed += len(batch)
                continue
            
            # Process each TPC in the batch
            for tpc in batch:
                if tpc not in data:
                    processed += 1
                    continue
                
                tpc_data = data[tpc]
            
            # Extract stop info from first available pass
            stop_info = None
            if 'Passes' in tpc_data and isinstance(tpc_data['Passes'], dict):
                for operator_data in tpc_data['Passes'].values():
                    if not isinstance(operator_data, dict):
                        continue
                    for line_info in operator_data.values():
                        if not isinstance(line_info, dict) or 'Passes' not in line_info:
                            continue
                        passes = line_info.get('Passes', [])
                        if passes and isinstance(passes, list) and len(passes) > 0:
                            first_pass = passes[0]
                            stop_info = {
                                'TimingPointCode': first_pass.get('TimingPointCode', tpc),
                                'TimingPointName': first_pass.get('TimingPointName', 'Unknown'),
                                'TimingPointTown': first_pass.get('TimingPointTown', 'Unknown'),
                                'UserStopCode': first_pass.get('UserStopCode', ''),
                                'DataOwnerCode': first_pass.get('DataOwnerCode', ''),
                                'Latitude': first_pass.get('Latitude'),
                                'Longitude': first_pass.get('Longitude')
                            }
                            break
                    if stop_info:
                        break
            
            if stop_info:
                town = self.normalize_town_name(stop_info.get('TimingPointTown', 'Unknown'))
                name = stop_info.get('TimingPointName', 'Unknown')
                search_text = f"{town} {name}".lower()
                
                new_stops.append((
                    tpc,
                    name,
                    town,
                    None,  # no stop_area_code
                    stop_info.get('Latitude'),
                    stop_info.get('Longitude'),
                    search_text,
                    stop_info.get('DataOwnerCode'),
                    stop_info.get('UserStopCode'),
                    1  # has_realtime_data
                ))
            
            processed += 1
        
        # Insert new stops
        if new_stops:
            self.cursor.executemany("""
                INSERT OR REPLACE INTO stops
                (timing_point_code, timing_point_name, timing_point_town, 
                 stop_area_code, latitude, longitude, search_text,
                 data_owner_code, user_stop_code, has_realtime_data)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, new_stops)
            self.conn.commit()
            print(f"Added {len(new_stops)} new stops from real-time sampling")
    
    def scrape_lines(self):
        """Scrape all transport lines (legacy method - use discover_tpcs_from_lines instead)"""
        print("\n=== Scraping Lines ===")
        print("Warning: This endpoint returns ~250MB of data. This may take a while...")
        
        data = self.fetch_json("/line/")
        if not data:
            print("Warning: No line data received")
            return
        
        lines = []
        
        for line_id, info in data.items():
            lines.append((
                line_id,
                info.get('LinePublicNumber'),
                info.get('LinePlanningNumber'),
                info.get('LineName'),
                info.get('LineDirection'),
                info.get('TransportType'),
                info.get('DataOwnerCode'),
                info.get('DestinationName50'),
                info.get('DestinationCode'),
                info.get('LineWheelchairAccessible')
            ))
        
        # Insert lines
        self.cursor.executemany("""
            INSERT OR REPLACE INTO lines
            (line_id, line_public_number, line_planning_number, line_name,
             line_direction, transport_type, data_owner_code, destination_name,
             destination_code, wheelchair_accessible)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, lines)
        
        self.conn.commit()
        print(f"Inserted {len(lines)} lines")
    
    def load_supplements(self):
        """Load and merge supplement data (manual additions)"""
        print("\n=== Loading Supplement Data ===")
        
        supplements_file = self.output_dir / "supplements" / "missing_stops.json"
        
        if not supplements_file.exists():
            print(f"No supplements file found at {supplements_file}")
            return
        
        try:
            with open(supplements_file, 'r', encoding='utf-8') as f:
                supplements = json.load(f)
            
            stops_to_add = supplements.get('stops', [])
            if not stops_to_add:
                print("No supplement stops to add")
                return
            
            print(f"Found {len(stops_to_add)} supplement stops")
            
            # Get existing TPCs
            self.cursor.execute("SELECT timing_point_code FROM stops")
            existing_tpcs = {row[0] for row in self.cursor.fetchall()}
            
            new_stops = []
            for stop in stops_to_add:
                tpc = stop.get('timing_point_code')
                if not tpc:
                    print(f"  Skipping stop without TPC: {stop}")
                    continue
                
                if tpc in existing_tpcs:
                    print(f"  Skipping {tpc} - already in database")
                    continue
                
                town = self.normalize_town_name(stop.get('timing_point_town', 'Unknown'))
                name = stop.get('timing_point_name', 'Unknown')
                search_text = f"{town} {name}".lower()
                
                new_stops.append((
                    tpc,
                    name,
                    town,
                    stop.get('stop_area_code'),
                    stop.get('latitude'),
                    stop.get('longitude'),
                    search_text,
                    stop.get('data_owner_code'),
                    stop.get('user_stop_code'),
                    1  # has_realtime_data
                ))
                
                print(f"  Adding {tpc}: {name} ({town})")
            
            if new_stops:
                self.cursor.executemany("""
                    INSERT OR REPLACE INTO stops
                    (timing_point_code, timing_point_name, timing_point_town, 
                     stop_area_code, latitude, longitude, search_text,
                     data_owner_code, user_stop_code, has_realtime_data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, new_stops)
                self.conn.commit()
                print(f"Added {len(new_stops)} supplement stops to database")
            else:
                print("No new supplement stops to add")
                
        except Exception as e:
            print(f"Error loading supplements: {e}")
    
    def export_json_files(self):
        """Export data as JSON files for web interface"""
        print("\n=== Exporting JSON Files ===")
        
        # Export all stops grouped by city
        self.cursor.execute("""
            SELECT timing_point_town, timing_point_code, timing_point_name, 
                   stop_area_code, latitude, longitude, data_owner_code,
                   user_stop_code, has_realtime_data
            FROM stops
            ORDER BY timing_point_town, timing_point_name
        """)
        
        stops_by_city = {}
        for row in self.cursor.fetchall():
            town, tpc, name, area, lat, lon, operator, user_code, has_rt = row
            
            if town not in stops_by_city:
                stops_by_city[town] = []
            
            stops_by_city[town].append({
                'tpc': tpc,
                'name': name,
                'area': area,
                'lat': lat,
                'lon': lon,
                'operator': operator,
                'userStopCode': user_code,
                'hasRealtime': bool(has_rt)
            })
        
        stops_file = self.output_dir / "stops_by_city.json"
        with open(stops_file, 'w', encoding='utf-8') as f:
            json.dump(stops_by_city, f, indent=2, ensure_ascii=False)
        print(f"Exported stops to {stops_file}")
        
        # Export all lines grouped by operator
        self.cursor.execute("""
            SELECT data_owner_code, line_public_number, line_name, 
                   transport_type, destination_name, line_id
            FROM lines
            ORDER BY data_owner_code, line_public_number
        """)
        
        lines_by_operator = {}
        for row in self.cursor.fetchall():
            operator, number, name, transport, dest, line_id = row
            
            if operator not in lines_by_operator:
                lines_by_operator[operator] = []
            
            lines_by_operator[operator].append({
                'number': number,
                'name': name,
                'type': transport,
                'destination': dest,
                'id': line_id
            })
        
        lines_file = self.output_dir / "lines_by_operator.json"
        with open(lines_file, 'w', encoding='utf-8') as f:
            json.dump(lines_by_operator, f, indent=2, ensure_ascii=False)
        print(f"Exported lines to {lines_file}")
        
        # Export lines by stop (which lines serve each TPC)
        self.cursor.execute("""
            SELECT ls.timing_point_code, l.line_public_number, l.line_name,
                   l.destination_name, l.transport_type, l.data_owner_code
            FROM line_stops ls
            JOIN lines l ON ls.line_id = l.line_id
            ORDER BY ls.timing_point_code, l.line_public_number
        """)
        
        lines_by_stop = {}
        for row in self.cursor.fetchall():
            tpc, number, name, dest, transport, operator = row
            
            if tpc not in lines_by_stop:
                lines_by_stop[tpc] = []
            
            lines_by_stop[tpc].append({
                'number': number,
                'name': name,
                'destination': dest,
                'type': transport,
                'operator': operator
            })
        
        lines_by_stop_file = self.output_dir / "lines_by_stop.json"
        with open(lines_by_stop_file, 'w', encoding='utf-8') as f:
            json.dump(lines_by_stop, f, indent=2, ensure_ascii=False)
        print(f"Exported lines by stop to {lines_by_stop_file}")
        
        # Export search index (city names and stop counts)
        self.cursor.execute("""
            SELECT timing_point_town, COUNT(*) as stop_count
            FROM stops
            GROUP BY timing_point_town
            ORDER BY timing_point_town
        """)
        
        cities = []
        for row in self.cursor.fetchall():
            cities.append({
                'name': row[0],
                'stop_count': row[1]
            })
        
        cities_file = self.output_dir / "cities.json"
        with open(cities_file, 'w', encoding='utf-8') as f:
            json.dump(cities, f, indent=2, ensure_ascii=False)
        print(f"Exported city index to {cities_file}")
    
    def save_metadata(self):
        """Save scrape metadata"""
        now = datetime.now().isoformat()
        
        self.cursor.executemany("""
            INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)
        """, [
            ('last_scrape', now),
            ('scraper_version', '1.0.0')
        ])
        
        self.conn.commit()
        print(f"\nScrape completed at {now}")
    
    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()
    
    def run(self, skip_lines=False, reset=False, incremental=True, only_tpc=False, only_sampling=False):
        """Run the full scraping process"""
        print("OVAPI Data Scraper")
        print("=" * 50)
        
        try:
            self.init_database(reset=reset)
            
            if only_sampling:
                print("\nRunning only real-time sampling mode")
                self.discover_tpcs_from_realtime_sampling()
            else:
                if not only_tpc:
                    self.scrape_stop_areas()
                    self.scrape_stop_areas_detailed()
                else:
                    print("\nSkipping stop area scraping (--only-tpc flag)")
                
                self.scrape_tpc_realtime_data(incremental=incremental)
                
                if not skip_lines:
                    # Use the new discovery method that extracts TPCs from lines
                    self.discover_tpcs_from_lines()
                    # Query specific lines for their active stops
                    self.discover_tpcs_by_line_number()
                    # Sample real-time data to find additional stops
                    self.discover_tpcs_from_realtime_sampling()
                else:
                    print("\nSkipping line scrape (--skip-lines flag)")
            
            # Load manual supplements before export
            self.load_supplements()
            
            self.export_json_files()
            self.save_metadata()
            
            # Print summary
            self.cursor.execute("SELECT COUNT(*) FROM stop_areas")
            area_count = self.cursor.fetchone()[0]
            
            self.cursor.execute("SELECT COUNT(*) FROM stops")
            stop_count = self.cursor.fetchone()[0]
            
            self.cursor.execute("SELECT COUNT(*) FROM lines")
            line_count = self.cursor.fetchone()[0]
            
            print("\n" + "=" * 50)
            print("SUMMARY")
            print("=" * 50)
            print(f"Stop Areas: {area_count}")
            print(f"Timing Points: {stop_count}")
            print(f"Lines: {line_count}")
            print(f"Database: {self.db_path}")
            print(f"JSON Files: {self.output_dir}")
            
        finally:
            self.close()


def main():
    parser = argparse.ArgumentParser(
        description="Scrape v0.ovapi.nl and generate database + JSON files"
    )
    parser.add_argument(
        '--output-dir',
        default='./data',
        help='Output directory for database and JSON files (default: ./data)'
    )
    parser.add_argument(
        '--skip-lines',
        action='store_true',
        help='Skip scraping lines (saves ~250MB download and processing time)'
    )
    parser.add_argument(
        '--reset',
        action='store_true',
        help='Reset database (drop all tables and start fresh)'
    )
    parser.add_argument(
        '--no-incremental',
        action='store_true',
        help='Re-scrape all TPC data even if already processed'
    )
    parser.add_argument(
        '--only-tpc',
        action='store_true',
        help='Only scrape TPC real-time data (skip stop areas)'
    )
    parser.add_argument(
        '--only-sampling',
        action='store_true',
        help='Only run real-time sampling to discover missing stops'
    )
    parser.add_argument(
        '--export-only',
        action='store_true',
        help='Only export JSON files from existing database (skip scraping)'
    )
    parser.add_argument(
        '--batch-size',
        type=int,
        default=1,
        help='Number of TPCs to batch in a single API call (default: 1, max recommended: 10)'
    )
    
    args = parser.parse_args()
    
    scraper = OVAPIScraper(args.output_dir, batch_size=args.batch_size)
    
    if args.export_only:
        # Only export, don't scrape
        scraper.init_database()
        scraper.load_supplements()
        scraper.export_json_files()
        scraper.close()
    else:
        scraper.run(
            skip_lines=args.skip_lines,
            reset=args.reset,
            incremental=not args.no_incremental,
            only_tpc=args.only_tpc,
            only_sampling=args.only_sampling
        )


if __name__ == '__main__':
    main()
