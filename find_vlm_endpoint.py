"""
Find the correct VLM endpoint route on Cloud Run.
Tests common routes to determine which one processes images.
"""
import os
import json
import requests

# Manual env parser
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

BASE_URL = os.getenv("VLM_URL", "https://qwen3-vl-service-bqvwxg2cvq-uk.a.run.app").rstrip("/")
VLM_API_KEY = os.getenv("VLM_API_KEY")

print(f"Base URL: {BASE_URL}")
print(f"Token: {VLM_API_KEY[:50]}...\n")

headers = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {VLM_API_KEY}" if VLM_API_KEY else ""
}

# Routes communes à tester
routes = [
    "",  # Root
    "/predict",
    "/api/predict",
    "/generate",
    "/analyze",
    "/process",
    "/api",
]

# Dummy payload
payload = {
    "image_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
    "detection_type": "face"
}

print("="*60)
print("Testing routes...")
print("="*60 + "\n")

for route in routes:
    url = f"{BASE_URL}{route}"
    print(f"Testing: {url}")
    
    try:
        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=10
        )
        
        status = response.status_code
        print(f"  ✓ Status: {status}")
        
        if status == 200:
            print(f"  ✓✓ SUCCESS! Response: {response.text[:100]}")
            print(f"\n🎉 Found working endpoint: {url}")
            break
        elif status == 404:
            print(f"  ✗ Not found")
        elif status == 405:
            print(f"  ✗ Method not allowed (try GET?)")
        elif status in [401, 403]:
            print(f"  ✗ Auth error (token issue?)")
        else:
            print(f"  ? Response: {response.text[:100]}")
            
    except requests.exceptions.Timeout:
        print(f"  ✗ Timeout")
    except Exception as e:
        print(f"  ✗ Error: {str(e)[:50]}")
    
    print()

print("="*60)
print("Test completed!")
print("="*60)
