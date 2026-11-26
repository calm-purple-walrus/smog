//! Bodies: statements, struct patterns and calls.

use crate::functions::{fallible, number, Area};
use crate::types::{Problem, Shape};

pub struct Attrs {
    pub name: u8,
    pub size: u8,
}

pub struct Model {
    name: u8,
    size: u8,
}

impl Model {
    pub fn to_attrs(&self) -> Attrs {
        Attrs { name: self.name, size: self.size }
    }
}

pub fn patterns(attrs: Attrs, shape: Shape) -> u8 {
    let Attrs { name, size } = attrs;
    let partly = Attrs { name, size };
    let Attrs { name: only, .. } = partly;
    let all = Attrs { name: only, size };
    let Attrs { name: _, size: _, .. } = all;
    if let Shape::Rectangle { width, .. } = shape {
        return width as u8;
    }
    assert!(matches!(Attrs { name, size }, Attrs { size: 1, .. }));
    name
}

impl Attrs {
    pub fn taken_apart(self) -> u8 {
        let Self { name, .. } = self;
        name
    }
}

pub fn calls(model: &Model) -> Result<u8, Problem> {
    let kept = model.to_attrs();
    let Attrs { name, .. } = model.to_attrs();
    let read = model.to_attrs().name;
    let borrowed = &model.to_attrs().size;
    let _ = model.to_attrs();
    let point = fallible(number())?;
    let first = (fallible(1))?.x();
    if let Ok(found) = fallible(2) {
        drop(found);
    }
    match fallible(3) {
        Ok(_) => {}
        Err(_) => {}
    }
    let chained = Shape::Empty.area().max(2);
    let outside = outside::outside_function();
    let closure = |value: u8| value + 1;
    println!("{}", model.to_attrs().name);
    let listed = vec![model.to_attrs()];
    drop((kept, point, first, chained, outside, listed, borrowed));
    Ok(closure(name) + read)
}

pub fn statements(input: u32) -> u32 {
    let first = input + 1;
    let second = first
        + 2;
    if second > 3 {
        return 4;
    }
    let third = second;
    // A comment above a statement.
    let fourth = third;

    for step in 0..fourth {
        drop(step);
    }
    (match fourth {
        0 => 1,
        _ => 2,
    });
    loop {
        break;
    }
    while false {}
    fallible(1).ok();
    fn declared() {}
    declared();
    {
        let inside = 1;
        drop(inside);
    }
    if fourth > 5 { 6 } else { 7 }
}

pub fn ends_with_a_statement() {
    number();
}

pub fn nests(input: u32) -> u32 {
    if input > 1 {
        match input {
            2 => {
                let closure = || {
                    if input > 3 {
                        4
                    } else {
                        5
                    }
                };
                closure()
            }
            _ => 6,
        }
    } else {
        7
    }
}

pub fn flat(input: u32) -> u32 {
    fn deep(input: u32) -> u32 {
        if input > 1 {
            if input > 2 {
                3
            } else {
                4
            }
        } else {
            5
        }
    }
    deep(input)
}

pub fn paragraphs(input: u32) -> u32 {
    let first = input;

    let second = first;
    let third = "a text

    with a blank line";


    drop(third);
    second
}

pub fn one_line() -> u8 { 1 }

pub fn in_the_parameters(Attrs { name, .. }: Attrs, (Attrs { name: other, size: _ }, extra): (Attrs, u8)) -> u8 {
    name + other + extra
}
