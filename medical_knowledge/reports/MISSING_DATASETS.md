# Inochi — Restricted, Partial, & Manual-Access Datasets
_Generated: 2026-12-25 09:06 UTC_

No access controls, logins, or license agreements were bypassed. Follow the official steps below to add any remaining resources:

## ICMR-INDIAB (`icmr_indiab`) — `awaiting_authorization`
- **Official Page:** https://nhrdr.icmr.org.in/datasets/icmr-indiab
- **License / Gate:** ICMR Secondary Data Sharing Policy (approval required)
- **Access Instructions:** 1) Register at https://nhrdr.icmr.org.in with institutional/academic details. 2) Locate ICMR-INDIAB at https://nhrdr.icmr.org.in/datasets/icmr-indiab. 3) Submit a formal data request per ICMR policy. 4) Place approved files in medical_knowledge/raw/diabetes/icmr_indiab/ and rerun extract_all.py & validate_all.py.

## PTB-XL ECG Dataset (Metadata & Diagnostic Statements) (`ptb_xl`) — `partial_metadata_downloaded`
- **Official Page:** https://physionet.org/content/ptb-xl/1.0.3/
- **License / Gate:** CC BY 4.0
- **Access Instructions:** For full waveform signals (save to D: or E: with >200 GB free): aws s3 sync --no-sign-request s3://physionet-open/ptb-xl/1.0.3/ D:\subrosa_waveforms\ptb-xl\1.0.3\

## MIMIC-IV-ECG Diagnostic Electrocardiogram Matched Subset (`mimic_iv_ecg`) — `partial_metadata_downloaded`
- **Official Page:** https://physionet.org/content/mimic-iv-ecg/1.0/
- **License / Gate:** ODC-By v1.0
- **Access Instructions:** For full MIMIC-IV-ECG metadata & waveforms on a large drive: aws s3 sync --no-sign-request s3://physionet-open/mimic-iv-ecg/1.0/ E:\subrosa_waveforms\mimic-iv-ecg\1.0\ (or download record_list.csv & machine_measurements.csv via https://physionet.org/content/mimic-iv-ecg/1.0/).

## MIMIC-IV Clinical Database (Full — Restricted) + Open Demo v2.2 (`mimic_iv`) — `demo_downloaded_full_awaiting_authorization`
- **Official Page:** https://physionet.org/content/mimiciv/
- **License / Gate:** PhysioNet Credentialed Health Data License 1.5.0 (full); ODC-By 1.0 (demo)
- **Access Instructions:** 1) Create an account at https://physionet.org. 2) Complete CITI 'Data or Specimens Only Research' training. 3) Apply for credentialing with institutional affiliation. 4) Sign the MIMIC-IV Data Use Agreement at https://physionet.org/content/mimiciv/.

## eICU Collaborative Research Database (Full — Restricted) + Open Demo v2.0.1 (`eicu_crd`) — `demo_downloaded_full_awaiting_authorization`
- **Official Page:** https://physionet.org/content/eicu-crd/
- **License / Gate:** PhysioNet Credentialed Health Data License 1.5.0 (full); ODC-By 1.0 (demo)
- **Access Instructions:** After PhysioNet credentialing & CITI completion, sign the eICU-CRD DUA at https://physionet.org/content/eicu-crd/.

## MMPD (Multi-Domain Mobile Video Physiology Dataset) (`mmpd`) — `agreement_downloaded_awaiting_authorization`
- **Official Page:** https://github.com/McJackTang/MMPD_rPPG_dataset
- **License / Gate:** Academic Research Agreement (Tsinghua University)
- **Access Instructions:** 1) Review MMPD_Release_Agreement.pdf saved in raw/pulse_studio/mmpd/. 2) Sign and follow submission instructions in https://github.com/McJackTang/MMPD_rPPG_dataset. 3) Store downloaded dataset on D:/E: (large video files).

## VIPL-HR / VIPL-HR-V2 (`vipl_hr`) — `awaiting_authorization`
- **Official Page:** https://vipl.ict.ac.cn/resources/databases/202007/t20200714_634789.html
- **License / Gate:** Academic Research Database Release Agreement (ICT CAS — faculty signature required)
- **Access Instructions:** 1) Visit https://vipl.ict.ac.cn/resources/databases/202007/t20200714_634789.html. 2) Have a full-time faculty member sign the VIPL-HR Database Release Agreement. 3) Email the signed PDF from an official institutional email to hanhu@ict.ac.cn.

## National List of Essential Medicines (NLEM) 2022, India (`nlem_india`) — `unavailable_portal_only`
- **Official Page:** https://nppa.gov.in/en/national-list-of-essential-medicines-nlem-2022/
- **License / Gate:** Government of India Open Publication (MoHFW / NPPA)
- **Access Instructions:** Download the official NLEM 2022 PDF from https://nppa.gov.in/en/national-list-of-essential-medicines-nlem-2022/ or https://cdsco.gov.in/ and place it in medical_knowledge/raw/medicines/nlem_india/.

## LOINC (Logical Observation Identifiers Names and Codes) (`loinc`) — `awaiting_authorization`
- **Official Page:** https://loinc.org/downloads/
- **License / Gate:** LOINC License (free after account registration & acceptance)
- **Access Instructions:** 1) Register for a free account at https://loinc.org/downloads/. 2) Accept the LOINC License Agreement. 3) Download the LOINC Table File CSV zip. 4) Save to medical_knowledge/raw/terminology/loinc/ and rerun extract_all.py & validate_all.py.

## CLCI (Common Lab Codes for India — NRCeS/C-DAC LOINC Subset) (`clci`) — `awaiting_authorization`
- **Official Page:** https://www.nrces.in/
- **License / Gate:** NRCeS / MoHFW India Terms & LOINC License (registration required)
- **Access Instructions:** 1) Register at https://www.nrces.in/. 2) Download the Common Lab Codes for India (CLCI) CSV package under National Releases / Resources. 3) Place in medical_knowledge/raw/terminology/clci/ and rerun extract_all.py & validate_all.py.

## SNOMED CT (International Edition & India Extension) (`snomed_ct`) — `awaiting_authorization`
- **Official Page:** https://www.nrces.in/
- **License / Gate:** SNOMED CT Affiliate License (free in India via NRCeS National Release Centre)
- **Access Instructions:** 1) Register for the free India National Release Centre license at https://www.nrces.in/ (or https://mlds.ihtsdotools.org/). 2) Download SNOMED CT RF2 package. 3) Place in medical_knowledge/raw/terminology/snomed_ct/ and rerun extract_all.py & validate_all.py.
