import json
import re
from pathlib import Path

import streamlit as st
from ollama import Client, ResponseError

from rag import LocalRAG


PROJECT_ROOT = Path(__file__).resolve().parent
DOCUMENTS_DIR = PROJECT_ROOT / "documents"
INDEX_PATH = PROJECT_ROOT / "vector_db" / "index.json"
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv"}
OLLAMA_URL = "http://localhost:11434"
MODEL = "llama3.2"
CONTEXT_PASSAGES = 50
ANSWER_TEMPERATURE = 0.0
MAX_ANSWER_TOKENS = 500


def format_answer_download(message: dict) -> str:
    answer = message["content"]
    sources = message.get("sources", [])
    if not sources:
        return answer

    citations = []
    for source in sources:
        page_numbers = sorted(
            set(re.findall(r"\[Page (\d+)\]", source["text"])), key=int
        )
        page_reference = f", pages {', '.join(page_numbers)}" if page_numbers else ""
        citations.append(f"- {source['source']}{page_reference}")
    return f"{answer}\n\nSources:\n" + "\n".join(citations)

st.set_page_config(
    page_title="Local RAG | Document Assistant",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    :root {
        --ink: #e7eef8;
        --muted: #94a3b8;
        --cyan: #67e8f9;
        --panel: rgba(15, 23, 42, .72);
    }
    .stApp {
        background:
            radial-gradient(circle at 12% 8%, rgba(34, 211, 238, .10), transparent 24rem),
            radial-gradient(circle at 88% 18%, rgba(99, 102, 241, .10), transparent 22rem),
            linear-gradient(145deg, #080d17 0%, #0b1220 55%, #101827 100%);
        color: var(--ink);
    }
    [data-testid="stSidebar"] {
        background: rgba(7, 12, 23, .92);
        border-right: 1px solid rgba(148, 163, 184, .12);
        backdrop-filter: blur(18px);
    }
    .block-container { max-width: 1120px; padding: 1.2rem 1.5rem 5rem; }
    .hero {
        position: relative;
        overflow: hidden;
        padding: 1.45rem 1.6rem;
        border: 1px solid rgba(103, 232, 249, .16);
        border-radius: 22px;
        background: linear-gradient(125deg, rgba(14, 116, 144, .20), rgba(30, 41, 59, .58) 70%);
        box-shadow: 0 18px 55px rgba(2, 6, 23, .24);
        margin-bottom: 1.1rem;
    }
    .hero:after {
        content: "";
        position: absolute;
        width: 220px;
        height: 220px;
        right: -90px;
        top: -130px;
        border-radius: 50%;
        background: radial-gradient(circle, rgba(103,232,249,.18), transparent 68%);
    }
    .hero-kicker {
        color: #67e8f9;
        font-size: .78rem;
        font-weight: 700;
        letter-spacing: .16em;
        text-transform: uppercase;
    }
    .hero h1 { margin: .25rem 0 .35rem; font-size: clamp(1.65rem, 3vw, 2.25rem); letter-spacing: -.035em; }
    .hero p { color: #cbd5e1; margin: 0; max-width: 680px; }
    .status-strip {
        display: flex;
        gap: .55rem;
        margin: .5rem 0 1.15rem;
        flex-wrap: wrap;
    }
    .status-chip {
        border: 1px solid rgba(148, 163, 184, .14);
        background: rgba(30, 41, 59, .48);
        color: #cbd5e1;
        border-radius: 999px;
        padding: .38rem .72rem;
        font-size: .78rem;
    }
    .status-chip strong { color: var(--cyan); }
    [data-testid="stMetric"] {
        background: var(--panel);
        border: 1px solid rgba(148, 163, 184, .14);
        padding: .85rem 1rem;
        border-radius: 16px;
        box-shadow: 0 10px 30px rgba(2, 6, 23, .12);
    }
    [data-testid="stChatMessage"] {
        background: rgba(30, 41, 59, .44);
        border: 1px solid rgba(148, 163, 184, .12);
        border-radius: 18px;
        padding: .9rem 1.05rem;
        margin-bottom: .7rem;
    }
    .stButton > button {
        border-radius: 11px;
        border: 1px solid rgba(103, 232, 249, .22);
        transition: all .18s ease;
    }
    .stButton > button:hover {
        border-color: rgba(103, 232, 249, .55);
        box-shadow: 0 8px 24px rgba(8, 145, 178, .10);
    }
    [data-testid="stAppDeployButton"] {
        display: none;
    }
    [data-testid="stFileUploader"] {
        border-radius: 14px;
        background: rgba(30, 41, 59, .32);
    }
    [data-baseweb="tab"] {
        height: 44px;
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
        st.session_state.messages = []
        st.rerun()

    st.caption("PDF indexing uses the first 50 pages per file.")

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

st.markdown(
    f"""
    <div class="status-strip">
      <div class="status-chip"><strong>{source_count}</strong> documents</div>
      <div class="status-chip"><strong>{len(rag.documents)}</strong> indexed passages</div>
      <div class="status-chip"><strong>Local</strong> answer model</div>
    </div>
    """,
    unsafe_allow_html=True,
)

chat_tab, library_tab = st.tabs(["💬 Chat", "📚 Knowledge library"])

with library_tab:
    library_heading, library_action = st.columns([5, 1])
    library_heading.markdown("### Indexed documents")
    library_heading.caption("Browse, preview, and remove documents from the knowledge base.")

    if not rag.documents:
        st.info("Your library is empty. Upload a document or index files from `documents/`.")
    else:
        documents_by_source: dict[str, list[dict]] = {}
        for item in rag.documents:
            documents_by_source.setdefault(item["source"], []).append(item)

        for source_name, chunks in sorted(documents_by_source.items()):
            with st.container(border=True):
                title_column, count_column, remove_column = st.columns([5, 1, 1])
                title_column.markdown(f"#### 📄 {source_name}")
                count_column.metric("Passages", len(chunks))
                if remove_column.button("Remove", key=f"remove-{source_name}", use_container_width=True):
                    rag.remove_source(source_name)
                    st.rerun()
                preview = chunks[0]["text"][:650]
                st.markdown(f"{preview}{'…' if len(chunks[0]['text']) > 650 else ''}")
                if len(chunks) > 1:
                    with st.expander(f"Read all {len(chunks)} indexed passages"):
                        for passage_number, chunk in enumerate(chunks, start=1):
                            st.markdown(f"**Passage {passage_number}**")
                            st.write(chunk["text"])

with chat_tab:
    st.markdown("### Conversation")
    st.caption("Answers are grounded in the indexed passages and include source references.")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    action_columns = st.columns([1, 1, 4])
    if action_columns[0].button("Clear chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()
    if st.session_state.messages:
        export_json = json.dumps(st.session_state.messages, ensure_ascii=False, indent=2)
        action_columns[1].download_button(
            "Export chat",
            data=export_json,
            file_name="local-rag-conversation.json",
            mime="application/json",
            use_container_width=True,
        )

    for message_index, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant":
                st.download_button(
                    "Download answer",
                    data=format_answer_download(message),
                    file_name=f"document-answer-{message_index // 2 + 1}.md",
                    mime="text/markdown",
                    key=f"download-answer-{message_index}",
                )
            if message.get("sources"):
                with st.expander("View sources"):
                    for source in message["sources"]:
                        st.markdown(f"**{source['source']}** · relevance {source['score']:.3f}")
                        st.write(source["text"])

    prompt = None
    if not rag.documents and not st.session_state.messages:
        st.info("Start by uploading documents in the sidebar or adding files to `documents/`.")
    elif not st.session_state.messages:
        st.markdown("##### Try a prompt")
        suggestion_columns = st.columns(3)
        suggestions = [
            "Summarize the key ideas",
            "What are the main topics?",
            "Explain the most important concepts",
        ]
        for column, suggestion in zip(suggestion_columns, suggestions):
            if column.button(suggestion, use_container_width=True):
                prompt = suggestion

    if typed_prompt := st.chat_input("Ask a question about your indexed documents"):
        prompt = typed_prompt

    if prompt:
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
                sources = rag.retrieve(prompt, top_k=CONTEXT_PASSAGES)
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
                                "You are a concise document question-answering assistant. Answer "
                                "the question directly using only the supplied context. Do not add "
                                "greetings, preambles, process descriptions, repetition, unrelated "
                                "advice, or unsupported claims. If the context does not contain "
                                "the answer, say: \"I couldn't find that information in the indexed "
                                "documents.\" Cite source filenames and page numbers when shown in "
                                "the context. Never invent citations."
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"Context:\n{context}\n\nQuestion:\n{prompt}",
                        },
                    ]
                    try:
                        with st.spinner("Searching your documents and generating an answer..."):
                            response = Client(host=OLLAMA_URL).chat(
                                model=MODEL,
                                messages=messages,
                                options={
                                    "temperature": ANSWER_TEMPERATURE,
                                    "num_predict": MAX_ANSWER_TOKENS,
                                },
                            )
                        answer = getattr(response.message, "content", None)
                        if not isinstance(answer, str) or not answer.strip():
                            answer = "I couldn't generate a complete answer from the indexed documents."
                        else:
                            answer = answer.strip()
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
                                f"Ollama does not have the model `{MODEL}`. "
                                f"Install it with `ollama pull {MODEL}`."
                            )
                        else:
                            st.error(f"Ollama returned an error: {exc}")
                        answer = "I couldn't generate an answer because Ollama returned an error."
                    except Exception as exc:
                        st.error(
                            f"Could not connect to Ollama at {OLLAMA_URL}. "
                            "Check that Ollama is running and the URL is correct."
                        )
                        with st.expander("Technical details"):
                            st.code(str(exc))
                        answer = "I couldn't generate an answer because Ollama is unavailable."

            st.download_button(
                "Download answer",
                data=format_answer_download({"content": answer, "sources": sources}),
                file_name=f"document-answer-{len(st.session_state.messages) // 2 + 1}.md",
                mime="text/markdown",
                key=f"download-current-answer-{len(st.session_state.messages)}",
            )

        st.session_state.messages.append(
            {"role": "assistant", "content": answer, "sources": sources}
        )
