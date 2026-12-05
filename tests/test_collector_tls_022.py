import os
import ssl
from pathlib import PurePosixPath
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from chiron.collectors.network import PublicHTTPS


class CollectorTLS(TestCase):
    def test_missing_mac_roots_use_os_bundle_and_respect_explicit_or_lazy_trust(self):
        scenarios = [
            ("darwin", {}, None, 0, True, True),
            ("darwin", {"SSL_CERT_FILE": "/operator/ca.pem"}, None, 0, True, False),
            ("darwin", {"SSL_CERT_DIR": "/operator/certs"}, None, 0, True, False),
            ("darwin", {}, "/lazy/certs", 0, True, False),
            ("darwin", {}, None, 100, True, False),
            ("darwin", {}, None, 0, False, False),
            ("linux", {}, None, 0, True, False),
        ]
        for system, env, capath, roots, exists, should_load in scenarios:
            with self.subTest(
                system=system, override=bool(env), capath=capath, roots=roots, exists=exists
            ):
                context = Mock(wraps=ssl.create_default_context())
                context.cert_store_stats.return_value = {"x509_ca": roots}
                context.load_verify_locations = Mock()
                with (
                    patch("chiron.platform_runtime.sys.platform", system),
                    patch.dict(os.environ, env, clear=True),
                    patch(
                        "chiron.platform_runtime.ssl.create_default_context", return_value=context
                    ),
                    patch(
                        "chiron.platform_runtime.ssl.get_default_verify_paths",
                        return_value=SimpleNamespace(cafile=None, capath=capath),
                    ),
                    patch("chiron.platform_runtime.Path", PurePosixPath),
                    patch.object(PurePosixPath, "is_file", return_value=exists, create=True),
                ):
                    collector = PublicHTTPS(frozenset({"school.example"}))
                    self.assertIs(collector._context, context)
                if should_load:
                    context.load_verify_locations.assert_called_once_with(
                        cafile="/etc/ssl/cert.pem"
                    )
                else:
                    context.load_verify_locations.assert_not_called()
