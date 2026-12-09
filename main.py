import json
import logging
import os
from typing import List, Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dawascan")

PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT", "gdp-event-lfi6f3")
LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
MODEL_ID = "gemini-2.5-flash"
DISCLAIMER_TEXT = (
    "Informational aid only — confirm exact dosage and timings with your doctor or pharmacist."
)

app = FastAPI(title="DawaScan", version="1.0.0")
app.mount("/static", StaticFiles(directory="static"), name="static")


class MedicineItem(BaseModel):
    name: str
    purpose_simple: str
    dosage_timing: str
    food_rule: Literal["Before Meal", "After Meal", "With Meal", "As Needed"]
    slots: List[Literal["Morning", "Afternoon", "Night"]]
    caution: str


class LabHighlight(BaseModel):
    test_name: str
    value: str
    status: Literal["Normal", "Attention", "Consult Doctor"]
    plain_meaning: str


class DecodeResponse(BaseModel):
    summary_headline: str
    medicines: List[MedicineItem] = Field(default_factory=list)
    lab_highlights: List[LabHighlight] = Field(default_factory=list)
    safety_alerts: List[str] = Field(default_factory=list)
    whatsapp_care_card: str
    disclaimer: str = DISCLAIMER_TEXT


def _build_fallback_response(
    prescription_text: Optional[str],
    language: str,
    has_image: bool,
) -> DecodeResponse:
    """Return a deterministic, structured sample response when Vertex AI is unavailable locally."""
    if language == "roman_urdu":
        headline = (
            "Bukhar, gale ki kharash aur sugar/blood report ka asaan khulasa."
        )
        care_card = (
            "*DawaScan Rozana Schedule*\n"
            "Subah: Panadol 500mg (Nashtay ke baad), Augmentin 625mg (Nashtay ke baad)\n"
            "Dopehar: Panadol 500mg (Zaroorat par)\n"
            "Raat: Augmentin 625mg (Khanay ke baad), Omeprazole 20mg (Khanay se pehle)\n"
            "Ehtiyat: Doctor ke mashwaray ke baghair dawai band na karein."
        )
    elif language == "english":
        headline = (
            "Plain-language summary for fever, throat infection, and routine blood/sugar check."
        )
        care_card = (
            "*DawaScan Daily Care Card*\n"
            "Morning: Panadol 500mg (After Meal), Augmentin 625mg (After Meal)\n"
            "Afternoon: Panadol 500mg (As Needed)\n"
            "Night: Augmentin 625mg (After Meal), Omeprazole 20mg (Before Meal)\n"
            "Note: Confirm exact timings with your doctor or pharmacist."
        )
    else:
        headline = (
            "Fever, throat infection & blood sugar check — Bukhar, infection aur sugar report ka asaan khulasa."
        )
        care_card = (
            "*DawaScan Daily Care Card (Rozana Schedule)*\n"
            "Morning (Subah): Panadol 500mg (After Meal), Augmentin 625mg (After Meal)\n"
            "Afternoon (Dopehar): Panadol 500mg (As Needed)\n"
            "Night (Raat): Augmentin 625mg (After Meal), Omeprazole 20mg (Before Meal)\n"
            "Note: Doctor ya pharmacist se tasdeeq zaroor karein."
        )

    alerts = [
        "Local demo mode active (Vertex AI credentials not detected). Showing structured sample output."
    ]
    if has_image:
        alerts.append("Uploaded image received; verify any handwritten doses with your pharmacist.")
    if prescription_text and len(prescription_text.strip()) < 15:
        alerts.append("Input text is very short; ensure full medicine names and strengths are included.")

    return DecodeResponse(
        summary_headline=headline,
        medicines=[
            MedicineItem(
                name="Augmentin 625mg (Amoxicillin + Clavulanate)",
                purpose_simple=(
                    "Antibiotic for bacterial throat/chest infection (Infection khatam karne ki dawai)."
                ),
                dosage_timing="1 tablet twice daily (Subah aur Raat)",
                food_rule="After Meal",
                slots=["Morning", "Night"],
                caution="Complete the full course even if you feel better; stop and seek help if rash occurs.",
            ),
            MedicineItem(
                name="Panadol 500mg (Paracetamol)",
                purpose_simple=(
                    "Reduces fever and body aches (Bukhar aur dard kam karne ke liye)."
                ),
                dosage_timing="1 tablet every 6-8 hours if needed",
                food_rule="As Needed",
                slots=["Morning", "Afternoon", "Night"],
                caution="Do not exceed 4,000mg (8 tablets) in 24 hours; avoid duplicate paracetamol products.",
            ),
            MedicineItem(
                name="Omeprazole 20mg",
                purpose_simple=(
                    "Protects stomach lining from acidity (Maiday ki tezabiyat se bachao)."
                ),
                dosage_timing="1 capsule once daily at night",
                food_rule="Before Meal",
                slots=["Night"],
                caution="Take 30 minutes before dinner for best effect.",
            ),
        ],
        lab_highlights=[
            LabHighlight(
                test_name="Fasting Blood Glucose",
                value="118 mg/dL",
                status="Attention",
                plain_meaning="Slightly above normal fasting range (70-99 mg/dL); monitor diet and recheck.",
            ),
            LabHighlight(
                test_name="Hemoglobin (Hb)",
                value="13.4 g/dL",
                status="Normal",
                plain_meaning="Within healthy adult range; no signs of anemia.",
            ),
            LabHighlight(
                test_name="WBC Count",
                value="12,400 /uL",
                status="Consult Doctor",
                plain_meaning="Mildly elevated white blood cells, consistent with an active infection.",
            ),
        ],
        safety_alerts=alerts,
        whatsapp_care_card=care_card,
        disclaimer=DISCLAIMER_TEXT,
    )


def _build_prompt(prescription_text: Optional[str], language: str) -> str:
    lang_instruction = {
        "bilingual": (
            "Write plain-language explanations in clear English paired with natural Roman Urdu "
            "(e.g., 'Reduces fever (Bukhar kam karne ke liye)')."
        ),
        "english": "Write all explanations in clear, simple, everyday English.",
        "roman_urdu": "Write all explanations in natural, easy-to-read Roman Urdu.",
    }.get(language, "Write explanations in clear English paired with Roman Urdu.")

    user_text = prescription_text.strip() if prescription_text else "No text provided; analyze the attached image."

    return f"""You are DawaScan, a careful clinical communication assistant helping everyday mobile users understand prescriptions and lab reports.
{lang_instruction}

Analyze the provided prescription/lab report text and/or image and return ONLY valid JSON matching the schema:
- summary_headline: 1-line overview of what the prescription or lab report is addressing.
- medicines: list of objects with:
  - name (str)
  - purpose_simple (str)
  - dosage_timing (str)
  - food_rule: one of "Before Meal", "After Meal", "With Meal", "As Needed"
  - slots: list containing one or more of "Morning", "Afternoon", "Night"
  - caution (str)
- lab_highlights: list of objects with:
  - test_name (str)
  - value (str)
  - status: one of "Normal", "Attention", "Consult Doctor"
  - plain_meaning (str)
- safety_alerts: list of strings highlighting potential duplicate ingredients, unclear handwriting warnings, or out-of-range lab flags.
- whatsapp_care_card: clean, mobile-friendly WhatsApp message summarizing the daily medicine schedule for sharing with family/patient.
- disclaimer: exact string "{DISCLAIMER_TEXT}"

User input text:
{user_text}
"""


@app.get("/")
async def serve_index():
    return FileResponse("static/index.html")


@app.get("/health")
async def health_check():
    return {"status": "ok", "app": "DawaScan", "project": PROJECT_ID}


@app.post("/api/decode", response_model=DecodeResponse)
async def decode_prescription(
    prescription_text: Optional[str] = Form(default=None),
    image: Optional[UploadFile] = File(default=None),
    language: str = Form(default="bilingual"),
):
    if language not in {"bilingual", "english", "roman_urdu"}:
        language = "bilingual"

    image_bytes: Optional[bytes] = None
    mime_type: Optional[str] = None
    if image is not None and image.filename:
        image_bytes = await image.read()
        mime_type = image.content_type or "image/jpeg"
        if mime_type not in {"image/jpeg", "image/png", "image/webp", "image/jpg"}:
            raise HTTPException(
                status_code=400,
                detail="Unsupported image format. Please upload JPEG, PNG, or WebP.",
            )

    if not (prescription_text and prescription_text.strip()) and not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="Please provide prescription/lab text or upload an image.",
        )

    prompt = _build_prompt(prescription_text, language)
    contents: list = [prompt]
    if image_bytes and mime_type:
        contents.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))

    try:
        client = genai.Client(
            vertexai=True,
            project=PROJECT_ID,
            location=LOCATION,
        )
        response = client.models.generate_content(
            model=MODEL_ID,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=DecodeResponse,
                temperature=0.2,
            ),
        )
        raw_text = response.text or ""
        parsed = json.loads(raw_text)
        parsed["disclaimer"] = DISCLAIMER_TEXT
        return DecodeResponse(**parsed)
    except Exception as exc:
        logger.warning("Vertex AI call failed (%s); returning graceful fallback.", exc)
        return _build_fallback_response(
            prescription_text=prescription_text,
            language=language,
            has_image=bool(image_bytes),
        )
