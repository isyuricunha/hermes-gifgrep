import os
import subprocess
import sys
import time
import unittest
import client

class BoundedProcessTest(unittest.TestCase):
    def run_child(self, code, stdout_limit=64, stderr_limit=64, timeout=5):
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        return client.run_bounded([sys.executable, "-I", "-c", code], env=env, timeout=timeout,
                                  stdout_limit=stdout_limit, stderr_limit=stderr_limit)

    def test_exact_caps_and_exit_code(self):
        result = self.run_child("import sys; sys.stdout.buffer.write(b'x'*64); sys.stderr.buffer.write(b'y'*64); sys.exit(7)")
        self.assertEqual(result.stdout, b"x"*64)
        self.assertEqual(result.stderr, b"y"*64)
        self.assertEqual(result.returncode, 7)

    def test_both_large_pipes_are_drained(self):
        result = self.run_child("import sys; sys.stdout.buffer.write(b'x'*100000); sys.stderr.buffer.write(b'y'*100000)",
                                stdout_limit=100000, stderr_limit=100000)
        self.assertEqual(len(result.stdout), 100000)
        self.assertEqual(len(result.stderr), 100000)

    def test_oversized_stdout_and_stderr_are_killed(self):
        for stream in ("stdout", "stderr"):
            with self.subTest(stream=stream), self.assertRaisesRegex(client.GifError, "size limit"):
                self.run_child(f"import sys; sys.{stream}.buffer.write(b'x'*1000000)")

    def test_timeout_kills_child(self):
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_child("import time; time.sleep(10)", timeout=0.15)
        self.assertLess(time.monotonic() - started, 5)
