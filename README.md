# RTSP Camera Capture Server with Object Detection

A Python server that continuously captures images from multiple RTSP camera streams, detects objects (cars, people, trucks, buses, motorcycles), and saves them with metadata for hackathon projects.

## Features

- **Multi-stream capture**: Connects to all RTSP cameras from CSV simultaneously
- **Object detection**: Uses YOLOv8n to detect cars, people, and vehicles in real-time
- **Low-quality images**: Saves space by reducing JPEG quality (default 50%)
- **Rich metadata**: Records timestamps, locations, camera info, and detection results
- **Automatic reconnection**: Handles network issues and stream drops
- **Organized storage**: Creates separate folders for each camera location
- **Analysis tools**: Included script to analyze detection patterns
- **Graceful shutdown**: Handles Ctrl+C and system signals properly

## Quick Start

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the server**:
   ```bash
   python camera_server.py
   ```

3. **Custom settings**:
   ```bash
   # Capture every 5 seconds with 30% quality
   python camera_server.py --interval 5 --quality 30
   
   # Disable object detection (faster, less CPU usage)
   python camera_server.py --no-detection
   
   # Use different CSV file
   python camera_server.py --csv my_cameras.csv
   ```

4. **Analyze detection data**:
   ```bash
   # Analyze last hour of activity
   python analyze_detections.py
   
   # Analyze last 6 hours
   python analyze_detections.py --hours 6
   
   # Export detections to CSV
   python analyze_detections.py --export detections.csv
   ```

5. **Upload to Supabase** (requires .env file with database credentials):
   ```bash
   # Upload new detection data to Supabase
   python upload_to_supabase.py
   
   # Preview what would be uploaded (dry run)
   python upload_to_supabase.py --dry-run
   
   # Show summary of uploaded data
   python upload_to_supabase.py --summary
   ```

## Output Structure

```
captures/
├── Columbus_and_Lombard/
│   ├── 20241201_143022.jpg
│   ├── 20241201_143025.jpg
│   └── metadata.jsonl
├── S_Park_St/
│   ├── 20241201_143023.jpg
│   └── metadata.jsonl
└── ...
```

## Metadata Format

Each camera folder contains a `metadata.jsonl` file with one JSON object per line:

```json
{
  "timestamp": "2024-12-01T14:30:22.123456",
  "filename": "20241201_143022.jpg",
  "camera_location": "Columbus and Lombard",
  "latitude": 37.80310864,
  "longitude": -122.414125,
  "rtsp_url": "rtsp://hack:sf10xhack@24.23.132.77:8080/cam/realmonitor?channel=1&subtype=0",
  "file_path": "captures/Columbus_and_Lombard/20241201_143022.jpg",
  "image_quality": 50,
  "detection_enabled": true,
  "detections": [
    {
      "class": "person",
      "confidence": 0.847,
      "bbox": {"x1": 123, "y1": 45, "x2": 178, "y2": 234, "width": 55, "height": 189}
    },
    {
      "class": "car",
      "confidence": 0.923,
      "bbox": {"x1": 200, "y1": 150, "x2": 350, "y2": 220, "width": 150, "height": 70}
    }
  ],
  "object_counts": {"person": 1, "car": 1},
  "total_objects": 2
}
```

## Command Line Options

### Camera Server
- `--csv`: CSV file with camera data (default: cameras.csv)
- `--interval`: Seconds between captures (default: 3)
- `--quality`: JPEG quality 1-100 (default: 50)
- `--no-detection`: Disable object detection (faster, uses less CPU)
- `--status`: Show server configuration and exit

### Analysis Tool
- `--hours`: Hours of recent data to analyze (default: 1)
- `--export`: Export detections to CSV file
- `--captures-dir`: Directory containing captures (default: captures)

### Supabase Uploader
- `--dry-run`: Preview what would be uploaded without uploading
- `--summary`: Show summary of data already in Supabase
- `--force`: Upload all records (ignore duplicate detection)
- `--captures-dir`: Directory containing captures (default: captures)

## Stopping the Server

Press `Ctrl+C` or send SIGTERM signal to gracefully shut down all camera threads.

## Database Integration

The project includes a Supabase uploader that pushes detection results to a PostgreSQL database for further analysis and visualization.

### Setup
1. Create a `.env` file with your Supabase credentials:
   ```env
   SUPABASE_DIRECT_CONNECTION=postgresql://postgres:password@db.project.supabase.co:5432/postgres
   SUPABASE_ANON_KEY=your_anon_key_here
   ```

2. The uploader automatically:
   - Avoids duplicate uploads using content hashing
   - Generates unique camera IDs from street names and IP addresses  
   - Transforms detection data to match the `ml_insights` schema
   - Provides upload summaries and statistics

### Database Schema
Data is stored in the `ml_insights` table with indexed fields for efficient querying by:
- Camera location and time
- Object detection results
- Geographic coordinates
- Model type and version

## Logs

Server activity is logged to both console and `camera_server.log` file. 

## MCP Server for AI Assistants

The project includes an MCP (Model Context Protocol) server that provides AI assistants with tools to query your camera detection database.

### Setup MCP Server

1. **Install MCP dependency**:
   ```bash
   pip install mcp
   ```

2. **Run the MCP server**:
   ```bash
   python mcp_server.py
   ```

### Available Tools

The MCP server provides these tools for AI assistants:

- **`get_current_traffic`**: Current traffic/activity conditions by location
- **`get_historical_patterns`**: Historical patterns by time of day and day of week  
- **`compare_current_vs_typical`**: Compare current vs historical averages
- **`find_busy_quiet_areas`**: Find busiest and quietest areas right now
- **`get_activity_trends`**: Activity trends over recent hours
- **`query_detections`**: Custom SQL queries (SELECT only)
- **`create_web_visualization`**: Create interactive web dashboards, maps, and charts

### Example Questions You Can Ask

With the MCP server running, AI assistants can answer questions like:

- *"Is it safe to ride my bike right now in terms of traffic?"*
- *"Do you think restaurants around Columbus and Lombard will be busy?"*
- *"What's the quietest area to walk right now?"*
- *"How does current traffic compare to typical Tuesday afternoon patterns?"*
- *"Show me activity trends for the last 6 hours near Grant and Green"*
- *"Create a map showing current traffic conditions"*
- *"Generate a dashboard with current activity statistics"*

### Web Visualizations

The MCP server includes a built-in web visualization engine that creates interactive dashboards:

- **🗺️ Interactive Maps**: San Francisco street cameras with real-time activity indicators
- **📊 Charts & Graphs**: Bar charts, line graphs, and timeline visualizations  
- **📋 Dashboards**: Summary statistics and key metrics at a glance
- **🔥 Heatmaps**: Activity intensity across different areas
- **⏰ Timeline Views**: Activity trends over time

Visualizations automatically open in your browser and use modern web technologies like Leaflet maps and Chart.js.

### Integration with AI Assistants

Connect the MCP server to compatible AI assistants (Claude Desktop, etc.) to get real-time insights about street activity, traffic patterns, and area recommendations based on your camera network data. The AI can now create visual dashboards to better answer your questions! 