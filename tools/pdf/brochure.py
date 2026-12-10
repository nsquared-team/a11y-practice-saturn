"""Build pdfs/aurelia-brochure.pdf: a good-looking brochure with planted PDF/UA-1 problems.

Two stages:
  1. WeasyPrint turns brochure.html into a clean, tagged PDF that passes PDF/UA-1.
  2. pikepdf plants each problem in BREAKS.
Because stage 1 is clean, anything a validator reports on the result was planted here.

Usage: python brochure.py OUT.pdf [--breaks all|none|name,name]
"""
import argparse
import shutil
import tempfile
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name
from PIL import Image
from weasyprint import HTML

HERE = Path(__file__).resolve().parent
IMAGES = HERE.parent.parent / "saturn" / "images"
INK = (14, 21, 38)

# output name: (source, crop box as fractions of width/height, output width in px)
# Crops match the CSS box each photo fills, at about 200 dpi.
PHOTOS = {
    "cover": ("ringfront-flagship-estate-exterior.png", (0.089, 0.0, 0.954, 0.846), 1700),
    "great-room": ("luxury-interior-with-ring-view.png", (0.0, 0.0, 1.0, 0.833), 1700),
    "master-suite": ("master-suite-at-ring-rise.png", (0.0, 0.135, 1.0, 0.819), 1700),
    "pool": ("zero-gravity-infinity-pool-observation-deck.png", (0.0, 0.27, 1.0, 0.8135), 1264),
}


def make_photos(out: Path):
    """Crop and compress the site's multi-megabyte PNGs into JPEGs."""
    out.mkdir(parents=True)
    for name, (source, (x0, y0, x1, y1), width) in PHOTOS.items():
        img = Image.open(IMAGES / source).convert("RGB")
        w, h = img.size
        img = img.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
        if name == "cover":
            img = fade_to_ink(img)
        img.save(out / f"{name}.jpg", quality=82, optimize=True, subsampling=0)


def fade_to_ink(img):
    """Blend the photo's top and bottom edges into the cover's dark background."""
    h = img.height
    top, bottom = round(h * 0.16), round(h * 0.22)
    column = [min(255, round(255 * min(y / top, (h - 1 - y) / bottom))) for y in range(h)]
    mask = Image.new("L", (1, h))
    mask.putdata(column)
    return Image.composite(img, Image.new("RGB", img.size, INK), mask.resize(img.size))


def make_clean_pdf(path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ("brochure.html", "brochure.css", "ring.svg"):
            shutil.copy(HERE / name, work)
        make_photos(work / "photos")
        HTML(filename=str(work / "brochure.html")).write_pdf(
            str(path), pdf_variant="pdf/ua-1", pdf_forms=True)


# ---------------------------------------------------------------- helpers

def elements(node):
    """Yield every structure element below `node`, in reading order."""
    kids = node.get("/K")
    if kids is None:
        return
    for kid in kids if isinstance(kids, Array) else [kids]:
        if isinstance(kid, Dictionary) and "/S" in kid:
            yield kid
            yield from elements(kid)


def annotations(pdf, subtype):
    for page in pdf.pages:
        for annot in page.get("/Annots", []):
            if annot.Subtype == subtype:
                yield annot


# ---------------------------------------------------------------- the planted problems

def photos_without_alt(pdf):
    """Photos have no alt text."""
    for el in elements(pdf.Root.StructTreeRoot):
        if el.S == Name.Figure:
            del el["/Alt"]


def skipped_heading(pdf):
    """Headings jump from H1 to H3."""
    for el in elements(pdf.Root.StructTreeRoot):
        if el.S == Name.H3:
            el.S = Name.H4
        elif el.S == Name.H2:
            el.S = Name.H3


def no_language(pdf):
    """The document does not say what language it is in."""
    del pdf.Root["/Lang"]
    for el in elements(pdf.Root.StructTreeRoot):
        if "/Lang" in el:
            del el["/Lang"]


def undescribed_links(pdf):
    """Link annotations have no Contents (the link's description)."""
    for link in annotations(pdf, Name.Link):
        del link["/Contents"]


def unnamed_fields(pdf):
    """Form fields have no TU (the name a screen reader announces).

    The internal field names become Text1..Text3, as form editors assign by default, so a reader
    that falls back to them still gets nothing useful.
    """
    for i, field in enumerate(annotations(pdf, Name.Widget), start=1):
        del field["/TU"]
        field.T = f"Text{i}"


def columns_read_across(pdf):
    """On the features page, the tags run straight across both columns, line by line.

    The two columns are laid out with matching line counts, so each left-hand block has a
    right-hand twin. Merging the twins makes a screen reader say the first line on the left, the
    first line on the right, the second line on the left, and so on.
    """
    left, right = [el for el in elements(pdf.Root.StructTreeRoot)
                   if el.S == Name.Div and el.K[0].S == Name.H3]
    container = left.P
    container.K = Array([])
    for a, b in zip(left.K, right.K, strict=True):
        if a.S == Name.H3:
            container.K.extend([a, b])
            b.P = container
        else:
            lines = [line for pair in zip(a.K, b.K, strict=True) for line in pair]
            a.K = Array(lines)
            for line in lines:
                line.P = a
            container.K.append(a)
        a.P = container


# "columns" runs first because it finds the columns by their H3 headings.
BREAKS = {
    "columns": columns_read_across,
    "alt": photos_without_alt,
    "headings": skipped_heading,
    "language": no_language,
    "links": undescribed_links,
    "fields": unnamed_fields,
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--breaks", default="all", help="all, none, or a comma-separated list")
    args = parser.parse_args()
    wanted = {"all": set(BREAKS), "none": set()}.get(args.breaks)
    if wanted is None:
        wanted = set(args.breaks.split(","))
        if unknown := wanted - set(BREAKS):
            parser.error(f"unknown breaks: {', '.join(sorted(unknown))}")

    with tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp) / "clean.pdf"
        make_clean_pdf(clean)
        with pikepdf.open(clean) as pdf:
            for name, plant in BREAKS.items():
                if name in wanted:
                    plant(pdf)
            pdf.save(args.out, deterministic_id=True,
                     object_stream_mode=pikepdf.ObjectStreamMode.generate)
    print(f"{args.out}: {args.out.stat().st_size / 1e6:.1f} MB, planted: {', '.join(sorted(wanted)) or 'nothing'}")


if __name__ == "__main__":
    main()
