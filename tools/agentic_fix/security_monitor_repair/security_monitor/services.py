"""Check whether CWP-critical services are present in a running-process
snapshot (e.g. the output of `systemctl is-active` for each daemon).
"""

REQUIRED = ["cwpsrv", "exim", "httpd", "mysqld", "named"]


def missing_services(running):
    running_set = set(running)
    missing = [svc for svc in REQUIRED if svc not in running_set]
    return sorted(missing)
