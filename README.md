# Blueprint — From Customer Conversation to Cloud Architecture in 90 Seconds

An AI copilot for solution engineers. Paste a customer discovery-call transcript and Blueprint returns:

- **Requirements**, each tied to the customer's own words
- **An OCI architecture diagram** where every component links back to the quote that justified it
- **An indicative Bill of Materials** with a monthly cost estimate and budget check
- **An objection radar**: the 3 most likely customer pushbacks, with counter-positions
- **A ready-to-send follow-up email**

> Built for the Oracle JAPAC AI Challenge FY27 with Azeez Raasheeda Fathima.

<!-- Add screenshots here: docs/diagram.png, docs/traceability.png, docs/bom.png -->
<!-- Add a demo GIF or Loom link here -->

## Why

After a discovery call, a solution engineer spends hours turning notes into an architecture, a sizing estimate and a follow-up. Blueprint drafts all of it in about 90 seconds, and keeps every design decision traceable to what the customer actually said.

## How it works
![Blueprint architecture](docs/architecture.png)
```
Browser (static/index.html)
   │  POST /analyze  { transcript }
   ▼
FastAPI (main.py)
   │  structured prompt + JSON schema
   ▼
OCI Generative AI  (Llama 3.3 70B Instruct)
   │  JSON: requirements, components, Mermaid diagram, BOM, objections, email
   ▼
Post-processing (server side)
   • BOM total computed in Python, not by the LLM
   • Customer budget parsed from the transcript → over/under-budget verdict
   • Leftover template tokens stripped before reaching the UI
   ▼
UI: diagram drawn node by node · click a node → source quote
```

## Design decisions

- **Traceability by design.** The prompt requires a verbatim `source_quote` for every component and requirement, so nothing in the architecture is unexplained.
- **The LLM never does the maths.** The model writes `{BOM_TOTAL}` and `{BUDGET_VERDICT}` placeholders. The server calculates the totals and the budget comparison and fills them in, which avoids made-up numbers.
- **Tolerant parsing.** `extract_json` recovers the JSON object even if the model wraps it in prose or code fences.
- **Mock mode.** `MOCK=1` returns a fixed response, so the UI can be developed and demoed without cloud credentials.
- **No keys on the server.** On an OCI VM it authenticates with Instance Principals; locally it uses `~/.oci/config`.

## Tech stack

Python · FastAPI · OCI Generative AI (Llama 3.3 70B) · Mermaid · HTML/CSS/JavaScript · OCI Compute

## Quick start (mock mode, no cloud account needed)

```bash
pip install -r requirements.txt
MOCK=1 uvicorn main:app --reload
# open http://localhost:8000 and paste the contents of sample_transcript.txt
```

## Real mode (OCI Generative AI)

```bash
pip install -r requirements.txt
export OCI_COMPARTMENT_ID="<your-compartment-ocid>"
export OCI_GENAI_ENDPOINT="https://inference.generativeai.<region>.oci.oraclecloud.com"
export OCI_GENAI_MODEL_ID="meta.llama-3.3-70b-instruct"
uvicorn main:app --host 0.0.0.0 --port 8000
```

Authentication uses `~/.oci/config` (default profile). To deploy on an OCI VM, see `deploy.sh`.

## Project structure

```
main.py                 FastAPI app: prompt, OCI GenAI call, post-processing
static/index.html       Single-page UI: staged diagram reveal + traceability modal
static/icons/           Service icons for the diagram
sample_transcript.txt   Fictional discovery call (VietHaul Logistics, dummy data)
deploy.sh               One-shot deploy to an OCI VM
```

## Limitations and next steps

- Retry when the model returns invalid Mermaid syntax
- Stricter schema validation (e.g. Pydantic models for the LLM output)
- Authentication and multi-user support (currently single user, happy path only)
- Support for other clouds (AWS, Azure) via the same pipeline

## Disclaimer

Cost figures are indicative order-of-magnitude estimates, not quotes. The sample transcript and company are fictional.
