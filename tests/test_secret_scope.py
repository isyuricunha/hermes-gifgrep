import contextvars
import os
import sys
import types
import unittest
from unittest.mock import patch
import client

class SecretScopeTest(unittest.TestCase):
    def test_scoped_credentials_and_parallel_context(self):
        scope = contextvars.ContextVar("profile", default=None)
        agent = types.ModuleType("agent")
        agent.__path__ = []
        secrets = types.ModuleType("agent.secret_scope")
        def get_secret(name):
            mapping = scope.get()
            if mapping is None:
                raise RuntimeError("unscoped")
            return mapping.get(name)
        secrets.get_secret = get_secret
        token = scope.set({"GIPHY_API_KEY": "scoped-fake", "GIFS_API_KEY": "scoped-rest"})
        try:
            with patch.dict(sys.modules, {"agent": agent, "agent.secret_scope": secrets}), patch.dict(os.environ, {"KLIPY_API_KEY": "ambient-fake", "GIPHY_API_KEY": "wrong-profile"}):
                self.assertEqual(client.provider_key("giphy"), "scoped-fake")
                self.assertEqual(client.provider_key("klipy"), "")
                self.assertEqual(client.provider_key("gifukai"), "")
                with patch.object(client, "_search_provider", side_effect=lambda binary, query, provider, limit: [{"title": client.provider_key(provider)}]), patch.object(client, "_search_gifs_so", side_effect=lambda *a, **kw: [{"title": client.provider_key("gifs_so")}]), patch.object(client.shutil, "which", return_value="/bin/gifgrep"):
                    groups = client.search("cat", "cross", cross_enabled=True, cross_providers=["giphy", "klipy", "gifs_so"])["groups"]
                    self.assertEqual([g["status"] for g in groups], ["ok", "not_configured", "ok"])
                    self.assertEqual([groups[i]["results"][0]["title"] for i in (0, 2)], ["scoped-fake", "scoped-rest"])
                scope.set(None)
                with self.assertRaisesRegex(RuntimeError, "unscoped"):
                    client.provider_key("giphy")
        finally:
            scope.reset(token)
