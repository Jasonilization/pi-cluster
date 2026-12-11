from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.atlas_setup import (
    build_config,
    default_args,
    parse_port,
    redact_env,
    render_env,
    render_launchd_plist,
    render_start_ps1,
    render_start_sh,
    render_systemd_unit,
    render_windows_service_ps1,
    main,
)


class InstallerRenderTest(unittest.TestCase):
    def config(self, **overrides):
        args = default_args()
        for key, value in overrides.items():
            setattr(args, key, value)
        return build_config(args)

    def test_env_contains_services_when_enabled(self):
        config = self.config(bind="0.0.0.0", port=9000, agent=True, node_name="pi-iota", compute=True, ai=True, nvidia_key="nv-test-key")
        text = render_env(config)
        self.assertIn("ATLAS_HOST=0.0.0.0", text)
        self.assertIn("ATLAS_PORT=9000", text)
        self.assertIn("ATLAS_NODE_NAME=pi-iota", text)
        self.assertIn("ATLAS_COMPUTE_ENABLE=1", text)
        self.assertIn("ATLAS_AI_ENABLED=1", text)

    def test_env_omits_disabled_services(self):
        text = render_env(self.config())
        self.assertNotIn("ATLAS_COMPUTE_ENABLE", text)
        self.assertNotIn("ATLAS_AGENT_TOKEN", text)
        self.assertNotIn("NVIDIA_API_KEY", text)

    def test_redact_hides_secrets(self):
        config = self.config(admin_password="supersecret1", ai=True, nvidia_key="nv-secret", agent=True, agent_token="tok-secret")
        text = render_env(config)
        redacted = redact_env(text)
        for secret in ("supersecret1", "nv-secret", "tok-secret"):
            self.assertNotIn(secret, redacted)
            self.assertIn(secret, text)  # real file keeps them; only display redacts

    def test_start_scripts_reference_env_and_factory(self):
        config = self.config()
        self.assertIn("uvicorn atlas.app:create_app --factory", render_start_sh(config))
        self.assertIn("atlas.agent", render_start_ps1("agent"))
        self.assertIn("atlas.app:create_app --factory", render_start_ps1("control"))

    def test_systemd_unit_uses_environment_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            unit = render_systemd_unit(self.config(), Path(tmp))
        self.assertIn("EnvironmentFile=", unit)
        self.assertIn("atlas.app:create_app --factory", unit)
        self.assertIn("WantedBy=multi-user.target", unit)

    def test_launchd_and_windows_service_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            plist = render_launchd_plist(self.config(), Path(tmp))
            script = render_windows_service_ps1(self.config(), Path(tmp))
        self.assertIn("com.pi-cluster.atlas", plist)
        self.assertIn("RunAtLoad", plist)
        self.assertIn("Register-ScheduledTask", script)
        self.assertIn("ATLAS Control", script)

    def test_port_validation(self):
        self.assertEqual(parse_port("8840"), 8840)
        with self.assertRaises(Exception):
            parse_port("70000")
        with self.assertRaises(Exception):
            parse_port("nope")


class InstallerDryRunTest(unittest.TestCase):
    def test_dry_run_writes_nothing_and_redacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("builtins.print") as printed:
                result = main([
                    "--dry-run", "--yes", "--install-dir", tmp,
                    "--admin-password", "supersecret1", "--ai", "--nvidia-key", "nv-secret",
                    "--skip-deps", "--skip-build", "--skip-smoke",
                ])
            self.assertEqual(result, 0)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            output = "\n".join(str(call.args[0]) if call.args else "" for call in printed.call_args_list)
            self.assertNotIn("supersecret1", output)
            self.assertNotIn("nv-secret", output)


class AdminPresetTest(unittest.TestCase):
    def preset_store(self, root: Path):
        from atlas.store import Store

        store = Store(root)
        store.ensure()
        return store

    def test_preset_admin_credentials_on_first_setup(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ATLAS_ADMIN_USERNAME": "boss", "ATLAS_ADMIN_PASSWORD": "preset-pass-1"}):
            store = self.preset_store(Path(tmp))
            self.assertEqual(store.admin_username(), "boss")
            self.assertTrue(store.check_password("boss", "preset-pass-1"))

    def test_existing_admin_is_never_replaced_by_preset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.dict(os.environ, {"ATLAS_ADMIN_PASSWORD": "first-pass-1"}, clear=False):
                os.environ.pop("ATLAS_ADMIN_USERNAME", None)
                first = self.preset_store(root)
                self.assertTrue(first.check_password("jason", "first-pass-1"))
            with mock.patch.dict(os.environ, {"ATLAS_ADMIN_PASSWORD": "second-pass-2"}, clear=False):
                os.environ.pop("ATLAS_ADMIN_USERNAME", None)
                second = self.preset_store(root)
                self.assertTrue(second.check_password("jason", "first-pass-1"))
                self.assertFalse(second.check_password("jason", "second-pass-2"))


if __name__ == "__main__":
    unittest.main()
