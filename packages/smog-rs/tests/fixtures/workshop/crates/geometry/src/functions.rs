//! Functions, traits and implementations.

use std::fmt;
use std::ops::Deref;

use crate::types::{Outcome, Pair, Point, Problem, Shape};

pub fn nothing() {}

pub fn number() -> u32 {
    1
}

pub fn fallible(input: u32) -> Result<Point, Problem> {
    Err(Problem).or(Ok(Point::origin(input as i32)))
}

pub fn through_an_alias() -> Outcome<Vec<Shape>> {
    Ok(Vec::new())
}

pub async fn later() -> Result<u8, fmt::Error> {
    Ok(1)
}

pub fn hands_out(point: &mut Point) -> Option<&mut i32> {
    Some(&mut point.x)
}

pub trait Area {
    fn area(&self) -> u32;

    fn doubled(&self) -> u32 {
        self.area() * 2
    }
}

impl Point {
    pub fn x(&self) -> i32 {
        self.x
    }

    pub fn set_x(&mut self, x: i32) {
        self.x = x;
    }
}

impl Area for Shape {
    fn area(&self) -> u32 {
        match self {
            Shape::Empty => 0,
            Shape::Circle(radius) => radius * radius * 3,
            Shape::Rectangle { width, height } => width * height,
        }
    }
}

impl From<Pair> for Point {
    fn from(pair: Pair) -> Self {
        Point::origin(i32::from(pair.0) + i32::from(pair.second()))
    }
}

impl<'a> TryFrom<&'a Shape> for Pair {
    type Error = Problem;

    fn try_from(shape: &'a Shape) -> Result<Self, Self::Error> {
        match shape {
            Shape::Circle(radius) => Ok(Pair::new(0, *radius as u16)),
            _ => Err(Problem),
        }
    }
}

impl Deref for Pair {
    type Target = u8;

    fn deref(&self) -> &u8 {
        &self.0
    }
}

impl<T: fmt::Debug> Area for Vec<T> {
    fn area(&self) -> u32 {
        self.len() as u32
    }
}

#[derive(Clone, macros::Named)]
pub struct Derived {
    pub size: u8,
}

pub fn outer() -> u8 {
    struct Local {
        value: u8,
    }

    impl Local {
        fn get(&self) -> u8 {
            self.value
        }
    }

    fn helper() -> Local {
        Local { value: 1 }
    }

    {
        fn helper() -> u8 {
            2
        }

        helper();
    }

    helper().get()
}

pub fn r#match() -> u8 {
    5
}

pub fn generic<T: Clone>(value: &T) -> T {
    value.clone()
}

/* ä→ */ pub fn after_wide_characters() -> u8 {
    6
}
