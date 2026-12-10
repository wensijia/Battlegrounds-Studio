/// Entry point for the Tauri 2 desktop shell.
///
/// The UI is a normal Vue SPA. It talks to the local FastAPI service at
/// http://127.0.0.1:8787; the shell adds a native window and packaging only.
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running Battlegrounds Studio");
}
