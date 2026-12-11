import ssl

import pytest

from device_bridge import core, i18n


def test_tls_context_verifies_and_has_certifi_roots():
    ctx = core.tls_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    import certifi
    names = {dict(x[0] for x in c['subject']).get('commonName') for c in ctx.get_ca_certs()}
    assert 'ISRG Root X1' in names, 'certifi bundle must be loaded'
    assert core.tls_context() is ctx


@pytest.mark.parametrize('code,word', [(9, 'date'), (10, 'date'), (20, 'issuer'), (19, 'issuer'), (62, 'server name'), (99, 'verification failed')])
def test_cert_diagnostic_by_code(code, word):
    e = ssl.SSLCertVerificationError('x')
    e.verify_code = code
    msg = core.connection_diagnostic(e)
    assert word in msg
    assert msg in i18n.EXACT
