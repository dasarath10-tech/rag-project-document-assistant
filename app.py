from pathlib import Path

import streamlit as st
from ollama import Client, ResponseError

from rag import LocalRAG


PROJECT_ROOT = Path(__file__).resolve().parent
DOCUMENTS_DIR = PROJECT_ROOT / "documents"
INDEX_PATH = PROJECT_ROOT / "vector_db" / "index.json"
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv"}

st.set_page_config(
    page_title="Local RAG | Document Assistant",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp {
        background: radial-gradient(ellipse at 10% 0%, #16243b 0, #0b1220 42%, #080d17 100%);
    }
    [data-testid="stSidebar"] {
        background: rgba(15, 23, 42, .94);
        border-right: 1px solid rgba(148, 163, 184, .14);
    }
    .block-container { max-width: 1180px; padding: 1rem 1.4rem 5rem; }
    .hero {
        padding: 1.25rem 1.5rem;
        border: 1px solid rgba(103, 232, 249, .2);
        border-radius: 18px;
        background: linear-gradient(120deg, rgba(14, 116, 144, .20), rgba(30, 41, 59, .66));
        margin-bottom: 1rem;
    }
    .hero-kicker {
        color: #67e8f9;
        font-size: .78rem;
        font-weight: 700;
        letter-spacing: .16em;
        text-transform: uppercase;
    }
    .hero h1 { margin: .25rem 0; font-size: clamp(1.5rem, 3vw, 2rem); }
    .hero p { color: #cbd5e1; margin: 0; }
    [data-testid="stMetric"] {
        background: rgba(30, 41, 59, .62);
        border: 1px solid rgba(148, 163, 184, .14);
        padding: 1rem 1.2rem;
        border-radius: 16px;
    }
    [data-testid="stChatMessage"] {
        background: rgba(30, 41, 59, .38);
        border: 1px solid rgba(148, 163, 184, .12);
        border-radius: 16px;
        padding: .8rem 1rem;
        margin-bottom: .7rem;
    }
    .stButton > button {
        border-radius: 10px;
        border: 1px solid rgba(103, 232, 249, .3);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

rag = LocalRAG(INDEX_PATH)

with st.sidebar:
    st.markdown("## 📚 Your knowledge base")
    st.caption("Add files, then ask questions grounded in their contents.")
    uploaded_files = st.file_uploader(
        "Upload documents",
        type=["pdf", "txt", "md", "csv"],
        accept_multiple_files=True,
        help="PDF, TXT, Markdown, and CSV files are supported.",
    )

    if uploaded_files and st.button("Index uploaded files", type="primary", use_container_width=True):
        DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
        paths = []
        for uploaded_file in uploaded_files:
            safe_name = Path(uploaded_file.name).name
            destination = DOCUMENTS_DIR / safe_name
            destination.write_bytes(uploaded_file.getvalue())
            paths.append(destination)
        try:
            with st.spinner("Reading and indexing your files..."):
                added = rag.index_files(paths)
            st.success(f"Indexed {added} text chunks.")
            st.rerun()
        except Exception as exc:
            st.error(f"Indexing failed: {exc}")

    if st.button("Index documents folder", use_container_width=True):
        paths = [
            path
            for path in DOCUMENTS_DIR.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        ] if DOCUMENTS_DIR.exists() else []
        if not paths:
            st.info("No supported files found in the documents folder.")
        else:
            try:
                with st.spinner("Indexing the documents folder..."):
                    added = rag.index_files(paths)
                st.success(f"Indexed {added} text chunks.")
                st.rerun()
            except Exception as exc:
                st.error(f"Indexing failed: {exc}")

    if rag.documents and st.button("Clear knowledge base", use_container_width=True):
        rag.clear()
        st.rerun()

    st.divider()
    st.markdown("### Model settings")
    ollama_url = st.text_input("Ollama URL", value="http://localhost:11434")
    model = st.text_input("Model", value="llama3.2")
    top_k = st.slider("Context passages", min_value=1, max_value=8, value=4)
    st.caption("Ollama must be running locally with the selected model installed.")

source_count = len({item["source"] for item in rag.documents})
st.markdown(
    """
    <div class="hero">
      <div class="hero-kicker">Private, local document Q&amp;A</div>
      <h1>Ask your documents.</h1>
      <p>Find answers with relevant passages and source citations, powered by your local model.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

metric_columns = st.columns(3)
metric_columns[0].metric("Documents", source_count)
metric_columns[1].metric("Indexed passages", len(rag.documents))
metric_columns[2].metric("Answer model", model)

st.markdown("## Knowledge library")
st.caption("Your indexed files and their extracted text are shown here.")

if not rag.documents:
    st.info("Your library is empty. Upload a document or index files from `documents/`.")
else:
    documents_by_source: dict[str, list[dict]] = {}
    for item in rag.documents:
        documents_by_source.setdefault(item["source"], []).append(item)

    for source_name, chunks in sorted(documents_by_source.items()):
        with st.container(border=True):
            title_column, count_column = st.columns([5, 1])
            title_column.markdown(f"### 📄 {source_name}")
            count_column.metric("Passages", len(chunks))
            preview = chunks[0]["text"][:650]
            st.markdown(f"{preview}{'…' if len(chunks[0]['text']) > 650 else ''}")
            if len(chunks) > 1:
                with st.expander(f"Read all {len(chunks)} indexed passages"):
                    for passage_number, chunk in enumerate(chunks, start=1):
                        st.markdown(f"**Passage {passage_number}**")
                        st.write(chunk["text"])

st.markdown("## Ask your documents")
st.caption("Answers are grounded in the indexed passages and include source references.")

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("sources"):
            with st.expander("View sources"):
                for source in message["sources"]:
                    st.markdown(f"**{source['source']}** · relevance {source['score']:.3f}")
                    st.write(source["text"])

if not rag.documents and not st.session_state.messages:
    st.info("Start by uploading documents in the sidebar or adding files to `documents/`.")

if prompt := st.chat_input("Ask a question about your indexed documents"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    answer = ""
    sources = []
    with st.chat_message("assistant"):
        if not rag.documents:
            answer = "The knowledge base is empty. Upload and index documents first."
            st.warning(answer)
        else:
            sources = rag.retrieve(prompt, top_k=top_k)
            if not sources:
                answer = "I could not find relevant passages in the indexed documents."
                st.info(answer)
            else:
                context = "\n\n".join(
                    f"[Source: {item['source']}]\n{item['text']}" for item in sources
                )
                messages = [
                    {
                        "role": "system",
                        "content": (
                            "Answer using only the supplied document context. "
                            "If the answer is not present, say so. Cite source filenames."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Context:\n{context}\n\nQuestion:\n{prompt}",
                    },
                ]
                try:
                    with st.spinner("Searching your documents and generating an answer..."):
                        response = Client(host=ollama_url).chat(model=model, messages=messages)
                    answer = response.message.content
                    st.markdown(answer)
                    with st.expander("View sources"):
                        for item in sources:
                            st.markdown(
                                f"**{item['source']}** · relevance {item['score']:.3f}"
                            )
                            st.write(item["text"])
                except ResponseError as exc:
                    if exc.status_code == 404:
                        st.error(
                            f"Ollama does not have the model `{model}`. "
                            f"Install it with `ollama pull {model}`."
                        )
                    else:
                        st.error(f"Ollama returned an error: {exc}")
                    answer = "I couldn't generate an answer because Ollama returned an error."
                except Exception as exc:
                    st.error(
                        f"Could not connect to Ollama at {ollama_url}. "
                        "Check that Ollama is running and the URL is correct."
                    )
                    with st.expander("Technical details"):
                        st.code(str(exc))
                    answer = "I couldn't generate an answer because Ollama is unavailable."

    st.session_state.messages.append(
        {"role": "assistant", "content": answer, "sources": sources}
    )
