import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from rag import LocalRAG, MAX_PDF_PAGES, embed_text, extract_text


class PdfPageLimitTests(unittest.TestCase):
    def test_pdf_extraction_stops_after_first_fifty_pages_and_keeps_page_labels(self):
        pages = [
            SimpleNamespace(extract_text=Mock(return_value=f"content {number}"))
            for number in range(1, MAX_PDF_PAGES + 3)
        ]
        with patch("rag.PdfReader", return_value=SimpleNamespace(pages=pages)):
            text = extract_text(Path("sample.pdf"))

        self.assertIn("[Page 1]", text)
        self.assertIn("[Page 50]", text)
        self.assertNotIn("[Page 51]", text)
        self.assertEqual(pages[49].extract_text.call_count, 1)
        self.assertEqual(pages[50].extract_text.call_count, 0)
        self.assertIn("content 50", text)
        self.assertNotIn("content 51", text)


class RetrievalTests(unittest.TestCase):
    def test_retrieve_returns_only_top_positive_matches(self):
        rag = LocalRAG(Path("unused-index.json"))
        rag.documents = [
            {"source": "best.txt", "text": "best", "embedding": [1.0, 0.0]},
            {"source": "second.txt", "text": "second", "embedding": [0.5, 0.5]},
            {"source": "zero.txt", "text": "zero", "embedding": [0.0, 1.0]},
        ]

        with patch("rag.embed_text", return_value=[1.0, 0.0]):
            results = rag.retrieve("query", top_k=2)

        self.assertEqual([item["source"] for item in results], ["best.txt", "second.txt"])
        self.assertEqual(results[0]["score"], 1.0)

    def test_repeated_embeddings_are_cached(self):
        embed_text.cache_clear()
        embed_text("cached query")
        first = embed_text.cache_info()
        embed_text("cached query")
        second = embed_text.cache_info()

        self.assertEqual(second.hits, first.hits + 1)


if __name__ == "__main__":
    unittest.main()
