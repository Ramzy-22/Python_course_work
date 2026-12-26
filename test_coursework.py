import hashlib
import json

import pytest

from coursework1 import (
    split_into_chunks, calculate_cid, calculate_cids, create_manifest,
    store_chunks, reconstruct_from_manifest, reconstruct_from_disk,
    save_block, save_manifest,
)


@pytest.mark.parametrize("data,size,expected", [
    (b"ABCDEFGHIJ", 4, [b"ABCD", b"EFGH", b"IJ"]),
    (b"ABCD", 2, [b"AB", b"CD"]),
    (b"", 4, []),
    (b"abc", 100, [b"abc"]),
])
def test_split(data, size, expected):
    assert split_into_chunks(data, size) == expected


@pytest.mark.parametrize("size", [0, -1])
def test_invalid_chunk_size(size):
    with pytest.raises(ValueError):
        split_into_chunks(b"abc", size)


def test_cid_known_value():
    assert calculate_cid(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_change_one_byte():
    assert calculate_cid(b"abc") != calculate_cid(b"abd")


@pytest.mark.parametrize("original", [b"", b"ABCDABCD123", bytes(range(256)) * 20])
def test_reconstruct_from_manifest(original):
    chunks = split_into_chunks(original, 4)
    cids = calculate_cids(chunks)
    manifest = create_manifest(cids)
    assert json.loads(manifest)["chunks"] == cids
    assert reconstruct_from_manifest(manifest, store_chunks(chunks)) == original


def test_duplicate_blocks():
    chunks = [b"abcd", b"abcd"]
    assert len(store_chunks(chunks)) == 1
    assert reconstruct_from_manifest(create_manifest(calculate_cids(chunks)),
                                     store_chunks(chunks)) == b"abcdabcd"


def test_disk_reconstruction(monkeypatch, tmp_path):
    monkeypatch.setenv("IPFS_STORAGE_DIR", str(tmp_path))
    original = b"test file" * 300
    chunks = split_into_chunks(original, 1024)
    cids = calculate_cids(chunks)
    for cid, chunk in zip(cids, chunks):
        save_block(cid, chunk)
    manifest = create_manifest(cids)
    cid = hashlib.sha256(manifest).hexdigest()
    save_manifest(cid, manifest)
    assert reconstruct_from_disk(cid) == original
