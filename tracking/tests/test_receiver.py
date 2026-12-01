import http.client
import json
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest import TestCase
from wsgiref.simple_server import make_server

from receiver import build_receiver


@contextmanager
def receiver_server(middleware=lambda app: app):
    with tempfile.TemporaryDirectory() as directory:
        app = build_receiver(Path(directory) / "datasets.sqlite3")
        with make_server("127.0.0.1", 0, middleware(app)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server.server_port
            finally:
                server.shutdown()
                thread.join()


def submit(port, payload):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        conn.request("POST", "/datasets", json.dumps(payload), {"Content-Type": "application/json"})
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


class ReceiverTests(TestCase):
    def test_create_replay_conflict_preserves_first_registration(self):
        payload = {"dataset_id": "DS:R-020:S-0101", "sample_id": "S-0101", "run_id": "R-020",
                   "application": "RNA-seq", "read_layout": "paired-end", "preservation": None,
                   "library_prep": None, "sample_type": "RNA",
                   "files": [{"role": role, "bucket": "demo", "key": role} for role in ("R1", "R2")]}
        with receiver_server() as port:
            incomplete = dict(payload)
            incomplete.pop("files")
            self.assertEqual(submit(port, incomplete)[0], 400)
            status, accepted = submit(port, payload)
            self.assertEqual(status, 201)
            self.assertTrue(accepted["receipt"])
            self.assertEqual(accepted["dataset_id"], payload["dataset_id"])
            self.assertEqual(submit(port, dict(reversed(payload.items()))), (200, accepted))
            self.assertEqual(submit(port, {**payload, "sample_type": "other"})[0], 409)
            self.assertEqual(submit(port, payload), (200, accepted))
