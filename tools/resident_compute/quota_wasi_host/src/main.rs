mod quota_fs;

use quota_fs::{QuotaFs, Quotas};
use std::{error::Error, fs, io, path::{Path, PathBuf}};
use sha2::{Digest, Sha256};
use wasmtime::{Config, Engine, Linker, Module, Store, StoreLimits, StoreLimitsBuilder};
use wasi_common::{I32Exit, Table, WasiCtx};

const STORAGE_EXIT: i32 = 73;
const FUEL_EXIT: i32 = 71;
const MEMORY_EXIT: i32 = 72;
const PYTHON_WASM_SHA256: &str = "706dcc16b2eeb89628b774de9fb6841896aa11e2d20b1ec40d70e5e968a43157";

struct HostState { wasi: WasiCtx, limits: StoreLimits }

fn main() {
    if std::env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("--precompile")) {
        if let Err(error) = precompile() { eprintln!("resident WASI precompile: {error:#}"); std::process::exit(70); }
        return;
    }
    if let Err(error) = run() {
        eprintln!("resident WASI host: {error:#}");
        std::process::exit(70);
    }
}

fn run() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args_os().skip(1);
    let wasm = PathBuf::from(args.next().ok_or("missing Python WASM path")?);
    let stage = PathBuf::from(args.next().ok_or("missing private stage path")?);
    let storage_bytes: usize = args.next().ok_or("missing storage limit")?.to_string_lossy().parse()?;
    let file_bytes: usize = args.next().ok_or("missing file limit")?.to_string_lossy().parse()?;
    let file_count: usize = args.next().ok_or("missing file count limit")?.to_string_lossy().parse()?;
    let directory_count: usize = args.next().ok_or("missing directory count limit")?.to_string_lossy().parse()?;
    let memory_bytes: usize = args.next().ok_or("missing memory limit")?.to_string_lossy().parse()?;
    let fuel: u64 = args.next().ok_or("missing fuel limit")?.to_string_lossy().parse()?;
    let guest_args: Vec<String> = args.map(|x| x.to_string_lossy().into_owned()).collect();
    let fs = QuotaFs::with_persistence(Quotas { storage_bytes, file_bytes, file_count, directory_count }, stage.join("work"));
    fs.insert_dir("lib")?;
    fs.insert_dir("work")?;
    seed_tree(&fs, &stage.join("lib"), "lib", true)?;
    seed_tree(&fs, &stage.join("work"), "work", false)?;

    let mut config = Config::new();
    config.consume_fuel(true);
    let engine = Engine::new(&config)?;
    let module = load_module(&engine, &wasm)?;
    let mut linker = Linker::<HostState>::new(&engine);
    wasi_common::sync::add_to_linker(&mut linker, |state| &mut state.wasi)?;
    let mut ctx = WasiCtx::new(
        wasi_common::sync::random_ctx(), wasi_common::sync::clocks_ctx(),
        wasi_common::sync::sched_ctx(), Table::new(),
    );
    ctx.set_stdin(Box::new(wasi_common::sync::stdio::stdin()));
    ctx.set_stdout(Box::new(wasi_common::sync::stdio::stdout()));
    ctx.set_stderr(Box::new(wasi_common::sync::stdio::stderr()));
    ctx.push_env("PYTHONHOME", "/sandbox")?;
    for arg in guest_args { ctx.push_arg(&arg)?; }
    ctx.push_preopened_dir(fs.root(), "/sandbox")?;
    let limits = StoreLimitsBuilder::new().memory_size(memory_bytes).memories(1).instances(1).tables(4).build();
    let mut store = Store::new(&engine, HostState { wasi: ctx, limits });
    store.limiter(|state| &mut state.limits);
    store.set_fuel(fuel)?;

    let run_result = (|| -> wasmtime::Result<()> {
        let instance = linker.instantiate(&mut store, &module)?;
        let start = instance.get_typed_func::<(), ()>(&mut store, "_start")?;
        start.call(&mut store, ())?;
        Ok(())
    })();

    export_tree(&fs, &stage.join("work"), "work")?;
    if fs.exceeded() {
        std::process::exit(STORAGE_EXIT);
    }
    if let Err(error) = run_result {
        if let Some(exit) = error.downcast_ref::<I32Exit>() {
            std::process::exit(exit.0.clamp(0, 255));
        }
        let message = format!("{error:#}");
        eprintln!("{message}");
        if error.downcast_ref::<wasmtime::Trap>() == Some(&wasmtime::Trap::OutOfFuel) {
            std::process::exit(FUEL_EXIT);
        }
        let lower = message.to_lowercase();
        if lower.contains("memory") || lower.contains("allocation") { std::process::exit(MEMORY_EXIT); }
        return Err(error.into());
    }
    Ok(())
}

fn configured_engine() -> Result<Engine, Box<dyn Error>> {
    let mut config = Config::new();
    config.consume_fuel(true);
    Ok(Engine::new(&config)?)
}

fn digest(bytes: &[u8]) -> String {
    Sha256::digest(bytes).iter().map(|b| format!("{b:02x}")).collect()
}

fn precompile() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args_os().skip(2);
    let wasm = PathBuf::from(args.next().ok_or("missing Python WASM path")?);
    let output = PathBuf::from(args.next().ok_or("missing serialized module path")?);
    let source = fs::read(&wasm)?;
    if digest(&source) != PYTHON_WASM_SHA256 { return Err("Python WASM digest mismatch".into()); }
    let engine = configured_engine()?;
    let module = Module::new(&engine, &source)?;
    let compiled = module.serialize()?;
    let temp = output.with_extension("cwasm.partial");
    fs::write(&temp, &compiled)?;
    fs::rename(&temp, &output)?;
    let hash_file = output.with_extension("cwasm.sha256");
    fs::write(hash_file, digest(&compiled))?;
    Ok(())
}

fn load_module(engine: &Engine, wasm: &Path) -> Result<Module, Box<dyn Error>> {
    let cache = wasm.with_extension("cwasm");
    let hash_file = wasm.with_extension("cwasm.sha256");
    if cache.is_file() && hash_file.is_file() {
        let compiled = fs::read(&cache)?;
        if fs::read_to_string(&hash_file)?.trim() == digest(&compiled) {
            // The serialized artifact is generated from the pinned Python WASI module by this host.
            if let Ok(module) = unsafe { Module::deserialize(engine, compiled) } {
                return Ok(module);
            }
        }
    }
    let source = fs::read(wasm)?;
    if digest(&source) != PYTHON_WASM_SHA256 { return Err("Python WASM digest mismatch".into()); }
    Ok(Module::new(engine, &source)?)
}

fn seed_tree(fs: &QuotaFs, host: &Path, guest: &str, read_only: bool) -> Result<(), Box<dyn Error>> {
    for item in fs::read_dir(host)? {
        let item = item?;
        let path = item.path();
        let ty = item.file_type()?;
        let name = item.file_name().to_string_lossy().into_owned();
        let rel = format!("{guest}/{name}");
        if ty.is_symlink() { return Err(io::Error::new(io::ErrorKind::InvalidData, "symlink in seeded files").into()); }
        if ty.is_dir() {
            fs.insert_dir(&rel)?;
            seed_tree(fs, &path, &rel, read_only)?;
        } else if ty.is_file() {
            let bytes = fs::read(path)?;
            fs.insert_file(&rel, &bytes, read_only)?;
        }
    }
    Ok(())
}

fn export_tree(fs: &QuotaFs, host: &Path, guest: &str) -> Result<(), Box<dyn Error>> {
    if host.exists() {
        fs::remove_dir_all(host)?;
    }
    fs::create_dir_all(host)?;
    for (name, bytes) in fs.files_under(guest) {
        let target = host.join(name.replace('/', std::path::MAIN_SEPARATOR_STR));
        if let Some(parent) = target.parent() { fs::create_dir_all(parent)?; }
        let temp = target.with_extension("yggtmp");
        fs::write(&temp, bytes)?;
        fs::rename(temp, target)?;
    }
    Ok(())
}
