import requests
from coursework1 import calculate_cid


cid = '5d831f2a22ed3603f3c3770f143000bd04d3cb62c65f9b64f8d49447aa3b8f56'
response = requests.get(f"http://127.0.0.1:8000/manifests/{cid}")
manifest = response.json()

size = len(manifest["chunks"])
blocks = manifest["chunks"]
block_cid = blocks[0]

print(f"Status code: {response.status_code}")
print(f"Response: {manifest}")
print(f"size: {size}")

print("*"*50)
response = requests.get(f"http://127.0.0.1:8000/blocks/{block_cid}")
block_bytes = response.content
block_bytes_size = len(block_bytes)
block_bytes_cid = calculate_cid(block_bytes)

print(f"Status code: {response.status_code}")
print(f"Response: {block_bytes}")
print(f"size: {block_bytes_size}")
print(f"Verification: {block_bytes_cid == block_cid}")


