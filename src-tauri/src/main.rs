fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .build(tauri::generate_context!())
        .expect("error while building Lucid desktop shell")
        .run(|_, _| {});
}
