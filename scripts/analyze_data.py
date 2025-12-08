#!/usr/bin/env python3
"""
Analyze data completeness and find missing stops

Compares database with GTFS stops.txt to identify gaps
"""

import argparse
import csv
import sqlite3
from pathlib import Path


def analyze_database(db_path):
    """Analyze current database"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("=== Database Analysis ===\n")
    
    # Total stops
    cursor.execute("SELECT COUNT(*) FROM stops")
    total_stops = cursor.fetchone()[0]
    print(f"Total stops in database: {total_stops}")
    
    # Stops with unknown town
    cursor.execute("""
        SELECT COUNT(*) FROM stops 
        WHERE timing_point_town = 'Unknown' 
           OR timing_point_town = 'unknown' 
           OR timing_point_town IS NULL 
           OR timing_point_town = ''
    """)
    unknown_town = cursor.fetchone()[0]
    print(f"Stops with unknown/missing town: {unknown_town}")
    
    # Stops without coordinates
    cursor.execute("SELECT COUNT(*) FROM stops WHERE latitude IS NULL OR longitude IS NULL")
    no_coords = cursor.fetchone()[0]
    print(f"Stops without coordinates: {no_coords}")
    
    # Stops without stop area
    cursor.execute("SELECT COUNT(*) FROM stops WHERE stop_area_code IS NULL")
    no_area = cursor.fetchone()[0]
    print(f"Stops without stop area code: {no_area}")
    
    # Total lines
    cursor.execute("SELECT COUNT(*) FROM lines")
    total_lines = cursor.fetchone()[0]
    print(f"\nTotal lines: {total_lines}")
    
    # Stops with no line relationships
    cursor.execute("""
        SELECT COUNT(*) FROM stops s
        WHERE NOT EXISTS (
            SELECT 1 FROM line_stops ls WHERE ls.timing_point_code = s.timing_point_code
        )
    """)
    no_lines = cursor.fetchone()[0]
    print(f"Stops with no line relationships: {no_lines}")
    
    conn.close()


def compare_with_gtfs(db_path, gtfs_stops_path):
    """Compare database with GTFS stops.txt"""
    if not gtfs_stops_path.exists():
        print(f"\nGTFS file not found: {gtfs_stops_path}")
        return
    
    print("\n=== GTFS Comparison ===\n")
    
    # Load database TPCs
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT timing_point_code FROM stops")
    db_tpcs = {row[0] for row in cursor.fetchall()}
    conn.close()
    
    print(f"TPCs in database: {len(db_tpcs)}")
    
    # Load GTFS stop_ids (which are TPCs)
    gtfs_tpcs = set()
    with open(gtfs_stops_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            stop_id = row.get('stop_id', '')
            if stop_id and stop_id.isdigit() and len(stop_id) == 8:
                gtfs_tpcs.add(stop_id)
    
    print(f"TPCs in GTFS stops.txt: {len(gtfs_tpcs)}")
    
    # Find missing
    missing_from_db = gtfs_tpcs - db_tpcs
    print(f"\nTPCs in GTFS but NOT in database: {len(missing_from_db)}")
    
    if missing_from_db and len(missing_from_db) < 50:
        print("\nMissing TPCs:")
        for tpc in sorted(missing_from_db)[:20]:
            print(f"  {tpc}")
        if len(missing_from_db) > 20:
            print(f"  ... and {len(missing_from_db) - 20} more")
    
    # Extra in DB
    extra_in_db = db_tpcs - gtfs_tpcs
    print(f"\nTPCs in database but NOT in GTFS: {len(extra_in_db)}")


def list_problematic_stops(db_path, limit=20):
    """List stops with missing data"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("\n=== Problematic Stops ===\n")
    
    # Stops with unknown town
    cursor.execute("""
        SELECT timing_point_code, timing_point_name, timing_point_town 
        FROM stops 
        WHERE timing_point_town IN ('Unknown', 'unknown', '') 
           OR timing_point_town IS NULL
        LIMIT ?
    """, (limit,))
    
    unknown_stops = cursor.fetchall()
    if unknown_stops:
        print(f"Stops with unknown town (showing {len(unknown_stops)}):")
        for tpc, name, town in unknown_stops:
            print(f"  {tpc}: {name} (town: {town or 'NULL'})")
    
    # Stops without coordinates
    cursor.execute("""
        SELECT timing_point_code, timing_point_name, timing_point_town 
        FROM stops 
        WHERE latitude IS NULL OR longitude IS NULL
        LIMIT ?
    """, (limit,))
    
    no_coord_stops = cursor.fetchall()
    if no_coord_stops:
        print(f"\nStops without coordinates (showing {len(no_coord_stops)}):")
        for tpc, name, town in no_coord_stops:
            print(f"  {tpc}: {name} ({town})")
    
    conn.close()


def main():
    parser = argparse.ArgumentParser(
        description="Analyze data completeness and find gaps"
    )
    parser.add_argument(
        '--db',
        default='./data/ovapi.db',
        help='Path to database file'
    )
    parser.add_argument(
        '--gtfs',
        default='./data/gtfs-nl/stops.txt',
        help='Path to GTFS stops.txt file'
    )
    parser.add_argument(
        '--limit',
        type=int,
        default=20,
        help='Max number of problematic stops to show'
    )
    
    args = parser.parse_args()
    
    db_path = Path(args.db)
    gtfs_path = Path(args.gtfs)
    
    if not db_path.exists():
        print(f"Database not found: {db_path}")
        return
    
    analyze_database(db_path)
    compare_with_gtfs(db_path, gtfs_path)
    list_problematic_stops(db_path, args.limit)


if __name__ == '__main__':
    main()
