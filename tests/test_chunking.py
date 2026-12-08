from concierge.chunking import chunk_html, chunk_text, MAX_WORDS
from concierge.ingest import ingest_path

HTML = """<html><head><title>Prices</title></head><body>
<header>SITE HEADER</header><nav>nav junk</nav>
<main><h1>Prices</h1><h2>Cleanings</h2><p>Adult cleaning is $115.</p><h3>Kids</h3><p>Child cleaning is $95 and takes thirty minutes in total.</p>
<table><tr><th>Item</th><th>Fee</th></tr><tr><td>Sealant</td><td>$45</td></tr></table>
<details><summary>Can I park?</summary><p>Yes, there is a free lot behind the building for patients and visitors.</p></details>
<script>var x = 1;</script><div data-concierge="ignore">internal only</div></main><footer>FOOTER</footer></body></html>"""


def test_heading_path_and_clean_text():
    title, chunks, _ = chunk_html("https://x.test/p", HTML)
    assert title == "Prices"
    text = " ".join(c.text for c in chunks)
    for junk in ("SITE HEADER", "nav junk", "FOOTER", "var x", "internal only"):
        assert junk not in text
    paths = {c.heading_path for c in chunks}
    assert "Cleanings" in paths
    assert "Cleanings > Kids" in paths  # h1 equal to the title is dropped from the path
    assert all(c.url == "https://x.test/p" for c in chunks)


def test_table_rows_become_lines_and_header_row_is_dropped():
    _, chunks, _ = chunk_html("u", HTML)
    joined = "\n".join(c.text for c in chunks)
    assert "Sealant | $45" in joined
    assert "Item | Fee" not in joined


def test_details_summary_acts_as_heading():
    _, chunks, _ = chunk_html("u", HTML)
    park = [c for c in chunks if "free lot" in c.text][0]
    assert park.heading_path.endswith("Can I park?")


def test_long_section_is_split_under_cap():
    body = "".join(f"<p>{' '.join(['word'] * 60)} {i}</p>" for i in range(8))
    _, chunks, _ = chunk_html("u", f"<html><body><main><h1>T</h1><h2>Long</h2>{body}</main></body></html>")
    assert len(chunks) >= 3
    assert all(len(c.text.split()) <= MAX_WORDS + 5 for c in chunks)


def test_noindex_detected():
    _, _, meta = chunk_html("u", '<html><head><meta name="robots" content="noindex,follow"></head><body><p>x</p></body></html>')
    assert meta["noindex"] is True


def test_markdown_headings():
    chunks = chunk_text("doc.md", "Guide", "# Returns\n\nItems can be returned within 30 days of purchase with a receipt.\n\n## Refunds\n\nRefunds go back to the original payment method within five business days of us receiving the returned item.")
    assert chunks[0].heading_path == "Returns"
    assert any(c.heading_path == "Returns > Refunds" for c in chunks)


def test_ingest_directory_txt_md_html(tmp_path):
    (tmp_path / "faq.md").write_text("# Shipping\n\nWe ship worldwide within three to five business days.\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("Our store is closed on public holidays and during the annual stocktake week.", encoding="utf-8")
    (tmp_path / "page.html").write_text("<html><body><main><h1>About</h1><p>Founded by two friends in a garage in 2015.</p></main></body></html>", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(b"\x89PNG")
    chunks = ingest_path(tmp_path, base_url="https://shop.test/docs")
    urls = {c.url for c in chunks}
    assert urls == {"https://shop.test/docs/faq.md", "https://shop.test/docs/notes.txt", "https://shop.test/docs/page.html"}


def test_ingest_pdf(tmp_path):
    from pypdf import PdfWriter

    # minimal one-page PDF with text drawn through a content stream
    import io
    from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject

    w = PdfWriter()
    page = w.add_blank_page(width=300, height=200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 100 Td (Warranty lasts two years from the date of purchase.) Tj ET")
    page[NameObject("/Contents")] = w._add_object(stream)
    p = tmp_path / "warranty.pdf"
    with open(p, "wb") as f:
        w.write(f)
    chunks = ingest_path(p, base_url="https://shop.test")
    assert chunks and "Warranty lasts two years" in chunks[0].text
    assert chunks[0].url.endswith("warranty.pdf#page=1")
