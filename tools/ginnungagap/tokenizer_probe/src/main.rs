use serde_json::{json, Value};
use splintr::core::gguf::{from_gguf_vocab, GgufVocab};
use std::{env, fs, io::{self, BufRead, Write}};

fn required_string<'a>(value: &'a Value, key: &str) -> Result<&'a str, String> {
    value.get(key).and_then(Value::as_str)
        .ok_or_else(|| format!("missing tokenizer string {key}"))
}

fn strings(value: &Value, key: &str) -> Result<Vec<String>, String> {
    value.get(key).and_then(Value::as_array)
        .ok_or_else(|| format!("missing tokenizer array {key}"))?
        .iter().map(|item| item.as_str().map(str::to_owned)
            .ok_or_else(|| format!("non-string entry in tokenizer array {key}")))
        .collect()
}

fn optional_bool(value: &Value, key: &str) -> Option<bool> {
    value.get(key).and_then(Value::as_bool)
}

fn optional_u32(value: &Value, key: &str) -> Option<u32> {
    value.get(key).and_then(Value::as_u64).and_then(|number| u32::try_from(number).ok())
}

fn run() -> Result<(), String> {
    let mut args = env::args().skip(1);
    let first = args.next().ok_or("usage: tokenizer-probe [--serve] INPUT.json")?;
    let serve = first == "--serve";
    let input_path = if serve {
        args.next().ok_or("usage: tokenizer-probe --serve INPUT.json")?
    } else { first };
    if args.next().is_some() { return Err("unexpected tokenizer argument".to_owned()); }
    let input: Value = serde_json::from_slice(&fs::read(input_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let metadata = input.get("vocab").ok_or("missing vocab")?;
    let model = required_string(metadata, "model")?.to_owned();
    let pre = metadata.get("pre").and_then(Value::as_str).map(str::to_owned);
    let add_bos_token = optional_bool(metadata, "add_bos_token");
    let bos_token_id = optional_u32(metadata, "bos_token_id");
    let token_types = metadata.get("token_type").and_then(Value::as_array)
        .ok_or("missing tokenizer token_type")?.iter()
        .map(|item| item.as_u64().and_then(|number| u32::try_from(number).ok())
            .ok_or_else(|| "invalid tokenizer token_type".to_owned()))
        .collect::<Result<Vec<_>, _>>()?;
    let vocab = GgufVocab {
        model,
        tokens: strings(metadata, "tokens")?,
        scores: None,
        merges: Some(strings(metadata, "merges")?),
        token_type: Some(token_types),
        add_space_prefix: optional_bool(metadata, "add_space_prefix"),
        remove_extra_whitespaces: optional_bool(metadata, "remove_extra_whitespaces"),
        add_bos_token,
        add_eos_token: optional_bool(metadata, "add_eos_token"),
        bos_token_id,
        eos_token_id: optional_u32(metadata, "eos_token_id"),
        unknown_token_id: optional_u32(metadata, "unknown_token_id"),
        padding_token_id: optional_u32(metadata, "padding_token_id"),
        cls_token_id: optional_u32(metadata, "cls_token_id"),
        sep_token_id: optional_u32(metadata, "sep_token_id"),
        pre,
        precompiled_charsmap: None,
    };
    let vocabulary_size = vocab.tokens.len();
    let merge_count = vocab.merges.as_ref().map_or(0, Vec::len);
    let tokenizer = from_gguf_vocab(vocab).map_err(|error| format!("GGUF tokenizer refused: {error}"))?;
    if serve {
        let mut output = io::BufWriter::new(io::stdout().lock());
        writeln!(output, "{}", json!({"ready": true, "tokenizer_backend": tokenizer.family(),
            "vocabulary_size": vocabulary_size, "merge_count": merge_count}))
            .map_err(|error| error.to_string())?;
        output.flush().map_err(|error| error.to_string())?;
        for line in io::stdin().lock().lines() {
            let line = line.map_err(|error| error.to_string())?;
            if line.len() > 4 * 1024 * 1024 {
                return Err("tokenizer request exceeds 4 MiB".to_owned());
            }
            let request: Value = serde_json::from_str(&line).map_err(|error| error.to_string())?;
            let text = required_string(&request, "text")?;
            let count = tokenizer.encode(text).len();
            writeln!(output, "{}", json!({"token_count": count}))
                .map_err(|error| error.to_string())?;
            output.flush().map_err(|error| error.to_string())?;
        }
        return Ok(());
    }
    let texts = input.get("texts").and_then(Value::as_array).ok_or("missing texts")?;
    let mut observations = Vec::with_capacity(texts.len());
    for item in texts {
        let name = required_string(item, "name")?;
        let text = required_string(item, "text")?;
        let token_ids = tokenizer.encode(text);
        observations.push(json!({
            "name": name,
            "token_count": token_ids.len(),
            "bos_included": token_ids.first().is_some_and(|id| Some(*id) == bos_token_id),
        }));
    }
    println!("{}", json!({
        "tokenizer_backend": tokenizer.family(),
        "vocabulary_size": vocabulary_size,
        "merge_count": merge_count,
        "add_bos_token": add_bos_token,
        "observations": observations,
    }));
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("tokenizer-probe: {error}");
        std::process::exit(2);
    }
}
