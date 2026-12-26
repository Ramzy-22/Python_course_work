import hashlib

import pytest
import requests
from fastapi.testclient import TestClient

import main
import uploader
from coursework1 import calculate_cid, create_manifest, save_block


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("IPFS_STORAGE_DIR", str(tmp_path))
    monkeypatch.delenv("IPFS_PEER", raising=False)
    monkeypatch.delenv("IPFS_REPLICA_URL", raising=False)
    return TestClient(main.app)


@pytest.mark.parametrize("data", [b"", bytes(range(256)) * 12])
def test_upload_download(client, data):
    upload = client.put("/files", files={"file": ("sample.bin", data)})
    assert upload.status_code == 200
    info = upload.json()
    assert info["size"] == len(data)
    assert info["chunk_count"] == (len(data) + 1023) // 1024
    cid = info["cid"]
    manifest = client.get(f"/manifests/{cid}")
    assert calculate_cid(manifest.content) == cid
    for block_cid in manifest.json()["chunks"]:
        block = client.get(f"/blocks/{block_cid}")
        assert calculate_cid(block.content) == block_cid
    assert client.get(f"/files/{cid}").content == data


@pytest.mark.parametrize("resource", ["files", "manifests", "blocks"])
def test_invalid_and_missing(client, resource):
    assert client.get(f"/{resource}/abc").status_code == 400
    assert client.get(f"/{resource}/{'0' * 64}").status_code == 404


def test_peer_fetch_and_cache(client, monkeypatch):
    data = b"test remote block"
    cid = calculate_cid(data)
    monkeypatch.setenv("IPFS_PEER", "http://peer:8000")
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        assert kwargs["params"] == {"local_only": "true"}
        response = requests.Response()
        response.status_code = 200
        response._content = data
        return response

    monkeypatch.setattr(main.requests, "get", fake_get)
    assert client.get(f"/blocks/{cid}").content == data
    assert client.get(f"/blocks/{cid}").content == data
    assert len(calls) == 1


@pytest.mark.parametrize("exception,expected", [
    (requests.exceptions.Timeout, 504),
    (requests.exceptions.ConnectionError, 502),
])
def test_peer_failures(client, monkeypatch, exception, expected):
    monkeypatch.setenv("IPFS_PEER", "http://peer:8000")

    def fail(*args, **kwargs):
        raise exception("test failure")

    monkeypatch.setattr(main.requests, "get", fail)
    assert client.get(f"/files/{'0' * 64}").status_code == expected
    assert client.post(f"/replicate/{'0' * 64}").status_code == expected


def test_reject_bad_peer_bytes(client, monkeypatch, tmp_path):
    monkeypatch.setenv("IPFS_PEER", "http://peer:8000")
    cid = calculate_cid(b"original")
    response = requests.Response()
    response.status_code = 200
    response._content = b"corrupt"
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: response)
    assert client.get(f"/blocks/{cid}").status_code == 502
    assert not (tmp_path / "blocks" / cid).exists()


def test_local_only_does_not_forward(client, monkeypatch):
    monkeypatch.setenv("IPFS_PEER", "http://peer:8000")
    def unexpected(*args, **kwargs):
        pytest.fail("A local-only request must not contact a peer")
    monkeypatch.setattr(main.requests, "get", unexpected)
    assert client.get(f"/blocks/{'0' * 64}?local_only=true").status_code == 404


def test_local_corruption_detected(client):
    cid = calculate_cid(b"correct")
    save_block(cid, b"wrong")
    assert client.get(f"/blocks/{cid}").status_code == 502


def test_reject_malformed_manifest(client, monkeypatch):
    data = create_manifest(["../../outside"])
    cid = calculate_cid(data)
    monkeypatch.setenv("IPFS_PEER", "http://peer:8000")
    response = requests.Response()
    response.status_code = 200
    response._content = data
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: response)
    assert client.get(f"/files/{cid}").status_code == 502


def test_upload_failure_retains_local_data(client, monkeypatch):
    monkeypatch.setenv("IPFS_REPLICA_URL", "http://offline:8000")
    def fail(*args, **kwargs):
        raise requests.exceptions.ConnectionError("Offline")
    monkeypatch.setattr(main.requests, "post", fail)
    data = b"still saved"
    response = client.put("/files", files={"file": ("demo.bin", data)})
    assert response.status_code == 502
    cid = response.json()["detail"]["cid"]
    assert client.get(f"/files/{cid}").content == data


def test_generated_image_upload(client, monkeypatch):
    def forward(url, files, timeout):
        return client.put("/files", files=files)
    monkeypatch.setattr(uploader.requests, "put", forward)
    response = TestClient(uploader.app).post("/generate?seed=123")
    assert response.status_code == 200
    info = response.json()
    expected = uploader.generate_image(48, 32, 123)
    assert expected.startswith(b"P6\n48 32\n255\n")
    assert info["sha256"] == hashlib.sha256(expected).hexdigest()
    assert client.get(f"/files/{info['cid']}").content == expected
    assert TestClient(uploader.app).get("/docs").status_code == 200
