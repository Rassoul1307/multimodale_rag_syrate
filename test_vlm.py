import os
import json
import time
import base64
import requests

from dotenv import load_dotenv

from db_loader import DatabaseLoader


# =========================================================
# DETECTION TYPE
# =========================================================
def get_detection_type(alert):

    title = (alert.get("title") or "").upper()
    application = (alert.get("application") or "").upper()

    detection_type = "body"

    if any(event in title for event in ["VEHICLE", "PLATE"]):
        detection_type = "car"

    elif "FACE" in title or "FACE" in application:
        detection_type = "face"

    return detection_type


# =========================================================
# VLM ANALYSIS
# =========================================================
def analyze_image(
    url,
    token,
    image_b64,
    detection_type,
    timeout=180
):

    prompt = f"""
Tu es un assistant d’analyse visuelle.

Analyse cette image et retourne STRICTEMENT un JSON valide.

Le JSON doit avoir EXACTEMENT cette structure :

{{
  "attributes": {{
    "gender": "",
    "top_color": "",
    "bottom_color": "",
    "accessories": [],
    "vehicle_type": "",
    "vehicle_color": "",
    "vehicle_brand": ""
  }},
  "description": ""
}}

Règles importantes :

- Retourner UNIQUEMENT du JSON
- Aucun markdown
- Aucun texte hors JSON
- Aucun commentaire
- Description en français
- Description naturelle
- Une ou deux phrases maximum

Selon le type de détection :

- car :
  décrire type, marque, couleur, détails visibles

- body :
  décrire vêtements, apparence, accessoires

- face :
  décrire cheveux, barbe, lunettes, âge approximatif

Type de détection : {detection_type}
"""

    payload = {
        "model": "Qwen/Qwen3-VL-2B-Instruct",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": prompt
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_b64}"
                        }
                    }
                ]
            }
        ],
        "temperature": 0.2,
        "max_tokens": 300
    }

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    print("\n🚀 Sending request to VLM...")

    start = time.time()

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=(10, timeout)
    )

    elapsed = time.time() - start

    print(f"⏱️ VLM latency: {elapsed:.2f}s")

    print(response.status_code)
    print(response.text)

    response.raise_for_status()

    data = response.json()

    content = data["choices"][0]["message"]["content"]

    # Remove markdown if model returns it
    content = (
        content
        .replace("```json", "")
        .replace("```", "")
        .strip()
    )

    try:

        result = json.loads(content)

    except Exception as e:

        print("\n❌ JSON parsing failed")
        print(content)

        raise e

    return result


# =========================================================
# MAIN
# =========================================================
def test_single_image():

    load_dotenv()

    total_start = time.time()

    # -----------------------------------------------------
    # DATABASE
    # -----------------------------------------------------
    db_loader = DatabaseLoader(
        host=os.getenv("DB_HOST", "34.66.11.191"),
        port=int(os.getenv("DB_PORT", "5432")),
        user=os.getenv("DB_USER", "surveye"),
        password=os.getenv("DB_PASSWORD", "surveye@ecure6"),
        database=os.getenv("DB_NAME", "surveye")
    )

    # -----------------------------------------------------
    # VLM CONFIG
    # -----------------------------------------------------
    vlm_url = os.getenv(
        "VLM_URL",
        "https://qwen3-vl-service-654942414948.us-east4.run.app"
    )

    token = os.getenv("VLM_TOKEN", "")

    try:

        # -----------------------------------------------------
        # CONNECT DB
        # -----------------------------------------------------
        db_start = time.time()

        db_loader.connect()

        db_end = time.time()

        print("✓ Database connected")
        print(f"⏱️ DB connection: {db_end - db_start:.2f}s")

        # -----------------------------------------------------
        # FETCH ALERT
        # -----------------------------------------------------
        fetch_start = time.time()

        alerts = db_loader.fetch_alerts(limit=1)

        fetch_end = time.time()

        print(f"⏱️ Alert fetch: {fetch_end - fetch_start:.2f}s")

        if not alerts:
            print("✗ No alerts found")
            return

        alert = alerts[0]

        print("\n" + "=" * 60)
        print(f"Alert ID: {alert.get('id')}")
        print(f"Title: {alert.get('title')}")
        print(f"Application: {alert.get('application')}")
        print("=" * 60)

        # -----------------------------------------------------
        # IMAGE EXTRACTION
        # -----------------------------------------------------
        image_b64 = db_loader.get_image_base64_from_alert(alert)

        image_b64 = (
            image_b64.split(",")[-1]
            if image_b64 else None
        )

        if not image_b64:
            print("✗ No image found")
            return

        # -----------------------------------------------------
        # VALIDATE IMAGE
        # -----------------------------------------------------
        try:

            image_bytes = base64.b64decode(image_b64)

            print(
                f"✓ Valid image "
                f"({len(image_bytes)/1024:.2f} KB)"
            )

        except Exception as e:

            print(f"✗ Invalid base64: {e}")
            return

        # -----------------------------------------------------
        # DETECTION TYPE
        # -----------------------------------------------------
        detection_type = get_detection_type(alert)

        print(f"🎯 Detection type: {detection_type}")

        # -----------------------------------------------------
        # VLM ANALYSIS
        # -----------------------------------------------------
        result = analyze_image(
            url=vlm_url,
            token=token,
            image_b64=image_b64,
            detection_type=detection_type
        )

        # -----------------------------------------------------
        # DISPLAY RESULTS
        # -----------------------------------------------------
        print("\n" + "=" * 60)
        print("📦 ATTRIBUTES")
        print("=" * 60)

        print(
            json.dumps(
                result.get("attributes", {}),
                indent=2,
                ensure_ascii=False
            )
        )

        print("\n" + "=" * 60)
        print("📖 DESCRIPTION")
        print("=" * 60)

        print(result.get("description", ""))

        # -----------------------------------------------------
        # TOTAL TIME
        # -----------------------------------------------------
        total_end = time.time()

        print("\n" + "=" * 60)
        print("✅ TEST COMPLETED")
        print(
            f"⏱️ Total execution: "
            f"{total_end - total_start:.2f}s"
        )
        print("=" * 60)

    except Exception as e:

        print(f"\n❌ ERROR: {e}")

        import traceback
        traceback.print_exc()

    finally:

        db_loader.close()

        print("\n✓ Database connection closed")


# =========================================================
# ENTRYPOINT
# =========================================================
if __name__ == "__main__":
    test_single_image()