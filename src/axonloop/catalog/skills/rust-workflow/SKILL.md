---
name: rust-workflow
description: "Work on Rust and Rust integrations using native cargo tools and measured resource usage."
---

Inspect workspace Cargo.toml, lockfile, features and target. Use existing cargo fmt/check/test/clippy, targeted package flags and release benchmarks if needed. Review unsafe, FFI lifetimes, Send/Sync, cancellation, bounded queues, error propagation, allocation and I/O. For hybrid Rust/PHP/Go boundary test contract, ownership, platform build and failure behavior. Avoid premature async or unsafe optimizations.

Autonomous work: `python .axonloop/axonloop.py commands check` shows whether cargo and the linker are found (Windows needs the MSVC Build Tools; that is an owner install) and `commands run check` is the edit loop (`cargo check --workspace --all-targets`), `commands run test` uses nextest when installed, `lint` runs clippy, `format-check` rustfmt. A failed run is diagnosed (linker missing, Cargo.lock out of date, another cargo holding the file lock: wait, never kill it, and give each parallel agent its own `CARGO_TARGET_DIR`). `commands speed` lists sccache, a faster linker and smaller dev debug info with their risk; benchmark `cargo clean -p <crate>; time cargo build` before and after, and apply with `commands speed --apply ID`.
