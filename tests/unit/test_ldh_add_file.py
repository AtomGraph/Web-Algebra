"""Spec: formal-semantics.md "ldh-AddFile - Add file (binary) to LinkedDataHub document via multipart RDF/POST"
Abstract: URI × Literal × Literal × Maybe Literal × Maybe Literal → Any
Python:   def execute(self, url: URIRef, file_path: Literal, title: Literal,
                      description: Literal = None, content_type: Literal = None) -> Any
"""

from __future__ import annotations

import pytest
from rdflib import Literal, URIRef

from web_algebra.operation import Operation


class TestLDHAddFilePure:
    def test_wrong_url_type_raises(self, settings):
        op = Operation.get("ldh-AddFile")(settings=settings)
        with pytest.raises(TypeError):
            op.execute(
                Literal("not-a-uri"),
                Literal("/abs/path.png"),
                Literal("Title"),
            )

    def test_wrong_file_path_type_raises(self, settings):
        op = Operation.get("ldh-AddFile")(settings=settings)
        with pytest.raises(TypeError):
            op.execute(
                URIRef("https://example.org/"),
                URIRef("not-a-literal"),
                Literal("Title"),
            )

    def test_wrong_title_type_raises(self, settings):
        op = Operation.get("ldh-AddFile")(settings=settings)
        with pytest.raises(TypeError):
            op.execute(
                URIRef("https://example.org/"),
                Literal("/abs/path.png"),
                URIRef("not-a-literal"),
            )

    def test_wrong_description_type_raises(self, settings):
        op = Operation.get("ldh-AddFile")(settings=settings)
        with pytest.raises(TypeError):
            op.execute(
                URIRef("https://example.org/"),
                Literal("/abs/path.png"),
                Literal("Title"),
                description=URIRef("not-a-literal"),
            )

    def test_wrong_content_type_type_raises(self, settings):
        op = Operation.get("ldh-AddFile")(settings=settings)
        with pytest.raises(TypeError):
            op.execute(
                URIRef("https://example.org/"),
                Literal("/abs/path.png"),
                Literal("Title"),
                content_type=URIRef("not-a-literal"),
            )


@pytest.mark.ldh
class TestLDHAddFileLive:
    @pytest.mark.skip(reason="UNCLEAR(spec): return type `Any`. Covered by integration LDH composition fixture instead.")
    def test_basic(self, settings_with_auth):
        pass


class TestLDHAddFileAsLibrary:
    """ldh-AddFile called from Python, where nothing has filled the operation registry: only
    Web-Algebra's own CLI and server register the operations, and this suite's conftest."""

    def test_runs_with_an_empty_registry(self, settings, http_stub, tmp_path, monkeypatch):
        import hashlib

        from tests.http_stub import StubResponse
        from web_algebra.operations.linkeddatahub.add_file import AddFile

        doc = "https://example.org/doc/"
        path = tmp_path / "figure.png"
        path.write_bytes(b"bytes")
        sha1 = hashlib.sha1(b"bytes").hexdigest()

        def handler(request):
            # after the upload the document describes the file with foaf:sha1 (Appendix A)
            if request.get_method() == "GET" and request.full_url == doc:
                return StubResponse(
                    200,
                    {"Content-Type": "application/n-triples"},
                    f'<https://example.org/uploads/{sha1}> <http://xmlns.com/foaf/0.1/sha1> "{sha1}" .\n'.encode(),
                )
            return StubResponse(200)

        http_stub.handler = handler
        monkeypatch.setattr(Operation, "registry", {})

        result = AddFile(settings=settings).execute(URIRef(doc), Literal(str(path)), Literal("Figure"))

        assert str(result.bindings[0]["url"]) == f"https://example.org/uploads/{sha1}"
