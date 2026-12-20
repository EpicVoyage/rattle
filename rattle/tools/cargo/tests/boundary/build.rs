fn main() {
    rattle_build::Config::new()
        .crate_("kit", "rattle/kit/src/lib.rt")
        .deps(&["std"])
        .unproved()
        .compile();
}
