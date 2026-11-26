//! Procedural macros without dependencies.

use proc_macro::{TokenStream, TokenTree};

/// Gives the item back as it is.
#[proc_macro_attribute]
pub fn kept(_: TokenStream, item: TokenStream) -> TokenStream {
    item
}

/// Gives the function back under the name `renamed`.
#[proc_macro_attribute]
pub fn renamed(_: TokenStream, item: TokenStream) -> TokenStream {
    let mut after_fn = false;
    item.into_iter()
        .map(|token| {
            let renamed = match &token {
                TokenTree::Ident(name) if after_fn => Some(proc_macro::Ident::new("renamed", name.span())),
                _ => None,
            };
            after_fn = matches!(&token, TokenTree::Ident(name) if name.to_string() == "fn");
            renamed.map_or(token, TokenTree::Ident)
        })
        .collect()
}

/// Gives the function back with its body inside a closure that it calls, as macros do that make a function
/// asynchronous.
#[proc_macro_attribute]
pub fn wrapped(_: TokenStream, item: TokenStream) -> TokenStream {
    let mut tokens: Vec<TokenTree> = item.into_iter().collect();
    let Some(TokenTree::Group(body)) = tokens.pop() else {
        panic!("a function ends with its body");
    };
    let closure: TokenStream = "(move ||)".parse().unwrap();
    let Some(TokenTree::Group(empty)) = closure.into_iter().next() else {
        panic!("the closure is in parentheses");
    };
    let mut called: Vec<TokenTree> = empty.stream().into_iter().collect();
    called.push(TokenTree::Group(body));
    let wrapper = TokenTree::Group(proc_macro::Group::new(proc_macro::Delimiter::Parenthesis, called.into_iter().collect()));
    let call = TokenTree::Group(proc_macro::Group::new(proc_macro::Delimiter::Parenthesis, TokenStream::new()));
    let made = TokenTree::Group(proc_macro::Group::new(proc_macro::Delimiter::Brace, [wrapper, call].into_iter().collect()));
    tokens.push(made);
    tokens.into_iter().collect()
}

/// Gives the function back, and beside it a module of its name with a test that calls the function, as macros do
/// that make a test for each case of a function. The test is made of the function's own code, so that it is found
/// where the function is written.
#[proc_macro_attribute]
pub fn cases(_: TokenStream, item: TokenStream) -> TokenStream {
    let tokens: Vec<TokenTree> = item.clone().into_iter().collect();
    let name = tokens
        .windows(2)
        .find_map(|pair| match pair {
            [TokenTree::Ident(keyword), TokenTree::Ident(name)] if keyword.to_string() == "fn" => {
                Some(name.to_string())
            }
            _ => None,
        })
        .expect("a function has a name");
    let Some(TokenTree::Group(written)) = tokens.last() else {
        panic!("a function ends with its body");
    };
    let call: TokenStream = format!("{name}(1)").parse().unwrap();
    let mut body = proc_macro::Group::new(proc_macro::Delimiter::Brace, call);
    body.set_span(written.span());
    let case = |number: u8| {
        format!("#[test] fn case_{number}()")
            .parse::<TokenStream>()
            .unwrap()
            .into_iter()
            .chain([TokenTree::Group(body.clone())])
    };
    let inside: TokenStream = "use super::*;"
        .parse::<TokenStream>()
        .unwrap()
        .into_iter()
        .chain(case(1))
        .chain(case(2))
        .collect();
    let module = TokenTree::Group(proc_macro::Group::new(proc_macro::Delimiter::Brace, inside));
    let declared: TokenStream = format!("mod {name}").parse().unwrap();
    item.into_iter().chain(declared).chain([module]).collect()
}

/// Implements `crate::Named` for a struct.
#[proc_macro_derive(Named)]
pub fn named(input: TokenStream) -> TokenStream {
    let mut tokens = input.into_iter().skip_while(|token| token.to_string() != "struct");
    let name = tokens.nth(1).map(|token| token.to_string()).unwrap_or_default();
    format!("impl crate::Named for {name} {{ fn name(&self) -> &'static str {{ \"{name}\" }} }}").parse().unwrap()
}
