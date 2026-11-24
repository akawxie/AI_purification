# Third-party provenance

| Component | Source | How used |
| --- | --- | --- |
| syn_chemist | Locally bundled excerpts, MIT licence in `LICENSE.syn_chemist` | Canonical SMILES, OPSIN, Gemini OCR/parser, image validation, retry helper and functional-group SMARTS in `backend/purification/providers/` |
| MolGpKa | https://github.com/Xundrug/MolGpKa, commit `4dc835219baad18c2e705274ac54d49597703966` | Published model weights, atom features, SMARTS site patterns; native PyTorch compatibility forward in this project |

The full MolGpKa licence is retained at `vendor/MolGpKa/LICENSE.md`. That checkout is reproducible with `scripts/setup.sh` or `scripts/setup-model.ps1` and ignored by the parent project's Git configuration. Its source files are not modified.

Pinned model SHA-256:

- `weight_acid.pth`: `e0cb05874937f17a4df6943f37beff1c76d14d760787c57d553ac56390147b39`
- `weight_base.pth`: `212021f43168208bd67a5c15750f9a176cf4d5906d73a85718f4b15ff8d4b95d`

MolGpKa and syn_chemist licence text as distributed:

```text
MIT License

Copyright (c) 2017-Present OpenNMT
Copyright (c) 2026 AI_chemist contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Bundled helper snapshot (2026-11-10)

Adapted from the local syn_chemist checkout at HEAD `30df7d2fc8dfee99a12d9aaf2b6bfb6bbbde5ff2` (including its working-tree OPSIN redirect repair). Selected helpers only: `pipeline/naming.py`, `pipeline/verify.py`, `llm/gemini_vision.py`, `llm/_retry.py`, and `api/molecule_image.py`. Unrelated routes, model judges, SQL cache decorators and sibling settings were removed. Project-local settings replace upstream configuration. The complete upstream MIT notice is retained in `LICENSE.syn_chemist`. These files are maintained here and require no upstream repository at runtime.
