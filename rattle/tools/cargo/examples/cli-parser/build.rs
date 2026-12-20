fn main() {
    rattle_build::Config::new()
        .crate_("parser", "rattle/parser/src/lib.rt")
        .prove(true)
        .compile();
}
