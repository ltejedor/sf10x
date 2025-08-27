#!/usr/bin/env python3
"""
Detection Analysis Tool
Analyzes object detection data from camera captures.
"""

import json
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict
import argparse

def load_metadata(captures_dir: str = "captures"):
    """Load all metadata from all camera folders."""
    all_data = []
    captures_path = Path(captures_dir)
    
    if not captures_path.exists():
        print(f"Captures directory '{captures_dir}' not found!")
        return pd.DataFrame()
    
    for camera_dir in captures_path.iterdir():
        if camera_dir.is_dir():
            metadata_file = camera_dir / "metadata.jsonl"
            if metadata_file.exists():
                with open(metadata_file, 'r') as f:
                    for line in f:
                        try:
                            data = json.loads(line.strip())
                            all_data.append(data)
                        except json.JSONDecodeError:
                            continue
    
    return pd.DataFrame(all_data)

def analyze_activity(df: pd.DataFrame, hours: int = 1):
    """Analyze recent activity."""
    if df.empty:
        print("No data found!")
        return
    
    # Convert timestamps
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    
    # Filter recent data
    cutoff = datetime.now() - timedelta(hours=hours)
    recent_df = df[df['timestamp'] > cutoff]
    
    print(f"\n=== Activity Analysis (Last {hours} hour{'s' if hours != 1 else ''}) ===")
    print(f"Total images captured: {len(recent_df)}")
    
    if 'total_objects' in recent_df.columns:
        # Object detection stats
        images_with_objects = recent_df[recent_df['total_objects'] > 0]
        print(f"Images with objects detected: {len(images_with_objects)}")
        
        if not images_with_objects.empty:
            avg_objects = images_with_objects['total_objects'].mean()
            print(f"Average objects per image: {avg_objects:.1f}")
            
            # Object counts by type
            object_counts = defaultdict(int)
            for _, row in images_with_objects.iterrows():
                if 'object_counts' in row and isinstance(row['object_counts'], dict):
                    for obj_type, count in row['object_counts'].items():
                        object_counts[obj_type] += count
            
            if object_counts:
                print("\nObject detections:")
                for obj_type, count in sorted(object_counts.items()):
                    print(f"  {obj_type}: {count}")

def analyze_by_camera(df: pd.DataFrame, hours: int = 1):
    """Analyze activity by camera location."""
    if df.empty:
        return
    
    # Convert timestamps
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    
    # Filter recent data
    cutoff = datetime.now() - timedelta(hours=hours)
    recent_df = df[df['timestamp'] > cutoff]
    
    print(f"\n=== Camera Activity (Last {hours} hour{'s' if hours != 1 else ''}) ===")
    
    if 'camera_location' in recent_df.columns:
        for location in recent_df['camera_location'].unique():
            location_df = recent_df[recent_df['camera_location'] == location]
            
            if 'total_objects' in location_df.columns:
                total_objects = location_df['total_objects'].sum()
                images_with_objects = len(location_df[location_df['total_objects'] > 0])
            else:
                total_objects = 0
                images_with_objects = 0
            
            print(f"\n{location}:")
            print(f"  Images captured: {len(location_df)}")
            print(f"  Images with objects: {images_with_objects}")
            print(f"  Total objects detected: {total_objects}")

def find_busy_times(df: pd.DataFrame):
    """Find the busiest times across all cameras."""
    if df.empty or 'total_objects' not in df.columns:
        return
    
    # Convert timestamps
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df['hour'] = df['timestamp'].dt.hour
    
    print(f"\n=== Busiest Hours (Objects Detected) ===")
    
    hourly_activity = df.groupby('hour')['total_objects'].sum().sort_values(ascending=False)
    
    for hour, total in hourly_activity.head(5).items():
        if total > 0:
            print(f"  {hour:02d}:00 - {total} objects")

def export_detections(df: pd.DataFrame, output_file: str = "detections_export.csv"):
    """Export detection data to CSV."""
    if df.empty:
        print("No data to export!")
        return
    
    # Flatten detection data for CSV export
    export_data = []
    
    for _, row in df.iterrows():
        if 'detections' in row and isinstance(row['detections'], list):
            for detection in row['detections']:
                export_row = {
                    'timestamp': row['timestamp'],
                    'camera_location': row.get('camera_location', ''),
                    'filename': row.get('filename', ''),
                    'object_class': detection.get('class', ''),
                    'confidence': detection.get('confidence', 0),
                    'bbox_x1': detection.get('bbox', {}).get('x1', 0),
                    'bbox_y1': detection.get('bbox', {}).get('y1', 0),
                    'bbox_x2': detection.get('bbox', {}).get('x2', 0),
                    'bbox_y2': detection.get('bbox', {}).get('y2', 0),
                    'bbox_width': detection.get('bbox', {}).get('width', 0),
                    'bbox_height': detection.get('bbox', {}).get('height', 0),
                }
                export_data.append(export_row)
    
    if export_data:
        export_df = pd.DataFrame(export_data)
        export_df.to_csv(output_file, index=False)
        print(f"\nExported {len(export_data)} detections to {output_file}")
    else:
        print("No detections to export!")

def main():
    parser = argparse.ArgumentParser(description='Analyze camera detection data')
    parser.add_argument('--hours', type=int, default=1, help='Hours of recent data to analyze')
    parser.add_argument('--export', help='Export detections to CSV file')
    parser.add_argument('--captures-dir', default='captures', help='Directory containing captures')
    
    args = parser.parse_args()
    
    print("Loading metadata...")
    df = load_metadata(args.captures_dir)
    
    if df.empty:
        print("No metadata found!")
        return
    
    analyze_activity(df, args.hours)
    analyze_by_camera(df, args.hours)
    find_busy_times(df)
    
    if args.export:
        export_detections(df, args.export)

if __name__ == "__main__":
    main() 