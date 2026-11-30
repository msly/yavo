//! Content-addressed cache for the C back end.
//!
//! The front end takes a few milliseconds; nearly all of a build is `zig cc`. The cache key is
//! derived from what the back end actually consumes — the generated C bytes, the runtime header,
//! the exact compiler command line (flags, target triple), the pinned toolchain lock and the
//! compiler executable path, and, for native builds, the host CPU — so any change in the source
//! graph or the Yavo compiler that changes the generated C also changes the key, and changes that
//! leave the C identical correctly reuse the binary.
//!
//! Layout: `<root>/build/<key>/{main.c, yavo_rt.h, out, out.sha256}`. The C inputs live at a stable
//! per-key path so that zig's own cache also hits after a Yavo cache eviction. Publishing is atomic
//! (write out in a unique writer directory, then rename); a hit is only trusted when the stored SHA-256
//! matches the binary's bytes, so a torn or corrupted entry is rebuilt rather than used.
//! Runtime PCHs have a separate content-addressed cache under `<root>/pch/<key>`.
//!
//! The cache is used only with the pinned zig toolchain (a `YAVO_CC` override has no identity we
//! can hash). `YAVO_NO_CACHE=1` disables it; `YAVO_CACHE_DIR` relocates it. `yavo verify` builds
//! through its own path with fresh caches and never consults this one.

use std::ffi::OsString;
use std::fs;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use sha2::{Digest, Sha256};

// v2 keeps the linked basename stable: Mach-O ad-hoc signatures embed it. Old entries
// can contain a random temporary filename despite having a valid stored checksum.
const SCHEMA: &str = "yavo-build-cache/2";
/// Entries kept after a publish; older ones (by last use) are removed.
const MAX_ENTRIES: usize = 256;
const MAX_PCH_ENTRIES: usize = 32;

pub struct Inputs<'a> {
    pub c_code: &'a str,
    pub runtime_header: &'a str,
    pub toolchain_lock: &'a str,
    pub compiler: &'a Path,
    /// The compiler arguments excluding input/output paths, in order.
    pub args: &'a [OsString],
    /// True when no `-target` is given, so the binary depends on the host CPU.
    pub native: bool,
}

pub fn root() -> Option<PathBuf> {
    if std::env::var_os("YAVO_NO_CACHE").is_some_and(|v| !v.is_empty() && v != "0") {
        return None;
    }
    if let Some(dir) = std::env::var_os("YAVO_CACHE_DIR").filter(|v| !v.is_empty()) {
        return Some(PathBuf::from(dir));
    }
    if cfg!(windows) {
        return std::env::var_os("LOCALAPPDATA").map(|d| PathBuf::from(d).join("yavo").join("cache"));
    }
    if cfg!(target_os = "macos") {
        return std::env::var_os("HOME").map(|h| PathBuf::from(h).join("Library/Caches/yavo"));
    }
    std::env::var_os("XDG_CACHE_HOME")
        .filter(|v| !v.is_empty())
        .map(|d| PathBuf::from(d).join("yavo"))
        .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".cache").join("yavo")))
}

fn field(h: &mut Sha256, name: &str, bytes: &[u8]) {
    // Length-prefixed fields: no two different input tuples can hash the same byte stream.
    h.update(name.as_bytes());
    h.update([0]);
    h.update((bytes.len() as u64).to_le_bytes());
    h.update(bytes);
}

pub fn key(inputs: &Inputs) -> String {
    let mut h = Sha256::new();
    field(&mut h, "schema", SCHEMA.as_bytes());
    field(&mut h, "c", inputs.c_code.as_bytes());
    field(&mut h, "runtime", inputs.runtime_header.as_bytes());
    field(&mut h, "lock", inputs.toolchain_lock.as_bytes());
    field(&mut h, "compiler", inputs.compiler.to_string_lossy().as_bytes());
    for arg in inputs.args {
        field(&mut h, "arg", arg.to_string_lossy().as_bytes());
    }
    if inputs.native {
        field(&mut h, "host", host_fingerprint().as_bytes());
    }
    format!("{:x}", h.finalize())
}

/// Native builds let zig pick the host CPU's features, so a cache directory shared between
/// machines (e.g. a network home) must not hand one CPU's binary to another.
fn host_fingerprint() -> String {
    let mut s = format!("{}-{}", std::env::consts::ARCH, std::env::consts::OS);
    if let Ok(info) = fs::read_to_string("/proc/cpuinfo") {
        for line in info.lines() {
            let name = line.split(':').next().unwrap_or("").trim();
            if matches!(name, "flags" | "Features" | "model name" | "CPU part" | "CPU implementer") {
                s.push('\n');
                s.push_str(line);
            }
            if line.trim().is_empty() {
                break; // the first processor block describes the CPU model
            }
        }
    }
    s
}

pub fn sha256_file(path: &Path) -> io::Result<String> {
    let mut file = fs::File::open(path)?;
    let mut h = Sha256::new();
    let mut buf = [0u8; 64 * 1024];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(format!("{:x}", h.finalize()))
}

/// Prepare a reusable runtime precompiled header. Its key is independent of user code,
/// but includes runtime bytes, target, compiler, optimization and instrumentation settings.
/// The published header is immutable: PCH readers validate its timestamp as well as its bytes.
/// Unique temporary outputs and atomic renames prevent readers opening a partial PCH.
pub fn runtime_pch(
    root: &Path, key: &str, header: &str,
    compile: impl FnOnce(&Path, &Path) -> Result<(), String>,
) -> io::Result<(PathBuf, bool)> {
    let dir = root.join("pch").join(key);
    fs::create_dir_all(&dir)?;
    // The PCH can embed its header's absolute path; it must be stable across builds.
    let dir = fs::canonicalize(dir)?;
    let header_path = dir.join("yavo_rt.h");
    let pch = dir.join("yavo_rt.pch");
    let sum_path = dir.join("yavo_rt.pch.sha256");
    prepare_pch_header(&header_path, &sum_path, header.as_bytes())?;
    let valid = || -> bool {
        let Ok(expected) = fs::read_to_string(&sum_path) else { return false };
        sha256_file(&pch).is_ok_and(|actual| actual == expected.trim())
    };
    if valid() {
        touch_file(&sum_path);
        return Ok((pch, true));
    }

    let temp = dir.join(format!(".yavo_rt.pch.tmp-{}", unique_suffix()));
    if let Err(e) = compile(&header_path, &temp) {
        let _ = fs::remove_file(&temp);
        return Err(io::Error::other(e));
    }
    let built_sum = match sha256_file(&temp) {
        Ok(sum) => sum,
        Err(e) => { let _ = fs::remove_file(&temp); return Err(e); }
    };
    if let Err(e) = fs::rename(&temp, &pch) {
        let _ = fs::remove_file(&temp);
        // Windows cannot replace an existing PCH. Another writer may have published first.
        if valid() { return Ok((pch, true)); }
        return Err(e);
    }
    write_atomic(&sum_path, built_sum.as_bytes())?;
    evict_pch(root, key);
    Ok((pch, false))
}

/// Publish complete header bytes without replacing an existing file, even on concurrent misses.
/// Replacing identical bytes still changes the mtime recorded inside an in-flight or ready PCH.
fn prepare_pch_header(path: &Path, sum_path: &Path, bytes: &[u8]) -> io::Result<()> {
    let check = |actual: Vec<u8>| -> io::Result<()> {
        if actual == bytes { Ok(()) } else {
            Err(io::Error::new(io::ErrorKind::InvalidData, "cached runtime header does not match its key"))
        }
    };
    match fs::read(path) {
        Ok(actual) => return check(actual),
        Err(e) if e.kind() == io::ErrorKind::NotFound => {},
        Err(e) => return Err(e),
    }
    // Invalidate an orphan PCH before the new header becomes visible. Otherwise another
    // caller could pair that newly created header with the old PCH's still-valid checksum.
    match fs::remove_file(sum_path) {
        Ok(()) => {},
        Err(e) if e.kind() == io::ErrorKind::NotFound => {},
        Err(e) => return Err(e),
    }
    let temp = path.with_file_name(format!(".yavo_rt.h.tmp-{}", unique_suffix()));
    let mut file = fs::OpenOptions::new().write(true).create_new(true).open(&temp)?;
    let written = file.write_all(bytes);
    drop(file);
    if let Err(e) = written {
        let _ = fs::remove_file(&temp);
        return Err(e);
    }
    // A same-directory hard link publishes the fully written file atomically and never
    // replaces a winner. Unsupported filesystems use the existing direct-build fallback.
    let published = fs::hard_link(&temp, path);
    let _ = fs::remove_file(&temp);
    match published {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => check(fs::read(path)?),
        Err(e) => Err(e),
    }
}

fn touch_file(path: &Path) {
    if let Ok(file) = fs::File::open(path) { let _ = file.set_modified(SystemTime::now()); }
}

/// Keep only recent runtime-header objects. A runtime version typically needs at most 24
/// target/mode/instrumentation combinations; avoid unbounded growth across compiler upgrades.
fn evict_pch(root: &Path, keep: &str) {
    let limit = std::env::var("YAVO_PCH_MAX_ENTRIES").ok()
        .and_then(|v| v.parse::<usize>().ok()).unwrap_or(MAX_PCH_ENTRIES).max(1);
    let Ok(read) = fs::read_dir(root.join("pch")) else { return };
    let mut entries: Vec<(SystemTime, PathBuf)> = read.filter_map(Result::ok)
        .filter(|e| e.file_type().map(|t| t.is_dir()).unwrap_or(false))
        .filter(|e| e.file_name().to_string_lossy() != keep)
        .map(|e| {
            let modified = fs::metadata(e.path().join("yavo_rt.pch.sha256"))
                .and_then(|m| m.modified()).unwrap_or(UNIX_EPOCH);
            (modified, e.path())
        })
        .collect();
    if entries.len() < limit { return; }
    entries.sort();
    let excess = entries.len() + 1 - limit;
    for (_, path) in entries.into_iter().take(excess) {
        let _ = fs::remove_dir_all(path);
    }
}

fn unique_suffix() -> String {
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);
    format!("{}-{}", std::process::id(), nanos)
}

/// Writes `bytes` to `path` atomically, so concurrent builds never read a half-written file.
pub fn write_atomic(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let tmp = path.with_file_name(format!(
        ".{}.tmp-{}",
        path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default(),
        unique_suffix()
    ));
    fs::write(&tmp, bytes)?;
    fs::rename(&tmp, path).inspect_err(|_| {
        let _ = fs::remove_file(&tmp);
    })
}

pub struct Entry {
    pub dir: PathBuf,
}

/// A private writer directory preserves concurrency without changing the linked basename.
/// Mach-O code signing records that basename in the output, even after it is renamed.
pub struct ScratchOutput {
    directory: PathBuf,
    output: PathBuf,
}

impl ScratchOutput {
    pub fn path(&self) -> &Path { &self.output }
}

impl Drop for ScratchOutput {
    fn drop(&mut self) {
        // Cover compilation errors, failed publication and any backend side files.
        let _ = fs::remove_dir_all(&self.directory);
    }
}

impl Entry {
    pub fn open(root: &Path, key: &str) -> io::Result<Entry> {
        let dir = root.join("build").join(key);
        fs::create_dir_all(&dir)?;
        Ok(Entry { dir })
    }

    pub fn c_file(&self) -> PathBuf {
        self.dir.join("main.c")
    }

    fn out(&self) -> PathBuf {
        self.dir.join("out")
    }

    fn sum(&self) -> PathBuf {
        self.dir.join("out.sha256")
    }

    /// Copies a verified cached binary to `output`. Returns false on any miss or mismatch.
    pub fn restore(&self, output: &Path) -> bool {
        let Ok(expected) = fs::read_to_string(self.sum()) else { return false };
        let Ok(actual) = sha256_file(&self.out()) else { return false };
        if expected.trim() != actual {
            // Torn or corrupted entry: drop it so the rebuild republishes a good one.
            let _ = fs::remove_file(self.sum());
            return false;
        }
        if copy_to(&self.out(), output).is_err() {
            return false;
        }
        touch(&self.dir);
        true
    }

    /// Writes the C inputs at their stable paths (atomically; content is identical for every
    /// writer of this key).
    pub fn stage(&self, c_code: &str, runtime_header: &str) -> io::Result<()> {
        write_atomic(&self.c_file(), c_code.as_bytes())?;
        write_atomic(&self.dir.join("yavo_rt.h"), runtime_header.as_bytes())
    }

    /// Independent writer storage with the same final basename on every cache miss.
    pub fn scratch_output(&self) -> io::Result<ScratchOutput> {
        let directory = self.dir.join(format!(".out.tmp-{}", unique_suffix()));
        fs::create_dir(&directory)?;
        Ok(ScratchOutput { output: directory.join("out"), directory })
    }

    /// Publishes a freshly built binary and copies it to `output`.
    pub fn publish(&self, built: &Path, output: &Path) -> io::Result<()> {
        let sum = sha256_file(built)?;
        copy_to(built, output)?;
        // Binary first, then its checksum: a reader that sees the checksum also sees a binary
        // (possibly another writer's identical one), and verifies it before use.
        fs::rename(built, self.out())?;
        write_atomic(&self.sum(), sum.as_bytes())?;
        touch(&self.dir);
        Ok(())
    }
}

fn copy_to(from: &Path, to: &Path) -> io::Result<()> {
    // Copy rather than link: the user may modify or strip their output without touching the cache.
    // Copy to a sibling temporary and rename so a running old binary is never overwritten in place.
    let tmp = to.with_file_name(format!(
        ".{}.yavo-tmp-{}",
        to.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default(),
        unique_suffix()
    ));
    fs::copy(from, &tmp)?;
    fs::rename(&tmp, to).inspect_err(|_| {
        let _ = fs::remove_file(&tmp);
    })
}

fn touch(dir: &Path) {
    if let Ok(file) = fs::File::open(dir.join("out.sha256")) {
        let _ = file.set_modified(SystemTime::now());
    }
}

fn last_use(dir: &Path) -> SystemTime {
    fs::metadata(dir.join("out.sha256"))
        .or_else(|_| fs::metadata(dir))
        .and_then(|m| m.modified())
        .unwrap_or(UNIX_EPOCH)
}

/// Keeps at most `MAX_ENTRIES` entries (by last use). Best effort; errors are ignored.
pub fn evict(root: &Path, keep: &str) {
    let limit = std::env::var("YAVO_CACHE_MAX_ENTRIES").ok().and_then(|v| v.parse().ok()).unwrap_or(MAX_ENTRIES);
    let Ok(read) = fs::read_dir(root.join("build")) else { return };
    let mut entries: Vec<(SystemTime, PathBuf)> = read
        .filter_map(Result::ok)
        .filter(|e| e.file_type().map(|t| t.is_dir()).unwrap_or(false))
        .filter(|e| e.file_name().to_string_lossy() != keep)
        .map(|e| (last_use(&e.path()), e.path()))
        .collect();
    if entries.len() < limit {
        return;
    }
    entries.sort();
    let excess = entries.len() + 1 - limit.max(1);
    for (_, path) in entries.into_iter().take(excess) {
        let _ = fs::remove_dir_all(path);
    }
}
