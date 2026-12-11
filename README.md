# Local RAG Assistant

A Streamlit document Q&A app powered by a local Ollama model. The fixed app URL
is `http://localhost:8501`; Streamlit is configured not to open an external
browser.

## Setup

Open the project in VS Code connected to Ubuntu WSL, then install dependencies
and make sure Ollama has a model:

```bash
./venv/bin/python -m pip install -r requirements.txt
ollama pull llama3.2
```

Ollama must be running locally. The app supports PDF, TXT, Markdown, and CSV
documents.

## Run and debug in VS Code

- Press **F5** and choose **Local RAG Web App** to run/debug with the integrated
  terminal.
- Or run **Tasks: Run Task** and choose **Run Local RAG Web App**.
- Open the VS Code Command Palette, run **Simple Browser: Show**, and enter
  `http://localhost:8501` to view the app inside VS Code.

The embedded Simple Browser is part of VS Code; the app does not open your
system browser automatically.
