mod shared;

fn main() {
    println!("{}", geometry_cli::run() + shared::shared());
}
