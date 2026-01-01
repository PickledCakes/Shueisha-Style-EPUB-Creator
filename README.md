Shueisha-Style-EPUB-Creator

Command-line tool to create Shueisha-style fixed-layout EPUB 3.0 manga from image folders.

The generated EPUBs are compatible with:
- Komga
- Thorium Reader
- Kindle
- Kobo
- Other EPUB readers that support fixed-layout, pre-paginated comics

This tool is designed to generate EPUBs that closely match the structure and behavior of official Shueisha EPUBs.


PLATFORM

- Windows only (officially supported)
- Implemented in Python
- Other operating systems may work with minor changes, but are not supported


WHAT THIS TOOL CREATES

For each input folder, the script builds a fixed-layout, pre-paginated EPUB 3.0 with:

- One XHTML wrapper per page (Shueisha-style SVG image wrapping)
- Proper pre-paginated fixed-layout metadata
- Right-to-left reading direction by default (manga-style)
- EPUB 3 navigation with NCX fallback
- A separate library/thumbnail cover while keeping the original first page intact for reading
- Viewport metadata derived from actual page dimensions

The output EPUB structure is intentionally similar to official Shueisha releases to maximize reader compatibility.


HOW TO USE

1. Prepare image files

Each folder represents one book.

Supported formats:
- .jpg
- .jpeg (automatically renamed to .jpg)
- .png

Rules:
- Do not mix PNG and JPG/JPEG in the same folder
- Non-image files are not allowed
- Image filenames must be zero-padded numbers
- Only 25 folders at a time (Windows file pathing character limits)

Correct examples:
0001.jpg
0002.jpg
0003.jpg

Incorrect examples:
1.jpg
page_01.jpg
cover.png + 0001.jpg   (mixed formats)

Use a bulk rename tool if necessary before running the script.


2. Folder naming

- The folder name becomes the EPUB title
- This value is written directly to the OPF metadata

Example:
[My Manga Vol 01]   (folder name)


3. Run the script

- Drag and drop one or more folders onto:
  BuildShuEPUB.bat

Folders are processed independently.


4. Output

- EPUB files are written to:
  Output/

- Original image folders are never modified


EPUB STRUCTURE DETAILS

Page handling:
- Each image becomes:
  OPS/images/0001.jpg
  OPS/text/0000.xhtml
- Pages are wrapped using SVG inside XHTML
- Page order is determined by filename sorting


Pre-pagination:
All output EPUBs are:
- Fixed-layout
- Pre-paginated
- Non-reflowable

Metadata includes:
- rendition:layout = pre-paginated
- rendition:spread = landscape
- rendition:orientation = auto


Reading direction:
- Default: Right-to-Left (RTL)
- Optional override:
  python build_shu_epub.py FOLDER --direction ltr


COVER HANDLING (IMPORTANT)

This tool intentionally separates reading content and library thumbnails.

- The first page image remains part of the book and is shown when reading
- A separate cover file is created at:
  OPS/OPS/cover.jpg (or .png)

This file is used by:
- Calibre
- Komga
- Library previews

Why this exists:
Many manga covers include publisher branding or magazine labels.
This allows users to replace only the library cover without altering the reading experience.


VIEWPORT AND RESOLUTION HANDLING

- The viewport is determined from the 5th page image (or last page if fewer than 5)
- Image dimensions are read using:
  - Pillow (if installed), or
  - Built-in JPEG/PNG parsers as a fallback
- If dimensions cannot be detected, a safe default is used

This ensures consistent zoom and page scaling across readers.


COMMAND-LINE USAGE (ADVANCED)

You may run the script directly:

python build_shu_epub.py "My Manga Vol 01"

Optional arguments:
--direction rtl|ltr   (default: rtl)
--asin XXXXXXXX       (stored as amazon_jp:XXXX in metadata)


INCLUDED FILES

- BuildShuEPUB.bat
  Windows drag-and-drop launcher

- build_shu_epub.py
  Main EPUB builder script

- SVGWrappedImgStyleSheet.css
  Shueisha-style CSS used for SVG page wrapping
  A minimal fallback is embedded if missing


LIMITATIONS AND ASSUMPTIONS

- Designed for image-only manga
- No validation for missing pages or numbering gaps
- Mixed image formats will raise an error
- No DRM handling of any kind
- Error handling is minimal by design


DISCLAIMER

This tool does not remove DRM.
Use only on content you legally own.

This project is not affiliated with Shueisha, Amazon, Kobo, or any distributor.
