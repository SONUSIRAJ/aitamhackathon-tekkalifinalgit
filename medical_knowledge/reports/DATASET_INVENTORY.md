# Inochi — Validated Dataset Inventory
_Generated: 2026-12-25 09:06 UTC_

## CDC NHANES (CBC, Ferritin, Folate, Vitamin B12, HbA1c, Glucose, Diabetes, Kidney, Liver, Thyroid, BP, Lipids, Demographics) (`nhanes_core`)
- **Categories:** diabetes, kidney, liver, thyroid, anaemia, cardiovascular
- **Version:** 2021-2023 (_L), 2017-2018 (_J), 2013-2014 (_H), 2011-2012 (_G) | **License:** Public Domain (U.S. Government — CDC/NCHS)
- **Official Source:** https://wwwn.cdc.gov/nchs/nhanes/default.aspx
- **Population:** U.S. non-institutionalized civilian population (weighted national survey; note population differences vs Indian cohorts)
- **Limitations / Biases:** Cross-sectional survey (not longitudinal diagnosis); some panels come from different cycles (Vitamin B12 2013-2014, Thyroid 2011-2012, Biochemistry 2017-2018) so do not blindly join SEQN across cycles.
- **Storage:** `raw/anaemia/nhanes_core/` (13.19 MB) · `extracted/anaemia/nhanes_core/` (13.19 MB)
- **Validation:** 17/17 checked files readable (total 17 files)
  - `anaemia/nhanes_core/ALB_CR_L.xpt` (0.52 MB) — 8,493 rows × 8 cols OK
  - `anaemia/nhanes_core/BIOPRO_J.xpt` (2.01 MB) — 6,401 rows × 41 cols OK
  - `anaemia/nhanes_core/BIOPRO_L.xpt` (2.31 MB) — 7,199 rows × 42 cols OK
  - `anaemia/nhanes_core/BPXO_L.xpt` (0.66 MB) — 7,801 rows × 12 cols OK
  - `anaemia/nhanes_core/CBC_L.xpt` (1.54 MB) — 8,727 rows × 23 cols OK
  - `anaemia/nhanes_core/DEMO_L.xpt` (2.46 MB) — 11,933 rows × 27 cols OK
  - `anaemia/nhanes_core/DIQ_L.xpt` (0.81 MB) — 11,744 rows × 9 cols OK
  - `anaemia/nhanes_core/FERTIN_L.xpt` (0.08 MB) — 2,564 rows × 4 cols OK
  - `anaemia/nhanes_core/FOLATE_L.xpt` (0.27 MB) — 8,727 rows × 4 cols OK
  - `anaemia/nhanes_core/FOLFMS_L.xpt` (1.07 MB) — 8,727 rows × 16 cols OK
  - `anaemia/nhanes_core/GHB_L.xpt` (0.17 MB) — 7,199 rows × 3 cols OK
  - `anaemia/nhanes_core/GLU_L.xpt` (0.12 MB) — 3,996 rows × 4 cols OK

## Diabetes 130-US Hospitals (1999-2008) (`diabetes_130_us`)
- **Categories:** diabetes
- **Version:** UCI #296 | **License:** CC BY 4.0
- **Official Source:** https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008
- **Population:** U.S. inpatient hospital encounters with diabetes (1999-2008, 130 hospitals)
- **Limitations / Biases:** Historical inpatient cohort (1999-2008); reflects outdated prescribing (e.g. lacks modern SGLT2i/GLP-1RA usage) and hospital readmission outcomes, not outpatient diagnosis.
- **Storage:** `raw/diabetes/diabetes_130_us/` (3.02 MB) · `extracted/diabetes/diabetes_130_us/` (18.27 MB)
- **Validation:** 2/2 checked files readable (total 2 files)
  - `diabetes/diabetes_130_us/diabetic_data.csv` (18.27 MB) — 101,766 rows × 50 cols OK
  - `diabetes/diabetes_130_us/IDS_mapping.csv` (0.00 MB) — 67 rows × 2 cols OK

## ICMR-INDIAB (`icmr_indiab`)
- **Categories:** diabetes
- **Version:** ICMR NHRDR release | **License:** ICMR Secondary Data Sharing Policy (approval required)
- **Official Source:** https://nhrdr.icmr.org.in/datasets/icmr-indiab
- **Population:** Indian adults across states/UTs (urban & rural)
- **Limitations / Biases:** Requires verified registration and ICMR data-sharing approval; raw files not publicly downloadable.
- **Storage:** `raw/diabetes/icmr_indiab/` (0.00 MB) · `extracted/diabetes/icmr_indiab/` (0.00 MB)

## UCI Heart Disease (`uci_heart_disease`)
- **Categories:** cardiovascular
- **Version:** UCI #45 | **License:** CC BY 4.0
- **Official Source:** https://archive.ics.uci.edu/dataset/45/heart+disease
- **Population:** Cleveland, Hungarian, Switzerland, and VA Long Beach cohorts (n=303 Cleveland subset commonly cited)
- **Limitations / Biases:** Small historical 1988 angiographic cohort; skewed sex/age distribution; cannot be used for clinical diagnosis.
- **Storage:** `raw/cardiovascular/uci_heart_disease/` (0.12 MB) · `extracted/cardiovascular/uci_heart_disease/` (0.64 MB)
- **Validation:** 22/22 checked files readable (total 22 files)
  - `cardiovascular/uci_heart_disease/ask-detrano` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/bak` (0.01 MB) OK
  - `cardiovascular/uci_heart_disease/cleve.mod` (0.02 MB) OK
  - `cardiovascular/uci_heart_disease/cleveland.data` (0.06 MB) OK
  - `cardiovascular/uci_heart_disease/costs/heart-disease.cost` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/costs/heart-disease.delay` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/costs/heart-disease.expense` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/costs/heart-disease.group` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/costs/heart-disease.README` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/costs/Index` (0.00 MB) OK
  - `cardiovascular/uci_heart_disease/heart-disease.names` (0.01 MB) OK
  - `cardiovascular/uci_heart_disease/hungarian.data` (0.06 MB) OK

## PTB-XL ECG Dataset (Metadata & Diagnostic Statements) (`ptb_xl`)
- **Categories:** cardiovascular
- **Version:** 1.0.3 | **License:** CC BY 4.0
- **Official Source:** https://physionet.org/content/ptb-xl/1.0.3/
- **Population:** 21,799 clinical 12-lead ECGs from 18,869 patients (Germany, PTB)
- **Limitations / Biases:** Metadata & 71 SCP statement definitions downloaded directly; full ~1.7 GB 100Hz/500Hz waveform archive omitted from C: to preserve disk headroom (can be fetched to D:/E: using physionet/aws s3 --no-sign-request).
- **Storage:** `raw/cardiovascular/ptb_xl/` (14.20 MB) · `extracted/cardiovascular/ptb_xl/` (14.20 MB)
- **Validation:** 4/4 checked files readable (total 4 files)
  - `cardiovascular/ptb_xl/example_physionet.py` (0.00 MB) OK
  - `cardiovascular/ptb_xl/ptbxl_database.csv` (6.29 MB) — 21,799 rows × 28 cols OK
  - `cardiovascular/ptb_xl/scp_statements.csv` (0.01 MB) — 71 rows × 13 cols OK
  - `cardiovascular/ptb_xl/SHA256SUMS.txt` (7.90 MB) — 8,284,204 chars OK

## MIMIC-IV-ECG Diagnostic Electrocardiogram Matched Subset (`mimic_iv_ecg`)
- **Categories:** cardiovascular
- **Version:** 1.0 | **License:** ODC-By v1.0
- **Official Source:** https://physionet.org/content/mimic-iv-ecg/1.0/
- **Population:** ~800,000 diagnostic 12-lead ECGs from ~160,000 patients (BIDMC, Boston, US)
- **Limitations / Biases:** Core waveform archive is >150 GB (exceeds C: 23.88 GB free space) and direct PhysioNet HTTP throttles the 70 MB+ record_list/machine_measurements CSVs (~50 KB/s). Downloading the compact data dictionary; full metadata/waveforms can be fetched fast via PhysioNet CLI / AWS S3 onto D: or E:. Derived ICD extensions require credentialed access.
- **Storage:** `raw/cardiovascular/mimic_iv_ecg/` (0.13 MB) · `extracted/cardiovascular/mimic_iv_ecg/` (0.13 MB)
- **Validation:** 2/2 checked files readable (total 2 files)
  - `cardiovascular/mimic_iv_ecg/machine_measurements_data_dictionary.csv` (0.00 MB) — 16 rows × 2 cols OK
  - `cardiovascular/mimic_iv_ecg/mimic_ecg_demo_SHA256SUMS.txt` (0.13 MB) — 139,939 chars OK

## UCI Chronic Kidney Disease (`uci_ckd`)
- **Categories:** kidney
- **Version:** UCI #336 | **License:** CC BY 4.0
- **Official Source:** https://archive.ics.uci.edu/dataset/336/chronic+kidney+disease
- **Population:** 400 patients collected in Tamil Nadu, India (2015)
- **Limitations / Biases:** Very small sample (n=400), substantial missingness, potential case-control selection bias; not suitable for general population CKD screening.
- **Storage:** `raw/kidney/uci_ckd/` (0.02 MB) · `extracted/kidney/uci_ckd/` (0.02 MB)
- **Validation:** 1/1 checked files readable (total 1 files)
  - `kidney/uci_ckd/Chronic_Kidney_Disease.rar` (0.02 MB) OK

## Indian Liver Patient Dataset (ILPD) (`uci_ilpd`)
- **Categories:** liver
- **Version:** UCI #225 | **License:** CC BY 4.0
- **Official Source:** https://archive.ics.uci.edu/dataset/225/ilpd+(indian+liver+patient+dataset)
- **Population:** 583 patient records from North East Andhra Pradesh, India
- **Limitations / Biases:** Small sample, skewed gender distribution (~76% male), binary label lacks granular disease staging.
- **Storage:** `raw/liver/uci_ilpd/` (0.02 MB) · `extracted/liver/uci_ilpd/` (0.02 MB)
- **Validation:** 1/1 checked files readable (total 1 files)
  - `liver/uci_ilpd/Indian Liver Patient Dataset (ILPD).csv` (0.02 MB) — 582 rows × 11 cols OK

## UCI Thyroid Disease (`uci_thyroid`)
- **Categories:** thyroid
- **Version:** UCI #102 | **License:** CC BY 4.0
- **Official Source:** https://archive.ics.uci.edu/dataset/102/thyroid+disease
- **Population:** Garvan Institute (Australia) clinical thyroid screening cohorts (1987)
- **Limitations / Biases:** Historical assay methods & reference ranges from 1987; verify against modern third-generation TSH/FT4 assay ranges.
- **Storage:** `raw/thyroid/uci_thyroid/` (0.60 MB) · `extracted/thyroid/uci_thyroid/` (3.57 MB)
- **Validation:** 39/39 checked files readable (total 39 files)
  - `thyroid/uci_thyroid/allbp.data` (0.23 MB) OK
  - `thyroid/uci_thyroid/allbp.names` (0.00 MB) OK
  - `thyroid/uci_thyroid/allbp.test` (0.08 MB) OK
  - `thyroid/uci_thyroid/allhyper.data` (0.23 MB) OK
  - `thyroid/uci_thyroid/allhyper.names` (0.00 MB) OK
  - `thyroid/uci_thyroid/allhyper.test` (0.08 MB) OK
  - `thyroid/uci_thyroid/allhypo.data` (0.23 MB) OK
  - `thyroid/uci_thyroid/allhypo.names` (0.00 MB) OK
  - `thyroid/uci_thyroid/allhypo.test` (0.08 MB) OK
  - `thyroid/uci_thyroid/allrep.data` (0.23 MB) OK
  - `thyroid/uci_thyroid/allrep.names` (0.00 MB) OK
  - `thyroid/uci_thyroid/allrep.test` (0.08 MB) OK

## MIMIC-IV Clinical Database (Full — Restricted) + Open Demo v2.2 (`mimic_iv`)
- **Categories:** clinical_records, kidney, liver
- **Version:** Full: 3.1 (restricted) / Demo: 2.2 (open) | **License:** PhysioNet Credentialed Health Data License 1.5.0 (full); ODC-By 1.0 (demo)
- **Official Source:** https://physionet.org/content/mimiciv/
- **Population:** BIDMC critical care & hospital patients (Boston, US); Demo has 100 patients
- **Limitations / Biases:** Full MIMIC-IV requires credentialing, CITI training, and DUA; only the open-access 100-patient Demo v2.2 is downloaded here for schema/testing.
- **Storage:** `raw/clinical_records/mimic_iv/` (3.65 MB) · `extracted/clinical_records/mimic_iv/` (20.37 MB)
- **Validation:** 7/7 checked files readable (total 7 files)
  - `clinical_records/mimic_iv/demo_admissions.csv` (0.05 MB) — 275 rows × 16 cols OK
  - `clinical_records/mimic_iv/demo_d_icd_diagnoses.csv` (8.44 MB) — 109,775 rows × 3 cols OK
  - `clinical_records/mimic_iv/demo_d_labitems.csv` (0.06 MB) — 1,622 rows × 4 cols OK
  - `clinical_records/mimic_iv/demo_diagnoses_icd.csv` (0.12 MB) — 4,506 rows × 5 cols OK
  - `clinical_records/mimic_iv/demo_labevents.csv` (11.70 MB) — 107,727 rows × 16 cols OK
  - `clinical_records/mimic_iv/demo_patients.csv` (0.00 MB) — 100 rows × 6 cols OK
  - `clinical_records/mimic_iv/demo_SHA256SUMS.txt` (0.00 MB) — 2,966 chars OK

## eICU Collaborative Research Database (Full — Restricted) + Open Demo v2.0.1 (`eicu_crd`)
- **Categories:** clinical_records
- **Version:** Full: 2.0 (restricted) / Demo: 2.0.1 (open) | **License:** PhysioNet Credentialed Health Data License 1.5.0 (full); ODC-By 1.0 (demo)
- **Official Source:** https://physionet.org/content/eicu-crd/
- **Population:** Multi-center U.S. ICU admissions (2014-2015); Demo is small open subset
- **Limitations / Biases:** Full eICU-CRD returns HTTP 403 without PhysioNet credentialing + CITI + DUA; only open-access Demo v2.0.1 is downloaded here.
- **Storage:** `raw/clinical_records/eicu_crd/` (5.94 MB) · `extracted/clinical_records/eicu_crd/` (28.02 MB)
- **Validation:** 4/4 checked files readable (total 4 files)
  - `clinical_records/eicu_crd/demo_diagnosis.csv` (2.46 MB) — 24,978 rows × 7 cols OK
  - `clinical_records/eicu_crd/demo_lab.csv` (24.98 MB) — 434,660 rows × 10 cols OK
  - `clinical_records/eicu_crd/demo_patient.csv` (0.58 MB) — 2,520 rows × 29 cols OK
  - `clinical_records/eicu_crd/demo_SHA256SUMS.txt` (0.00 MB) — 2,805 chars OK

## MMPD (Multi-Domain Mobile Video Physiology Dataset) (`mmpd`)
- **Categories:** pulse_studio
- **Version:** EMBC 2023 | **License:** Academic Research Agreement (Tsinghua University)
- **Official Source:** https://github.com/McJackTang/MMPD_rPPG_dataset
- **Population:** 33 subjects, 11 hours of mobile phone rPPG video across skin tones/lighting/motion
- **Limitations / Biases:** Actual video archive requires signed MMPD_Release_Agreement.pdf and author approval for OneDrive/Baidu link. Only the public README & release agreement PDF are fetched.
- **Storage:** `raw/pulse_studio/mmpd/` (0.10 MB) · `extracted/pulse_studio/mmpd/` (0.11 MB)
- **Validation:** 3/3 checked files readable (total 3 files)
  - `pulse_studio/mmpd/MMPD_Release_Agreement.extracted.txt` (0.01 MB) — 5,455 chars OK
  - `pulse_studio/mmpd/MMPD_Release_Agreement.pdf` (0.09 MB) OK
  - `pulse_studio/mmpd/README.md` (0.01 MB) — 11,261 chars OK

## VIPL-HR / VIPL-HR-V2 (`vipl_hr`)
- **Categories:** pulse_studio
- **Version:** VIPL-HR / V2 | **License:** Academic Research Database Release Agreement (ICT CAS — faculty signature required)
- **Official Source:** https://vipl.ict.ac.cn/resources/databases/202007/t20200714_634789.html
- **Population:** Multi-device face video rPPG dataset (ICT, Chinese Academy of Sciences)
- **Limitations / Biases:** Requires signed agreement from a full-time faculty/staff member emailed from an institutional address to hanhu@ict.ac.cn; student-only requests are not accepted.
- **Storage:** `raw/pulse_studio/vipl_hr/` (0.00 MB) · `extracted/pulse_studio/vipl_hr/` (0.00 MB)

## DrugCentral (Official UNM Mirror — Structures & Drug-Target Interactions) (`drugcentral`)
- **Categories:** medicines
- **Version:** 2023 (mirror fallback 2021_09_01) | **License:** CC BY-SA 4.0
- **Official Source:** https://drugcentral.org/download
- **Population:** Global FDA/EMA/PMDA approved drugs & bioactivities
- **Limitations / Biases:** Main drugcentral.org TLS cert expired as of 2026-12-25; using official UNM mirror unmtid-shinyapps.net with valid TLS. Full PostgreSQL dump skipped to save disk space; compact TSV exports used.
- **Storage:** `raw/medicines/drugcentral/` (1.78 MB) · `extracted/medicines/drugcentral/` (5.29 MB)
- **Validation:** 2/2 checked files readable (total 2 files)
  - `medicines/drugcentral/drug.target.interaction.tsv` (4.25 MB) — 19,378 rows × 20 cols OK
  - `medicines/drugcentral/structures.smiles.tsv` (1.04 MB) — 4,099 rows × 6 cols OK

## SIDER 4.1 (Side Effect Resource) (`sider`)
- **Categories:** medicines
- **Version:** 4.1 | **License:** CC BY-NC-SA 4.0 (non-commercial research)
- **Official Source:** https://sideeffects.embl.de/download/
- **Population:** Marketed drugs with MedDRA adverse reactions & indications from public labels (1,430+ drugs)
- **Limitations / Biases:** Released 2015 (v4.1); does not cover drugs approved after 2015; ADR frequencies reflect label text extraction, not individualized risk.
- **Storage:** `raw/medicines/sider/` (4.63 MB) · `extracted/medicines/sider/` (43.53 MB)
- **Validation:** 6/6 checked files readable (total 6 files)
  - `medicines/sider/drug_atc.tsv` (0.03 MB) — 1,560 rows × 2 cols OK
  - `medicines/sider/drug_names.tsv` (0.03 MB) — 1,430 rows × 2 cols OK
  - `medicines/sider/meddra_all_indications.tsv` (2.46 MB) — 30,835 rows × 7 cols OK
  - `medicines/sider/meddra_all_se.tsv` (18.58 MB) — 309,849 rows × 6 cols OK
  - `medicines/sider/meddra_freq.tsv` (22.42 MB) — 291,632 rows × 10 cols OK
  - `medicines/sider/README` (0.00 MB) OK

## FDA FAERS (Adverse Event Reporting System — Latest Quarter) (`fda_faers`)
- **Categories:** medicines
- **Version:** 2026 Q2 ASCII Extract | **License:** Public Domain (U.S. FDA)
- **Official Source:** https://fis.fda.gov/extensions/FPD-QDE-FAERS/FPD-QDE-FAERS.html
- **Population:** Spontaneous post-marketing adverse event reports submitted to FDA
- **Limitations / Biases:** Single latest quarter (2026Q2) downloaded to respect C: disk space; spontaneous reports contain duplicates, reporting bias, and DO NOT prove causality or incidence.
- **Storage:** `raw/medicines/fda_faers/` (60.29 MB) · `extracted/medicines/fda_faers/` (322.08 MB)
- **Validation:** 18/18 checked files readable (total 18 files)
  - `medicines/fda_faers/ASCII/ASC_NTS.pdf` (0.33 MB) OK
  - `medicines/fda_faers/ASCII/DEMO26Q2.pdf` (0.19 MB) OK
  - `medicines/fda_faers/ASCII/DEMO26Q2.txt` (55.88 MB) — 20,000 rows × 25 cols (sampled) OK
  - `medicines/fda_faers/ASCII/DRUG26Q2.pdf` (1.22 MB) OK
  - `medicines/fda_faers/ASCII/DRUG26Q2.txt` (144.09 MB) — 20,000 rows × 20 cols (sampled) OK
  - `medicines/fda_faers/ASCII/INDI26Q2.pdf` (0.10 MB) OK
  - `medicines/fda_faers/ASCII/INDI26Q2.txt` (50.91 MB) — 20,000 rows × 4 cols (sampled) OK
  - `medicines/fda_faers/ASCII/OUTC26Q2.pdf` (0.11 MB) OK
  - `medicines/fda_faers/ASCII/OUTC26Q2.txt` (6.38 MB) — 20,000 rows × 3 cols (sampled) OK
  - `medicines/fda_faers/ASCII/REAC26Q2.pdf` (0.09 MB) OK
  - `medicines/fda_faers/ASCII/REAC26Q2.txt` (50.21 MB) — 20,000 rows × 4 cols (sampled) OK
  - `medicines/fda_faers/ASCII/RPSR26Q2.pdf` (0.10 MB) OK

## National List of Essential Medicines (NLEM) 2022, India (`nlem_india`)
- **Categories:** medicines
- **Version:** 2022 | **License:** Government of India Open Publication (MoHFW / NPPA)
- **Official Source:** https://nppa.gov.in/en/national-list-of-essential-medicines-nlem-2022/
- **Population:** India essential medicines across primary, secondary, and tertiary care
- **Limitations / Biases:** Official government PDF URL checked dynamically from NPPA/CDSCO; may require manual browser download if portal restricts automated clients.
- **Storage:** `raw/medicines/nlem_india/` (0.00 MB) · `extracted/medicines/nlem_india/` (0.00 MB)

## Indian Food Composition Tables (IFCT 2017) (`ifct_2017`)
- **Categories:** nutrition
- **Version:** 2017 | **License:** ICMR-National Institute of Nutrition (India) Open Educational Resource
- **Official Source:** https://www.nin.res.in/ebooks/IFCT2017.pdf
- **Population:** 528 key Indian foods sampled across 6 geographical regions of India
- **Limitations / Biases:** PDF table layout requires careful text parsing; raw values represent uncooked/composite samples.
- **Storage:** `raw/nutrition/ifct_2017/` (11.83 MB) · `extracted/nutrition/ifct_2017/` (12.12 MB)
- **Validation:** 2/2 checked files readable (total 2 files)
  - `nutrition/ifct_2017/IFCT2017.extracted.txt` (0.30 MB) — 298,482 chars OK
  - `nutrition/ifct_2017/IFCT2017.pdf` (11.83 MB) OK

## USDA FoodData Central (SR Legacy & Foundation Foods CSV) (`usda_fdc`)
- **Categories:** nutrition
- **Version:** SR Legacy 2018-04 + Foundation Foods 2025-04-24 | **License:** CC0 1.0 Public Domain (USDA)
- **Official Source:** https://fdc.nal.usda.gov/
- **Population:** Reference nutrient profiles for core whole & generic foods (U.S. samples)
- **Limitations / Biases:** Branded Foods multi-GB archive omitted to protect C: disk space; Foundation + SR Legacy provide clean generic food nutrient profiles (per 100g).
- **Storage:** `raw/nutrition/usda_fdc/` (9.06 MB) · `extracted/nutrition/usda_fdc/` (65.41 MB)
- **Validation:** 40/40 checked files readable (total 43 files)
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/acquisition_samples.csv` (0.14 MB) — 7,999 rows × 2 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/agricultural_samples.csv` (0.04 MB) — 810 rows × 5 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/Download API Field Descriptions.xlsx` (0.03 MB) — 4 rows × 3 cols (sampled) OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food.csv` (5.88 MB) — 74,175 rows × 5 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_attribute.csv` (0.53 MB) — 7,178 rows × 6 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_attribute_type.csv` (0.00 MB) — 5 rows × 3 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_calorie_conversion_factor.csv` (0.01 MB) — 365 rows × 4 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_category.csv` (0.00 MB) — 28 rows × 3 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_component.csv` (0.15 MB) — 3,066 rows × 8 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_nutrient.csv` (8.74 MB) — 155,243 rows × 11 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_nutrient_conversion_factor.csv` (0.19 MB) — 11,476 rows × 2 cols OK
  - `nutrition/usda_fdc/FoodData_Central_foundation_food_csv_2025-04-24/food_portion.csv` (0.67 MB) — 10,678 rows × 11 cols OK

## WHO Clinical & Public Health Guidelines (Anaemia/Hb, Hypertension, Diabetes, CVD HEARTS, Iodine/Thyroid) (`who_guidelines`)
- **Categories:** guidelines, anaemia, cardiovascular, diabetes, thyroid
- **Version:** 2019-2024 Official WHO IRIS Bitstreams | **License:** CC BY-NC-SA 3.0 IGO (WHO)
- **Official Source:** https://iris.who.int/
- **Population:** Global normative guidance across age/sex/pregnancy groups
- **Limitations / Biases:** Global thresholds may require local clinical context (e.g., ICMR guidance, altitude/smoking adjustments for Hb).
- **Storage:** `raw/guidelines/who_guidelines/` (13.60 MB) · `extracted/guidelines/who_guidelines/` (14.66 MB)
- **Validation:** 10/10 checked files readable (total 10 files)
  - `guidelines/who_guidelines/WHO_Classification_Diabetes_Mellitus_2019.extracted.txt` (0.10 MB) — 97,974 chars OK
  - `guidelines/who_guidelines/WHO_Classification_Diabetes_Mellitus_2019.pdf` (0.97 MB) OK
  - `guidelines/who_guidelines/WHO_Global_Report_Hypertension_2023.extracted.txt` (0.41 MB) — 412,961 chars OK
  - `guidelines/who_guidelines/WHO_Global_Report_Hypertension_2023.pdf` (8.27 MB) OK
  - `guidelines/who_guidelines/WHO_Haemoglobin_Cutoffs_Anaemia_2024.extracted.txt` (0.23 MB) — 236,822 chars OK
  - `guidelines/who_guidelines/WHO_Haemoglobin_Cutoffs_Anaemia_2024.pdf` (1.36 MB) OK
  - `guidelines/who_guidelines/WHO_HEARTS_CVD_Technical_Package.extracted.txt` (0.11 MB) — 109,199 chars OK
  - `guidelines/who_guidelines/WHO_HEARTS_CVD_Technical_Package.pdf` (2.30 MB) OK
  - `guidelines/who_guidelines/WHO_Iodine_Deficiency_Disorders.extracted.txt` (0.21 MB) — 212,963 chars OK
  - `guidelines/who_guidelines/WHO_Iodine_Deficiency_Disorders.pdf` (0.71 MB) OK

## ICMR Guidelines & Standard Treatment Workflows (STWs) (`icmr_guidelines`)
- **Categories:** guidelines, diabetes, cardiovascular, anaemia
- **Version:** ICMR / DHR STW releases | **License:** Government of India (ICMR / DHR)
- **Official Source:** https://stw.icmr.org.in/
- **Population:** India primary, secondary, and tertiary healthcare guidance
- **Limitations / Biases:** Official ICMR portal restructures PDF URLs dynamically (legacy main.icmr.nic.in offline); downloader inspects public STW links and flags any manual PDFs needed.
- **Storage:** `raw/guidelines/icmr_guidelines/` (59.39 MB) · `extracted/guidelines/icmr_guidelines/` (59.87 MB)
- **Validation:** 20/20 checked files readable (total 20 files)
  - `guidelines/icmr_guidelines/1725952292_ent_acute_rhinosinusitis.extracted.txt` (0.01 MB) — 5,390 chars OK
  - `guidelines/icmr_guidelines/1725952292_ent_acute_rhinosinusitis.pdf` (0.87 MB) OK
  - `guidelines/icmr_guidelines/1768823342_cardiology_1-4.extracted.txt` (0.01 MB) — 8,110 chars OK
  - `guidelines/icmr_guidelines/1768823342_cardiology_1-4.pdf` (0.31 MB) OK
  - `guidelines/icmr_guidelines/1768823342_cardiology_1-5.extracted.txt` (0.01 MB) — 6,809 chars OK
  - `guidelines/icmr_guidelines/1768823342_cardiology_1-5.pdf` (0.33 MB) OK
  - `guidelines/icmr_guidelines/1768823342_cardiology_1-6.extracted.txt` (0.01 MB) — 6,096 chars OK
  - `guidelines/icmr_guidelines/1768823342_cardiology_1-6.pdf` (0.19 MB) OK
  - `guidelines/icmr_guidelines/1768823343_cardiology_1-1.extracted.txt` (0.01 MB) — 5,982 chars OK
  - `guidelines/icmr_guidelines/1768823343_cardiology_1-1.pdf` (0.26 MB) OK
  - `guidelines/icmr_guidelines/1768823345_cardiology_1-3.extracted.txt` (0.01 MB) — 7,116 chars OK
  - `guidelines/icmr_guidelines/1768823345_cardiology_1-3.pdf` (0.26 MB) OK

## WHO ICD-11 MMS (Simple Tabulation) (`icd11_mms`)
- **Categories:** terminology
- **Version:** 2026-01 (en) | **License:** CC BY-ND 3.0 IGO (WHO)
- **Official Source:** https://icd.who.int/browse11
- **Population:** International disease classification (mortality & morbidity statistics)
- **Limitations / Biases:** Simple tabulation gives code, title, hierarchy, and class kind without full post-coordination tooling.
- **Storage:** `raw/terminology/icd11_mms/` (4.01 MB) · `extracted/terminology/icd11_mms/` (14.94 MB)
- **Validation:** 3/3 checked files readable (total 3 files)
  - `terminology/icd11_mms/readme.txt` (0.00 MB) — 1,210 chars OK
  - `terminology/icd11_mms/SimpleTabulation-ICD-11-MMS-en.txt` (11.12 MB) — 11,624,386 chars OK
  - `terminology/icd11_mms/SimpleTabulation-ICD-11-MMS-en.xlsx` (3.81 MB) — 1,000 rows × 20 cols (sampled) OK

## LOINC (Logical Observation Identifiers Names and Codes) (`loinc`)
- **Categories:** terminology
- **Version:** Latest Regenstrief release | **License:** LOINC License (free after account registration & acceptance)
- **Official Source:** https://loinc.org/downloads/
- **Population:** Global laboratory & clinical observation coding standard
- **Limitations / Biases:** Requires free Regenstrief account login and license agreement acceptance before ZIP download.
- **Storage:** `raw/terminology/loinc/` (0.00 MB) · `extracted/terminology/loinc/` (0.00 MB)

## CLCI (Common Lab Codes for India — NRCeS/C-DAC LOINC Subset) (`clci`)
- **Categories:** terminology
- **Version:** Latest NRCeS ABDM release | **License:** NRCeS / MoHFW India Terms & LOINC License (registration required)
- **Official Source:** https://www.nrces.in/
- **Population:** Common laboratory tests & panels standardized for Indian EHRs / ABDM FHIR
- **Limitations / Biases:** Requires free NRCeS portal registration & license acceptance; clarified that CLCI = Common Lab Codes for India.
- **Storage:** `raw/terminology/clci/` (0.00 MB) · `extracted/terminology/clci/` (0.00 MB)

## SNOMED CT (International Edition & India Extension) (`snomed_ct`)
- **Categories:** terminology
- **Version:** RF2 Latest Release | **License:** SNOMED CT Affiliate License (free in India via NRCeS National Release Centre)
- **Official Source:** https://www.nrces.in/
- **Population:** Global clinical terminology + Indian extensions (AYUSH, patient instructions)
- **Limitations / Biases:** Requires SNOMED Affiliate License acceptance through NRCeS (India) or MLDS.
- **Storage:** `raw/terminology/snomed_ct/` (0.00 MB) · `extracted/terminology/snomed_ct/` (0.00 MB)
