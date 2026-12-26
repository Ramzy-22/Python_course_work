"""Generate a small PPM image and upload it using multipart HTTP."""
import hashlib
import os
import secrets

import requests
from fastapi import FastAPI, HTTPException, Query

app = FastAPI(title="IPFS Uploader", description="Generate and store a PPM image")


def generate_image(width, height, seed):
    # P6 is an uncompressed RGB image format. No imaging library is required.
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            pixels.extend(((x * 7 + seed) % 256,
                           (y * 11 + seed // 256) % 256,
                           ((x + y) * 5 + seed // 65536) % 256))
    return header + pixels


@app.get("/")
@app.get("/health")
def health():
    return {"message": "Uploader ready"}


@app.post("/generate")
def generate_and_upload(
    width: int = Query(48, ge=1, le=128),
    height: int = Query(32, ge=1, le=128),
    seed: int | None = Query(None, ge=0, le=4294967295),
):
    if seed is None:
        seed = secrets.randbits(32)
    data = generate_image(width, height, seed)
    filename = f"generated-{seed}.ppm"
    node = os.getenv("IPFS_NODE_URL", "http://127.0.0.1:8000").rstrip("/")
    try:
        response = requests.put(
            f"{node}/files", files={"file": (filename, data, "image/x-portable-pixmap")},
            timeout=150,
        )
        response.raise_for_status()
        result = response.json()
    except requests.exceptions.Timeout as error:
        raise HTTPException(504, "Storage node request timed out") from error
    except (requests.exceptions.RequestException, ValueError) as error:
        raise HTTPException(502, "Storage node upload failed") from error

    return {**result, "seed": seed, "width": width, "height": height,
            "sha256": hashlib.sha256(data).hexdigest()}
