"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, FileImage, Layers3, Maximize, Minus, Plus, ScanLine } from "lucide-react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import type { ArtworkPage, Evidence } from "@/types";
import { Button } from "@/components/ui";

export interface Mark {
  id: string;
  label: string;
  evidence: Evidence;
  tone?: "red" | "green" | "amber";
}

interface Props {
  src: string;
  pages: ArtworkPage[];
  label: string;
  filename: string;
  marks: Mark[];
  selected?: string;
  onSelect?: (id: string) => void;
  compact?: boolean;
}

export function ArtworkViewer({ src, pages, label, filename, marks, selected, onSelect, compact }: Props) {
  const viewport = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const activeMark = useRef<HTMLButtonElement>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1);
  const [available, setAvailable] = useState(440);
  const [displaySize, setDisplaySize] = useState({ width: 440, height: 320 });
  const [loadedPage, setLoadedPage] = useState(0);
  const [overlays, setOverlays] = useState<"all" | "selected" | "off">(compact ? "selected" : "all");
  const active = useMemo(() => marks.find((mark) => mark.id === selected && mark.evidence.page && mark.evidence.bbox), [marks, selected]);
  const current = pages.find((item) => item.page === page);
  const totalPages = pdf?.numPages ?? pages.length;
  const currentMarks = marks.filter((mark) => mark.evidence.page === page && mark.evidence.bbox);
  const visibleMarks = overlays === "all" ? currentMarks : overlays === "selected" ? currentMarks.filter((mark) => mark.id === selected) : [];

  useEffect(() => {
    if (!viewport.current) return;
    const node = viewport.current;
    const observer = new ResizeObserver(([entry]) => setAvailable(Math.max(140, entry.contentRect.width - (compact ? 30 : 66))));
    observer.observe(node);
    return () => observer.disconnect();
  }, [compact]);

  useEffect(() => {
    let active = true;
    let task: ReturnType<typeof import("pdfjs-dist")["getDocument"]> | undefined;
    setPdf(null);
    setPage(1);
    setZoom(1);
    setError("");
    setLoadedPage(0);
    import("pdfjs-dist").then((pdfjs) => {
      if (!active) return;
      pdfjs.GlobalWorkerOptions.workerSrc = "/pdfjs/pdf.worker.min.mjs";
      task = pdfjs.getDocument({
        url: src,
        cMapUrl: "/pdfjs/cmaps/",
        cMapPacked: true,
        iccUrl: "/pdfjs/iccs/",
        standardFontDataUrl: "/pdfjs/standard_fonts/",
        wasmUrl: "/pdfjs/wasm/",
      });
      return task.promise.then((document) => { if (active) setPdf(document); });
    }).catch(() => { if (active) setError("The PDF preview could not be rendered."); });
    return () => { active = false; void task?.destroy(); };
  }, [src]);

  useEffect(() => {
    if (active?.evidence.page) {
      setPage(active.evidence.page);
      setOverlays((mode) => mode === "off" ? "selected" : mode);
    }
  }, [active?.evidence.page, active?.id]);

  useEffect(() => {
    if (!pdf || !canvas.current || page > pdf.numPages) return;
    let active = true;
    let render: RenderTask | undefined;
    setError("");
    pdf.getPage(page).then((pdfPage) => {
      const node = canvas.current;
      if (!active || !node) return;
      const unit = pdfPage.getViewport({ scale: 1 });
      const scale = Math.min(available / unit.width, 1.55) * zoom;
      const outputScale = Math.min(window.devicePixelRatio || 1, 2);
      const css = pdfPage.getViewport({ scale });
      const pixels = pdfPage.getViewport({ scale: scale * outputScale });
      setDisplaySize({ width: css.width, height: css.height });
      node.width = Math.ceil(pixels.width);
      node.height = Math.ceil(pixels.height);
      render = pdfPage.render({ canvas: node, viewport: pixels });
      return render.promise.then(() => { if (active) setLoadedPage(page); });
    }).catch((reason: Error) => {
      if (active && reason.name !== "RenderingCancelledException") setError("The selected PDF page could not be rendered.");
    });
    return () => { active = false; render?.cancel(); };
  }, [pdf, page, zoom, available]);

  useEffect(() => {
    if (activeMark.current && loadedPage === page) {
      const marker = activeMark.current;
      const container = viewport.current;
      if (!container) return;
      const markerRect = marker.getBoundingClientRect();
      const area = container.getBoundingClientRect();
      if (markerRect.left < area.left || markerRect.right > area.right || markerRect.top < area.top || markerRect.bottom > area.bottom) {
        container.scrollBy({ left: markerRect.left - (area.left + area.width / 2), top: markerRect.top - (area.top + area.height / 2), behavior: "smooth" });
      }
    }
  }, [selected, loadedPage, page, displaySize]);

  const panels = Array.from(new Set(marks.map(({ evidence }) => evidence.panel).filter(Boolean)));
  return (
    <section className={`artwork-viewer ${compact ? "compact-viewer" : ""}`} aria-label={label}>
      <div className="viewer-title">
        <div className="file-icon"><FileImage size={18} /></div>
        <div className="min-w-0"><h3>{label}</h3><p title={filename}>{filename}</p></div>
        <a className="button button-ghost button-icon ml-auto" href={src} target="_blank" rel="noreferrer" title="Open PDF" aria-label={`Open ${label.toLowerCase()} PDF`}><ExternalLink size={15} /></a>
      </div>
      <div className="viewer-tools">
        <div className="control-group">
          <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></Button>
          <span className="page-index" aria-label="Current page">{page} / {totalPages || "…"}</span>
          <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= totalPages} onClick={() => setPage(page + 1)}><ChevronRight size={16} /></Button>
        </div>
        <div className="control-group">
          <Button variant="ghost" size="icon" aria-label="Zoom out" disabled={zoom <= .5} onClick={() => setZoom(Math.max(.5, zoom - .25))}><Minus size={15} /></Button>
          <span className="page-index">{Math.round(zoom * 100)}%</span>
          <Button variant="ghost" size="icon" aria-label="Zoom in" disabled={zoom >= 3.5} onClick={() => setZoom(Math.min(3.5, zoom + .25))}><Plus size={15} /></Button>
          <Button variant="ghost" size="icon" title="Fit to width" aria-label="Fit to width" onClick={() => setZoom(1)}><Maximize size={14} /></Button>
        </div>
        <Button className="ml-auto" variant="ghost" size="icon" title={overlays === "all" ? "Hide annotations" : overlays === "selected" ? "Show all annotations" : "Show selected annotations"} aria-label="Artwork annotations" aria-pressed={overlays !== "off"}
          onClick={() => setOverlays(overlays === "selected" ? "all" : overlays === "all" ? "off" : "selected")}><Layers3 size={16} /></Button>
      </div>
      <div className="artwork-mat" ref={viewport} tabIndex={0} aria-label={`${label} preview`}>
        {error && <div className="viewer-placeholder"><ScanLine size={28} /><p>{error}</p><a href={src} target="_blank" rel="noreferrer">Open PDF</a></div>}
        {!error && !loadedPage && <div className="viewer-placeholder" role="status"><ScanLine size={28} /><p>Rendering artwork</p></div>}
        <div className="paper" style={{ width: displaySize.width, height: displaySize.height, visibility: error || loadedPage !== page ? "hidden" : undefined }}>
          <canvas data-testid="artwork-canvas" ref={canvas} style={{ width: displaySize.width, height: displaySize.height }} aria-label={`${label} page ${page}`} />
          {current && visibleMarks.map((mark, index) => {
            const [x0, y0, x1, y1] = mark.evidence.bbox!;
            const chosen = mark.id === selected;
            const style = { left: `${x0 / current.width * 100}%`, top: `${y0 / current.height * 100}%`,
              width: `${(x1 - x0) / current.width * 100}%`, height: `${(y1 - y0) / current.height * 100}%` };
            return <button key={`${mark.id}-${index}`} ref={chosen ? activeMark : undefined} type="button"
              aria-label={`Locate ${mark.label}`} aria-pressed={chosen} title={`${mark.label} · ${mark.evidence.panel ?? "Artwork"}`}
              className={`artwork-mark ${chosen ? "artwork-mark-active" : ""} mark-${mark.tone ?? "neutral"}`} style={style} onClick={() => onSelect?.(mark.id)} />;
          })}
        </div>
      </div>
      <div className="viewer-foot">
        <span><ScanLine size={14} />{visibleMarks.length} {visibleMarks.length === 1 ? "highlight" : "highlights"}{overlays === "selected" ? " selected" : " on this page"}</span>
        {!compact && panels.length > 0 &&
          <select aria-label="Jump to artwork panel" value={active?.evidence.panel ?? ""} onChange={(event) => {
            const match = marks.find((mark) => mark.evidence.panel === event.target.value);
            if (match) { if (match.evidence.page) setPage(match.evidence.page); onSelect?.(match.id); }
          }}><option value="">Jump to panel</option>{panels.map((panel) => <option key={panel}>{panel}</option>)}</select>}
      </div>
    </section>
  );
}

