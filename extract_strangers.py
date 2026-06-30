"""
Extract STRANGER alerts between two dates and save to .xlsx with date, camera and cropped image.

Usage:
    python extract_strangers.py --start "2025-12-01T00:00:00" --end "2025-12-31T23:59:59" [--output out.xlsx] [--limit 1000]

Connects using env vars: DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
"""
import os
import json
import argparse
import base64
import io
from dotenv import load_dotenv
from db_loader import DatabaseLoader
from PIL import Image
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage


def convert_base64_to_rgb_bytes(image_b64: str, cropped_rect: dict = None) -> bytes:
    """Decode base64, optionally crop by cropped_rect, convert to RGB JPEG bytes.
    Returns bytes or None on error.
    """
    if not image_b64:
        return None
    try:
        if isinstance(image_b64, str) and image_b64.startswith('data:') and ',' in image_b64:
            image_b64 = image_b64.split(',', 1)[1]
        if isinstance(image_b64, str) and ',' in image_b64 and not all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=' for c in image_b64[:10]):
            image_b64 = image_b64.split(',')[-1]
        image_bytes = base64.b64decode(image_b64)
    except Exception as e:
        print(f"Error decoding base64 image: {e}")
        return None
    try:
        img = Image.open(io.BytesIO(image_bytes))
        if cropped_rect and isinstance(cropped_rect, dict):
            try:
                left = int(cropped_rect.get('left', 0))
                top = int(cropped_rect.get('top', 0))
                width = int(cropped_rect.get('width', 0))
                height = int(cropped_rect.get('height', 0))
                if width > 0 and height > 0:
                    right = left + width
                    bottom = top + height
                    right = min(right, img.width)
                    bottom = min(bottom, img.height)
                    left = max(0, min(left, img.width - 1))
                    top = max(0, min(top, img.height - 1))
                    if right > left and bottom > top:
                        img = img.crop((left, top, right, bottom))
            except Exception as e:
                print(f"Error applying crop: {e}")
        rgb = img.convert('RGB')
        out = io.BytesIO()
        rgb.save(out, format='JPEG', quality=85)
        return out.getvalue()
    except Exception as e:
        print(f"Error converting image: {e}")
        return None


def get_first_dynamic(dynamic_data):
    if not dynamic_data:
        return None
    if isinstance(dynamic_data, str):
        try:
            dynamic_data = json.loads(dynamic_data)
        except Exception:
            return None
    if isinstance(dynamic_data, list) and dynamic_data:
        return dynamic_data[0]
    if isinstance(dynamic_data, dict):
        return dynamic_data
    return None


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description='Extract STRANGER alerts to xlsx')
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--output', default=None)
    parser.add_argument('--limit', type=int, default=None)
    args = parser.parse_args()

    start = args.start
    end = args.end
    output = args.output or f"strangers_{start.replace(':','-')}_to_{end.replace(':','-')}.xlsx"

    db = DatabaseLoader(
        host=os.getenv('DB_HOST','141.145.214.172'),
        port=int(os.getenv('DB_PORT','5432')),
        user=os.getenv('DB_USER','surveye'),
        password=os.getenv('DB_PASSWORD','surveye@ecure6'),
        database=os.getenv('DB_NAME','postgres')
    )

    try:
        db.connect()
        cur = db.conn.cursor()
        query = """
            SELECT id, date, camera_id, image_base64, full_image_base64, dynamic_data
            FROM alert
            WHERE title = 'STRANGER'
              AND date >= %s
              AND date <= %s
            ORDER BY date DESC
        """
        params = (start, end)
        if args.limit:
            query += f" LIMIT {args.limit}"
        cur.execute(query, params)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        cur.close()

        if not rows:
            print('No stranger alerts found')
            return

        wb = Workbook()
        ws = wb.active
        ws.title = 'strangers'
        ws.append(['date','camera','image'])
        row_idx = 2
        for r in rows:
            rec = dict(zip(cols, r))
            date = rec.get('date')
            camera = rec.get('camera_id')
            dynamic = get_first_dynamic(rec.get('dynamic_data'))
            cropped = dynamic.get('cropped_rect') if isinstance(dynamic, dict) else None
            # prefer full_image_base64 then image_base64
            raw_b64 = rec.get('full_image_base64') or rec.get('image_base64') or ''
            img_bytes = convert_base64_to_rgb_bytes(raw_b64, cropped)
            ws.cell(row=row_idx, column=1, value=str(date))
            ws.cell(row=row_idx, column=2, value=camera)
            if img_bytes:
                try:
                    img = XLImage(io.BytesIO(img_bytes))
                    max_w, max_h = 200,200
                    if img.width > max_w or img.height > max_h:
                        ratio = min(max_w/img.width, max_h/img.height)
                        img.width = int(img.width*ratio)
                        img.height = int(img.height*ratio)
                    cell_addr = f'C{row_idx}'
                    ws.add_image(img, cell_addr)
                    ws.row_dimensions[row_idx].height = int(img.height*0.75)
                    ws.column_dimensions['C'].width = 30
                except Exception as e:
                    print(f'Failed to insert image row {row_idx}: {e}')
            row_idx += 1

        wb.save(output)
        print('Saved', output)
    finally:
        db.close()


if __name__ == '__main__':
    main()
