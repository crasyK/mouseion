//! Mouseion's shared runner library (Rust), the twin of `lib/py/mouseion_lib` and `lib/ts/src` (the user's decision
//! 20). What every entry's bare runner did the same way; an entry keeps only what is its harness's.
//!
//! - `json`: JSON written compactly in stored member order, objects in a given order, `diff` by member name
//! - `recording`: the proxy's lines, url paths, answered or not, requests of one kind
//! - `compare`: `Tally`, one request against its recording (JSON, then bytes)
//! - `verdict`: the verdict lines `tools/verify.py` reads, and `Report`
//! - `sse`: server-sent events split as the recording proxy splits them
//! - `chat`: Chat Completions streams accumulated, tool results in a recorded request
//! - `cli`: `--name value` flags, `main`, `--task`, the key, `--log`
//! - `harness`: a harness file loaded with host values, the run's end reason, a response's `attempts`
//! - `replay`: recorded streams per kind, tool results from later requests, stops at kinds not built
//! - `live`: one HTTP/1.1 exchange for the never-run live mode
//! - `o200k`: o200k_base token counts (tiktoken's BPE), the vocabulary in `lib/data/`
//!
//! An entry depends on it by path: `mouseion-lib = { path = "../../../lib/rs" }`.

pub mod chat;
pub mod cli;
pub mod compare;
pub mod harness;
pub mod json;
pub mod live;
pub mod o200k;
pub mod recording;
pub mod replay;
pub mod sse;
pub mod verdict;
