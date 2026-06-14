use std::env;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};

fn has_project_files(path: &Path) -> bool {
    path.join("pyproject.toml").is_file() && path.join("alembic.ini").is_file()
}

fn find_project_root(start: impl AsRef<Path>) -> Option<PathBuf> {
    start.as_ref().ancestors().find(|path| has_project_files(path)).map(Path::to_path_buf)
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

    match child.wait() {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(status) => ExitCode::from(status.code().unwrap_or(1) as u8),
        Err(err) => {
            eprintln!("failed waiting for Hermione backend: {err}");
            ExitCode::FAILURE
        }
    }
}
