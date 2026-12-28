//! Tema nativo de ejemplo: el color de acento cambia con cada tema que suena.

use flaco_plugin::{run, Host, Plugin, Value};

const ACENTOS: [&str; 5] = ["#ff9e64", "#f7768e", "#e0af68", "#ff7ab2", "#c099ff"];

struct Atardecer;

impl Plugin for Atardecer {
    fn event(&mut self, host: &mut Host, event: &str, data: &Value) {
        if event == "track" {
            let id = data["state"]["id"].as_i64().unwrap_or(0).unsigned_abs() as usize;
            host.set_colors(&[("acc", ACENTOS[id % ACENTOS.len()])]);
        }
    }
}

fn main() {
    run(Atardecer);
}
