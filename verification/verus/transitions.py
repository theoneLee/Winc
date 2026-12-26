"""Project the stack effects of undo/redo and the save-version commit point."""
import subprocess

from runner import HERE, ROOT, replace_once


def between(text, start, end):
    if text.count(start) != 1:
        raise ValueError(f"Review source anchor {start!r}")
    pos = text.index(start) + len(start)
    return text[pos:text.index(end, pos)]


def step(text, operation):
    body = between(text, f"pub fn {operation}(&mut self, text: &mut impl EditBuffer) -> Option<Restored> {{", "\n    }")
    # The text operations and Restored value do not write History. Check the exact
    # omitted statements, so adding another effect cannot silently drop it.
    if operation == "undo":
        body = replace_once(body, """let floor = self.provisional.as_ref().map_or(0, |p| p.version);
        let transaction = self.undo.pop_if(|t| t.version > floor)?;
        revert(&transaction, text);
        let result = Restored {
            first: transaction.first_offset(),
            selection: transaction.before,
            extra: transaction.extra_before.clone(),
            replaced: transaction.replaced_version(),
        };""", """let floor = match &self.provisional { Some(p) => p.version, None => 0 };
        if self.undo.len() == 0 || self.undo.last().unwrap().version <= floor {
            return false;
        }
        let transaction = self.undo.pop().unwrap();""")
    else:
        body = replace_once(body, """let transaction = self.redo.pop()?;
        transaction.apply(text);
        let result = Restored {
            selection: transaction.after,
            extra: transaction.extra_after.clone(),
            first: transaction.first_offset(),
            replaced: transaction.replaced_version(),
        };""", """let transaction = match self.redo.pop() {
            Some(t) => t,
            None => return false,
        };""")
    return replace_once(body, "Some(result)", "true")


def draft_candidate(directory):
    file = "crates/winc-core/src/editing/edit/history.rs"
    dest = directory / file
    dest.parent.mkdir(parents=True)
    dest.write_bytes((ROOT / file).read_bytes())
    subprocess.run(["git", "apply", HERE / "candidates/draft-version.patch"], cwd=directory, check=True)
    body = between(dest.read_text(), "pub fn clear(&mut self) {", "\n    }")
    return replace_once((HERE / "save_witness.rs.in").read_text(), "@FRESH@", body)


def instrument(src, findings):
    path = src / "editing/edit/history.rs"
    text = path.read_text()
    save = (ROOT / "crates/winc-editor/src/document/disk/save_job.rs").read_text()
    decision = "if self.revision == saved.revision {" + between(
        save, "if self.revision == saved.revision {", "\n        self.source =")
    decision = replace_once(decision, """if let Some(fresh) = written.fresh {
                self.text = Content::Large(Box::new(fresh));
            }""", "")
    decision = decision.replace("self.history.", "self.").replace("self.revision", "revision")
    decision = decision.replace("saved.revision", "sent").replace("saved.version", "version")
    record = between(text, "fn record(&mut self, mut transaction: Transaction, amend: bool) {",
                     "\n        let grouping =")
    spec = (HERE / "transitions.rs.in").read_text()
    for name, body in [("UNDO", step(text, "undo")), ("REDO", step(text, "redo")), ("CANCEL", cancellation(text)),
                       ("RECORD", record), ("SAVE", decision),
                       ("WITNESS", draft_candidate(src.parent / "fresh") if findings else "")]:
        spec = replace_once(spec, "@" + name + "@", body)
    path.write_text(text + spec)


def check_batch(src):
    """Fail on drift in the Rust field mapping and application order modeled by batch.rs."""
    edit = (src / "editing/edit.rs").read_text()
    undo = (src / "editing/edit/history.rs").read_text()
    for code, fragment in (
        (edit, "text.replace(self.start, self.removed.chars().count(), &self.inserted);"),
        (edit, "text.replace(self.start, self.inserted.chars().count(), &self.removed);"),
        (edit, """(self.changes.iter())
            .map(|c| (c.start, c.removed.chars().count(), c.inserted.as_str()))
            .collect();
        text.replace_each(&changes);"""),
        (undo, """(transaction.changes.iter().rev())
            .map(|c| (c.start, c.inserted.chars().count(), c.removed.as_str()))
            .collect();
        text.replace_each(&changes);"""),
    ):
        if code.count(fragment) != 1:
            raise ValueError(f"Review batch model for {fragment!r}")


def cancellation(text):
    body = between(text, "pub fn end_provisional(&mut self, text: &mut impl EditBuffer) -> Option<usize> {",
                   "\n    }")
    body = replace_once(body, """let saved = self.provisional.take()?;
        let mut first = None::<usize>;
        while let Some(transaction) = self.undo.pop_if(|t| t.version > saved.version) {
            revert(&transaction, text);""", """let saved = self.provisional.take().unwrap();
        let ghost initial = self.undo@;
        while self.undo.len() != 0 && self.undo.last().unwrap().version > saved.version
            invariant
                !self.preview(), self.base_version == old(self).base_version,
                self.saved() == old(self).saved(), self.next_version == old(self).next_version,
                self.groups == old(self).groups,
                self.undo_bytes == cost(self.undo@),
                boundary <= self.undo@.len() <= initial.len(),
                self.undo@ == initial.subrange(0, self.undo@.len() as int),
                forall |i:int| 0 <= i < initial.len() ==>
                    (#[trigger] initial[i].version > saved.version) == (i >= boundary),
            decreases self.undo.len(),
        {
            let ghost before = self.undo@;
            let transaction = self.undo.pop().unwrap();
            assert(before.last().version > saved.version);
            assert(initial[before.len() - 1].version > saved.version);
            assert(self.undo@ =~= initial.subrange(0, self.undo@.len() as int));""")
    body = replace_once(body, """let at = transaction.first_offset();
            first = Some(first.map_or(at, |first| first.min(at)));""", "")
    body = replace_once(body, "        self.redo = saved.redo;", """        if self.undo.len() > 0 {
            assert(initial[self.undo@.len() - 1].version <= saved.version);
        }
        assert(self.undo@.len() == boundary);
        self.redo = saved.redo;""")
    return replace_once(body, "\n        first", "")
