import json

data = b"ABCDE"
with open('example.bin','wb') as file:
    file.write(data)

with open('example.bin', 'rb') as file:
    data2 = file.read()

print(data2)

def save_block(cid, chunk):
    filename = f"storage/blocks/{cid}"
    with open(filename, "wb") as file:
        file.write(chunk)

def load_block(cid):
    filename = f"storage/blocks/{cid}"
    with open(filename, 'rb') as file:
        data = file.read()
    return data

def save_manifest(cid, manifest_bytes):
    filename = f"storage/manifests/{cid}"
    with open(filename,'wb') as file:
        file.write(manifest_bytes)

def load_manifest(cid):
    filename = f"storage/manifests/{cid}"
    with open(filename, 'rb') as file:
        data = file.read()
    return data

def reconstruct_from_disk(manifest_cid):
    results = []
    manifest = json.loads(load_manifest(manifest_cid))
    cids = manifest["chunks"]
    for cid in cids:
        results.append(load_block(cid))
    data = b"".join(results)
    return data
