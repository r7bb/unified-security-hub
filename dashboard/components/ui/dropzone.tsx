"use client";

import { FileArchive, UploadCloud, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";

import { cn } from "@/lib/utils";

function size(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function Dropzone({ id, file, onFile }: { id: string; file: File | null; onFile: (file: File | null) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState("");

  function accept(next: File | undefined) {
    if (!next) return;
    if (!next.name.toLowerCase().endsWith(".zip")) {
      setProblem("Only .zip files can be scanned.");
      return;
    }
    setProblem("");
    onFile(next);
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    accept(event.dataTransfer.files[0]);
  }

  if (file) {
    return (
      <div className="flex items-center gap-3 rounded-lg border border-tide/40 bg-tide-tint px-3 py-2.5">
        <FileArchive className="h-5 w-5 shrink-0 text-tide" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{file.name}</p>
          <p className="text-xs text-muted">{size(file.size)}</p>
        </div>
        <button
          type="button"
          aria-label="Remove file"
          className="rounded p-1 text-muted hover:bg-surface hover:text-ink"
          onClick={() => {
            onFile(null);
            if (input.current) input.current.value = "";
          }}
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    );
  }

  return (
    <div>
      <label
        htmlFor={id}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex cursor-pointer flex-col items-center gap-1.5 rounded-lg border border-dashed px-4 py-6 text-center transition-colors focus-within:ring-2 focus-within:ring-tide/25",
          dragging ? "border-tide bg-tide-tint" : "border-[#B5C4CA] hover:border-tide hover:bg-canvas",
        )}
      >
        <UploadCloud className="h-6 w-6 text-tide" aria-hidden />
        <span className="text-sm font-medium">Drop a zip here, or choose one</span>
        <span className="text-xs text-muted">The zip is analysed, never run.</span>
        <input
          ref={input}
          id={id}
          type="file"
          accept=".zip,application/zip"
          className="sr-only"
          onChange={(event) => accept(event.target.files?.[0])}
        />
      </label>
      {problem ? (
        <p className="mt-1.5 text-sm text-signal" role="alert">
          {problem}
        </p>
      ) : null}
    </div>
  );
}
