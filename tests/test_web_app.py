import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from web_app import create_app


class FakeRAG:
    def __init__(self):
        self.documents = [
            {"source": "notes.md", "text": "The project uses local documents."}
        ]
        self.last_top_k = None

    def index_files(self, paths):
        added = 0
        for path in paths:
            text = Path(path).read_text(encoding="utf-8")
            self.documents.append({"source": Path(path).name, "text": text})
            added += 1
        return added

    def retrieve(self, _query, top_k=4):
        self.last_top_k = top_k
        return [
            {"source": item["source"], "text": item["text"], "score": 0.9}
            for item in self.documents[:top_k]
        ]

    def remove_source(self, source_name):
        previous_count = len(self.documents)
        self.documents = [
            item for item in self.documents if item["source"] != source_name
        ]
        return previous_count - len(self.documents)

    def clear(self):
        self.documents = []


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.rag = FakeRAG()
        self.app = create_app(self.rag, Path(self.temp_dir.name))
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_home_and_state_are_available(self):
        home = self.client.get("/")
        state = self.client.get("/api/state")

        self.assertEqual(home.status_code, 200)
        self.assertIn(b"Ask your documents", home.data)
        self.assertNotIn(b"Model settings", home.data)
        self.assertNotIn(b'id="model"', home.data)
        self.assertEqual(state.json["document_count"], 1)
        self.assertEqual(state.json["passage_count"], 1)

    def test_upload_and_remove_document(self):
        response = self.client.post(
            "/api/index",
            data={"files": (io.BytesIO(b"new local content"), "new.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["added"], 1)

        removed = self.client.delete("/api/documents/new.txt")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(len(self.rag.documents), 1)

    def test_chat_uses_fixed_model_settings(self):
        client = Mock()
        client.chat.return_value = SimpleNamespace(
            message=SimpleNamespace(content="A cited answer.")
        )
        with patch("web_app.Client", return_value=client) as ollama_client:
            response = self.client.post(
                "/api/chat",
                json={
                    "prompt": "What is this project?",
                    "model": "ignored-model",
                    "ollama_url": "http://invalid.local",
                    "top_k": 1,
                    "temperature": 1.0,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["answer"], "A cited answer.")
        self.assertEqual(len(response.json["sources"]), 1)
        self.assertEqual(ollama_client.call_args.kwargs["host"], "http://localhost:11434")
        self.assertEqual(client.chat.call_args.kwargs["model"], "llama3.2")
        self.assertEqual(client.chat.call_args.kwargs["options"], {
            "temperature": 0.0,
            "num_predict": 500,
        })
        self.assertEqual(self.rag.last_top_k, 50)

    def test_chat_rejects_empty_question(self):
        response = self.client.post(
            "/api/chat",
            json={"prompt": "  "},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("question", response.json["error"])

    def test_chat_replaces_blank_model_answer_with_fallback(self):
        client = Mock()
        client.chat.return_value = SimpleNamespace(
            message=SimpleNamespace(content="  ")
        )
        with patch("web_app.Client", return_value=client):
            response = self.client.post(
                "/api/chat",
                json={"prompt": "Summarize the documents"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["answer"],
            "I couldn't generate a complete answer from the indexed documents.",
        )

    def test_chat_requires_an_indexed_document(self):
        self.rag.clear()
        response = self.client.post("/api/chat", json={"prompt": "Question"})

        self.assertEqual(response.status_code, 409)
        self.assertIn("index documents", response.json["error"])

    def test_clear_library_removes_indexed_passages(self):
        response = self.client.delete("/api/documents")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.rag.documents, [])


if __name__ == "__main__":
    unittest.main()
