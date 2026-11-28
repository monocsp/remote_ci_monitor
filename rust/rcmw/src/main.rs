fn main() {
    std::process::exit(rcmw::run(std::env::args_os().skip(1).collect()));
}
