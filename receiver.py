"""Local stand-in for a central IT dataset receiver. Run as a Compose service."""
import json
import os
import sqlite3
from contextlib import closing
from http import HTTPStatus
from uuid import uuid4
from wsgiref.simple_server import make_server


def validate(payload):
    if not isinstance(payload, dict):
        raise ValueError
    for name in ("dataset_id", "sample_id", "run_id", "application"):
        if not isinstance(payload.get(name), str) or not payload[name].strip():
            raise ValueError
    for name in ("sample_type", "preservation", "library_prep"):
        if payload[name] is not None and not isinstance(payload[name], str):
            raise ValueError
    files = payload["files"]
    if payload["read_layout"] != "paired-end" or not isinstance(files, list) or len(files) != 2:
        raise ValueError
    for obj in files:
        if not isinstance(obj, dict) or not all(isinstance(obj.get(k), str) and obj[k].strip()
                                                for k in ("role", "bucket", "key")):
            raise ValueError
    if {obj["role"] for obj in files} != {"R1", "R2"} or len({(f["bucket"], f["key"]) for f in files}) != 2:
        raise ValueError


def build_receiver(database):
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS datasets (
            dataset_id TEXT PRIMARY KEY, payload TEXT NOT NULL, receipt TEXT NOT NULL UNIQUE
        )""")

    def register(environ):
        if environ["PATH_INFO"] != "/datasets":
            return HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"}
        if environ["REQUEST_METHOD"] != "POST":
            return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Use POST"}
        try:
            size = int(environ.get("CONTENT_LENGTH") or "0")
            if not 0 < size <= 65536:
                raise ValueError
            payload = json.loads(environ["wsgi.input"].read(size))
            validate(payload)
            dataset_id = payload["dataset_id"]
            canonical = json.dumps(payload, sort_keys=True, allow_nan=False)
        except (ValueError, KeyError, TypeError, RecursionError):
            return HTTPStatus.BAD_REQUEST, {"error": "Expected paired-end dataset metadata and distinct R1 and R2 object references"}

        with closing(sqlite3.connect(database)) as conn, conn:
            created = conn.execute(
                "INSERT INTO datasets VALUES (?, ?, ?) ON CONFLICT(dataset_id) DO NOTHING",
                (dataset_id, canonical, str(uuid4())),
            ).rowcount
            original, receipt = conn.execute(
                "SELECT payload, receipt FROM datasets WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
        if original != canonical:
            return HTTPStatus.CONFLICT, {"error": "This dataset ID already has a different registration"}
        status = HTTPStatus.CREATED if created else HTTPStatus.OK
        return status, {"dataset_id": dataset_id, "receipt": receipt}

    def application(environ, start_response):
        status, result = register(environ)
        body = json.dumps(result).encode()
        start_response(f"{status.value} {status.phrase}", [
            ("Content-Type", "application/json"), ("Content-Length", str(len(body)))])
        return [body]

    return application


if __name__ == "__main__":
    app = build_receiver(os.environ["RECEIVER_DATABASE"])
    with make_server("0.0.0.0", 8080, app) as server:
        server.serve_forever()
