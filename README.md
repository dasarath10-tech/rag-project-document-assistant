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

## Login

The Flask app requires a login for access. Set credentials before starting the
app:

```bash
export RAG_USERNAME="your-username"
export RAG_PASSWORD="your-password"
export RAG_SECRET_KEY="a-long-random-secret"
./venv/bin/python web_app.py
```

If these variables are omitted, the local development defaults are
`admin` / `admin`. Set `RAG_SECRET_KEY` to a stable secret if the app should
keep users signed in across restarts.

The Sign in button opens the account registration page. Registered accounts are
saved securely in `vector_db/users.sqlite3`; passwords are hashed and never
stored in plain text. Existing users can use the Log in page with either the
configured `RAG_USERNAME` and `RAG_PASSWORD` credentials or a registered
account.

Each logged-in user has a separate in-memory knowledge base. Uploaded files are
processed in temporary storage and removed after indexing. Documents are not
copied to `documents/`, are not persisted to disk, and must be uploaded again
after login or logout.

## Run and debug in VS Code

- Press **F5** and choose **Local RAG Flask App** to run/debug with the
  integrated terminal.
- Or run **Tasks: Run Task** and choose **Run Local RAG Flask App**.
- Open `http://localhost:5000` in a browser to use the Flask interface.

The public home page is available at `http://localhost:5000/`. Log in or sign
in from that page to open the document workspace at
`http://localhost:5000/app`.

To use the alternative Streamlit interface, run:

```bash
./venv/bin/python -m streamlit run app.py
```
