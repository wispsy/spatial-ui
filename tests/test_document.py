import unittest

from spatial_ui.document import CSSValue, TrustedHTML, render_document
from spatial_ui.templates import TemplateError


class DocumentTests(unittest.TestCase):
    def test_document_composes_literals_and_keeps_data_in_its_context(self):
        payload = '</title><img src=x onerror="alert(1)">'
        note = TrustedHTML("<p>Do not evaluate {{ 7 * 7 }}.</p>")
        prefix = "/notes"
        styles = CSSValue("--radius:4px")
        option = t" selected"
        link = t'<a href="{prefix}/search?a=1&b=2" title="{payload}">{payload}</a>'
        rendered = render_document(
            t'<!DOCTYPE html><title>{payload}</title><style>:root {{ {styles} }}</style>',
            t'<main style="{styles}">{link}<select><option{option}>A</option></select>{note}</main>',
        )
        assert "<title>&lt;/title&gt;&lt;img" in rendered
        assert rendered.count("&lt;/title&gt;") == 3
        assert "&lt;img src=x onerror=&#34;alert(1)&#34;&gt;" in rendered
        assert 'href="/notes/search?a=1&b=2"' in rendered
        assert "<option selected>A" in rendered
        assert "<p>Do not evaluate {{ 7 * 7 }}.</p>" in rendered
        assert "<style>:root { --radius:4px }</style>" in rendered

    def test_document_rejects_unsupported_slot_contexts(self):
        templates = (
            t'<p class={"two words"}></p>',
            t'<p onclick={"bad()"}></p>',
            t'<p onclick="{"bad()"}"></p>',
            t'<p style="{"color:red"}"></p>',
            t'<script>{"invalid"}</script>',
            t'<!-- {"invalid"} -->',
            t'<a href="java{"script:invalid"}">unsafe</a>',
            t'<a href="{"//outside.example"}">unsafe</a>',
            t'<script data-mermaid-src="{"javascript:invalid"}"></script>',
            t'<title>{TrustedHTML("</title>")}</title>',
            t'<style>{CSSValue("</style>")}</style>',
        )
        for template in templates:
            with self.subTest(template=template), self.assertRaises(TemplateError):
                render_document(template)
