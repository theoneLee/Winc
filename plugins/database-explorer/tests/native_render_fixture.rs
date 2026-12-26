// Local validation fixture for the pinned Winc dev checkout.
// Append this test to crates/winc-app/src/app/snapshot/settings/plugins/code_nodes.rs.
// The fixture renders actual plugin messages captured by protocol_probe.py from
// the real helper and PostgreSQL. It is not a desktop GUI end-to-end test.
#[test]
#[ignore = "requires the Database Explorer fixture capture paths"]
fn render_database_explorer_capture() {
    let capture_dir = std::path::PathBuf::from(
        std::env::var_os("WINC_DB_CAPTURE_DIR").expect("capture directory"),
    );
    let plugin_manifest = std::env::var_os("WINC_DB_PLUGIN_MANIFEST")
        .expect("plugin manifest");
    let dir = sample_folder("database-explorer-render");
    let source = std::fs::read_to_string(plugin_manifest).unwrap();
    manifest(&dir.join("plugins"), "theonelee.database", &source);
    let mut app = plugin_app(&dir, &dir.join("plugins"));
    let (doc, _) = app
        .open_plugin_page("theonelee.database", "database", "Database Explorer")
        .expect("plugin tab");
    app.code_fake_start("theonelee.database", "winc-db");
    for name in ["initial", "connected", "table", "filter", "query"] {
        let raw = std::fs::read_to_string(capture_dir.join(format!("{name}.json"))).unwrap();
        let mut body = Json::parse(&raw).expect("real plugin render JSON");
        if let Json::Object(root) = &mut body {
            if let Some(Json::Object(params)) = root.get_mut("params") {
                params.insert("tab".into(), Json::Number(doc.0 as f64));
            }
        }
        // Winc deliberately keeps locally typed field content when rendering.
        // Recreate the user inputs that the protocol probe sent before these
        // captures, rather than showing a stale field beside a new result.
        if name == "filter" || name == "query" {
            let (id, value) = if name == "filter" {
                ("filter", "%_")
            } else {
                ("sql", "SELECT count(*) AS total FROM lab.items")
            };
            let field = app.plugin_page_mut(doc).unwrap().inputs.iter_mut()
                .find(|f| f.id == id).unwrap();
            field.field.set_text(value);
        }
        app.code_message("theonelee.database", &body.compact());
        let page = app.plugin_page(doc).expect("plugin page");
        let PageState::Ready(content) = &page.state else {
            panic!("{name}: native renderer rejected the page");
        };
        assert!(content.roots.len() >= 4, "{name}: empty native UI");
        if ["table", "filter", "query"].contains(&name) {
            assert!(page.inputs.iter().any(|f| f.id == "sql"));
            assert!(page.inputs.iter().any(|f| f.id == "filter"));
        }
        shoot_if_asked(&mut app, &format!("database-explorer-{name}"));
    }
    delete_for_test(&dir).unwrap();
}
