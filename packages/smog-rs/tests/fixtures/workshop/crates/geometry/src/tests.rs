use crate::util::inline_helper;

#[test]
fn helper_gives_one() {
    assert_eq!(inline_helper(), 1);
}

#[test]
#[ignore = "slow"]
fn slow() {}

#[test]
#[should_panic(expected = "boom")]
fn fails() {
    panic!("boom");
}

fn support() -> u8 {
    2
}

#[test]
fn uses_support() {
    assert_eq!(support(), 2);
}
