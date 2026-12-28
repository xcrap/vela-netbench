use std::io::{self, Read};
use std::net::{Ipv4Addr, TcpStream};
use std::time::Duration;

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let port = args.next().and_then(|s| s.parse::<u16>().ok()).unwrap_or(0);
    if port == 0 || args.next().is_some() {
        return Err(io::Error::from(io::ErrorKind::InvalidInput));
    }
    let mut peer = TcpStream::connect((Ipv4Addr::LOCALHOST, port))?;
    peer.set_read_timeout(Some(Duration::from_secs(5)))?;
    let mut buffer = [0; 65536];
    let (mut total, mut sum) = (0u64, 0u64);
    loop {
        let n = peer.read(&mut buffer)?;
        if n == 0 { break }
        total += n as u64;
        sum = sum.wrapping_add(buffer[..n].iter().map(|&b| u64::from(b)).sum::<u64>());
    }
    println!("bytes {total}\nsum {sum}");
    Ok(())
}
