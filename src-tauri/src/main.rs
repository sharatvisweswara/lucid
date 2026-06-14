use std::sync::Mutex;
use tauri::{Manager, RunEvent, Url};
use tauri_plugin_shell::{
    process::{CommandChild, CommandEvent},
    ShellExt,
};

const READY_PREFIX: &str = "HERMIONE_DESKTOP_READY ";

struct SidecarChild(Mutex<Option<CommandChild>>);

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarChild(Mutex::new(None)))
        .setup(|app| {
            let app_handle = app.handle().clone();
            let window = app
                .get_webview_window("main")
                .ok_or("main window was not created")?;

            let (mut rx, child) = app_handle.shell().sidecar("hermione-backend")?.spawn()?;

            *app.state::<SidecarChild>().0.lock().unwrap() = Some(child);

            tauri::async_runtime::spawn(async move {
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
        .build(tauri::generate_context!())
        .expect("error while building Hermione desktop shell")
        .run(|app_handle, event| {
            if let RunEvent::ExitRequested { .. } = event {
                if let Some(child) = app_handle
                    .state::<SidecarChild>()
                    .0
                    .lock()
                    .unwrap()
                    .take()
                {
                    let _ = child.kill();
                }
            }
        });
}
