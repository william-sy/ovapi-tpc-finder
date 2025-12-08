#!/usr/bin/env python3
"""
Download source data files for OVAPI TPC Finder

Downloads CHB XML and GTFS data, then cleans up after import
"""

import argparse
import gzip
import shutil
import urllib.request
from pathlib import Path
from urllib.parse import urljoin


def download_file(url, dest_path, description):
    """Download a file with progress indication"""
    print(f"Downloading {description}...")
    print(f"  URL: {url}")
    print(f"  Destination: {dest_path}")
    
    try:
        with urllib.request.urlopen(url) as response:
            total_size = int(response.headers.get('Content-Length', 0))
            
            with open(dest_path, 'wb') as f:
                downloaded = 0
                chunk_size = 8192
                
                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    
                    f.write(chunk)
                    downloaded += len(chunk)
                    
                    if total_size > 0:
                        percent = (downloaded / total_size) * 100
                        print(f"  Progress: {percent:.1f}% ({downloaded:,} / {total_size:,} bytes)", end='\r')
                
                print()  # New line after progress
        
        print(f"  ✓ Downloaded successfully")
        return True
        
    except Exception as e:
        print(f"  ✗ Error downloading: {e}")
        return False


def extract_gzip(gz_path, dest_path):
    """Extract a gzip file"""
    print(f"Extracting {gz_path.name}...")
    
    try:
        with gzip.open(gz_path, 'rb') as f_in:
            with open(dest_path, 'wb') as f_out:
                shutil.copyfileobj(f_in, f_out)
        
        print(f"  ✓ Extracted to {dest_path}")
        return True
        
    except Exception as e:
        print(f"  ✗ Error extracting: {e}")
        return False


def download_chb_xml(data_dir):
    """Download CHB XML export"""
    url = "https://data.ndovloket.nl/chb/CHB_latest.xml.gz"
    gz_path = data_dir / "CHB_latest.xml.gz"
    xml_path = data_dir / f"ExportCHB.xml"
    
    # Download
    if not download_file(url, gz_path, "CHB XML (latest)"):
        return None
    
    # Extract
    if not extract_gzip(gz_path, xml_path):
        return None
    
    # Clean up gzip
    gz_path.unlink()
    print(f"  ✓ Removed {gz_path.name}")
    
    return xml_path


def download_gtfs(data_dir):
    """Download GTFS data"""
    # Note: GTFS stops.txt format doesn't match our TPC needs, 
    # but keeping this for potential future use
    
    url = "https://gtfs.ovapi.nl/nl/gtfs-nl.zip"
    zip_path = data_dir / "gtfs-nl.zip"
    gtfs_dir = data_dir / "gtfs-nl"
    
    print(f"Note: GTFS data uses different stop ID format (not TPCs)")
    print(f"Skipping GTFS download for now...")
    
    return None


def cleanup_sources(data_dir):
    """Remove downloaded source files, keep only processed data"""
    print("\n=== Cleaning up source files ===")
    
    patterns = [
        "ExportCHB*.xml",
        "CHB_*.xml.gz",
        "gtfs-nl.zip",
        "gtfs-nl"
    ]
    
    removed = []
    for pattern in patterns:
        for path in data_dir.glob(pattern):
            if path.is_file():
                path.unlink()
                removed.append(path.name)
            elif path.is_dir():
                shutil.rmtree(path)
                removed.append(f"{path.name}/ (directory)")
    
    if removed:
        print(f"Removed {len(removed)} items:")
        for item in removed:
            print(f"  - {item}")
    else:
        print("No source files to clean up")


def main():
    parser = argparse.ArgumentParser(
        description="Download source data for OVAPI TPC Finder"
    )
    parser.add_argument(
        '--data-dir',
        type=Path,
        default=Path('./data'),
        help='Data directory (default: ./data)'
    )
    parser.add_argument(
        '--chb',
        action='store_true',
        help='Download CHB XML only'
    )
    parser.add_argument(
        '--gtfs',
        action='store_true',
        help='Download GTFS only'
    )
    parser.add_argument(
        '--cleanup',
        action='store_true',
        help='Clean up source files (keep only database and JSON)'
    )
    
    args = parser.parse_args()
    
    # Create data directory
    args.data_dir.mkdir(exist_ok=True)
    
    if args.cleanup:
        cleanup_sources(args.data_dir)
        return
    
    # Download sources
    print("=== Downloading source data ===\n")
    
    chb_path = None
    gtfs_path = None
    
    if args.chb or (not args.chb and not args.gtfs):
        chb_path = download_chb_xml(args.data_dir)
    
    if args.gtfs:
        gtfs_path = download_gtfs(args.data_dir)
    
    # Summary
    print("\n=== Download Summary ===")
    if chb_path:
        print(f"✓ CHB XML: {chb_path}")
    if gtfs_path:
        print(f"✓ GTFS: {gtfs_path}")
    
    print("\nNext steps:")
    print("  1. Run scraper: python3 scripts/scrape_ovapi.py")
    print("  2. Import CHB data: python3 scripts/import_chb_xml.py")
    print("  3. Export JSON: python3 scripts/scrape_ovapi.py --export-only")
    print("  4. Clean up: python3 scripts/download_sources.py --cleanup")


if __name__ == '__main__':
    main()
