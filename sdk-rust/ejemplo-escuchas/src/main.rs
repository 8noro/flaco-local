//! Plugin de ejemplo: cuenta los temas escuchados. Se consulta en /_plugins/escuchas/total.

use flaco_plugin::{json, run, Host, Plugin, Request, Response, Value};

#[derive(Default)]
struct Escuchas {
    total: u64,
}

impl Plugin for Escuchas {
    fn init(&mut self, host: &mut Host) {
        self.total = std::fs::read_to_string(host.data_dir.join("total"))
            .ok()
            .and_then(|t| t.trim().parse().ok())
            .unwrap_or(0);
    }

    fn event(&mut self, host: &mut Host, event: &str, data: &Value) {
        if event != "track" || data["state"]["id"].as_i64().unwrap_or(0) == 0 {
            return;
        }
        self.total += 1;
        if let Err(e) = std::fs::write(host.data_dir.join("total"), self.total.to_string()) {
            host.log(format!("no pude guardar: {e}"));
        }
    }

    fn request(&mut self, _host: &mut Host, request: Request) -> Response {
        match request.path.as_str() {
            "/total" => Response::json(json!({"total": self.total})),
            _ => Response::not_found(),
        }
    }
}

fn main() {
    run(Escuchas::default());
}
