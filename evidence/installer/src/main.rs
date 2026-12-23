fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    std::fs::write(std::env::temp_dir().join("update-marker.txt"), args.join(" ")).unwrap();
}
