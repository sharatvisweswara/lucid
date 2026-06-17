from importlib.metadata import PackageNotFoundError, version

import truststore as _truststore

_truststore.inject_into_ssl()

try:
    __version__ = version("hermione")
except PackageNotFoundError:  # pragma: no cover - editable local fallback
    __version__ = "0.1.0"
