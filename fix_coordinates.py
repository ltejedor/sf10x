#!/usr/bin/env python3
"""
Fix Coordinates Script
Updates existing Supabase records that have latitude=0 and longitude=0 
with correct coordinates from metadata files.
"""

import json
import os
import psycopg2
from psycopg2.extras import RealDictCursor
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
import argparse
from typing import Dict, List, Optional
import pandas as pd

# Load environment variables
load_dotenv()

class CoordinateFixer:
    def __init__(self):
        """Initialize connection to Supabase and load camera coordinate mapping."""
        self.conn = None
        self.camera_coordinates = {}
        
        # Get connection string from environment
        self.connection_string = os.getenv('SUPABASE_DIRECT_CONNECTION')
        if not self.connection_string:
            raise ValueError("SUPABASE_DIRECT_CONNECTION not found in environment variables")
        
        # Connect to database
        self.connect()
        
        # Load camera coordinates from CSV
        self.load_camera_coordinates()

    def connect(self):
        """Connect to Supabase PostgreSQL database."""
        try:
            self.conn = psycopg2.connect(self.connection_string)
            print("✅ Connected to Supabase database")
        except Exception as e:
            print(f"❌ Failed to connect to Supabase: {e}")
            raise

    def load_camera_coordinates(self, csv_file: str = 'cameras.csv'):
        """Load correct coordinates from cameras.csv file."""
        try:
            df = pd.read_csv(csv_file)
            
            # Create mapping from street name to coordinates
            for _, row in df.iterrows():
                street_name = row['Streets']
                lat = float(row['lat'])
                lon = float(row['lon'])
                
                # Store coordinates for this street
                self.camera_coordinates[street_name] = {
                    'latitude': lat,
                    'longitude': lon
                }
            
            print(f"📍 Loaded coordinates for {len(self.camera_coordinates)} camera locations")
            
        except Exception as e:
            print(f"❌ Error loading camera coordinates: {e}")
            raise

    def find_broken_records(self) -> List[Dict]:
        """Find records with latitude=0 and longitude=0."""
        try:
            with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT id, camera_id, street_name, latitude, longitude, timestamp, data
                    FROM ml_insights 
                    WHERE latitude = 0 AND longitude = 0
                    AND model_type = 'object_detection'
                    ORDER BY timestamp
                """)
                
                broken_records = cur.fetchall()
                print(f"🔍 Found {len(broken_records)} records with coordinates (0, 0)")
                
                return [dict(record) for record in broken_records]
                
        except Exception as e:
            print(f"❌ Error finding broken records: {e}")
            return []

    def get_coordinates_for_record(self, record: Dict) -> Optional[tuple]:
        """Get correct coordinates for a record based on street name."""
        street_name = record['street_name']
        
        # Try exact match first
        if street_name in self.camera_coordinates:
            coords = self.camera_coordinates[street_name]
            return coords['latitude'], coords['longitude']
        
        # Try to find partial matches for street names that might be slightly different
        for csv_street, coords in self.camera_coordinates.items():
            if csv_street.lower() in street_name.lower() or street_name.lower() in csv_street.lower():
                print(f"📍 Matched '{street_name}' with '{csv_street}'")
                return coords['latitude'], coords['longitude']
        
        print(f"⚠️  Could not find coordinates for street: '{street_name}'")
        return None

    def fix_coordinates(self, dry_run: bool = True) -> int:
        """Fix coordinates for broken records."""
        broken_records = self.find_broken_records()
        
        if not broken_records:
            print("✅ No records need coordinate fixes!")
            return 0
        
        fixed_count = 0
        
        try:
            with self.conn.cursor() as cur:
                for record in broken_records:
                    # Get correct coordinates
                    coords = self.get_coordinates_for_record(record)
                    
                    if coords:
                        lat, lon = coords
                        
                        if dry_run:
                            print(f"🔧 Would fix: {record['street_name']} -> ({lat}, {lon})")
                        else:
                            # Update the record
                            cur.execute("""
                                UPDATE ml_insights 
                                SET latitude = %s, longitude = %s 
                                WHERE id = %s
                            """, (lat, lon, record['id']))
                            
                            fixed_count += 1
                            
                            if fixed_count % 100 == 0:
                                print(f"🔧 Fixed {fixed_count} records...")
                
                if not dry_run:
                    # Commit all updates
                    self.conn.commit()
                    print(f"✅ Successfully fixed coordinates for {fixed_count} records")
                else:
                    print(f"\n🔍 DRY RUN: Would fix {len([r for r in broken_records if self.get_coordinates_for_record(r)])} records")
                    
        except Exception as e:
            print(f"❌ Error during coordinate fix: {e}")
            if not dry_run:
                self.conn.rollback()
            
        return fixed_count

    def verify_fixes(self):
        """Verify that fixes were applied correctly."""
        try:
            with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
                # Count remaining broken records
                cur.execute("""
                    SELECT COUNT(*) as broken_count
                    FROM ml_insights 
                    WHERE latitude = 0 AND longitude = 0
                    AND model_type = 'object_detection'
                """)
                
                broken_count = cur.fetchone()['broken_count']
                
                # Get sample of fixed records
                cur.execute("""
                    SELECT street_name, latitude, longitude, COUNT(*) as count
                    FROM ml_insights 
                    WHERE latitude != 0 OR longitude != 0
                    AND model_type = 'object_detection'
                    GROUP BY street_name, latitude, longitude
                    ORDER BY count DESC
                    LIMIT 10
                """)
                
                fixed_records = cur.fetchall()
                
                print(f"\n📊 Verification Results:")
                print(f"  Records still with (0,0): {broken_count}")
                print(f"  Sample of fixed records:")
                
                for record in fixed_records:
                    print(f"    {record['street_name']}: ({record['latitude']}, {record['longitude']}) - {record['count']} records")
                    
        except Exception as e:
            print(f"❌ Error during verification: {e}")

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()
            print("🔌 Database connection closed")

def main():
    parser = argparse.ArgumentParser(description='Fix coordinates for records with (0,0) coordinates')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be fixed without making changes')
    parser.add_argument('--verify', action='store_true', help='Verify fixes after applying them')
    parser.add_argument('--csv', default='cameras.csv', help='CSV file with correct camera coordinates')
    
    args = parser.parse_args()
    
    try:
        fixer = CoordinateFixer()
        
        # Fix coordinates
        if args.dry_run:
            fixer.fix_coordinates(dry_run=True)
        else:
            fixed_count = fixer.fix_coordinates(dry_run=False)
            
            if args.verify and fixed_count > 0:
                fixer.verify_fixes()
        
        fixer.close()
        
    except KeyboardInterrupt:
        print("\n⏹️  Operation cancelled by user")
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    main() 