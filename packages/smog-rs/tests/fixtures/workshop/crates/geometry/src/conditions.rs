//! Code under conditions.

pub fn always() -> u8 {
    1
}

#[cfg(test)]
pub fn only_in_tests() -> u8 {
    2
}

#[cfg(not(test))]
pub fn never_in_tests() -> u8 {
    3
}

#[cfg(debug_assertions)]
pub fn with_debug_assertions() -> u8 {
    4
}

#[cfg(rust_analyzer)]
pub fn for_rust_analyzer() -> u8 {
    5
}

#[cfg(built)]
pub fn with_the_build_script() -> u8 {
    6
}

#[cfg(feature = "standard")]
pub fn with_the_default_feature() -> u8 {
    7
}

#[cfg(feature = "extra")]
pub fn with_the_extra_feature() -> u8 {
    8
}

#[cfg(target_arch = "wasm32")]
pub fn on_wasm() -> u8 {
    9
}

#[cfg(flavor = "sweet")]
pub fn sweet() -> u8 {
    10
}

#[cfg(mutants)]
pub fn under_mutation() -> u8 {
    11
}

pub struct Conditional {
    pub always: u8,
    #[cfg(test)]
    pub only_in_tests: u8,
}

pub fn counted(input: u8) -> u8 {
    // Not a line of code.
    let kept = input;

    #[cfg(test)]
    let kept = kept
        + 1;
    /* Neither
    is this. */
    kept
}

#[test]
fn a_test_outside_a_test_module() {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counts() {
        assert_eq!(counted(1), 2);
    }
}

#[cfg(any(test, feature = "extra"))]
pub mod for_tests_or_extra {
    pub fn helper() -> u8 {
        12
    }
}
