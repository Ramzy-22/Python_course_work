import json
from fastapi import FastAPI, UploadFile, File
from fastapi import HTTPException
from fastapi import Response
from coursework1 import split_into_chunks, calculate_cids, save_block, calculate_cid
from coursework1 import create_manifest, save_manifest, load_manifest
from coursework1 import reconstruct_from_disk, load_block


def is_valid_cid(cid):
    if (len(cid) == 64 ) and all(char in "0123456789abcdef" for char in cid):
        return True
    else:
        return False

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
        data = reconstruct_from_disk(cid)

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

@app.get("/manifests/{cid}")
def get_manifest(cid: str):
    if not is_valid_cid(cid):
         raise HTTPException(
              status_code=400,
              detail="Invalid cid"
         )
    try:
        manifest_bytes = load_manifest(cid) 
        result = json.loads(manifest_bytes)
        return result
    except FileNotFoundError:
        raise HTTPException(
                    status_code=404,
                    detail="Manifest not found"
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
        raise HTTPException(
            status_code=404,
            detail="Block not found"
        )