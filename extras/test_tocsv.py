#!/usr/bin/env python3
"""Regression tests for extras/tocsv.py (standard library only)."""
import csv
import http.server
import io
import json
import os
import subprocess
import sys
import threading
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tocsv.py")


class _Handler(http.server.BaseHTTPRequestHandler):
    # Filled in by each test: list of (status, body) responses, one per request.
    responses = []
    seen_paths = []

    def do_GET(self):
        type(self).seen_paths.append(self.path)
        if type(self).responses:
            status, body = type(self).responses.pop(0)
        else:
            status, body = 200, b"{}"
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TocsVTest(unittest.TestCase):
    def setUp(self):
        _Handler.responses = []
        _Handler.seen_paths = []
        self.server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.host = "127.0.0.1:%d" % self.server.server_port
        self.base = "http://%s" % self.host

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def run_script(self, *args):
        return subprocess.run(
            [sys.executable, SCRIPT, *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_host_defaults_to_api_io(self):
        _Handler.responses = [(200, json.dumps({"timestamp": 5, "D2": 1}).encode())]
        result = self.run_script("--host", self.host, "-c", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(_Handler.seen_paths, ["/api/io"])
        rows = list(csv.reader(io.StringIO(result.stdout)))
        self.assertEqual(rows, [["timestamp", "D2"], ["5", "1"]])

    def test_url_reads_multiple_records(self):
        _Handler.responses = [
            (200, json.dumps({"timestamp": 1, "D2": 1}).encode()),
            (200, json.dumps({"timestamp": 2, "D2": 0}).encode()),
        ]
        result = self.run_script("--url", self.base + "/api/io", "-c", "2", "-i", "0")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.reader(io.StringIO(result.stdout)))
        self.assertEqual(
            rows,
            [["timestamp", "D2"], ["1", "1"], ["2", "0"]],
        )

    def test_unixtime_column(self):
        _Handler.responses = [(200, json.dumps({"timestamp": 5, "D2": 1}).encode())]
        result = self.run_script("--url", self.base + "/api/io", "-c", "1", "-u")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.reader(io.StringIO(result.stdout)))
        self.assertEqual(rows[0], ["unixtime", "timestamp", "D2"])
        self.assertEqual(rows[1][1:], ["5", "1"])
        self.assertGreater(float(rows[1][0]), 0)

    def test_stops_on_error_by_default(self):
        _Handler.responses = [(500, b"boom")]
        result = self.run_script("--url", self.base + "/api/io", "-c", "1")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("HTTP Error 500", result.stderr)

    def test_ignore_errors_keeps_polling(self):
        _Handler.responses = [
            (500, b"boom"),
            (200, json.dumps({"timestamp": 5, "D2": 1}).encode()),
        ]
        result = self.run_script("--url", self.base + "/api/io", "-c", "2", "-i", "0", "-E")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HTTP Error 500", result.stderr)
        rows = list(csv.reader(io.StringIO(result.stdout)))
        self.assertEqual(rows, [["timestamp", "D2"], ["5", "1"]])

    def test_report_errors_writes_csv_column(self):
        _Handler.responses = [
            (200, json.dumps({"timestamp": 5, "D2": 1}).encode()),
            (500, b"boom"),
        ]
        result = self.run_script("--url", self.base + "/api/io", "-c", "2", "-i", "0", "-e")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.reader(io.StringIO(result.stdout)))
        self.assertEqual(rows[0], ["timestamp", "D2", "error"])
        self.assertEqual(rows[1], ["5", "1", ""])
        self.assertIn("HTTP Error 500", rows[2][2])

    def test_missing_host_or_url_is_usage_error(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 2)
        self.assertIn("one of --host or --url must be specified", result.stderr)


if __name__ == "__main__":
    unittest.main()
