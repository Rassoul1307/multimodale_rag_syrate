"""
Script to extract successful face recognition alerts between two dates and write results to a CSV.

Usage:
    python extract_successful_recognitions.py --start "2025-01-01T00:00:00" --end "2025-01-31T23:59:59" \
        [--output out.csv] [--limit 1000]

The script will use environment variables (optionally from a .env file) to connect to the database:
    DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME

For each matching alert the CSV will contain: id, date, camera_id, application, name, image_base64, dynamic_data, origin, track_id
"""
import os
import json
import csv
import argparse
import base64
import io
from dotenv import load_dotenv
from db_loader import DatabaseLoader
from PIL import Image
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage


def extract_name_from_dynamic(dynamic_data):
    """Try several common keys to extract a recognized person's name from dynamic_data."""
    if not dynamic_data:
        return None
    if isinstance(dynamic_data, str):
        try:
            dynamic_data = json.loads(dynamic_data)
        except Exception:
            return None
    # dynamic_data is expected to be a dict or list
    if isinstance(dynamic_data, dict):
        # common keys
        for key in ("name", "person_name", "label", "matched_name", "candidate_name", "full_name"):
            val = dynamic_data.get(key)
            if val:
                return val
        # nested structures: candidates, matches, face, person
        if "candidates" in dynamic_data and isinstance(dynamic_data["candidates"], list) and dynamic_data["candidates"]:
            first = dynamic_data["candidates"][0]
            for k in ("name", "label"):
                if isinstance(first, dict) and first.get(k):
                    return first.get(k)
        if "matches" in dynamic_data and isinstance(dynamic_data["matches"], list) and dynamic_data["matches"]:
            first = dynamic_data["matches"][0]
            for k in ("name", "label"):
                if isinstance(first, dict) and first.get(k):
                    return first.get(k)
        # if the dict contains a single key with a string value, return it
        str_values = [v for v in dynamic_data.values() if isinstance(v, str)]
        if len(str_values) == 1:
            return str_values[0]
    # fallback
    return None


def extract_person_name_from_dynamic(dynamic_data):
    """Extract the 'person_name' value from dynamic_data recognition info.

    Looks for common locations: top-level 'person_name', inside 'recognition'/'recognition_info', inside 'matches'/'candidates'.
    If recognition_info is a list, returns the first element's person_name.
    """
    if not dynamic_data:
        return ""
    if isinstance(dynamic_data, str):
        try:
            dynamic_data = json.loads(dynamic_data)
        except Exception:
            return ""
    if not isinstance(dynamic_data, dict):
        print("dynamic_data is not a dict")
        return ""

    # direct key
    pn = dynamic_data.get("person_name") or dynamic_data.get("personName")
    if pn:
        return pn

    # recognition_info (common in your example)
    recog_info = dynamic_data.get("recognition_info") or dynamic_data.get("recognition") or dynamic_data.get("recognitions")
    if isinstance(recog_info, list) and recog_info:
        first = recog_info[0]
        print("first:", first )
        if isinstance(first, dict):
            for k in ("person_name", "personName", "name", "label"):
                if first.get(k):
                    return first.get(k)
    if isinstance(recog_info, dict):
        for k in ("person_name", "personName", "name", "label"):
            if recog_info.get(k):
                return recog_info.get(k)

    # nested recognition block (fallback)
    recog = dynamic_data.get("recognition") or dynamic_data.get("recognitions")
    if isinstance(recog, dict):
        if recog.get("person_name"):
            return recog.get("person_name")
        if recog.get("name"):
            return recog.get("name")
    # if recognitions is a list, check first element
    if isinstance(recog, list) and recog:
        first = recog[0]
        if isinstance(first, dict):
            for k in ("person_name", "name", "label"):
                if first.get(k):
                    return first.get(k)

    # candidates / matches fallback
    for key in ("candidates", "matches"):
        if key in dynamic_data and isinstance(dynamic_data[key], list) and dynamic_data[key]:
            first = dynamic_data[key][0]
            if isinstance(first, dict):
                for k in ("person_name", "name", "label"):
                    if first.get(k):
                        return first.get(k)

    return ""


def convert_base64_to_rgb_bytes(image_b64: str, cropped_rect: dict = None) -> bytes:
    """Convert a base64 image (optionally prefixed with data URI) to RGB JPEG bytes.

    Returns bytes or None on error/empty.
    """
    if not image_b64:
        return None

    # Remove data URI prefix if present
    try:
        if isinstance(image_b64, str) and image_b64.startswith("data:") and "," in image_b64:
            image_b64 = image_b64.split(',', 1)[1]

        if isinstance(image_b64, str) and ',' in image_b64 and not all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=' for c in image_b64[:10]):
            image_b64 = image_b64.split(',')[-1]

        image_bytes = base64.b64decode(image_b64)
    except Exception as e:
        print(f"Error decoding base64 image: {e}")
        return None

    try:
        img = Image.open(io.BytesIO(image_bytes))
        # If a cropped_rect is provided, crop the image accordingly
        if cropped_rect and isinstance(cropped_rect, dict):
            try:
                left = int(cropped_rect.get('left', 0))
                top = int(cropped_rect.get('top', 0))
                width = int(cropped_rect.get('width', 0))
                height = int(cropped_rect.get('height', 0))
                if width > 0 and height > 0:
                    right = left + width
                    bottom = top + height
                    # Clamp to image bounds
                    right = min(right, img.width)
                    bottom = min(bottom, img.height)
                    left = max(0, min(left, img.width - 1))
                    top = max(0, min(top, img.height - 1))
                    # Only crop if box is valid
                    if right > left and bottom > top:
                        img = img.crop((left, top, right, bottom))
            except Exception as e:
                print(f"Error applying crop to image: {e}")

        rgb = img.convert('RGB')
        out = io.BytesIO()
        rgb.save(out, format='JPEG', quality=85)
        return out.getvalue()
    except Exception as e:
        print(f"Error converting image to RGB bytes: {e}")
        return None


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="Extract successful face recognitions between two dates into a CSV.")
    parser.add_argument("--start", required=True, help="Start datetime (ISO format, inclusive)")
    parser.add_argument("--end", required=True, help="End datetime (ISO format, inclusive)")
    parser.add_argument("--output", default=None, help="Output CSV path")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for number of alerts fetched")
    args = parser.parse_args()

    start = args.start
    end = args.end

    output = args.output
    if not output:
        safe_start = start.replace(':', '-')
        safe_end = end.replace(':', '-')
        output = f"successful_recognitions_{safe_start}_to_{safe_end}.xlsx"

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

        print(f"Fetching successful face comparisons between {start} and {end}...")
        alerts = db_loader.fetch_successful_face_comparisons_between(start, end, limit=args.limit)
        print(f"✓ Found {len(alerts)} alerts")

        if not alerts:
            print("No alerts found for the given date range.")
            return

        # Create an Excel workbook and embed images so they are visible directly in the file
        wb = Workbook()
        ws = wb.active
        ws.title = "successful_recognitions"

        headers = ["name", "date", "camera", "person_name", "image"]
        ws.append(headers)

        row_index = 2
        for alert in alerts:
            # dynamic_data may be a list (as in the example) or a dict
            dynamic = alert.get("dynamic_data")[0]
            dyn_first = None
            if isinstance(dynamic, list) and dynamic:
                dyn_first = dynamic[0]
            elif isinstance(dynamic, dict):
                dyn_first = dynamic

            name = extract_name_from_dynamic(dyn_first) or ""
            date = alert.get("date")
            camera = alert.get("camera_id")
            person_name = extract_person_name_from_dynamic(dyn_first) or ""

            raw_image_b64 = db_loader.get_image_base64_from_alert(alert) or ""
            cropped_rect = dyn_first.get('cropped_rect') if isinstance(dyn_first, dict) else None
            img_bytes = convert_base64_to_rgb_bytes(raw_image_b64, cropped_rect)

            # Write text fields first
            ws.cell(row=row_index, column=1, value=name)
            ws.cell(row=row_index, column=2, value=str(date))
            ws.cell(row=row_index, column=3, value=camera)
            ws.cell(row=row_index, column=4, value=person_name)

            # Insert image if available
            if img_bytes:
                try:
                    img = XLImage(io.BytesIO(img_bytes))
                    # Optionally resize the image to fit in cell; set width/height in pixels
                    max_width = 200
                    max_height = 200
                    # scale down if larger
                    if img.width > max_width or img.height > max_height:
                        ratio = min(max_width / img.width, max_height / img.height)
                        img.width = int(img.width * ratio)
                        img.height = int(img.height * ratio)

                    cell_address = f'E{row_index}'
                    ws.add_image(img, cell_address)
                    # increase row height to fit image (approximate)
                    ws.row_dimensions[row_index].height = int(img.height * 0.75)
                    # set column width for image column
                    ws.column_dimensions['E'].width = 30
                except Exception as e:
                    print(f"Failed to insert image for row {row_index}: {e}")

            row_index += 1

        wb.save(output)

        print(f"✓ Results written to: {output}")

    except Exception as e:
        print(f"✗ Error: {e}")
    finally:
        db_loader.close()
        print("✓ Database connection closed")


if __name__ == "__main__":
    main()
