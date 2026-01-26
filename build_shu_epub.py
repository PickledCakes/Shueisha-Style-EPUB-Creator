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
import xml.etree.ElementTree as ET

# Optional: exact viewport sizes via Pillow
try:
    from PIL import Image  # type: ignore
    PIL_OK = True
except Exception:
    PIL_OK = False

WRAPPER_DIR = "text"
IMAGES_DIR  = "images"
STYLES_DIR  = "styles"
CSS_NAME    = "SVGWrappedImgStyleSheet.css"

# Minimal Shu-like CSS fallback (if CSS file is not present next to this script)
DEFAULT_CSS = """@charset "utf-8";

html,body { margin:0; padding:0; font-size:0; }
div, svg { margin:0; padding:0; }
"""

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
    """Validate page images and return a sorted list of Paths.

    Supported formats:
      - .jpg (required name pattern: zero-padded digits, e.g. 0001.jpg)
      - .jpeg (will be renamed to .jpg in-place before processing)
      - .png (required name pattern: zero-padded digits, e.g. 0001.png)

    Rules:
      - PNG and JPG/JPEG must not be mixed in the same folder (raises error)
      - If any .jpeg exist, they are renamed to .jpg before continuing
    """
    # Rename .jpeg -> .jpg (in-place) before validation
    jpeg_files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".jpeg"]
    for p in jpeg_files:
        new_p = p.with_suffix(".jpg")
        if new_p.exists():
            raise RuntimeError(f"Cannot rename {p.name} to {new_p.name}: target already exists")
        p.rename(new_p)

    # Collect supported images
    jpgs = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".jpg"]
    pngs = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".png"]

    if pngs and jpgs:
        raise RuntimeError(f"Mixed PNG and JPG detected in '{folder.name}'. Use only one format.")

    imgs = pngs if pngs else jpgs
    if not imgs:
        raise RuntimeError(f"No .jpg/.jpeg/.png files in '{folder.name}'")

    ext = imgs[0].suffix.lower()  # '.jpg' or '.png'

    # enforce zero-padded numeric names: 00.jpg / 0001.jpg / etc.
    pat = re.compile(r"^[0-9]{2,}%s$" % re.escape(ext), re.IGNORECASE)
    bad = [p.name for p in imgs if not pat.match(p.name)]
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
    """
    Mimics Shu's page XHTML:
    - No inline <style>
    - Link to ../styles/SVGWrappedImgStyleSheet.css
    - meta viewport width/height
    - svg width/height=100%, viewBox=0 0 W H, image W/H
    """
    xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ja">
    <head>
        <title>{_xml_escape(title)}</title>
        <link href="../{STYLES_DIR}/{CSS_NAME}" rel="stylesheet" type="text/css" />
        <meta name="viewport" content="width={width}, height={height}" />
    </head>
    <body>
        <div>
            <svg xmlns="http://www.w3.org/2000/svg" version="1.1" xmlns:xlink="http://www.w3.org/1999/xlink"
                 width="100%" height="100%" viewBox="0 0 {width} {height}">
                <image width="{width}" height="{height}" xlink:href="{_xml_escape(img_href)}" />
            </svg>
        </div>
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
      <ol>
        <li><a href="{_xml_escape(first_page_href)}">{_xml_escape(title)}</a></li>
      </ol>
    </nav>
  </body>
</html>
"""
    write_text(nav_path, nav)

def write_ncx(ncx_path: Path, title: str, first_page_href: str):
    # Simple NCX fallback
    ncx = f"""<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{_xml_escape(title)}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{_xml_escape(title)}</text></docTitle>
  <navMap>
    <navPoint id="navPoint-1" playOrder="1">
      <navLabel><text>{_xml_escape(title)}</text></navLabel>
      <content src="{_xml_escape(first_page_href)}"/>
    </navPoint>
  </navMap>
</ncx>
"""
    write_text(ncx_path, ncx)

# ---------- OPF (EPUB3) ----------
ET.register_namespace("dc", "http://purl.org/dc/elements/1.1/")

def write_opf_epub3(opf_path: Path, book_title: str, direction: str,
                    viewport_wh, asin: str, page_count: int,
                    cover_href: str, cover_media_type: str, image_media_type: str):
    vw, vh = viewport_wh

    package = ET.Element("package", {
        "xmlns": "http://www.idpf.org/2007/opf",
        "version": "3.0",
        "unique-identifier": "uid",
        "prefix": "rendition: http://www.idpf.org/vocab/rendition/#",
    })

    metadata = ET.SubElement(package, "metadata", {"xmlns:dc": "http://purl.org/dc/elements/1.1/"})

    # Title
    dc_title = ET.SubElement(metadata, "dc:title", {"id": "title01"})
    dc_title.text = book_title
    ET.SubElement(metadata, "meta", {"refines": "#title01", "property": "title-type"}).text = "main"
    ET.SubElement(metadata, "meta", {"refines": "#title01", "property": "file-as"}).text = book_title

    # Identifier (sole UID)
    ET.SubElement(metadata, "dc:identifier", {"id": "uid"}).text = f"amazon_jp:{asin}"

    # Language & dates
    ET.SubElement(metadata, "dc:language").text = "ja"
    ET.SubElement(metadata, "dc:date").text = utc_now_iso()
    ET.SubElement(metadata, "meta", {"property": "dcterms:modified"}).text = utc_now_iso()

    # Common manga extras (safe even if ignored by some readers)
    ET.SubElement(metadata, "meta", {"name": "cover", "content": "cover_img"})
    ET.SubElement(metadata, "meta", {"name": "book-type", "content": "comic"})
    ET.SubElement(metadata, "meta", {"name": "RegionMagnification", "content": "false"})
    ET.SubElement(metadata, "meta", {"name": "primary-writing-mode", "content": "vertical-rl"})
    ET.SubElement(metadata, "meta", {"name": "fixed-layout", "content": "true"})
    ET.SubElement(metadata, "meta", {"name": "orientation-lock", "content": "none"})
    if vw and vh:
        ET.SubElement(metadata, "meta", {"name": "original-resolution", "content": f"{vw}x{vh}"})

    # Rendition
    ET.SubElement(metadata, "meta", {"property": "rendition:layout"}).text = "pre-paginated"
    ET.SubElement(metadata, "meta", {"property": "rendition:orientation"}).text = "auto"
    ET.SubElement(metadata, "meta", {"property": "rendition:spread"}).text = "landscape"
    if vw and vh:
        ET.SubElement(metadata, "meta", {"property": "rendition:viewport"}).text = f"width={vw}, height={vh}"

    manifest = ET.SubElement(package, "manifest")

    # Navigation (required in EPUB3)
    ET.SubElement(manifest, "item", {
        "id": "nav",
        "href": NAV_XHTML,
        "media-type": "application/xhtml+xml",
        "properties": "nav",
    })

    # NCX fallback
    ET.SubElement(manifest, "item", {
        "id": "ncx",
        "href": NAV_NCX,
        "media-type": "application/x-dtbncx+xml",
    })

    # CSS
    ET.SubElement(manifest, "item", {
        "id": "css",
        "href": posix_join(STYLES_DIR, CSS_NAME),
        "media-type": "text/css",
    })

    # Cover (stored under OPS/<cover file> relative to OPF)
    ET.SubElement(manifest, "item", {
        "id": "cover_img",
        "href": cover_href,
        "media-type": cover_media_type,
        "properties": "cover-image",
    })

    spine = ET.SubElement(package, "spine", {
        "toc": "ncx",
        "page-progression-direction": "rtl" if direction == "rtl" else "ltr",
    })

    # Add page items (xhtml + images)
    for i in range(page_count):
        wrapper_href = posix_join(WRAPPER_DIR, f"{i:04d}.xhtml")
        ET.SubElement(manifest, "item", {
            "id": f"t{i:04d}",
            "href": wrapper_href,
            "media-type": "application/xhtml+xml",
            "properties": "svg",
        })
        ET.SubElement(spine, "itemref", {"idref": f"t{i:04d}", "linear": "yes"})

    # Note: image items can be omitted (many readers can still load them),
    # but we include them for completeness.
    # They will be appended by build_from_folder() after image copy.

    # Write
    opf_bytes = ET.tostring(package, encoding="utf-8", xml_declaration=True)
    opf_path.write_bytes(opf_bytes)

    return package  # for optional post-edit

def append_image_items_to_opf(opf_path: Path, imgs, image_media_type: str):
    # Re-open OPF and add image items (keeps code simple/robust)
    OPF_NS = "http://www.idpf.org/2007/opf"
    NS_ITEM = f"{{{OPF_NS}}}item"
    NS_MANIFEST = f"{{{OPF_NS}}}manifest"
    
    tree = ET.parse(opf_path)
    root = tree.getroot()

    # find manifest
    manifest = root.find(NS_MANIFEST)
    if manifest is None:
        raise RuntimeError("OPF manifest not found")

    for idx, img in enumerate(imgs, start=1):
        ET.SubElement(manifest, NS_ITEM, {
            "id": f"image{idx:04d}",
            "href": posix_join(IMAGES_DIR, img.name),
            "media-type": image_media_type,
        })

    tree.write(opf_path, encoding="utf-8", xml_declaration=True)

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
        ops_styles = ops / STYLES_DIR
        ensure_dir(ops_text)
        ensure_dir(ops_images)
        ensure_dir(ops_styles)

        # CSS: copy user's CSS if present next to script; else write fallback
        script_dir = Path(__file__).resolve().parent
        css_src = script_dir / CSS_NAME
        if css_src.exists():
            shutil.copy2(css_src, ops_styles / CSS_NAME)
        else:
            write_text(ops_styles / CSS_NAME, DEFAULT_CSS)

        # Copy images into OPS/images
        for p in imgs:
            shutil.copy2(p, ops_images / p.name)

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
        for i, img in enumerate(imgs):
            w, h = get_image_size(img)
            if not (w and h):
                w, h = vw, vh
            wrapper_path = ops_text / f"{i:04d}.xhtml"
            img_rel = posix_join("..", IMAGES_DIR, img.name)
            write_wrapper_xhtml(wrapper_path, img_rel, title, w, h)

        # Write nav + ncx
        first_page_href = posix_join(WRAPPER_DIR, "0000.xhtml")
        write_nav_xhtml(ops / NAV_XHTML, title, first_page_href)
        write_ncx(ops / NAV_NCX, title, first_page_href)

        # Write OPF (then append images)
        opf_path = ops / "standard.opf"
        cover_href = posix_join('OPS', cover_name)
        cover_media_type = image_media_type
        write_opf_epub3(opf_path, title, direction, (vw, vh), asin, page_count=len(imgs),
                        cover_href=cover_href, cover_media_type=cover_media_type, image_media_type=image_media_type)
        append_image_items_to_opf(opf_path, imgs, image_media_type)

        # Pack EPUB
        ensure_dir(out_dir)
        out_path = out_dir / f"{folder.name}.epub"
        repack_epub(tmp, out_path)
        print(f"[OK] {folder.name} → {out_path}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def main():
    ap = argparse.ArgumentParser(description="Build Shu-style EPUB 3.0 manga from image folders.")
    ap.add_argument("folders", nargs="+", help="Folder(s) containing JPG pages (zero-padded filenames)")
    ap.add_argument("--direction", choices=["rtl", "ltr"], default="rtl",
                    help="Page progression direction (default: rtl)")
    ap.add_argument("--asin", default="",
                    help="Amazon ASIN placeholder (will be stored as amazon_jp:<asin>)")
    args = ap.parse_args()

    out_dir = Path(__file__).resolve().parent / "Output"
    ensure_dir(out_dir)

    for f in args.folders:
        folder = Path(f)
        if not folder.exists() or not folder.is_dir():
            print(f"[SKIP] Not a folder: {f}")
            continue
        try:
            build_from_folder(folder, out_dir, args.direction, args.asin)
        except Exception as e:
            print(f"[ERROR] {folder.name}: {e}")

if __name__ == "__main__":
    main()