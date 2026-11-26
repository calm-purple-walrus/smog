//! Type definitions.

use std::collections::HashMap;
use std::fmt::Debug;

pub struct Point {
    pub x: i32,
    pub(crate) y: i32,
    pub(super) z: i32,
    hidden: bool,
}

pub struct Pair(pub u8, u16);

impl Pair {
    pub fn new(first: u8, second: u16) -> Self {
        Self(first, second)
    }

    pub fn second(&self) -> u16 {
        self.1
    }
}

impl Point {
    pub fn is_hidden(&self) -> bool {
        self.hidden
    }

    pub fn origin(x: i32) -> Self {
        Self { x, y: 0, z: 0, hidden: false }
    }
}

pub struct Marker;

pub enum Shape {
    Empty,
    Circle(u32),
    Rectangle { width: u32, height: u32 },
}

pub union Bits {
    pub whole: u32,
    pub parts: [u8; 4],
}

pub struct Holder<'a, T: Clone + Debug, U, const N: usize>
where
    U: Default,
{
    pub first: T,
    pub second: U,
    pub borrowed: &'a str,
    pub many: [u8; N],
}

pub struct Uses<'a> {
    pub point: Point,
    pub points: Vec<Point>,
    pub by_name: HashMap<String, Option<Shape>>,
    pub shared: &'a Point,
    pub changed: &'a mut Point,
    pub raw: *const u8,
    pub slice: &'a [Pair],
    pub array: [u8; 4],
    pub tuple: (Point, u8),
    pub nothing: (),
    pub function: fn(u8) -> Point,
    pub object: Box<dyn Debug>,
    pub outside: outside::Outsider,
}

pub type Outcome<T> = Result<T, Problem>;

#[derive(Debug)]
pub struct Problem;

pub mod inner {
    pub struct Point {
        pub x: i32,
        pub(self) y: i32,
        pub(in crate::types) z: i32,
    }
}
