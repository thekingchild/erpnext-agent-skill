import os
from erpnext_client import _get_credential_env, CredentialError


def test_missing_env_raises():
    # Ensure missing env vars raise CredentialError
    orig = {k: os.environ.get(k) for k in ["ERPNEXT_SITE_URL","ERPNEXT_API_KEY","ERPNEXT_API_SECRET"]}
    for k in orig:
        if k in os.environ:
            del os.environ[k]
    try:
        try:
            _get_credential_env()
            assert False, "Expected CredentialError"
        except CredentialError:
            pass
    finally:
        # restore
        for k,v in orig.items():
            if v is not None:
                os.environ[k] = v
