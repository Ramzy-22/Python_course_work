import requests
from coursework1 import reconstruct_from_disk

cid = "0f48388c5de2463ab4a2badda07e496f3a87cc211b36793da3c30f6c71d672f4"
original_info = reconstruct_from_disk(cid)
response = requests.get(f"http://127.0.0.1:8001/files/{cid}",timeout=5)
response.raise_for_status()

download_info = response.content

verification = (original_info == download_info)
original_size = len(original_info)
download_size = len(download_info)

print(f"Original size: {original_size}")
print(f"Downloaded size: {download_size}")
print(f"Files identical: {verification}")