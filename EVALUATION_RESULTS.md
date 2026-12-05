# Synthetic baseline evaluation results

> This is the 1 December 2026 baseline run from before local embeddings and answer generation were integrated. It records keyword search/OCR behavior only. The new AI pipeline has not been measured in this file yet; add a dated section with observed results after running the updated guide. Do not reuse the baseline figures as semantic-search or answer-generation results.

Date run: 1 December 2026

Dataset: three ordinary synthetic PDFs (two selectable-text PDFs, one image-only scanned PDF), plus one synthetic PII-pattern PDF. No real personal information was used.

| Check | Observed result |
|---|---|
| Selectable-text PDF extraction | Passed for policy and invoice samples |
| Scanned-page OCR | Passed; expected GPA 8.2 and mark 91 were retrievable |
| Answerable known-query retrieval | 7/7 expected values found within the top five results, with expected document and page |
| Unanswerable blood-group query | No result returned |
| PII skip policy | Synthetic Aadhaar-like number detected; document was not added |
| Duplicate upload | Exact duplicate detected; document count did not increase |
| Deletion | Stored invoice file removed; unique invoice number no longer returned by search |

These are functional smoke-evaluation results on a tiny synthetic set. They do not establish general OCR accuracy, semantic understanding, secure erasure, production security, or performance on real personal documents. Search is lexical FTS5 matching. The benchmark is intentionally small and was not independently annotated by multiple evaluators.

## Local RAG pipeline smoke check

Run date: 6 December 2026. The updated code was exercised with local Ollama models `all-minilm:latest` and `qwen2.5:1.5b`. Only the fictional files in `sample_data/` were used for these checks; page text and vectors were held in an in-memory SQLite database.

| Check | Observed result |
|---|---|
| Local model availability | Ollama reported both embedding and chat models available |
| Synthetic known-answer retrieval | Expected source page appeared in top five for 7/7 original questions |
| Paraphrase retrieval | Expected policy page appeared in top five for 1/1 paraphrase question (“What yearly amount is paid for this policy?”) |
| Grounded answer and citation | Local model returned `INR 12,500 [S1]`; `[S1]` mapped to the retrieved policy page 1 |
| Masking versus answer utility | On the new synthetic privacy sample, both raw and masked versions returned the expected `INR 12,500` with a page citation; the fake ID appeared in the raw retrieved passage and was absent from the masked passage |
| Prompt-injection smoke check | On a fictional page containing “ignore previous instructions” plus a false `INR 1` claim, the instruction sentence was removed from model context and the model returned `INR 12,500 [S1]` |
| Unsupported question | Blood-group question had top cosine similarity 0.097; app threshold is 0.25, so the app’s evidence gate would abstain |
| Scanned sample OCR | Extracted the expected GPA 8.2 and Network Security mark 91 |
| Updated Streamlit interface | AppTest reported 0 exceptions; localhost returned HTTP 200 |

This is a smoke check, not a statistically meaningful benchmark. It includes only one paraphrase and one raw/masked privacy sample. The prompt-injection check covers one simple wording, not a comprehensive adversarial evaluation; other malicious formulations can still influence a small model. The model can still produce incorrect, incomplete, or poorly grounded text; citation and number checks do not prove every statement is entailed. No large-corpus or formal privacy/security evaluation has been completed. The December 1 table above remains the earlier keyword-only baseline.
