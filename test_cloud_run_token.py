"""
Test script to verify Cloud Run VLM connectivity with JWT token.
Run: python test_cloud_run_token.py
"""
import os
import requests
import json

# Manual .env parser (no dotenv dependency)
def load_env():
    if os.path.exists(".env"):
        with open(".env", "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    value = value.strip('"\'')
                    os.environ[key] = value

load_env()

VLM_URL = os.getenv("VLM_URL")
VLM_API_KEY = os.getenv("VLM_API_KEY")

print(f"VLM_URL: {VLM_URL}")
print(f"VLM_API_KEY (first 50 chars): {VLM_API_KEY[:50] if VLM_API_KEY else 'NOT SET'}...")

# Test headers with Bearer token
headers = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {VLM_API_KEY}" if VLM_API_KEY else ""
}

print("\nHeaders to be sent:")
print(f"  Content-Type: {headers.get('Content-Type')}")
print(f"  Authorization: Bearer <JWT token>")

# Dummy test payload (no real image)
test_payload = {
    "image_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",  # 1x1 pixel PNG
    "detection_type": "body"
}

print("\nTest payload:")
print(json.dumps(test_payload, indent=2))

print("\n" + "="*60)
print("Attempting to connect to Cloud Run endpoint...")
print("="*60)

try:
    response = requests.post(
        VLM_URL,
        json=test_payload,
        headers=headers,
        timeout=30
    )
    
    print(f"✅ Status Code: {response.status_code}")
    print(f"Response Headers: {dict(response.headers)}")
    print(f"\nResponse Body:")
    print(json.dumps(response.json(), indent=2))
    
    if response.status_code == 200:
        print("\n✅ SUCCESS: Cloud Run is reachable and accepted the request!")
    else:
        print(f"\n⚠️  Status {response.status_code}: Check token validity / endpoint configuration")
        
except requests.exceptions.RequestException as e:
    print(f"❌ ERROR: {e}")
    print("\nTroubleshooting:")
    print("  1. Token may be expired (check exp claim)")
    print("  2. URL may be incorrect")
    print("  3. Cloud Run service may require different authentication")

print("\n" + "="*60)
