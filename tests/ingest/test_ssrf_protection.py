"""SSRF protection tests for web and API ingestors (issue #867)."""

import ipaddress
import socket
from unittest.mock import MagicMock, patch

import pytest
import requests
import urllib3.connectionpool as pool

from semantica.ingest.api_ingestor import RESTIngestor
from semantica.ingest.ssrf import (
    _apply_connection_pin,
    _embedded_ipv4_addresses,
    _format_host_header,
    _ip_is_blocked,
    is_ip_blocked,
    parse_bool,
    request_with_ssrf_guard,
    validate_url_for_request,
)
from semantica.ingest.web_ingestor import RobotsChecker, SitemapCrawler, WebIngestor
from semantica.utils.exceptions import ValidationError


class TestIpIsBlocked:
    """The shared classifier covers IPv6 forms that embed a blocked IPv4."""

    @pytest.mark.parametrize(
        "addr",
        [
            # Bare IPv4 controls.
            "100.64.0.1",
            "100.127.255.254",
            "10.0.0.1",
            "127.0.0.1",
            "169.254.169.254",
            # IPv4-mapped (::ffff:a.b.c.d).
            "::ffff:100.64.0.1",
            "::ffff:100.100.100.200",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "::ffff:10.0.0.1",
            # IPv4-compatible (::a.b.c.d).
            "::100.64.0.1",
            "::169.254.169.254",
            "::10.0.0.1",
            # 6to4 (2002:AABB:CCDD::/48), private and public embedded.
            "2002:a9fe:a9fe::1",  # 169.254.169.254
            "2002:6440:1::",  # 100.64.0.1
            "2002:7f00:1::",  # 127.0.0.1
            "2002:5db8:d822::1",  # 93.184.216.34 (whole prefix is blocked)
            # Teredo (2001:0:server:flags:port:~client).
            "2001:0:a9fe:a9fe::ffff:ffff",  # server 169.254.169.254
            "2001:0:5db8:d822::9bbf:fffe",  # client 100.64.0.1 (inverted)
            "2001:0:5db8:d822::ffff:ffff",  # public server, client 0.0.0.0
            # NAT64 well-known and local-use prefixes.
            "64:ff9b::a9fe:a9fe",  # 169.254.169.254
            "64:ff9b::6440:1",  # 100.64.0.1
            "64:ff9b::5db8:d822",  # 93.184.216.34 (whole prefix is blocked)
            "64:ff9b:1::a00:1",
            # Native IPv6 controls.
            "::1",
            "fe80::1",
            "fd00::1",
        ],
    )
    def test_blocked(self, addr):
        assert is_ip_blocked(addr) is True
        assert _ip_is_blocked(ipaddress.ip_address(addr)) is True

    @pytest.mark.parametrize(
        "addr",
        [
            "93.184.216.34",
            "8.8.8.8",
            "1.1.1.1",
            "100.63.255.255",  # just below CGNAT
            "100.128.0.0",  # just above CGNAT
            "2606:4700:4700::1111",
            "2001:4860:4860::8888",
            "2a00:1450:4001:80b::200e",
        ],
    )
    def test_public_allowed(self, addr):
        assert is_ip_blocked(addr) is False

    @pytest.mark.parametrize(
        "addr, expected",
        [
            ("::ffff:100.64.0.1", ["100.64.0.1"]),
            ("::100.64.0.1", ["100.64.0.1"]),
            ("2002:6440:1::", ["100.64.0.1"]),
            # Teredo: both the server and the (de-obfuscated) client half.
            ("2001:0:5db8:d822::9bbf:fffe", ["93.184.216.34", "100.64.0.1"]),
            ("64:ff9b::6440:1", ["100.64.0.1"]),
            ("64:ff9b:1::6440:1", ["100.64.0.1"]),
            ("2606:4700:4700::1111", []),
        ],
    )
    def test_embedded_ipv4_extraction(self, addr, expected):
        """Extraction is checked directly: the transition prefixes are also
        in BLOCKED_NETWORKS, which would mask a broken extractor."""
        got = _embedded_ipv4_addresses(ipaddress.ip_address(addr))
        assert [str(a) for a in got] == expected

    @pytest.mark.parametrize(
        "url",
        [
            "http://[::ffff:100.64.0.1]/",
            "http://[2002:a9fe:a9fe::1]/latest/meta-data/",
            "http://[64:ff9b::a9fe:a9fe]/",
        ],
    )
    def test_validate_url_rejects_embedded_literals(self, url):
        with pytest.raises(ValidationError, match="blocked"):
            validate_url_for_request(url)


class TestFormatHostHeader:
    """The shared authority formatter brackets IPv6 and elides default ports."""

    def test_ipv6_literal_without_explicit_port(self):
        assert _format_host_header("2001:db8::1", None, "https") == "[2001:db8::1]"
        assert _format_host_header("2001:db8::1", 443, "https") == "[2001:db8::1]"

    def test_ipv6_literal_with_explicit_non_default_port(self):
        assert _format_host_header("2001:db8::1", 8443, "https") == "[2001:db8::1]:8443"
        assert _format_host_header("2001:db8::1", 8080, "http") == "[2001:db8::1]:8080"

    def test_ipv4_literal_is_unchanged(self):
        assert _format_host_header("93.184.216.34", None, "https") == "93.184.216.34"
        assert _format_host_header("93.184.216.34", 443, "https") == "93.184.216.34"
        assert (
            _format_host_header("93.184.216.34", 8443, "https") == "93.184.216.34:8443"
        )

    def test_unknown_scheme_falls_back_to_port_80(self):
        assert _format_host_header("example.com", 80, "ftp") == "example.com"
        assert _format_host_header("example.com", 8080, "ftp") == "example.com:8080"


class TestApplyConnectionPinHostHeader:
    """The shared guarded path emits a valid authority for IPv6 targets."""

    @pytest.mark.parametrize(
        ("url", "expected_host"),
        [
            ("https://[2001:db8::1]/x", "[2001:db8::1]"),
            ("https://[2001:db8::1]:8443/x", "[2001:db8::1]:8443"),
        ],
    )
    def test_ipv6_authority_is_bracketed(self, url, expected_host):
        session = requests.Session()

        _apply_connection_pin(
            session,
            url,
            ["2001:db8::1"],
            requests.adapters.HTTPAdapter(),
            requests.adapters.HTTPAdapter(),
            False,
            None,
        )

        assert session.headers["Host"] == expected_host


class TestParseBool:
    def test_bool_passthrough(self):
        assert parse_bool(True) is True
        assert parse_bool(False) is False

    def test_none_uses_default(self):
        assert parse_bool(None) is False
        assert parse_bool(None, default=True) is True

    def test_string_true_values(self):
        for value in ("true", "TRUE", "1", "yes", "on", " Yes "):
            assert parse_bool(value) is True

    def test_string_false_values(self):
        for value in ("false", "FALSE", "0", "no", "off", " No "):
            assert parse_bool(value) is False

    def test_int_zero_one(self):
        assert parse_bool(0) is False
        assert parse_bool(1) is True

    def test_rejects_unknown_string(self):
        with pytest.raises(ValidationError, match="Invalid boolean"):
            parse_bool("maybe")


class TestValidateUrlForRequest:
    def test_accepts_https(self):
        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            validate_url_for_request("https://example.com/path")

    def test_rejects_file_scheme(self):
        with pytest.raises(ValidationError, match="not permitted"):
            validate_url_for_request("file://localhost/etc/passwd")

    def test_rejects_gopher_scheme(self):
        with pytest.raises(ValidationError, match="not permitted"):
            validate_url_for_request("gopher://example.com/1")

    def test_rejects_literal_private_ips(self):
        for url in (
            "http://10.0.0.1/",
            "http://192.168.1.1/",
            "http://172.16.5.5/internal",
            "http://127.0.0.1:9999/internal",
            "http://169.254.169.254/latest/meta-data/",
        ):
            with pytest.raises(ValidationError, match="blocked"):
                validate_url_for_request(url)

    def test_rejects_localhost_hostname(self):
        with pytest.raises(ValidationError, match="not allowed"):
            validate_url_for_request("http://localhost/admin")

    def test_rejects_hostname_resolving_to_private_ip(self):
        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("10.0.0.5", 0))],
        ):
            with pytest.raises(ValidationError, match="blocked"):
                validate_url_for_request("http://internal.corp/secret")

    def test_allow_private_ips_opt_in(self):
        validate_url_for_request(
            "http://127.0.0.1:8080/health", allow_private_ips=True
        )
        # Scheme allowlist still applies when private IPs are permitted
        with pytest.raises(ValidationError, match="not permitted"):
            validate_url_for_request(
                "file://localhost/x", allow_private_ips=True
            )

    def test_dns_failure_raises(self):
        import socket

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            side_effect=socket.gaierror("name or service not known"),
        ):
            with pytest.raises(ValidationError, match="could not be resolved safely"):
                validate_url_for_request("http://does-not-resolve.invalid/path")

    def test_dns_timeout_raises(self):
        import concurrent.futures

        with patch(
            "semantica.ingest.ssrf.concurrent.futures.Future.result",
            side_effect=concurrent.futures.TimeoutError(),
        ):
            with pytest.raises(ValidationError, match="could not be resolved safely"):
                validate_url_for_request("http://slow-dns.example/path")

    def test_hung_getaddrinfo_returns_within_timeout_bound(self):
        """Timeout must not wait on executor shutdown for a blocking resolver."""
        import time

        import semantica.ingest.ssrf as ssrf

        hang_seconds = 1.5
        bound = 0.1

        def hanging_getaddrinfo(*_args, **_kwargs):
            time.sleep(hang_seconds)
            return [(None, None, None, None, ("93.184.216.34", 0))]

        with patch.object(ssrf, "_DNS_RESOLVE_TIMEOUT_SECONDS", bound), patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            side_effect=hanging_getaddrinfo,
        ):
            start = time.monotonic()
            with pytest.raises(ValidationError, match="could not be resolved safely"):
                ssrf._hostname_resolves_to_blocked("hanging.example")
            elapsed = time.monotonic() - start

        # Must fail closed near the configured bound, not after hang_seconds
        # (which is what ``with ThreadPoolExecutor`` shutdown waiting causes).
        assert elapsed < hang_seconds / 2
        assert elapsed < bound + 0.75


class TestRequestWithSsrfGuardRedirects:
    def test_blocks_redirect_to_loopback(self):
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "http://127.0.0.1/secret"}
        redirect.close = MagicMock()

        session = MagicMock()
        session.request.return_value = redirect

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            with pytest.raises(ValidationError, match="blocked"):
                request_with_ssrf_guard(
                    "GET",
                    "https://example.com/start",
                    session=session,
                )

        session.request.assert_called_once()
        assert session.request.call_args.kwargs.get("allow_redirects") is False

    def test_blocks_redirect_to_metadata_ip(self):
        redirect = MagicMock()
        redirect.status_code = 301
        redirect.headers = {"Location": "http://169.254.169.254/latest/meta-data/"}
        redirect.close = MagicMock()

        session = MagicMock()
        session.request.return_value = redirect

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            with pytest.raises(ValidationError, match="blocked"):
                request_with_ssrf_guard(
                    "GET",
                    "https://example.com/start",
                    session=session,
                )

    def test_strips_authorization_on_cross_host_redirect(self):
        """Sensitive headers must not leak to a different redirect host."""
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://other-host.example/final"}
        redirect.close = MagicMock()

        final = MagicMock()
        final.status_code = 200
        final.headers = {}

        session = MagicMock()
        session.request.side_effect = [redirect, final]

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            request_with_ssrf_guard(
                "GET",
                "https://example.com/start",
                session=session,
                headers={"Authorization": "Bearer secret-token"},
            )

        assert session.request.call_count == 2
        second_call_headers = session.request.call_args_list[1].kwargs.get("headers", {})
        assert "Authorization" not in second_call_headers
        # The first hop still had the credential
        first_call_headers = session.request.call_args_list[0].kwargs.get("headers", {})
        assert first_call_headers.get("Authorization") == "Bearer secret-token"

    def test_keeps_authorization_on_same_host_redirect(self):
        """Same-host redirects keep the credential (requests semantics)."""
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://example.com/final"}
        redirect.close = MagicMock()

        final = MagicMock()
        final.status_code = 200
        final.headers = {}

        session = MagicMock()
        session.request.side_effect = [redirect, final]

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            request_with_ssrf_guard(
                "GET",
                "https://example.com/start",
                session=session,
                headers={"Authorization": "Bearer secret-token"},
            )

        assert session.request.call_count == 2
        second_call_headers = session.request.call_args_list[1].kwargs.get("headers", {})
        assert second_call_headers.get("Authorization") == "Bearer secret-token"

    def test_strips_authorization_on_scheme_downgrade(self):
        """Credentials must not follow an https -> http downgrade on the same host."""
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "http://example.com/final"}
        redirect.close = MagicMock()

        final = MagicMock()
        final.status_code = 200
        final.headers = {}

        session = MagicMock()
        session.request.side_effect = [redirect, final]

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            request_with_ssrf_guard(
                "GET",
                "https://example.com/start",
                session=session,
                headers={"Authorization": "Bearer secret-token"},
            )

        assert session.request.call_count == 2
        second_call_headers = session.request.call_args_list[1].kwargs.get("headers", {})
        assert "Authorization" not in second_call_headers
        # The first hop still had the credential
        first_call_headers = session.request.call_args_list[0].kwargs.get("headers", {})
        assert first_call_headers.get("Authorization") == "Bearer secret-token"

    def test_keeps_authorization_on_scheme_upgrade(self):
        """Credentials survive an http -> https upgrade on default ports (requests semantics)."""
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://example.com/final"}
        redirect.close = MagicMock()

        final = MagicMock()
        final.status_code = 200
        final.headers = {}

        session = MagicMock()
        session.request.side_effect = [redirect, final]

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            request_with_ssrf_guard(
                "GET",
                "http://example.com/start",
                session=session,
                headers={"Authorization": "Bearer secret-token"},
            )

        assert session.request.call_count == 2
        second_call_headers = session.request.call_args_list[1].kwargs.get("headers", {})
        assert second_call_headers.get("Authorization") == "Bearer secret-token"

    def test_follows_safe_redirect(self):
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://example.com/final"}
        redirect.close = MagicMock()

        final = MagicMock()
        final.status_code = 200
        final.headers = {}

        session = MagicMock()
        session.request.side_effect = [redirect, final]

        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            response = request_with_ssrf_guard(
                "GET",
                "https://example.com/start",
                session=session,
            )

        assert response is final
        assert session.request.call_count == 2
        assert all(
            call.kwargs.get("allow_redirects") is False
            for call in session.request.call_args_list
        )


class TestWebIngestorSSRF:
    def test_private_ip_never_reaches_urllib3(self):
        ingestor = WebIngestor(respect_robots=False, delay=0)
        attempts = []

        def intercepting_urlopen(self, method, url, **kw):
            attempts.append((self.host, self.port, url))
            raise Exception("intercepted at urllib3.urlopen")

        urls = [
            "http://10.0.0.1/",
            "http://192.168.1.1/",
            "http://127.0.0.1:9999/internal",
            "http://169.254.169.254/latest/meta-data/",
        ]
        with patch.object(pool.HTTPConnectionPool, "urlopen", intercepting_urlopen):
            for url in urls:
                attempts.clear()
                with pytest.raises(ValidationError):
                    ingestor.ingest_url(url)
                assert attempts == [], f"SSRF target reached urllib3: {url}"

    def test_file_scheme_rejected_by_semantica(self):
        ingestor = WebIngestor(respect_robots=False, delay=0)
        with pytest.raises(ValidationError, match="not permitted"):
            ingestor.ingest_url("file://localhost/etc/passwd")

    def test_allow_private_ips_permits_loopback_fetch(self):
        ingestor = WebIngestor(
            respect_robots=False, delay=0, allow_private_ips=True
        )
        with patch.object(ingestor.session, "request") as mock_request, patch.object(
            ingestor, "extract_content"
        ) as mock_extract:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.text = "ok"
            mock_resp.raise_for_status = MagicMock()
            mock_request.return_value = mock_resp
            mock_extract.return_value = MagicMock(status_code=None)

            ingestor.ingest_url("http://127.0.0.1:9/probe")

            mock_request.assert_called_once()
            assert mock_request.call_args.kwargs.get("allow_redirects") is False
            mock_extract.assert_called_once()

    def test_allow_private_ips_string_false_keeps_ssrf_on(self):
        ingestor = WebIngestor(
            respect_robots=False, delay=0, allow_private_ips="false"
        )
        assert ingestor.allow_private_ips is False
        with pytest.raises(ValidationError, match="blocked"):
            ingestor.ingest_url("http://127.0.0.1:9/probe")

    def test_allow_private_ips_string_true_opts_in(self):
        ingestor = WebIngestor(
            respect_robots=False, delay=0, allow_private_ips="true"
        )
        assert ingestor.allow_private_ips is True
        with patch.object(ingestor.session, "request") as mock_request, patch.object(
            ingestor, "extract_content"
        ) as mock_extract:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.text = "ok"
            mock_resp.raise_for_status = MagicMock()
            mock_request.return_value = mock_resp
            mock_extract.return_value = MagicMock(status_code=None)

            ingestor.ingest_url("http://127.0.0.1:9/probe")
            mock_request.assert_called_once()

    def test_redirect_to_private_ip_blocked(self):
        ingestor = WebIngestor(respect_robots=False, delay=0)
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "http://127.0.0.1/admin"}
        redirect.close = MagicMock()

        with patch.object(ingestor.session, "request", return_value=redirect), patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            with pytest.raises(ValidationError, match="blocked"):
                ingestor.ingest_url("https://example.com/public")


class TestSitemapCrawlerSSRF:
    def test_private_sitemap_url_rejected(self):
        crawler = SitemapCrawler()
        with pytest.raises(ValidationError):
            crawler.parse_sitemap("http://10.0.0.1/sitemap.xml")

    def test_allow_private_ips_string_false_keeps_ssrf_on(self):
        crawler = SitemapCrawler(allow_private_ips="false")
        assert crawler.allow_private_ips is False
        with pytest.raises(ValidationError):
            crawler.parse_sitemap("http://10.0.0.1/sitemap.xml")

    def test_allow_private_ips_string_true_opts_in(self):
        crawler = SitemapCrawler(allow_private_ips="true")
        assert crawler.allow_private_ips is True

    def test_redirect_to_private_ip_blocked(self):
        crawler = SitemapCrawler()
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "http://169.254.169.254/latest/meta-data/"}
        redirect.close = MagicMock()

        with patch(
            "requests.Session.request", return_value=redirect
        ), patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("93.184.216.34", 0))],
        ):
            with pytest.raises(ValidationError, match="blocked"):
                crawler.parse_sitemap("https://example.com/sitemap.xml")


class TestRESTIngestorSSRF:
    def test_private_endpoint_never_reaches_session(self):
        with patch("requests.Session") as MockSession:
            mock_session = MockSession.return_value
            ingestor = RESTIngestor()
            with pytest.raises(ValidationError):
                ingestor.ingest_endpoint("http://169.254.169.254/latest/meta-data/")
            mock_session.request.assert_not_called()

    def test_file_scheme_rejected(self):
        ingestor = RESTIngestor()
        with pytest.raises(ValidationError, match="not permitted"):
            ingestor.ingest_endpoint("file://localhost/secret")

    def test_allow_private_ips_opt_in(self):
        with patch("requests.Session") as MockSession:
            mock_session = MockSession.return_value
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"ok": True}
            mock_response.headers = {"Content-Type": "application/json"}
            mock_session.request.return_value = mock_response

            ingestor = RESTIngestor(allow_private_ips=True)
            data = ingestor.ingest_endpoint("http://127.0.0.1:8080/health")
            assert data.data == {"ok": True}
            mock_session.request.assert_called_once()
            assert mock_session.request.call_args.kwargs.get("allow_redirects") is False

    def test_allow_private_ips_string_false_keeps_ssrf_on(self):
        with patch("requests.Session") as MockSession:
            mock_session = MockSession.return_value
            ingestor = RESTIngestor(allow_private_ips="false")
            assert ingestor.allow_private_ips is False
            with pytest.raises(ValidationError, match="blocked"):
                ingestor.ingest_endpoint("http://127.0.0.1:8080/health")
            mock_session.request.assert_not_called()

    def test_allow_private_ips_string_true_opts_in(self):
        with patch("requests.Session") as MockSession:
            mock_session = MockSession.return_value
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"ok": True}
            mock_response.headers = {"Content-Type": "application/json"}
            mock_session.request.return_value = mock_response

            ingestor = RESTIngestor(allow_private_ips="true")
            assert ingestor.allow_private_ips is True
            data = ingestor.ingest_endpoint("http://127.0.0.1:8080/health")
            assert data.data == {"ok": True}
            mock_session.request.assert_called_once()

    def test_redirect_to_private_ip_blocked(self):
        with patch("requests.Session") as MockSession:
            mock_session = MockSession.return_value
            mock_session.headers = {}
            redirect = MagicMock()
            redirect.status_code = 302
            redirect.headers = {"Location": "http://127.0.0.1/secret"}
            redirect.close = MagicMock()
            mock_session.request.return_value = redirect

            ingestor = RESTIngestor()
            with patch(
                "semantica.ingest.ssrf.socket.getaddrinfo",
                return_value=[(None, None, None, None, ("93.184.216.34", 0))],
            ):
                with pytest.raises(ValidationError, match="blocked"):
                    ingestor.ingest_endpoint("https://example.com/api")
            mock_session.request.assert_called_once()


def _robots_response(status, body=b"", location=None):
    resp = MagicMock()
    resp.status_code = status
    resp.content = body
    resp.headers = {"Location": location} if location else {}
    resp.close = MagicMock()
    return resp


class TestRobotsCheckerSSRF:
    """robots.txt is fetched through the SSRF guard, never through urllib."""

    def _intercept(self):
        attempts = []

        def intercepting_urlopen(pool_self, method, url, **kw):
            attempts.append((pool_self.host, pool_self.port, url))
            raise Exception("intercepted at urllib3.urlopen")

        return attempts, patch.object(
            pool.HTTPConnectionPool, "urlopen", intercepting_urlopen
        )

    @pytest.mark.parametrize(
        "url",
        [
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/page",
            "http://100.64.0.1/page",
            "http://[::ffff:100.64.0.1]/page",
        ],
    )
    def test_robots_on_private_ip_never_reaches_network(self, url):
        attempts, urlopen_patch = self._intercept()
        with urlopen_patch, patch("urllib.request.urlopen") as stdlib_urlopen:
            assert RobotsChecker().can_fetch(url) is False
        assert attempts == []
        stdlib_urlopen.assert_not_called()

    def test_robots_host_resolving_to_private_ip_blocked(self):
        attempts, urlopen_patch = self._intercept()
        with urlopen_patch, patch(
            "urllib.request.urlopen"
        ) as stdlib_urlopen, patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))],
        ):
            assert RobotsChecker().can_fetch("http://internal.example/page") is False
        assert attempts == []
        stdlib_urlopen.assert_not_called()

    def test_robots_redirect_to_private_ip_blocked(self):
        session = MagicMock()
        session.request.return_value = _robots_response(
            302,
            location="http://169.254.169.254/latest/meta-data/iam/security-credentials/",
        )
        checker = RobotsChecker(session=session)

        with patch("urllib.request.urlopen") as stdlib_urlopen:
            assert checker.can_fetch("https://example.com/page") is False

        # Only the robots.txt hop went out; the redirect target was refused.
        session.request.assert_called_once()
        assert session.request.call_args.args[1] == "https://example.com/robots.txt"
        assert session.request.call_args.kwargs.get("allow_redirects") is False
        stdlib_urlopen.assert_not_called()

    def test_web_ingestor_robots_redirect_blocked_before_page_fetch(self):
        from semantica.utils.exceptions import ProcessingError

        ingestor = WebIngestor(delay=0)
        assert ingestor.robots_checker is not None
        redirect = _robots_response(302, location="http://127.0.0.1/admin")

        with patch.object(ingestor.session, "request", return_value=redirect) as req:
            with pytest.raises(ProcessingError, match="robots"):
                ingestor.ingest_url("https://example.com/page")

        req.assert_called_once()
        assert req.call_args.args[1] == "https://example.com/robots.txt"

    def test_robots_rules_are_honored(self):
        session = MagicMock()
        session.request.return_value = _robots_response(
            200, b"User-agent: *\nDisallow: /private\n"
        )
        checker = RobotsChecker(session=session)

        assert checker.can_fetch("https://example.com/private/x") is False
        assert checker.can_fetch("https://example.com/public") is True
        session.request.assert_called_once()  # cached per domain

    @pytest.mark.parametrize(
        "status, allowed",
        [(401, False), (403, False), (404, True), (410, True), (500, False), (503, False)],
    )
    def test_status_mapping_matches_stdlib(self, status, allowed):
        session = MagicMock()
        session.request.return_value = _robots_response(status)
        assert RobotsChecker(session=session).can_fetch("https://example.com/a") is allowed

    def test_network_error_disallows_without_unguarded_fallback(self):
        session = MagicMock()
        session.request.side_effect = requests.exceptions.ConnectionError("down")
        with patch(
            "semantica.ingest.web_ingestor.RobotFileParser.read"
        ) as stdlib_read, patch("urllib.request.urlopen") as stdlib_urlopen:
            assert RobotsChecker(session=session).can_fetch("https://example.com/a") is False
        stdlib_read.assert_not_called()
        stdlib_urlopen.assert_not_called()

    def test_ingestor_settings_propagate_to_robots_checker(self):
        default = WebIngestor(delay=0, timeout=7)
        assert default.robots_checker.allow_private_ips is False
        assert default.robots_checker.session is default.session
        assert default.robots_checker.timeout == 7

        trusted = WebIngestor(delay=0, allow_private_ips="true")
        assert trusted.robots_checker.allow_private_ips is True


class TestIngestDnsPinning:
    def test_rebinding_after_validation_connects_to_validated_ip(self):
        """A hostname that validates as public but later resolves to loopback
        must still be connected to the validated address only."""
        calls = {"n": 0}

        def rebinding_getaddrinfo(host, *args, **kwargs):
            calls["n"] += 1
            # Every lookup the guard itself performs sees the public answer;
            # any later (connect-time) lookup would see loopback.
            ip = "93.184.216.34" if calls["n"] <= 2 else "127.0.0.1"
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]

        connected = []

        def fake_create_connection(address, *args, **kwargs):
            connected.append(address)
            raise OSError("intercepted")

        session = requests.Session()
        session.trust_env = False  # no env proxies; pinning refuses proxies
        with patch(
            "semantica.ingest.ssrf.socket.getaddrinfo",
            side_effect=rebinding_getaddrinfo,
        ), patch(
            "urllib3.util.connection.create_connection",
            side_effect=fake_create_connection,
        ):
            with pytest.raises(requests.exceptions.ConnectionError):
                request_with_ssrf_guard(
                    "GET", "http://rebind.example/x", session=session, timeout=1
                )

        assert connected, "no connection attempt was made"
        assert all(addr[0] == "93.184.216.34" for addr in connected), connected
