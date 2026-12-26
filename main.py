import asyncio
import json
import os

import requests
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import Response
from coursework1 import (
    split_into_chunks, calculate_cids, calculate_cid, create_manifest,
    save_block, load_block, save_manifest, load_manifest,
)


class PeerNotConfiguredError(Exception):
    pass


class CIDMismatchError(Exception):
    pass


def is_valid_cid(cid):
    return isinstance(cid, str) and len(cid) == 64 and all(
        char in "0123456789abcdef" for char in cid
    )


def parse_manifest(data):
    """Validate the JSON structure before using any CID as a filename."""
    try:
        manifest = json.loads(data)
        cids = manifest["chunks"]
        if not isinstance(cids, list) or not all(is_valid_cid(cid) for cid in cids):
            raise ValueError("Invalid chunk list")
    except (ValueError, KeyError, TypeError) as error:
        raise CIDMismatchError("Invalid manifest") from error
    return cids


def verify_cid(cid, data):
    if not is_valid_cid(cid) or calculate_cid(data) != cid:
        raise CIDMismatchError("CID verification failed")
    return data


def fetch_from_peer(cid, resource):
    peer = os.getenv("IPFS_PEER")
    if not peer:
        raise PeerNotConfiguredError("IPFS_PEER is not configured")
    if not is_valid_cid(cid):
        raise CIDMismatchError("Invalid CID")
    # Peer requests are local-only: two peers must not forward a missing CID
    # to one another indefinitely.
    response = requests.get(f"{peer.rstrip('/')}/{resource}/{cid}",
                            params={"local_only": "true"}, timeout=5)
    response.raise_for_status()
    return verify_cid(cid, response.content)


def fetch_manifest_from_peer(cid):
    data = fetch_from_peer(cid, "manifests")
    parse_manifest(data)
    save_manifest(cid, data)
    return data


def fetch_block_from_peer(cid):
    data = fetch_from_peer(cid, "blocks")
    save_block(cid, data)
    return data


def get_manifest_bytes(cid, local_only=False):
    try:
        data = verify_cid(cid, load_manifest(cid))
        parse_manifest(data)
        return data
    except (FileNotFoundError, CIDMismatchError) as error:
        if local_only or (isinstance(error, CIDMismatchError) and not os.getenv("IPFS_PEER")):
            raise
        return fetch_manifest_from_peer(cid)


def get_block_bytes(cid, local_only=False):
    try:
        return verify_cid(cid, load_block(cid))
    except (FileNotFoundError, CIDMismatchError) as error:
        if local_only or (isinstance(error, CIDMismatchError) and not os.getenv("IPFS_PEER")):
            raise
        return fetch_block_from_peer(cid)


def fetch_all_blocks_from_peer(manifest_cid):
    cids = parse_manifest(get_manifest_bytes(manifest_cid))
    for block_cid in cids:
        get_block_bytes(block_cid)
    return len(cids)


def replicate_file_from_peer(manifest_cid):
    return fetch_all_blocks_from_peer(manifest_cid)


async def notify_replica(manifest_cid):
    replica_peer = os.getenv("IPFS_REPLICA_URL")
    if not replica_peer:
        return None
    response = await asyncio.to_thread(
        requests.post, f"{replica_peer.rstrip('/')}/replicate/{manifest_cid}",
        timeout=120
    )
    response.raise_for_status()
    return response.json()


def reconstruct_from_peer(manifest_cid):
    cids = parse_manifest(get_manifest_bytes(manifest_cid))
    results = []
    for cid in cids:
        results.append(get_block_bytes(cid))
    return b"".join(results)


def require_valid_cid(cid):
    if not is_valid_cid(cid):
        raise HTTPException(status_code=400, detail="Invalid CID")


def retrieval_error(error, resource):
    if isinstance(error, PeerNotConfiguredError):
        return HTTPException(404, f"{resource} not found and no peer configured")
    if isinstance(error, FileNotFoundError):
        return HTTPException(404, f"{resource} not found")
    if isinstance(error, CIDMismatchError):
        return HTTPException(502, f"{resource} integrity verification failed")
    if isinstance(error, requests.exceptions.Timeout):
        return HTTPException(504, "Peer request timed out")
    if isinstance(error, requests.exceptions.HTTPError):
        if error.response is not None and error.response.status_code == 404:
            return HTTPException(404, f"{resource} not found")
        return HTTPException(502, "Peer returned an HTTP error")
    return HTTPException(502, "Peer unavailable")


RETRIEVAL_ERRORS = (FileNotFoundError, PeerNotConfiguredError, CIDMismatchError,
                    requests.exceptions.RequestException)

app = FastAPI(title="IPFS Node", description="Content-addressed file storage and replication")


@app.get("/")
@app.get("/health")
def home():
    return {"message": "Hello from my IPFS node"}


@app.put("/files")
async def upload_file(file: UploadFile = File(...)):
    data = await file.read()
    chunks = split_into_chunks(data, 1024)
    cids = calculate_cids(chunks)

    for cid, chunk in zip(cids, chunks):
        save_block(cid, chunk)

    manifest_bytes = create_manifest(cids)
    manifest_cid = calculate_cid(manifest_bytes)
    save_manifest(manifest_cid, manifest_bytes)

    # A configured replica must confirm completion before returning success.
    # Local data stays saved if replication fails; retrying the same upload is safe.
    try:
        replica = await notify_replica(manifest_cid)
    except requests.exceptions.RequestException as error:
        status = 504 if isinstance(error, requests.exceptions.Timeout) else 502
        raise HTTPException(status, detail={
            "message": "File saved locally but replication failed; retry upload",
            "cid": manifest_cid,
        }) from error

    return {
        "filename": file.filename,
        "size": len(data),
        "chunk_count": len(chunks),
        "cids": cids,
        "cid": manifest_cid,
        "replicated": replica is not None,
    }


@app.get("/files/{cid}", response_class=Response,
         responses={200: {"content": {"application/octet-stream": {}}}})
def download_file(cid: str):
    require_valid_cid(cid)
    try:
        return Response(reconstruct_from_peer(cid), media_type="application/octet-stream")
    except RETRIEVAL_ERRORS as error:
        raise retrieval_error(error, "File") from error


@app.get("/manifests/{cid}", response_class=Response,
         responses={200: {"content": {"application/json": {}}}})
def get_manifest(cid: str, local_only: bool = False):
    require_valid_cid(cid)
    try:
        return Response(get_manifest_bytes(cid, local_only), media_type="application/json")
    except RETRIEVAL_ERRORS as error:
        raise retrieval_error(error, "Manifest") from error


@app.get("/blocks/{cid}", response_class=Response,
         responses={200: {"content": {"application/octet-stream": {}}}})
def get_block(cid: str, local_only: bool = False):
    require_valid_cid(cid)
    try:
        return Response(get_block_bytes(cid, local_only), media_type="application/octet-stream")
    except RETRIEVAL_ERRORS as error:
        raise retrieval_error(error, "Block") from error


@app.post("/replicate/{cid}")
def replicate(cid: str):
    require_valid_cid(cid)
    try:
        count = replicate_file_from_peer(cid)
        return {"cid": cid, "blocks_replicated": count}
    except RETRIEVAL_ERRORS as error:
        raise retrieval_error(error, "File") from error
