use std::env;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::sync::atomic::{AtomicI32, Ordering};
use std::time::Duration;

static CHILD_PID: AtomicI32 = AtomicI32::new(0);

/// Forward a signal to the child process. Installed for SIGTERM and SIGINT so
/// that when the sidecar is killed, the Python backend (and the uvicorn and
/// worker processes it manages) receive the signal and shut down cleanly.
extern "C" fn forward_signal(signum: libc::c_int) {
    let pid = CHILD_PID.load(Ordering::SeqCst);
    if pid > 0 {
        unsafe { libc::kill(pid, signum) };
    }
}

fn install_signal_forwarding() {
    unsafe {
        libc::signal(libc::SIGTERM, forward_signal as *const () as libc::sighandler_t);
        libc::signal(libc::SIGINT, forward_signal as *const () as libc::sighandler_t);
    }
}

/// Watch for the parent process (Tauri) to exit by polling getppid(). When the
/// parent dies, getppid() returns 1 (launchd). Send SIGTERM to the child so the
/// Python backend shuts down cleanly regardless of how Tauri exits.
///
/// This is more reliable than hooking into Tauri's exit events, which don't
/// fire consistently on macOS Cmd+Q.
fn watch_parent(initial_ppid: libc::pid_t) {
    std::thread::spawn(move || loop {
        std::thread::sleep(Duration::from_millis(500));
        if unsafe { libc::getppid() } != initial_ppid {
            let pid = CHILD_PID.load(Ordering::SeqCst);
            if pid > 0 {
                unsafe { libc::kill(pid, libc::SIGTERM) };
            }
            return;
        }
    });
}

fn has_project_files(path: &Path) -> bool {
    path.join("pyproject.toml").is_file() && path.join("alembic.ini").is_file()
}

fn find_project_root(start: impl AsRef<Path>) -> Option<PathBuf> {
    start
        .as_ref()
        .ancestors()
        .find(|path| has_project_files(path))
        .map(Path::to_path_buf)
}

fn project_root() -> PathBuf {
    if let Ok(root) = env::var("HERMIONE_PROJECT_ROOT") {
        return PathBuf::from(root);
    }

    if let Ok(cwd) = env::current_dir() {
        if let Some(root) = find_project_root(cwd) {
            return root;
        }
    }

    let exe = env::current_exe().unwrap_or_else(|_| PathBuf::from("."));
    find_project_root(exe).unwrap_or_else(|| PathBuf::from("."))
}

fn main() -> ExitCode {
    install_signal_forwarding();
    watch_parent(unsafe { libc::getppid() });

    let root = project_root();
    let mut child = match Command::new("uv")
        .args(["run", "hermione", "desktop-backend"])
        .current_dir(root)
        .stdin(Stdio::null())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .spawn()
    {
        Ok(child) => child,
        Err(err) => {
            eprintln!("failed to start Hermione backend through uv: {err}");
            return ExitCode::FAILURE;
        }
    };

    CHILD_PID.store(child.id() as i32, Ordering::SeqCst);

    loop {
        match child.wait() {
            Ok(status) if status.success() => return ExitCode::SUCCESS,
            Ok(status) => return ExitCode::from(status.code().unwrap_or(1) as u8),
            // EINTR: a signal interrupted the wait; loop and wait again so the
            // forwarded signal can reach the child and we can collect its exit status.
            Err(err) if err.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(err) => {
                eprintln!("failed waiting for Hermione backend: {err}");
                return ExitCode::FAILURE;
            }
        }
    }
}
