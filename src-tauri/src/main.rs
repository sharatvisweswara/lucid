fn main() {
    tauri::Builder::default()
        .build(tauri::generate_context!())
        .expect("error while building Hermione desktop shell")
        .run(|_, _| {});
}
