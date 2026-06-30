"""
Database loader module for reading alerts from PostgreSQL database.
"""
import psycopg2
import base64
import json
from typing import List, Dict, Optional
from datetime import datetime


class DatabaseLoader:
    """Loads alert data from PostgreSQL database."""
    
    def __init__(self, host: str, port: int, user: str, password: str, database: str = "postgres"):
        """
        Initialize database connection.
        
        Args:
            host: Database host
            port: Database port
            user: Database user
            password: Database password
            database: Database name
        """
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database
        self.conn = None
    
    def connect(self):
        """Establish database connection."""
        self.conn = psycopg2.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            # database=self.database
        )
        return self.conn
    
    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()
            self.conn = None
    
    def fetch_alerts(self, limit: Optional[int] = None, offset: int = 0) -> List[Dict]:
        """
        Fetch alerts from the database.
        
        Args:
            limit: Maximum number of alerts to fetch
            offset: Offset for pagination
            
        Returns:
            List of alert dictionaries
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            ORDER BY date DESC
        """
        
        if limit:
            query += f" LIMIT {limit} OFFSET {offset}"
        
        cursor.execute(query)
        columns = [desc[0] for desc in cursor.description]
        
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            # Parse JSONB dynamic_data if it exists
            if alert_dict.get('dynamic_data') and isinstance(alert_dict['dynamic_data'], str):
                try:
                    alert_dict['dynamic_data'] = json.loads(alert_dict['dynamic_data'])
                except:
                    pass
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts
    
    def fetch_alert_by_id(self, alert_id: str) -> Optional[Dict]:
        """
        Fetch a specific alert by ID.
        
        Args:
            alert_id: Alert UUID
            
        Returns:
            Alert dictionary or None
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE id = %s
        """
        
        cursor.execute(query, (alert_id,))
        columns = [desc[0] for desc in cursor.description]
        row = cursor.fetchone()
        
        cursor.close()
        
        if row:
            alert_dict = dict(zip(columns, row))
            if alert_dict.get('dynamic_data') and isinstance(alert_dict['dynamic_data'], str):
                try:
                    alert_dict['dynamic_data'] = json.loads(alert_dict['dynamic_data'])
                except:
                    pass
            return alert_dict
        return None
    
    def get_image_base64_from_alert(self, alert: Dict) -> Optional[str]:
        """
        Extract image base64 string from alert (prefer full_image_base64, fallback to image_base64).
        
        Args:
            alert: Alert dictionary
            
        Returns:
            Base64 string or None
        """
        # Prefer full_image_base64, fallback to image_base64
        image_b64 = alert.get('full_image_base64') or alert.get('image_base64')
        if image_b64 and isinstance(image_b64, str):
            # Remove data URI prefix if present
            if ',' in image_b64:
                image_b64 = image_b64.split(',')[-1]
            # Fix padding
            image_b64 += "=" * ((4 - len(image_b64) % 4) % 4)
            return image_b64
        return None
    
    
    def get_detection_base64_from_alert(self, alert: Dict) -> Optional[str]:
        """
        Extract image base64 string from alert (prefer full_image_base64, fallback to image_base64).
        
        Args:
            alert: Alert dictionary
            
        Returns:
            Base64 string or None
        """
        # Prefer full_image_base64, fallback to image_base64
        image_b64 = alert.get('full_image_base64')
        image_b64 =image_b64.split(',')[-1] if image_b64 else None  # Defensive split
            
        if image_b64 and isinstance(image_b64, str):
            return image_b64
        return None
    
    def fetch_successful_face_comparisons(self, limit: Optional[int] = None, offset: int = 0) -> List[Dict]:
        """
        Fetch all alerts with successful face comparisons.
        
        Args:
            limit: Maximum number of alerts to fetch
            offset: Offset for pagination
            
        Returns:
            List of alert dictionaries with title = 'FACE_COMPARISON_SUCCESSFUL'
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE title = 'FACE_COMPARISON_SUCCESSFUL'
            ORDER BY date DESC
        """
        
        if limit:
            query += f" LIMIT {limit} OFFSET {offset}"
        
        cursor.execute(query)
        columns = [desc[0] for desc in cursor.description]
        
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            # Parse JSONB dynamic_data if it exists
            if alert_dict.get('dynamic_data') and isinstance(alert_dict['dynamic_data'], str):
                try:
                    alert_dict['dynamic_data'] = json.loads(alert_dict['dynamic_data'])
                except:
                    pass
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts
    
    def fetch_face_low_comparison_scores(self, limit: Optional[int] = None, offset: int = 0) -> List[Dict]:
        """
        Fetch all alerts with low face comparison scores.
        
        Args:
            limit: Maximum number of alerts to fetch
            offset: Offset for pagination
            
        Returns:
            List of alert dictionaries with title = 'FACE_LOW_COMPARISON_SCORE'
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE title = 'FACE_LOW_COMPARISON_SCORE'
            ORDER BY date DESC
        """
        
        if limit:
            query += f" LIMIT {limit} OFFSET {offset}"
        
        cursor.execute(query)
        columns = [desc[0] for desc in cursor.description]
        
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            # Parse JSONB dynamic_data if it exists
            if alert_dict.get('dynamic_data') and isinstance(alert_dict['dynamic_data'], str):
                try:
                    alert_dict['dynamic_data'] = json.loads(alert_dict['dynamic_data'])
                except:
                    pass
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts
    
    def fetch_face_low_comparison_scores_tail(self, limit: int = 10, offset: int = 0) -> List[Dict]:
        """
        Fetch the oldest (tail) alerts with low face comparison scores.
        
        Args:
            limit: Number of oldest alerts to fetch (default 10)
            offset: Offset for pagination
            
        Returns:
            List of alert dictionaries with title = 'FACE_LOW_COMPARISON_SCORE', ordered from oldest to newest
            Only returns alerts where dynamic_data is present and not empty.
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE title = 'FACE_LOW_COMPARISON_SCORE'
            ORDER BY date ASC
        """
        
        if limit:
            query += f" LIMIT {limit} OFFSET {offset}"
        
        cursor.execute(query)
        columns = [desc[0] for desc in cursor.description]
        print(f"Debug: Fetched {cursor.rowcount} rows from database.")
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            # Parse JSONB dynamic_data if it exists and ensure it's not empty
            dd = alert_dict.get('dynamic_data')
            if dd and isinstance(dd, str):
                try:
                    alert_dict['dynamic_data'] = json.loads(dd)
                except Exception:
                    alert_dict['dynamic_data'] = None
            # Exclude alerts where dynamic_data is missing or empty (empty dict/list/str/None)
            if not alert_dict.get('dynamic_data'):
                continue
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts


    def fetch_stranger_alerts(self, limit: Optional[int] = None, offset: int = 0) -> List[Dict]:
        """
        Fetch all alerts for stranger detection.
        
        Args:
            limit: Maximum number of alerts to fetch
            offset: Offset for pagination
            
        Returns:
            List of alert dictionaries with title = 'STRANGER'
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE title = 'STRANGER'
            ORDER BY date DESC
        """
        
        if limit:
            query += f" LIMIT {limit} OFFSET {offset}"
        
        cursor.execute(query)
        columns = [desc[0] for desc in cursor.description]
        
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            # Parse JSONB dynamic_data if it exists
            if alert_dict.get('dynamic_data') and isinstance(alert_dict['dynamic_data'], str):
                try:
                    alert_dict['dynamic_data'] = json.loads(alert_dict['dynamic_data'])
                except:
                    pass
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts
    
    def get_image_bytes_from_alert(self, alert: Dict) -> Optional[bytes]:
        """
        Extract image bytes from alert (prefer full_image_base64, fallback to image_base64).
        
        Args:
            alert: Alert dictionary
            
        Returns:
            Image bytes or None
        """
        image_b64 = self.get_image_base64_from_alert(alert)
        if image_b64:
            try:
                return base64.b64decode(image_b64)
            except Exception as e:
                print(f"Error decoding base64 image: {e}")
                return None
        return None
    
    def __enter__(self):
        """Context manager entry."""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()

    def fetch_successful_face_comparisons_between(self, start_date: datetime, end_date: datetime, limit: Optional[int] = None, offset: int = 0) -> List[Dict]:
        """
        Fetch successful face comparison alerts between two dates (inclusive).

        Args:
            start_date: Start datetime (inclusive). Can be a datetime or ISO-format string.
            end_date: End datetime (inclusive). Can be a datetime or ISO-format string.
            limit: Maximum number of alerts to fetch
            offset: Offset for pagination

        Returns:
            List of alert dictionaries with title = 'FACE_COMPARISON_SUCCESSFUL' and date between start_date and end_date
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()

        # Accept either datetime objects or ISO strings
        sd = start_date.isoformat() if isinstance(start_date, datetime) else start_date
        ed = end_date.isoformat() if isinstance(end_date, datetime) else end_date

        cursor = self.conn.cursor()

        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE title = 'FACE_COMPARISON_SUCCESSFUL'
              AND date >= %s
              AND date <= %s
            ORDER BY date DESC
        """
        


        params = (sd, ed)

        if limit:
            query += f" LIMIT {limit} OFFSET {offset}"

        cursor.execute(query, params)
        columns = [desc[0] for desc in cursor.description]

        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            # Parse JSONB dynamic_data if it exists
            dd = alert_dict.get('dynamic_data')
            if dd and isinstance(dd, str):
                try:
                    alert_dict['dynamic_data'] = json.loads(dd)
                except Exception:
                    # leave as-is if parsing fails
                    pass
            alerts.append(alert_dict)


        cursor.close()
        return alerts
    
    def fetch_alerts_by_ids(self, alert_ids: List[str]) -> List[Dict]:
        """
        Fetch multiple alerts by their IDs.
        
        Args:
            alert_ids: List of Alert UUIDs
            
        Returns:
            List of alert dictionaries
        """
        if not alert_ids:
            return []
            
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        # Use simple string formatting for the IN clause placeholder since psycopg2
        # handles tuple adaptation, but with IN clause it's a bit tricky.
        # Ideally using ANY(%s) is cleaner with psycopg2
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE id = ANY(%s::uuid[])
        """
        
        cursor.execute(query, (alert_ids,))
        columns = [desc[0] for desc in cursor.description]
        
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            if alert_dict.get('dynamic_data') and isinstance(alert_dict['dynamic_data'], str):
                try:
                    alert_dict['dynamic_data'] = json.loads(alert_dict['dynamic_data'])
                except:
                    pass
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts
    
    def get_distinct_modules(self) -> List[str]:
        """
        Get distinct module names (title field) from the database.
        
        Returns:
            List of unique module/title names
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT DISTINCT title
            FROM alert
            WHERE title IS NOT NULL
            ORDER BY title
        """
        
        cursor.execute(query)
        modules = [row[0] for row in cursor.fetchall()]
        cursor.close()
        
        return modules
    
    def get_distinct_tenancies(self) -> List[Dict[str, str]]:
        """
        Get distinct tenancies from the database with their IDs and names.
        
        Returns:
            List of dictionaries with 'id' and 'name' keys
            Example: [{'id': 'uuid-123', 'name': 'Default'}, ...]
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT id, name
            FROM tenancy
            WHERE is_archived = false
            ORDER BY name
        """
        
        cursor.execute(query)
        tenancies = [{'id': str(row[0]), 'name': row[1]} for row in cursor.fetchall()]
        cursor.close()
        
        return tenancies
    
    def get_module_categories(self) -> Dict[str, List[str]]:
        """
        Load module categories from modules.txt file.
        
        Returns:
            Dictionary mapping module category names to lists of application codes
            Example: {"Safety": ["SAFETY_CAP", "REFLECTIVE_VEST", ...], ...}
        """
        modules: Dict[str, List[str]] = {}
        current_module: Optional[str] = None
        
        try:
            with open("modules.txt", "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    # New module header (ends with ':')
                    if line.endswith(":"):
                        current_module = line[:-1].strip()
                        modules[current_module] = []
                    elif current_module and line:
                        # Extract application code (before ' - ')
                        code = line.split(" - ")[0].strip()
                        modules[current_module].append(code)
        except FileNotFoundError:
            print("Warning: modules.txt not found")
        
        return modules
    
    def get_module_categories_list(self) -> List[str]:
        """
        Get list of module category names from modules.txt.
        
        Returns:
            List of module category names (e.g. ["Safety", "Zone monitoring", ...])
        """
        categories = []
        try:
            with open("modules.txt", "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.endswith(":"):
                        categories.append(line[:-1].strip())
        except FileNotFoundError:
            print("Warning: modules.txt not found")
        return categories
    
    def fetch_alerts_after_date(self, last_date: str, modules: Optional[List[str]] = None, limit: Optional[int] = None) -> List[Dict]:
        """
        Fetch alerts created after the specified date, optionally filtered by modules.
        
        Args:
            last_date: ISO formatted date string (e.g. '2025-01-01 12:00:00')
            modules: Optional list of application/module names to filter by
            
        Returns:
            List of new alert dictionaries
        """
        if not self.conn or self.conn.closed != 0:
            self.connect()
        
        cursor = self.conn.cursor()
        
        query = """
            SELECT 
                id, title, application, camera_id, date, track_id, 
                track_id_times, image_base64, image_uri, tenancy_id,
                reporting_user_id, origin, dynamic_data, full_image_uri, 
                full_image_base64
            FROM alert
            WHERE date > %s
        """
        
        params = [last_date]
        
        if modules:
            query += " AND title = ANY(%s) "
            params.append(modules)
            
        query += " ORDER BY date ASC"
        if limit:
            query += f" LIMIT {limit}"
        
        cursor.execute(query, tuple(params))
        columns = [desc[0] for desc in cursor.description]
        
        alerts = []
        for row in cursor.fetchall():
            alert_dict = dict(zip(columns, row))
            
            # Parse JSONB dynamic_data if it exists
            dd = alert_dict.get('dynamic_data')
            if dd and isinstance(dd, str):
                try:
                    alert_dict['dynamic_data'] = json.loads(dd)
                except Exception:
                    pass
            
            alerts.append(alert_dict)
        
        cursor.close()
        return alerts


