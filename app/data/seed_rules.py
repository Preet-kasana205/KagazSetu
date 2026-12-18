"""Authoritative seed data for state DBT rules and regional land-unit conversions.

Every rule carries a stable rule_id and citation so KagazSetu never fabricates a verdict
without citing the underlying document fields and policy rule.
"""

from __future__ import annotations

DBT_RULES: dict[str, dict] = {
    "PM-KISAN": {
        "scheme": "PM-KISAN",
        "display_name_en": "PM-KISAN Samman Nidhi",
        "display_name_hi": "पीएम-किसान सम्मान निधि",
        "root_of_trust_priority": ["aadhaar", "khatauni", "bank_passbook", "ration_card"],
        "requires_land_record": True,
        "min_land_hectares": 0.01,
        "checks": [
            {
                "rule_id": "PMK-NAME-001",
                "field": "holder_name",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PM-KISAN Operational Guidelines Sec 4.2 (eKYC & Name Matching with Aadhaar/PFMS)",
                "office": "CSC Center",
            },
            {
                "rule_id": "PMK-FATHER-002",
                "field": "father_or_spouse_name",
                "severity_on_mismatch": "WARNING",
                "severity_on_phonetic_drift": "INFO",
                "citation": "PM-KISAN Land Seeding Verification SOP (Khatauni vs Aadhaar Parentage)",
                "office": "Tehsil / Lekhpal",
            },
            {
                "rule_id": "PMK-BANK-003",
                "field": "bank_dbt_seeding",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "DBT Bharat & NPCI Aadhaar Payment Bridge (APB) Mandate for PM-KISAN",
                "office": "Bank Branch",
            },
            {
                "rule_id": "PMK-LAND-004",
                "field": "land_area_hectares",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "INFO",
                "citation": "PM-KISAN Cultivatable Landholding Verification (Bhulekh / RoR in Hectares)",
                "office": "Tehsil / Lekhpal",
            },
            {
                "rule_id": "PMK-ADDR-005",
                "field": "district",
                "severity_on_mismatch": "WARNING",
                "severity_on_phonetic_drift": "INFO",
                "citation": "PM-KISAN State Nodal Officer District Routing Rule",
                "office": "CSC Center",
            },
        ],
    },
    "PM-AWAS-G": {
        "scheme": "PM-AWAS-G",
        "display_name_en": "PM Awaas Yojana - Gramin (PMAY-G)",
        "display_name_hi": "प्रधानमंत्री आवास योजना - ग्रामीण",
        "root_of_trust_priority": ["aadhaar", "ration_card", "bank_passbook", "khatauni"],
        "requires_land_record": False,
        "min_land_hectares": 0.0,
        "checks": [
            {
                "rule_id": "PMAYG-NAME-001",
                "field": "holder_name",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PMAY-G Framework for Implementation Para 5.3 (SECC/AwaasSoft Aadhaar Seeding)",
                "office": "CSC Center",
            },
            {
                "rule_id": "PMAYG-RATION-002",
                "field": "father_or_spouse_name",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PMAY-G Household Head & Family Verification against NFSA Ration Card",
                "office": "Food & Civil Supplies",
            },
            {
                "rule_id": "PMAYG-BANK-003",
                "field": "bank_dbt_seeding",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PMAY-G PFMS Direct Benefit Transfer Tranche Release Guideline",
                "office": "Bank Branch",
            },
            {
                "rule_id": "PMAYG-ADDR-004",
                "field": "district",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "INFO",
                "citation": "PMAY-G Gram Panchayat & Block Residence Verification Rule",
                "office": "CSC Center",
            },
        ],
    },
    "PMFBY": {
        "scheme": "PMFBY",
        "display_name_en": "Pradhan Mantri Fasal Bima Yojana",
        "display_name_hi": "प्रधानमंत्री फसल बीमा योजना",
        "root_of_trust_priority": ["aadhaar", "khatauni", "bank_passbook", "ration_card"],
        "requires_land_record": True,
        "min_land_hectares": 0.01,
        "checks": [
            {
                "rule_id": "PMFBY-NAME-001",
                "field": "holder_name",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PMFBY Revised Operational Guidelines (NCIP Portal Aadhaar Name Validation)",
                "office": "CSC Center",
            },
            {
                "rule_id": "PMFBY-LAND-002",
                "field": "land_area_hectares",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PMFBY Insured Area Standardization Rule (Mandatory Hectare Entry on NCIP)",
                "office": "Tehsil / Lekhpal",
            },
            {
                "rule_id": "PMFBY-BANK-003",
                "field": "bank_dbt_seeding",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PMFBY Claim Settlement Direct Transfer via Aadhaar/IFSC Verification",
                "office": "Bank Branch",
            },
        ],
    },
    "PM-SURYA-GHAR": {
        "scheme": "PM-SURYA-GHAR",
        "display_name_en": "PM Surya Ghar: Muft Bijli Yojana",
        "display_name_hi": "पीएम सूर्य घर: मुफ्त बिजली योजना",
        "root_of_trust_priority": ["aadhaar", "bank_passbook", "ration_card", "khatauni"],
        "requires_land_record": False,
        "min_land_hectares": 0.0,
        "checks": [
            {
                "rule_id": "PMSG-NAME-001",
                "field": "holder_name",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PM Surya Ghar National Portal Subsidy Disbursal Name Match Rule",
                "office": "CSC Center",
            },
            {
                "rule_id": "PMSG-BANK-002",
                "field": "bank_dbt_seeding",
                "severity_on_mismatch": "BLOCKER",
                "severity_on_phonetic_drift": "WARNING",
                "citation": "PM Surya Ghar MNRE Subsidy Transfer (Active Bank Account + IFSC Match)",
                "office": "Bank Branch",
            },
            {
                "rule_id": "PMSG-ADDR-003",
                "field": "district",
                "severity_on_mismatch": "WARNING",
                "severity_on_phonetic_drift": "INFO",
                "citation": "PM Surya Ghar DISCOM Service Area Address Consistency Check",
                "office": "CSC Center",
            },
        ],
    },
}

# Regional land-unit conversion factors to standard Hectares (1 hectare = 10,000 sq meters)
# Source: State Revenue Board standard measurement tables.
LAND_UNIT_TABLES: dict[str, dict] = {
    "UP": {
        "state": "UP",
        "state_name": "Uttar Pradesh",
        "default_district": "Varanasi",
        "citation": "UP Revenue Code (Bhulekh UP) Standard Pucca Bigha Conversion Table",
        "units_to_hectare": {
            "hectare": 1.0,
            "hectares": 1.0,
            "ha": 1.0,
            "acre": 0.404686,
            "acres": 0.404686,
            "bigha": 0.252929,  # 1 Pucca Bigha in UP = 2,529.29 sq m = 0.252929 ha
            "pucca bigha": 0.252929,
            "kaccha bigha": 0.084310,
            "biswa": 0.012646,  # 20 Biswa = 1 Pucca Bigha
            "biswansi": 0.0006323,
            "dismil": 0.004047,
            "decimal": 0.004047,
            "sq_meter": 0.0001,
        },
        "district_overrides": {
            "western_up": {"bigha": 0.084310, "biswa": 0.0042155},
        },
    },
    "BR": {
        "state": "BR",
        "state_name": "Bihar",
        "default_district": "Patna",
        "citation": "Bihar Land Reforms / Bhumi Jankari Standard Bigha-Katha Conversion Table",
        "units_to_hectare": {
            "hectare": 1.0,
            "hectares": 1.0,
            "ha": 1.0,
            "acre": 0.404686,
            "acres": 0.404686,
            "bigha": 0.252929,  # 1 Bihar Bigha = 20 Katha = 27,220 sq ft = ~0.2529 ha
            "katha": 0.012646,
            "kattha": 0.012646,
            "dhur": 0.0006323,
            "dismil": 0.004047,
            "decimal": 0.004047,
            "sq_meter": 0.0001,
        },
        "district_overrides": {},
    },
    "MH": {
        "state": "MH",
        "state_name": "Maharashtra",
        "default_district": "Nashik",
        "citation": "Maharashtra Mahabhulekh (7/12 Satbara) Guntha-R-Hectare Conversion Table",
        "units_to_hectare": {
            "hectare": 1.0,
            "hectares": 1.0,
            "ha": 1.0,
            "acre": 0.404686,
            "acres": 0.404686,
            "guntha": 0.010117,  # 40 Guntha = 1 Acre = 0.404686 ha
            "gunta": 0.010117,
            "are": 0.01,
            "r": 0.01,
            "bigha": 0.161874,
            "sq_meter": 0.0001,
        },
        "district_overrides": {},
    },
    "TN": {
        "state": "TN",
        "state_name": "Tamil Nadu",
        "default_district": "Thanjavur",
        "citation": "Tamil Nadu Patta/Chitta (e-Services Land Records) Cent-Acre-Hectare Table",
        "units_to_hectare": {
            "hectare": 1.0,
            "hectares": 1.0,
            "ha": 1.0,
            "acre": 0.404686,
            "acres": 0.404686,
            "cent": 0.004047,  # 100 Cents = 1 Acre
            "cents": 0.004047,
            "are": 0.01,
            "ares": 0.01,
            "ground": 0.022297,
            "sq_meter": 0.0001,
        },
        "district_overrides": {},
    },
}

NPCI_VERIFICATION_CHECKLIST: list[str] = [
    "Dial *99*99# from the citizen's Aadhaar-registered mobile number to view current NPCI Aadhaar-bank mapper status.",
    "Or verify online at the official UIDAI Bank Seeding Status portal (myaadhaar.uidai.gov.in) using Aadhaar OTP.",
    "Note: Simply linking Aadhaar to a bank KYC does NOT automatically enable NPCI DBT seeding. If unseeded or mapped to an inactive bank, submit the NPCI Aadhaar Seeding Mandate Form at the active bank branch.",
    "Confirm the IFSC code is post-merger active (especially for merged PSU banks like Allahabad Bank -> Indian Bank, OBC/UBI -> PNB, Syndicate -> Canara).",
]
