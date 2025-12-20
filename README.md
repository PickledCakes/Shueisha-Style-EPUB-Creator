# Shueisha-Style-EPUB-Creator
Command line EPUB creator compatible with Komga/Thorium Reader, and e-ink readers such as Kindle and Kobo.

#How to use
1. Ensure files are either PNG, JPG, or JPEG. JPEG files will be renamed and processed as JPG. Do not mix PNG and JPG files.
2. File names must be padded to avoid incorrect sorting (0001.jpg, 0002.jpg, 0003.jpg, etc). Use bulk rename utility for bulk converting file names.
3. Rename folder name to the correct title of the book. The folder name will be used for the EPUB metadata title (<dc:title id="title01">BOOK TITLE VOL 1</dc:title>)
4. Drag and drop folder/folders into the .bat file
5. EPUB files will be output to a new folder in the same directory named "Output"
