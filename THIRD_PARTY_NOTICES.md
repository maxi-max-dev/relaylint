# Third-party notices

RelayLint source code is licensed under the repository's MIT License. The
project depends on third-party software that remains under its own license.
This file records the direct runtime and build dependencies used by the frozen
local package. Exact resolved versions and artifact hashes are in `uv.lock`.

| Component | Frozen version or constraint | License recorded by the installed package | Upstream |
|---|---:|---|---|
| Google Agent Development Kit for Python | 2.8.0 | Apache License 2.0 | <https://github.com/google/adk-python> |
| Google Gen AI Python SDK | 2.20.0, resolved transitively by ADK | Apache License 2.0 | <https://github.com/googleapis/python-genai> |
| FastAPI | 0.141.1 | MIT | <https://github.com/fastapi/fastapi> |
| Pydantic | 2.13.5 | MIT | <https://github.com/pydantic/pydantic> |
| Uvicorn | 0.52.4 | BSD 3-Clause | <https://github.com/Kludex/uvicorn> |
| Python slim base image | `python:3.11-slim` | Python and Debian component licenses retained in the image | <https://hub.docker.com/_/python> |
| uv | 0.10.9 in the Dockerfile | Upstream license applies | <https://github.com/astral-sh/uv> |

The locked installation retains license files shipped in Python package
`.dist-info/licenses` directories. Transitive packages are not relicensed by
RelayLint. Review `uv.lock` and the installed package license files if the
distribution method changes.

The application repository does not contain the demo video's fonts, voice
model, narration, SFX, HyperFrames source, or GSAP source. Their provenance is
tracked separately in `outputs/submission/MEDIA_LICENSE_RECORD.md` in the
private submission package.
