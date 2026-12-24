# Medical Image Model Inventory

**Date:** 2026-12-16

| Modality | Model Slot ID | Deployment Status | Hardware Req | License | Weights Location | Clinical Limitations |
|---|---|---|---|---|---|---|
| `skin_photo` | `dermatology-lesion-classifier-slot` | **Model not configured** | CPU/GPU (PyTorch) | Pending model selection | Not installed | Not a general dermatology diagnosis; requires skin-tone subgroup evaluation. |
| `retinal_photo` | `retinal-dr-screening-slot` | **Model not configured** | CPU/GPU (PyTorch) | Pending model selection | Not installed | Intended for DR screening only when specialist weights are configured. |
| `chest_xray` | `monai-cxr-classifier-slot` | **Model not configured** | GPU/MPS recommended (PyTorch + MONAI) | Pending MONAI bundle selection | Not installed | Not a general radiologist; bundle-specific pathologies only. |
| CT / MRI / DICOM | N/A | **Not implemented** | GPU + `pydicom`/`SimpleITK` | N/A | Not installed | Explicitly rejected (`400 Unsupported modality`). |

**Reference Repositories Audited:** `Project-MONAI/MONAI` (`Apache-2.0`), `Project-MONAI/model-zoo` (`Apache-2.0`, per-bundle weight licenses), `bowang-lab/MedSAM` (`Apache-2.0` code / `CC BY 4.0` weights).
