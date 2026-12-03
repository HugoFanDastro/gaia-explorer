# Third-party notices

GAIA Explorer is released under the MIT licence (see [LICENSE](LICENSE)). It
uses third-party software that keeps its own licence. This file reproduces the
notices that must travel with the software.

Python packages are installed by `pip` from `requirements-lock.txt` and
JavaScript packages by `npm` from `web/package-lock.json`; nothing of those is
vendored in the repository. The three font families in `web/fonts/` are the
exception: the latin subsets are committed and served to the browser, so their
licences travel with them.

## Fraunces, Inter Tight, JetBrains Mono — SIL Open Font License 1.1

The interface embeds three latin subsets, each downloaded from the upstream
release of the font and renamed to keep its role readable
(`web/fonts/fraunces-roman.woff2`, `fraunces-italic.woff2`,
`inter-tight.woff2`, `jetbrains-mono.woff2`). The SIL Open Font License allows
this redistribution, provided the copyright notice and the licence travel with
the files; both are stored beside them and served by the API under
`/explorer/fonts/`:

| Family | Upstream | Copyright | Licence file |
|---|---|---|---|
| Fraunces | <https://github.com/undercasetype/Fraunces> | 2018 The Fraunces Project Authors | `web/fonts/OFL-Fraunces.txt` |
| Inter Tight | <https://github.com/rsms/inter-tight> | 2022 The Inter Project Authors | `web/fonts/OFL-InterTight.txt` |
| JetBrains Mono | <https://github.com/JetBrains/JetBrainsMono> | 2020 The JetBrains Mono Project Authors | `web/fonts/OFL-JetBrainsMono.txt` |

The fonts are not modified: the files are the upstream `woff2` subsets, and the
full licence text is reproduced in each file listed above.

## Inter, Space Grotesk, IBM Plex Sans, IBM Plex Mono — SIL Open Font License 1.1

Self-hosted latin subsets used by the DA06 typographic profiles:

| File | Family | Upstream |
|---|---|---|
| `web/fonts/inter.woff2` | Inter | rsms/inter |
| `web/fonts/space-grotesk.woff2` | Space Grotesk | floriankarsten/space-grotesk |
| `web/fonts/ibm-plex-sans.woff2` | IBM Plex Sans | IBM/plex |
| `web/fonts/ibm-plex-mono-400.woff2` | IBM Plex Mono | IBM/plex |

Licensed under the SIL Open Font License 1.1, which allows embedding,
redistribution and modification. The full licence text ships with the files
(`web/fonts/OFL-Inter.txt`, `OFL-SpaceGrotesk.txt`, `OFL-IBMPlex.txt`). The
fonts are served from the application's own origin; no external font service is
contacted at runtime.

## three.js 0.187.0 — MIT

three.js is the only runtime dependency of the browser client. Unlike the other
dependencies, it is **not** only an installation detail: the local server sends
three files to the browser verbatim (`build/three.module.js`,
`build/three.core.js`, `examples/jsm/controls/OrbitControls.js`), so a copy of
that code reaches the user at run time. The MIT licence requires its copyright
and permission notice to accompany such copies.

The two build files carry the notice in their header. `OrbitControls.js` does
not, so the full text is also served at
<http://127.0.0.1:8000/vendor/three/LICENSE> and reproduced here.

```text
The MIT License

Copyright © 2010-2026 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

Project: <https://threejs.org> — source: <https://github.com/mrdoob/three.js>

## Python dependencies

Declared in `requirements.txt`, pinned in `requirements-lock.txt`, installed by
`pip`. They are imported by the server and never redistributed by this
repository or by the HTTP server. Licences, from the installed package
metadata:

| Package | Licence |
|---|---|
| numpy, pandas, astropy, astroquery, scipy, uvicorn, httpx2, httpcore2, pyvo, h11, anyio | BSD-3-Clause |
| truststore | MIT |
| plotly, pytest, fastapi, starlette, pydantic, click, Pygments, packaging | MIT |
| pyarrow, requests, typing-extensions | Apache-2.0 |
| certifi | MPL-2.0 |
| idna | BSD-3-Clause |
| charset-normalizer, urllib3, six, python-dateutil | MIT / Apache-2.0 / MIT / Apache-2.0 |

The authoritative text of each licence is shipped inside the installed
package (`*.dist-info/licenses/`).

## Data and services

The Gaia DR3 catalogue and SIMBAD are **not** software dependencies and are not
covered by the MIT licence. Their terms are described in
[docs/data.md](docs/data.md) and summarised in the README.
