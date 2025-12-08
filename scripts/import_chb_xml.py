#!/usr/bin/env python3
"""
Import missing stops from CHB XML export

Parses ExportCHB*.xml and adds stops that don't exist in database
"""

import argparse
import gzip
import re
import sqlite3
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path


def normalize_town_name(town):
    """Normalize town name capitalization"""
    if not town:
        return town
    # Fix "'S-" to "'s-"
    if town.startswith("'S-"):
        return "'s-" + town[3:]
    return town


def parse_chb_xml(xml_path):
    """Parse CHB XML and extract stop information"""
    print(f"Parsing {xml_path.name}...")
    
    tree = ET.parse(xml_path)
    root = tree.getroot()
    
    # Define namespace (CHB not KV6!)
    namespaces = {
        'ns1': 'http://bison.connekt.nl/tmi8/chb/msg'
    }
    
    stops = []
    stops_by_tpc = {}  # Deduplicate
    
    # Iterate through stopplaces and their quays
    for stopplace in root.findall('.//ns1:stopplace', namespaces):
        try:
            # Extract town and name from stopplacename
            stopplacename = stopplace.find('ns1:stopplacename', namespaces)
            name = None
            town = None
            if stopplacename is not None:
                name_elem = stopplacename.find('ns1:publicname', namespaces)
                town_elem = stopplacename.find('ns1:town', namespaces)
                name = name_elem.text if name_elem is not None else None
                town = normalize_town_name(town_elem.text) if town_elem is not None else None
            
            # Find all quays in this stopplace
            quays = stopplace.find('ns1:quays', namespaces)
            if quays is None:
                continue
            
            for quay in quays.findall('ns1:quay', namespaces):
                try:
                    # Check quaystatus - skip if outofuse
                    quaystatusdata = quay.find('ns1:quaystatusdata', namespaces)
                    if quaystatusdata is not None:
                        status_elem = quaystatusdata.find('ns1:quaystatus', namespaces)
                        if status_elem is not None and status_elem.text == 'outofuse':
                            continue  # Skip out of use stops
                    
                    # Extract quaycode (e.g., "NL:Q:63145620")
                    quaycode_elem = quay.find('ns1:quaycode', namespaces)
                    if quaycode_elem is None or not quaycode_elem.text:
                        continue
                    
                    # Parse TPC from quaycode like "NL:Q:63145620"
                    tpc_match = re.search(r':(\d{8})$', quaycode_elem.text)
                    if not tpc_match:
                        continue
                    
                    tpc = tpc_match.group(1)
                    
                    # Extract coordinates from quaylocationdata (RD coordinates)
                    latitude = None
                    longitude = None
                    quaylocationdata = quay.find('ns1:quaylocationdata', namespaces)
                    if quaylocationdata is not None:
                        # CHB uses RD (Rijksdriehoek) coordinates, not lat/lon
                        # We'll need to convert or leave null for now
                        rd_x_elem = quaylocationdata.find('ns1:rd-x', namespaces)
                        rd_y_elem = quaylocationdata.find('ns1:rd-y', namespaces)
                        # For now, we'll skip coordinates - RD conversion is complex
                        pass
                    
                    # Use dict to deduplicate by TPC
                    if tpc not in stops_by_tpc:
                        stops_by_tpc[tpc] = {
                            'timing_point_code': tpc,
                            'timing_point_name': name,
                            'timing_point_town': town,
                            'latitude': latitude,
                            'longitude': longitude,
                            'quaycode': quaycode_elem.text
                        }
                    
                except Exception as e:
                    print(f"Error parsing quay: {e}")
                    continue
                    
        except Exception as e:
            print(f"Error parsing stopplace: {e}")
            continue
    
    stops = list(stops_by_tpc.values())
    print(f"Found {len(stops)} unique stops in XML")
    return stops


def import_missing_stops(db_path, stops):
    """Import stops that don't exist in database"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Get existing TPCs
    cursor.execute("SELECT timing_point_code FROM stops")
    existing_tpcs = {row[0] for row in cursor.fetchall()}
    
    print(f"Database has {len(existing_tpcs)} stops")
    
    # Filter to missing stops
    missing_stops = [s for s in stops if s['timing_point_code'] not in existing_tpcs]
    
    print(f"Found {len(missing_stops)} missing stops to import")
    
    if not missing_stops:
        print("No missing stops to import!")
        conn.close()
        return 0
    
    # Import missing stops
    imported = 0
    for stop in missing_stops:
        try:
            # Create search text
            search_parts = []
            if stop['timing_point_town']:
                search_parts.append(stop['timing_point_town'].lower())
            if stop['timing_point_name']:
                search_parts.append(stop['timing_point_name'].lower())
            search_text = ' '.join(search_parts)
            
            cursor.execute("""
                INSERT INTO stops (
                    timing_point_code,
                    timing_point_name,
                    timing_point_town,
                    stop_area_code,
                    latitude,
                    longitude,
                    search_text,
                    data_owner_code,
                    user_stop_code,
                    has_realtime_data
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                stop['timing_point_code'],
                stop['timing_point_name'],
                stop['timing_point_town'],
                None,  # stop_area_code not in CHB XML
                stop['latitude'],
                stop['longitude'],
                search_text,
                'CHB',  # Mark as from CHB
                None,
                0  # No realtime data from XML
            ))
            
            imported += 1
            
            if imported % 100 == 0:
                print(f"  Imported {imported} stops...")
            
        except Exception as e:
            print(f"Error importing {stop['timing_point_code']}: {e}")
            continue
    
    conn.commit()
    conn.close()
    
    print(f"\nSuccessfully imported {imported} missing stops from CHB XML")
    return imported


def download_chb_if_needed(data_dir):
    """Download CHB XML if not present"""
    import gzip
    import urllib.request
    
    # Check for existing XML files
    xml_files = list(data_dir.glob('ExportCHB*.xml'))
    if xml_files:
        print(f"Using existing CHB XML: {xml_files[0].name}")
        return xml_files[0]
    
    # Check for .gz files that need extraction
    gz_files = list(data_dir.glob('ExportCHB*.xml.gz'))
    if gz_files:
        gz_path = gz_files[0]
        xml_path = data_dir / gz_path.name.replace('.gz', '')
        print(f"Found compressed file: {gz_path.name}")
        print(f"  Extracting...")
        with gzip.open(gz_path, 'rb') as f_in:
            with open(xml_path, 'wb') as f_out:
                import shutil
                shutil.copyfileobj(f_in, f_out)
        print(f"  ✓ Extracted to {xml_path.name}")
        gz_path.unlink()
        return xml_path
    
    print("CHB XML not found, downloading...")
    
    # Ask user for the URL
    print("\nPlease provide the CHB export URL:")
    print("  1. Visit: https://data.ndovloket.nl/haltes/")
    print("  2. Find the latest: ExportCHB*.xml.gz")
    print("  3. Right-click and copy the download link")
    url = input("\nPaste URL here: ").strip()
    
    if not url:
        print("No URL provided. Exiting.")
        return None
    
    # Extract filename from URL
    filename = url.split('/')[-1]
    gz_path = data_dir / filename
    xml_path = data_dir / filename.replace('.gz', '')
    
    # Download
    print(f"\n  Downloading from {url}")
    try:
        urllib.request.urlretrieve(url, gz_path)
        print(f"  ✓ Downloaded to {gz_path.name}")
    except Exception as e:
        print(f"\n  ERROR: Download failed: {e}")
        return None
    
    # Extract
    print(f"  Extracting...")
    try:
        with gzip.open(gz_path, 'rb') as f_in:
            with open(xml_path, 'wb') as f_out:
                import shutil
                shutil.copyfileobj(f_in, f_out)
        print(f"  ✓ Extracted to {xml_path.name}")
        gz_path.unlink()
        return xml_path
    except Exception as e:
        print(f"\n  ERROR: Extraction failed: {e}")
        if gz_path.exists():
            gz_path.unlink()
        return None


def main():
    parser = argparse.ArgumentParser(
        description="Import missing stops from CHB XML export"
    )
    parser.add_argument(
        '--db',
        default='./data/ovapi.db',
        help='Path to database file'
    )
    parser.add_argument(
        '--xml',
        default=None,
        help='Path to CHB XML file (auto-downloads if not specified)'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Parse XML but do not import to database'
    )
    parser.add_argument(
        '--cleanup',
        action='store_true',
        help='Remove XML file after import'
    )
    
    args = parser.parse_args()
    
    db_path = Path(args.db)
    data_dir = db_path.parent
    
    if not db_path.exists():
        print(f"Database not found: {db_path}")
        return
    
    # Find or download XML file
    if args.xml:
        xml_path = Path(args.xml)
        if not xml_path.exists():
            print(f"XML file not found: {xml_path}")
            return
    else:
        xml_path = download_chb_if_needed(data_dir)
        if xml_path is None:
            return
    
    # Parse XML
    stops = parse_chb_xml(xml_path)
    
    if args.dry_run:
        print("\nDry run - would import these missing stops:")
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT timing_point_code FROM stops")
        existing_tpcs = {row[0] for row in cursor.fetchall()}
        conn.close()
        
        missing = [s for s in stops if s['timing_point_code'] not in existing_tpcs]
        for stop in missing[:20]:
            print(f"  {stop['timing_point_code']}: {stop['timing_point_name']} ({stop['timing_point_town']})")
        if len(missing) > 20:
            print(f"  ... and {len(missing) - 20} more")
    else:
        # Import missing stops
        import_missing_stops(db_path, stops)
        
        # Cleanup if requested
        if args.cleanup:
            print(f"\nCleaning up source file...")
            xml_path.unlink()
            print(f"  ✓ Removed {xml_path}")


if __name__ == '__main__':
    main()
