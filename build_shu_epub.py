#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from pathlib import Path
from datetime import datetime, timezone
import argparse
import posixpath
import re
import shutil
import tempfile
import zipfile
from uuid import uuid4
import xml.etree.ElementTree as ET

# Optional: exact viewport sizes via Pillow
try:
    from PIL import Image  # type: ignore
    PIL_OK = True
except Exception:
    PIL_OK = False

WRAPPER_DIR = "xhtml"
IMAGES_DIR  = "images"
NAV_XHTML = "navigation_standard.xhtml"
NAV_NCX   = "navigation_standard.ncx"  # optional fallback

# ---------- helpers ----------
_num_re = re.compile(r"(\d+)")

def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in _num_re.split(s)]

def ensure_dir(p: Path):
    p.mkdir(parents=True, exist_ok=True)

def write_text(path: Path, text: str):
    path.write_text(text, encoding="utf-8")

def posix_join(*parts):
    return posixpath.normpath(posixpath.join(*parts))

def utc_now_iso():
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def validate_and_list_images(folder: Path):
    """Sort source paths without changing the originals."""
    files = [p for p in folder.iterdir() if p.is_file()]
    jpgs = [p for p in files if p.suffix.lower() in (".jpg", ".jpeg")]
    pngs = [p for p in files if p.suffix.lower() == ".png"]

    if pngs and jpgs:
        raise RuntimeError(f"Mixed PNG and JPG detected in '{folder.name}'. Use only one format.")

    imgs = pngs if pngs else jpgs
    if not imgs:
        raise RuntimeError(f"No .jpg/.jpeg/.png files in '{folder.name}'")

    bad = [p.name for p in imgs if not re.fullmatch(r"[0-9]{2,}", p.stem)]
    if len({int(p.stem) for p in imgs if p.name not in bad}) != len(imgs) - len(bad):
        raise RuntimeError("Duplicate page numbers in input folder")
    if bad:
        raise RuntimeError(
            f"Non-padded or invalid names in '{folder.name}': {bad[:6]}{'...' if len(bad) > 6 else ''}"
        )

    imgs.sort(key=lambda p: natural_key(p.name))
    return imgs

def pick_viewport_image(imgs):
    # Use 5th image if possible, else last image
    idx = 4 if len(imgs) >= 5 else len(imgs) - 1
    return imgs[idx]

def _jpeg_size_fallback(path: Path):
    """Read JPEG dimensions without Pillow. Returns (w,h) or (None,None)."""
    try:
        with path.open("rb") as f:
            if f.read(2) != b"\xFF\xD8":
                return (None, None)

            while True:
                b = f.read(1)
                if not b:
                    break
                if b != b"\xFF":
                    continue

                # skip fill bytes
                while b == b"\xFF":
                    b = f.read(1)
                    if not b:
                        return (None, None)

                marker = b[0]
                # Start of scan / end of image: stop
                if marker in (0xDA, 0xD9):
                    break

                seglen_bytes = f.read(2)
                if len(seglen_bytes) != 2:
                    break
                seglen = int.from_bytes(seglen_bytes, "big")
                if seglen < 2:
                    break

                # SOF0 (baseline) / SOF2 (progressive)
                if marker in (0xC0, 0xC2):
                    data = f.read(5)
                    if len(data) != 5:
                        break
                    h = int.from_bytes(data[1:3], "big")
                    w = int.from_bytes(data[3:5], "big")
                    return (w, h)

                # skip segment payload
                f.seek(seglen - 2, 1)
    except Exception:
        pass
    return (None, None)


def _png_size_fallback(path: Path):
    """Read PNG dimensions without Pillow. Returns (w,h) or (None,None)."""
    try:
        with path.open("rb") as f:
            sig = f.read(8)
            if sig != b"\x89PNG\r\n\x1a\n":
                return (None, None)
            # IHDR chunk is first
            length = int.from_bytes(f.read(4), "big")
            ctype = f.read(4)
            if ctype != b"IHDR" or length < 8:
                return (None, None)
            w = int.from_bytes(f.read(4), "big")
            h = int.from_bytes(f.read(4), "big")
            return (w, h)
    except Exception:
        pass
    return (None, None)

def get_image_size(path: Path):
    if PIL_OK:
        try:
            with Image.open(path) as im:
                return im.size  # (w,h)
        except Exception:
            pass
    # Fallbacks (no Pillow)
    suf = path.suffix.lower()
    if suf in (".jpg", ".jpeg"):
        return _jpeg_size_fallback(path)
    if suf == ".png":
        return _png_size_fallback(path)
    return (None, None)

# ---------- EPUB scaffolding ----------
def make_mimetype(root: Path):
    write_text(root / "mimetype", "application/epub+zip")

def make_container(meta_inf_dir: Path, opf_rel: str):
    ensure_dir(meta_inf_dir)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="{opf_rel}" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""
    write_text(meta_inf_dir / "container.xml", xml)

def repack_epub(staging_dir: Path, out_path: Path):
    # EPUB requirement: mimetype must be first and stored (no compression).
    if out_path.exists():
        out_path.unlink()

    with zipfile.ZipFile(out_path, "w") as z:
        mt = staging_dir / "mimetype"
        z.write(mt, "mimetype", compress_type=zipfile.ZIP_STORED)

        for p in staging_dir.rglob("*"):
            if p.is_dir() or p.name == "mimetype":
                continue
            arc = p.relative_to(staging_dir).as_posix()
            z.write(p, arc, compress_type=zipfile.ZIP_DEFLATED)

# ---------- XHTML wrappers (Shu-like) ----------
def write_wrapper_xhtml(wrapper_path: Path, img_href: str, title: str, width: int, height: int):
    xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="ja">
<head>
    <meta charset="utf-8"/>
    <title>{_xml_escape(title)}</title>
    <meta name="viewport" content="width={width}, height={height}"/>
    <style>
        html,body{{margin:0;padding:0;height:100%;}}
        img{{display:block;width:100%;height:100%;object-fit:contain;}}
    </style>
</head>
<body>
    <img src="{_xml_escape(img_href)}" alt=""/>
</body>
</html>
"""
    ensure_dir(wrapper_path.parent)
    write_text(wrapper_path, xhtml)

def _xml_escape(s: str) -> str:
    return (s.replace("&", "&amp;")
              .replace("<", "&lt;")
              .replace(">", "&gt;")
              .replace('"', "&quot;")
              .replace("'", "&apos;"))

# ---------- Navigation ----------
def write_nav_xhtml(nav_path: Path, title: str, first_page_href: str):
    nav = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ja">
  <head>
    <title>{_xml_escape(title)}</title>
    <meta charset="utf-8" />
  </head>
  <body>
    <nav epub:type="toc" id="toc">
      <h1>目次</h1>
      <ol>
        <li><a href="{_xml_escape(first_page_href)}">カバー</a></li>
      </ol>
    </nav>
  </body>
</html>
"""
    write_text(nav_path, nav)

def write_ncx(ncx_path: Path, uid: str, title: str, first_page_href: str):
    # Simple NCX fallback
    ncx = f"""<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{_xml_escape(uid)}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{_xml_escape(title)}</text></docTitle>
  <navMap>
    <navPoint id="navPoint-1" playOrder="1">
      <navLabel><text>カバー</text></navLabel>
      <content src="{_xml_escape(first_page_href)}"/>
    </navPoint>
  </navMap>
</ncx>
"""
    write_text(ncx_path, ncx)

# ---------- OPF (EPUB3) ----------
def write_opf_epub3(path, title, direction, viewport, uid, images, cover_href, media):
    # Serialize once. Literal namespace declarations keep OPF tags unprefixed.
    package = ET.Element("package", {
        "xmlns": "http://www.idpf.org/2007/opf",
        "xmlns:dc": "http://purl.org/dc/elements/1.1/",
        "xmlns:dcterms": "http://purl.org/dc/terms/",
        "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "prefix": "omf: http://openmangaformat.org/schema/1.0 prism: http://prismstandard.org/namespaces/basic/2.1/",
        "version": "3.0", "unique-identifier": "uid", "xml:lang": "ja",
    })
    metadata = ET.SubElement(package, "metadata")
    ET.SubElement(metadata, "dc:identifier", id="uid").text = uid
    ET.SubElement(metadata, "dc:title", id="title").text = title
    ET.SubElement(metadata, "dc:language").text = "ja"
    width, height = viewport
    for key, value in [
        ("dcterms:modified", utc_now_iso()),
        ("omf:version", "omf.1.0"),
        ("omf:viewport", f"width={width}, height={height}"),
        ("rendition:layout", "pre-paginated"),
        ("rendition:spread", "auto"),
    ]:
        ET.SubElement(metadata, "meta", property=key).text = value
    ET.SubElement(metadata, "meta", name="cover", content="cover_img")

    manifest = ET.SubElement(package, "manifest")

    def item(identifier, href, mime, properties=None):
        attrs = {"id": identifier, "href": href, "media-type": mime}
        if properties:
            attrs["properties"] = properties
        ET.SubElement(manifest, "item", attrs)

    item("nav", NAV_XHTML, "application/xhtml+xml", "nav")
    item("ncx", NAV_NCX, "application/x-dtbncx+xml")
    item("cover_img", cover_href, media, "cover-image")
    for n, image in enumerate(images, 1):
        item(f"image{n:03d}", posix_join(IMAGES_DIR, image.name), media)

    spine = ET.SubElement(package, "spine", {
        "toc": "ncx", "page-progression-direction": direction,
    })
    for n in range(1, len(images) + 1):
        page_id = f"omf-p{n:04d}"
        item(page_id, f"{WRAPPER_DIR}/{n:04d}.xhtml", "application/xhtml+xml")
        ref = ET.SubElement(spine, "itemref", idref=page_id)
        if n > 1:
            right = (n % 2 == 0) == (direction == "rtl")
            ref.set("properties", "page-spread-right" if right else "page-spread-left")

    ET.indent(package, space="    ")
    xml = ET.tostring(package, encoding="unicode")
    write_text(path, '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + '\n')


# ---------- build ----------
def build_from_folder(folder: Path, out_dir: Path, direction: str, asin: str):
    imgs = validate_and_list_images(folder)

    # Determine image format for this book
    img_ext = imgs[0].suffix.lower()  # '.jpg' or '.png'
    if img_ext == '.png':
        image_media_type = 'image/png'
    else:
        image_media_type = 'image/jpeg'

    tmp = Path(tempfile.mkdtemp(prefix="shu_epub_"))
    try:
        # Root EPUB structure
        make_mimetype(tmp)
        meta_inf = tmp / "META-INF"
        ops = tmp / "OPS"
        ensure_dir(meta_inf)
        ensure_dir(ops)

        make_container(meta_inf, "OPS/standard.opf")

        # OPS subdirs
        ops_text   = ops / WRAPPER_DIR
        ops_images = ops / IMAGES_DIR
        ensure_dir(ops_text)
        ensure_dir(ops_images)
        img_ext = ".png" if img_ext == ".png" else ".jpg"
        pages = []
        for source in imgs:
            target = ops_images / (source.stem + img_ext)
            shutil.copyfile(source, target)
            pages.append(target)

        # Cover: first image to OPS/OPS/cover.<ext>
        cover_subdir = ops / "OPS"
        ensure_dir(cover_subdir)
        cover_name = f"cover{img_ext}"
        shutil.copy2(imgs[0], cover_subdir / cover_name)

        # Determine viewport from 5th image (or last)
        viewport_img = pick_viewport_image(imgs)
        vw, vh = get_image_size(viewport_img)
        if not (vw and vh):
            # last resort: default to A4-ish; but better than None
            vw, vh = 844, 1200

        # Write wrappers
        title = folder.name
        for i, img in enumerate(pages, 1):
            w, h = get_image_size(img)
            if not (w and h):
                w, h = vw, vh
            wrapper_path = ops_text / f"{i:04d}.xhtml"
            img_rel = posix_join("..", IMAGES_DIR, img.name)
            write_wrapper_xhtml(wrapper_path, img_rel, title, w, h)

        # Write nav + ncx
        first_page_href = posix_join(WRAPPER_DIR, "0001.xhtml")
        write_nav_xhtml(ops / NAV_XHTML, title, first_page_href)
        uid = f"amazon_jp:{asin.strip()}" if asin.strip() else uuid4().urn
        write_ncx(ops / NAV_NCX, uid, title, first_page_href)
        write_opf_epub3(ops / "standard.opf", title, direction, (vw, vh), uid,
                        pages, posix_join("OPS", cover_name), image_media_type)

        # Pack EPUB
        ensure_dir(out_dir)
        out_path = out_dir / f"{folder.name}.epub"
        repack_epub(tmp, out_path)
        print(f"[OK] {folder.name} -> {out_path}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def main():
    ap = argparse.ArgumentParser(description="Build Shu-style EPUB 3.0 manga from image folders.")
    ap.add_argument("folders", nargs="+", help="Folder(s) containing JPEG or PNG pages (zero-padded filenames)")
    ap.add_argument("--direction", choices=["rtl", "ltr"], default="rtl",
                    help="Page progression direction (default: rtl)")
    ap.add_argument("--asin", default="",
                    help="Amazon ASIN placeholder (will be stored as amazon_jp:<asin>)")
    args = ap.parse_args()

    out_dir = Path(__file__).resolve().parent / "Output"
    ensure_dir(out_dir)

    failed = False
    for f in args.folders:
        folder = Path(f)
        if not folder.exists() or not folder.is_dir():
            failed = True
            print(f"[SKIP] Not a folder: {f}")
            continue
        try:
            build_from_folder(folder, out_dir, args.direction, args.asin)
        except Exception as e:
            failed = True
            print(f"[ERROR] {folder.name}: {e}")

    return int(failed)

if __name__ == "__main__":
    raise SystemExit(main())
