//! A crate that the workspace depends on and does not hold.

pub struct Outsider {
    pub value: u8,
}

pub fn outside_function() -> u8 {
    1
}
