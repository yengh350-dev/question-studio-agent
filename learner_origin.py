"""Normalize the browser origin shared by invitation links and the learner listener."""

import re
from urllib.parse import urlsplit


def canonical_origin(value):
    if not isinstance(value, str) or not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?", value):
        raise ValueError("考生入口应使用完整的 HTTP 或 HTTPS 来源地址，仅包含域名和端口。")
    origin = urlsplit(value)
    host, port = origin.hostname, origin.port
    hostname = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(host) > 253 or not all(re.fullmatch(hostname, label) for label in host.split(".")) or port == 0:
        raise ValueError("考生入口的域名或端口无效。")
    if origin.scheme == "http" and host not in ("127.0.0.1", "localhost"):
        raise ValueError("通过共享网络使用考生入口时，请设置 HTTPS 来源地址。")
    default_port = 443 if origin.scheme == "https" else 80
    authority = host if port in (None, default_port) else f"{host}:{port}"
    return f"{origin.scheme}://{authority}"
