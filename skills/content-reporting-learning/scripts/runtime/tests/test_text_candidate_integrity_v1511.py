from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.utils import read_artifact, read_data  # noqa: E402


class TextCandidateIntegrityV1511Tests(unittest.TestCase):
    def test_markdown_with_colons_and_lists_is_returned_verbatim(self) -> None:
        article = (
            "# Как выбрать курс: редакторский разбор\n\n"
            "Сначала проверьте программу: она должна отвечать задаче читателя.\n\n"
            "- Сопоставьте темы с целью.\n"
            "- Проверьте практические задания.\n"
            "- Не подменяйте вывод списком ключей.\n"
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "article.md"
            path.write_text(article, encoding="utf-8")

            loaded = read_data(path)

        self.assertIsInstance(loaded, str)
        self.assertEqual(article, loaded)

    def test_all_supported_text_candidate_suffixes_remain_raw(self) -> None:
        content = "Заголовок: смысл\n\n- первый пункт\n- второй пункт\n"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for suffix in (
                ".md",
                ".markdown",
                ".txt",
                ".html",
                ".htm",
                ".rst",
                ".svg",
            ):
                with self.subTest(suffix=suffix):
                    path = root / f"candidate{suffix}"
                    path.write_text(content, encoding="utf-8")
                    self.assertEqual(content, read_data(path))

    def test_json_and_yaml_remain_structured(self) -> None:
        payload = {"title": "Тест", "items": ["один", "два"]}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            json_path = root / "payload.json"
            yaml_path = root / "payload.yaml"
            yml_path = root / "payload.yml"
            json_path.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
            serialized_yaml = "title: Тест\nitems:\n  - один\n  - два\n"
            yaml_path.write_text(serialized_yaml, encoding="utf-8")
            yml_path.write_text(serialized_yaml, encoding="utf-8")

            self.assertEqual(payload, read_data(json_path))
            self.assertEqual(payload, read_data(yaml_path))
            self.assertEqual(payload, read_data(yml_path))

    def test_svg_markup_is_not_sent_to_the_yaml_parser(self) -> None:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40">'
            '<text x="5" y="20">Этап: проверка</text></svg>'
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "candidate.svg"
            path.write_text(svg, encoding="utf-8")

            self.assertEqual(svg, read_data(path))
            self.assertEqual(svg, read_artifact(path))

    def test_binary_visual_is_read_as_bytes_without_utf8_or_yaml_decoding(self) -> None:
        fake_png = b"\x89PNG\r\n\x1a\n\x00\xff\x10"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "candidate.png"
            path.write_bytes(fake_png)

            loaded = read_artifact(path)

        self.assertIsInstance(loaded, bytes)
        self.assertEqual(fake_png, loaded)

    def test_invalid_utf8_fails_with_source_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "candidate.md"
            path.write_bytes(b"\xff\xfe\xfa")

            with self.assertRaisesRegex(
                ValueError,
                r"file is not valid UTF-8: .*candidate\.md",
            ):
                read_data(path)


if __name__ == "__main__":
    unittest.main()
