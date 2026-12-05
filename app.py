from pathlib import Path
from uuid import uuid4
import hashlib
import io
import shutil
import subprocess
import tempfile

import streamlit as st
from pypdf import PdfReader
from PIL import Image

from ai_engine import CHAT_MODEL, EMBED_MODEL, OllamaError, embed_texts, grounded_answer, model_status
from core import (
    delete_document, find_pii_types, has_document_hash, index_document,
    init_db, list_documents, redact_sensitive_text, search_pages, store_page_embeddings,
)

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
FILES_DIR = DATA_DIR / "files"
DB_PATH = DATA_DIR / "documents.sqlite3"
MAX_BYTES = 20 * 1024 * 1024


def configure_tesseract(pytesseract):
    if not shutil.which("tesseract"):
        path = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
        if path.exists():
            pytesseract.pytesseract.tesseract_cmd = str(path)


def ocr_image(image_bytes):
    try:
        import pytesseract
    except ImportError as exc:
        raise RuntimeError("OCR needs pytesseract and the Tesseract OCR program.") from exc
    configure_tesseract(pytesseract)
    try:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        text = pytesseract.image_to_string(image, lang="eng", timeout=45)
    except Exception as exc:
        raise RuntimeError(f"OCR failed: {exc}") from exc
    if not text.strip():
        raise RuntimeError("OCR found no readable text. Try a sharper, upright scan.")
    return text


def extract_pdf(content):
    reader = PdfReader(io.BytesIO(content))
    pages = [(page.extract_text() or "") for page in reader.pages]
    scanned = [i for i, text in enumerate(pages) if not text.strip()]
    if not scanned:
        return pages
    try:
        import pytesseract
        configure_tesseract(pytesseract)
        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise RuntimeError("Scanned PDF support needs Tesseract OCR available on PATH.") from exc
    renderer = shutil.which("pdftoppm")
    if not renderer:
        raise RuntimeError("Scanned PDF support also needs Poppler pdftoppm on PATH.")
    with tempfile.TemporaryDirectory(prefix="document_ocr_") as folder:
        temp = Path(folder)
        pdf_path = temp / "upload.pdf"
        pdf_path.write_bytes(content)
        for i in scanned:
            page_number = i + 1
            prefix = temp / f"page_{page_number}"
            try:
                subprocess.run(
                    [renderer, "-f", str(page_number), "-l", str(page_number), "-r", "250",
                     "-singlefile", "-png", str(pdf_path), str(prefix)],
                    check=True, capture_output=True, timeout=60,
                )
                pages[i] = ocr_image(prefix.with_suffix(".png").read_bytes())
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"Rendering page {page_number} took too long.") from exc
            except subprocess.CalledProcessError as exc:
                detail = exc.stderr.decode(errors="replace")[:300]
                raise RuntimeError(f"Could not render scanned page {page_number}: {detail}") from exc
    return pages


def process_upload(conn, uploaded, policy, ai_status):
    raw = uploaded.getvalue()
    if len(raw) > MAX_BYTES:
        raise ValueError("File exceeds the 20 MB per-file limit.")
    digest = hashlib.sha256(raw).hexdigest()
    if has_document_hash(conn, digest):
        return "duplicate", "This exact file is already indexed."
    suffix = Path(uploaded.name).suffix.lower()
    if suffix == ".pdf":
        if not raw.startswith(b"%PDF"):
            raise ValueError("File does not have a valid PDF header.")
        with st.spinner(f"Extracting text and OCR from {uploaded.name}..."):
            pages = extract_pdf(raw)
        file_type = "PDF"
    elif suffix in {".png", ".jpg", ".jpeg"}:
        image = Image.open(io.BytesIO(raw))
        image.verify()
        pages = [ocr_image(raw)]
        file_type = "Image"
    else:
        raise ValueError("Only PDF, PNG, and JPG files are supported.")
    full_text = "\n".join(pages)
    if not full_text.strip():
        raise ValueError("No readable text was extracted.")
    pii_types = find_pii_types(full_text)
    if pii_types and policy == "Skip document":
        return "skipped", "Sensitive patterns found; the file was not stored."
    if pii_types and policy == "Mask detected patterns":
        pages = [redact_sensitive_text(text) for text in pages]

    vectors = None
    if ai_status["online"] and ai_status["embedding"]:
        try:
            vectors = embed_texts([text if text.strip() else " " for text in pages])
        except OllamaError:
            vectors = None
    stored_path = FILES_DIR / f"{uuid4().hex}{suffix}"
    stored_path.write_bytes(raw)
    try:
        index_document(
            conn, uploaded.name, str(stored_path), file_type, pages, pii_types, digest,
            vectors, EMBED_MODEL if vectors else "",
        )
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    if pii_types and policy == "Mask detected patterns":
        return "masked", "Patterns masked in indexed/model text; original file remains stored locally."
    if pii_types:
        return "warning", "Stored locally after warning: " + ", ".join(pii_types)
    if ai_status["embedding"] and not vectors:
        return "warning", "Keyword indexed; semantic embedding failed. Retry when the model is ready."
    return "success", f"Processed {uploaded.name}."


def main():
    st.set_page_config(page_title="Personal Document Intelligence", page_icon="📄", layout="wide")
    st.title("Personal Document Intelligence")
    st.write("Search across your documents, get a concise answer, and inspect its cited page evidence.")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    conn = init_db(DB_PATH)
    ai = model_status()

    with st.sidebar:
        st.header("AI model status")
        if ai["online"]:
            st.success("Ollama is running locally.")
            st.caption(f"Embedding: {EMBED_MODEL} — " + ("ready" if ai["embedding"] else "not installed"))
            st.caption(f"Answer model: {CHAT_MODEL} — " + ("ready" if ai["chat"] else "not installed"))
            if ai["models"]:
                with st.expander("Installed local models"):
                    st.write(", ".join(ai["models"]))
        else:
            st.warning("Local models unavailable; keyword search remains available.")
        if ai["online"] and ai["embedding"]:
            page_count = conn.execute("SELECT COUNT(*) FROM page_fts").fetchone()[0]
            vector_count = conn.execute("SELECT COUNT(*) FROM page_embeddings WHERE model=?", (EMBED_MODEL,)).fetchone()[0]
            missing = page_count - vector_count
            if missing > 0:
                st.caption(f"{missing} existing page(s) still need semantic embeddings.")
                if st.button("Create embeddings for existing pages"):
                    rows = conn.execute("""SELECT f.doc_id, CAST(f.page AS INTEGER) page, f.content
                        FROM page_fts f LEFT JOIN page_embeddings e
                        ON CAST(f.doc_id AS INTEGER)=e.doc_id AND CAST(f.page AS INTEGER)=e.page
                        AND e.model=? WHERE e.doc_id IS NULL""", (EMBED_MODEL,)).fetchall()
                    try:
                        with st.spinner(f"Embedding {len(rows)} existing pages locally..."):
                            for start in range(0, len(rows), 16):
                                batch = rows[start:start + 16]
                                vectors = embed_texts([row["content"] for row in batch])
                                store_page_embeddings(
                                    conn, EMBED_MODEL,
                                    [(row["doc_id"], row["page"], vector)
                                     for row, vector in zip(batch, vectors)],
                                )
                        st.success("Existing pages now have semantic embeddings.")
                        st.rerun()
                    except OllamaError as exc:
                        st.error(f"Embedding failed: {exc}")
        st.header("Add documents")
        uploads = st.file_uploader(
            "Choose PDF, PNG, or JPG files", type=["pdf", "png", "jpg", "jpeg"],
            accept_multiple_files=True, help="Select multiple files; 20 MB maximum per file.",
        )
        policy = st.radio(
            "If common sensitive patterns are found",
            ["Mask detected patterns", "Skip document", "Keep and warn"],
            help="Masking changes indexed text sent to local models. Original uploaded file remains local.",
        )
        if uploads:
            st.caption(f"{len(uploads)} selected")
        if st.button("Process selected files", type="primary", disabled=not uploads):
            for file in uploads:
                try:
                    kind, message = process_upload(conn, file, policy, ai)
                    if kind == "success":
                        st.success(message)
                    elif kind in {"warning", "masked"}:
                        st.warning(f"{file.name}: {message}")
                    elif kind == "duplicate":
                        st.info(f"{file.name}: {message}")
                    else:
                        st.warning(f"{file.name}: {message}")
                except Exception as exc:
                    st.error(f"Could not process {file.name}: {exc}")

    docs = list_documents(conn)
    st.subheader("Your local document collection")
    if docs:
        col_a, col_b = st.columns(2)
        col_a.metric("Documents", len(docs))
        col_b.metric("Pages", sum(doc["page_count"] for doc in docs))
        for doc in docs:
            with st.expander(f"{doc['original_name']} · {doc['page_count']} pages"):
                st.caption(f"{doc['file_type']} · added {doc['uploaded_at']}")
                st.write("Sensitive patterns detected: " + (doc["pii_types"] or "none"))
        with st.expander("Delete a document"):
            choices = {f"{d['original_name']} (ID {d['id']})": d["id"] for d in docs}
            selected = st.selectbox("Choose document", list(choices))
            confirm = st.checkbox("Delete its file, keyword index and semantic embeddings")
            if st.button("Delete selected document", disabled=not confirm):
                try:
                    deleted = delete_document(conn, choices[selected])
                    if deleted is None:
                        st.error("Document not found.")
                    else:
                        st.success("Stored file and indexes deleted.")
                        st.rerun()
                except OSError as exc:
                    st.error(f"Could not delete stored file; index was kept: {exc}")
    else:
        st.info("No documents yet. Add sample PDFs or documents in the sidebar.")

    st.divider()
    st.subheader("Ask your documents")
    question = st.text_input("Question", placeholder="For example: When does the policy expire?")
    if question.strip():
        try:
            query_vector = None
            if ai["online"] and ai["embedding"]:
                with st.spinner("Finding related passages by meaning and keywords..."):
                    query_vector = embed_texts([question])[0]
            results = search_pages(
                conn, question, limit=5, query_embedding=query_vector,
                embedding_model=EMBED_MODEL if query_vector else None,
            )
            similarity = max((r["semantic_score"] or 0 for r in results), default=0)
            has_semantic_results = any(r["semantic_score"] is not None for r in results)
            evidence_found = bool(results) and (
                query_vector is None
                or not has_semantic_results
                or similarity >= 0.25
            )
            if not evidence_found:
                st.info("No strong supporting evidence was found in the indexed documents.")
            else:
                if ai["online"] and ai["chat"]:
                    with st.spinner(f"Generating an evidence-based answer with {CHAT_MODEL}..."):
                        try:
                            answer = grounded_answer(question, results)
                            st.markdown("### Answer")
                            st.write(answer)
                            st.caption(f"Generated locally by {CHAT_MODEL}; check the cited evidence below.")
                        except OllamaError as exc:
                            st.warning(f"Answer generation unavailable: {exc}")
                else:
                    st.info("Answer model unavailable; showing retrieved evidence only.")
                st.markdown("### Retrieved evidence")
                for number, result in enumerate(results, 1):
                    st.markdown(f"**[S{number}] {result['filename']} · page {result['page']}**")
                    method = result["method"] + " retrieval"
                    if result["semantic_score"] is not None:
                        method += f" · cosine similarity {result['semantic_score']:.2f}"
                    st.caption(method)
                    excerpt = " ".join(result["content"].split())
                    st.write(excerpt[:900] + ("…" if len(excerpt) > 900 else ""))
        except Exception as exc:
            st.error(f"Search failed: {exc}")

    st.divider()
    st.caption(
        "Ollama inference runs on this computer. Pattern detection is limited; masking does not alter the saved original. "
        "File deletion is not forensic erasure. Use synthetic or redacted documents for demonstrations."
    )
    conn.close()


if __name__ == "__main__":
    main()
