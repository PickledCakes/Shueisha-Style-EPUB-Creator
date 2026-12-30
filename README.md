# Shueisha Style EPUB Creator — readable OPF edition

Use Python 3.9+ on Windows. Pillow is optional. Extract the ZIP before running.

1. Put each book in its own folder. Its name becomes the title.
2. Use numbered images such as 0001.jpg, 0002.jpg. Use JPEG or PNG per book. JPEG and JPG extensions may coexist. Duplicate numbers are rejected. Gaps are allowed.
3. Drag book folders onto BuildShuEPUB.bat or run build_all_from_master_folder.bat for immediate subfolders of a parent directory.
4. Find books in Output beside the script. Rebuilding replaces the same output filename. Keep manual edits in a separate copy.

For left-to-right reading or an optional ASIN, run

    python build_shu_epub.py "Book 1" --direction ltr --asin B000000001

Default direction is RTL. Without an ASIN each build gets a new UUID. Source images are copied unchanged. JPEG extensions are normalized inside the EPUB only.

## Editing

See example.opf for a six-page LTR example. Inside each EPUB, edit OPS/standard.opf as UTF-8. Escape ampersands as &amp;. The metadata section can accept dc:creator and dc:publisher. No publisher, chapter list or commercial identifier is inferred. Navigation links to the first page only.

OPS/xhtml contains one image wrapper per page, sized from that image. The book viewport uses page five or the last available page, with 844 by 1200 as fallback. The first page has no spread side. Subsequent pages alternate. Inline CSS replaces the old external SVG stylesheet.

OPS/OPS/cover.jpg (or .png) is intentionally separate from the first reading image for Calibre thumbnail edits.
