"use client";

// Screen Time screenshots → OCR words with their boxes, on the phone (Tesseract in the browser).
// The image never leaves the device; only the words go to the Pi, which reads the layout
// (domains/screen_time/screenshot.py). Tesseract's engine + language data load once from its CDN
// and the browser caches them.

export type OcrWord = { text: string; x0: number; y0: number; x1: number; y1: number };
export type OcrPage = { width: number; height: number; words: OcrWord[] };

/** Grey, and dark mode flipped to dark-on-light — Tesseract reads that far better. */
async function prepare(file: File): Promise<HTMLCanvasElement> {
  const bitmap = await createImageBitmap(file);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(bitmap, 0, 0);
  bitmap.close();
  const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const d = img.data;
  let sum = 0;
  for (let i = 0; i < d.length; i += 4) {
    const g = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    d[i] = d[i + 1] = d[i + 2] = g;
    sum += g;
  }
  if (sum / (d.length / 4) < 110) {
    for (let i = 0; i < d.length; i += 4) d[i] = d[i + 1] = d[i + 2] = 255 - d[i];
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

export async function ocrScreenshots(
  files: File[],
  onProgress?: (msg: string) => void,
): Promise<OcrPage[]> {
  const Tesseract = await import("tesseract.js");
  onProgress?.("Loading the reader…");
  const worker = await Tesseract.createWorker("eng+spa", Tesseract.OEM.LSTM_ONLY);
  try {
    // Sparse text: a phone screen is scattered labels, not paragraphs.
    await worker.setParameters({ tessedit_pageseg_mode: Tesseract.PSM.SPARSE_TEXT });
    const pages: OcrPage[] = [];
    for (let i = 0; i < files.length; i++) {
      onProgress?.(files.length > 1 ? `Reading screenshot ${i + 1} of ${files.length}…` : "Reading the screenshot…");
      const canvas = await prepare(files[i]);
      const { data } = await worker.recognize(canvas, {}, { blocks: true });
      const words: OcrWord[] = [];
      for (const b of data.blocks ?? [])
        for (const p of b.paragraphs)
          for (const l of p.lines)
            for (const w of l.words) {
              const text = w.text.trim();
              // No confidence cut: small grey times often score low yet read right; layout filters the noise.
              if (text) words.push({ text, ...w.bbox });
            }
      pages.push({ width: canvas.width, height: canvas.height, words });
    }
    return pages;
  } finally {
    await worker.terminate();
  }
}
