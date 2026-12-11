# Local RAG Assistant

A local document Q&A app powered by Ollama. The primary interface is a Flask
web app at `http://localhost:5000`. A Streamlit interface is also available
through `app.py`.

## Setup

Open the project in VS Code connected to Ubuntu WSL, then install dependencies
and make sure Ollama has a model:

```bash
./venv/bin/python -m pip install -r requirements.txt
ollama pull llama3.2
```

Ollama must be running locally. The app supports PDF, TXT, Markdown, and CSV
documents. PDF indexing includes the first 50 pages of each file and records
page numbers for citations. Re-index existing PDFs to apply the page limit and
add page labels. The chat uses fixed local defaults (`llama3.2`, 50 passages,
and concise answers capped at 500 generated tokens); settings are not exposed
in the interface. Each answer can be downloaded as Markdown.

## Run and debug in VS Code

- Press **F5** and choose **Local RAG Flask App** to run/debug with the
  integrated terminal.
- Or run **Tasks: Run Task** and choose **Run Local RAG Flask App**.
- Open `http://localhost:5000` in a browser to use the Flask interface.

To use the alternative Streamlit interface, run:

```bash
./venv/bin/python -m streamlit run app.py
```
