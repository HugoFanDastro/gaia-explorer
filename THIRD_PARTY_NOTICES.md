# Third-party notices

GAIA Explorer is released under the MIT licence (see [LICENSE](LICENSE)). It
uses third-party software that keeps its own licence. This file reproduces the
notices that must travel with the software.

Nothing here is vendored in the repository: Python packages are installed by
`pip` from `requirements-lock.txt`, and JavaScript packages by `npm` from
`web/package-lock.json`.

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
