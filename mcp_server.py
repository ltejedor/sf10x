#!/usr/bin/env python3
"""
MCP Server for Camera Detection Data
Provides tools to query traffic and activity patterns from street cameras.
"""

import json
import os
import asyncio
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta
from dotenv import load_dotenv
from typing import Dict, List, Any, Optional
import logging

# Load environment variables
load_dotenv()

# MCP imports
try:
    from mcp.server import Server, NotificationOptions
    from mcp.server.models import InitializationOptions
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
except ImportError:
    print("MCP not installed. Install with: pip install mcp")
    exit(1)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class CameraDataQuery:
    def __init__(self):
        """Initialize database connection."""
        self.connection_string = os.getenv('SUPABASE_DIRECT_CONNECTION')
        if not self.connection_string:
            raise ValueError("SUPABASE_DIRECT_CONNECTION not found in environment variables")
        
        self.conn = None
        self.connect()

    def connect(self):
        """Connect to Supabase PostgreSQL database."""
        try:
            if hasattr(self, 'conn') and self.conn and self.conn.closed == 0:
                self.conn.close()
            
            self.conn = psycopg2.connect(
                self.connection_string,
                application_name="sf_traffic_mcp_server"
            )
            self.conn.autocommit = False  # We'll handle transactions manually
            logger.info("Connected to Supabase database")
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            raise

    def execute_query(self, query: str, params: tuple = ()) -> List[Dict]:
        """Execute a query and return results."""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                # Check if connection is still valid
                if self.conn.closed != 0:
                    logger.info("Connection closed, reconnecting...")
                    self.connect()
                
                with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(query, params)
                    results = [dict(row) for row in cur.fetchall()]
                    self.conn.commit()  # Commit successful queries
                    return results
                    
            except Exception as e:
                logger.error(f"Query error (attempt {attempt + 1}): {e}")
                
                # Rollback the transaction to recover from aborted state
                try:
                    self.conn.rollback()
                except:
                    pass
                
                # If this was the last attempt or a serious error, reconnect
                if attempt == max_retries - 1 or "connection" in str(e).lower():
                    try:
                        self.connect()
                    except Exception as reconnect_error:
                        logger.error(f"Failed to reconnect: {reconnect_error}")
                        return []
                else:
                    # Wait a bit before retrying
                    import time
                    time.sleep(0.5)
        
        return []

    def get_current_conditions(self, hours: int = 1, location_filter: str = None) -> Dict:
        """Get current traffic/activity conditions."""
        where_clause = "WHERE timestamp > %s"
        params = [datetime.now() - timedelta(hours=hours)]
        
        if location_filter:
            where_clause += " AND LOWER(street_name) LIKE LOWER(%s)"
            params.append(f"%{location_filter}%")
        
        query = f"""
            SELECT 
                street_name,
                COUNT(*) as observations,
                SUM((data->>'total_objects')::int) as total_objects,
                AVG((data->>'total_objects')::int) as avg_objects_per_frame,
                SUM(CASE WHEN data->'object_counts'->>'car' IS NOT NULL 
                    THEN (data->'object_counts'->>'car')::int ELSE 0 END) as cars,
                SUM(CASE WHEN data->'object_counts'->>'person' IS NOT NULL 
                    THEN (data->'object_counts'->>'person')::int ELSE 0 END) as people,
                SUM(CASE WHEN data->'object_counts'->>'truck' IS NOT NULL 
                    THEN (data->'object_counts'->>'truck')::int ELSE 0 END) as trucks,
                MAX(timestamp) as last_seen,
                latitude,
                longitude
            FROM ml_insights 
            {where_clause}
            GROUP BY street_name, latitude, longitude
            ORDER BY total_objects DESC
        """
        
        return {"current_conditions": self.execute_query(query, params)}

    def get_historical_patterns(self, location: str = None, days_back: int = 7) -> Dict:
        """Get historical activity patterns by hour of day."""
        where_clause = "WHERE timestamp > %s"
        params = [datetime.now() - timedelta(days=days_back)]
        
        if location:
            where_clause += " AND LOWER(street_name) LIKE LOWER(%s)"
            params.append(f"%{location}%")
        
        query = f"""
            SELECT 
                EXTRACT(hour FROM timestamp) as hour_of_day,
                EXTRACT(dow FROM timestamp) as day_of_week,
                street_name,
                COUNT(*) as observations,
                AVG((data->>'total_objects')::int) as avg_objects,
                SUM(CASE WHEN data->'object_counts'->>'car' IS NOT NULL 
                    THEN (data->'object_counts'->>'car')::int ELSE 0 END) as total_cars,
                SUM(CASE WHEN data->'object_counts'->>'person' IS NOT NULL 
                    THEN (data->'object_counts'->>'person')::int ELSE 0 END) as total_people
            FROM ml_insights 
            {where_clause}
            GROUP BY hour_of_day, day_of_week, street_name
            ORDER BY street_name, day_of_week, hour_of_day
        """
        
        return {"historical_patterns": self.execute_query(query, params)}

    def compare_current_vs_historical(self, location: str = None, current_hours: int = 1) -> Dict:
        """Compare current activity to historical averages."""
        # Get current data
        current = self.get_current_conditions(current_hours, location)
        
        # Get historical averages for same time period
        now = datetime.now()
        hour_of_day = now.hour
        day_of_week = now.weekday()
        
        where_clause = """
            WHERE EXTRACT(hour FROM timestamp) = %s 
            AND EXTRACT(dow FROM timestamp) = %s
            AND timestamp < %s - INTERVAL '1 day'
        """
        params = [hour_of_day, day_of_week, now]
        
        if location:
            where_clause += " AND LOWER(street_name) LIKE LOWER(%s)"
            params.append(f"%{location}%")
        
        historical_query = f"""
            SELECT 
                street_name,
                AVG((data->>'total_objects')::int) as historical_avg_objects,
                AVG(CASE WHEN data->'object_counts'->>'car' IS NOT NULL 
                    THEN (data->'object_counts'->>'car')::int ELSE 0 END) as historical_avg_cars,
                AVG(CASE WHEN data->'object_counts'->>'person' IS NOT NULL 
                    THEN (data->'object_counts'->>'person')::int ELSE 0 END) as historical_avg_people,
                COUNT(*) as historical_observations
            FROM ml_insights 
            {where_clause}
            GROUP BY street_name
        """
        
        historical = self.execute_query(historical_query, params)
        
        return {
            "current": current,
            "historical_same_time": historical,
            "comparison_time": f"{now.strftime('%A')} at {hour_of_day}:00"
        }

    def find_busy_quiet_areas(self, hours: int = 1) -> Dict:
        """Find the busiest and quietest areas currently."""
        query = """
            SELECT 
                street_name,
                SUM((data->>'total_objects')::int) as total_activity,
                COUNT(*) as observations,
                AVG((data->>'total_objects')::int) as avg_activity,
                latitude,
                longitude,
                MAX(timestamp) as last_update
            FROM ml_insights 
            WHERE timestamp > %s
            GROUP BY street_name, latitude, longitude
            HAVING COUNT(*) >= 3  -- Only include areas with sufficient data
            ORDER BY total_activity DESC
        """
        
        params = [datetime.now() - timedelta(hours=hours)]
        results = self.execute_query(query, params)
        
        if not results:
            return {"busy_areas": [], "quiet_areas": []}
        
        # Split into busy (top 30%) and quiet (bottom 30%)
        total_locations = len(results)
        busy_cutoff = max(1, total_locations // 3)
        quiet_cutoff = max(1, total_locations // 3)
        
        return {
            "busy_areas": results[:busy_cutoff],
            "quiet_areas": results[-quiet_cutoff:],
            "analysis_period_hours": hours
        }

    def get_activity_trends(self, location: str = None, hours: int = 6) -> Dict:
        """Get activity trends over time."""
        where_clause = "WHERE timestamp > %s"
        params = [datetime.now() - timedelta(hours=hours)]
        
        if location:
            where_clause += " AND LOWER(street_name) LIKE LOWER(%s)"
            params.append(f"%{location}%")
        
        query = f"""
            SELECT 
                DATE_TRUNC('hour', timestamp) as hour_bucket,
                street_name,
                SUM((data->>'total_objects')::int) as total_objects,
                SUM(CASE WHEN data->'object_counts'->>'car' IS NOT NULL 
                    THEN (data->'object_counts'->>'car')::int ELSE 0 END) as cars,
                SUM(CASE WHEN data->'object_counts'->>'person' IS NOT NULL 
                    THEN (data->'object_counts'->>'person')::int ELSE 0 END) as people,
                COUNT(*) as observations
            FROM ml_insights 
            {where_clause}
            GROUP BY hour_bucket, street_name
            ORDER BY street_name, hour_bucket
        """
        
        return {"trends": self.execute_query(query, params)}

    def custom_query(self, conditions: str, limit: int = 100) -> Dict:
        """Execute a custom query with safety restrictions."""
        # Basic SQL injection protection
        dangerous_keywords = ['DROP', 'DELETE', 'UPDATE', 'INSERT', 'ALTER', 'CREATE', 'TRUNCATE']
        if any(keyword in conditions.upper() for keyword in dangerous_keywords):
            return {"error": "Query contains potentially dangerous operations"}
        
        base_query = f"""
            SELECT 
                street_name,
                timestamp,
                (data->>'total_objects')::int as total_objects,
                data->'object_counts' as object_counts,
                latitude,
                longitude
            FROM ml_insights 
            WHERE {conditions}
            ORDER BY timestamp DESC
            LIMIT %s
        """
        
        try:
            return {"results": self.execute_query(base_query, (limit,))}
        except Exception as e:
            return {"error": f"Query failed: {str(e)}"}

def create_visualization(plot_type: str, data: dict, title: str, filename: str = None) -> dict:
    """Create a Python visualization and save it to file."""
    try:
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        import pandas as pd
        import numpy as np
        from datetime import datetime
        
        # Create figure and axis
        plt.style.use('default')
        fig, ax = plt.subplots(figsize=(12, 8))
        fig.patch.set_facecolor('white')
        
        # Set default filename if not provided
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"sf_traffic_{plot_type}_{timestamp}.png"
        
        # Ensure visualizations directory exists
        viz_dir = "visualizations"
        os.makedirs(viz_dir, exist_ok=True)
        filepath = os.path.join(viz_dir, filename)
        
        # Handle different plot types
        plot_type = plot_type.lower().strip()
        
        if 'bar' in plot_type or 'column' in plot_type:
            # Handle different data formats flexibly
            streets = []
            values = []
            
            # Direct format: {"streets": [...], "activity": [...]}
            if 'streets' in data and 'activity' in data:
                streets = data['streets'][:15]
                values = data['activity'][:15]
            # Database format: {"current_conditions": [...]}
            elif 'current_conditions' in data:
                locations = data['current_conditions'][:15]
                streets = [loc.get('street_name', 'Unknown')[:20] for loc in locations]
                values = [loc.get('total_objects', 0) for loc in locations]
            # Busy/quiet areas format
            elif 'busy_areas' in data:
                all_areas = data.get('busy_areas', []) + data.get('quiet_areas', [])
                streets = [area.get('street_name', 'Unknown')[:20] for area in all_areas[:15]]
                values = [float(area.get('avg_activity', 0)) for area in all_areas[:15]]
            # Simple list format
            elif isinstance(data, list):
                streets = [f"Location {i+1}" for i in range(min(15, len(data)))]
                values = data[:15]
            else:
                # Fallback - try to extract any numeric data
                for key, val in data.items():
                    if isinstance(val, list) and val:
                        if isinstance(val[0], (int, float)):
                            streets = [f"Item {i+1}" for i in range(min(15, len(val)))]
                            values = val[:15]
                            break
                        elif isinstance(val[0], dict):
                            # Extract from list of dicts
                            streets = [item.get('name', f"Item {i+1}")[:20] for i, item in enumerate(val[:15])]
                            values = [item.get('value', item.get('count', 0)) for item in val[:15]]
                            break
            
            if streets and values and len(streets) == len(values):
                bars = ax.bar(range(len(streets)), values, color='#667eea', alpha=0.8, edgecolor='white', linewidth=1)
                
                ax.set_xlabel('Locations', fontsize=12)
                ax.set_ylabel('Activity Level', fontsize=12)
                ax.set_title(title, fontsize=16, fontweight='bold', pad=20)
                ax.set_xticks(range(len(streets)))
                ax.set_xticklabels(streets, rotation=45, ha='right')
                ax.grid(True, alpha=0.3, axis='y')
                
                # Add value labels on bars
                for i, (bar, value) in enumerate(zip(bars, values)):
                    height = bar.get_height()
                    if height > 0:
                        ax.text(bar.get_x() + bar.get_width()/2., height + max(values) * 0.01,
                               f'{value:.1f}' if isinstance(value, float) else f'{int(value)}',
                               ha='center', va='bottom', fontsize=10, fontweight='bold')
            else:
                # No valid data found
                ax.text(0.5, 0.5, 'No data available to plot', transform=ax.transAxes,
                       ha='center', va='center', fontsize=14, color='red')
        
        elif 'line' in plot_type or 'trend' in plot_type or 'time' in plot_type:
            trends = data.get('trends', [])
            if trends:
                df = pd.DataFrame(trends)
                if 'hour_bucket' in df.columns:
                    df['hour_bucket'] = pd.to_datetime(df['hour_bucket'])
                    df = df.sort_values('hour_bucket')
                    
                    # Group by hour to sum all locations
                    hourly_data = df.groupby('hour_bucket').agg({
                        'total_objects': 'sum',
                        'cars': 'sum', 
                        'people': 'sum'
                    }).reset_index()
                    
                    ax.plot(hourly_data['hour_bucket'], hourly_data['total_objects'], 
                           marker='o', linewidth=3, markersize=8, color='#667eea', label='Total Activity')
                    ax.fill_between(hourly_data['hour_bucket'], hourly_data['total_objects'], 
                                   alpha=0.3, color='#667eea')
                    
                    ax.set_xlabel('Time', fontsize=12)
                    ax.set_ylabel('Total Objects Detected', fontsize=12)
                    ax.set_title(title, fontsize=16, fontweight='bold', pad=20)
                    ax.grid(True, alpha=0.3)
                    ax.legend()
                    
                    # Format x-axis dates
                    ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))
                    plt.setp(ax.xaxis.get_majorticklabels(), rotation=45)
        
        elif 'scatter' in plot_type or 'location' in plot_type:
            locations = data.get('current_conditions', [])
            if locations:
                lats = [float(loc.get('latitude', 0)) for loc in locations]
                lons = [float(loc.get('longitude', 0)) for loc in locations]
                activity = [loc.get('total_objects', 0) for loc in locations]
                
                scatter = ax.scatter(lons, lats, c=activity, s=[max(50, a*10) for a in activity], 
                                   alpha=0.7, cmap='Reds', edgecolors='black', linewidth=1)
                
                ax.set_xlabel('Longitude', fontsize=12)
                ax.set_ylabel('Latitude', fontsize=12)
                ax.set_title(title, fontsize=16, fontweight='bold', pad=20)
                ax.grid(True, alpha=0.3)
                
                # Add colorbar
                cbar = plt.colorbar(scatter, ax=ax)
                cbar.set_label('Activity Level', fontsize=12)
                
                # Add annotations for high activity areas
                for i, loc in enumerate(locations[:5]):  # Top 5 only
                    if loc.get('total_objects', 0) > 0:
                        ax.annotate(loc.get('street_name', 'Unknown')[:15], 
                                   (lons[i], lats[i]), xytext=(5, 5), 
                                   textcoords='offset points', fontsize=9,
                                   bbox=dict(boxstyle='round,pad=0.3', facecolor='yellow', alpha=0.7))
        
        elif 'pie' in plot_type:
            locations = data.get('current_conditions', [])[:8]  # Top 8 for readability
            if locations:
                streets = [loc.get('street_name', 'Unknown')[:15] for loc in locations]
                activity = [loc.get('total_objects', 0) for loc in locations]
                
                colors = plt.cm.Set3(np.linspace(0, 1, len(streets)))
                wedges, texts, autotexts = ax.pie(activity, labels=streets, autopct='%1.1f%%',
                                                 colors=colors, startangle=90)
                
                ax.set_title(title, fontsize=16, fontweight='bold', pad=20)
                
                # Improve text readability
                for autotext in autotexts:
                    autotext.set_color('black')
                    autotext.set_fontweight('bold')
        
        else:
            # Default to simple bar chart - use same flexible approach
            streets = []
            values = []
            
            if 'streets' in data and 'activity' in data:
                streets = data['streets'][:10]
                values = data['activity'][:10]
            elif 'current_conditions' in data:
                locations = data['current_conditions'][:10]
                streets = [loc.get('street_name', 'Unknown')[:20] for loc in locations]
                values = [loc.get('total_objects', 0) for loc in locations]
            else:
                # Try to find any usable data
                for key, val in data.items():
                    if isinstance(val, list) and val:
                        if isinstance(val[0], (int, float)):
                            streets = [f"Item {i+1}" for i in range(min(10, len(val)))]
                            values = val[:10]
                            break
            
            if streets and values:
                bars = ax.bar(streets, values, color='#667eea', alpha=0.8)
                ax.set_xlabel('Categories', fontsize=12)
                ax.set_ylabel('Values', fontsize=12)
                ax.set_title(title, fontsize=16, fontweight='bold', pad=20)
                ax.grid(True, alpha=0.3)
                plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')
                
                # Add value labels
                for bar, value in zip(bars, values):
                    height = bar.get_height()
                    if height > 0:
                        ax.text(bar.get_x() + bar.get_width()/2., height + max(values) * 0.01,
                               f'{value:.1f}' if isinstance(value, float) else f'{int(value)}',
                               ha='center', va='bottom', fontsize=10)
            else:
                ax.text(0.5, 0.5, 'No valid data to visualize', transform=ax.transAxes,
                       ha='center', va='center', fontsize=14, color='red')
        
        # Add timestamp
        timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fig.text(0.99, 0.01, f'Generated: {timestamp_str}', ha='right', va='bottom', 
                fontsize=8, alpha=0.7)
        
        # Adjust layout and save
        plt.tight_layout()
        plt.savefig(filepath, dpi=300, bbox_inches='tight', facecolor='white')
        plt.close()
        
        return {
            "success": True,
            "filepath": filepath,
            "filename": filename,
            "message": f"Created {plot_type} visualization: {title}",
            "plot_type": plot_type
        }
        
    except Exception as e:
        logger.error(f"Visualization error: {e}")
        return {"error": f"Failed to create visualization: {str(e)}"}

# Initialize database connection
db = CameraDataQuery()

# Create MCP server
server = Server("camera-data-mcp")

@server.list_tools()
async def list_tools() -> list[Tool]:
    """List available tools."""
    return [
        Tool(
            name="get_current_traffic",
            description="Get current traffic and activity conditions from street cameras. Use for questions about current safety, busyness, or activity levels.",
            inputSchema={
                "type": "object",
                "properties": {
                    "hours": {
                        "type": "integer", 
                        "description": "Hours to look back (default: 1)",
                        "default": 1
                    },
                    "location": {
                        "type": "string", 
                        "description": "Filter by location/street name (partial match)"
                    }
                }
            }
        ),
        Tool(
            name="get_historical_patterns",
            description="Get historical activity patterns by hour and day. Use to understand typical busy/quiet times for locations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string", 
                        "description": "Filter by location/street name (partial match)"
                    },
                    "days_back": {
                        "type": "integer", 
                        "description": "Days of history to analyze (default: 7)",
                        "default": 7
                    }
                }
            }
        ),
        Tool(
            name="compare_current_vs_typical",
            description="Compare current activity to historical averages for the same time. Use to determine if current conditions are typical or unusual.",
            inputSchema={
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string", 
                        "description": "Filter by location/street name (partial match)"
                    },
                    "current_hours": {
                        "type": "integer", 
                        "description": "Hours of current data to compare (default: 1)",
                        "default": 1
                    }
                }
            }
        ),
        Tool(
            name="find_busy_quiet_areas",
            description="Find the busiest and quietest areas currently. Use to recommend where to go or avoid.",
            inputSchema={
                "type": "object",
                "properties": {
                    "hours": {
                        "type": "integer", 
                        "description": "Hours to analyze (default: 1)",
                        "default": 1
                    }
                }
            }
        ),
        Tool(
            name="get_activity_trends",
            description="Get activity trends over time. Use to see how activity has changed recently.",
            inputSchema={
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string", 
                        "description": "Filter by location/street name (partial match)"
                    },
                    "hours": {
                        "type": "integer", 
                        "description": "Hours to analyze trends (default: 6)",
                        "default": 6
                    }
                }
            }
        ),
        Tool(
            name="query_detections",
            description="Execute a custom query on the detection data. Use for specific questions not covered by other tools. Only SELECT queries allowed.",
            inputSchema={
                "type": "object",
                "properties": {
                    "conditions": {
                        "type": "string", 
                        "description": "WHERE clause conditions (without 'WHERE'). Example: 'timestamp > NOW() - INTERVAL \\'2 hours\\' AND street_name LIKE \\'%Columbus%\\''",
                        "required": True
                    },
                    "limit": {
                        "type": "integer", 
                        "description": "Maximum number of results (default: 100)",
                        "default": 100
                    }
                }
            }
        ),
        Tool(
            name="create_chart",
            description="Create a Python visualization (chart/plot) and save to file. Supports bar, line, scatter, pie charts and more.",
            inputSchema={
                "type": "object",
                "properties": {
                    "plot_type": {
                        "type": "string",
                        "description": "Type of plot: 'bar', 'line', 'scatter', 'pie', 'trend', 'timeline', etc. Will intelligently match similar terms."
                    },
                    "data": {
                        "type": "object",
                        "description": "Data to visualize (camera/traffic data from other tools)"
                    },
                    "title": {
                        "type": "string",
                        "description": "Title for the visualization"
                    },
                    "filename": {
                        "type": "string",
                        "description": "Optional filename (will auto-generate if not provided)"
                    }
                },
                "required": ["plot_type", "data", "title"]
            }
        )
    ]

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Handle tool calls."""
    try:
        if name == "get_current_traffic":
            result = db.get_current_conditions(
                hours=arguments.get("hours", 1),
                location_filter=arguments.get("location")
            )
        elif name == "get_historical_patterns":
            result = db.get_historical_patterns(
                location=arguments.get("location"),
                days_back=arguments.get("days_back", 7)
            )
        elif name == "compare_current_vs_typical":
            result = db.compare_current_vs_historical(
                location=arguments.get("location"),
                current_hours=arguments.get("current_hours", 1)
            )
        elif name == "find_busy_quiet_areas":
            result = db.find_busy_quiet_areas(
                hours=arguments.get("hours", 1)
            )
        elif name == "get_activity_trends":
            result = db.get_activity_trends(
                location=arguments.get("location"),
                hours=arguments.get("hours", 6)
            )
        elif name == "query_detections":
            result = db.custom_query(
                conditions=arguments["conditions"],
                limit=arguments.get("limit", 100)
            )
        elif name == "create_chart":
            result = create_visualization(
                plot_type=arguments["plot_type"],
                data=arguments["data"],
                title=arguments["title"],
                filename=arguments.get("filename")
            )
        else:
            result = {"error": f"Unknown tool: {name}"}
        
        return [TextContent(type="text", text=json.dumps(result, indent=2, default=str))]
    
    except Exception as e:
        logger.error(f"Tool call error: {e}")
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]

async def main():
    """Run the MCP server."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="camera-data",
                server_version="1.0.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities=None,
                ),
            ),
        )

if __name__ == "__main__":
    asyncio.run(main()) 