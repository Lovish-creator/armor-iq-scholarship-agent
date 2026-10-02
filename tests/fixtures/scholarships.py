"""Test fixture catalogues used exclusively in unit tests.
Production code paths NEVER read this file.
"""
from typing import List
from app.scholarship.models import ScholarshipItem

TEST_CATALOGUE_SCHOLARSHIPS: List[ScholarshipItem] = [
    ScholarshipItem(
        scholarship_id="B4S-TATA-PANKH-2026",
        name="Tata Capital Pankh Scholarship Programme 2026",
        scholarship_type="private",
        eligible_states=["All India", "Punjab", "Delhi", "Maharashtra", "Karnataka", "Tamil Nadu"],
        eligible_fields=["Engineering", "Computer Science", "Technology", "Medicine", "Commerce", "General Degree"],
        income_limit=400000,
        min_cgpa=6.0,
        amount=100000,
        deadline="2026-12-31",
        required_documents=[
            "marksheet_12th.pdf",
            "income_certificate.pdf",
            "admission_letter.pdf",
            "tuition_fee_receipt.pdf",
            "aadhaar_card.pdf",
            "bank_passbook.pdf"
        ],
        source="Buddy4Study",
        source_name="Buddy4Study",
        source_url="https://www.buddy4study.com/page/tata-capital-pankh-scholarship-programme",
        provider="Tata Capital Limited & Tata Trusts",
        description="Financial support covering up to 80% of course fees for undergraduate engineering and professional degree students."
    ),
    ScholarshipItem(
        scholarship_id="B4S-KOTAK-KANYA-2026",
        name="Kotak Kanya Scholarship Programme 2026-27",
        scholarship_type="private",
        eligible_states=["All India", "Punjab", "Delhi", "Maharashtra", "Karnataka", "Telangana"],
        eligible_fields=["Engineering", "Computer Science", "Medicine", "Architecture", "Design", "Integrated LLB"],
        income_limit=600000,
        min_cgpa=7.5,
        amount=150000,
        deadline="2026-12-31",
        required_documents=[
            "marksheet_12th.pdf",
            "income_certificate.pdf",
            "admission_letter.pdf",
            "bonafide_certificate.pdf",
            "aadhaar_card.pdf",
            "bank_passbook.pdf"
        ],
        source="Buddy4Study",
        source_name="Buddy4Study",
        source_url="https://www.buddy4study.com/page/kotak-kanya-scholarship",
        provider="Kotak Education Foundation",
        description="Empowering meritorious female students pursuing 1st year professional graduation courses."
    ),
    ScholarshipItem(
        scholarship_id="B4S-RELIANCE-UG-2026",
        name="Reliance Foundation Undergraduate Scholarship 2026-27",
        scholarship_type="private",
        eligible_states=["All India", "Punjab", "Delhi", "Maharashtra", "Gujarat", "Karnataka"],
        eligible_fields=["Engineering", "Computer Science", "Information Technology", "Data Science", "Medicine", "General Degree"],
        income_limit=1500000,
        min_cgpa=6.0,
        amount=200000,
        deadline="2026-12-31",
        required_documents=["marksheet_12th.pdf", "income_certificate.pdf", "admission_letter.pdf"],
        source="Buddy4Study",
        source_name="Buddy4Study",
        source_url="https://www.buddy4study.com/page/reliance-foundation-scholarships",
        provider="Reliance Foundation",
        description="Merit-cum-means scholarship for undergraduate students."
    ),
    ScholarshipItem(
        scholarship_id="B4S-HDFC-ECSS-2026",
        name="HDFC Bank Parivartan's ECSS Programme 2026-27",
        scholarship_type="private",
        eligible_states=["All India", "Punjab", "Delhi", "Maharashtra", "Karnataka", "Uttar Pradesh"],
        eligible_fields=["Engineering", "Computer Science", "Information Technology", "General UG", "Medicine", "Diploma"],
        income_limit=250000,
        min_cgpa=5.5,
        amount=75000,
        deadline="2026-12-31",
        required_documents=["marksheet_12th.pdf", "income_certificate.pdf", "admission_letter.pdf"],
        source="Buddy4Study",
        source_name="Buddy4Study",
        source_url="https://www.buddy4study.com/page/hdfc-bank-parivartans-ecss-programme",
        provider="HDFC Bank",
        description="Educational crisis scholarship support."
    ),
    ScholarshipItem(
        scholarship_id="SCH-GOV-PB-01",
        name="Punjab Post-Matric Engineering State Scholarship",
        scholarship_type="government",
        eligible_states=["Punjab"],
        eligible_fields=["Engineering", "Computer Science", "Technology", "IT"],
        income_limit=800000,
        min_cgpa=6.5,
        amount=75000,
        deadline="2026-12-31",
        required_documents=["marksheet_12th.pdf", "income_certificate.pdf", "domicile_proof.pdf"],
        source="State Government Portal",
        source_name="State Government Portal",
        source_url="https://scholarships.punjab.gov.in",
        provider="Government of Punjab",
        description="Post-matric scholarship scheme for Punjab domicile students."
    ),
    ScholarshipItem(
        scholarship_id="SCH-GOV-MH-02",
        name="Maharashtra Merit Higher Technical Grant",
        scholarship_type="government",
        eligible_states=["Maharashtra"],
        eligible_fields=["Engineering", "Technology"],
        income_limit=600000,
        min_cgpa=7.0,
        amount=60000,
        deadline="2026-12-31",
        required_documents=["marksheet_12th.pdf", "income_certificate.pdf", "domicile_proof.pdf"],
        source="State Government Portal",
        source_name="State Government Portal",
        source_url="https://mahadbt.maharashtra.gov.in",
        provider="Government of Maharashtra",
        description="Merit scholarship for technical education in Maharashtra."
    )
]
