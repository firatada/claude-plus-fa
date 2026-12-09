"""Runs the sign-up server's tests (server/test, node:test on an in-memory stand-in for D1; no real database, no network).

    python -I tools/test-server.py
"""
import os
import subprocess
import sys

SERVER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server")
sys.exit(subprocess.call(["node", "--test", "test/worker.test.js"], cwd=SERVER))
