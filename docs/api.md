# HTTP API

The API is served by FastAPI on `http://127.0.0.1:8000`. OpenAPI, Swagger UI
and ReDoc are disabled: this document is the interface description.

All routes except `/` and the static ones require a catalogue loaded at
startup; if the catalogue cannot be loaded, the process fails to start.

## Common behaviour

| Header | Direction | Meaning |
|---|---|---|
| `X-GAIA-Catalogue-Generation` | response | Generation id of the loaded catalogue |
| `X-GAIA-Catalogue-Generation` | request (optional) | Generation the client believes it has |

If a request carries a generation that differs from the loaded one, the server
answers **409** with a JSON body `{"detail": "Generation du catalogue obsolete."}`
and the current generation header.

The cache policy is scoped. The generation-addressed stream routes are the only
cacheable API responses (`private, max-age=604800, immutable`, see
[Generation-addressed streams](#generation-addressed-streams)); every other API
response is `Cache-Control: no-store`.

Every response also carries the security headers described in
[architecture.md](architecture.md#security-model).

## Catalogue routes

### `GET /`

Liveness probe.

```json
{"application": "GAIA Explorer", "status": "online"}
```

### `GET /api/metadata`

Protocol description and catalogue statistics. This is the entry point for any
client that needs to decode the binary arrays, and the **readiness probe**: the
route only answers once the catalogue is loaded and the buffers are in place,
so a supervisor can poll it and treat a `200` as ready to serve. While the
server is still loading, the connection is refused. There is no separate
`/api/health` route.

| Field | Meaning |
|---|---|
| `binary_protocol_version` | `1` |
| `catalogue_generation` | Cache address of the served payload: derived from the SHA-256 of every stream, the protocol version and the derivation version. Stable across restarts for an identical catalogue, different as soon as one served byte changes |
| `release`, `radius_pc`, `source_count` | Catalogue identity |
| `reference_epoch`, `max_simulation_years` | `2016.0`, `100000` |
| `motion_complete_count`, `motion_partial_count`, `motion_unavailable_count` | Kinematic state counts |
| `coordinate_unit`, `coordinate_frame`, `components`, `dtype`, `byte_order`, `position_bytes` | Position buffer description |
| `kinematic_*` | Kinematic buffer description (components, dtype, size) |
| `scientific_*` | Scientific buffer description (5 components) |
| `color_*` | Colour buffer description |
| `magnitude_*` | Absolute magnitude buffer description |
| `streams` | One entry per stream: `url`, `bytes`, `compressed_bytes`, `content_sha256`, `etag` |
| `stream_encoding`, `stream_cache_control` | Transport of the streams: `gzip`, and the directive they carry (`private, max-age=604800, immutable`) |
| `catalogue_memory_bytes`, `catalogue_prepare_s`, `loading_time_s` | Server-side statistics |

### Binary buffers

All are `application/octet-stream`, little-endian, in catalogue row order.

| Route | Content |
|---|---|
| `GET /api/positions` | x, y, z — float32, pc |
| `GET /api/colors` | r, g, b — uint8 |
| `GET /api/magnitudes` | absolute G magnitude — float32 |
| `GET /api/kinematics` | vx, vy, vz (pc/yr) and `motion_status` — float32 |
| `GET /api/scientific` | distance_pc, bp_rp, parallax_snr, proper_motion_available, radial_velocity_available — float32 |

These five routes are kept for clients that predate generation addressing.
They answer the same bytes, gzip-encoded when the client accepts it, and stay
`Cache-Control: no-store`.

#### Generation-addressed streams

```
GET /api/catalogue/{generation}/positions
GET /api/catalogue/{generation}/colors
GET /api/catalogue/{generation}/magnitudes
GET /api/catalogue/{generation}/kinematics
GET /api/catalogue/{generation}/scientific
```

One stream of one catalogue generation. The URL is the cache address: the bytes
it names never change, so the response is `Cache-Control: private, max-age=604800,
immutable`. The client takes the URL from the `streams` table of `/api/metadata`
rather than building it, and sends the generation header as usual.

The payload is the same little-endian buffer as the legacy route, gzip-encoded
when the request accepts it (`Content-Encoding: gzip`, `Vary: Accept-Encoding`) and
sent raw otherwise. Compression is lossless; no precision is reduced.

| Header | Meaning |
|---|---|
| `ETag` | `"<sha256 of the decompressed bytes, first 32 hex>"` |
| `X-GAIA-Stream-Sha256` | Full SHA-256 of the decompressed bytes |
| `Content-Encoding: gzip` | Present when the client accepts gzip |

An `If-None-Match` carrying the current tag answers **304** with the same ETag
and cache directive. A generation other than the loaded one, an unknown stream
name, or a stream that is not prepared answers **404** with
`Cache-Control: no-store`; a client that receives it is told to reload.

The first image needs three of the five streams (positions, colours,
magnitudes). Kinematics and scientific attributes are requested only after that
image is drawn, so the science tools appear slightly later than the stars.

### `GET /api/source/{index}`

Per-source record by row index (not by `source_id`). Returns **404** if the
index is out of range.

```json
{
  "index": 289271,
  "source_id": "…",
  "distance_pc": 42.1,
  "distance_ly": 137.3,
  "ra_deg": 0.0,
  "dec_deg": 0.0,
  "parallax_mas": 23.7,
  "parallax_error_mas": 0.02,
  "parallax_snr": 1185.0,
  "pmra_mas_yr": 0.0,
  "pmdec_mas_yr": 0.0,
  "radial_velocity_km_s": null,
  "apparent_g_mag": 8.1,
  "absolute_g_mag": 5.0,
  "bp_rp": 0.8,
  "position_pc": {"x": 0.0, "y": 0.0, "z": 0.0}
}
```

Missing or non-finite values are returned as `null`, never as zero.

### `GET /api/search?q=<query>`

Search by Gaia identifier. The prefix `Gaia DR3 ` is accepted and stripped.

Input validation:

- The decoded query must contain at most 120 Unicode code points before
  surrounding whitespace is stripped.
- Control characters, surrogate code points, line separators and paragraph
  separators are rejected (Unicode categories `Cc`, `Cs`, `Zl` and `Zp`).
- The identifier must contain between 1 and 19 ASCII decimal digits after
  removal of the optional catalogue-release prefix.
- The numerical identifier must be strictly positive and no greater than
  `2**63 - 1`.
- Leading zeroes are accepted.
- Invalid identifiers and identifiers absent from the local catalogue
  return HTTP 404.

- **200** — the same record as `/api/source/{index}`
- **404** — identifier absent from the local catalogue

### `GET /api/search/name?q=<name>&offline=<bool>`


Input validation:

- The same centralized text validation rules apply: a maximum of 120
  Unicode code points before trimming, a non-empty trimmed query, and
  rejection of Unicode categories `Cc`, `Cs`, `Zl` and `Zp`.
- Accented letters, Greek letters, apostrophes and other permitted Unicode
  characters are preserved.
- Queries rejected by the shared text validator return HTTP 400 before
  any name-cache lookup or remote SIMBAD resolution.
- Missing required query parameters or invalid parameter types may
  return HTTP 422.
- The SIMBAD resolver independently validates its input before acquiring
  a concurrency slot.
- Offline mode does not initiate a remote SIMBAD request.
- An HTTP 200 response does not necessarily indicate a successful stellar
  match; callers must inspect the response status field.

Resolve an astronomical name through the local cache, then SIMBAD, then the
catalogue.

```json
{
  "query": "Sirius",
  "status": "found",
  "index": 12345,
  "gaia_ids": ["…"],
  "from_cache": false,
  "provider": "SIMBAD",
  "gaia_release": "DR3",
  "server": "simbad.cds.unistra.fr",
  "identifiers": ["…"],
  "resolved_at": "2026-12-01T09:00:00+00:00"
}
```

Status values: `found` (resolved and present locally),
`not_in_local_catalogue`, `offline_unavailable`, `not_found`, `no_gaia_dr3`,
`ambiguous`.

- **400** — invalid name (empty or longer than 120 characters)
- **503** — all SIMBAD mirrors unavailable

With `offline=true` no network request is made; an uncached name returns
`offline_unavailable`.

### `GET /api/search/suggest?q=<text>&limit=<1-20>`

Local autocompletion for the search field. No network access: candidates come
from the resolved-name cache, the designation cache and the curated alias table
(`src/science/name_aliases.py`), and only sources present in the local catalogue
are returned. Typing therefore never costs a SIMBAD request.

Ranking, best first, with the tier echoed in `match`:

| `match` | Meaning |
|---|---|
| `exact` | the query is exactly a known name or a cached designation |
| `alias` | the query is exactly a documented alias (`Étoile de Barnard`) |
| `prefix` | the query starts a word of the label (`Barnard`, `barn`) |
| `partial` | the label contains the query, or each query word starts a label word |
| `approximate` | one label word is within edit distance 2, same initial (`proxma`) |

At equal tier a resolved name outranks a catalogue designation, then the shorter
label and finally the Gaia identifier, so the order is deterministic. A source
appears only once.

```json
{
  "query": "Barnard",
  "status": "ok",
  "local_only": true,
  "count": 1,
  "limit": 8,
  "candidates": [
    {
      "gaia_id": "4472832130942575872",
      "index": 243508,
      "label": "Barnard's Star",
      "alias": null,
      "match": "prefix",
      "origin": "cache"
    }
  ],
  "notice": "Suggestions locales : cache et alias documentés ; couverture partielle de SIMBAD."
}
```

`gaia_id` is always a JSON string: Gaia identifiers exceed the 53-bit integer
range of JSON numbers, and `5853498713190525696` would lose its last digits in a
float. `index` is the local catalogue row, never a reconstructed identifier.

Limits: queries shorter than two characters, and pure-digit queries (an
identifier is searched, not suggested), return an empty list; `limit` is clamped
to 1–20; text validation is the shared one (120 code points, no control
characters). `local_only` and `notice` are always present: this list is a
convenience over what is already cached, not a claim of SIMBAD coverage.

- **200** — candidates, possibly empty
- **400** — invalid query
- **503** — suggestion service unavailable (catalogue not loaded)

### `GET /api/source/{index}/designations?offline=<bool>`

Returns the designations SIMBAD documents for the exact Gaia identifier of the
catalogue source at `index`. The lookup is on demand and cached on disk; the
whole catalogue is never queried.

```json
{
  "status": "ok",
  "index": 306987,
  "gaia_id": "5853498713190525696",
  "common_name": "Proxima Centauri",
  "count": 55,
  "designations": [
    {"value": "NAME Proxima Centauri", "catalog": "Nom usuel", "kind": "name"},
    {"value": "HIP 70890", "catalog": "Hipparcos", "kind": "catalog"}
  ],
  "from_cache": true,
  "fetched_at": "2026-12-03T22:19:04.812Z",
  "provider": "SIMBAD",
  "server": "simbad.harvard.edu",
  "offline": false
}
```

`status` is one of `ok`, `empty`, `unverified`, `service_unavailable`,
`offline_unavailable`. `empty` means SIMBAD answered and returned nothing;
`unverified` means the answer did not contain the requested Gaia identifier and
was therefore discarded; `service_unavailable` means the service could not be
reached and nothing is cached. Only `ok` answers are written to the cache. Rows
are ordered by catalogue priority (names, Gaia, Hipparcos, HD, Gliese, variable
stars, 2MASS, then specialised catalogues) and deduplicated on the folded value.

With `offline=true` the network is never used: the route serves the cache or
returns `offline_unavailable`.

## Ranking routes

### `GET /api/encounters`

Closest approaches of catalogue stars to the Sun, under rectilinear uniform
motion.

| Parameter | Type | Default | Range |
|---|---|---|---|
| `direction` | `all` \| `past` \| `future` | `all` | — |
| `max_years` | float | 100000 | > 0, ≤ 100000 |
| `limit` | int | 50 | 1–1000 |

```json
{
  "release": "DR3",
  "reference_epoch": 2016.0,
  "direction": "all",
  "max_years": 100000,
  "model": "linear_uniform_motion",
  "uncertainties_propagated": false,
  "quality_validated": false,
  "complete_motion_only": true,
  "catalogue_source_count": 372226,
  "eligible_source_count": 169740,
  "count": 50,
  "results": [
    {
      "index": 0,
      "source_id": "…",
      "current_distance_pc": 0.0,
      "closest_time_years": 0.0,
      "closest_epoch": 2016.0,
      "closest_distance_pc": 0.0,
      "closest_distance_ly": 0.0,
      "speed_km_s": 0.0
    }
  ]
}
```

`eligible_source_count` is the number of sources with complete kinematics, i.e.
the population the ranking was computed from.

Parameter validation:

- `direction` accepts `all`, `past` or `future` (case-sensitive).
- `max_years` must be finite, strictly positive and no greater than
  the configured simulation horizon.
- `limit` must resolve to an integer between 1 and 1000.
- Duplicate occurrences of recognized query parameters return HTTP 422,
  even when their values are identical.
- Unknown query parameters are ignored.
- Extremely small positive horizons are accepted. An empty result is
  valid when no closest approach occurs within the requested interval.

### `GET /api/velocities`

Space-velocity ranking.

| Parameter | Type | Default | Range |
|---|---|---|---|
| `limit` | int | 50 | 1–1000 |

Same envelope as `/api/encounters`, with `unit: "km/s"` and results of the form
`{"index", "source_id", "speed_km_s"}`. Only complete kinematics are ranked.

Duplicate occurrences of `limit` return HTTP 422.
Unknown query parameters are ignored.

## Static routes

| Route | Content |
|---|---|
| `GET /explorer/` | The web client entry point (`index.html`) |
| `GET /explorer/{filename}` | Allowlisted client asset (`*.js`, `index.html`) |
| `GET /vendor/three/{filename}` | Allowlisted three.js files and its MIT licence text (`LICENSE`) |

Any other filename returns **404**, including files that exist on disk. There
is no directory listing and no generic static mount.

## Error model

- Unhandled server exceptions return **500** `text/plain` with
  `Cache-Control: no-store`; the exception text is not exposed to the client.
- Validation errors return **400** or **422** depending on the route.
- The API never returns a partial binary buffer: buffers are immutable for the
  lifetime of a catalogue generation, and a generation mismatch is signalled
  with 409 rather than mixed data.
