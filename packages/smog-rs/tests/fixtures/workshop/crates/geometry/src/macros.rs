//! What macros write and are given.

use crate::bodies::Model;
use crate::Named;

macro_rules! make_function {
    ($name:ident) => {
        pub fn $name() -> u8 {
            1
        }
    };
}

make_function!(named_at_the_call);

macro_rules! make_fixed {
    () => {
        pub fn named_by_the_macro() -> u8 {
            2
        }

        pub struct WrittenByTheMacro;
    };
}

make_fixed!();

#[macros::kept]
pub fn under_an_attribute_macro(model: &Model) -> u8 {
    let attrs = model.to_attrs();

    attrs.name
}

#[macros::kept]
pub struct UnderAnAttributeMacro {
    /// Kept.
    pub field: u8,
}

#[macros::kept]
impl UnderAnAttributeMacro {
    pub fn method(&self) -> u8 {
        self.field
    }
}

#[macros::renamed]
pub fn given_another_name() -> u8 {
    3
}

#[derive(Clone, Debug, PartialEq, macros::Named)]
pub struct WithDerives {
    pub value: u8,
}

pub fn uses_the_derive(with: &WithDerives) -> &'static str {
    with.name()
}
