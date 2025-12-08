#!/usr/bin/env python3
"""
Helper script to add missing stops to supplements

Usage:
    python3 add_missing_stop.py 63145620
    python3 add_missing_stop.py 63145620 --town Rosmalen
"""

import argparse
import json
import sys
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError, URLError


def fetch_tpc_data(tpc):
    """Fetch stop data from API"""
    url = f"http://v0.ovapi.nl/tpc/{tpc}"
    print(f"Fetching {url}...")
    
    try:
        with urlopen(url, timeout=30) as response:
            data = json.loads(response.read().decode('utf-8'))
            return data
    except (HTTPError, URLError) as e:
        print(f"Error fetching {url}: {e}")
        return None
    except json.JSONDecodeError as e:
        print(f"Error decoding JSON: {e}")
        return None


def extract_stop_info(tpc, data, override_town=None):
    """Extract stop information from API response"""
    if not data or tpc not in data:
        return None
    
    tpc_data = data[tpc]
    stop_info = {}
    
    # Try to get info from Passes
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
                        'timing_point_code': first_pass.get('TimingPointCode', tpc),
                        'timing_point_name': first_pass.get('TimingPointName', 'Unknown'),
                        'timing_point_town': override_town or first_pass.get('TimingPointTown', 'Unknown'),
                        'stop_area_code': None,
                        'latitude': first_pass.get('Latitude'),
                        'longitude': first_pass.get('Longitude'),
                        'data_owner_code': first_pass.get('DataOwnerCode', ''),
                        'user_stop_code': first_pass.get('UserStopCode', ''),
                        'notes': 'Added manually - found in real-time data'
                    }
                    return stop_info
    
    return None


def load_supplements(supplements_file):
    """Load existing supplements"""
    if supplements_file.exists():
        with open(supplements_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    else:
        return {
            "_comment": "Manual supplement for stops missing from API scraping",
            "_instructions": "Add stops here that are not discovered by scraping but exist in real-time data",
            "stops": []
        }


def save_supplements(supplements_file, data):
    """Save supplements to file"""
    supplements_file.parent.mkdir(parents=True, exist_ok=True)
    with open(supplements_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(
        description="Add a missing stop to the supplements file"
    )
    parser.add_argument(
        'tpc',
        help='Timing Point Code (8-digit code)'
    )
    parser.add_argument(
        '--town',
        help='Override town name (if API returns "unknown")'
    )
    parser.add_argument(
        '--supplements-dir',
        default='./data/supplements',
        help='Path to supplements directory'
    )
    
    args = parser.parse_args()
    
    # Validate TPC
    if not args.tpc.isdigit() or len(args.tpc) != 8:
        print(f"Error: TPC must be 8 digits, got: {args.tpc}")
        sys.exit(1)
    
    # Fetch stop data
    data = fetch_tpc_data(args.tpc)
    if not data:
        print(f"Failed to fetch data for TPC {args.tpc}")
        sys.exit(1)
    
    # Extract stop info
    stop_info = extract_stop_info(args.tpc, data, args.town)
    if not stop_info:
        print(f"Could not extract stop info for TPC {args.tpc}")
        print("The stop might not have any active services right now.")
        sys.exit(1)
    
    # Load supplements
    supplements_file = Path(args.supplements_dir) / 'missing_stops.json'
    supplements = load_supplements(supplements_file)
    
    # Check if already exists
    existing_tpcs = {s['timing_point_code'] for s in supplements['stops']}
    if args.tpc in existing_tpcs:
        print(f"Stop {args.tpc} already in supplements!")
        sys.exit(1)
    
    # Add to supplements
    supplements['stops'].append(stop_info)
    
    # Save
    save_supplements(supplements_file, supplements)
    
    print("\n✓ Successfully added stop:")
    print(f"  TPC: {stop_info['timing_point_code']}")
    print(f"  Name: {stop_info['timing_point_name']}")
    print(f"  Town: {stop_info['timing_point_town']}")
    print(f"  Operator: {stop_info['data_owner_code']}")
    print(f"\nSaved to: {supplements_file}")
    print("\nRun './run.sh scrape' to merge supplements into database")


if __name__ == '__main__':
    main()
