from tv_utils.discovery import parse_ssdp_response, unique_hosts


def test_parse_ssdp_response() -> None:
    payload = (
        b"HTTP/1.1 200 OK\r\n"
        b"LOCATION: http://192.168.1.50:3000/\r\n"
        b"SERVER: Linux/3.10 UPnP/1.0 webOS/7.0\r\n"
        b"ST: urn:lge-com:service:webos-second-screen:1\r\n"
        b"USN: uuid:example::urn:lge-com:service:webos-second-screen:1\r\n\r\n"
    )

    result = parse_ssdp_response(payload, ("192.168.1.50", 1900))

    assert result["host"] == "192.168.1.50"
    assert result["location"] == "http://192.168.1.50:3000/"
    assert result["server"] == "Linux/3.10 UPnP/1.0 webOS/7.0"


def test_unique_hosts_deduplicates_responses() -> None:
    records = [{"host": "192.168.1.51"}, {"host": "192.168.1.50"}, {"host": "192.168.1.51"}]
    assert unique_hosts(records) == ["192.168.1.50", "192.168.1.51"]

