# Review notes: 02 app demo (draft)

- Real footage: `node capture/record.mjs` drives the app on the throwaway instance (port 8790) in headless Chrome and saves 38 screenshots to assets/shots plus capture/log.json. Nothing on the screenshots is redrawn; the film only zooms, outlines and labels them.
- Image recognition was run live, three attempts, not staged: Gemini weight 328.5 (blocked), Gemini 310.4 (blocked), DeepSeek 312.45 (passed every automatic check, but two stereocentres are wrong against the CAS record). Fallback: CAS 797-63-7 plus name, correct. A re-capture will give different readings, so lines d1 to h1 must be re-checked against capture/log.json.
- Screening: run 1 uses the mock "poor resolution" scenario (user chose option B), run 2 the focused-gradient verification, which passes. Published methods suggest the real compound elutes later (about 1.5 to 1.7 min, my estimate) than the mock's fixed 1.20 min.
- `python3 work/build.py` rebuilds everything from work/script.json, work/tr and the scene list at the top of the file. Zoom targets are rectangles in the app's 1280x720 CSS pixels.
- Voice: MiniMax English_Trustworth_Man, speed 0.95. Music: same catalog track as video 1.
- Measured: `hyperframes check` passes; loudness set to about -16 LUFS. Looked at: contact sheets across every scene. Not checked: the sound by ear, motion between sampled frames.
- Known rough spots: the scene label sometimes sits over app text; the run 2 table is small; no highlight on the low-load injection line.
