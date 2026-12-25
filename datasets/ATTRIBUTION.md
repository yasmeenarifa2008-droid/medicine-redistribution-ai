# MedConnect Public Medicine Catalogue — Attribution & Limitations

## Primary Reference Source: DrugFormDB (3,150 Records)
- **Original Author:** Ahmad Rufai Yusuf (`MARMAR project`)
- **Original Upstream Repository:** https://huggingface.co/datasets/ahruf/DrugFormDB (`SHA: 00510eb1c944f72bbfc65d320ae9317952b668e8`, last modified `2025-02-17`)
- **Imported Mirror Repository:** https://huggingface.co/datasets/VidyaGude/DrugFormDB (`SHA: 91e8f15e7116450b3929c4e577d3f0295b94430f`, last modified `2026-02-18`)
- **Declared License:** MIT License (declared in both Hugging Face YAML metadata and `README.md`)
- **Approval Status:** `APPROVED WITH CONDITIONS` (verified `2026-12-25`)

### Citation
```bibtex
@misc{drugformdb2025,
  title={DrugFormDB: A Dataset for Medication Form Classification},
  author={Ahmad Rufai Yusuf},
  year={2025},
  publisher={Hugging Face},
  howpublished={\url{https://huggingface.co/datasets/ahruf/DrugFormDB}}
}
```

### Important Licensing & Quality Conditions
1. **No standalone `LICENSE` file** exists in either repository (`/raw/main/LICENSE` returns HTTP `404`); MIT licensing is evidenced by the repository card metadata and `README.md`.
2. **Unspecified upstream drug-name corpus:** The README documents the two-stage classification pipeline (GPT-4 initial classification + PubMedBERT validation) but does **not** identify the original source list of the 3,150 medication names.
3. **Model-disagreement review flag:** Of 3,150 imported records, **2,581 (`81.94%`)** had GPT-4/PubMedBERT agreement (`(agreed)`) and **569 (`18.06%`)** disagreed (`(review)`), including **172 (`5.46%`)** with similarity score `< 0.5`.
4. **Missing metadata kept `NULL`:** `composition`, `strength`, `packaging`, and `manufacturer` are **100% absent** in the source and intentionally stored as `NULL` (never fabricated or LLM-filled).
5. **Non-clinical reference metadata ONLY:** Not authoritative for prescribing, diagnosis, dosage determination, or medicine substitution. **Never** creates pharmacy inventory or stock quantities.

## Evaluated & Excluded Sources
- **`revooda/indian-pharma-data`** — **`REJECTED`**: No `README.md`, no `LICENSE`, and no declared license metadata.
- **`zenitsu09/medicine-dataset-v1`** — **`DEFERRED`**: Host card tag states `Apache-2.0`, but `README.md` provides zero upstream provenance for `Medicine_Details.csv.zip`.
