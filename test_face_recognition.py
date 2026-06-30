"""
Test script for extracting and testing successful face recognition alerts.
"""
import os
import json
from dotenv import load_dotenv
from db_loader import DatabaseLoader


def test_successful_face_comparisons():
    """Test extraction of successful face comparison alerts."""
    load_dotenv()
    
    # Initialize database loader
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    try:
        # Connect to database
        db_loader.connect()
        print("✓ Database connection established")
        
        # Fetch successful face comparisons
        print("\nFetching successful face comparison alerts...")
        successful_faces = db_loader.fetch_successful_face_comparisons(limit=10)
        print(f"✓ Found {len(successful_faces)} successful face comparisons")
        
        if not successful_faces:
            print("No successful face comparisons found in database!")
            return
        
        # Display details for each successful face comparison
        for i, alert in enumerate(successful_faces, 1):
            print(f"\n{'='*60}")
            print(f"Alert {i}/{len(successful_faces)}")
            print(f"{'='*60}")
            
            print(f"Alert ID: {alert.get('id')}")
            print(f"Title: {alert.get('title', 'N/A')}")
            print(f"Application: {alert.get('application', 'N/A')}")
            print(f"Camera ID: {alert.get('camera_id', 'N/A')}")
            print(f"Date: {alert.get('date', 'N/A')}")
            
            # Check for image data
            image_b64 = db_loader.get_image_base64_from_alert(alert)
            if image_b64:
                print(f"✓ Image base64 found (length: {len(image_b64)} characters)")
            else:
                print("✗ No image base64 found")
            
            # Display dynamic data if available
            dynamic_data = alert.get('dynamic_data')
            if dynamic_data:
                print(f"Dynamic Data: {json.dumps(dynamic_data, indent=2, ensure_ascii=False)}")
            
            # Display other relevant fields
            print(f"Track ID: {alert.get('track_id', 'N/A')}")
            print(f"Origin: {alert.get('origin', 'N/A')}")
        
        print(f"\n{'='*60}")
        print(f"Test completed successfully!")
        print(f"Total successful face comparisons: {len(successful_faces)}")
        print(f"{'='*60}")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db_loader.close()
        print("\n✓ Database connection closed")


def test_face_comparison_with_pagination():
    """Test extracting face comparisons with pagination."""
    load_dotenv()
    
    # Initialize database loader
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    try:
        db_loader.connect()
        print("✓ Database connection established")
        
        # Fetch with pagination
        print("\nTesting pagination (5 per page)...")
        page_size = 5
        total_fetched = 0
        
        for page in range(3):  # Fetch 3 pages
            offset = page * page_size
            successful_faces = db_loader.fetch_successful_face_comparisons(
                limit=page_size, 
                offset=offset
            )
            
            if not successful_faces:
                print(f"✓ No more results on page {page + 1}")
                break
            
            print(f"\n--- Page {page + 1} (Offset: {offset}) ---")
            print(f"Found {len(successful_faces)} alerts")
            total_fetched += len(successful_faces)
            
            for alert in successful_faces:
                print(f"  • {alert.get('id')} - {alert.get('date')}")
        
        print(f"\n✓ Total alerts fetched: {total_fetched}")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db_loader.close()
        print("\n✓ Database connection closed")


def test_face_comparison_statistics():
    """Get statistics about successful face comparisons."""
    load_dotenv()
    
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    try:
        db_loader.connect()
        print("✓ Database connection established")
        
        # Fetch all successful face comparisons (or a large batch)
        print("\nFetching statistics on successful face comparisons...")
        successful_faces = db_loader.fetch_successful_face_comparisons(limit=1000)
        
        print(f"✓ Total successful face comparisons: {len(successful_faces)}")
        
        if not successful_faces:
            print("No data to analyze")
            return
        
        # Analyze statistics
        cameras = set()
        applications = set()
        dates_with_data = 0
        images_with_data = 0
        
        for alert in successful_faces:
            if alert.get('camera_id'):
                cameras.add(alert.get('camera_id'))
            if alert.get('application'):
                applications.add(alert.get('application'))
            if alert.get('date'):
                dates_with_data += 1
            if db_loader.get_image_base64_from_alert(alert):
                images_with_data += 1
        
        print(f"\n--- Statistics ---")
        print(f"Unique cameras: {len(cameras)}")
        if cameras:
            print(f"  Cameras: {', '.join(str(c) for c in list(cameras)[:5])}")
        print(f"Unique applications: {len(applications)}")
        if applications:
            print(f"  Applications: {', '.join(list(applications))}")
        print(f"Alerts with date: {dates_with_data}")
        print(f"Alerts with image data: {images_with_data}")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db_loader.close()
        print("\n✓ Database connection closed")



def test_face_low_comparison_scores():
    """Test extraction of low face comparison score alerts."""
    load_dotenv()
    
    # Initialize database loader
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    try:
        # Connect to database
        db_loader.connect()
        print("✓ Database connection established")
        
        # Fetch low comparison score alerts
        print("\nFetching low face comparison score alerts...")
        low_score_alerts = db_loader.fetch_face_low_comparison_scores(limit=10)
        print(f"✓ Found {len(low_score_alerts)} low comparison score alerts")
        
        if not low_score_alerts:
            print("No low comparison score alerts found in database!")
            return
        
        # Display details for each alert
        for i, alert in enumerate(low_score_alerts, 1):
            print(f"\n{'='*60}")
            print(f"Alert {i}/{len(low_score_alerts)}")
            print(f"{'='*60}")
            
            print(f"Alert ID: {alert.get('id')}")
            print(f"Title: {alert.get('title', 'N/A')}")
            print(f"Application: {alert.get('application', 'N/A')}")
            print(f"Camera ID: {alert.get('camera_id', 'N/A')}")
            print(f"Date: {alert.get('date', 'N/A')}")
            
            # Check for image data
            image_b64 = db_loader.get_image_base64_from_alert(alert)
            if image_b64:
                print(f"✓ Image base64 found (length: {len(image_b64)} characters)")
            else:
                print("✗ No image base64 found")
            
            # Display dynamic data if available
            dynamic_data = alert.get('dynamic_data')
            if dynamic_data:
                print(f"Dynamic Data: {json.dumps(dynamic_data, indent=2, ensure_ascii=False)}")
        
        print(f"\n{'='*60}")
        print(f"Test completed successfully!")
        print(f"Total low comparison score alerts: {len(low_score_alerts)}")
        print(f"{'='*60}")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db_loader.close()
        print("\n✓ Database connection closed")


def test_stranger_alerts():
    """Test extraction of stranger detection alerts."""
    load_dotenv()
    
    # Initialize database loader
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    try:
        # Connect to database
        db_loader.connect()
        print("✓ Database connection established")
        
        # Fetch stranger alerts
        print("\nFetching stranger detection alerts...")
        stranger_alerts = db_loader.fetch_stranger_alerts(limit=10)
        print(f"✓ Found {len(stranger_alerts)} stranger detection alerts")
        
        if not stranger_alerts:
            print("No stranger detection alerts found in database!")
            return
        
        # Display details for each alert
        for i, alert in enumerate(stranger_alerts, 1):
            print(f"\n{'='*60}")
            print(f"Alert {i}/{len(stranger_alerts)}")
            print(f"{'='*60}")
            
            print(f"Alert ID: {alert.get('id')}")
            print(f"Title: {alert.get('title', 'N/A')}")
            print(f"Application: {alert.get('application', 'N/A')}")
            print(f"Camera ID: {alert.get('camera_id', 'N/A')}")
            print(f"Date: {alert.get('date', 'N/A')}")
            
            # Check for image data
            image_b64 = db_loader.get_image_base64_from_alert(alert)
            if image_b64:
                print(f"✓ Image base64 found (length: {len(image_b64)} characters)")
            else:
                print("✗ No image base64 found")
            
            # Display dynamic data if available
            dynamic_data = alert.get('dynamic_data')
            if dynamic_data:
                print(f"Dynamic Data: {json.dumps(dynamic_data, indent=2, ensure_ascii=False)}")
        
        print(f"\n{'='*60}")
        print(f"Test completed successfully!")
        print(f"Total stranger detection alerts: {len(stranger_alerts)}")
        print(f"{'='*60}")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db_loader.close()
        print("\n✓ Database connection closed")


def test_face_low_comparison_scores_tail():
    """Test extraction of the oldest (tail) low face comparison score alerts."""
    load_dotenv()
    
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "141.145.214.172"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "postgres")
    )
    
    try:
        db_loader.connect()
        print("✓ Database connection established")
        
        print("\nFetching oldest (tail) low face comparison score alerts...")
        tail_alerts = db_loader.fetch_face_low_comparison_scores_tail(limit=40000)
        print(f"✓ Found {len(tail_alerts)} tail low comparison score alerts")
        
        if not tail_alerts:
            print("No tail low comparison score alerts found in database!")
            return
        
        for i, alert in enumerate(tail_alerts[:10], 1):
            print(f"\n{'='*60}")
            print(f"Alert {i}/{len(tail_alerts)} (oldest first)")
            print(f"{'='*60}")
            print(f"Alert ID: {alert.get('id')}")
            print(f"Date: {alert.get('date', 'N/A')}")
            print(f"Camera ID: {alert.get('camera_id', 'N/A')}")
            image_b64 = db_loader.get_image_base64_from_alert(alert)
            if image_b64:
                print(f"✓ Image base64 found (length: {len(image_b64)} characters)")
            else:
                print("✗ No image base64 found")
            dynamic_data = alert.get('dynamic_data')
            if dynamic_data:
                print(f"Dynamic Data: {json.dumps(dynamic_data, indent=2, ensure_ascii=False)}")
        
        print(f"\n{'='*60}")
        print("Test completed successfully!")
        print(f"Total tail low comparison score alerts: {len(tail_alerts)}")
        print(f"{'='*60}")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db_loader.close()
        print("\n✓ Database connection closed")

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        test_type = sys.argv[1].lower()
        
        if test_type == "pagination":
            test_face_comparison_with_pagination()
        elif test_type == "stats":
            test_face_comparison_statistics()
        elif test_type == "low_score":
            test_face_low_comparison_scores_tail()
        elif test_type == "stranger":
            test_stranger_alerts()
        else:
            print(f"Unknown test type: {test_type}")
            print("Available tests: pagination, stats, low_score, stranger")
            test_successful_face_comparisons()
    else:
        test_successful_face_comparisons()

