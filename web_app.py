import logging
import os
import hmac
import sqlite3
import tempfile
import hashlib
import copy
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from urllib.parse import urlparse
from ollama import Client, RequestError, ResponseError
from pypdf.errors import PdfReadError
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash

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
USERS_DB_PATH = PROJECT_ROOT / "vector_db" / "users.sqlite3"


def create_app(
    rag_store: LocalRAG | None = None,
    documents_dir: Path = DOCUMENTS_DIR,
) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE
    app.secret_key = os.environ.get("RAG_SECRET_KEY", "local-rag-development-key")
    app.config["RAG_USERNAME"] = os.environ.get("RAG_USERNAME", "admin")
    app.config["RAG_PASSWORD"] = os.environ.get("RAG_PASSWORD", "admin")
    app.config["USERS_DB_PATH"] = USERS_DB_PATH
    stores: dict[str, LocalRAG] = {}

    def get_store() -> LocalRAG:
        username = str(session["username"])
        if username not in stores:
            if rag_store is not None:
                stores[username] = (
                    rag_store
                    if username == str(app.config["RAG_USERNAME"])
                    else copy.deepcopy(rag_store)
                )
            else:
                digest = hashlib.sha256(username.encode("utf-8")).hexdigest()[:16]
                stores[username] = LocalRAG(
                    PROJECT_ROOT / "vector_db" / f"in-memory-{digest}.json",
                    persist=False,
                )
        return stores[username]

    def get_users_db() -> sqlite3.Connection:
        db_path = Path(app.config["USERS_DB_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        return connection

    @app.before_request
    def require_login():
        if request.endpoint in {"home", "login", "register", "logout", "static"}:
            return None
        if not session.get("authenticated"):
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return None

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("authenticated"):
            return redirect(request.args.get("next", "/app"))

        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            valid_username = hmac.compare_digest(
                username, str(app.config["RAG_USERNAME"])
            )
            valid_password = hmac.compare_digest(
                password, str(app.config["RAG_PASSWORD"])
            )
            if not valid_username or not valid_password:
                with get_users_db() as db:
                    user = db.execute(
                        "SELECT password_hash FROM users WHERE username = ?",
                        (username,),
                    ).fetchone()
                valid_username = user is not None
                valid_password = bool(
                    user and check_password_hash(user["password_hash"], password)
                )
            if valid_username and valid_password:
                session.clear()
                session["authenticated"] = True
                session["username"] = username
                stores.pop(username, None)
                next_url = request.args.get("next", "/app")
                parsed_next = urlparse(next_url)
                if parsed_next.scheme or parsed_next.netloc:
                    next_url = "/app"
                return redirect(next_url)
            error = "Invalid username or password."

        return render_template("login.html", error=error)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if session.get("authenticated"):
            return redirect("/app")

        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if len(username) < 3:
                error = "Username must be at least 3 characters."
            elif len(password) < 8:
                error = "Password must be at least 8 characters."
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                try:
                    with get_users_db() as db:
                        db.execute(
                            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                            (username, generate_password_hash(password)),
                        )
                    session.clear()
                    session["authenticated"] = True
                    session["username"] = username
                    stores.pop(username, None)
                    return redirect("/app")
                except sqlite3.IntegrityError:
                    error = "That username is already registered."

        return render_template("register.html", error=error)

    @app.post("/logout")
    def logout():
        username = session.get("username")
        if username:
            stores.pop(str(username), None)
        session.clear()
        return redirect(url_for("home"))

    @app.get("/")
    def home():
        return render_template("home.html")

    @app.get("/app")
    def app_home():
        return render_template("index.html", username=session["username"])

    @app.get("/api/state")
    def state():
        store = get_store()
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
        store = get_store()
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

        try:
            with tempfile.TemporaryDirectory(prefix="local-rag-") as temp_dir:
                temp_path = Path(temp_dir)
                paths = []
                for upload, safe_name in destinations:
                    destination = temp_path / safe_name
                    upload.save(destination)
                    paths.append(destination)
                added = store.index_files(paths)
        except (ValueError, OSError, PdfReadError) as exc:
            app.logger.warning("Document indexing failed: %s", exc)
            return jsonify(error=f"Could not index documents: {exc}"), 400
        return jsonify(added=added, message=f"Indexed {added} passages.")

    @app.post("/api/index-folder")
    def index_folder():
        return jsonify(error="Upload files directly. Folder storage is disabled."), 404

    @app.delete("/api/documents/<path:source_name>")
    def remove_document(source_name: str):
        store = get_store()
        if Path(source_name).name != source_name:
            return jsonify(error="Invalid document name."), 400
        removed = store.remove_source(source_name)
        if not removed:
            return jsonify(error="Document not found in the knowledge base."), 404
        return jsonify(removed=removed, message=f"Removed {source_name}.")

    @app.delete("/api/documents")
    def clear_documents():
        store = get_store()
        store.clear()
        return jsonify(message="Knowledge base cleared.")

    @app.post("/api/chat")
    def chat():
        store = get_store()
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
