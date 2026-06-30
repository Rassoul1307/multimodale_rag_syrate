"""
Compute recall for face recognition between two dates.

Recall = (success + stranger) / (low_score + success + stranger)

Usage:
    python compute_recall_stats.py --start "2025-12-01T00:00:00" --end "2025-12-31T23:59:59"

Reads DB connection from environment (.env supported): DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
"""
import os
import argparse
from dotenv import load_dotenv
from db_loader import DatabaseLoader


def main():
    # Provide CLI option to include FACE_CAPTURE
    load_dotenv()
    parser = argparse.ArgumentParser(description='Compute recall statistics')
    parser.add_argument('--start', required=True, help='Start datetime (ISO) inclusive')
    parser.add_argument('--end', required=True, help='End datetime (ISO) inclusive')
    parser.add_argument('--include-face-capture', action='store_true', help='Include FACE_CAPTURE in recall calculation')
    args = parser.parse_args()

    db = DatabaseLoader(
        host=os.getenv('DB_HOST','141.145.214.172'),
        port=int(os.getenv('DB_PORT','5432')),
        user=os.getenv('DB_USER','surveye'),
        password=os.getenv('DB_PASSWORD','surveye@ecure6'),
        database=os.getenv('DB_NAME','postgres')
    )

    try:
        if args.include_face_capture:
            compute_recall_include_face_capture(args.start, args.end, db)
        else:
            compute_recall_basic(args.start, args.end, db)
    finally:
        db.close()


def compute_recall_include_face_capture(start: str, end: str, db: DatabaseLoader):
    """Compute recall including FACE_CAPTURE as a positive detection.

    Recall_including = (success + stranger + face_capture) / (low + success + stranger + face_capture)
    """
    try:
        conn = db.connect()
        cursor = conn.cursor()
        query = """
            SELECT title, COUNT(*) as cnt
            FROM alert
            WHERE title IN ('FACE_COMPARISON_SUCCESSFUL','STRANGER','FACE_LOW_COMPARISON_SCORE','FACE_CAPTURE')
              AND date >= %s
              AND date <= %s
            GROUP BY title
        """
        cursor.execute(query, (start, end))
        rows = cursor.fetchall()
        counts = {
            'FACE_COMPARISON_SUCCESSFUL': 0,
            'STRANGER': 0,
            'FACE_LOW_COMPARISON_SCORE': 0,
            'FACE_CAPTURE': 0
        }
        for title, cnt in rows:
            if title in counts:
                counts[title] = cnt

        success = counts['FACE_COMPARISON_SUCCESSFUL']
        stranger = counts['STRANGER']
        low = counts['FACE_LOW_COMPARISON_SCORE']
        capture = counts['FACE_CAPTURE']

        denom = low + success + stranger + capture
        if denom == 0:
            recall_inc = None
        else:
            recall_inc = (success + stranger + low ) / denom

        print('\nRecall including FACE_CAPTURE:')
        print(f"  face_capture: {capture}")
        print(f"  success: {success}")
        print(f"  stranger: {stranger}")
        print(f"  low_score: {low}")
        if recall_inc is None:
            print('Recall (including FACE_CAPTURE): N/A (no relevant alerts in range)')
        else:
            print(f"Recall (including FACE_CAPTURE): {recall_inc:.4f} ({recall_inc*100:.2f}%)")

        cursor.close()
    except Exception as e:
        print('Error computing recall including FACE_CAPTURE:', e)


def compute_recall_basic(start: str, end: str, db: DatabaseLoader):
    """Compute the basic recall without FACE_CAPTURE.

    Recall = (success + stranger) / (low + success + stranger)
    """
    try:
        conn = db.connect()
        cursor = conn.cursor()
        query = """
            SELECT title, COUNT(*) as cnt
            FROM alert
            WHERE title IN ('FACE_COMPARISON_SUCCESSFUL','STRANGER','FACE_LOW_COMPARISON_SCORE')
              AND date >= %s
              AND date <= %s
            GROUP BY title
        """
        cursor.execute(query, (start, end))
        rows = cursor.fetchall()
        counts = {
            'FACE_COMPARISON_SUCCESSFUL': 0,
            'STRANGER': 0,
            'FACE_LOW_COMPARISON_SCORE': 0
        }
        for title, cnt in rows:
            if title in counts:
                counts[title] = cnt

        success = counts['FACE_COMPARISON_SUCCESSFUL']
        stranger = counts['STRANGER']
        low = counts['FACE_LOW_COMPARISON_SCORE']

        denom = low + success + stranger
        if denom == 0:
            recall = None
        else:
            recall = (success + stranger) / denom

        print('\nBasic recall:')
        print(f"  success: {success}")
        print(f"  stranger: {stranger}")
        print(f"  low_score: {low}")
        if recall is None:
            print('Recall: N/A (no relevant alerts in range)')
        else:
            print(f"Recall: {recall:.4f} ({recall*100:.2f}%)")

        cursor.close()
    except Exception as e:
        print('Error computing basic recall:', e)


if __name__ == '__main__':
    main()
