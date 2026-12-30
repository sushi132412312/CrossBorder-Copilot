# CrossBorder Copilot 3.6.0

A local B2B workspace for sourcing rugs, negotiating prices and following up with buyers. The Chinese UI supports bilingual inquiries, local Qwen inference, cited handbook search and deterministic pricing. VERALOOM, all 30 products, five suppliers, 200 starter accounts and 1,000 historical sales are synthetic. No email, order or payment is sent.

## Continuing development

Start with the [project handoff](PROJECT_STATUS.md) and [working agreements](AGENTS.md). The [architecture guide](ARCHITECTURE.md) maps each workflow to its code and tests. The [changelog](CHANGELOG.md) records delivered changes, and the [roadmap](ROADMAP.md) separates proposals from approved work.

Run `python scripts/check_handoff.py` to check the documentation links and version references locally. This read-only check uses the Python standard library.

## Try version 3.6

[Run locally](#run-locally) and open **采购任务 → 最快到港**. Choose **仅演示工厂** for a repeatable comparison. The buyer wants 500 DEMO-01 rugs delivered to Los Angeles as early as possible within USD 19,000. The quote includes freight and uses a 25% gross margin.

![Three quotes and the production plus transit trade-off](routes-preview.png)

| Strategy | Supplier | Transport | Production + transit | Quote |
| --- | --- | --- | --- | ---: |
| Lowest cost | 松原地毯 | Ocean | 18 + 18 days | USD 13,600 |
| Earliest arrival | 禾川织造 | Air | 15 + 4 days | USD 18,360 |
| Balanced | 宜锦工坊 | Ocean | 10 + 18 days | USD 14,770 |

Click a point's time button to inspect the costs behind the quote. The chart covers feasible plans where reducing time requires higher cost. Port or airport arrival excludes customs and last-mile delivery. Explicit transport restrictions still apply.

- **Follow-up requests.** Try `再加200张`, `数量减少20%` or `单价上限改为26美元`. Specify a SKU for multi-line changes. Removing a cap in a follow-up requires confirmation. In **版本记录**, restore a prior request as a fresh calculation. Historical quotes keep their original figures.
- **Alternative quantities.** For a single item, try `DEMO-01 5 张，20 天内生产`. An MOQ shortfall can trigger up to five larger quantity checks. Ask for `数量阶梯` to explore volume breaks. An operator must agree to the change before it becomes a new draft.
- **Buyer preferences.** Use **带入客户偏好 → 管理偏好** to save selected fields locally. Inspect the proposed additions and uncheck unwanted defaults. Recognized current requirements take precedence. Applying a preview edits the draft only. A separate step links a confirmed quote to a customer. Clearing preferences leaves existing records intact.
- **Before a simulated win.** The server checks the active version and expiration, then rechecks the selected sources in the same transaction. A withdrawn or revised supplier approval, incompatible MOQ, changed factory cost or changed task freight can block a sale. Recalculate and confirm a new version to proceed.

![Two reference uploads and the top five local results](multimodal-preview.png)

**图片选品** accepts up to three reference images and optional text. With CLIP installed, try `北欧几何` or `modern abstract` alone. Chinese style terms use a small translation dictionary. Recognized catalog filters take precedence. Expand **匹配依据** to inspect the signals. Query images stay in memory during processing. The screenshot uses two copies of a demo image and includes imported catalog rows. The benchmark uses the 30 seed products.

### Negotiation and CRM

Start with [Run locally](#run-locally). Upgrading from 3.4 requires reinstalling [requirements.txt](requirements.txt) for Pydantic and restarting the server. The additive migration registers existing procurement tasks as separate V1 records. Previously confirmed PDFs remain available. Rerun unconfirmed legacy previews to apply the current rules.

![Cost, speed and balanced plans for the same 500-rug request](procurement-preview.png)

1. Open **采购任务 → 预算内最快** and select **仅演示工厂**. For 500 DEMO-01 rugs at a 25% margin and a USD 24 ceiling, the 10-day proposal at USD 25.27 is ineligible. The cheapest proposal takes 18 days at USD 22.94. The fastest feasible proposal takes **15 days at USD 23.52**. Raising the limit to USD 25.30 and selecting 均衡优先 reproduces the three choices above.
2. Try **试算条件**. Change a price ceiling, margin or production window to compare results without adding a revision. Choose **生成新版本** to keep a change. **继续议价** accepts a short amendment such as `数量改为 800 张，其他条件不变`. For multiple products, name the SKU, e.g. `DEMO-02 改为 300 张`. Edit the full request for more complex replacements. Verify conditions and evidence before confirmation.
3. Confirm the quotation and use **关联客户**. Revisions inherit the customer. **版本记录** shows quantities, requests, totals and confirmation state. A new draft leaves the previous confirmed version active. A newly confirmed revision supersedes it. Only the latest revision can be edited or confirmed. Select **新建独立任务** to start over.
4. In **客户管理**, use the stage cards to filter the follow-up list. Open the customer's VT quote and choose **记录模拟成交**. Confirmation locks the family and records a single order with separate SKU lines. The dashboard counts one order and the product report reconciles the line quantities, revenue and cost. No external action is performed.

### How a decision is made

- The optional model returns a schema-constrained reading with a priority, first SKU, quantity, caps, supplier, exclusion and transport. Candidate values come from input spans. Pydantic validates the response. Only fields supported by the text and checked rules appear as verified. Missing fields can still be supplied by the rules. Disagreements are discarded and require explicit review. The model never sets prices. The trace shows retries, token counts and latency.
- The planner filters suppliers by source, approval, MOQ, production deadline, exclusions, common factory and transport. For each allowed shipping mode, it searches feasible production deadlines. A dynamic program keeps non-dominated cost and sales totals for each relevant set of suppliers, applying per-unit and order caps. The balanced choice minimizes squared distance to the lowest cost and shortest combined production and transit time, using equal weights after min-max scaling. Identical strategies can select the same plan.
- The search covers up to eight distinct SKUs with one supplier per SKU and shared shipping. For flexible freight it compares ocean and air. `生产最快` optimizes production time, while `最快到港` optimizes the full journey to the terminal. Excessive search states, ambiguous changes or infeasible requests require clarification. Supported examples include `最多两家供应商`, `松原地毯除外`, `不需要同厂` and `每张别超过25美元`. A strict upper bound excludes equality. Natural language coverage remains limited, so check the complete request before confirming.

### Image search and document review

For reproducible OCR, the test and benchmark use a [144 dpi scan](data/supplier-scan.png) of the first page of the bundled sample. The original uses unembedded Helvetica, which can render differently between hosts. Tests check the image and a text-free PDF made from the same pixels. Review uploaded documents against their originals.

![A reference image and five simulated rug matches after importing the sample catalog](vision-preview.png)

1. Open **图片选品 → 试用示例图**. Add `米色 涤纶 160×230` to narrow the matches. Choose **采购询价**, enter a quantity and check the SKU before planning. **管理图片** replaces or restores one SKU's image. Default swatches are generated locally for the demo. Only an explicit replacement persists a normalized JPEG in SQLite.
2. In **采购任务 → 预算冲突**, run the seed example. For 500 DEMO-01 rugs, CIF Los Angeles, a 20-day production deadline and a 25% margin, the lowest simulated price is **USD 27.20**. A hard limit of **USD 25** blocks confirmation and shows the **USD 2.20** gap per rug. A buyer target such as `目标单价 USD 25` still allows a counteroffer.
3. Try **同厂采购**. For 500 DEMO-01 and 150 DEMO-02 rugs within 20 production days, the lowest common supplier is 禾川织造 at **USD 12,870** in goods cost. The cheaper split of USD 12,650 fails the common-supplier requirement. Review the cost and speed alternatives before confirming.
4. In **文档中心**, upload a screenshot under **询盘邮件 → 识别截图**, verify the editable text and extract the inquiry. Import a scanned quotation under **供应商报价**. OCR rows start unchecked. Verify each against the original, then complete the separate supplier approval step.

**Scope of checks.** Put each condition in its own comma-separated clause. Examples include `最高单价 USD 27.20`, `总预算 USD 13,600`, `指定供应商 Oak Mills`, `排除松原地毯`, `same supplier` and `只能海运`. The parser recognizes specific Chinese and English patterns. Check the extracted conditions against the request, especially after OCR. The planner compares three strategies and validates the selected snapshot again on confirmation. It does not exhaustively optimize every possible allocation. Rates and factory data are simulated.

**How image search works.** With references, the hybrid path blends 52% OpenCV and 48% rescaled CLIP similarity before optional text ranking. OpenCV compares Lab color, spatial layout and gradient orientations, then returns up to five results within the recognized catalog filters. Scores are relative similarities. Blank images and matches below an experimental score of 30 are rejected. OCR review highlights text fragments scoring below 0.90. The app cannot infer material or actual dimensions from pixels. For best results, use a tightly cropped front view. Query images are processed locally. The sample screenshot includes products imported from the bundled spreadsheet.

### Combined procurement quotes

![A two-product CIF quotation with a live step trace, source selection and an operator confirmation](tasks-preview.png)

1. Choose **多款合并报价 → 执行采购任务**. This example requests 500 DEMO-01 rugs and 300 DEMO-02 rugs, with a 20-day production limit and a 25% target gross margin, CIF Los Angeles.
2. Expand the candidates to check unit costs and exclusion reasons. With seed costs, the goods cost USD 16,538. Packing adds USD 400, origin handling USD 100, freight USD 1,920 and insurance USD 50. The total cost is **USD 19,008**. Per-rug sales prices of USD 27.05 and USD 39.40 produce a combined quote of **USD 25,345** and gross profit of **USD 6,337**.
3. Review the English draft. **确认报价并生成 PDF** recalculates the quotation in a transaction, checks the stored preview and enables a buyer PDF. Find the immutable copy under **报价记录**. VT quotations can now be linked to a customer and recorded as a simulated sale.
4. Try **按时到港**. If the customer allows any freight-inclusive method, the workflow evaluates ocean and air against the deadline. Explicit CIF requests stay on ocean. Missing data or infeasible items stop the entire quote for clarification.

### Approved supplier prices

Import the synthetic PDF below. Under **文档中心 → 供应商报价 → 报价审核与历史价格**, filter for Oak Mills, inspect the source, record a demonstration expiry and review note, then select **核实并启用**. Choose **采购任务 → 已核实报价**. With only Oak approved, 500 DEMO-01 rugs cost USD 8,800 and a 25% target yields USD 23.47 each before freight. Approval is an operator action in a simulation. It does not establish real factory terms.

- The document center previews the latest import per supplier and SKU, including unverified records. Procurement tasks can compare the five simulated factories, approved PDF records or both. A new approval for the same supplier and SKU supersedes the previous approval. Expired and disabled records cannot enter new task quotes. Historical records remain inspectable. The buyer validity date is capped by the earliest selected supplier expiry or seven days, whichever comes first.
- Each task accepts up to eight distinct SKUs. Put the SKU before its quantity and units. All rows share a deadline, route and margin (25% default). Shipment charges are allocated by quantity and reconciled to the cent. Prices round up to cents. A target buyer price is supported for one item. Verify scope and quantities in the preview.
- The planner uses bounded Python steps. Qwen can suggest price or speed priority, with explicit preferences taking precedence. The model call retries once before using rules. Source and transport constraints determine which tools run. Only the allowed alternate shipping method can be tried automatically. Model output cannot set costs or confirm a quote.
- Supplier lookups such as **查文档 DEMO-01 Oak Mills 的报价** use structured supplier and SKU filters before vector retrieval. A missing supplier should produce an abstention. General handbook and reference searches retain local lexical and optional MiniLM retrieval. The inquiry extractor distinguishes a buyer target such as USD 25 per rug from the order quantity and carries supported trade and shipping conditions forward.

## Try the document center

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
- **PDF and images** support up to 30 PDF pages, 12,000 characters per page and 150 records. RapidOCR runs locally on up to five pages without a text layer or on a JPG, PNG or WebP still image (up to 12 megapixels). A partial text layer can hide image-only content. Encrypted files are unsupported. Use one supplier per page, with labels such as `Supplier: Oak Mills`, `SKU: DEMO-01`, `Unit price: USD 17.60 / pc`, `MOQ: 100 pcs` and `Lead time: 18 days` on separate lines. A simple table with the columns `SKU | Unit Price (USD) | MOQ | Lead time (days)` in that order also works. Other layouts may require reformatting.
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
.\.venv\Scripts\python.exe install_vision.py
.\.venv\Scripts\python.exe app.py --local --open
```

The first two installers download about 1.28 GB of pinned, SHA-256-checked assets into `.local/`. The first installs Windows CPU [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13741) and [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF). The second installs [multilingual MiniLM](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2). Local use needs no API key.

The optional third installer downloads roughly 156 MB of pinned [CLIP vision and text assets](https://huggingface.co/Xenova/clip-vit-base-patch32/tree/6b7c523703ae26e39be4b03774966f8571c7f523). Restart after installation. Without these files, reference search trims uniform borders and uses OpenCV. Free-text style search requires CLIP.

- After setup, double-click `Start-Demo.cmd` to open the app on an available port. The CLI defaults to http://127.0.0.1:8765/. Stop it with Ctrl+C.
- For a lighter setup, skip all three installers, install the Python requirements and run `python app.py --open` with the virtual environment activated. The app uses explicit rules and keyword retrieval when model files are absent. MiniLM can be installed independently.
- The first visit creates one example comparison using rules. Send a message to run the selected model. Expand **调用记录** to see route decisions, validation, durations and reported token counts.
- With an external compatible Chat Completions endpoint, configure `COPILOT_BASE_URL`, `COPILOT_MODEL` and `COPILOT_API_KEY` in the server environment. Omit `--local` and explicitly select the provider in the UI. The endpoint must support structured JSON output and forced tool calls. This optional path has not been live-tested. It may send inquiry text, handbook excerpts, buyer messages, report questions and listing briefs to that service. Use synthetic data only.

## Architecture

```mermaid
flowchart TD
    Web[Browser workspace] --> API[Python API]
    API --> Parse[Local XLSX, PDF and RapidOCR readers]
    API --> Visual[Image similarity and catalog filters]
    Visual --> Task
    Parse --> Review[Select records and revalidate]
    Review --> Imports[SQLite imports and source locations]
    Imports --> KB
    Imports --> Search
    Imports --> Offers[Preliminary supplier comparison]
    Offers --> ReviewPrice[Manual verification and expiry check]
    ReviewPrice --> Task[Procurement plan and ranked sources]
    API --> Reading[Structured reading and evidence checks]
    Reading --> Task
    Task --> Revision[SQLite revision history]
    Revision --> Task
    Task --> Limits[Supplier and transport restrictions]
    Limits --> Batch[Freight, margin and budget checks]
    Batch --> Frontier[Cost and total time across eligible routes]
    Frontier --> Recheck[Review draft and revalidate snapshot]
    Recheck --> CRM
    Recheck --> PDF
    API --> State[SQLite thread and structured state]
    State --> Router[Qwen action choice with explicit intent checks]
    Router --> Search[Catalog lookup and follow-up]
    Router --> Compare[Supplier eligibility and ranking]
    Router --> Pricing[Decimal price and tiers]
    Router --> KB[Supplier filters, query expansion, BM25 and MiniLM]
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
| `limits.py` | Extract hard conditions and check suppliers, route, price and total before confirmation. |
| `vision.py`, `vision.js`, `vision.css` | Synthetic gallery, image similarity, local photo management and OCR. |
| `negotiation.py`, `workflow.py`, `workflow.js` | Typed extraction, grounded fields, incremental changes, customer ownership and order accounting. |
| `evaluate_v35.py`, `data/benchmark35.json` | Reuse the 221 previous cases and measure budget enforcement, ranking and missing fields on new examples. |
| `visual_encoder.py`, `install_vision.py` | Optional image and text inference, border detection and verified downloads. |
| `preferences.py`, `planning.js` | Opt-in buyer defaults, preview, route comparison and current risks. |
| `evaluate_v36.py`, `data/benchmark36.json` | Re-run the previous 321 cases, compare image methods and check 20 additional routing scenarios. |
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

On the first V3 launch, the app adds CRM and sales tables alongside existing conversations and quotes. It seeds ten markets across the last twelve calendar months once. Historical sales are independent of current opportunities. Editing a customer stage or saving a quote never creates a sale. A confirmed simulated win uses the saved price and cost, with one sale per single-product quote or VT revision family.

Reports cover 1, 3, 6 or 12 calendar months including the partial current month. Gross margin is total gross profit divided by total revenue. Rankings show up to ten rows. The low-margin report ranks products below 25% gross margin by revenue. The repeat-buyer report includes customers with at least two purchases in the period. It adds three 1–5 scores for recency, frequency and monetary value (RFM), then uses revenue to break ties. This heuristic helps prioritize follow-up. It does not predict conversions.

### API

- `POST /api/preferences` takes `client` and optional `message` for a preview. Use `action: "save"` or `action: "delete"` with the returned integer `revision` for writes. Allowed profile fields include `sku`, string `quantity`, `lane`, `mode`, string `cap` and boolean `verified`.
- For task follow-ups removing budget limits, supply `acknowledge: true` after review. To restore a draft send `{"parent":7,"restore":5,"message":"恢复报价"}` within one series. The parent must be the latest editable version. Confirmed task details include current risk messages until the series is won.

- `GET /api/photos/DEMO-01` returns the current JPEG. `POST /api/vision/search` accepts an optional `query` and raw base64 image fields `content`, `content2`, `content3` and `method` (`hybrid`, `clip` or `opencv`). An empty object lists the gallery. `POST /api/vision/bind` accepts `sku` with `content` or `restore: true`. `POST /api/vision/ocr` takes `content` and returns editable text.
- `GET /api/benchmark/v35`, `GET /api/benchmark/v34` and `GET /api/benchmark/v33` return the previous measurements.
- To amend task 5 send `{"parent":5,"amend":true,"message":"数量改为 800 张"}` to `POST /api/tasks`. Pass `parent` with a full replacement message and omit `amend` to save an edited request. The response includes the version history in `flow`. Use `POST /api/tasks/simulate` with `parent` and `message` for a read-only calculation.
- `POST /api/tasks/link` and `POST /api/tasks/win` take integer `task` and `client` IDs. Only the active confirmed version can be linked or won. When model fields were discarded, `POST /api/tasks/confirm` requires `reviewed: true` after operator review.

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
python evaluate_v36.py --no-clip
python evaluate_v36.py --local
python evaluate_v2.py
python evaluate_v2.py --local
python evaluate_v31.py
python evaluate_v31.py --local
python evaluate_v33.py
python evaluate_v33.py --local
python evaluate_v35.py
python evaluate_v35.py --local
python evaluate_v34.py
python evaluate_v34.py --local
```

### Version 3.6 results

The [local report](data/benchmark36.json) records **461/461** checks with Qwen, MiniLM and CLIP installed. Of those cases, 66 used language-model tokens (12,295 total). The test suite reuses the prior 321 cases, adds [20 hand-written purchasing scenarios](tests/fixtures/v36_holdout.json) and checks 120 images for retrieval of the original SKU in the top five. The rules run without CLIP scored **460/461**. CI requires all 341 non-variant checks to pass, with at least 27/30 white-border hits and 117/120 overall image hits. Run `python evaluate_v36.py --local --write` with all three models installed to refresh the bundled report.

| Image pipeline | Top 1 | Top 5 | MRR@5 |
| --- | ---: | ---: | ---: |
| Original OpenCV | 95/120 | 111/120 | 0.8422 |
| Border trimming + OpenCV (separate fallback run) | 111/120 | 119/120 | 0.9493 |
| Border trimming + CLIP | 107/120 | 119/120 | 0.9308 |
| Border trimming + combined scores | 116/120 | 120/120 | 0.9819 |

Each synthetic swatch was tested with a white margin, a center crop, a quarter turn and downsampling. Absent top-five results score zero reciprocal rank. Border trimming alone recovered all 30 white-margin cases. On this machine, hybrid search averaged 111 ms per reference versus 17 ms for raw OpenCV. These single-image tests do not measure free-text quality, multiple-view accuracy or real product photos.

All **205 regression tests** passed locally. They include a brute-force cross-check on 12 three-SKU scenarios, stale revisions, duplicate wins, simultaneous writes, ledger reconciliation, OCR, and blank image rejection. Edge checks covered trial calculations, model suggestions, human review, quantity amendments, linking and simulating a sale, the assessment panel and 390-pixel layouts. [GitHub Actions](.github/workflows/checks.yml) runs dependency checks, JavaScript syntax checks, tests and the rules benchmark without model weights.

### Version 3.5 baseline

Both the rules and local Qwen + MiniLM configurations passed **321/321** synthetic cases. Inspect [the 3.5 measurements](data/benchmark35.json), [the 3.4 baseline](data/benchmark34.json) and the [separately written examples](tests/fixtures/v35_holdout.json). The first 221 prompts have unchanged expectations. The 100 additions exercise budget phrases, exclusions, supplier limits, time preference and independently phrased requests.

| Diagnostic | Measured outcome |
| --- | --- |
| Expected blocks that incorrectly produced a quote | 0 of 44 |
| Missing keys on separate extraction probes | 0 of 16 |
| Fastest feasible supplier under a unit cap | 20 of 20 |
| Reconstructed cheapest-or-fastest baseline on those same cases | 12 of 20 |

The baseline chooses E when affordable and C otherwise for this one seed scenario. It is a controlled comparison with fixed factory prices. The recorded local run used 8,588 tokens across 47 cases with model usage and zero fallbacks. Mixed-workload mean latency was 657.50 ms and nearest-rank P95 was 4,164.76 ms, excluding model startup. Rules handle many cases in both runs. These results measure the whole system on synthetic cases and cannot establish independent model accuracy, performance on real buyer photos or production reliability. Use `python evaluate_v35.py --local --write` to refresh that baseline.

Open **评测中心** to compare the shared prompts and inspect new cases separately.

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
