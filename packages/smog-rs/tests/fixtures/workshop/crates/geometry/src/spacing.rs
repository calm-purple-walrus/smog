//! Declarations and members, with and without blank lines above them.
use std::fmt;
use std::mem;
mod first;
mod second;

pub fn after_a_blank_line() {}
pub fn directly_below() {}

// A comment above.
pub fn after_a_comment() {}
// A comment directly below something.
pub fn after_a_comment_without_a_blank_line() {} // A comment at the end of a line.
pub fn after_a_trailing_comment() {}

/// Documentation.
#[inline]
pub fn after_documentation() {}
/// Documentation directly below something.
pub fn after_documentation_without_a_blank_line() {}

pub struct Documented {
    /// The first.
    pub first: u8,
    pub second: u8,

    /// The third.
    pub third: u8,
    // A comment.
    pub fourth: u8,

    // A comment after a blank line.
    #[doc = "The fifth."]
    pub fifth: u8,
}

pub enum Choice {
    /// The first.
    First,
    Second,

    Third { inside: u8 },
}

pub struct Positional(
    /// The only one.
    pub u8,
);

impl Documented {
    pub fn one(&self) {}
    pub fn two(&self) {}

    pub const THREE: u8 = 3;
}

pub trait Spaced {
    fn required(&self);
    fn provided(&self) {}

    type Associated;
}

macro_rules! declared {
    () => {};
}
declared!();

impl fmt::Display for Choice {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(if mem::size_of::<Choice>() > 1 { "big" } else { "small" })
    }
}
