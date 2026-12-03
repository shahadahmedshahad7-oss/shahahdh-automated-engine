import base64
import json
import os
import tempfile
import threading
import unittest
from email.message import Message
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.request import Request, urlopen

import sage


class FakePdfPage:
    def __init__(self, text: str) -> None:
        self.text = text

    def extract_text(self) -> str:
        return self.text


class FakePdfReader:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self.is_encrypted = False
        self.pages = [FakePdfPage("A notebook excerpt.")]


class FakeResponse:
    def __init__(self, body: bytes, content_type: str = "application/json") -> None:
        self.body = body
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body[:size]


class SageWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), sage.SageHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def test_homepage_and_hosted_capabilities(self) -> None:
        with urlopen(self.base_url + "/") as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertNotIn("google", response.headers["Content-Security-Policy"].lower())
            page = response.read().lower()
            self.assertIn(b"s.a.g.e. ai", page)
            self.assertNotIn(b"shahadh's", page)
            self.assertNotIn(b"created solely by shahadh", page)
            self.assertIn(b"smart assistant for guidance &amp; exploration", page)
            self.assertIn(b'name="google-site-verification"', page)
            self.assertNotIn(b"<title>google", page)
            self.assertNotIn(b"wikipedia", page)
        with urlopen(self.base_url + "/api/status") as response:
            status = json.loads(response.read())
        self.assertTrue(status["hosted"])
        self.assertTrue(status["capabilities"]["imageSearch"])
        self.assertFalse(status["capabilities"]["desktop"])
        self.assertFalse(status["capabilities"]["chat"])

    def test_provider_status_never_exposes_api_keys(self) -> None:
        with patch.dict(sage.os.environ, {"OPENAI_API_KEY": "secret-value"}, clear=True):
            with urlopen(self.base_url + "/api/providers") as response:
                data = json.loads(response.read())
        openai = next(provider for provider in data["providers"] if provider["id"] == "openai")
        self.assertTrue(openai["configured"])
        self.assertEqual(openai["name"], "ChatGPT")
        self.assertNotIn("secret-value", json.dumps(data))

    def test_google_config_endpoint_is_removed(self) -> None:
        with self.assertRaises(Exception) as context:
            urlopen(self.base_url + "/api/google-config")
        self.assertEqual(context.exception.code, 404)

    def test_indexing_routes_use_configured_public_origin(self) -> None:
        with patch.dict(sage.os.environ, {"SAGE_SITE_URL": "https://sage.example/"}):
            with urlopen(self.base_url + "/") as response:
                page = response.read().decode("utf-8")
            with urlopen(self.base_url + "/robots.txt") as response:
                robots = response.read().decode("utf-8")
            with urlopen(self.base_url + "/sitemap.xml") as response:
                sitemap = response.read().decode("utf-8")
        self.assertIn('<link rel="canonical" href="https://sage.example/">', page)
        self.assertIn('"@type": "WebSite"', page)
        self.assertIn('"name": "S.A.G.E. AI"', page)
        self.assertIn("Disallow: /api/", robots)
        self.assertIn("Sitemap: https://sage.example/sitemap.xml", robots)
        self.assertIn("<loc>https://sage.example/</loc>", sitemap)

    def test_sitemap_requires_site_url_configuration(self) -> None:
        with patch.dict(sage.os.environ, {"SAGE_SITE_URL": ""}):
            with self.assertRaises(Exception) as context:
                urlopen(self.base_url + "/sitemap.xml")
        self.assertEqual(context.exception.code, 503)

    def test_chat_requires_server_configuration(self) -> None:
        with patch.dict(sage.os.environ, {}, clear=True):
            request = Request(
                self.base_url + "/api/chat",
                data=json.dumps({"provider": "openai", "prompt": "Hello"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(Exception) as context:
                urlopen(request)
        self.assertEqual(context.exception.code, 503)

    def test_local_device_controls_are_disabled(self) -> None:
        request = Request(
            self.base_url + "/api/action",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(Exception) as context:
            urlopen(request)
        self.assertEqual(context.exception.code, 403)

    def test_image_api_key_is_server_side_and_not_sent_in_body(self) -> None:
        with patch.dict(sage.os.environ, {"POLLINATIONS_API_KEY": "server-key"}):
            with patch("sage.urlopen", return_value=FakeResponse(b"fake-png", "image/png")) as mocked:
                result = sage.generate_image("server-key", "a small blue bird")
        sent_request = mocked.call_args.args[0]
        self.assertEqual(sent_request.get_header("Authorization"), "Bearer server-key")
        self.assertNotIn("server-key", sent_request.full_url)
        self.assertEqual(base64.b64decode(result["image"]), b"fake-png")
        self.assertEqual(result["mimeType"], "image/png")

    def test_image_rejects_unsupported_provider_content_type(self) -> None:
        with patch("sage.urlopen", return_value=FakeResponse(b"not-image", "text/plain")):
            with self.assertRaises(sage.RequestError) as context:
                sage.generate_image("server-key", "a test image")
        self.assertEqual(context.exception.status, 502)

    def test_search_uses_bing_web_rss(self) -> None:
        rss = b"""<rss><channel><item><title>Example story</title>
        <link>https://example.com/story</link>
        <description>News excerpt</description><source>Example News</source>
        <pubDate>Tue, 01 Jul 2025 12:00:00 GMT</pubDate></item></channel></rss>"""
        with patch("sage.urlopen", return_value=FakeResponse(rss, "application/rss+xml")) as mocked:
            result = sage.search_web("how do solar panels work")
        request = mocked.call_args.args[0]
        self.assertIn("bing.com/search", request.full_url)
        self.assertNotIn("/news/", request.full_url)
        self.assertIn("Example story", result["answer"])
        self.assertEqual(result["results"][0]["source"], "Example News")
        self.assertEqual(result["results"][0]["url"], "https://example.com/story")
        self.assertEqual(result["results"][0]["kind"], "web")
        self.assertNotIn("Wikipedia", json.dumps(result))

    def test_openai_request_uses_server_key_and_parses_reply(self) -> None:
        source = {
            "title": "Example report",
            "source": "Example News",
            "snippet": "An excerpt.",
            "url": "https://example.com/report",
            "published": "",
        }
        upstream = json.dumps(
            {
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": "The report summary [1]."}],
                    }
                ]
            }
        ).encode("utf-8")
        with patch.dict(sage.os.environ, {"POLLINATIONS_API_KEY": "server-key"}):
            with patch.dict(sage.os.environ, {"OPENAI_API_KEY": "server-key"}):
                with patch("sage.urlopen", return_value=FakeResponse(upstream)) as mocked:
                    result = sage.generate_chat_reply("openai", "Write a report", [], [source])
        request = mocked.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(request.get_header("Authorization"), "Bearer server-key")
        self.assertNotIn("server-key", request.data.decode("utf-8"))
        self.assertIn("Example report", body["instructions"])
        self.assertEqual(result["reply"], "The report summary [1].")
        self.assertEqual(result["sources"][0]["title"], source["title"])
        self.assertEqual(request.full_url, sage.PROVIDERS["openai"]["endpoint"])

    def test_anthropic_request_parses_text_content(self) -> None:
        upstream = json.dumps({"content": [{"type": "text", "text": "Claude reply"}]}).encode("utf-8")
        with patch.dict(sage.os.environ, {"ANTHROPIC_API_KEY": "anthropic-secret"}):
            with patch("sage.urlopen", return_value=FakeResponse(upstream)) as mocked:
                result = sage.generate_chat_reply("anthropic", "Hello", [], [])
        request = mocked.call_args.args[0]
        self.assertEqual(request.get_header("X-api-key"), "anthropic-secret")
        self.assertEqual(json.loads(request.data)["model"], sage.PROVIDERS["anthropic"]["default_model"])
        self.assertEqual(result["reply"], "Claude reply")

    def test_gemini_request_parses_candidate_parts(self) -> None:
        upstream = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "Gemini reply"}]}}]}
        ).encode("utf-8")
        with patch.dict(sage.os.environ, {"GEMINI_API_KEY": "gemini-secret"}):
            with patch("sage.urlopen", return_value=FakeResponse(upstream)) as mocked:
                result = sage.generate_chat_reply("gemini", "Hello", [], [])
        request = mocked.call_args.args[0]
        self.assertEqual(request.get_header("X-goog-api-key"), "gemini-secret")
        self.assertIn(":generateContent", request.full_url)
        self.assertEqual(result["reply"], "Gemini reply")

    def test_chat_report_returns_retrieved_sources(self) -> None:
        source = {
            "title": "Current story",
            "source": "Example News",
            "snippet": "A verified excerpt.",
            "url": "https://example.com/story",
            "published": "",
        }
        with patch.dict(sage.os.environ, {"OPENAI_API_KEY": "server-key"}):
            with patch("sage.search_web", return_value={"results": [source], "errors": []}):
                with patch(
                    "sage.generate_chat_reply",
                    return_value={"reply": "Summary [1].", "sources": [source]},
                ) as generate:
                    request = Request(
                        self.base_url + "/api/chat",
                        data=json.dumps(
                            {"provider": "openai", "prompt": "make a report", "research": True}
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urlopen(request) as response:
                        result = json.loads(response.read())
        self.assertEqual(result["sources"], [source])
        self.assertEqual(generate.call_args.args[3], [source])

    def test_chat_report_fails_when_no_sources_are_available(self) -> None:
        with patch("sage.search_web", return_value={"results": [], "errors": []}):
            request = Request(
                self.base_url + "/api/chat",
                data=json.dumps(
                    {"provider": "openai", "prompt": "make a report", "research": True}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(Exception) as context:
                urlopen(request)
        self.assertEqual(context.exception.code, 502)

    def test_pdf_extraction_returns_text_without_storing_upload(self) -> None:
        with patch("sage.PdfReader", FakePdfReader):
            result = sage.extract_pdf_text(b"%PDF-1.4 placeholder")
        self.assertEqual(result, {"text": "A notebook excerpt.", "truncated": False, "pages": 1})

    def test_image_search_endpoint_rejects_empty_query(self) -> None:
        request = Request(
            self.base_url + "/api/images",
            data=json.dumps({"query": "  "}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(Exception) as context:
            urlopen(request)
        self.assertEqual(context.exception.code, 400)

    def test_accounts_and_notebooks_are_persisted_per_user(self) -> None:
        with tempfile.TemporaryDirectory() as data_dir:
            with patch.dict(os.environ, {"SAGE_DATA_DIR": data_dir}, clear=False):
                register_request = Request(
                    self.base_url + "/api/auth/register",
                    data=json.dumps(
                        {"email": "Person@example.com", "password": "a-long-test-password"}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(register_request) as response:
                    self.assertEqual(response.status, 201)
                    cookie = response.headers["Set-Cookie"].split(";", 1)[0]
                save_request = Request(
                    self.base_url + "/api/notebooks",
                    data=json.dumps(
                        {
                            "notebooks": [
                                {
                                    "id": "workspace-1",
                                    "title": "My notes",
                                    "notes": "Private notes",
                                    "documents": [{"name": "source.txt", "text": "Private source"}],
                                    "updatedAt": "2026-01-01T00:00:00Z",
                                }
                            ]
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Cookie": cookie},
                    method="POST",
                )
                with urlopen(save_request) as response:
                    self.assertEqual(json.loads(response.read()), {"saved": True})
                read_request = Request(self.base_url + "/api/notebooks", headers={"Cookie": cookie})
                with urlopen(read_request) as response:
                    notebooks = json.loads(response.read())["notebooks"]
                self.assertEqual(notebooks[0]["notes"], "Private notes")
                self.assertEqual(notebooks[0]["documents"][0]["text"], "Private source")
                second_user_request = Request(
                    self.base_url + "/api/auth/register",
                    data=json.dumps(
                        {"email": "other@example.com", "password": "another-long-password"}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(second_user_request) as response:
                    second_cookie = response.headers["Set-Cookie"].split(";", 1)[0]
                other_workspace = Request(
                    self.base_url + "/api/notebooks", headers={"Cookie": second_cookie}
                )
                with urlopen(other_workspace) as response:
                    self.assertEqual(json.loads(response.read())["notebooks"], [])
                unauthenticated = Request(self.base_url + "/api/notebooks")
                with self.assertRaises(Exception) as context:
                    urlopen(unauthenticated)
                self.assertEqual(context.exception.code, 401)

    def test_registration_rejects_short_password(self) -> None:
        with tempfile.TemporaryDirectory() as data_dir:
            with patch.dict(os.environ, {"SAGE_DATA_DIR": data_dir}, clear=False):
                request = Request(
                    self.base_url + "/api/auth/register",
                    data=json.dumps({"email": "person@example.com", "password": "short"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(Exception) as context:
                    urlopen(request)
        self.assertEqual(context.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
