//! Functions to count the complexity and the lines of.

use crate::types::Problem;

pub fn plain() -> u8 {
    1
}

pub fn branches(input: u8) -> u8 {
    if input > 1 {
        2
    } else if input > 0 {
        1
    } else {
        0
    }
}

pub fn loops(input: u8) -> u8 {
    let mut total = 0;
    for step in 0..input {
        total += step;
    }
    while total > 10 {
        total -= 1;
    }
    loop {
        break;
    }
    total
}

pub fn matching(input: Option<u8>) -> u8 {
    match input {
        Some(value) if value > 1 => value,
        Some(_) => 1,
        None => 0,
    }
}

pub fn one_arm(input: u8) -> u8 {
    match input {
        value => value,
    }
}

pub fn conditions(input: Option<u8>) -> u8 {
    let Some(value) = input else {
        return 0;
    };
    if let Some(other) = input
        && other > 1
    {
        return other;
    }
    while let Some(_) = None::<u8> {}
    value
}

pub fn fallible(input: Option<u8>) -> Result<u8, Problem> {
    let value = input.ok_or(Problem)?;
    if value > 1 {
        return Err(Problem);
    }
    Ok(value)
}

pub fn optional(input: Option<u8>) -> Option<u8> {
    let value = input?;
    let other = input?;
    let third = input?;
    Some(value + other + third)
}

pub fn with_a_closure(input: Vec<u8>) -> usize {
    fn inner(value: u8) -> bool {
        if value > 1 { true } else { false }
    }

    input.iter().filter(|value| if **value > 1 { inner(**value) } else { false }).count()
}

pub fn with_macros(input: Option<u8>) -> bool {
    assert!(input.is_some());
    let listed = vec![if input.is_some() { 1 } else { 2 }];
    matches!(input, Some(1)) && !listed.is_empty()
}

pub async fn waits(input: u8) -> u8 {
    let first = ready(input).await;
    if first > 1 {
        return ready(first).await;
    }
    first
}

async fn ready(input: u8) -> u8 {
    input
}

pub fn spawns(input: u8) -> impl Future<Output = u8> {
    async move {
        if input > 1 { 2 } else { 1 }
    }
}

pub fn counted_lines(input: u8) -> u8 {
    // A comment.
    let first = input;

    /* A block
    comment. */
    let text = "a text

    over lines";
    let second = first; // A comment at the end.
    #[cfg(test)]
    let second = second + 1;
    drop(text);
    second
}

pub fn with_test_code(input: u8) -> u8 {
    #[cfg(test)]
    let input = if input > 1 { 0 } else { input };
    #[cfg(not(test))]
    let input = if input > 2 {
        if input > 3 { 1 } else { 2 }
    } else {
        input
    };
    input
}

pub fn on_one_line() -> u8 { 1 }

pub fn empty() {}

#[macros::kept]
pub fn under_an_attribute_macro(input: u8) -> u8 {
    if input > 1 {
        return 2;
    }
    input
}

#[macros::wrapped]
pub fn rewritten_by_an_attribute_macro(input: u8) -> u8 {
    if input > 1 {
        return 2;
    }
    input
}

#[cfg(test)]
mod tests {
    #[test]
    fn a_test_is_counted_too() {
        if super::plain() > 1 {
            panic!();
        }
    }

    #[macros::cases]
    fn with_cases(input: u8) {
        if input > 1 {
            panic!();
        }
    }
}
