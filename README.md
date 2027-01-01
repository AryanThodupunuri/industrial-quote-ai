# IndustrialQuote AI | MVP


https://github.com/user-attachments/assets/88082aa6-908a-48b2-a5b0-31700a65ff64


A quoting assistant for industrial distributors. AI reads the customer's request, fixed rules handle matching and pricing, and a person signs off on every quote.

All the catalog data, prices and stock levels here are **synthetic**.

## Problem Statement

Quote requests usually arrive as ordinary, free-form text. Someone has to work out what the customer needs, dig through supplier catalogs, check that the parts are compatible and in stock, work out the margin and write up the quote.

That takes time, and mistakes are expensive. An 8.8 carbon steel bolt can look a lot like an A4-80 stainless one on paper, but it isn't a substitute.

## Product Overview

`RFQ → extraction → validation → matching → supplier selection → pricing → draft → human approval`

There are four pages: **Dashboard**, **New RFQ**, **Supplier comparison** and **Quote review**. The app never sends emails or places orders.

## System Architecture

```mermaid
flowchart LR
  UI[Streamlit app.py] --> WF[workflow.py]
  WF --> EX[extraction.py]
  EX -->|live mode| OAI[(OpenAI API)]
  EX -->|offline mode| S[(sample_rfqs.json)]
  WF --> M[matching.py]
  WF --> P[pricing.py]
  WF --> A[audit.py]
  WF --> DB[(SQLite via SQLAlchemy)]
  CSV[Supplier CSVs] --> I[ingestion.py] --> DB
  EX -.validates.-> SC[schemas.py]
```

Every change the UI makes goes through `workflow.py`. That means we could later put FastAPI in front of it and swap in a React frontend.

**Built with:** Python 3.11+ (tested on 3.12), Streamlit, SQLite, SQLAlchemy 2, Pydantic 2, the OpenAI Responses API with structured outputs, RapidFuzz, pandas, pytest and python-dotenv.

## Installation and Setup

```bash
python3.12 -m venv .venv          # or: uv venv --python 3.12 .venv
source .venv/bin/activate
pip install -r requirements.txt   # or: uv pip install -r requirements.txt
cp .env.example .env              # add OPENAI_API_KEY for live extraction
python scripts/seed_database.py   # safe to run more than once
streamlit run app.py
```

Open http://localhost:8501. Authentication has not been implemented, so the server only listens on localhost.

The catalogs are already in `data/`. To rebuild them, run `python scripts/generate_catalogs.py` (seeded and produces consistent data). To rebuild the sample requests, run `python scripts/build_samples.py`.

## Offline Demonstration Mode 

No API key is required for offline demonstration mode. It replays manually prepared extractions for the bundled sample requests.

No AI is involved in this mode. The application explicitly indicates this on screen and does not accept arbitrary text.

## Example RFQs

- "Hi, we need 200 stainless steel M10 x 50mm A4-80 hex bolts and 100 SKF 6205-2RS bearings. Please provide pricing and availability."
- "Please quote 500 pcs M10x50 grade 8.8 carbon steel hex bolts, zinc plated."
- "Please price 200 stainless M10 x 50mm hex bolts." (The grade is missing, so this one gets flagged for review.)

## Product Matching and Compatibility

1. Look for an exact manufacturer part number (ignoring punctuation and case).
2. Filter by product category.
3. Run hard compatibility checks: product type, brand, material, grade, dimensions, pitch, standard, finish, seal type, clearance and bearing series. Any conflict means **Incompatible**.
4. Without an exact part number, every safety-critical detail for that product type has to be stated. If something can't be verified, it **Requires review**.
5. Compare keywords and fuzzy text similarity with RapidFuzz. This is worth at most 20 points of the score.
6. Rank by status first, then score, stock, cost and lead time.

| Status | What it means | Can you select it? |
|---|---|---|
| Exact match | Part number and stated specs check out | Yes |
| Compatible candidate | All stated and critical specs check out | Yes |
| Requires review | Something can't be verified | Only with a written note |
| Incompatible | There's a hard conflict | No |

## Engineering Design Decisions

- **Money is handled as `Decimal`** and stored as text, because SQLite has no exact decimal type. Unit price is `cost / (1 - margin)`, rounded **up** to the cent so the margin never drops below target.
- **The AI can't set prices or stock.** Those fields don't exist in what it's allowed to return.
- **Customer text isn't trusted.** It's sent to the model as JSON data, separate from the instructions. If an extracted brand, part number, grade, standard, clearance, dimension, quantity or stainless claim has no basis in the original text, it's thrown out. This lowers the risk but doesn't remove it.
- **Approval re-prices from the latest catalog data.** Unresolved lines, short stock and minimum order violations block it. If anything has changed, you have to approve again.
- **The downloaded CSV is safe to share.** It leaves out supplier cost and margin, and escapes spreadsheet formulas.
- **Re-importing is safe.** Products are keyed on `(supplier_id, sku)`, and bad rows are reported and skipped.

## Testing and Evaluation

```bash
pytest                      # 52 tests, no network or API key needed
python scripts/evaluate.py  # writes data/evaluation_results.json
```

## Benchmark Results

This is a **synthetic-data benchmark**: 24 RFQs, 27 line items and 300 products, run with Python 3.12.14 on macOS arm64.

| Metric | Result |
|---|---|
| Top-1 matching accuracy | 21/21 (100%) |
| Top-3 matching recall | 100% (mean over 21 lines) |
| Incompatible product rejection | 160/160 (100%) |
| Lines correctly held back for review | 6/6 |
| Matching time per line | mean 4.13 ms, p95 8.05 ms (varies by run) |

## Evaluation Methodology and Limitations

- The same author wrote the catalogs, the test cases and the matcher.
- The first run only rejected 154/160, because bearings with the wrong seal type were marked "Requires review". The matcher was then fixed against these same cases, so treat this as a regression suite rather than a held-out test.
- Top-k only counts verified candidates. Recall@3 is divided by `min(3, relevant)`.
- It tests matching using hand-written extractions. **How accurate the AI extraction is hasn't been measured.**

## Implementation Status

Everything described above is implemented.

### Current Limitations

- Live OpenAI extraction hasn't worked against the real API yet. The automated tests use a fake client, and the first real attempts were turned away with a rate limit error (HTTP 429). Also check that your account can use the model in `OPENAI_MODEL`.
- If the AI misses a requirement completely, nothing will catch it. Compare each line against the original text shown with it.
- Text input only. It can't read emails, PDFs or Excel files.
- No logins or roles. Reviewers and approvers just type their names.
- The rules for terminology, materials and equivalent standards (such as ISO 4017 and DIN 933) are small hand-made tables. An engineer should review them before real use.
- Each line comes from one supplier, with no split orders. Stock isn't reserved.
- No tax, freight, discounts, currencies or price breaks. Lead times are in calendar days.
- No database migrations. The audit log is only append-only by convention, so it isn't tamper-proof.
- The UI flow is tested headlessly. `scripts/screenshots.py` (needs Playwright and Chrome) checks for page errors and sideways scrolling and saves screenshots, but the visual design still needs a human eye.

### Future Development

PDF and email intake, FastAPI and React, PostgreSQL with Alembic, logins, a held-out evaluation set that includes live extraction, splitting orders across suppliers and customer-specific pricing.
