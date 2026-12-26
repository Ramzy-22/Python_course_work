# Python Coursework — IPFS-inspired Distributed File Storage

A simplified content-addressed file storage system built with Python, FastAPI,
HTTP replication and Docker Compose. This is an educational implementation;
its CIDs are lowercase SHA-256 hexadecimal hashes, not standard IPFS multiformat
CIDs. No external IPFS network or database is required.

## Architecture

```mermaid
flowchart LR
    Client["Client / Swagger"] --> N1["Node 1 :8000"]
    Client --> N2["Node 2 :8001"]
    U["Uploader :8002"] -->|PUT /files| N1
    N1 <-->|HTTP replication and lookup| N2
    N1 --> V1[("node1-data")]
    N2 --> V2[("node2-data")]
```

- **Node 1 and Node 2** run the same FastAPI application in independent
  containers. Each stores blocks and manifests in its own named Docker volume.
- **Uploader** generates a PPM image from a seed, then sends it using multipart
  HTTP. It has its own FastAPI service and Swagger documentation.
- A file is divided into 1024-byte chunks. Each block is stored under its
  SHA-256 CID. The manifest contains the ordered list of block CIDs, serialized
  as JSON bytes; hashing those exact bytes produces the file CID.
- Uploads synchronously notify the configured replica. A successful response
  with `replicated: true` means the replica has confirmed all required blocks.
- Downloads read local data first and request missing or corrupted data from
  the configured peer. Raw bytes are checked against the CID before caching.
  Peer-to-peer block and manifest requests use `local_only=true` to avoid
  circular forwarding when a CID is absent on both nodes.

## Run with Docker Compose

Install Docker Desktop (or Docker Engine with the Compose plugin) and start it.

```bash
git clone https://github.com/Ramzy-22/Python_course_work.git
cd Python_course_work
docker compose up -d --build --wait
docker compose ps
```

If ports 8000–8002 are already occupied by earlier manual containers or local
servers, stop those first, or choose alternate ports using the environment
variables `NODE1_PORT`, `NODE2_PORT`, and `UPLOADER_PORT`.

| Service | Host address / Swagger | Internal address |
|---|---|---|
| Node 1 | http://127.0.0.1:8000/docs | http://node1:8000 |
| Node 2 | http://127.0.0.1:8001/docs | http://node2:8000 |
| Uploader | http://127.0.0.1:8002/docs | http://uploader:8000 |

All services use the default Compose network. Published ports are bound to
localhost; containers communicate using their service names and internal port 8000.

```bash
docker compose logs -f
docker compose down
```

Named volumes survive `docker compose down` and container replacement.
**Do not run `docker compose down -v` on your normal project unless you
intend to erase its stored data.** The Compose volumes are independent of
the earlier manually created Docker volumes.

## Example usage

Upload a local file:

```bash
printf 'Hello from the IPFS coursework' > example.bin
curl --fail -X PUT -F 'file=@example.bin' http://127.0.0.1:8000/files
```

Copy the value of the returned `cid` (the manifest CID), then retrieve the
same file from Node 2:

```bash
CID=replace_with_returned_manifest_cid
curl --fail -o recovered.bin "http://127.0.0.1:8001/files/$CID"
cmp example.bin recovered.bin
```

To use the separate uploader service instead:

```bash
curl --fail -X POST 'http://127.0.0.1:8002/generate?width=48&height=32&seed=123'
```

The service creates its own P6 PPM image (binary RGB), uploads it, and returns
the manifest CID, file size, seed and SHA-256 of the entire original image.
The seed is optional; when omitted, it is generated automatically. Download
the returned CID from either node, saving it as `generated.ppm`.

## API

| Method | Node endpoint | Purpose |
|---|---|---|
| GET | / or /health | Check service availability |
| PUT | /files | Upload multipart field `file`; returns manifest CID and replication status |
| GET | /files/{cid} | Reconstruct and download a complete file |
| GET | /manifests/{cid} | Return original JSON manifest bytes |
| GET | /blocks/{cid} | Return one binary block |
| POST | /replicate/{cid} | Retrieve and cache the manifest and all its blocks from the peer |

The uploader has `GET /health` and `POST /generate` (optional width, height,
seed). Both services expose Swagger at `/docs` and OpenAPI at `/openapi.json`.

A manifest is serialized in the form:

```json
{"chunks": ["<block-cid-1>", "<block-cid-2>"]}
```

The actual CIDs must contain exactly 64 lowercase hexadecimal characters.
The original manifest bytes are returned unchanged; reserializing JSON could
change its CID. Identical chunks are stored under the same name.

| Status | Meaning |
|---|---|
| 400 | Invalid CID |
| 404 | Requested data unavailable locally and from the configured peer |
| 502 | Peer unavailable, peer HTTP error or integrity verification failure |
| 504 | Peer request timed out |

If upload replication fails, the original remains saved locally and the HTTP
error includes its CID. Re-uploading the same bytes retries replication.
A download will not return a partial file if a required block is unavailable.

## Configuration

| Variable | Description |
|---|---|
| IPFS_STORAGE_DIR | Directory for blocks and manifests (default `storage`) |
| IPFS_PEER | Address used to retrieve missing data (optional) |
| IPFS_REPLICA_URL | Address notified after an upload (optional) |
| IPFS_NODE_URL | Node used by the uploader (default `http://127.0.0.1:8000`) |

## Tests

Use Python 3.14 as in the Docker image (the runtime was also tested on 3.12).
From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

On Windows PowerShell, activate with ` .\.venv\Scripts\Activate.ps1 `.

The tests cover chunk boundaries, invalid chunk sizes, SHA-256, ordered
reconstruction, empty files, duplicate blocks, disk persistence, API responses,
peer fetches, bad data, timeouts, replication errors and uploader behavior.

### Required Docker integration test (one command)

Start Docker and run:

```bash
python integration_test.py
```

The script uses a unique temporary Compose project, dynamically allocated
localhost ports and isolated volumes. It:

1. Starts both nodes and uploader, and checks their Swagger endpoints.
2. Uploads a random 3,599-byte file to Node 1, verifying replica acknowledgement.
3. Generates and uploads an image using the uploader service.
4. Checks that an unknown CID returns 404 rather than looping.
5. Stops Node 1 using `docker stop` and downloads both files from Node 2
   without previously downloading them from that node.
6. Compares every byte, replaces Node 2, and verifies that the file survives.
7. Removes only its own temporary containers and volumes, including on failure.

For an equivalent real HTTP-process test without Docker:

```bash
python integration_test.py --local
```

### Verification

All 27 pytest cases and the local HTTP-process integration scenario passed
using Python 3.12 and the pinned runtime dependencies. Earlier manual checks
on macOS verified the Docker image, volume mounting and data persistence
after container removal.

[GitHub Actions run #1](https://github.com/Ramzy-22/Python_course_work/actions/runs/51940606058)
completed successfully using Python 3.14, including all 27 pytest cases and the
Docker Compose integration scenario. The source node was stopped and Node 2
returned the original files byte-for-byte; replacing Node 2 also preserved the data.

## Repository structure

| File | Purpose |
|---|---|
| coursework1.py | Original chunking, hashing, manifest and disk storage functions |
| main.py | Node API, verified peer retrieval, reconstruction and replication |
| uploader.py | Image generator and uploader API |
| Dockerfile, compose.yaml | Reproducible three-container deployment |
| requirements.txt, requirements-dev.txt | Runtime and testing dependencies |
| test_coursework.py, test_api.py | Automated pytest suite |
| integration_test.py | Isolated Docker and local HTTP integration scenarios |
| peer_test.py, peer_test2.py, verify_replication.py | Earlier manual experiments |

## Scope and limitations

This implementation covers the required file-based coursework up to the test
stage. PostgreSQL and automatic discovery of newly joining replicas are optional
extensions and are not implemented. Peers are explicitly configured. The
application is for a trusted local environment, not a production IPFS service;
it buffers files in memory and has no authentication or background retry queue.

The foundational storage and peer replication code was developed by the student
during the coursework. AI assistance was used for the final deployment,
uploader, test suite, API robustness improvements and documentation.
