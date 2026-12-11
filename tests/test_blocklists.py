import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PIHOLE_URLS = [
    "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/pro.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/tif.txt",
    "https://small.oisd.nl/domainswild",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_3.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_30.txt",
]

ADGUARD_URLS = [
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_1.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_48.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_44.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_5.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_3.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_30.txt",
]

FORBIDDEN = (
    "big.oisd.nl",
    "filter_27",
    "filter_47",
    "filter_49",
    "filter_51",
    "fakenews",
    "gambling",
    "/porn",
)


class BlocklistTest(unittest.TestCase):
    def test_pihole_lists_are_the_curated_set(self):
        text = (ROOT / "pihole" / "adlists.list").read_text(encoding="utf-8")
        urls = [line.strip() for line in text.splitlines() if line.startswith("https://")]
        self.assertEqual(urls, PIHOLE_URLS)
        self._rejects_aggressive_lists("\n".join(urls))

    def test_adguard_config_stays_off_dhcp_and_off_port_80(self):
        text = (ROOT / "adguard" / "AdGuardHome.yaml").read_text(encoding="utf-8")
        self.assertIn("address: 0.0.0.0:3000", text)
        self.assertIn("port: 53", text)
        self.assertIn("enabled: false", text)
        self.assertIn("__BCRYPT__", text)
        self.assertNotIn("PiNas", text)
        for url in ADGUARD_URLS:
            self.assertIn(url, text)
        urls = [line.strip() for line in text.splitlines() if "https://" in line]
        self._rejects_aggressive_lists("\n".join(urls))

    @unittest.skipUnless(os.name == "posix", "shell scripts require POSIX")
    def test_installers_keep_the_two_resolvers_apart(self):
        pihole = (ROOT / "scripts" / "install-pihole.sh").read_text(encoding="utf-8")
        adguard = (ROOT / "scripts" / "install-adguard.sh").read_text(encoding="utf-8")
        node = (ROOT / "scripts" / "install-node.sh").read_text(encoding="utf-8")
        clone = (ROOT / "scripts" / "add-netboot-client.sh").read_text(encoding="utf-8")
        self.assertIn('"$NAME" != "pi-epsilon"', pihole)
        self.assertIn("dhcp.active false", pihole)
        self.assertIn('"$NAME" != "pi-zeta"', adguard)
        self.assertIn("install-pihole.sh", node)
        self.assertIn("install-adguard.sh", node)
        self.assertIn("install-samba.sh", node)
        self.assertIn("PI_CLUSTER_CLONE_ANYWAY", clone)
        for script in (
            "scripts/install-node.sh",
            "scripts/install-pihole.sh",
            "scripts/install-adguard.sh",
            "scripts/install-samba.sh",
            "scripts/cluster-password.sh",
            "scripts/orbit-install.sh",
            "scripts/add-netboot-client.sh",
            "scripts/repair-alpha-login.sh",
        ):
            subprocess.check_call(["bash", "-n", str(ROOT / script)])

    @unittest.skipUnless(os.name == "posix", "shell scripts require POSIX")
    def test_web_password_comes_only_from_a_private_secret(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"Login: \*\*jason\*\* / \*\*(.+?)\*\*", readme))
        with tempfile.TemporaryDirectory() as directory:
            secret = Path(directory) / "cluster.password"
            secret.write_text("local-test-secret\n", encoding="utf-8")
            secret.chmod(0o600)
            out = subprocess.check_output(
                ["bash", "-c", "source scripts/cluster-password.sh && cluster_web_password \"$1\"", "bash", str(secret)],
                cwd=ROOT,
                text=True,
            )
            self.assertEqual(out.strip(), "local-test-secret")
            secret.chmod(0o644)
            refused = subprocess.run(
                ["bash", "-c", "source scripts/cluster-password.sh && cluster_web_password \"$1\"", "bash", str(secret)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(refused.returncode, 0)
            self.assertNotIn("local-test-secret", refused.stdout)
        env = dict(os.environ, PI_WEB_PASSWORD="environment-test-secret")
        out = subprocess.check_output(
            ["bash", "-c", "source scripts/cluster-password.sh && cluster_web_password /does/not/exist"],
            cwd=ROOT,
            text=True,
            env=env,
        )
        self.assertEqual(out.strip(), "environment-test-secret")
        repair = (ROOT / "scripts" / "repair-alpha-login.sh").read_text(encoding="utf-8")
        self.assertIn("PI_ALPHA_SSD", repair)
        self.assertIn("100_000_000_000", repair)
        self.assertIn("len(hashed) > 80", repair)
        self.assertNotIn('MODEL = "HTS545025B9SA00"', repair)

    def _rejects_aggressive_lists(self, text):
        lowered = text.lower()
        for token in FORBIDDEN:
            self.assertNotIn(token, lowered)
