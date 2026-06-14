use tauri::{Manager, Url};
use tauri_plugin_shell::{process::CommandEvent, ShellExt};

const READY_PREFIX: &str = "HERMIONE_DESKTOP_READY ";

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            let app_handle = app.handle().clone();
            let window = app
                .get_webview_window("main")
                .ok_or("main window was not created")?;

            let (mut rx, child) = app_handle.shell().sidecar("hermione-backend")?.spawn()?;

            tauri::async_runtime::spawn(async move {
                let _child = child;
                while let Some(event) = rx.recv().await {
                    match event {
                        CommandEvent::Stdout(line_bytes) => {
                            let line = String::from_utf8_lossy(&line_bytes);
                            print!("{line}");
                            if let Some(url) = line.trim().strip_prefix(READY_PREFIX) {
                                match Url::parse(url) {
                                    Ok(parsed) => {
                                        if let Err(err) = window.navigate(parsed) {
                                            eprintln!("failed to navigate to backend UI: {err}");
                                        }
                                    }
                                    Err(err) => eprintln!("invalid backend URL from sidecar: {err}"),
                                }
                            }
                        }
                        CommandEvent::Stderr(line_bytes) => {
                            let line = String::from_utf8_lossy(&line_bytes);
                            eprint!("{line}");
                        }
                        _ => {}
                    }
                }
            });

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Hermione desktop shell");
}
