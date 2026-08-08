class ObservabilityError(Exception):
    """Raised for HTTP failures or unexpected response shapes from
    Prometheus/Loki."""
