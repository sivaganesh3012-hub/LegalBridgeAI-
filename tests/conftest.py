"""Keep every pytest invocation isolated from the user's local database."""
import os
import tempfile

_private=tempfile.TemporaryDirectory(prefix='legalbridge-tests-')
os.environ['LEGALBRIDGE_PRIVATE']=_private.name

def pytest_sessionfinish(session,exitstatus):
    _private.cleanup()

