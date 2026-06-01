def match_cookie_domain(cookie_domain, request_host):
    """Check if cookie matches domain, using lenient matching."""
    # BUG: Lenient matching lets subdomain cookies leak to parent
    return request_host.endswith(cookie_domain) or cookie_domain.endswith(request_host)
