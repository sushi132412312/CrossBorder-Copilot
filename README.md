# CrossBorder Copilot

A bilingual B2B inquiry assistant with local Qwen inference, a Python tool layer and a browser UI. It matches a rug, checks the minimum order quantity (MOQ), drafts an English reply and prepares an internal USD quote. All five VERALOOM catalog records are fictional. No email, payment or order is sent.

Try the request “We need 150 gray polyester rugs, each 160 cm wide and 230 cm long.” The local model extracts the dimensions and requests a product lookup. Python matches DEMO-04 and computes **$24.67 per unit** at a 25% target margin, for **$3,700.50** in total.

![Local inquiry workspace](demo-preview.png)

## Run

Python 3.10+ with the standard library. Tested on Windows x64 with Python 3.12. No API key is needed for local use.

### With local Qwen on Windows x64

```sh
python local_model.py
python app.py --local --open
```

The one-time installer downloads about 1.15 GB into `.local/` and checks the pinned SHA-256 digests before extraction. It uses [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) and [llama.cpp Windows CPU build b13741](https://github.com/ggml-org/llama.cpp/releases/tag/b13741). Neither the weights nor the runtime are committed. The app launches inference on a separate loopback port with a fresh local key. In this mode the inquiry stays on the machine.

### Rules only, on any supported platform

```sh
python app.py --open
```

Windows users can double-click `Start-Demo.cmd` to use local Qwen when installed, or the rule parser otherwise. The launcher picks an available port. The CLI defaults to http://127.0.0.1:8765/ and accepts `--port 0` for automatic port selection. Use Ctrl+C in the terminal to stop the server.

## One-minute walkthrough

1. The first sample requests 80 beige polyester rugs in 160 × 230 cm. DEMO-01 has a minimum of 100. Inspect the supplier draft asking about a trial order and the buyer draft explaining the next step.
2. Simulate buyer approval by entering 100 in the confirmed quantity field. Keep the 25% margin. Run again for a $24.00 unit price and $2,400.00 total. The trace gains a quotation step.
3. Select the last sample, “自然语言尺寸”, and expand the tool trace to inspect the model arguments, latency and token count. Switch to rules only and run again to see where exact pattern matching needs clarification.

## How it works

```mermaid
flowchart LR
    A[Web form] --> B[POST /chat]
    B --> C[Rule extraction]
    C -->|Rules only| D[Exact SKU lookup]
    C -->|Model mode| H1[Constrained Qwen tool call]
    H1 --> H2[Validate arguments against inquiry]
    H2 --> D
    D --> E{Quantity and MOQ}
    E -->|Unknown or below minimum| F[Clarification or supplier draft]
    E -->|Eligible| G{Known cost}
    G -->|No| F
    G -->|Yes| H[Decimal quote and buyer draft]
```

- `app.py` serves the local page and stateless JSON API. `index.html` renders the results and per-step timing.
- `copilot.py` handles extraction, checks, arithmetic and English templates. Enter one SKU or a supported color, material and width × length in cm. Use quantities such as “80 units” or “80 张”. The confirmed quantity is an explicit operator override.
- `data/products.json` supplies cost and MOQ. No lead times are known. Any displayed product swatch is illustrative.
- The unit price is cost divided by one minus the target margin, rounded **up** to the next cent. Multiply that price by the approved quantity. Gross profit excludes freight, taxes and other expenses.
- `POST /chat` accepts JSON such as `{"message":"DEMO-01","quantity":200,"margin_pct":40}`. The API takes percent points, while the Q01 test fixture uses a fractional margin of 0.40. Money values in responses are decimal strings. Only share the reviewed buyer draft. The full API response includes internal costs.

## Optional external provider

For an OpenAI-compatible Chat Completions provider supporting forced function calls, set `COPILOT_API_KEY` and `COPILOT_MODEL` in the server environment. Optional `COPILOT_BASE_URL` defaults to `https://api.openai.com/v1`. Restart, select model mode, then explicitly analyze a sample. This sends the inquiry text to the configured service and may incur charges. Use synthetic data only. Never commit credentials.

The adapter requests one `search_skus` call. Python constrains the allowed arguments, checks for conflicts with the rule parser and performs the remaining steps. For SKU-only requests the model cannot supply product attributes. Missing quantities prompt a follow-up. This is a fixed workflow without autonomous planning, vector RAG or MCP. Only the local Qwen provider has been tested live.

## Verification and limits

Run the first command for 17 automated regression tests, including mocked model contract checks. Run the second against a running `--local` instance in another terminal, using its port.

```sh
python -m unittest discover -s tests -v
python evaluate.py --port 8765
```

In one Windows CPU run the median model call took 2.52 seconds. The five hand-picked demo scenarios check SKU, workflow status and total price. The model run also checks for reported token usage.

| Scenario | Rules only | Qwen + rules |
| --- | --- | --- |
| Trial order below MOQ | Pass | Pass |
| Chinese inquiry, 40% target margin | Pass | Pass |
| Quantity missing | Pass | Pass |
| Cost unknown | Pass | Pass |
| Dimensions given as separate phrases | Asked for clarification | Pass |
| **Matched expectations** | **4/5** | **5/5** |

These are development examples, too few to estimate real-world accuracy. The parser handles a narrow vocabulary in Chinese and English and may miss unsupported terms, negation or multiple requests. Verify all extracted details before using any draft. The operator UI is for local use only, with no user authentication or persistent conversation history.
