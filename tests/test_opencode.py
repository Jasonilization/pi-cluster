import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OpenCodeGuardTest(unittest.TestCase):
    def test_config_matches_the_mac_provider_without_blender_or_a_key(self):
        config = json.loads((ROOT / "opencode" / "opencode.json").read_text(encoding="utf-8"))
        provider = config["provider"]["nvidia-step"]
        self.assertEqual(provider["options"]["baseURL"], "https://integrate.api.nvidia.com/v1")
        self.assertEqual(provider["options"]["apiKey"], "{env:NVIDIA_API_KEY}")
        self.assertIn("moonshotai/kimi-k3.1-pro", provider["models"])
        self.assertIn("stepfun-ai/step-5-preview", provider["models"])
        self.assertNotIn("mcp", config)
        text = json.dumps(config).lower()
        self.assertNotIn("blender", text)
        self.assertNotIn("pinas", text)
        edit = config["permission"]["edit"]
        bash = config["permission"]["bash"]
        for path in ("/etc/exports", "/nfs/**", "/boot/**", "/etc/pihole/**", "/opt/AdGuardHome/**", "/srv/nas/orbit/**"):
            self.assertEqual(edit[path], "deny")
        for command in ("reboot*", "systemctl stop*", "exportfs*", "rm -rf /nfs*"):
            self.assertEqual(bash[command], "deny")

    @unittest.skipUnless(os.name == "posix", "shell scripts require POSIX")
    def test_alpha_is_refused_and_clients_get_separate_databases(self):
        env = os.environ.copy()
        env["PI_CLUSTER_HOSTNAME"] = "pi-alpha"
        refused = subprocess.run(
            ["bash", str(ROOT / "scripts" / "opencode-pi.sh")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(refused.returncode, 1)
        self.assertIn("stays off", refused.stderr)

        script = r'''
set -euo pipefail
source scripts/opencode-guard.sh
test -z "$(opencode_install_block pi-gamma)"
test -n "$(opencode_install_block pi-alpha)"
test "$(opencode_memory_max pi-epsilon)" = "384M"
test "$(opencode_memory_max pi-beta)" = "512M"
base="$(mktemp -d)"
opencode_choose_data "$base"
first="$OPENCODE_DATA_DIR"
second="$(bash -c 'source scripts/opencode-guard.sh; opencode_choose_data "$1"; printf %s "$OPENCODE_DATA_DIR"' bash "$base")"
test "$first" != "$second"
printf '%s %s\n' "$first" "$second"
'''
        chosen = subprocess.run(
            ["bash", "-c", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        first, second = chosen.stdout.strip().split()
        self.assertNotEqual(first, second)
        self.assertTrue(first.endswith("/main") or "/run-" in first)
        self.assertIn("/run-", second)

    @unittest.skipUnless(os.name == "posix", "shell scripts require POSIX")
    def test_install_node_skips_alpha(self):
        node = (ROOT / "scripts" / "install-node.sh").read_text(encoding="utf-8")
        alpha, clients = node.split("pi-beta|pi-gamma|pi-delta)", 1)
        self.assertNotIn("install-opencode.sh", alpha)
        self.assertEqual(clients.count("install-opencode.sh"), 3)
        for script in ("scripts/opencode-pi.sh", "scripts/opencode-guard.sh", "scripts/install-opencode.sh"):
            subprocess.check_call(["bash", "-n", str(ROOT / script)])


if __name__ == "__main__":
    unittest.main()
