"""Deterministic Root-of-Trust selector, cross-document reconciler, and artifact builder."""

from __future__ import annotations

import re

from app.data.seed_rules import NPCI_VERIFICATION_CHECKLIST
from app.schemas import (
    ChecklistItem,
    ComparisonRow,
    CorrectionFormField,
    DocType,
    ExtractedDocument,
    GeneratedArtifacts,
    LandConversionSummary,
    OverallVerdict,
    SchemeCode,
    StateCode,
)
from app.tools.land_units import convert_land_area_to_hectares
from app.tools.phonetic import compare_indian_names

# Legacy PSU bank IFSC prefixes merged into anchor banks (frequent silent DBT rejection cause)
_LEGACY_MERGED_IFSC_PREFIXES: dict[str, str] = {
    "ALLA": "Allahabad Bank merged into Indian Bank (new IFSC starts with IDIB)",
    "ORBC": "Oriental Bank of Commerce merged into PNB (new IFSC starts with PUNB)",
    "UTBI": "United Bank of India merged into PNB (new IFSC starts with PUNB)",
    "SYNB": "Syndicate Bank merged into Canara Bank (new IFSC starts with CNRB)",
    "CORP": "Corporation Bank merged into Union Bank of India (new IFSC starts with UBIN)",
    "ANDB": "Andhra Bank merged into Union Bank of India (new IFSC starts with UBIN)",
    "VIJB": "Vijaya Bank merged into Bank of Baroda (new IFSC starts with BARB)",
    "BKDN": "Dena Bank merged into Bank of Baroda (new IFSC starts with BARB)",
}

_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def select_root_of_trust(docs: list[ExtractedDocument], rule_def: dict) -> tuple[DocType, str]:
    """Pick the Root-of-Trust document according to scheme priority rules."""
    present_types = {d.doc_type for d in docs}
    priority: list[DocType] = rule_def.get(
        "root_of_trust_priority", ["aadhaar", "khatauni", "bank_passbook", "ration_card"]
    )
    for candidate in priority:
        if candidate in present_types:
            return (
                candidate,
                f"Selected '{candidate}' as Root-of-Trust per {rule_def['scheme']} priority order "
                f"({' > '.join(priority)}).",
            )
    fallback = docs[0].doc_type if docs else "aadhaar"
    return fallback, "Defaulted Root-of-Trust to first available uploaded document."


def _check_ifsc(ifsc: str | None) -> tuple[bool, str]:
    if not ifsc:
        return False, "IFSC code missing on bank passbook."
    clean = ifsc.strip().upper()
    prefix = clean[:4]
    if prefix in _LEGACY_MERGED_IFSC_PREFIXES:
        return False, f"Legacy merged-bank IFSC '{clean}' detected: {_LEGACY_MERGED_IFSC_PREFIXES[prefix]}."
    if not _IFSC_RE.match(clean):
        return False, f"IFSC '{clean}' does not match valid 11-character RBI format (AAAA0XXXXXX)."
    return True, f"IFSC '{clean}' format is valid."


def reconcile_documents(
    docs: list[ExtractedDocument],
    scheme: SchemeCode,
    state: StateCode,
    district: str,
    rule_def: dict,
    land_table: dict,
) -> tuple[
    DocType,
    str,
    LandConversionSummary | None,
    list[ComparisonRow],
    OverallVerdict,
    list[str],
    GeneratedArtifacts,
]:
    """Run deterministic cross-document reconciliation and build rule-cited outputs."""
    rot_doc_type, rot_rationale = select_root_of_trust(docs, rule_def)
    doc_map: dict[str, ExtractedDocument] = {d.doc_type: d for d in docs}
    rot_doc = doc_map.get(rot_doc_type)

    rows: list[ComparisonRow] = []
    corrections: list[CorrectionFormField] = []
    checklist: list[ChecklistItem] = []
    land_summary: LandConversionSummary | None = None

    checks_by_field = {chk["field"]: chk for chk in rule_def.get("checks", [])}

    # --- 1. Holder Name Reconciliation (Phonetic + Script aware) ---
    name_rule = checks_by_field.get(
        "holder_name",
        {
            "rule_id": f"{scheme}-NAME-001",
            "severity_on_mismatch": "BLOCKER",
            "severity_on_phonetic_drift": "WARNING",
            "citation": f"{scheme} Aadhaar/DBT Beneficiary Name Match Guideline",
            "office": "CSC Center",
        },
    )
    rot_name = rot_doc.holder_name if rot_doc else None
    name_values = {d.doc_type: (d.holder_name or d.holder_name_local) for d in docs}

    worst_name_status = "MATCH"
    min_sim = 1.0
    mismatched_docs: list[tuple[str, str, str, float]] = []

    for d in docs:
        if d.doc_type == rot_doc_type:
            continue
        candidate_name = d.holder_name or d.holder_name_local
        cmp = compare_indian_names(rot_name, candidate_name)
        sim = float(cmp["similarity"])
        min_sim = min(min_sim, sim)
        if cmp["status"] == "MISMATCH":
            worst_name_status = "MISMATCH"
            mismatched_docs.append((d.doc_type, candidate_name or "MISSING", "MISMATCH", sim))
        elif cmp["status"] == "PHONETIC_DRIFT":
            if worst_name_status != "MISMATCH":
                worst_name_status = "PHONETIC_DRIFT"
            mismatched_docs.append((d.doc_type, candidate_name or "MISSING", "PHONETIC_DRIFT", sim))
        elif cmp["status"] == "MISSING":
            if worst_name_status == "MATCH":
                worst_name_status = "MISSING"
            mismatched_docs.append((d.doc_type, "MISSING", "MISSING", 0.0))

    if worst_name_status == "MISMATCH":
        name_sev = name_rule["severity_on_mismatch"]
        exp_en = (
            f"Beneficiary name mismatch against Root-of-Trust ({rot_doc_type}: '{rot_name}'). "
            f"Affected: {', '.join(f'{dt} ({val})' for dt, val, _, _ in mismatched_docs)}."
        )
        exp_hi = (
            f"आधार/मुख्य दस्तावेज़ ({rot_name}) से अन्य दस्तावेज़ों का नाम मेल नहीं खाता। "
            f"प्रभावित: {', '.join(f'{dt} ({val})' for dt, val, _, _ in mismatched_docs)}।"
        )
    elif worst_name_status == "PHONETIC_DRIFT":
        name_sev = name_rule["severity_on_phonetic_drift"]
        exp_en = (
            f"Phonetic/transliteration spelling drift detected vs {rot_doc_type} ('{rot_name}'). "
            f"PFMS/eKYC exact-string matching often rejects spelling or spacing variations."
        )
        exp_hi = (
            f"नाम में वर्तनी/ध्वन्यात्मक अंतर पाया गया ({rot_name} के मुकाबले)। "
            f"PFMS और eKYC पोर्टल अक्सर इस अंतर के कारण आवेदन अस्वीकार कर देते हैं।"
        )
    elif worst_name_status == "MISSING":
        name_sev = "WARNING"
        exp_en = "Beneficiary name could not be extracted cleanly from one or more documents; verify manually."
        exp_hi = "एक या अधिक दस्तावेज़ों में नाम स्पष्ट नहीं है; कृपया मैन्युअल जाँच करें।"
    else:
        name_sev = "INFO"
        exp_en = f"All uploaded documents match Root-of-Trust name '{rot_name}'."
        exp_hi = f"सभी दस्तावेज़ों में नाम '{rot_name}' समान है।"

    rows.append(
        ComparisonRow(
            field_name="Beneficiary Name (holder_name)",
            root_of_trust_value=rot_name,
            values_by_doc=name_values,
            status=worst_name_status,  # type: ignore[arg-type]
            severity=name_sev,
            phonetic_similarity=round(min_sim, 3) if docs else None,
            rule_id=name_rule["rule_id"],
            rule_citation=name_rule["citation"],
            explanation_en=exp_en,
            explanation_hi=exp_hi,
            recommended_office=name_rule["office"],
        )
    )

    for dt, bad_val, st, _ in mismatched_docs:
        office = (
            "Bank Branch"
            if dt == "bank_passbook"
            else "Tehsil / Lekhpal"
            if dt == "khatauni"
            else "Food & Civil Supplies"
            if dt == "ration_card"
            else "UIDAI / Aadhaar Seva Kendra"
        )
        corrections.append(
            CorrectionFormField(
                target_document=dt,
                field_to_correct="Holder Name",
                current_value=bad_val,
                corrected_value_from_rot=rot_name or "VERIFY",
                supporting_proof=f"{rot_doc_type} (Root-of-Trust) + Self-Declaration Affidavit",
                office=office,
            )
        )
        checklist.append(
            ChecklistItem(
                priority="HIGH" if st == "MISMATCH" else "MEDIUM",
                office=office,  # type: ignore[arg-type]
                action_en=f"Align holder name on {dt} from '{bad_val}' to '{rot_name}' to prevent PFMS/eKYC rejection.",
                action_hi=f"{dt} पर नाम '{bad_val}' से सुधार कर '{rot_name}' करवाएँ ताकि आवेदन रद्द न हो।",
                documents_to_carry=[f"Original {rot_doc_type}", f"Original {dt}", "Signed Bilingual Affidavit"],
                rule_id=name_rule["rule_id"],
            )
        )

    # --- 2. Father / Spouse Name Check ---
    father_rule = checks_by_field.get(
        "father_or_spouse_name",
        {
            "rule_id": f"{scheme}-FATHER-002",
            "severity_on_mismatch": "WARNING",
            "severity_on_phonetic_drift": "INFO",
            "citation": f"{scheme} Parentage / Household Head Cross-Check",
            "office": "Tehsil / Lekhpal",
        },
    )
    rot_father = rot_doc.father_or_spouse_name if rot_doc else None
    father_vals = {d.doc_type: d.father_or_spouse_name for d in docs if d.father_or_spouse_name}
    if rot_father and len(father_vals) >= 2:
        f_status = "MATCH"
        f_min_sim = 1.0
        for dt, fval in father_vals.items():
            if dt == rot_doc_type:
                continue
            cmp = compare_indian_names(rot_father, fval)
            f_min_sim = min(f_min_sim, float(cmp["similarity"]))
            if cmp["status"] == "MISMATCH":
                f_status = "MISMATCH"
                corrections.append(
                    CorrectionFormField(
                        target_document=dt,
                        field_to_correct="Father / Spouse Name",
                        current_value=fval or "MISSING",
                        corrected_value_from_rot=rot_father,
                        supporting_proof=f"{rot_doc_type} + Self-Declaration Affidavit",
                        office=father_rule["office"],
                    )
                )
            elif cmp["status"] == "PHONETIC_DRIFT" and f_status != "MISMATCH":
                f_status = "PHONETIC_DRIFT"
        f_sev = (
            father_rule["severity_on_mismatch"]
            if f_status == "MISMATCH"
            else father_rule["severity_on_phonetic_drift"]
            if f_status == "PHONETIC_DRIFT"
            else "INFO"
        )
        rows.append(
            ComparisonRow(
                field_name="Father / Spouse Name",
                root_of_trust_value=rot_father,
                values_by_doc={d.doc_type: d.father_or_spouse_name for d in docs},
                status=f_status,  # type: ignore[arg-type]
                severity=f_sev,
                phonetic_similarity=round(f_min_sim, 3),
                rule_id=father_rule["rule_id"],
                rule_citation=father_rule["citation"],
                explanation_en=(
                    f"Parent/spouse name status: {f_status} compared to {rot_doc_type} ('{rot_father}')."
                ),
                explanation_hi=(
                    f"पिता/पति के नाम की स्थिति: {f_status} ({rot_doc_type}: '{rot_father}' के अनुसार)।"
                ),
                recommended_office=father_rule["office"],
            )
        )

    # --- 3. Bank Passbook, IFSC & NPCI/DBT Seeding Risk Check ---
    bank_rule = checks_by_field.get(
        "bank_dbt_seeding",
        {
            "rule_id": f"{scheme}-BANK-003",
            "severity_on_mismatch": "BLOCKER",
            "severity_on_phonetic_drift": "WARNING",
            "citation": "DBT Bharat & NPCI Aadhaar Payment Bridge (APB) Mandate",
            "office": "Bank Branch",
        },
    )
    passbook = doc_map.get("bank_passbook")
    if passbook is None:
        rows.append(
            ComparisonRow(
                field_name="Bank Passbook & NPCI DBT Seeding",
                root_of_trust_value=None,
                values_by_doc={"bank_passbook": None},
                status="MISSING",
                severity="BLOCKER",
                rule_id=bank_rule["rule_id"],
                rule_citation=bank_rule["citation"],
                explanation_en="Bank passbook was not uploaded. DBT payouts require an active Aadhaar-seeded account.",
                explanation_hi="बैंक पासबुक अपलोड नहीं की गई है। DBT भुगतान के लिए आधार-सीडेड बैंक खाता आवश्यक है।",
                recommended_office="Bank Branch",
            )
        )
        checklist.append(
            ChecklistItem(
                priority="HIGH",
                office="Bank Branch",
                action_en="Provide active bank passbook with updated IFSC and verify NPCI Aadhaar DBT seeding.",
                action_hi="सक्रिय बैंक पासबुक (नए IFSC सहित) लाएँ और NPCI आधार DBT सीडिंग की पुष्टि करें।",
                documents_to_carry=["Original Aadhaar", "Bank Passbook"],
                rule_id=bank_rule["rule_id"],
            )
        )
    else:
        ifsc_ok, ifsc_msg = _check_ifsc(passbook.ifsc_code)
        seeding_risk = not ifsc_ok or passbook.dbt_seeding_hint == "RISK_DETECTED"
        seeding_unconfirmed = passbook.dbt_seeding_hint == "UNCONFIRMED"

        if seeding_risk:
            b_status = "MISMATCH"
            b_sev = "BLOCKER"
            b_en = (
                f"{ifsc_msg} DBT transfer will fail until IFSC/NPCI seeding is updated. "
                "Note: Live NPCI status cannot be checked automatically; verify via *99*99# or bank branch."
            )
            b_hi = (
                f"बैंक IFSC या NPCI DBT सीडिंग में त्रुटि ({passbook.ifsc_code})। "
                "नए IFSC और NPCI मैपर अपडेट के बिना DBT राशि अटक सकती है।"
            )
            corrections.append(
                CorrectionFormField(
                    target_document="bank_passbook",
                    field_to_correct="IFSC / NPCI Aadhaar Seeding Mandate",
                    current_value=f"{passbook.ifsc_code or 'MISSING'} ({passbook.account_masked or 'XXXX'})",
                    corrected_value_from_rot="Active Post-Merger IFSC + NPCI APB Seeding Enabled",
                    supporting_proof="Aadhaar Card + NPCI Aadhaar Seeding Mandate Form",
                    office="Bank Branch",
                )
            )
            checklist.append(
                ChecklistItem(
                    priority="HIGH",
                    office="Bank Branch",
                    action_en=f"Resolve bank DBT issue: {ifsc_msg} Submit NPCI Aadhaar Seeding Mandate Form.",
                    action_hi="बैंक शाखा में नया IFSC पासबुक अपडेट कराएँ और NPCI आधार सीडिंग फॉर्म जमा करें।",
                    documents_to_carry=["Original Aadhaar", "Bank Passbook", "NPCI Mandate Form"],
                    rule_id=bank_rule["rule_id"],
                )
            )
        elif seeding_unconfirmed:
            b_status = "NEEDS_HUMAN_REVIEW"
            b_sev = "WARNING"
            b_en = (
                f"{ifsc_msg} Passbook alone cannot prove live NPCI Aadhaar-bank mapper status. "
                "Citizen MUST confirm via *99*99# or UIDAI Bank Seeding portal before filing."
            )
            b_hi = (
                f"IFSC ({passbook.ifsc_code}) सही है, लेकिन लाइव NPCI आधार सीडिंग की पुष्टि पासबुक से नहीं होती। "
                "कृपया *99*99# डायल कर या UIDAI पोर्टल से पुष्टि करें।"
            )
            checklist.append(
                ChecklistItem(
                    priority="MEDIUM",
                    office="Bank Branch",
                    action_en="Verify live NPCI Aadhaar-bank seeding via *99*99# or UIDAI portal; submit mandate form if unseeded.",
                    action_hi="*99*99# डायल कर NPCI बैंक सीडिंग जाँचें; यदि सीडेड न हो तो बैंक में फॉर्म जमा करें।",
                    documents_to_carry=["Aadhaar-linked Mobile Phone", "Bank Passbook"],
                    rule_id=bank_rule["rule_id"],
                )
            )
        else:
            b_status = "MATCH"
            b_sev = "INFO"
            b_en = f"{ifsc_msg} Passbook indicates Aadhaar linkage; still recommend confirming via *99*99#."
            b_hi = f"IFSC ({passbook.ifsc_code}) मान्य है। फिर भी *99*99# से NPCI सीडिंग की पुष्टि कर लें।"

        rows.append(
            ComparisonRow(
                field_name="Bank IFSC & NPCI DBT Seeding",
                root_of_trust_value=f"{passbook.bank_name or 'Bank'} / {passbook.ifsc_code or 'N/A'} ({passbook.account_masked or 'XXXX'})",
                values_by_doc={"bank_passbook": f"IFSC: {passbook.ifsc_code}, Acct: {passbook.account_masked}, Hint: {passbook.dbt_seeding_hint}"},
                status=b_status,  # type: ignore[arg-type]
                severity=b_sev,
                rule_id=bank_rule["rule_id"],
                rule_citation=bank_rule["citation"],
                explanation_en=b_en,
                explanation_hi=b_hi,
                recommended_office="Bank Branch",
            )
        )

    # --- 4. Regional Land-Unit Conversion (Khatauni / Bhulekh) ---
    khatauni = doc_map.get("khatauni")
    land_rule = checks_by_field.get(
        "land_area_hectares",
        {
            "rule_id": f"{scheme}-LAND-004",
            "severity_on_mismatch": "BLOCKER",
            "citation": f"{scheme} Standardized Hectare Landholding Verification",
            "office": "Tehsil / Lekhpal",
        },
    )
    if rule_def.get("requires_land_record", False) or khatauni is not None:
        if khatauni is None:
            rows.append(
                ComparisonRow(
                    field_name="Land Record (Khatauni / Bhulekh)",
                    root_of_trust_value=None,
                    values_by_doc={"khatauni": None},
                    status="MISSING",
                    severity="BLOCKER",
                    rule_id=land_rule["rule_id"],
                    rule_citation=land_rule["citation"],
                    explanation_en=f"{scheme} requires certified landholding records (Khatauni/RoR) converted to hectares.",
                    explanation_hi=f"{scheme} के लिए खतौनी/भूलेख रिकॉर्ड (हेक्टेयर में) अनिवार्य है।",
                    recommended_office="Tehsil / Lekhpal",
                )
            )
            checklist.append(
                ChecklistItem(
                    priority="HIGH",
                    office="Tehsil / Lekhpal",
                    action_en="Obtain digitally signed Khatauni / Bhulekh copy from Tehsil or Bhulekh portal.",
                    action_hi="तहसील या भूलेख पोर्टल से प्रमाणित खतौनी की प्रति प्राप्त करें।",
                    documents_to_carry=["Aadhaar Card", "Khata / Khasra Number"],
                    rule_id=land_rule["rule_id"],
                )
            )
        else:
            raw_land = khatauni.land_area_raw or (
                f"{khatauni.land_area_value} {khatauni.land_area_unit}"
                if khatauni.land_area_value and khatauni.land_area_unit
                else ""
            )
            land_summary = convert_land_area_to_hectares(
                raw_expression=raw_land,
                state=state,
                district=district,
                min_required_hectares=float(rule_def.get("min_land_hectares", 0.01)),
                land_table_override=land_table,
            )
            khatauni.land_area_hectares = land_summary.hectares
            land_ok = land_summary.hectares >= float(rule_def.get("min_land_hectares", 0.01))
            rows.append(
                ComparisonRow(
                    field_name="Land Area (Regional Unit -> Hectares)",
                    root_of_trust_value=f"{land_summary.hectares:.4f} ha",
                    values_by_doc={"khatauni": f"{raw_land} -> {land_summary.hectares:.4f} ha"},
                    status="MATCH" if land_ok else "MISMATCH",
                    severity="INFO" if land_ok else "BLOCKER",
                    rule_id=land_rule["rule_id"],
                    rule_citation=f"{land_rule['citation']} | {land_summary.rule_citation}",
                    explanation_en=f"Converted '{raw_land}' using {state} revenue table: {land_summary.conversion_formula}.",
                    explanation_hi=f"{state} राजस्व मानक के अनुसार '{raw_land}' = {land_summary.hectares:.4f} हेक्टेयर। पोर्टल में हेक्टेयर मान ही भरें।",
                    recommended_office="Tehsil / Lekhpal",
                )
            )

    # --- 5. District Consistency Check ---
    addr_rule = checks_by_field.get(
        "district",
        {
            "rule_id": f"{scheme}-ADDR-005",
            "severity_on_mismatch": "WARNING",
            "severity_on_phonetic_drift": "INFO",
            "citation": f"{scheme} District Nodal Routing Verification",
            "office": "CSC Center",
        },
    )
    districts = {d.doc_type: d.district for d in docs if d.district}
    unique_districts = {v.strip().lower() for v in districts.values() if v}
    if len(unique_districts) > 1:
        rows.append(
            ComparisonRow(
                field_name="District / Jurisdiction",
                root_of_trust_value=rot_doc.district if rot_doc else district,
                values_by_doc={d.doc_type: d.district for d in docs},
                status="MISMATCH",
                severity=addr_rule["severity_on_mismatch"],
                rule_id=addr_rule["rule_id"],
                rule_citation=addr_rule["citation"],
                explanation_en=f"Conflicting districts across documents: {districts}. Verify state nodal routing.",
                explanation_hi=f"दस्तावेज़ों में अलग-अलग जिले दर्ज हैं ({districts})। सही जिले का चयन सुनिश्चित करें।",
                recommended_office="CSC Center",
            )
        )
    elif districts:
        rows.append(
            ComparisonRow(
                field_name="District / Jurisdiction",
                root_of_trust_value=next(iter(districts.values())),
                values_by_doc={d.doc_type: d.district for d in docs},
                status="MATCH",
                severity="INFO",
                rule_id=addr_rule["rule_id"],
                rule_citation=addr_rule["citation"],
                explanation_en=f"District matches consistently ({next(iter(districts.values()))}).",
                explanation_hi=f"सभी दस्तावेज़ों में जिला ({next(iter(districts.values()))}) समान है।",
                recommended_office="CSC Center",
            )
        )

    # --- 6. Overall Verdict with Mandatory Citations ---
    blocker_rows = [r for r in rows if r.severity == "BLOCKER"]
    warning_rows = [r for r in rows if r.severity == "WARNING"]
    low_conf_docs = [d for d in docs if d.needs_human_review or d.confidence < 0.7]

    if blocker_rows:
        verdict: OverallVerdict = "FIX_REQUIRED"
    elif low_conf_docs or any(r.status == "NEEDS_HUMAN_REVIEW" for r in rows) or warning_rows:
        verdict = "HUMAN_REVIEW"
    else:
        verdict = "READY"

    citations = [f"{r.rule_id}: {r.rule_citation}" for r in (blocker_rows or warning_rows or rows)]

    # Always include a final CSC pre-submission verification item
    checklist.append(
        ChecklistItem(
            priority="LOW",
            office="CSC Center",
            action_en=f"Review masked comparison matrix and enter standardized hectare value ({land_summary.hectares:.4f} ha) during assisted {scheme} portal filing."
            if land_summary
            else f"Review masked comparison matrix with citizen before assisted {scheme} portal filing.",
            action_hi=f"{scheme} आवेदन भरने से पहले इस रिपोर्ट और संशोधित विवरण की जाँच नागरिक के साथ करें।",
            documents_to_carry=["Printed KagazSetu Reconciliation Report", "Original Documents"],
            rule_id=rows[0].rule_id if rows else f"{scheme}-CHECK",
        )
    )

    # --- 7. Bilingual Self-Declaration Affidavit Draft (Strictly Masked IDs) ---
    citizen_name = rot_name or "[CITIZEN NAME]"
    father_name = rot_father or "[FATHER / SPOUSE NAME]"
    masked_aadhaar = (doc_map["aadhaar"].aadhaar_masked if "aadhaar" in doc_map and doc_map["aadhaar"].aadhaar_masked else "XXXX-XXXX-XXXX")
    variant_names = sorted({v for v in name_values.values() if v and v != citizen_name})
    variant_str = ", ".join(f"'{v}'" for v in variant_names) if variant_names else "minor clerical variations"

    affidavit_en = (
        f"SELF-DECLARATION AFFIDAVIT (ONE AND THE SAME PERSON)\n"
        f"[DRAFT FOR HUMAN REVIEW — NOT AUTO-SUBMITTED]\n\n"
        f"I, {citizen_name}, son/daughter/spouse of {father_name}, resident of District {district}, State {state}, "
        f"holding Masked Aadhaar {masked_aadhaar}, do hereby solemnly affirm and declare as under:\n"
        f"1. That I am applying for the {rule_def['display_name_en']} ({scheme}) welfare scheme.\n"
        f"2. That my true and correct name as recorded on my Root-of-Trust document ({rot_doc_type}) is '{citizen_name}'.\n"
        f"3. That due to clerical/transliteration variations, my name appears as {variant_str} in supporting records, "
        f"and all such entries refer to one and the same person, namely myself.\n"
        + (
            f"4. That my agricultural landholding recorded on Khatauni as '{land_summary.raw_expression}' "
            f"corresponds to {land_summary.hectares:.4f} hectares per {land_summary.rule_citation}.\n"
            if land_summary
            else ""
        )
        + f"\nVerification: Verified that the contents of this declaration are true to the best of my knowledge.\n"
        f"Signature / Thumb Impression of Deponent: _______________________  Date: ____________"
    )

    affidavit_hi = (
        f"स्व-घोषणा शपथ पत्र (एक ही व्यक्ति होने का प्रमाण)\n"
        f"[मानवीय समीक्षा हेतु प्रारूप — स्वतः जमा नहीं किया गया]\n\n"
        f"मैं, {citizen_name}, पुत्र/पुत्री/पत्नी {father_name}, निवासी जिला {district}, राज्य {state}, "
        f"मास्क्ड आधार संख्या {masked_aadhaar}, सत्यनिष्ठा से घोषणा करता/करती हूँ कि:\n"
        f"1. मैं {rule_def['display_name_hi']} ({scheme}) योजना के अंतर्गत आवेदन कर रहा/रही हूँ।\n"
        f"2. मेरे मुख्य दस्तावेज़ ({rot_doc_type}) के अनुसार मेरा सही नाम '{citizen_name}' है।\n"
        f"3. लिपिकीय/वर्तनी त्रुटि के कारण अन्य दस्तावेज़ों में मेरा नाम {variant_str} दर्ज है, जो एक ही व्यक्ति (स्वयं मेरे) के नाम हैं।\n"
        + (
            f"4. मेरी खतौनी में दर्ज भूमि '{land_summary.raw_expression}' का मानक क्षेत्रफल {land_summary.hectares:.4f} हेक्टेयर है।\n"
            if land_summary
            else ""
        )
        + f"\nसत्यापन: उपरोक्त सभी तथ्य मेरी जानकारी के अनुसार सत्य हैं।\n"
        f"आवेदक के हस्ताक्षर / अंगूठे का निशान: _______________________  दिनांक: ____________"
    )

    artifacts = GeneratedArtifacts(
        correction_form=corrections,
        bilingual_affidavit_en=affidavit_en,
        bilingual_affidavit_hi=affidavit_hi,
        action_checklist=checklist,
        npci_verification_steps=list(NPCI_VERIFICATION_CHECKLIST),
    )

    return rot_doc_type, rot_rationale, land_summary, rows, verdict, citations, artifacts
