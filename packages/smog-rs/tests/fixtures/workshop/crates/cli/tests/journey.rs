#[test]
fn runs() {
    assert!(checks::check(geometry_cli::run() + 1));
}

fn helper() {}

#[test]
fn helps() {
    helper();
}
