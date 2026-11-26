//! Checks that are switched off.
#![allow(clippy::needless_return)]

#[allow(dead_code)]
fn allowed() {}

#[expect(unused_variables, clippy::let_and_return, reason = "for the test")]
pub fn expected() -> u8 {
    let unused = 1;
    let returned = 2;
    returned
}

#[cfg_attr(built, allow(dead_code))]
fn allowed_by_the_build_script() {}

#[cfg_attr(not(built), allow(dead_code))]
#[deny(unused_variables)]
#[warn(unused_mut)]
pub fn not_allowed() {}

pub struct Switched {
    #[allow(dead_code)]
    field: u8,
}

pub fn inside() {
    #[allow(unused_variables)]
    let unused = 1;
}

#[mutants::skip]
pub fn skipped() -> u8 {
    1
}

#[cfg_attr(test, mutants::skip)]
pub fn skipped_for_tests() -> u8 {
    2
}

#[inline]
#[must_use = "it is a number"]
pub fn marked() -> u8 {
    3
}

// ast-grep-ignore: no-unwrap
pub fn with_a_tool_marker() -> u8 {
    /* A block comment. */
    4
}

macro_rules! quiet {
    ($item:item) => {
        #[allow(dead_code)]
        $item
    };
}

quiet! {
    // A comment that a macro call is given.
    #[allow(unused)]
    fn given_to_a_macro() {}
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore]
    fn ignored() {}

    #[test]
    #[should_panic]
    fn panics() {
        panic!();
    }

    #[test]
    #[cfg_attr(built, ignore = "built")]
    fn ignored_by_the_build_script() {}

    #[test]
    fn plain() {}
}
