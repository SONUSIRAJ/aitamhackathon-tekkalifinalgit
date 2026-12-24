# KNOWN_ISSUES.md

1. **Excluded Raw Training Datasets (`eye_scanner/data/external/` images & `B_Disease_Grading.zip`):**
   - Training scripts (`retinal_grading_train.py`, `retinal_seg_train.py`, `retinal_vessel_train.py`) cannot be re-run without restoring the 3.33 GB raw datasets.
   - All **inference**, **pilot analysis**, **history**, **dataset registry**, and **research overview** endpoints continue to work normally using the bundled `.pt` weights and tiny metadata JSON/CSV files.
2. **Scientific Disclaimer (Eye Scanner):**
   - Current blood glucose (mg/dL) and HbA1c (%) estimation from ordinary smartphone RGB eye photographs is **not** clinically validated. The Eye Scanner reports research status transparently without fabricating clinical predictions.
   - Retinal DR EfficientNet-B0 and FIVES vessel segmentation models are research-only prototypes.
3. **Optional External Services:**
   - Consented Gemini qualitative analysis requires setting `GEMINI_API_KEY` in `.env`.
   - Cloud AI (Groq) requires setting `GROQ_API_KEY` in `.env`; local Ollama requires running an Ollama server at `OLLAMA_BASE_URL`.
4. **Live Camera & Browser Testing:**
   - Physical webcam capture (`getUserMedia`) for both Touchless HR (Pulse Studio v2) and Eye Scanner must be verified manually in Chrome/Safari.
5. **Harmless Qdrant Shutdown Warning:**
   - `tests/test_backend_api.py` prints a Python interpreter-shutdown `ResourceWarning` from `qdrant_client` local lock cleanup; all 5 tests pass cleanly.
