import requests
from coursework1 import calculate_cid

cid = "494c794bbeee62d1e555d7b6812c752de9275a380a00117f6da4013d0dd5c2b3"
response = requests.get(f"http://127.0.0.1:8000/manifests/{cid}", timeout=5)

response.raise_for_status()
print(f"Status code: {response.status_code}")
manifest_bytes = response.content
result = response.json()
print(f"Result: {result}")
manifest_cid = calculate_cid(manifest_bytes)
verification = cid == manifest_cid

print(f"Expected CID: {cid}")
print(f"Calculated CID: {manifest_cid}")
print(f"Raw manifest bytes: {manifest_bytes!r}")
print(f"CID verification: {verification}")