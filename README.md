# CrossBorder Copilot 3.3.0

A local B2B workspace for sourcing rugs, negotiating prices and following up with buyers. The Chinese UI supports bilingual inquiries, local Qwen inference, cited handbook search and deterministic pricing. VERALOOM, all 30 products, five suppliers, 200 starter accounts and 1,000 historical sales are synthetic. No email, order or payment is sent.

## Try a procurement task in 3.3

Start with [Run locally](#run-locally). Upgrading from 3.2 only requires restarting the app. Existing SQLite workspaces gain two new tables. Use **采购任务** for a combined quotation and **询盘工作台** for a single-product conversation.

![A two-product CIF quotation with a live step trace, source selection and an operator confirmation](tasks-preview.png)

1. Choose **多款合并报价 → 执行采购任务**. The default example requests 500 DEMO-01 rugs and 300 DEMO-02 rugs, with a 20-day production limit and a 25% target gross margin, CIF Los Angeles.
2. Expand the candidates to check unit costs and exclusion reasons. With seed costs, the goods cost USD 16,538. Packing adds USD 400, origin handling USD 100, freight USD 1,920 and insurance USD 50. The total cost is **USD 19,008**. Per-rug sales prices of USD 27.05 and USD 39.40 produce a combined quote of **USD 25,345** and gross profit of **USD 6,337**.
3. Review the English draft. **确认报价并生成 PDF** recalculates the quotation in a transaction, checks the stored preview and enables a buyer PDF. Find the immutable copy under **报价记录**. Task quotations use VT numbers and stay outside the single-product CRM and sales ledger.
4. Try **按时到港**. If the customer allows any freight-inclusive method, the workflow checks ocean first and can try air when ocean misses the deadline. Explicit CIF requests stay on ocean. Missing data or infeasible items stop the entire quote for clarification.

### Approved supplier prices

Import the synthetic PDF below. Under **文档中心 → 供应商报价 → 报价审核与历史价格**, filter for Oak Mills, inspect the source, record a demonstration expiry and review note, then select **核实并启用**. Choose **采购任务 → 已核实报价**. With only Oak approved, 500 DEMO-01 rugs cost USD 8,800 and a 25% target yields USD 23.47 each before freight. Approval is an operator action in a simulation. It does not establish real factory terms.

- The document center previews the latest import per supplier and SKU, including unverified records. Procurement tasks can compare the five simulated factories, approved PDF records or both. A new approval for the same supplier and SKU supersedes the previous approval. Expired and disabled records cannot enter new task quotes. Historical records remain inspectable. The buyer validity date is capped by the earliest selected supplier expiry or seven days, whichever comes first.
- Each task accepts up to eight distinct SKUs. Put the SKU before its quantity and units. All rows share a deadline, route and margin (25% default). Shipment charges are allocated by quantity and reconciled to the cent. Prices round up to cents. A target buyer price is supported for one item. Verify scope and quantities in the preview.
- The planner uses bounded Python steps. Qwen can suggest price or speed priority, with explicit preferences taking precedence. The model call retries once before using rules. Source and transport constraints determine which tools run. Only the allowed alternate shipping method can be tried automatically. Model output cannot set costs or confirm a quote.
- Supplier lookups such as **查文档 DEMO-01 Oak Mills 的报价** use structured supplier and SKU filters before vector retrieval. A missing supplier should produce an abstention. General handbook and reference searches retain local lexical and optional MiniLM retrieval. The inquiry extractor distinguishes a buyer target such as USD 25 per rug from the order quantity and carries supported trade and shipping conditions forward.

## Try the document center in 3.2

Returning users should reinstall [requirements.txt](requirements.txt) in their virtual environment and restart the app. Existing workspace data is retained. For a new installation, see [Run locally](#run-locally).

![Document center comparing three synthetic supplier quotes for 500 rugs within 20 production days](documents-preview.png)

1. Open **文档中心 → 供应商报价 → 预览示例**. The [sample quotation](data/supplier-example.pdf) contains three synthetic offers for DEMO-01. Expand the extracts to verify each price, MOQ and production time. The third price is 48.9% below the seed cost, so it starts unchecked. To reproduce the screenshot, review and select all three, then choose **确认导入**.
2. With 500 rugs and a 20-day limit, Oak Mills qualifies at **USD 8,800**. Lake Textiles needs 24 days and Cedar Loom requires 600 rugs. Change the limit to 25 and click **重新比价**. Lake Textiles now qualifies at **USD 8,400**, a USD 400 saving on goods alone. These preliminary comparisons do not change catalog prices.
3. Open **商品导入** and preview the [Excel template](data/catalog-template.xlsx). Confirm the rows, then look up DEMO-31 in **商品目录** or ask for a quote in **询盘工作台**. Re-uploading the same spreadsheet reports existing SKUs and preserves the catalog.
4. Use **知识资料** to select text passages from a PDF. Find them in **知识库** or ask **查文档 Oak Mills** in chat. The source shows a filename and page or worksheet row. Search also includes confirmed product and offer records. Check the import date before using a historical value.
5. In **询盘邮件**, choose **填入示例 → 提取询盘**. The example requests 80 beige polyester rugs in 160 × 230 cm and asks about MOQ, unit price and lead time. Review missing fields. The handoff fills a new chat draft with the product, quantity and questions. The email address stays out of the draft.

### Supported documents and review rules

- Upload one trusted demo file at a time, up to 3 MiB. Extraction uses local parsers and explicit field rules. Preview makes no database changes. Confirmation reparses the input and checks the preview against current data inside a transaction. SQLite stores selected records, extracted text and provenance. The app does not archive uploaded binaries.
- **Excel** accepts a single visible XLSX sheet with up to 500 products and the template headers in the first ten rows. Use a letter prefix, hyphen and digits for each SKU. Colors are beige, grey and blue. Materials are polyester, wool and cotton. Enter positive whole centimeters, whole MOQs and USD costs with up to two decimals. Paste values only. Invalid rows and duplicates are blocked. Use the catalog editor for existing items.
- **PDF** accepts text layers up to 30 pages, 12,000 characters per page and 150 records per upload. Scans need external OCR first. Encrypted files are unsupported. Use one supplier per page, with labels such as `Supplier: Oak Mills`, `SKU: DEMO-01`, `Unit price: USD 17.60 / pc`, `MOQ: 100 pcs` and `Lead time: 18 days` on separate lines. A simple table with the columns `SKU | Unit Price (USD) | MOQ | Lead time (days)` in that order also works. Other layouts may require reformatting.
- **Comparison** uses the last imported offer per supplier and SKU, checks quantity and production time, then sorts eligible offers by goods value and days. Missing benchmarks and price differences of at least 30% require manual selection. Verify validity dates, currency, freight, tax and terms independently.
- **Retrieval** splits reference PDFs into 600-character passages within each page. New records are searchable immediately, with local embeddings computed on the next search if installed. If any retrieved evidence comes from an import, the agent displays a direct extract and skips language-model passage selection. A configured external model may still receive the chat question. Use synthetic data only.

![Local sales dashboard with simulated sales, profit, market rankings and follow-up tasks](dashboard-preview.png)

## Try a freight quote in 3.1

Open **询盘工作台** and click **含运费报价**. The example asks for 500 DEMO-01 rugs, production within 20 days, shipment to Los Angeles and a buyer price of USD 25 per rug. Choose **查看物流与成本明细** to compare freight scenarios. You can also open **物流测算** directly.

![Freight simulation with supplier costs, shipping, FX and margin floors](freight-preview.png)

| Illustrative CIF Los Angeles calculation | USD |
| --- | ---: |
| Goods from the cheapest eligible supplier | 8,600.00 |
| Packing at 0.50 per rug | 250.00 |
| Origin handling per shipment | 100.00 |
| Freight at 2.40 per rug | 1,200.00 |
| Illustrative insurance per shipment | 50.00 |
| **Total seller cost** | **10,200.00** |
| Revenue at the buyer's price | 12,500.00 |
| Gross profit at the buyer's price | 2,300.00 |

At USD 25 the simulated gross margin is **18.40%**. The 25% target requires **USD 27.20** per rug. The save button shows the higher of the target floor and the buyer price. Saving the CIF counteroffer gives USD 13,600 in revenue and USD 3,400 in gross profit **only after** the operator confirms a simulated sale. The buyer PDF describes freight coverage and excludes internal costs.

All rates, costs, production times and transit days are editable examples or synthetic catalog values. The three routes start in Shanghai and serve Los Angeles, Hamburg and Tokyo. The calculator uses per-rug freight plus shipment-level charges. Currency conversion uses an editable CNY, EUR or GBP rate per USD. The ledger and PDF remain in USD. No exchange feed, customs calculation or carrier booking is connected.

The simulation compares FOB Shanghai (buyer-arranged freight), CIF to a named seaport (freight and insurance included) and a separate air estimate to an airport (freight included, insurance excluded). Import duties, taxes, destination handling and last-mile delivery are excluded. Production plus transit estimates time to port or airport only. Confirm route, rates, coverage and delivery terms with the parties before use. See the [ICC Academy overview of CIF](https://academy.iccwbo.org/incoterms/article/incoterms-2020-cip-or-cif/).

### Commercial safeguards

- Separate fiber percentages, deposits and target margins. Ask for clarification on ambiguous percentages. Require a margin target when a discount or markup is supplied.
- Preserve fastest-supplier preference across quantity changes. Exclude forbidden quantity or deadline changes from negotiation options before model selection.
- Distinguish production, transit and arrival windows. Ask for a destination on unrecognized routes. Door delivery requires separate verification.
- Sales totals, units sold and repeat-buyer rate have distinct answers. Repeat-buyer rate divides customers with at least two purchases by all purchasing customers within the selected period and market. An empty period has no rate.

## Earlier improvements in 3.0.1

- Ask for the fastest supplier to rank eligible factories by production time. Standard comparisons still rank by cost.
- Parse English width and length descriptions and quantities such as 1,000 units. Check buyer messages against the selected SKU, specifications, quantity and production window before quoting. Flag area-based prices for review.
- Rank results by the requested metric, including gross profit or gross margin. Flag recognized markets outside the demo and unsupported time periods. Clear stale results when filters change.
- Expand regression coverage to 58 tests, including simultaneous sale confirmations and a full catalog pricing grid.

## Try a 90-second negotiation

1. Open **客户管理**, add a fictional buyer and click **新建议价**. With the original catalog, the example is 500 DEMO-01 rugs at $22 each, a 20-day production limit and a 25% minimum gross margin.
2. Compare the three options. The original terms cost $17.20 per unit, so $22 yields 21.82% margin. Counter at $22.94, extend production to 25 days to hit 25% at $22, or offer the same price for 1,000 units within 20 days. Changes require buyer approval.
3. Review **英文回复草稿** on the 25-day option, then click **另存为报价**. The new quote leaves sales unchanged. Open the linked buyer and confirm **记录模拟成交**. The dashboard gains one simulated sale, $11,000 in revenue and $2,750 in gross profit. An expired quote or one already counted cannot be recorded again.
4. In **数据助手**, ask **近3个月哪个国家销售额最高？** or **哪些客户值得优先跟进复购？**. Check the displayed period and market, then open a customer from the ranking. In **商品文案**, generate a wholesale or retail English draft from the catalog.

## Compare suppliers and export a quote

![Supplier comparison, conversation and live quotation preview](demo-preview.png)

1. Open **询盘工作台** and select **工厂比价**. The example requests 500 beige polyester rugs (160 × 230 cm) with a 20-day production limit. Three suppliers qualify. Factory C costs $8,600. A cheaper unit price from factory B misses the deadline, and factory D requires 1,000 units.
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
- With an external compatible Chat Completions endpoint, configure `COPILOT_BASE_URL`, `COPILOT_MODEL` and `COPILOT_API_KEY` in the server environment. Omit `--local` and explicitly select the provider in the UI. The endpoint must support structured JSON output and forced tool calls. This optional path has not been live-tested. It may send inquiry text, handbook excerpts, buyer messages, report questions and listing briefs to that service. Use synthetic data only.

## Architecture

```mermaid
flowchart TD
    Web[Browser workspace] --> API[Python API]
    API --> Parse[Local XLSX and PDF readers]
    Parse --> Review[Select records and revalidate]
    Review --> Imports[SQLite imports and source locations]
    Imports --> KB
    Imports --> Search
    Imports --> Offers[Preliminary supplier comparison]
    Offers --> ReviewPrice[Manual verification and expiry check]
    ReviewPrice --> Task[Procurement plan and ranked sources]
    API --> Task
    Task --> Batch[Consolidated freight and margin checks]
    Batch --> Recheck[Review draft and revalidate snapshot]
    Recheck --> PDF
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
    Preview --> Freight[Freight, time windows and FX]
    Freight --> Snapshot
    Snapshot --> PDF[Buyer PDF]
    Preview --> Negotiation[Compare counteroffer options]
    Negotiation --> Snapshot
    Snapshot --> CRM[Link a buyer and record follow-ups]
    CRM --> Confirm[Operator confirms a simulated sale]
    Confirm --> Ledger[SQLite sales ledger in cents]
    API --> Reports[Constrained report selection]
    Reports --> Read[Read-only queries]
    Ledger --> Read
    Read --> Dashboard[Sales dashboard and customer rankings]
```

| Module | Responsibility |
| --- | --- |
| `sourcing.py`, `tasks.js`, `tasks.css` | Bounded tool execution, streamed trace, comparison, consolidated pricing, review and history. |
| `evaluate_v33.py`, `data/benchmark.json` | Reproducible synthetic evaluation and the release measurements shown in the UI. |
| `agent.py`, `copilot.py` | Constrained action selection, field extraction, conflict checks, follow-ups and trace. Each failed model stage can retry once before falling back to rules. |
| `document_readers.py`, `documents.py`, `documents.js` | Local parsing, preview, selective import, source tracking, inquiry extraction and comparison. |
| `knowledge.py`, `data/knowledge.md` | Eight handbook sections plus imports. Normalized ONNX embeddings, keyword boosts and exact SKU matches return up to three candidates. Qwen can select a handbook passage or abstain. |
| `business.py` | Filter by MOQ and production deadline, rank eligible offers by cost, then production days. An explicit fastest-supplier request prioritizes production time, breaking ties by cost. Recalculate quantity tiers at 500 and 1,000 units. |
| `storage.py` | SQLite catalog, versioned thread state, turn history and quotation snapshots. Catalog edits do not change saved quotes. |
| `quotation.py` | Single-page customer-facing English PDF with a seven-day validity period. |
| `selling.py` | Compare counteroffers against eligible suppliers, recheck negotiated snapshots and render catalog-based listing drafts. Qwen can prioritize a strategy or title attribute. |
| `crm.py` | Account stages, due dates, activity log, follow-up drafts, quote ownership and simulated sales. |
| `terms.py` | Resolve common Chinese and English commercial terms and locked constraints. |
| `logistics.py`, `freight.js` | Compare simulated shipping options, display USD and converted costs, revalidate terms and save a quote. |
| `insights.py` | Nine predefined reports with bound parameters on a read-only connection. Model output can select a report but cannot supply SQL. |
| `sales.js`, `sales.css` | Dashboard, customer profiles, negotiation, report tables and listing editor. |
| `app.py`, `index.html`, `app.js`, `style.css` | Local API, responsive workbench, editable product catalog, supplier comparison, history and knowledge search. |

### Data and pricing

The demo stores conversation text and quotes locally in `.local/workspace.sqlite3`. Initial catalog rows come from `data/products.json`. Use **商品目录** to change cost or MOQ after the first launch. A blank cost blocks pricing. Supplier settings live in `data/suppliers.json`.

The effective MOQ is the larger of the product and factory thresholds. Apply the factory multiplier and one volume discount to the base cost, round the resulting cost to cents, then round **up** the unit price `cost / (1 - margin)` to cents before multiplying by quantity. Standard goods-only quotes exclude freight, insurance, duty and tax. The freight calculator separately applies the charges described above. Production days exclude transit. The app assumes the cheapest eligible supplier unless the operator selects another. A preview edit must be synced to the conversation to update its draft. Save rechecks the cost and price.

### Sales metrics

On the first V3 launch, the app adds CRM and sales tables alongside existing conversations and quotes. It seeds ten markets across the last twelve calendar months once. Historical sales are independent of current opportunities. Editing a customer stage or saving a quote never creates a sale. A confirmed simulated win uses the saved price and cost, with one sale per quotation ID.

Reports cover 1, 3, 6 or 12 calendar months including the partial current month. Gross margin is total gross profit divided by total revenue. Rankings show up to ten rows. The low-margin report ranks products below 25% gross margin by revenue. The repeat-buyer report includes customers with at least two purchases in the period. It adds three 1–5 scores for recency, frequency and monetary value (RFM), then uses revenue to break ties. This heuristic helps prioritize follow-up. It does not predict conversions.

### API

- `GET /api/offers` lists imported offers and review events. `POST /api/offers/review` takes an evidence ID, current revision, status (approved or disabled), review note and expiry for approval.
- `POST /api/tasks` accepts `{"message":"DEMO-01 500 张，DEMO-02 300 张，生产 20 天","source":"all","use_model":false}`. Source options are `all`, `verified` and `catalog`. Read newline-delimited JSON for individual tool events followed by the result.
- `GET /api/tasks` lists local tasks. `GET /api/tasks/{id}` shows a run. Send its ID to `POST /api/tasks/confirm` before requesting `GET /api/tasks/{id}.pdf`. `GET /api/benchmark` returns the bundled evaluation results.

- `POST /api/documents/preview` accepts `kind` (products, offers or notes), `name` and base64 `content`. Send these fields again with the returned `expected` and comma-separated zero-based `selected` indices such as `"0,2"` to `POST /api/documents/commit`.
- `GET /api/documents` lists recent import batches and available offer SKUs. `POST /api/documents/compare` accepts `{"sku":"DEMO-01","quantity":500,"days":20}`. `POST /api/documents/inquiry` accepts a single `text` field with up to 4,000 characters.

- `POST /api/freight` accepts `{"sku":"DEMO-01","quantity":500,"deadline":20,"lane":"LAX","offer":"25","margin_pct":25}`. Lane IDs are `LAX`, `HAM` and `TYO`. To save a snapshot, submit the original inputs plus the response's `expected` string and a `mode` of `FOB`, `CIF` or `AIR` to `POST /api/freight/quotes`. A changed result or ineligible option blocks saving.

- `POST /api/chat` accepts `{"message":"DEMO-01 500 张，20 天内比价","use_model":true}`. Send the returned `thread` with follow-up messages. `GET /api/threads/{id}` replays the conversation.
- `GET /api/init` supplies workspace data. `POST /api/product` updates a catalog record. `POST /api/search` retrieves passages.
- `POST /api/preview` calculates a sheet. `POST /api/quotes` validates the expected price and cost and saves it. `GET /api/quotes/{id}.pdf` exports the snapshot.
- `POST /api/negotiate` accepts `{"sku":"DEMO-01","quantity":500,"deadline":20,"margin_pct":25,"offer":"22"}`. `POST /api/offer` rechecks the option before saving. `POST /api/listing` renders a draft.
- `POST /api/customers` creates or updates an account. `POST /api/customer` reads its activity. `POST /api/link` assigns a quote and `POST /api/win` records a simulated win.
- `POST /api/analytics` accepts `{"question":"近3个月哪个国家销售额最高？","use_model":true}`. Revenue, cost and gross profit in ledger and report responses are integer US cents. Quote prices are USD.
- `POST /chat` and `evaluate.py` remain available for the V1 stateless baseline using seed costs. The V2 workbench uses the SQLite catalog and supplier pricing instead.

## Verification

With the virtual environment activated, run these checks from the project root. The model evaluation starts its own server and uses a temporary database.

```sh
python -m unittest discover -s tests -v
python evaluate_v2.py
python evaluate_v2.py --local
python evaluate_v31.py
python evaluate_v31.py --local
python evaluate_v33.py
python evaluate_v33.py --local
```

All **103 regression tests** passed locally, including 14 procurement tests and 11 document tests. Edge checks covered offer review, live events, PDF access before and after confirmation, re-planning, email handoff, the assessment panel and the 390-pixel mobile layout.

Open **评测中心** to inspect the [release measurements](data/benchmark.json) and local task counts. Both rules and local configurations passed **120/120** development cases. These comprise 20 inquiry extractions, 20 catalog lookups, 20 top-three retrieval checks, 20 unsupported supplier questions, 15 pricing checks, 5 infeasible deadlines, 10 priority cases and 10 combined scenarios. In the local run, 38 cases reached Qwen for ranking advice (3,112 reported tokens, zero fallbacks). Other cases used rules, structured search or MiniLM. Across the mixed workload the mean was 338.88 ms and the nearest-rank P95 was 1,330.07 ms, excluding model startup. This is one local run with synthetic, parameterized development prompts. It cannot estimate unseen-customer accuracy or isolate the effect of Qwen. Pass `--write` to the local evaluation to replace the bundled results.

Earlier coverage includes price boundaries, snapshot immutability, customer PDF checks, negotiation, ledger reconciliation, simultaneous wins and reporting. The catalog grid covered 2,520 product, quantity and deadline combinations. It checked 17,516 eligible prices at four margins and 8,221 ineligible supplier selections.

The V3.1 acceptance script passed **9/9** in rules mode and **9/9** with local Qwen. It checks composition, deposit, arrival, non-negotiable conditions, multi-turn preferences, sales totals, unit volume, repeat-buyer rate and a freight quote. It cross-checks sales metrics against independent queries in a temporary database. The local run requires model token usage.

The separate CPU evaluation below reuses nine fixed V2 development scenarios. It measures the sourcing conversation only. The rules now recognize separately stated English dimensions, closing the earlier one-case gap.

| Scenario group | Rules + MiniLM | Qwen + rules + MiniLM |
| --- | ---: | ---: |
| Supplier selection, margin update and trial order | 3/3 | 3/3 |
| Material citation and unsupported certification | 2/2 | 2/2 |
| Missing cost, product change and follow-up | 3/3 | 3/3 |
| Dimensions phrased as “160 cm wide and 230 cm long” | 1/1 | 1/1 |
| **Total** | **9/9** | **9/9** |

The first eight prompts form one conversation. The last starts a fresh thread. The model run checks for actual token usage and rejects rule-only fallback. Explicit business rules may still override an intent prediction. These examples were used during development and cannot estimate accuracy on new customers.

## Scope

Single-product chat supports one specification per turn. Use procurement tasks for multi-SKU quotes. The small language model can misclassify unfamiliar terms. Rules constrain recognized colors, materials, amounts and dimensions. The handbook and bundled offers are fictional. Check all details before acting. The system does not autonomously send messages, place orders, promise delivery, or collect payments.
