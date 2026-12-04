"""
Blueprint — From Customer Conversation to OCI Architecture in 90 Seconds
FastAPI backend. One endpoint: POST /analyze

Run:
  MOCK=1 uvicorn main:app --reload          # UI development, no OCI creds needed
  uvicorn main:app --host 0.0.0.0 --port 8000   # real OCI GenAI

Requires (real mode): ~/.oci/config and env vars:
  OCI_COMPARTMENT_ID  — your compartment OCID
  OCI_GENAI_ENDPOINT  — e.g. https://inference.generativeai.ap-singapore-1.oci.oraclecloud.com
  OCI_GENAI_MODEL_ID  — model OCID or alias available in your region
"""

import json
import os
import re
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="Blueprint")

MOCK = os.environ.get("MOCK", "0") == "1"

PROMPT_TEMPLATE = """You are Blueprint, an expert Oracle Cloud Infrastructure solution architect.
Analyze the customer discovery call transcript below and produce a draft OCI solution design.

Rules:
- Every architecture component MUST include a verbatim source_quote from the transcript that justifies it.
- Use real OCI service names (e.g. "OCI Compute", "Autonomous Database", "OCI Object Storage",
  "OCI GenAI Service", "OCI API Gateway", "OCI Load Balancer", "OKE", "OCI Data Integration").
- diagram_mermaid must be valid Mermaid "graph TD" syntax. Node ids: C1, C2... matching component order.
  Keep it under 12 nodes. No styling directives.
- The diagram must reflect realistic topology, NOT a straight chain: external actors (users, devices,
  vehicles) as source/sink nodes, fan-out where one component feeds several, and parallel paths where
  appropriate. A linear A-->B-->C-->D chain is wrong unless the flow truly is linear.
- Every component MUST be unique: never list the same oci_service or name twice. Do NOT emit
  placeholder or bare-vendor nodes (e.g. a lone "AWS" or "OCI" box); every node must be a specific,
  named OCI service or a real external actor. Keep the component list to the 5-8 services that
  actually satisfy the requirements — do not pad.
- Every node id referenced in diagram_mermaid MUST correspond to exactly one component (C1..Cn) or a
  clearly-named external actor. Do not reference nodes that are not in the components list.
- - BOM prices are INDICATIVE, order-of-magnitude monthly USD estimates only — NOT a quote.
  Round every est_monthly_usd to the nearest 100 (use 3800, never false precision like 3847).
  The BOM total MUST be arithmetically consistent everywhere it is mentioned.
- When the total monthly cost appears in any objection counter or in followup_email,
  write the literal token {{BOM_TOTAL}} instead of a number. Never write the total
  as digits in prose.
- If the customer stated a monthly budget, the cost objection's counter (and optionally
  followup_email) MUST address the comparison between the total and that budget, and explain
  a mitigation if needed (phase the rollout, downsize shapes, offset with measurable savings).
  Phrase it so the literal token {{BUDGET_VERDICT}} reads naturally as the predicate, e.g.
  "The estimated total of {{BOM_TOTAL}} is {{BUDGET_VERDICT}}, so we recommend phasing the
  rollout to close the gap." The token will be replaced server-side with the correct
  over/under/on-budget wording and dollar amount — do NOT write your own "within budget" /
  "over budget" / "under budget" wording or do this comparison yourself; just leave the
  {{BUDGET_VERDICT}} token in place for the server to fill in. If no budget was stated by
  the customer, do not use this token.
- architecture_explanation: a clear 3-5 sentence plain-language walkthrough of how the
  architecture works end to end — how data or requests flow between the components and why
  the design meets the customer's key requirements. Written for a business + technical reader.
- objections: the 3 most likely customer pushbacks for THIS deal, each with a counter-position.
- followup_email: short, professional, references specifics from the call, proposes a next step.
- Respond with ONLY a JSON object, no markdown fences, matching exactly this schema:

{{
  "customer_context": "one-paragraph summary of who the customer is and what they want",
  "requirements": [{{"id": "R1", "text": "...", "quote": "verbatim from transcript"}}],
  "components": [{{"name": "...", "oci_service": "...", "justification": "...",
                   "source_quote": "verbatim from transcript", "requirement_ids": ["R1"]}}],
  "diagram_mermaid": "graph TD; C1[...] --> C2[...]",
  "bom": [{{"item": "...", "shape": "...", "qty": 1, "est_monthly_usd": 0}}],
  "architecture_explanation": "3-5 sentence plain-language walkthrough of how it works",
  "objections": [{{"objection": "...", "counter": "..."}}],
  "followup_email": "..."
}}

TRANSCRIPT:
{transcript}
"""


class AnalyzeRequest(BaseModel):
    transcript: str


def extract_json(text: str) -> dict:
    """Tolerate models that wrap JSON in fences or prose."""
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in model output")
    return json.loads(match.group(0))


BOM_TOTAL_TOKEN = "{BOM_TOTAL}"
BUDGET_VERDICT_TOKEN = "{BUDGET_VERDICT}"

_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


def compute_bom_total(data: dict) -> float:
    total = 0.0
    for item in data.get("bom") or []:
        if not isinstance(item, dict):
            continue
        total += float(item.get("est_monthly_usd", 0) or 0) * float(item.get("qty", 0) or 0)
    return total


def parse_budget(*texts: str) -> Optional[float]:
    """Find a stated monthly budget such as '$4,000', '4k a month', or 'three thousand US a month'."""
    for text in texts:
        if not isinstance(text, str) or not text:
            continue
        for m in re.finditer(r"\bbudget\b", text, re.IGNORECASE):
            window = text[m.end():m.end() + 150]

            word_m = re.search(
                r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\s+thousand\b",
                window, re.IGNORECASE,
            )
            if word_m:
                return float(_WORD_NUMBERS[word_m.group(1).lower()] * 1000)

            num_m = re.search(r"\$\s*([0-9][0-9,]*\.?[0-9]*)\s*(k\b|thousand\b)?", window, re.IGNORECASE)
            if not num_m:
                num_m = re.search(r"([0-9][0-9,]*\.?[0-9]*)\s*(k\b|thousand\b)", window, re.IGNORECASE)
            if num_m:
                value = float(num_m.group(1).replace(",", ""))
                if num_m.group(2):
                    value *= 1000
                return value

    return None


def format_budget_verdict(total: float, budget: float) -> str:
    diff = total - budget
    if abs(diff) < 0.5:
        return "exactly on budget"
    if diff > 0:
        return f"over budget by ${diff:,.0f}"
    return f"under budget by ${abs(diff):,.0f}"


def _replace_token(data: dict, token: str, replacement: str) -> None:
    followup_email = data.get("followup_email")
    if isinstance(followup_email, str):
        data["followup_email"] = followup_email.replace(token, replacement)

    for objection in data.get("objections") or []:
        if not isinstance(objection, dict):
            continue
        for field in ("objection", "counter"):
            value = objection.get(field)
            if isinstance(value, str):
                objection[field] = value.replace(token, replacement)


def _strip_stray_tokens(value):
    """Remove any leftover {BOM_TOTAL}/{BUDGET_VERDICT} tokens from fields we don't
    explicitly substitute, so a raw token can never reach the UI."""
    if isinstance(value, str):
        for token in (BOM_TOTAL_TOKEN, BUDGET_VERDICT_TOKEN):
            value = value.replace(token, "")
        return value
    if isinstance(value, list):
        return [_strip_stray_tokens(v) for v in value]
    if isinstance(value, dict):
        return {k: _strip_stray_tokens(v) for k, v in value.items()}
    return value


_TEMPLATE_TOKEN_RE = re.compile(r"\{[A-Z0-9_]+\}")


def _strip_template_tokens(value):
    """Final safety pass: recursively remove any leftover {TOKEN}-style template
    placeholders (e.g. {BOM_TOTAL}, {BUDGET_VERDICT}) from string values, then
    collapse any resulting doubled spaces and trim."""
    if isinstance(value, str):
        value = _TEMPLATE_TOKEN_RE.sub("", value)
        value = re.sub(r" {2,}", " ", value)
        return value.strip()
    if isinstance(value, list):
        return [_strip_template_tokens(v) for v in value]
    if isinstance(value, dict):
        return {k: _strip_template_tokens(v) for k, v in value.items()}
    return value


def postprocess_response(data: dict, transcript: str) -> dict:
    total = compute_bom_total(data)
    _replace_token(data, BOM_TOTAL_TOKEN, f"${total:,.0f}")

    budget = parse_budget(data.get("customer_context"), transcript)
    verdict = format_budget_verdict(total, budget) if budget is not None else "in line with expectations"
    _replace_token(data, BUDGET_VERDICT_TOKEN, verdict)

    data = _strip_stray_tokens(data)

    # Final safety pass: guarantee no raw {SOME_TOKEN} placeholder can ever
    # reach the UI, across objection titles, counters, followup_email,
    # customer_context, and requirements (or anywhere else in the response).
    return _strip_template_tokens(data)


def call_oci_genai(prompt: str) -> str:
    import oci

    # AUTH=instance_principal when running on an OCI VM (no ~/.oci/config needed);
    # defaults to config-file auth for laptop development.
    if os.environ.get("AUTH") == "instance_principal":
        signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
        client = oci.generative_ai_inference.GenerativeAiInferenceClient(
            config={},
            signer=signer,
            service_endpoint=os.environ["OCI_GENAI_ENDPOINT"],
            retry_strategy=oci.retry.NoneRetryStrategy(),
            timeout=(10, 240),
        )
    else:
        config = oci.config.from_file()
        client = oci.generative_ai_inference.GenerativeAiInferenceClient(
            config=config,
            service_endpoint=os.environ["OCI_GENAI_ENDPOINT"],
            retry_strategy=oci.retry.NoneRetryStrategy(),
            timeout=(10, 240),
        )

    chat_request = oci.generative_ai_inference.models.GenericChatRequest(
        api_format=oci.generative_ai_inference.models.BaseChatRequest.API_FORMAT_GENERIC,
        messages=[
            oci.generative_ai_inference.models.UserMessage(
                content=[oci.generative_ai_inference.models.TextContent(text=prompt)]
            )
        ],
        max_tokens=4000,
        temperature=0,
    )
    chat_detail = oci.generative_ai_inference.models.ChatDetails(
        serving_mode=oci.generative_ai_inference.models.OnDemandServingMode(
            model_id=os.environ["OCI_GENAI_MODEL_ID"]
        ),
        chat_request=chat_request,
        compartment_id=os.environ["OCI_COMPARTMENT_ID"],
    )
    response = client.chat(chat_detail)
    return response.data.chat_response.choices[0].message.content[0].text


MOCK_RESPONSE = {
    "customer_context": "VietHaul Logistics is a mid-size Vietnamese freight company moving from on-prem servers to cloud. They need real-time shipment tracking for ~2,000 trucks, an analytics layer for route optimization, and a customer-facing portal — with data residency in-country and a 6-month timeline.",
    "requirements": [
        {"id": "R1", "text": "Real-time tracking ingestion for ~2,000 vehicles", "quote": "every truck pings its position every thirty seconds and our current system just drops half of it"},
        {"id": "R2", "text": "Route optimization analytics", "quote": "if we could shave even five percent off fuel costs with better routing, that pays for the whole project"},
        {"id": "R3", "text": "Customer-facing shipment portal", "quote": "our customers call us asking where their cargo is — they should just be able to see it"},
        {"id": "R4", "text": "Data residency in Vietnam region", "quote": "regulators are clear, the operational data has to stay in-country"}
    ],
    "components": [
        {"name": "Ingestion API", "oci_service": "OCI API Gateway", "justification": "Managed front door for 2,000 trucks streaming positions.", "source_quote": "every truck pings its position every thirty seconds and our current system just drops half of it", "requirement_ids": ["R1"]},
        {"name": "Stream Buffer", "oci_service": "OCI Streaming", "justification": "Absorbs position bursts so nothing is dropped.", "source_quote": "our current system just drops half of it", "requirement_ids": ["R1"]},
        {"name": "Core Database", "oci_service": "Autonomous Database", "justification": "Operational store for shipments, spatial queries for tracking.", "source_quote": "our customers call us asking where their cargo is", "requirement_ids": ["R1", "R3"]},
        {"name": "Route Analytics", "oci_service": "OCI Data Science", "justification": "Route optimization models targeting the 5% fuel saving.", "source_quote": "if we could shave even five percent off fuel costs with better routing, that pays for the whole project", "requirement_ids": ["R2"]},
        {"name": "Customer Portal", "oci_service": "Oracle APEX", "justification": "Low-code shipment visibility portal, fast to deliver in 6 months.", "source_quote": "they should just be able to see it", "requirement_ids": ["R3"]},
        {"name": "Vietnam Region Deployment", "oci_service": "OCI Region (Singapore/Vietnam per residency review)", "justification": "Keeps operational data in-country per regulation.", "source_quote": "the operational data has to stay in-country", "requirement_ids": ["R4"]}
    ],
    "diagram_mermaid": "graph TD; T[2000 Trucks] --> C1[OCI API Gateway]; C1 --> C2[OCI Streaming]; C2 --> C3[Autonomous Database]; C3 --> C4[OCI Data Science]; C3 --> C5[Oracle APEX Portal]; C5 --> U[Customers]; C4 --> C3",
    "bom": [
        {"item": "API Gateway", "shape": "Managed, 50M calls/mo", "qty": 1, "est_monthly_usd": 150},
        {"item": "OCI Streaming", "shape": "2 partitions", "qty": 1, "est_monthly_usd": 220},
        {"item": "Autonomous Database", "shape": "4 ECPU, 1TB", "qty": 1, "est_monthly_usd": 1300},
        {"item": "Data Science", "shape": "VM.Standard.E4.Flex 8 OCPU (part-time)", "qty": 1, "est_monthly_usd": 600},
        {"item": "APEX", "shape": "Included with ADB", "qty": 1, "est_monthly_usd": 0},
        {"item": "Load Balancer + networking", "shape": "Flexible 10Mbps", "qty": 1, "est_monthly_usd": 130}
    ],
    "objections": [
        {"objection": "Why not AWS — our IT team knows it.", "counter": "Position total cost and the ADB+APEX delivery speed for the 6-month deadline; OCI's Vietnam-adjacent regions and Universal Credits simplify the residency and procurement story."},
        {"objection": "Data residency — is OCI compliant in Vietnam?", "counter": "Walk through the region strategy and dedicated/sovereign options; commit to a joint review with the regulator's checklist."},
        {"objection": "Cost predictability at scale.", "counter": "The BOM is ~$2.4k/month indicative; offer a Universal Credits model with a usage review at month 3."}
    ],
    "followup_email": "Hi Minh,\n\nThank you for the conversation today. What stood out: position data loss on the current system, the 5% fuel-saving target through routing, and the regulator's in-country data requirement.\n\nI've drafted an initial OCI architecture covering real-time ingestion for the fleet, an analytics layer for route optimization, and a customer-facing tracking portal — designed to land within your 6-month window.\n\nCould we take 45 minutes next week to walk through it with your IT lead?\n\nBest regards"
}


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    if not req.transcript.strip():
        raise HTTPException(status_code=400, detail="Empty transcript")
    if MOCK:
        return MOCK_RESPONSE
    prompt = PROMPT_TEMPLATE.format(transcript=req.transcript[:30000])
    try:
        raw = call_oci_genai(prompt)
        data = extract_json(raw)
        return postprocess_response(data, req.transcript)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"GenAI call failed: {e}")


@app.get("/sample")
def sample():
    """Serve the bundled sample transcript so judges can demo with one click."""
    try:
        with open("sample_transcript.txt") as f:
            return {"transcript": f.read()}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="sample_transcript.txt missing")


@app.get("/health")
def health():
    return {"status": "ok", "mock": MOCK}


@app.get("/")
def index():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"), name="static")
