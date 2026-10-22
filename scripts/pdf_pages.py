"""Turn PDF pages into PNG images, to look at the client brief before it goes out.

    python3 pdf_pages.py <report.pdf> <out_dir> [--scale 1.4]

Writes p1.png, p2.png ... into out_dir and prints the page count. Uses pdftoppm (poppler)
when it's installed; on macOS without it, uses the system's PDFKit through `swift`.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

SWIFT = r"""
import PDFKit
import AppKit
let a = CommandLine.arguments
guard let doc = PDFDocument(url: URL(fileURLWithPath: a[1])) else { print("cannot open pdf"); exit(1) }
let scale = CGFloat(Double(a[3]) ?? 1.4)
print("pages: \(doc.pageCount)")
for i in 0..<doc.pageCount {
    let page = doc.page(at: i)!
    let box = page.bounds(for: .mediaBox)
    let img = NSImage(size: NSSize(width: box.width * scale, height: box.height * scale))
    img.lockFocus()
    NSColor.white.set(); NSRect(origin: .zero, size: img.size).fill()
    let ctx = NSGraphicsContext.current!.cgContext
    ctx.scaleBy(x: scale, y: scale)
    page.draw(with: .mediaBox, to: ctx)
    img.unlockFocus()
    let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(a[2])/p\(i+1).png"))
}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("out_dir")
    ap.add_argument("--scale", type=float, default=1.4)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    if shutil.which("pdftoppm"):
        dpi = str(int(72 * args.scale))
        subprocess.run(["pdftoppm", "-png", "-r", dpi, args.pdf, os.path.join(args.out_dir, "p")], check=True)
        # pdftoppm names pages p-1.png (or p-01.png); rename to p1.png for a stable pattern
        n = 0
        for f in sorted(os.listdir(args.out_dir)):
            if f.startswith("p-") and f.endswith(".png"):
                num = int(f[2:-4])
                os.replace(os.path.join(args.out_dir, f), os.path.join(args.out_dir, f"p{num}.png"))
                n += 1
        print(f"pages: {n}")
        return
    if sys.platform == "darwin" and shutil.which("swift"):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "pdfpages.swift")
            with open(script, "w") as f:
                f.write(SWIFT)
            subprocess.run(["swift", script, os.path.abspath(args.pdf), os.path.abspath(args.out_dir), str(args.scale)], check=True)
        return
    sys.exit("No PDF renderer found. Install poppler (pdftoppm), e.g. `brew install poppler` or `apt install poppler-utils`.")


if __name__ == "__main__":
    main()
