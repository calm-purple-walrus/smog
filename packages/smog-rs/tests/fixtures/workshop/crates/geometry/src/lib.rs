//! Shapes, and one module for each kind of fact that the tests read.

pub mod bodies;
pub mod conditions;
pub mod functions;
pub mod macros;
pub mod measures;
#[path = "elsewhere/moved.rs"]
pub mod relocated;
pub mod spacing;
pub mod switches;
pub mod types;

pub mod util {
    pub mod deep;

    pub fn inline_helper() -> u8 {
        1
    }
}

#[cfg(test)]
mod tests;

#[cfg(feature = "extra")]
pub mod extra;

/// What a derive of the workspace implements.
pub trait Named {
    fn name(&self) -> &'static str;
}
