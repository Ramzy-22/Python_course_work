# Python Coursework — IPFS-inspired Distributed File Storage

**Project status:** Work in progress. This README describes the implementation and manual tests completed as of 25 December 2026. Docker Compose, persistent container storage, a separate uploader service and automated tests are still being developed.

## Overview

This coursework implements a simplified, IPFS-inspired content-addressed file storage system in Python. It divides files into blocks, identifies each block using a SHA-256 hash, and stores an ordered manifest describing how to reconstruct the file. Two FastAPI nodes can exchange data over HTTP, replicate files and recover missing blocks or manifests from a configured peer.

The project is an educational implementation rather than a full implementation of the IPFS protocol. Its CIDs are lowercase SHA-256 hexadecimal strings, not standard IPFS multiformat CIDs.

## Implemented functionality

- Split uploaded files into blocks of up to 1024 bytes.
- Calculate SHA-256 identifiers for blocks and manifests.
- Store blocks and manifests on disk using their CIDs as filenames.
- Reconstruct files by joining blocks in manifest order.
- Upload and retrieve files, blocks and manifests through a REST API.
- Configure independent storage directories and peer addresses using environment variables.
- Automatically notify a replica node after an upload when a replica URL is configured.
- Retrieve missing data from a peer, verify its hash and cache verified bytes locally.
- Reconstruct fully cached files even when the peer is offline.
- Handle invalid CIDs, missing data, connection failures, timeouts and peer integrity failures on retrieval endpoints.
- Build and run the node inside Docker (single-container startup and storage verified locally).

## Architecture

```mermaid
flowchart TD
    C[Client] -->|Upload or download| N1[Node 1]
    C -->|Download| N2[Node 2]
    N1 -->|Replication notification| N2
    N2 -->|Fetch missing manifests or blocks| N1
    N1 --> S1[(Node 1 storage)]
    N2 --> S2[(Node 2 storage)]
```

A file upload produces a manifest of the form:

```json
{
  "chunks": ["<block-cid-1>", "<block-cid-2>"]
}
```

The manifest is serialized to UTF-8 JSON bytes and hashed to produce the file's manifest CID. The order of block CIDs is preserved. The manifest endpoint returns the original stored bytes so that JSON reserialization does not change its hash.

During retrieval, each node checks local storage first. If data is missing, it requests the data from its configured peer. The received bytes must match the requested SHA-256 CID before they are saved. Reconstruction fails rather than returning a partial file if a required block cannot be obtained. Local reads currently trust stored data; integrity verification covers remotely fetched bytes.

## Project structure

| File | Purpose |
| --- | --- |
| `coursework1.py` | Chunking, hashing, manifest serialization, disk storage and local reconstruction |
| `main.py` | FastAPI endpoints, peer retrieval, replication, reconstruction and error handling |
| `peer_test.py`, `peer_test2.py` | Manual peer communication and integrity experiments |
| `verify_replication.py` | Byte-for-byte comparison of original stored data and a downloaded replica |
| `Dockerfile` | Node image build instructions (implemented and tested locally; to be committed if not yet present) |
| `requirements.txt` | Runtime dependencies (prepared locally; to be committed if not yet present) |

## Running locally

Python 3.14 was used during development. The main external dependencies are FastAPI, Uvicorn, Requests and python-multipart.

```bash
git clone https://github.com/Ramzy-22/Python_course_work.git
cd Python_course_work
python3 -m venv .venv
source .venv/bin/activate
```

If `requirements.txt` is present, install it:

```bash
python -m pip install -r requirements.txt
```

Otherwise, install the runtime dependencies directly:

```bash
python -m pip install fastapi==0.165.0 uvicorn==0.55.0 requests==2.34.2 python-multipart==0.0.34
```

Start two separate processes from the project directory (activate the virtual environment in both terminals).

**Node 1 (port 8000):**

```bash
IPFS_STORAGE_DIR=storage_node1 IPFS_PEER="" IPFS_REPLICA_URL=http://127.0.0.1:8001 python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Node 2 (port 8001):**

```bash
IPFS_STORAGE_DIR=storage_node2 IPFS_PEER=http://127.0.0.1:8000 IPFS_REPLICA_URL="" python -m uvicorn main:app --host 127.0.0.1 --port 8001
```

Start both nodes before uploading to Node 1. This one-way configuration avoids circular peer requests for missing data. For a standalone node, leave both peer-related variables empty.

Swagger UI: [Node 1](http://127.0.0.1:8000/docs) and [Node 2](http://127.0.0.1:8001/docs).

### Configuration

| Variable | Meaning |
| --- | --- |
| `IPFS_STORAGE_DIR` | Root storage directory (default: `storage`) |
| `IPFS_PEER` | Base URL of the peer used to retrieve missing data (optional) |
| `IPFS_REPLICA_URL` | Base URL of the node notified after an upload (optional) |

## REST API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Check that the node is running |
| PUT | `/files` | Upload a file as multipart form data using field `file` |
| GET | `/files/{cid}` | Download a reconstructed file using its manifest CID |
| GET | `/manifests/{cid}` | Retrieve the original JSON manifest bytes |
| GET | `/blocks/{cid}` | Retrieve individual block bytes |
| POST | `/replicate/{cid}` | Retrieve a manifest and all its blocks from the configured peer |

Example upload (replace `example.bin` with a local file):

```bash
curl -X PUT -F 'file=@example.bin' http://127.0.0.1:8000/files
```

The response contains the filename, size, chunk count, block CIDs (`cids`) and manifest CID (`cid`). Use the manifest CID to download the reconstructed file:

```bash
curl --fail -o recovered.bin http://127.0.0.1:8001/files/YOUR_MANIFEST_CID
cmp example.bin recovered.bin
```

### Retrieval error handling

| Status | Meaning |
| --- | --- |
| 400 | Invalid CID format |
| 404 | Requested data is missing and cannot be found through the configured retrieval path |
| 502 | Peer connection failed, peer returned another HTTP error, or fetched data failed CID verification |
| 504 | Peer request timed out |

Custom exceptions distinguish an unconfigured peer (`PeerNotConfiguredError`) from a hash mismatch (`CIDMismatchError`). The full error mapping currently applies to the retrieval endpoints; upload and replication failure handling can be improved.

## Docker (current development stage)

A single node image has been built and started successfully on macOS with Apple Silicon. Once the locally prepared Dockerfile and requirements file are present in the checkout, the following commands reproduce the single-node setup:

```bash
docker build -t ipfs-node:1.0 .
docker run --name ipfs-node1 -p 127.0.0.1:8000:8000 -e IPFS_STORAGE_DIR=storage -d ipfs-node:1.0
docker logs ipfs-node1
```

Stop any local server already using port 8000 before running the container. Access the API at `http://127.0.0.1:8000/docs`.

At this stage, the container's writable filesystem is used for storage. Stopping and restarting the same container preserves its data, but removing the container can discard it. Separate named volumes and a multi-container Docker Compose configuration are the next deployment tasks.

## Manual testing results

The following scenarios were exercised during development using two local FastAPI nodes, with a temporary slow HTTP server for the timeout tests:

| Scenario | Observed result |
| --- | --- |
| Invalid CID | 400 |
| Missing data without a configured peer | 404 |
| Data missing from both nodes | 404 |
| Missing data with peer offline | 502 |
| Missing block recovered from an online peer | 200; recovered block matched its backup |
| Fully cached file retrieved with peer offline | 200 |
| Deliberately corrupted block returned by peer | 502; rejected block not written to receiving node |
| Peer delayed beyond request timeout | 504 |

Replication tests also returned byte-for-byte identical data for files of 3,599, 248,785 and 661,318 bytes. A Docker image was successfully built, its FastAPI server started, and generated block and manifest files were inspected inside the running container.

These are manual development checks, not a complete automated or production test suite.

## Remaining work

- [ ] Mount independent persistent Docker volumes and test container replacement.
- [ ] Configure and test multi-node Docker Compose deployment.
- [ ] Implement the separate uploader service.
- [ ] Add automated tests, including negative cases.
- [ ] Complete final documentation and verification against coursework requirements.

The current application is intended for a trusted local coursework environment. Authentication, general peer discovery, circular request prevention in arbitrary peer topologies, and production-scale storage and security are outside the current tested implementation.
