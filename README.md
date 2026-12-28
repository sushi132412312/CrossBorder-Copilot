# CrossBorder Copilot 2.0

A local purchasing and quoting workspace for cross-border B2B operators. It combines a Chinese-language UI, bilingual inquiry parsing, local Qwen inference, a searchable handbook and deterministic pricing. VERALOOM, all 30 catalog entries and all five suppliers are demonstration data. No email, order or payment is sent.

![Supplier comparison, conversation and live quotation preview](demo-preview.png)

## Try a 60-second demo

1. Select **工厂比价**. The example requests 500 beige polyester rugs (160 × 230 cm) with a 20-day production limit. Three suppliers qualify. Factory C costs $8,600. A cheaper unit price from factory B misses the deadline, and factory D requires 1,000 units.
2. Send **按 30% 毛利率报价**. The assistant retains the SKU and quantity. With a $17.20 unit cost, the rounded unit price is $24.58 and the total is $12,290.00.
3. Select **保存报价** and then **下载 PDF**. The English document omits the supplier, purchase cost and gross margin. Review it before sharing. Saved quotes are immutable snapshots.
4. Send **改成 80 张**. Standard pricing stops and a draft asks the factory about a trial order. Ask **羊毛和涤纶有什么区别？** to inspect the source passage without replacing the order context.

## Run locally

Tested on Windows x64 with Python 3.12. The app binds to the loopback interface. It is a single-operator demo without account authentication.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe local_model.py
.\.venv\Scripts\python.exe install_search.py
.\.venv\Scripts\python.exe app.py --local --open
```

The two installers download about 1.28 GB of pinned, SHA-256-checked assets into `.local/`. The first installs Windows CPU [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13741) and [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF). The second installs [multilingual MiniLM](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2). Local use needs no API key.

- After setup, double-click `Start-Demo.cmd` to open the app on an available port. The CLI defaults to http://127.0.0.1:8765/. Stop it with Ctrl+C.
- For a lighter setup, skip both installers, install the Python requirements and run `python app.py --open` with the virtual environment activated. The app uses explicit rules and keyword retrieval when model files are absent. MiniLM can be installed independently.
- The first visit creates one example comparison using rules. Send a message to run the selected model. Expand **调用记录** to see route decisions, validation, durations and reported token counts.
- With an external compatible Chat Completions endpoint, configure `COPILOT_BASE_URL`, `COPILOT_MODEL` and `COPILOT_API_KEY` in the server environment. Omit `--local` and explicitly select the provider in the UI. The endpoint must support structured JSON output and forced tool calls. This optional path has not been live-tested. It sends inquiry text and possibly handbook excerpts to that service. Use synthetic data only.

## Architecture

```mermaid
flowchart TD
    Web[Browser workspace] --> API[Python API]
    API --> State[SQLite thread and structured state]
    State --> Router[Qwen action choice with explicit intent checks]
    Router --> Search[Catalog lookup and follow-up]
    Router --> Compare[Supplier eligibility and ranking]
    Router --> Pricing[Decimal price and tiers]
    Router --> KB[MiniLM and keyword retrieval]
    KB --> Cite[Evidence selection and verbatim citation]
    Search --> Compare
    Compare --> Pricing
    Pricing --> Preview[Preview and English drafts]
    Preview --> Snapshot[Revalidate and save snapshot]
    Snapshot --> PDF[Buyer PDF]
```

| Module | Responsibility |
| --- | --- |
| `agent.py`, `copilot.py` | Constrained action selection, field extraction, conflict checks, follow-ups and trace. Each failed model stage can retry once before falling back to rules. |
| `knowledge.py`, `data/knowledge.md` | Eight citable sections. Mean-pooled, normalized ONNX embeddings with cosine search and keyword boosts return up to three candidates. In model mode Qwen selects a passage ID or abstains. The app renders the exact text and source. |
| `business.py` | Filter by MOQ and production deadline, rank eligible offers by cost, then production days. Recalculate quantity tiers at 500 and 1,000 units. |
| `storage.py` | SQLite catalog, versioned thread state, turn history and quotation snapshots. Catalog edits do not change saved quotes. |
| `quotation.py` | Single-page customer-facing English PDF with a seven-day validity period. |
| `app.py`, `index.html`, `app.js`, `style.css` | Local API, responsive workbench, editable product catalog, supplier comparison, history and knowledge search. |

### Data and pricing

The demo stores conversation text and quotes locally in `.local/workspace.sqlite3`. Initial catalog rows come from `data/products.json`. Use **商品目录** to change cost or MOQ after the first launch. A blank cost blocks pricing. Supplier settings live in `data/suppliers.json`.

The effective MOQ is the larger of the product and factory thresholds. Apply the factory multiplier and one volume discount to the base cost, round the resulting cost to cents, then round **up** the unit price `cost / (1 - margin)` to cents before multiplying by quantity. No freight, insurance, duty or tax is included. Production days exclude transit. The app assumes the cheapest eligible supplier unless the operator selects another. A preview edit must be synced to the conversation to update its draft. Save rechecks the cost and price.

### API

- `POST /api/chat` accepts `{"message":"DEMO-01 500 张，20 天内比价","use_model":true}`. Send the returned `thread` with follow-up messages. `GET /api/threads/{id}` replays the conversation.
- `GET /api/init` supplies workspace data. `POST /api/product` updates a catalog record. `POST /api/search` retrieves passages.
- `POST /api/preview` calculates a sheet. `POST /api/quotes` validates the expected price and cost and saves it. `GET /api/quotes/{id}.pdf` exports the snapshot.
- `POST /chat` and `evaluate.py` remain available for the V1 stateless baseline using seed costs. The V2 workbench uses the SQLite catalog and supplier pricing instead.

## Verification

With the virtual environment activated, run these checks from the project root. The model evaluation starts its own server and uses a temporary database.

```sh
python -m unittest discover -s tests -v
python evaluate_v2.py
python evaluate_v2.py --local
```

All 30 regression tests passed locally, including retry limits, price boundaries, context isolation, snapshot immutability and customer PDF checks. A separate CPU run produced these results on nine fixed development scenarios:

| Scenario group | Rules + MiniLM | Qwen + rules + MiniLM |
| --- | ---: | ---: |
| Supplier selection, margin update and trial order | 3/3 | 3/3 |
| Material citation and unsupported certification | 2/2 | 2/2 |
| Missing cost, product change and follow-up | 3/3 | 3/3 |
| Dimensions phrased as “160 cm wide and 230 cm long” | 0/1 | 1/1 |
| **Total** | **8/9** | **9/9** |

The first eight prompts form one conversation. The last starts a fresh thread. The model run checks for actual token usage and rejects rule-only fallback. Explicit business rules may still override an intent prediction. These examples were used during development and cannot estimate accuracy on new customers.

## Scope

One rug specification per conversation turn. The small language model can misclassify unfamiliar terms. Rules constrain recognized colors, materials, amounts and dimensions. The handbook is an illustrative internal policy guide, not a source of verified factory specifications. Check all details before acting. The system does not autonomously send messages, place orders, promise delivery, or collect payments.
