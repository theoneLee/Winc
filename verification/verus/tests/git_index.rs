// Appended to app/git/commit/staging.rs in a throwaway copy by regressions.py.
#[cfg(test)]
mod verus_index {
    use super::*;
    use std::fs;

    fn exercise(name: &str, index: &str, on: bool, kind: DiffKind, expected: &str) {
        let root = PathBuf::from(std::env::var_os("WINC_PROBE_DIR").unwrap()).join(name);
        fs::create_dir(&root).unwrap();
        let root = root.canonicalize().unwrap();
        let path = root.join("example");
        let git = Git::find(&winc_editor::shell::Shell::with_vars(
            std::env::vars_os().collect(),
        ))
        .unwrap();
        let run = |args: &[&str]| git.operate(&root, args).unwrap();
        run(&["init", "-q"]);
        run(&["config", "core.autocrlf", "false"]);
        let head = "a\nb\nc\nd\n";
        fs::write(&path, head).unwrap();
        run(&["add", "example"]);
        run(&[
            "-c",
            "user.name=tester",
            "-c",
            "user.email=t@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "-m",
            "initial",
        ]);
        fs::write(&path, index).unwrap();
        run(&["add", "example"]);
        let work = if index.contains('\r') {
            index
        } else {
            "a\nB\nc\nd\n"
        };
        fs::write(&path, work).unwrap();
        let read = || {
            let bytes = git
                .index_content(&root, &path, &Cancel::default())
                .unwrap()
                .unwrap();
            String::from_utf8(bytes).unwrap()
        };
        assert_eq!(read(), index);
        let hunk = &line_hunks(head, work)[0];
        assert_eq!(hunk.old, 1..2);
        assert_eq!(hunk.new, 1..2);
        write_part(&git, &root, (&path, None), (hunk, None), (on, kind), false).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), work);
        assert_eq!(read(), expected, "index mismatch: {name}");
    }

    #[test]
    fn stage_neighbor() {
        exercise(
            "stage_neighbor",
            "A\nb\nc\nd\n",
            true,
            DiffKind::Whole,
            "A\nB\nc\nd\n",
        );
    }

    #[test]
    fn unstage_neighbor() {
        exercise(
            "unstage_neighbor",
            "A\nB\nc\nd\n",
            false,
            DiffKind::Whole,
            "A\nb\nc\nd\n",
        );
    }

    #[test]
    fn whole_eol() {
        exercise(
            "whole_eol",
            "a\r\nB\r\nc\r\nD\r\n",
            false,
            DiffKind::Whole,
            "a\r\nb\nc\r\nD\r\n",
        );
    }

    #[test]
    fn split_eol() {
        exercise(
            "split_eol",
            "a\r\nB\r\nc\r\nD\r\n",
            false,
            DiffKind::Staged,
            "a\r\nb\nc\r\nD\r\n",
        );
    }
}
