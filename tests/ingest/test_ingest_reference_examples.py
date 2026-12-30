"""The ``docs/reference/ingest.md`` EmailIngestor example runs.

The page called ``ingestor.ingest()``, which does not exist, after passing
ten connection keywords to a constructor that reads none of them. Renaming
the call to ``ingest_mailbox`` -- the fix the drift table on #2294 proposed --
would have traded the ``AttributeError`` for

    ProcessingError: IMAP client not connected. Call connect_imap() first.

because nothing in that constructor connects anything.

The example now connects first, and this test executes the page's own block
against a fake ``imaplib.IMAP4_SSL`` so the real call sequence runs without a
network or an account.
"""

import imaplib
import re
import textwrap
from pathlib import Path

import pytest

from semantica.ingest import EmailIngestor
from semantica.utils.exceptions import ProcessingError

PAGE = Path(__file__).parents[2] / "docs" / "reference" / "ingest.md"

MESSAGE = (
    b"From: alice@example.org\r\n"
    b"To: bob@example.org\r\n"
    b"Subject: Quarterly report\r\n"
    b"Date: Mon, 1 Dec 2026 10:00:00 +0000\r\n"
    b"Message-ID: <msg-1@example.org>\r\n"
    b"\r\n"
    b"The report is attached.\r\n"
)


class FakeIMAP:
    """Just enough of ``imaplib.IMAP4_SSL`` for the documented sequence.

    Records what it was asked to do, so the test can assert the example
    passes its arguments through rather than merely not raising.
    """

    instances = []

    def __init__(self, server, port=993):
        self.server = server
        self.port = port
        self.logged_in_as = None
        self.selected = None
        self.searches = []
        self.closed = False
        self.logged_out = False
        FakeIMAP.instances.append(self)

    def login(self, username, password):
        self.logged_in_as = username
        return "OK", [b"LOGIN completed"]

    def select(self, mailbox):
        self.selected = mailbox
        return "OK", [b"1"]

    def search(self, charset, criteria):
        self.searches.append(criteria)
        return "OK", [b"1"]

    def fetch(self, message_id, parts):
        return "OK", [(b"1 (RFC822 {%d}" % len(MESSAGE), MESSAGE)]

    def close(self):
        self.closed = True

    def logout(self):
        self.logged_out = True


@pytest.fixture
def fake_imap(monkeypatch):
    FakeIMAP.instances = []
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setenv("EMAIL_USER", "bob@example.org")
    monkeypatch.setenv("EMAIL_PASS", "not-a-real-password")
    return FakeIMAP


def _block_under(heading):
    """The first ```python block after ``heading`` in the reference page.

    Keyed on the heading rather than the enclosing ``<Tab>``: this section
    lives inside the "Web & Feed" tab, so the tab title says nothing about
    which example is being read. Raises rather than returning None, so a
    renamed heading fails loudly instead of skipping the check.
    """
    text = PAGE.read_text(encoding="utf-8")
    start = text.index(heading)
    match = re.search(r"```python\n(.*?)```", text[start:], re.DOTALL)
    assert match, f"no python block under {heading!r}"
    return textwrap.dedent(match.group(1))


def test_email_block_runs_and_passes_its_arguments_through(fake_imap):
    """The page's EmailIngestor example runs, and its arguments arrive."""
    namespace = {}
    exec(
        compile(
            _block_under("### EmailIngestor"),
            "<ingest.md: EmailIngestor>",
            "exec",
        ),
        namespace,
    )

    assert len(fake_imap.instances) == 1
    client = fake_imap.instances[0]
    assert (client.server, client.port) == ("imap.gmail.com", 993)
    assert client.logged_in_as == "bob@example.org"
    assert client.selected == "INBOX"
    # unread_only=True in the example becomes an UNSEEN search.
    assert client.searches == ["UNSEEN"]
    # The finally: block ran.
    assert client.closed and client.logged_out

    emails = namespace["emails"]
    assert len(emails) == 1
    assert emails[0].subject == "Quarterly report"
    assert isinstance(namespace["threads"], dict)


def test_email_ingestor_has_no_ingest():
    """Pins the method the page used to name."""
    assert not hasattr(EmailIngestor, "ingest")
    assert hasattr(EmailIngestor, "ingest_mailbox")


def test_renaming_alone_would_not_have_worked():
    """Why this was a re-expression and not a rename.

    ``ingest_mailbox`` on a freshly constructed ingestor raises, however many
    connection keywords the constructor was given, so a drop-in rename would
    have left the example broken in a quieter way.
    """
    ingestor = EmailIngestor(
        protocol="imap",
        host="imap.gmail.com",
        port=993,
        username="bob@example.org",
        password="not-a-real-password",
    )
    with pytest.raises(ProcessingError, match="not connected"):
        ingestor.ingest_mailbox("INBOX", max_emails=500)


def test_constructor_keywords_are_accepted_and_unused():
    """The caveat the page now states.

    The constructor merges keywords into ``self.config`` and hands them to the
    parser and attachment processor; none of them is read as a connection
    setting, so passing them looks effective and is not.
    """
    ingestor = EmailIngestor(host="imap.example.org", folder="Archive")

    assert ingestor.config["host"] == "imap.example.org"
    assert ingestor.config["folder"] == "Archive"
    # Nothing was connected by passing them.
    assert ingestor.imap_client is None
    assert ingestor.pop3_client is None


def test_documented_methods_exist():
    """The rest of the sequence the example and its prose name."""
    for name in (
        "connect_imap",
        "connect_pop3",
        "ingest_mailbox",
        "analyze_threads",
        "disconnect",
    ):
        assert hasattr(EmailIngestor, name), name
