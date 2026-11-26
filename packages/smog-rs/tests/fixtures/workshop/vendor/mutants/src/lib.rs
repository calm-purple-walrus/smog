//! Stands in for the crate `mutants` of cargo-mutants.

use proc_macro::TokenStream;

/// Marks a function that mutation testing skips.
#[proc_macro_attribute]
pub fn skip(_: TokenStream, item: TokenStream) -> TokenStream {
    item
}
