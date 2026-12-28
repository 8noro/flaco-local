//! SDK de plugins y temas nativos de FLACo! Local.
//!
//! Se implementa [`Plugin`] y se llama a [`run`]. El protocolo (una línea JSON por mensaje
//! en stdin/stdout) está en NATIVO.md; con este crate no hace falta conocerlo.
//! No uses `println!`: stdout es del protocolo. Para escribir en flaco.log usá [`Host::log`].

use std::collections::HashMap;
use std::io::{self, BufRead, Write};
use std::path::PathBuf;

pub use serde_json::{json, Value};

/// Lo que el plugin le puede pedir a FLACo!.
pub struct Host {
    pub id: String,
    /// Carpeta para guardar datos; sobrevive a las actualizaciones.
    pub data_dir: PathBuf,
    /// Los ajustes declarados en plugin.json.
    pub settings: Value,
    out: Box<dyn Write>,
}

impl Host {
    fn send(&mut self, message: Value) {
        // si FLACo! ya se cerró no hay a quién avisarle
        let _ = writeln!(self.out, "{message}").and_then(|_| self.out.flush());
    }

    pub fn log(&mut self, text: impl AsRef<str>) {
        self.send(json!({"type": "log", "message": text.as_ref()}));
    }

    /// Solo temas: pisa colores en vivo, por ejemplo `[("acc", "#ff8800")]`.
    /// Claves: bg, s1, s2, s3, tx, mu, acc, like. Valores: `#rrggbb`.
    pub fn set_colors(&mut self, colors: &[(&str, &str)]) {
        let map: serde_json::Map<String, Value> =
            colors.iter().map(|(k, v)| (k.to_string(), json!(v))).collect();
        self.send(json!({"type": "vars", "vars": map}));
    }
}

/// Un pedido a `/_plugins/<id>/<ruta>`.
pub struct Request {
    pub method: String,
    pub path: String,
    pub query: HashMap<String, String>,
    pub body: String,
}

pub struct Response {
    pub status: u16,
    pub content_type: String,
    pub body: String,
}

impl Response {
    pub fn json(value: Value) -> Self {
        Self { status: 200, content_type: "application/json".into(), body: value.to_string() }
    }

    pub fn text(text: impl Into<String>) -> Self {
        Self { status: 200, content_type: "text/plain; charset=utf-8".into(), body: text.into() }
    }

    pub fn not_found() -> Self {
        Self { status: 404, content_type: "text/plain".into(), body: "no existe".into() }
    }
}

/// Todos los métodos son opcionales. Se llaman de a uno: no hagas esperas largas adentro.
pub trait Plugin {
    fn init(&mut self, _host: &mut Host) {}
    /// start, track, play, pause, dvd_open, dvd_close. `data["state"]` trae lo que suena.
    fn event(&mut self, _host: &mut Host, _event: &str, _data: &Value) {}
    fn settings(&mut self, _host: &mut Host) {}
    fn request(&mut self, _host: &mut Host, _request: Request) -> Response {
        Response::not_found()
    }
    fn shutdown(&mut self, _host: &mut Host) {}
}

fn text(value: &Value) -> String {
    value.as_str().unwrap_or_default().to_string()
}

/// Atiende a FLACo! hasta que pida cerrar o se cierre la tubería.
pub fn run<P: Plugin>(plugin: P) {
    serve(plugin, io::stdin().lock(), Box::new(io::stdout()));
}

fn serve<P: Plugin>(mut plugin: P, input: impl BufRead, out: Box<dyn Write>) {
    let mut host = Host { id: String::new(), data_dir: PathBuf::new(), settings: json!({}), out };
    for line in input.lines() {
        let Ok(line) = line else { break };
        let Ok(mut message) = serde_json::from_str::<Value>(&line) else { continue };
        match message["type"].as_str().unwrap_or_default() {
            "init" => {
                host.id = text(&message["id"]);
                host.data_dir = PathBuf::from(text(&message["data_dir"]));
                host.settings = message["settings"].take();
                plugin.init(&mut host);
            }
            "event" => {
                let event = text(&message["event"]);
                plugin.event(&mut host, &event, &message);
            }
            "settings" => {
                host.settings = message["settings"].take();
                plugin.settings(&mut host);
            }
            "request" => {
                let query = message["query"]
                    .as_object()
                    .map(|m| m.iter().map(|(k, v)| (k.clone(), text(v))).collect())
                    .unwrap_or_default();
                let request = Request {
                    method: text(&message["method"]),
                    path: text(&message["path"]),
                    query,
                    body: text(&message["body"]),
                };
                let r = plugin.request(&mut host, request);
                host.send(json!({"type": "response", "id": message["id"], "status": r.status,
                                 "content_type": r.content_type, "body": r.body}));
            }
            "shutdown" => break,
            _ => {}
        }
    }
    plugin.shutdown(&mut host);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Arc, Mutex};

    struct Buffer(Arc<Mutex<Vec<u8>>>);
    impl Write for Buffer {
        fn write(&mut self, data: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(data);
            Ok(data.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    struct Echo;
    impl Plugin for Echo {
        fn request(&mut self, _: &mut Host, r: Request) -> Response {
            Response::text(r.path)
        }
    }

    #[test]
    fn answers_requests_and_ignores_garbage() {
        let out = Arc::new(Mutex::new(Vec::new()));
        let input = b"basura\n{\"type\":\"request\",\"id\":7,\"path\":\"/x\"}\n{\"type\":\"shutdown\"}\n";
        serve(Echo, &input[..], Box::new(Buffer(out.clone())));
        let reply: Value = serde_json::from_slice(&out.lock().unwrap()).unwrap();
        assert_eq!(reply["id"], 7);
        assert_eq!(reply["body"], "/x");
    }
}
