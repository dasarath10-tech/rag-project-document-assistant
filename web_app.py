import logging
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from ollama import Client, RequestError, ResponseError
from pypdf.errors import PdfReadError
from werkzeug.utils import secure_filename

from rag import LocalRAG


PROJECT_ROOT = Path(__file__).resolve().parent
DOCUMENTS_DIR = PROJECT_ROOT / "documents"
INDEX_PATH = PROJECT_ROOT / "vector_db" / "index.json"
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv"}
MAX_UPLOAD_SIZE = 200 * 1024 * 1024
DEFAULT_MODEL = "llama3.2"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
CONTEXT_PASSAGES = 50
ANSWER_TEMPERATURE = 0.0
MAX_ANSWER_TOKENS = 500


def create_app(
    rag_store: LocalRAG | None = None,
    documents_dir: Path = DOCUMENTS_DIR,
) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE
    store = rag_store or LocalRAG(INDEX_PATH)

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/api/state")
    def state():
        grouped: dict[str, list[dict]] = {}
        for item in store.documents:
            grouped.setdefault(item["source"], []).append(item)

        documents = [
            {
                "source": source,
                "passage_count": len(chunks),
                "preview": chunks[0]["text"][:360],
            }
            for source, chunks in sorted(grouped.items())
        ]
        return jsonify(
            documents=documents,
            document_count=len(documents),
            passage_count=len(store.documents),
        )

    @app.post("/api/index")
    def index_uploads():
        uploads = request.files.getlist("files")
        if not uploads or all(not upload.filename for upload in uploads):
            return jsonify(error="Choose at least one file to index."), 400

        destinations = []
        for upload in uploads:
            if not upload.filename:
                continue
            safe_name = secure_filename(upload.filename)
            extension = Path(safe_name).suffix.lower()
            if not safe_name or extension not in SUPPORTED_EXTENSIONS:
                return jsonify(error=f"Unsupported file: {upload.filename}"), 400
            destinations.append((upload, safe_name))

        documents_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for upload, safe_name in destinations:
            destination = documents_dir / safe_name
            upload.save(destination)
            paths.append(destination)

        try:
            added = store.index_files(paths)
        except (ValueError, OSError, PdfReadError) as exc:
            app.logger.warning("Document indexing failed: %s", exc)
            return jsonify(error=f"Could not index documents: {exc}"), 400
        return jsonify(added=added, message=f"Indexed {added} passages.")

    @app.post("/api/index-folder")
    def index_folder():
        paths = [
            path
            for path in documents_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        ] if documents_dir.exists() else []
        if not paths:
            return jsonify(error="No supported files found in the documents folder."), 404

        try:
            added = store.index_files(paths)
        except (ValueError, OSError, PdfReadError) as exc:
            app.logger.warning("Folder indexing failed: %s", exc)
            return jsonify(error=f"Could not index documents: {exc}"), 400
        return jsonify(added=added, message=f"Indexed {added} passages.")

    @app.delete("/api/documents/<path:source_name>")
    def remove_document(source_name: str):
        if Path(source_name).name != source_name:
            return jsonify(error="Invalid document name."), 400
        removed = store.remove_source(source_name)
        if not removed:
            return jsonify(error="Document not found in the knowledge base."), 404
        return jsonify(removed=removed, message=f"Removed {source_name}.")

    @app.delete("/api/documents")
    def clear_documents():
        store.clear()
        return jsonify(message="Knowledge base cleared.")

    @app.post("/api/chat")
    def chat():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Expected a JSON request."), 400

        prompt = data.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return jsonify(error="Enter a question to continue."), 400

        if not store.documents:
            return jsonify(error="Upload and index documents before asking a question."), 409

        sources = store.retrieve(prompt.strip(), top_k=CONTEXT_PASSAGES)
        if not sources:
            return jsonify(
                answer="I could not find relevant passages in the indexed documents.",
                sources=[],
            )

        context = "\n\n".join(
            f"[Source: {item['source']}]\n{item['text']}" for item in sources
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a concise document question-answering assistant. Answer the "
                    "question directly using only the supplied context. Do not add greetings, "
                    "preambles, process descriptions, repetition, unrelated advice, or "
                    "unsupported claims. If the context does not contain the answer, say: "
                    "\"I couldn't find that information in the indexed documents.\" Cite "
                    "source filenames and page numbers when shown in the context. Never "
                    "invent citations."
                ),
            },
            {
                "role": "user",
                "content": f"Context:\n{context}\n\nQuestion:\n{prompt.strip()}",
            },
        ]
        try:
            response = Client(host=DEFAULT_OLLAMA_URL).chat(
                model=DEFAULT_MODEL,
                messages=messages,
                options={
                    "temperature": ANSWER_TEMPERATURE,
                    "num_predict": MAX_ANSWER_TOKENS,
                },
            )
        except ResponseError as exc:
            app.logger.warning("Ollama returned an error: %s", exc)
            if exc.status_code == 404:
                return jsonify(
                    error=f"Ollama does not have the model '{DEFAULT_MODEL}'. "
                    f"Install it with `ollama pull {DEFAULT_MODEL}`."
                ), 502
            return jsonify(error=f"Ollama returned an error: {exc}"), 502
        except RequestError as exc:
            app.logger.warning("Could not connect to Ollama: %s", exc)
            return jsonify(
                error=(
                    f"Could not connect to Ollama at {DEFAULT_OLLAMA_URL}. "
                    "Check that it is running."
                )
            ), 502

        answer = getattr(response.message, "content", None)
        if not isinstance(answer, str) or not answer.strip():
            answer = "I couldn't generate a complete answer from the indexed documents."

        return jsonify(
            answer=answer.strip(),
            sources=[
                {
                    "source": item["source"],
                    "score": item["score"],
                    "text": item["text"],
                }
                for item in sources
            ],
        )

    @app.errorhandler(413)
    def upload_too_large(_error):
        return jsonify(error="Upload is too large. The maximum request size is 200 MB."), 413

    return app


app = create_app()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app.run(host="127.0.0.1", port=5000, debug=False)
