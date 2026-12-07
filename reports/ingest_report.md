# Ingest report

Generated: `2026-12-07T06:36:36+00:00`  
Corpus hash: `708fa85a1b8226a5…`

## Totals

- requested: 34
- downloaded: 34
- ingested: 34
- failed: 0
- duplicates removed: 0
- chunks: 5573
- chunks missing section: 0
- chunks missing page: 0
- post-index PII hits: 0 across 5573 chunks
- synthetic PII self-test: passed (5 identifiers redacted)
- synthetic OCR self-test: passed (word recall 100% on an image-only page)

## Documents

| doc | category | pages | OCR pages | chunks | PII redactions |
|---|---|---:|---:|---:|---:|
| `apy_circular` | scheme | 1 | 0 | 2 | 0 |
| `apy_details` | scheme | 4 | 0 | 11 | 0 |
| `apy_pop_guidelines` | scheme | 21 | 0 | 88 | 0 |
| `hdfc_ergo_group_health` | insurance | 87 | 0 | 549 | 0 |
| `icici_fair_practices` | loan | 6 | 1 | 26 | 0 |
| `nivabupa_health_assurance` | insurance | 36 | 0 | 332 | 0 |
| `nps_charges` | scheme | 2 | 0 | 8 | 0 |
| `nps_lite_guidelines` | scheme | 19 | 0 | 77 | 0 |
| `pmay_operational_guidelines` | scheme | 92 | 0 | 369 | 0 |
| `pmay_updated_guidelines` | scheme | 94 | 2 | 380 | 1 |
| `pmjjby_faq` | scheme | 6 | 0 | 20 | 0 |
| `pmjjby_rules` | scheme | 3 | 0 | 13 | 0 |
| `pmsby_faq` | scheme | 6 | 0 | 22 | 0 |
| `pmsby_rules` | scheme | 3 | 0 | 11 | 0 |
| `rbi_kfs_annex` | loan | 3 | 0 | 9 | 0 |
| `rbi_kfs_loans` | loan | 8 | 0 | 26 | 0 |
| `sbi_general_group_health` | insurance | 19 | 0 | 462 | 0 |
| `sbi_home_loan_mitc` | loan | 4 | 0 | 26 | 0 |
| `tata_accident_guard` | insurance | 22 | 0 | 121 | 0 |
| `tata_arogya_sanjeevani` | insurance | 28 | 0 | 248 | 0 |
| `tata_auto_private_car` | insurance | 17 | 0 | 34 | 0 |
| `tata_bharat_griha_raksha` | insurance | 21 | 0 | 92 | 0 |
| `tata_bharat_griha_raksha_micro` | insurance | 16 | 0 | 82 | 0 |
| `tata_bharat_yatra` | insurance | 35 | 1 | 286 | 0 |
| `tata_criti_medicare` | insurance | 68 | 0 | 300 | 0 |
| `tata_domestic_travel` | insurance | 31 | 0 | 158 | 0 |
| `tata_group_medicare_360` | insurance | 71 | 0 | 433 | 0 |
| `tata_group_medicare_micro` | insurance | 26 | 0 | 147 | 0 |
| `tata_health_super_charge` | insurance | 60 | 0 | 243 | 0 |
| `tata_janata_personal_accident` | insurance | 23 | 0 | 65 | 0 |
| `tata_medicare` | insurance | 49 | 0 | 198 | 0 |
| `tata_medicare_platinum` | insurance | 40 | 0 | 205 | 0 |
| `tata_medicare_premier` | insurance | 60 | 0 | 287 | 0 |
| `tata_medicare_select` | insurance | 44 | 0 | 243 | 0 |

## Notes

- Source PDFs are not committed (`data/raw/` is gitignored).
- OCR runs only when a page's text layer has fewer than 80 alphanumeric characters.
- A chunk never spans pages, so a page citation is always accurate.
- PII is redacted before chunking; the post-index scan is a safety net, not the control.
