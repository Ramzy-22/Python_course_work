"""One-command integration test. Default: Docker Compose; --local: actual HTTP processes."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import uuid

import requests

from uploader import generate_image

ROOT = Path(__file__).resolve().parent


def free_ports():
    sockets = [socket.socket() for _ in range(3)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


def wait_ready(url, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if requests.get(f"{url}/health", timeout=1).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Service did not start: {url}")


def check_scenario(urls, stop_node1, replace_node2):
    node1, node2, uploader = urls
    for url in urls:
        wait_ready(url)
        assert requests.get(f"{url}/docs", timeout=5).status_code == 200

    data = os.urandom(3599)
    upload = requests.put(f"{node1}/files", files={"file": ("sample.bin", data)}, timeout=150)
    upload.raise_for_status()
    info = upload.json()
    assert info["replicated"] and info["chunk_count"] == 4
    cid = info["cid"]
    print(f"Upload and replication acknowledged: {cid}", flush=True)

    # Independently exercise the separate uploader service.
    seed = int.from_bytes(os.urandom(4), "big")
    generated = requests.post(f"{uploader}/generate", params={"seed": seed}, timeout=180)
    generated.raise_for_status()
    image = generate_image(48, 32, seed)
    image_cid = generated.json()["cid"]
    print("Uploader generated and uploaded a multi-block PPM image", flush=True)

    # With both nodes alive, a missing CID must return promptly (no forwarding loop).
    assert requests.get(f"{node2}/files/{'0' * 64}", timeout=10).status_code == 404

    # Do NOT download the sample on Node 2 before stopping Node 1.
    # This proves eager replication, not simply read-through caching.
    stop_node1()
    try:
        requests.get(f"{node1}/health", timeout=2).raise_for_status()
    except requests.RequestException:
        pass
    else:
        raise AssertionError("Node 1 is still reachable")
    for expected, file_cid in [(data, cid), (image, image_cid)]:
        response = requests.get(f"{node2}/files/{file_cid}", timeout=15)
        response.raise_for_status()
        assert response.content == expected
    print("PASS: Node 1 stopped; both files identical on Node 2", flush=True)

    replace_node2()
    wait_ready(node2)
    response = requests.get(f"{node2}/files/{cid}", timeout=15)
    response.raise_for_status()
    assert response.content == data
    print("PASS: Node 2 replaced; persistent data still identical", flush=True)


def docker_test(ports, urls):
    # A unique Compose project and temporary volumes prevent the test from
    # stopping a user's running coursework or removing their stored files.
    project = "ipfs-test-" + uuid.uuid4().hex[:10]
    env = {**os.environ, **dict(zip(
        ["NODE1_PORT", "NODE2_PORT", "UPLOADER_PORT"], map(str, ports)))}
    base = ["docker", "compose", "-p", project, "-f", str(ROOT / "compose.yaml")]

    def compose(*args, check=True):
        return subprocess.run(base + list(args), cwd=ROOT, env=env, check=check)

    # Check Docker availability before entering the cleanup block.
    subprocess.run(["docker", "info"], check=True, stdout=subprocess.DEVNULL)
    try:
        compose("up", "-d", "--build", "--wait")
        def stop():
            # Stop the exact test container, as specified by the assignment.
            container = subprocess.check_output(base + ["ps", "-q", "node1"],
                                                cwd=ROOT, env=env, text=True).strip()
            subprocess.run(["docker", "stop", container], check=True)

        def replace():
            compose("stop", "node2")
            compose("rm", "-f", "node2")
            compose("up", "-d", "--no-deps", "node2")

        check_scenario(urls, stop, replace)
    except Exception:
        compose("logs", "--tail", "100", check=False)
        raise
    finally:
        compose("down", "-v", "--remove-orphans", check=False)


def local_test(ports, urls):
    """Run the same HTTP scenario without Docker, using independent temp directories."""
    with tempfile.TemporaryDirectory() as tmp:
        processes = {}
        node1, node2, _ = urls

        def start(index):
            env = os.environ.copy()
            for key in ("IPFS_PEER", "IPFS_REPLICA_URL", "IPFS_NODE_URL"):
                env.pop(key, None)
            if index < 2:
                peer = (node2, node1)[index]
                env.update(IPFS_STORAGE_DIR=str(Path(tmp) / f"node{index + 1}"),
                           IPFS_PEER=peer, IPFS_REPLICA_URL=peer)
            else:
                env["IPFS_NODE_URL"] = node1
            module = "main:app" if index < 2 else "uploader:app"
            processes[index] = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", module, "--host", "127.0.0.1",
                 "--port", str(ports[index]), "--log-level", "warning"], cwd=ROOT, env=env)

        def stop(index):
            process = processes.pop(index)
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

        def replace():
            stop(1)
            start(1)

        try:
            for index in range(3):
                start(index)
            check_scenario(urls, lambda: stop(0), replace)
        finally:
            for index in list(processes):
                stop(index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Run without Docker")
    args = parser.parse_args()
    ports = free_ports()
    urls = [f"http://127.0.0.1:{port}" for port in ports]
    if args.local:
        local_test(ports, urls)
    else:
        docker_test(ports, urls)
    print("ALL INTEGRATION CHECKS PASSED")
