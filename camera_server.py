#!/usr/bin/env python3
"""
RTSP Camera Capture Server with Object Detection
Captures images from multiple RTSP streams, detects objects, and saves them with metadata.
"""

import cv2
import pandas as pd
import os
import json
import time
import threading
from datetime import datetime
from pathlib import Path
import logging
from typing import Dict, List, Tuple, Optional
import queue
import signal
import sys

try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    print("Warning: ultralytics not installed. Object detection disabled.")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('camera_server.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class CameraCapture:
    def __init__(self, camera_data: Dict, capture_interval: int = 3, image_quality: int = 50, enable_detection: bool = True):
        """
        Initialize camera capture for a single RTSP stream.
        
        Args:
            camera_data: Dictionary containing camera info from CSV
            capture_interval: Seconds between captures
            image_quality: JPEG quality (1-100, lower = smaller files)
            enable_detection: Whether to run object detection
        """
        self.camera_data = camera_data
        self.capture_interval = capture_interval
        self.image_quality = image_quality
        self.enable_detection = enable_detection and YOLO_AVAILABLE
        self.running = False
        self.cap = None
        
        # Initialize YOLO model for detection
        self.model = None
        if self.enable_detection:
            try:
                self.model = YOLO('yolov8n.pt')  # Downloads automatically on first run
                logger.info(f"YOLOv8n model loaded for {self.camera_data['Streets']}")
            except Exception as e:
                logger.warning(f"Failed to load YOLO model for {self.camera_data['Streets']}: {e}")
                self.enable_detection = False
        
        # Create camera-specific directory
        safe_name = self.camera_data['Streets'].replace(' ', '_').replace('/', '_')
        self.output_dir = Path(f"captures/{safe_name}")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Metadata file
        self.metadata_file = self.output_dir / "metadata.jsonl"
        
        # Classes we care about: person (0) and car (2), truck (7), bus (5), motorcycle (3)
        self.target_classes = {0: 'person', 2: 'car', 3: 'motorcycle', 5: 'bus', 7: 'truck'}

    def connect(self) -> bool:
        """Connect to RTSP stream."""
        try:
            rtsp_url = self.camera_data['RTSP']
            logger.info(f"Connecting to {self.camera_data['Streets']}: {rtsp_url}")
            
            self.cap = cv2.VideoCapture(rtsp_url)
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # Reduce buffer to get latest frame
            
            # Test connection
            ret, frame = self.cap.read()
            if ret:
                logger.info(f"Successfully connected to {self.camera_data['Streets']}")
                return True
            else:
                logger.error(f"Failed to read from {self.camera_data['Streets']}")
                return False
                
        except Exception as e:
            logger.error(f"Error connecting to {self.camera_data['Streets']}: {e}")
            return False

    def run_detection(self, frame) -> List[Dict]:
        """Run object detection on frame and return detections for cars and people."""
        detections = []
        
        if not self.enable_detection or not self.model:
            return detections
            
        try:
            # Run inference
            results = self.model(frame, verbose=False)
            
            # Process results
            for r in results:
                boxes = r.boxes
                if boxes is not None:
                    for box in boxes:
                        # Get class ID and confidence
                        class_id = int(box.cls[0])
                        confidence = float(box.conf[0])
                        
                        # Only keep detections for our target classes with good confidence
                        if class_id in self.target_classes and confidence > 0.3:
                            # Get bounding box coordinates
                            x1, y1, x2, y2 = box.xyxy[0].tolist()
                            
                            detection = {
                                'class': self.target_classes[class_id],
                                'confidence': round(confidence, 3),
                                'bbox': {
                                    'x1': round(x1),
                                    'y1': round(y1),
                                    'x2': round(x2),
                                    'y2': round(y2),
                                    'width': round(x2 - x1),
                                    'height': round(y2 - y1)
                                }
                            }
                            detections.append(detection)
            
        except Exception as e:
            logger.error(f"Error running detection for {self.camera_data['Streets']}: {e}")
            
        return detections

    def capture_image(self) -> bool:
        """Capture and save a single image with metadata and object detection."""
        try:
            if not self.cap or not self.cap.isOpened():
                return False
                
            ret, frame = self.cap.read()
            if not ret:
                return False
            
            # Run object detection
            detections = self.run_detection(frame)
            
            # Generate timestamp and filename
            timestamp = datetime.now()
            filename = f"{timestamp.strftime('%Y%m%d_%H%M%S')}.jpg"
            filepath = self.output_dir / filename
            
            # Save image with reduced quality
            cv2.imwrite(
                str(filepath), 
                frame, 
                [cv2.IMWRITE_JPEG_QUALITY, self.image_quality]
            )
            
            # Count objects by type
            object_counts = {}
            for detection in detections:
                obj_class = detection['class']
                object_counts[obj_class] = object_counts.get(obj_class, 0) + 1
            
            # Save metadata
            metadata = {
                'timestamp': timestamp.isoformat(),
                'filename': filename,
                'camera_location': self.camera_data['Streets'],
                'latitude': self.camera_data['lat'],
                'longitude': self.camera_data['lon'],
                'rtsp_url': self.camera_data['RTSP'],
                'file_path': str(filepath),
                'image_quality': self.image_quality,
                'detection_enabled': self.enable_detection,
                'detections': detections,
                'object_counts': object_counts,
                'total_objects': len(detections)
            }
            
            # Append metadata to JSONL file
            with open(self.metadata_file, 'a') as f:
                f.write(json.dumps(metadata) + '\n')
            
            # Log interesting detections
            if detections:
                count_str = ', '.join([f"{count} {obj}" for obj, count in object_counts.items()])
                logger.info(f"Detected objects at {self.camera_data['Streets']}: {count_str}")
            
            logger.debug(f"Captured image from {self.camera_data['Streets']}: {filename}")
            return True
            
        except Exception as e:
            logger.error(f"Error capturing from {self.camera_data['Streets']}: {e}")
            return False

    def run(self):
        """Main capture loop for this camera."""
        self.running = True
        
        while self.running:
            try:
                if not self.cap or not self.cap.isOpened():
                    if not self.connect():
                        logger.warning(f"Reconnection failed for {self.camera_data['Streets']}, retrying in 10s")
                        time.sleep(10)
                        continue
                
                if self.capture_image():
                    time.sleep(self.capture_interval)
                else:
                    logger.warning(f"Capture failed for {self.camera_data['Streets']}, reconnecting...")
                    self.disconnect()
                    time.sleep(5)
                    
            except Exception as e:
                logger.error(f"Unexpected error in capture loop for {self.camera_data['Streets']}: {e}")
                time.sleep(10)

    def disconnect(self):
        """Disconnect from RTSP stream."""
        if self.cap:
            self.cap.release()
            self.cap = None

    def stop(self):
        """Stop the capture loop."""
        self.running = False
        self.disconnect()

class CameraServer:
    def __init__(self, csv_file: str = 'cameras.csv', capture_interval: int = 3, image_quality: int = 50, enable_detection: bool = True):
        """
        Initialize the camera server.
        
        Args:
            csv_file: Path to CSV file with camera data
            capture_interval: Seconds between captures for each camera
            image_quality: JPEG quality (1-100)
            enable_detection: Whether to enable object detection
        """
        self.csv_file = csv_file
        self.capture_interval = capture_interval
        self.image_quality = image_quality
        self.enable_detection = enable_detection
        self.cameras: List[CameraCapture] = []
        self.threads: List[threading.Thread] = []
        self.running = False
        
        # Create output directory
        Path("captures").mkdir(exist_ok=True)
        
        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)

    def load_cameras(self):
        """Load camera data from CSV file."""
        try:
            df = pd.read_csv(self.csv_file)
            
            # Filter out empty rows
            df = df.dropna(subset=['RTSP'])
            
            logger.info(f"Loaded {len(df)} cameras from {self.csv_file}")
            
            for _, row in df.iterrows():
                camera_data = row.to_dict()
                camera = CameraCapture(
                    camera_data, 
                    self.capture_interval, 
                    self.image_quality,
                    self.enable_detection
                )
                self.cameras.append(camera)
                
        except Exception as e:
            logger.error(f"Error loading cameras from {self.csv_file}: {e}")
            sys.exit(1)

    def start(self):
        """Start capturing from all cameras."""
        logger.info("Starting camera server...")
        self.running = True
        
        self.load_cameras()
        
        # Start a thread for each camera
        for camera in self.cameras:
            thread = threading.Thread(target=camera.run, daemon=True)
            thread.start()
            self.threads.append(thread)
            
        logger.info(f"Started {len(self.cameras)} camera capture threads")
        
        # Keep main thread alive
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            self.stop()

    def stop(self):
        """Stop all camera captures."""
        logger.info("Stopping camera server...")
        self.running = False
        
        # Stop all cameras
        for camera in self.cameras:
            camera.stop()
        
        # Wait for threads to finish
        for thread in self.threads:
            thread.join(timeout=5)
            
        logger.info("Camera server stopped")

    def signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.stop()
        sys.exit(0)

    def status(self):
        """Print server status."""
        print(f"Camera Server Status:")
        print(f"- Running: {self.running}")
        print(f"- Cameras loaded: {len(self.cameras)}")
        print(f"- Capture interval: {self.capture_interval}s")
        print(f"- Image quality: {self.image_quality}%")
        print(f"- Object detection: {'Enabled' if self.enable_detection and YOLO_AVAILABLE else 'Disabled'}")
        print(f"- Output directory: captures/")

def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description='RTSP Camera Capture Server with Object Detection')
    parser.add_argument('--csv', default='cameras.csv', help='CSV file with camera data')
    parser.add_argument('--interval', type=int, default=3, help='Capture interval in seconds')
    parser.add_argument('--quality', type=int, default=50, help='JPEG quality (1-100)')
    parser.add_argument('--no-detection', action='store_true', help='Disable object detection')
    parser.add_argument('--status', action='store_true', help='Show server status')
    
    args = parser.parse_args()
    
    server = CameraServer(
        csv_file=args.csv,
        capture_interval=args.interval,
        image_quality=args.quality,
        enable_detection=not args.no_detection
    )
    
    if args.status:
        server.status()
        return
    
    try:
        server.start()
    except Exception as e:
        logger.error(f"Server error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main() 