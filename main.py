import json
import os
import requests
import asyncio
from fastapi import FastAPI, UploadFile, File
from fastapi import HTTPException
from fastapi import Response
from fastapi import Request
from coursework1 import split_into_chunks, calculate_cids, save_block, calculate_cid
from coursework1 import create_manifest, save_manifest, load_manifest
from coursework1 import reconstruct_from_disk, load_block

class PeerNotConfiguredError(Exception):
    pass

class CIDMismatchError(Exception):
    pass

def is_valid_cid(cid):
    if (len(cid) == 64 ) and all(char in "0123456789abcdef" for char in cid):
        return True
    else:
        return False

def fetch_manifest_from_peer(cid):
    peer = os.getenv("IPFS_PEER")
    if not peer:
         raise PeerNotConfiguredError("IPFS PEER was not detected")
    url = f"{peer}/manifests/{cid}"
    response = requests.get(url, timeout=5)
    response.raise_for_status()
    data = response.content
    data_cid = calculate_cid(data)
    if data_cid != cid:
         raise CIDMismatchError("Error: Cid mismatch")
    save_manifest(cid,data)
    return data

def fetch_block_from_peer(cid):
    peer = os.getenv("IPFS_PEER")
    if not peer:
         raise PeerNotConfiguredError("IPFS PEER was not detected")
    url = f"{peer}/blocks/{cid}"
    response = requests.get(url, timeout=5)
    response.raise_for_status()
    data = response.content
    data_cid = calculate_cid(data)
    if data_cid != cid:
         raise CIDMismatchError("Error: Cid mismatch")
    save_block(cid,data)
    return data

def fetch_all_blocks_from_peer(manifest_cid):
    counter = 0
    peer_manifest = json.loads(load_manifest(manifest_cid))
    chunks = peer_manifest["chunks"]
    for block_cid in chunks:
        fetch_block_from_peer(block_cid)
        counter += 1
    return counter

def replicate_file_from_peer(manifest_cid):
    manifest_bytes = fetch_manifest_from_peer(manifest_cid)
    block_count = fetch_all_blocks_from_peer(manifest_cid)
    return block_count

async def notify_replica(manifest_cid):
    replica_peer = os.getenv("IPFS_REPLICA_URL")
    if not replica_peer:
        return None
    url = f"{replica_peer}/replicate/{manifest_cid}"
    response = await asyncio.to_thread(
    requests.post,
    url,
    timeout=60
    )
    response.raise_for_status()
    return response.json()

def reconstruct_from_peer(manifest_cid):
    try: 
        manifest = json.loads(load_manifest(manifest_cid))
    except FileNotFoundError:
        manifest = json.loads(fetch_manifest_from_peer(manifest_cid))

    cids = manifest["chunks"]
    results = []
    for cid in cids:
        try:
            block = load_block(cid)
        except FileNotFoundError:
            block = fetch_block_from_peer(cid)
        results.append(block)
    data = b"".join(results)
    return data


app = FastAPI()
@app.get("/")
def home():
    return {"message": "Hello from my IPFS node"}

@app.put("/files")
async def upload_file(file: UploadFile = File(...)):
    data = await file.read()

    chunks = split_into_chunks(data, 1024)
    cids = calculate_cids(chunks)
    chunk_count = len(chunks)
    size = len(data)

    for cid, chunk in zip(cids, chunks):
        save_block(cid, chunk)

    manifest_bytes = create_manifest(cids)
    manifest_cid = calculate_cid(manifest_bytes)
    save_manifest(manifest_cid,manifest_bytes)
    await notify_replica(manifest_cid)
    return {
        "filename": file.filename,
        "size": size,
        "chunk_count": chunk_count,
        "cids": cids,
        "cid": manifest_cid
            }

@app.get("/files/{cid}")
def download_file(cid: str):
    if not is_valid_cid(cid):
         raise HTTPException(
              status_code=400,
              detail="Invalid cid"
         )
    try:
        data = reconstruct_from_peer(cid)

        response = Response(
            content=data,
            media_type="application/octet-stream"
        )
        return response
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="File not found"
        )
    except requests.exceptions.Timeout:
        raise HTTPException(
            status_code=504,
            detail="Peer request timed out"
        )
    except requests.exceptions.ConnectionError:
        raise HTTPException(
            status_code=502,
            detail="Peer unavailable"
        )
    except requests.exceptions.HTTPError as error:
        if error.response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="Peer cannot find requested data"
            )
        else:
            raise HTTPException(
                status_code=502,
                detail="Peer returned an HTTP error"
            )
    except CIDMismatchError:
            raise HTTPException(
                status_code=502,
                detail="CID verification failed"
            )
    except PeerNotConfiguredError:
            raise HTTPException(
                status_code=404,
                detail="File not found and no peer configured"
            )

@app.get("/manifests/{cid}")
def get_manifest(cid: str):
    if not is_valid_cid(cid):
         raise HTTPException(
              status_code=400,
              detail="Invalid cid"
         )
    try:
        manifest_bytes = load_manifest(cid) 
        result = Response(content=manifest_bytes, media_type="application/json")
        return result
    except FileNotFoundError:
        try:
            data = fetch_manifest_from_peer(cid)
            response = Response(
            content=data,
            media_type="application/json"
            )
            return response
        except requests.exceptions.Timeout:
            raise HTTPException(
                status_code=504,
                detail="Peer request timed out"
            )
        except requests.exceptions.ConnectionError:
            raise HTTPException(
                status_code=502,
                detail="Peer unavailable"
            )
        except requests.exceptions.HTTPError as error:
            if error.response.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail="Manifest not found"
                )
            else:
                raise HTTPException(
                    status_code=502,
                    detail="Peer returned an HTTP error"
                )
        except CIDMismatchError:
            raise HTTPException(
                status_code=502,
                detail="Manifest integrity verification failed"
            )
        except PeerNotConfiguredError:
            raise HTTPException(
                status_code=404,
                detail="Manifest not found and no peer configured"
            )



@app.get("/blocks/{cid}")
def get_block(cid: str):
    if not is_valid_cid(cid):
                raise HTTPException(
            status_code=400,
            detail="Invalid CID"
        )
    try:
        data = load_block(cid)
        response = Response(
            content=data,
            media_type="application/octet-stream"
        )
        return response
    except FileNotFoundError:
        try:
            data = fetch_block_from_peer(cid)
            response = Response(
                content=data,
                media_type="application/octet-stream"
            )
            return response
        except requests.exceptions.Timeout:
            raise HTTPException(
                status_code=504,
                detail="Peer request timed out"
            )
        except requests.exceptions.ConnectionError:
            raise HTTPException(
                status_code=502,
                detail="Peer unavailable"
            )
        except requests.exceptions.HTTPError as error:
            if error.response.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail="Block not found"
                )
            else:
                raise HTTPException(
                    status_code=502,
                    detail="Peer returned an HTTP error"
                )
        except CIDMismatchError:
            raise HTTPException(
                status_code=502,
                detail="Block integrity verification failed"
            )
        except PeerNotConfiguredError:
            raise HTTPException(
                status_code=404,
                detail="Block not found and no peer configured"
            )


@app.post("/replicate/{cid}")
def replicate(cid: str):
    if not is_valid_cid(cid):
        raise HTTPException(
            status_code=400,
            detail="Invalid CID"
        )
    count = replicate_file_from_peer(cid)
    return {
        "cid": cid,
        "blocks_replicated": count
    }