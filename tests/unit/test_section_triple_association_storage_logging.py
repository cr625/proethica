"""The section-triple association storage logs its database URL without the password."""
import logging

from app.services.ttl_triple_association.section_triple_association_storage import (
    SectionTripleAssociationStorage,
)


def test_connect_logs_the_url_without_the_password(caplog):
    storage = SectionTripleAssociationStorage(
        'postgresql://proethica_user:not-a-real-password@localhost:5432/ai_ethical_dm')
    with caplog.at_level(logging.INFO):
        assert storage.connect()
    assert 'not-a-real-password' not in caplog.text
    assert 'postgresql://proethica_user:***@localhost:5432/ai_ethical_dm' in caplog.text
