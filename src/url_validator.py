"""URL validation utilities for SSRF protection."""
import socket
import ipaddress
from urllib.parse import urlparse
from typing import Tuple


def validate_url_ssrf(url: str) -> Tuple[bool, str]:
    """Validate URL to prevent SSRF attacks.

    Checks that the URL:
    1. Uses http/https scheme
    2. Resolves to a public IP address (not private/loopback/link-local)

    Args:
        url: URL to validate

    Returns:
        Tuple of (is_valid, error_message). error_message is empty string if valid.

    Example:
        valid, error = validate_url_ssrf("http://example.com/webhook")
        if not valid:
            raise ValueError(f"Invalid webhook URL: {error}")
    """
    if not url or not isinstance(url, str):
        return False, "URL must be a non-empty string"

    # Parse URL
    try:
        parsed = urlparse(url)
    except Exception as e:
        return False, f"Failed to parse URL: {str(e)}"

    # Validate scheme
    if not parsed.scheme or parsed.scheme.lower() not in ["http", "https"]:
        return False, f"URL scheme must be http or https, got: {parsed.scheme or 'no scheme'}"

    # Extract hostname
    hostname = parsed.hostname
    if not hostname:
        return False, "URL must contain a hostname"

    # Resolve hostname to IP address
    try:
        # Get all IP addresses for the hostname
        addr_info = socket.getaddrinfo(hostname, None)
    except socket.gaierror as e:
        return False, f"Failed to resolve hostname '{hostname}': {str(e)}"
    except Exception as e:
        return False, f"Error resolving hostname '{hostname}': {str(e)}"

    # Check each resolved IP address
    for family, _, _, _, sockaddr in addr_info:
        ip_str = sockaddr[0]

        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, f"Invalid IP address '{ip_str}' resolved from hostname '{hostname}'"

        # Check for private/reserved IP ranges (order matters - check specific ones first)
        if ip.is_loopback:
            return False, (
                f"URL resolves to loopback address {ip_str} (hostname: {hostname}). "
                "Loopback addresses are not allowed to prevent SSRF attacks."
            )

        if ip.is_link_local:
            return False, (
                f"URL resolves to link-local address {ip_str} (hostname: {hostname}). "
                "Link-local addresses (169.254.0.0/16, fe80::/10) are not allowed to prevent SSRF attacks."
            )

        if ip.is_private:
            return False, (
                f"URL resolves to private IP address {ip_str} (hostname: {hostname}). "
                "Private IP ranges are not allowed to prevent SSRF attacks."
            )

        if ip.is_reserved:
            return False, (
                f"URL resolves to reserved IP address {ip_str} (hostname: {hostname}). "
                "Reserved IP ranges are not allowed to prevent SSRF attacks."
            )

        if ip.is_multicast:
            return False, (
                f"URL resolves to multicast address {ip_str} (hostname: {hostname}). "
                "Multicast addresses are not allowed."
            )

    # All checks passed
    return True, ""
