from __future__ import annotations

import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.html_delivery import (  # noqa: E402
    build_html_delivery,
    validate_html_delivery,
)
from super_uk_content.cli import build_parser  # noqa: E402
from super_uk_content.utils import sha256_bytes  # noqa: E402


class HTMLDeliveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.visual = {
            "assets": [
                {
                    "id": "chart",
                    "path": "assets/chart.svg",
                    "sha256": "a" * 64,
                }
            ]
        }
        self.markdown = """# Безопасный <обзор>

Короткий абзац с [переходом](https://example.com/details#terms), **важным** и `кодовым` акцентом.

- Первый пункт
- Второй пункт

1. Один
2. Два

> Редакторская цитата.

| Критерий | Значение |
| --- | --- |
| Польза | Высокая |

## Иллюстрация

![График <данных>](assets/chart.svg)
"""

    def test_build_is_deterministic_complete_and_bound(self) -> None:
        first = build_html_delivery(
            self.markdown,
            self.visual,
            page_function="informational_article",
        )
        second = build_html_delivery(
            self.markdown,
            self.visual,
            page_function="informational_article",
        )
        self.assertEqual(first, second)
        rendered = first["html"]
        self.assertTrue(rendered.startswith("<!doctype html>"))
        self.assertIn("<h1>Безопасный &lt;обзор&gt;</h1>", rendered)
        self.assertIn("<ul>", rendered)
        self.assertIn("<ol>", rendered)
        self.assertIn("<blockquote>", rendered)
        self.assertIn("<table>", rendered)
        self.assertIn("<strong>важным</strong>", rendered)
        self.assertIn("<code>кодовым</code>", rendered)
        self.assertIn('href="https://example.com/details#terms"', rendered)
        self.assertIn('src="assets/chart.svg"', rendered)
        self.assertNotIn("<обзор>", rendered)
        self.assertEqual("pass", first["validation"]["status"])
        self.assertEqual(
            sha256_bytes(self.markdown.encode("utf-8")),
            first["manifest"]["content_sha256"],
        )

    def test_build_writes_utf8_html_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            html_path = Path(directory) / "delivery.html"
            manifest_path = Path(directory) / "delivery-manifest.json"
            result = build_html_delivery(
                self.markdown,
                self.visual,
                page_function="informational_article",
                html_output=html_path,
                manifest_output=manifest_path,
            )
            self.assertEqual(result["html"], html_path.read_text(encoding="utf-8"))
            self.assertIn("delivery_html_manifest", manifest_path.read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                build_html_delivery(
                    self.markdown,
                    self.visual,
                    page_function="informational_article",
                    html_output=html_path,
                    manifest_output=manifest_path,
                )

    def test_output_pair_and_page_function_are_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "outputs_must_be_paired"):
                build_html_delivery(
                    self.markdown,
                    self.visual,
                    page_function="informational_article",
                    html_output=Path(directory) / "delivery.html",
                )
        with self.assertRaisesRegex(ValueError, "page_function_invalid"):
            build_html_delivery(self.markdown, self.visual)
        with self.assertRaisesRegex(ValueError, "page_function_invalid"):
            build_html_delivery(
                self.markdown,
                self.visual,
                page_function="arbitrary-page",
            )

        built = build_html_delivery(
            self.markdown,
            self.visual,
            page_function="informational_article",
        )
        manifest = dict(built["manifest"])
        manifest["page_function"] = None
        unhashed = dict(manifest)
        unhashed.pop("manifest_sha256")
        from super_uk_content.utils import stable_hash

        manifest["manifest_sha256"] = stable_hash(unhashed)
        validation = validate_html_delivery(
            self.markdown,
            built["html"],
            manifest,
            self.visual,
        )
        self.assertIn("delivery_page_function_invalid", validation["blockers"])

    def test_rejects_external_traversal_and_unbound_images(self) -> None:
        for markdown in (
            "![x](https://example.com/x.png)",
            "![x](../x.png)",
            "![x](/x.png)",
            "![x](assets/%252e%252e/x.png)",
            "![x](assets/other.svg)",
            "[x](javascript:alert(1))",
        ):
            with self.subTest(markdown=markdown):
                with self.assertRaises(ValueError):
                    build_html_delivery(
                        markdown,
                        self.visual,
                        page_function="informational_article",
                    )

    def test_validation_detects_tamper_and_markdown_residue(self) -> None:
        built = build_html_delivery(
            self.markdown,
            self.visual,
            page_function="informational_article",
        )
        tampered = built["html"].replace(
            "</body>", "<p>## Остаток</p>\n</body>"
        )
        report = validate_html_delivery(
            self.markdown, tampered, built["manifest"], self.visual
        )
        self.assertEqual("fail", report["status"])
        self.assertIn("html_sha256_mismatch", report["blockers"])
        self.assertIn("html_not_deterministic_projection_of_content", report["blockers"])
        self.assertIn("reader_facing_markdown_residue", report["blockers"])

    def test_validation_rejects_rehashed_html_that_drops_content(self) -> None:
        built = build_html_delivery(
            self.markdown,
            self.visual,
            page_function="informational_article",
        )
        tampered = built["html"].replace("<li>Второй пункт</li>\n", "")
        manifest = dict(built["manifest"])
        manifest["html_sha256"] = sha256_bytes(tampered.encode("utf-8"))
        unhashed = dict(manifest)
        unhashed.pop("manifest_sha256")
        from super_uk_content.utils import stable_hash

        manifest["manifest_sha256"] = stable_hash(unhashed)
        report = validate_html_delivery(self.markdown, tampered, manifest, self.visual)
        self.assertIn("html_not_deterministic_projection_of_content", report["blockers"])

    def test_numbered_footnotes_and_source_urls_render_as_links(self) -> None:
        markdown = """# Исследование

Подтверждённый вывод.[^1] Второй вывод.[^2]

---

### Источники

[^1]: Официальная документация. https://example.com/docs
[^2]: [Первичный источник](https://example.org/research).
"""
        built = build_html_delivery(
            markdown,
            page_function="informational_article",
        )
        rendered = built["html"]
        self.assertIn('<sup id="fnref-1"><a href="#fn-1"', rendered)
        self.assertIn('<li id="fn-1">', rendered)
        self.assertIn('href="https://example.com/docs"', rendered)
        self.assertIn(
            '<a href="https://example.org/research">Первичный источник</a>',
            rendered,
        )
        self.assertIn("<hr>", rendered)
        self.assertNotIn("[^1]", rendered)
        self.assertEqual("pass", built["validation"]["status"])

    def test_undefined_or_duplicate_footnotes_fail_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "footnote_definition_missing:1"):
            build_html_delivery(
                "# Title\n\nClaim.[^1]\n",
                page_function="informational_article",
            )
        with self.assertRaisesRegex(ValueError, "footnote_definition_duplicate:1"):
            build_html_delivery(
                "# Title\n\n[^1]: First\n[^1]: Second\n",
                page_function="informational_article",
            )

    def test_rejects_unsafe_paths_inside_visual_manifest(self) -> None:
        for path in ("../chart.svg", "/chart.svg", "https://example.com/chart.svg"):
            with self.subTest(path=path):
                visual = {"assets": [{"path": path, "sha256": "a" * 64}]}
                with self.assertRaises(ValueError):
                    build_html_delivery(
                        "# Title",
                        visual,
                        page_function="informational_article",
                    )

    def test_cli_requires_page_function_before_creating_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content_path = root / "content.md"
            content_path.write_text(self.markdown, encoding="utf-8")
            html_path = root / "delivery.html"
            manifest_path = root / "delivery-manifest.json"
            with mock.patch("sys.stderr", new=io.StringIO()):
                with self.assertRaises(SystemExit):
                    build_parser().parse_args([
                        "html-render",
                        "--content", str(content_path),
                        "--html-output", str(html_path),
                        "--manifest-output", str(manifest_path),
                    ])
            self.assertFalse(html_path.exists())
            self.assertFalse(manifest_path.exists())

    def test_write_failure_rolls_back_both_delivery_files(self) -> None:
        original_open = Path.open

        class PartialWriteFailure:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                self.handle.__enter__()
                return self

            def __exit__(self, *args):
                return self.handle.__exit__(*args)

            def write(self, value):
                self.handle.write(value[:10])
                self.handle.flush()
                raise OSError("simulated partial write")

        for failed_name in ("delivery.html", "delivery-manifest.json"):
            with self.subTest(failed_name=failed_name):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    html_path = (root / "delivery.html").resolve()
                    manifest_path = (root / "delivery-manifest.json").resolve()
                    failed_path = (root / failed_name).resolve()

                    def failing_open(path, *args, **kwargs):
                        handle = original_open(path, *args, **kwargs)
                        if path.resolve() == failed_path:
                            return PartialWriteFailure(handle)
                        return handle

                    with mock.patch.object(Path, "open", failing_open):
                        with self.assertRaisesRegex(OSError, "partial write"):
                            build_html_delivery(
                                self.markdown,
                                self.visual,
                                page_function="informational_article",
                                html_output=html_path,
                                manifest_output=manifest_path,
                            )
                    self.assertFalse(html_path.exists())
                    self.assertFalse(manifest_path.exists())


if __name__ == "__main__":
    unittest.main()
