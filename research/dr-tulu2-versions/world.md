# The world (runs/2026-12-10-dr-tulu2-rec1/)

**Service:** DR Tulu's own `drtulu2.services.bm25_server:create_app` (FastAPI: `/search` in query and URL modes,
`/terminal`, the whitelisted pipeline runner), in the same image, wrapped by `mouseion_tap.py` (an ASGI tap that logs
every exchange) and served by uvicorn on `svc:8000`.

**Index:** BrowseComp-Plus's prebuilt BM25 index (`Tevatron/browsecomp-plus-indexes` @ `b3f37f70c338`, `bm25/`;
100,195 documents), the one Open Deep Research's run uses (`~/mouseion/odr/index/bm25` on the PC).

**Corpus:** DR Tulu's SQLite byte-offset form (`corpus.sqlite` + `documents/*.jsonl`), built by
`prepare-corpus.py` from `Tevatron/browsecomp-plus-corpus` @ `b27b02bc3e45511b8b82a13e6f90ce761df726f6` (MIT); the
index's document ids equal the corpus's (checked). The index stores no URLs, so the URL mode needs this corpus.

**Questions:** Open Deep Research's: our smoke question and BrowseComp-Plus query ids 244, 413, 481, 502, 513, 673,
747, 769, 876, 1089, decrypted on the PC only (`~/mouseion/odr/questions/`); docs keep their sha256.

**World log** (per trial, `world.jsonl` = `mouseion-world.jsonl` + `world-svc.jsonl` by time; next to the recording
as `recordings/openrouter/<trial>.world.jsonl`): the launcher's `start`/`end`, the `uuid4` draws, every service
exchange (method, path, request and answer bodies, status). The copy's tools send exactly the logged requests and
read the logged answers; a request that differs stops the replay.
