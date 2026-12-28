<?php
$port = filter_var($argv[1] ?? null, FILTER_VALIDATE_INT);
if ($argc !== 2 || !$port || $port < 1 || $port > 65535) exit(1);
$peer = stream_socket_client("tcp://127.0.0.1:$port", $errno, $error, 5);
if (!$peer) exit(1);
stream_set_timeout($peer, 5);
stream_set_chunk_size($peer, 65536);
$total = $sum = 0;
while (!feof($peer)) {
    $data = fread($peer, 65536);
    if ($data === false || ($data === '' && !feof($peer))) exit(1);
    $total += strlen($data);
    foreach (count_chars($data, 1) as $byte => $count) $sum += $byte * $count;
}
fclose($peer);
echo "bytes $total\nsum $sum\n";
