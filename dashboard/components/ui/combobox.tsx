"use client";

import { ChevronDown } from "lucide-react";
import { useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "@/lib/utils";

type Props = {
  value: string;
  onChange: (value: string) => void;
  options: string[];
  label: string;
  placeholder?: string;
  icon?: ReactNode;
  className?: string;
};

// A text box that also offers a list of suggestions. Any value can still be typed.
export function Combobox({ value, onChange, options, label, placeholder, icon, className }: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const listId = useId();
  const root = useRef<HTMLDivElement>(null);

  const shown = useMemo(() => {
    const query = value.trim().toLowerCase();
    const exact = options.some((option) => option.toLowerCase() === query);
    return !query || exact ? options : options.filter((option) => option.toLowerCase().includes(query));
  }, [value, options]);

  function choose(option: string) {
    onChange(option);
    setOpen(false);
    setActive(-1);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive((index) => Math.min(index + 1, shown.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => Math.max(index - 1, 0));
    } else if (event.key === "Enter" && open && active >= 0 && shown[active]) {
      event.preventDefault();
      choose(shown[active]);
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  const expanded = open && shown.length > 0;

  return (
    <div
      ref={root}
      className={cn("relative", className)}
      onBlur={(event) => {
        if (!root.current?.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      {icon ? (
        <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted">{icon}</span>
      ) : null}
      <input
        role="combobox"
        aria-label={label}
        aria-expanded={expanded}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={expanded && active >= 0 ? `${listId}-${active}` : undefined}
        value={value}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => {
          onChange(event.target.value);
          setOpen(true);
          setActive(-1);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        className={cn(
          "h-9 w-full rounded-lg border border-line bg-surface pr-8 text-sm text-ink transition-colors placeholder:text-muted/70 hover:border-[#B5C4CA] focus-visible:border-tide focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tide/25",
          icon ? "pl-9" : "pl-3",
        )}
      />
      <button
        type="button"
        tabIndex={-1}
        aria-label={`Show ${label.toLowerCase()} suggestions`}
        onClick={() => setOpen((current) => !current)}
        className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-1 text-muted hover:text-ink"
      >
        <ChevronDown className="h-4 w-4" aria-hidden />
      </button>
      {expanded ? (
        <ul
          id={listId}
          role="listbox"
          aria-label={`${label} suggestions`}
          className="absolute left-0 top-full z-30 mt-1 max-h-60 w-full min-w-[12rem] overflow-auto rounded-lg border border-line bg-surface py-1 shadow-lift"
        >
          {shown.map((option, index) => (
            <li
              key={option}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={option === value}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(option)}
              className={cn(
                "cursor-pointer truncate px-3 py-1.5 text-sm",
                index === active ? "bg-tide-tint text-tide" : "hover:bg-canvas",
                option === value && "font-medium",
              )}
            >
              {option}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
