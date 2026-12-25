# MedConnect Datasets & Bulk Download Guide

## 1. Strict 4-Category Data Separation Rules
Keep these dataset types completely separate — **never mix them**:
1. **Public Medicine Catalogue (`catalogue`):** Reference names, compositions, strengths, dosage forms, and packaging from permitted Kaggle/Hugging Face datasets. **NOT proof of live pharmacy inventory.**
2. **Organization-Uploaded Pharmacy Inventory (`inventory`):** Real batch-level stock uploaded by an authenticated `PHARMACY` account. Only these batches can participate in stock reservations and redistribution.
3. **Synthetic Demonstration Data (`seed_synthetic_demo.py`):** Tagged with `is_synthetic=True` and `source_label="SYNTHETIC_DEMO"`. Never presented as live stock.
4. **Confirmed Blood-Bank Availability (`blood_bank`):** Published ONLY by verified `BLOOD_BANK` organizations. NGO leads are stored separately as `NGO_LEAD_UNVERIFIED` and never shown as confirmed stock.

> Raw datasets, large `.csv`/`.xlsx` files, and `kaggle.json` credentials are **gitignored**. Never commit them.

---

## 2. Kaggle Account & Official Windows API Token Setup
1. Create or sign in to a Kaggle account at https://www.kaggle.com/.
2. Open **Settings → API → Create New Token** to download `kaggle.json`.
3. Place `kaggle.json` safely on Windows (outside this repository!):
   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\.kaggle"
   Move-Item "$env:USERPROFILE\Downloads\kaggle.json" "$env:USERPROFILE\.kaggle\kaggle.json"
   ```
4. Never paste your Kaggle username or API key into source code, chat, or GitHub.
5. Install the official Kaggle CLI (optional):
   ```powershell
   .\venv\Scripts\python.exe -m pip install kaggle
   ```

## 3. Using the VS Code Kaggle Pilot Extension
If you installed **Kaggle Pilot** in VS Code:
- Use it to browse/search public datasets, inspect descriptions, file lists, and **license terms** before downloading.
- It does **not** automatically verify legal redistribution rights or normalize data into MedConnect's schema.
- Download permitted CSV/XLSX files into `datasets\raw\` (which is ignored by Git).

## 4. Hugging Face Datasets — Evaluated & Selected Source
See `datasets/license_manifest.json` for full provenance notes:
- **SELECTED — `VidyaGude/DrugFormDB`** (`MIT`, cites upstream `ahruf/DrugFormDB`): 3,150 approved drug form classifications with validation scores; no personal health data or retail pricing. Note: the dataset provides `drug` and `dosage_form` only — `composition`, `strength`, `packaging`, and `manufacturer` are deliberately left blank (`NULL`) rather than fabricated.
- **REJECTED — `revooda/indian-pharma-data`**: No README or declared license metadata; redistribution rights cannot be verified.
- **DEFERRED — `zenitsu09/medicine-dataset-v1`**: Host tag says `Apache-2.0`, but README provides zero upstream source provenance.

### Exact Windows PowerShell Download & Import (DrugFormDB)
```powershell
New-Item -ItemType Directory -Force datasets\raw\DrugFormDB
Invoke-WebRequest `
  -Uri "https://huggingface.co/datasets/VidyaGude/DrugFormDB/resolve/main/validation_summary.csv" `
  -OutFile "datasets\raw\DrugFormDB\validation_summary.csv"
Invoke-WebRequest `
  -Uri "https://huggingface.co/datasets/VidyaGude/DrugFormDB/resolve/main/clean_classifications.json" `
  -OutFile "datasets\raw\DrugFormDB\clean_classifications.json"

# Idempotent import into medicine_catalogue ONLY (never touches medicine_batches!):
.\venv\Scripts\python.exe datasets\import_drugformdb.py
```
Re-running `import_drugformdb.py` skips existing `(normalized_name, source_name)` rows and reports `accepted: 0, deduplicated: 3150`.

## 5. Importing Other Downloaded CSV/XLSX Files into MedConnect
1. Always inspect column headers and check for missing/invalid values first.
2. Run the importer from the repository root:
   ```powershell
   # Public medicine catalogue (reference metadata ONLY — never creates stock!)
   .\venv\Scripts\python.exe datasets\import_dataset.py --file datasets\raw\your_catalogue.csv --type catalogue --source "kaggle:<dataset-slug>" --license "<verified-license>"
   ```
3. Verify catalogue records via the authenticated endpoints:
   - `GET /api/imports/catalogue?q=lepirudin&dosage_form=injection`
   - `GET /api/imports/catalogue/{id}`
4. Pharmacies upload their **own** live stock through **Inventory → Bulk CSV/XLSX** (preview → column mapping → confirm → download `errors.csv` for failed/duplicate rows).

## 6. Synthetic Demo Seeder (Local Testing Only)
```powershell
.\venv\Scripts\python.exe datasets\seed_synthetic_demo.py
```
Adds clearly labelled synthetic catalogue entries and `SYNTHETIC_DEMO` blood-bank rows (excluded from `verified_only=true` searches by default).
