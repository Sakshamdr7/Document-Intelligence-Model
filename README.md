# Personal Document Intelligence

A local, privacy-oriented prototype for extracting text from personal documents and finding relevant passages with document and page references. The application runs in a browser through Streamlit on the user's computer.

> **Scope:** This is a document extraction and keyword-retrieval project. It does not use a generative AI model, semantic embeddings, or an external AI API. The word “intelligence” describes the document workflow; it is not a claim that this prototype understands documents like a language model.

## The problem it addresses

Finding a fact in a folder of PDFs can mean opening each file and scanning its pages manually. Scanned pages add another obstacle because they contain page images rather than selectable text. This prototype brings basic text extraction, OCR, local indexing, search, and page-level evidence into one small application.

It is designed as a demonstrable student prototype. It is not a replacement for a secure document-management service or for general-purpose AI assistants.

## What it can do

- Upload multiple PDF, PNG, and JPG files in one batch (maximum 20 MB per file).
- Extract selectable text directly from PDFs.
- Use Tesseract OCR for scanned PDF pages and image files.
- Keep document metadata, uploaded files, and searchable text locally.
- Search indexed page text and show matching document names, page numbers, and excerpts.
- Detect common Aadhaar-like, PAN-like, email, and Indian phone-number patterns. The user can choose to skip a document when a pattern is found.
- Detect an exact duplicate upload using a SHA-256 file hash.
- Report per-file upload failures so one bad file does not stop an entire batch.
- Delete a stored document and its indexed text after a confirmation step.
- Use a light interface theme.

## How the application works

1. **Upload and validate.** The app checks the file type, basic PDF signature or image validity, 20 MB size limit, and SHA-256 duplicate hash.
2. **Extract text.** For PDFs it first tries selectable text page by page. If a page has no selectable text, Poppler renders that page and Tesseract reads its English text. Images go directly through Tesseract.
3. **Check patterns.** Regular expressions look for the listed identifier and contact patterns. These checks are approximate; they do not establish whether a document is safe or whether every personal detail was detected.
4. **Store and index.** Accepted files are saved under a generated filename in the local `data/files/` folder. SQLite stores document metadata and an FTS5 index of non-empty page text. Original page numbers are kept with the indexed text.
5. **Search.** Search words are normalized to letters and digits, a small stop-word list is removed, and up to 12 distinct terms are joined with OR. SQLite FTS5 ranks matching pages and returns up to five results.
6. **Show evidence.** The interface displays the source document, page, and excerpt for each matching result. It does not compose a generated answer.
7. **Delete.** The app removes the stored file first and then deletes its metadata and full-text index rows. If file removal fails, it reports the error and keeps the database/index rows.

## Technology

| Part | Technology | Role |
|---|---|---|
| User interface | Streamlit | Local browser-based application |
| PDF text extraction | pypdf | Reads selectable PDF text |
| Image handling | Pillow | Opens and validates uploaded images |
| OCR interface | pytesseract | Calls the installed Tesseract OCR engine |
| Scanned PDF rendering | Poppler `pdftoppm` | Converts scanned pages to images for OCR |
| Metadata and retrieval | SQLite and FTS5 | Stores metadata and performs lexical full-text search |
| Duplicate detection | Python `hashlib` SHA-256 | Identifies exact byte-for-byte duplicate files |

### What “AI” means in this implementation

There is no chat model or generative answer model running. Tesseract is the OCR engine; it recognizes printed characters in images. SQLite FTS5 is lexical keyword retrieval. Neither component reasons about meaning or follows user questions semantically. An honest description is **a local document OCR and evidence-search prototype**, not a complete LLM-based RAG system.

## Setup on Windows

### Requirements

- Python 3.10 or newer
- Tesseract OCR with English language data
- Poppler for Windows, with the folder containing `pdftoppm.exe` added to `PATH`
- The Python packages listed in `requirements.txt`

### Run

From PowerShell in the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

Open the localhost URL printed by Streamlit. If Tesseract or Poppler was installed while PowerShell was already open, open a new terminal before starting the app so the updated `PATH` is available.

## Demonstration and evaluation

The repository's evaluation guide uses fictional PDFs: selectable-text policy and invoice samples, an image-only marksheet, and a synthetic identifier-pattern sample. The recorded smoke run found the expected evidence for 7 of 7 answerable queries within the top five results, returned no evidence for one unsupported query, read the expected GPA and mark from the scanned sample, and passed the sample PII-skip, duplicate, and deletion checks.

These results come from a tiny hand-prepared synthetic set. They are a functional demonstration, not a statistically reliable measure of accuracy, semantic understanding, OCR quality across varied scans, security, or real-world usefulness. The samples contain no real personal information.

## Privacy and security limits

- Processing is intended to remain on the local machine; the app makes no external AI/API calls.
- The prototype has no user authentication, access control, or encryption at rest.
- Pattern detection is not a comprehensive personal-data detector.
- File deletion and database-row deletion are not a guarantee of forensic or secure erasure from storage media, backups, or database remnants.
- Do not use real identity, health, financial, or other sensitive documents with this prototype. Use synthetic or redacted samples.

## Known limitations

- Search is lexical. A query must share words with the extracted text; synonyms and paraphrases may not match.
- Search results provide evidence excerpts rather than synthesized answers.
- OCR is intended for clear printed English. Handwriting, skew, low resolution, unusual fonts, and complex tables can reduce accuracy.
- Pattern checks can produce false positives and false negatives.
- The smoke evaluation is small and not independently annotated.
- The app has not been designed or assessed as a multi-user or production deployment.

## Possible future work

If time and evaluation requirements allow, future iterations could add a larger labeled evaluation set, semantic retrieval, an optional locally run answer model with strict evidence citations, OCR confidence and correction support, and stronger access control and storage protection. Those features are not present in this version and would need their own testing and security review.

## Project files

- `app.py` — Streamlit interface, upload handling, text extraction, OCR, and result display.
- `core.py` — SQLite schema, FTS5 indexing/search, pattern checks, duplicate lookup, and deletion logic.
- `requirements.txt` — Python package dependencies.
- `.streamlit/config.toml` — Light theme configuration.
- `sample_data/` — Fictional demonstration PDFs.
- `EVALUATION_GUIDE.md` and `EVALUATION_RESULTS.md` — Reproducible demo steps and the observed small smoke-test results.

## License

No license has been added. All rights and reuse permissions remain with the repository owner unless a license is added.
