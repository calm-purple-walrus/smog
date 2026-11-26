fn main() {
    println!("cargo::rustc-env=OUTSIDE={}", outside::outside_function());
    println!("cargo::rustc-check-cfg=cfg(built)");
    println!("cargo::rustc-cfg=built");
    println!("cargo::rerun-if-changed=build.rs");
}
