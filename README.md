# Personal Document Intelligence

A local-first student project for asking questions across digital and scanned personal-document collections. The app extracts text, retrieves page-level evidence using both keyword and semantic search, and asks a local language model to draft a concise answer with source IDs. Users can inspect every cited passage.

## Problem and project focus

Finding one fact can require opening many PDFs, and scanned pages are not searchable like ordinary text. General-purpose cloud assistants can answer questions but require uploading document contents to a third-party service. This project explores a small local workflow that combines OCR, semantic retrieval, and source-grounded answers while keeping inference on the user's computer.

The project does **not** claim a new retrieval algorithm or that local execution alone guarantees security. Its practical contribution is an integrated and measurable prototype for a low-resource, single-user personal-document workflow. The evaluation compares lexical and semantic/hybrid retrieval, answer evidence and page citation correctness, abstention on unsupported questions, OCR on synthetic scans, and the effect of masking common sensitive patterns on text sent into the local model.

## What the working app does

- Accepts multiple PDF, PNG, and JPG uploads (20 MB per file) and detects exact duplicate files.
- Extracts selectable PDF text; uses Tesseract with Poppler for image-only PDF pages and images.
- Detects a few common Aadhaar-like, PAN-like, email, and Indian phone-number patterns.
- Offers masking, skipping, or keeping a flagged document after warning. Masking applies to extracted/indexed text and model context; the original file remains stored locally.
- Indexes page text in SQLite FTS5 and, when the embedding model is available, stores page vectors in SQLite.
- Retrieves passages through lexical search and cosine similarity, then combines ranks for hybrid results.
- Sends the question and retrieved passages to a locally running Ollama chat model. The prompt asks the model to treat document text as untrusted data, answer only from evidence, and use source IDs such as `[S1]`.
- Shows the generated response alongside its retrieved source file, page number, passage, and similarity score. If models are offline, keyword results remain available without an AI answer.
- Deletes the stored file, full-text rows, and embedding rows after confirmation.
- Uses a light interface theme.

## Where the AI is

The current pipeline uses two actual local models through the Ollama HTTP API:

| Model | Use |
|---|---|
| `all-minilm` | Embeds each extracted page and the user's question; cosine similarity retrieves passages with related meaning, including some paraphrases. |
| `qwen2.5:1.5b` | Generates an answer from the retrieved page passages and is prompted to cite their `[S#]` identifiers. |

Tesseract OCR is a separate recognition engine. SQLite FTS5 provides keyword retrieval. They are useful pipeline components, but neither is described as a language model or semantic understanding. The app displays whether Ollama and each named model are available. A generated answer is not presented when the chat model is unavailable.

This is a small local model setup, so answer quality may be limited. The prompt is a guardrail, not a proof that a generated answer is correct. Always check the displayed evidence and record citation and answer errors during evaluation.

## How retrieval-augmented answering works

1. Upload a file and extract its text by page (OCR where required).
2. Optionally mask detected patterns in the extracted text.
3. Save the original file locally; store page text and its FTS5 index in SQLite.
4. If the embedding model is present, compute and store one vector per non-empty page.
5. Embed the question, rank page vectors by cosine similarity, and merge semantic and keyword rankings.
6. Pass the question, page number, and top evidence passages to the local answer model; the original filename is not included in its prompt.
7. Display the answer and the exact retrieved source pages so a person can check it.

The embedding table is additive: an existing SQLite database is migrated on startup. Documents that predate this feature have only keyword indexes. Re-upload them after the embedding model is installed to enable semantic retrieval for those files.

## Run on Windows

### Python dependencies

Use Python 3.10 or newer in a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Local AI models

Install [Ollama for Windows](https://ollama.com/download/windows), then open PowerShell and download the models:

```powershell
ollama pull all-minilm
ollama pull qwen2.5:1.5b
```

Ollama runs a local API at `http://127.0.0.1:11434`. This project calls its local `/api/embed`, `/api/chat`, and `/api/tags` endpoints using Python's standard library; no Ollama Python package or API key is needed. The Ollama app/server must be running while using AI features. The project does not intentionally call a hosted model API.

### OCR dependencies

Install Tesseract OCR with English language data and Poppler for Windows, and make sure `tesseract.exe` and `pdftoppm.exe` are discoverable on `PATH`. The app reports a useful error if scanned-page OCR is unavailable.

### Start the app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the localhost URL printed by Streamlit. The app uses the light theme in `.streamlit/config.toml`.

## Evaluation

Use only the fictional files in `sample_data/`. Follow [EVALUATION_GUIDE.md](EVALUATION_GUIDE.md) and record new AI results separately from the earlier baseline in [EVALUATION_RESULTS.md](EVALUATION_RESULTS.md). Useful measures include:

- Recall@5 for known answer evidence, separately for keyword and semantic/hybrid retrieval.
- Exact answer correctness and correct cited document/page.
- Abstention on a question whose answer is absent from the corpus.
- Detected-pattern leakage into indexed/model text with masking on versus off.
- OCR recovery on the scanned marksheet, upload error handling, duplicate handling, and deletion from file and index stores.
- Latency and model availability on the actual evaluation computer.

The old results document records a small keyword/OCR smoke run from 1 December 2026. It is not evidence that the current model pipeline passed; rerun the scenarios and replace the results with observed outcomes before presenting the AI features as evaluated.

## Security and limitations

- “Local” means Ollama inference uses the local machine. This app does not provide authentication, encryption at rest, multi-user separation, or network access controls.
- Pattern detection covers only a few formats and can miss sensitive information or flag ordinary text. Masking is not comprehensive redaction.
- Masking affects indexed text and model context. The saved original PDF/image remains available on disk until deleted.
- Deletion removes the saved file and database rows, but is not forensic erasure from SSDs, backups, or filesystem history.
- Documents may contain prompt-injection text. Common instruction-override sentences are filtered from model context, source delimiters are neutralized, and numeric claims must appear in cited passages. These checks are heuristic and incomplete; small language models can still be manipulated. The app gives the model no tools or external actions.
- Similarity thresholds are heuristic, and the answer model can omit facts, misunderstand tables, or cite incorrectly. Inspect the evidence excerpts.
- OCR is best suited to clear printed English. Handwriting, poor scans, complex layouts, and tables can reduce quality.
- This is a single-user educational prototype, not a production document-management or security product. Use synthetic/redacted samples for demonstrations.

## Repository files

- `app.py` — Streamlit user interface, file processing, OCR, and RAG flow.
- `ai_engine.py` — local Ollama model-status, embedding, and chat API client.
- `core.py` — SQLite schema, FTS5 and vector retrieval, PII pattern checks/masking, and deletion.
- `requirements.txt` — Python dependencies.
- `.streamlit/config.toml` — light theme.
- `sample_data/` — fictional PDFs for the demonstration.
- `EVALUATION_GUIDE.md`, `EVALUATION_RESULTS.md` — evaluation procedure and recorded observations.
- `Major_Project_SRS.docx`, synopsis, progress report, and presentations — academic project documents; some may describe earlier plans and should not be treated as proof of current implementation.

## License

No license has been added. All rights and reuse permissions remain with the repository owner unless a license is added.
